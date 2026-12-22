"""REST API tests: serve the real WebAppServer on an ephemeral port."""

import io
import json
import os
import shutil
import tempfile
import unittest
import unittest.mock
import threading
import zipfile
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote
from unittest import mock

from skillsmgr import context
from skillsmgr.store import Store

from skillsmgr.webapp import WebAppHandler, WebAppServer


class BrowserOpenerTests(unittest.TestCase):
    def test_trusted_opener_receives_absolute_url_as_one_shell_free_argument(self):
        from skillsmgr import webapp

        with mock.patch.object(webapp, "trusted_executable", return_value="/safe/xdg-open"):
            with mock.patch.object(webapp.subprocess, "Popen") as popen:
                webapp._open_browser("http://127.0.0.1:8765/?q=one two")
        popen.assert_called_once()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], ["/safe/xdg-open", "http://127.0.0.1:8765/?q=one two"])
        self.assertFalse(kwargs["shell"])

    @unittest.skipIf(os.name == "nt", "the opener search uses POSIX PATH (:) and mode bits, and xdg-open is not a Windows opener")
    def test_unsafe_first_path_match_is_skipped_for_a_safe_later_match(self):
        from skillsmgr import webapp

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            unsafe_dir = root / "unsafe"
            safe_dir = root / "safe"
            unsafe_dir.mkdir()
            safe_dir.mkdir()
            unsafe_dir.chmod(0o700)
            safe_dir.chmod(0o700)
            unsafe = unsafe_dir / "xdg-open"
            safe = safe_dir / "xdg-open"
            unsafe.write_text("unsafe\n", encoding="utf-8")
            safe.write_text("safe\n", encoding="utf-8")
            unsafe.chmod(0o777)
            safe.chmod(0o700)
            with mock.patch.dict(os.environ, {"PATH": f"{unsafe_dir}:{safe_dir}"}, clear=False):
                with mock.patch.object(webapp.subprocess, "Popen") as popen:
                    webapp._open_browser("http://127.0.0.1:8765/")
            self.assertEqual(popen.call_args.args[0][0], str(safe.resolve()))

    def test_missing_opener_and_launch_failure_are_clean(self):
        from skillsmgr import webapp

        with mock.patch.object(webapp, "trusted_executable", return_value=None):
            with mock.patch.object(webapp.subprocess, "Popen") as popen:
                webapp._open_browser("http://127.0.0.1:8765/")
            popen.assert_not_called()
        with mock.patch.object(webapp, "trusted_executable", return_value="/safe/xdg-open"):
            with mock.patch.object(webapp.subprocess, "Popen", side_effect=OSError("no opener")):
                with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                    webapp._open_browser("http://127.0.0.1:8765/")
        self.assertIn("browser opener failed", stderr.getvalue())


class SlimListShapeTests(unittest.TestCase):
    """``slim=1`` drops only unread list fields; the default shape is untouched."""

    @staticmethod
    def _rows():
        native = {
            "consumer": "claude-code", "effective_state": "unknown",
            "partial": True, "reason": "Managed settings are not observed.",
            "observed_setting": "not disabled by the files read",
            "sources": [{"source": "user", "status": "ok", "declared": "off"}],
        }
        agent = {
            "name": "demo", "scope": "claude-code", "scope_label": "Claude Code",
            "description": "Demo.", "body": "# Demo\n", "disabled": 0,
            "path": "/home/u/.claude/skills/demo",
            "physical_path": "/home/u/.claude/skills/demo",
            "physical_root": "/home/u/.claude/skills",
            "provenance": {"path": "/home/u/.claude/skills/demo",
                           "scope": "claude-code", "consumer": "claude-code"},
            "registry_provenance": {"id": "acme/demo"},
            "metadata_hash": "m" * 64, "content_hash": "c" * 64,
            "observed_at": "2026-01-01T00:00:00Z",
            "root_availability": "writable", "discovery_recursive": False,
            "tokens": 12, "tokens_method": "heuristic", "tokens_pct": 0.01,
            "effective_state": "unresolved", "encoding_error": False,
            "document_conflict": False, "missing_required": [],
            "native_state": native,
        }
        global_row = {
            "name": "demo", "scope": "global",
            "added_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z",
            "observed_at": "2026-01-01T00:00:00Z",
            "provenance": {"path": "/data/skills/demo", "scope": "global",
                           "consumer": "skills-manager"},
            "metadata_hash": "m" * 64, "tokens_method": "heuristic", "tokens_pct": 0.0,
        }
        return [agent, global_row]

    def test_slim_drops_only_the_named_unread_fields(self):
        import copy

        from skillsmgr import webapp

        original = self._rows()
        rows = copy.deepcopy(original)
        page, total = webapp._list_page(rows, {"body": ["0"], "slim": ["1"]})
        self.assertEqual(total, 2)
        agent, global_row = page
        for key in webapp._SLIM_OMITTED:
            self.assertNotIn(key, agent, key)
            self.assertNotIn(key, global_row, key)
        self.assertEqual(set(agent), set(original[0]) - set(webapp._SLIM_OMITTED)
                         - {"body"})
        self.assertEqual(set(agent["native_state"]),
                         {"consumer", "reason", "observed_setting", "sources"})
        for key in ("consumer", "reason", "observed_setting", "sources"):
            self.assertEqual(agent["native_state"][key],
                             original[0]["native_state"][key], key)
        # Fields list consumers do read survive untouched, registry
        # provenance included (it is not the dropped ``provenance``).
        self.assertEqual(agent["registry_provenance"], {"id": "acme/demo"})
        self.assertEqual(agent["physical_path"], "/home/u/.claude/skills/demo")
        self.assertEqual(agent["path"], "/home/u/.claude/skills/demo")
        self.assertEqual(agent["content_hash"], "c" * 64)

    def test_default_and_slim_zero_keep_every_field(self):
        import copy

        from skillsmgr import webapp

        for qs in ({}, {"slim": ["0"]}, {"body": ["1"], "slim": ["0"]}):
            with self.subTest(qs=qs):
                original = self._rows()
                page, _total = webapp._list_page(copy.deepcopy(original), qs)
                self.assertEqual(page, original)

    def test_slim_applies_after_paging_without_changing_the_total(self):
        import copy

        from skillsmgr import webapp

        page, total = webapp._list_page(
            copy.deepcopy(self._rows()),
            {"slim": ["1"], "limit": ["1"], "offset": ["1"]})
        self.assertEqual(total, 2)
        self.assertEqual(len(page), 1)
        self.assertEqual(page[0]["scope"], "global")
        self.assertNotIn("provenance", page[0])
        self.assertNotIn("added_at", page[0])

    def test_slim_without_body_zero_keeps_the_document(self):
        import copy

        from skillsmgr import webapp

        page, _total = webapp._list_page(copy.deepcopy(self._rows()), {"slim": ["1"]})
        self.assertEqual(page[0]["body"], "# Demo\n")
        self.assertNotIn("provenance", page[0])

    def test_slim_replaces_rather_than_mutates_a_shared_native_state(self):
        from skillsmgr import webapp

        rows = self._rows()
        shared = rows[0]["native_state"]
        rows.append({**rows[0], "name": "dup", "native_state": shared})
        page, _total = webapp._list_page(rows, {"slim": ["1"]})
        self.assertEqual(shared["effective_state"], "unknown")
        self.assertTrue(shared["partial"])
        self.assertIsNot(page[0]["native_state"], shared)
        self.assertIsNot(page[2]["native_state"], shared)
        self.assertEqual(page[0]["native_state"], page[2]["native_state"])

    def test_invalid_slim_values_are_a_clean_400_before_any_row_is_touched(self):
        import copy

        from skillsmgr import webapp
        from skillsmgr.errors import StoreError

        for qs in ({"slim": ["2"]}, {"slim": [""]}, {"slim": ["yes"]},
                   {"slim": ["1", "0"]}):
            with self.subTest(qs=qs):
                original = self._rows()
                rows = copy.deepcopy(original)
                with self.assertRaises(StoreError) as caught:
                    webapp._list_page(rows, qs)
                self.assertIn("slim", str(caught.exception))
                self.assertEqual(rows, original)


class WebAppTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls._env = mock.patch.dict(os.environ, {
            "SKILLS_MANAGER_DATA": cls._tmp.name, "HOME": str(Path(cls._tmp.name) / "home")})
        cls._env.start()
        store = Store()
        store.init_db()
        store.create("demo", "Demo skill", body="Hello.")
        cls.server = WebAppServer(store, port=0)
        cls.port = cls.server.httpd.server_port
        cls._thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True
        )
        cls._thread.start()

    @staticmethod
    def _persisted(store, name):
        """Return the durable state of one skill, without read-time stamps.

        ``Store.get()`` decorates the stored row with observations computed at
        read time (``observed_at`` is stamped with ``datetime.now()``), so two
        reads that straddle a UTC second boundary differ even when nothing was
        written. The no-mutation contract is about persisted state, so compare
        the stored row and the document bytes and drop only the read-time stamp.
        """
        record = dict(store.get(name))
        record.pop("observed_at", None)
        document = (store.skills_dir / name / "SKILL.md").read_text(encoding="utf-8")
        return record, document

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls._thread.join(timeout=5)
        cls.server.httpd.server_close()
        cls._tmp.cleanup()
        cls._env.stop()

    def _request(self, method, path, body=None, headers=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = None
        request_headers = dict(headers or {})
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        if method == "POST":
            # Every POST declares JSON, bodyless ones included.
            request_headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(
            url,
            data=data,
            headers=request_headers,
            method=method,
        )
        with urllib.request.urlopen(request) as resp:
            return resp.status, resp.read(), resp.headers

    def _get(self, path):
        status, body, _ = self._request("GET", path)
        return status, body

    def test_list_and_detail(self):
        status, body = self._get("/api/skills")
        self.assertEqual(status, 200)
        self.assertIn("demo", [row["name"] for row in json.loads(body)])
        status, body = self._get("/api/skills/demo")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["name"], "demo")
        status, body = self._get("/api/doctor?scope=global&hygiene=1")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertIn("hygiene", payload)
        self.assertEqual(payload["hygiene"]["summary"]["physical_instances"], 1)

    def test_grouped_unavailable_signals_are_opt_in_and_web_only(self):
        status, body = self._get("/api/doctor?scope=global&hygiene=1")
        self.assertEqual(status, 200)
        default = json.loads(body)["hygiene"]
        self.assertIn("unavailable_signals", default)
        self.assertNotIn("unavailable_signal_groups", default)
        self.assertTrue(all("signal" in row and "explanation" in row
                            for row in default["unavailable_signals"]))

        status, body = self._get("/api/doctor?scope=global&hygiene=1&signals_grouped=1")
        self.assertEqual(status, 200)
        compact = json.loads(body)["hygiene"]
        self.assertNotIn("unavailable_signals", compact)
        self.assertIn("unavailable_signal_groups", compact)
        self.assertTrue(all(set(group) == {"signal", "explanation", "count"}
                            for group in compact["unavailable_signal_groups"]))
        self.assertEqual(sum(group["count"] for group in compact["unavailable_signal_groups"]),
                         len(default["unavailable_signals"]))
        keys = [(row["signal"], row["explanation"]) for row in default["unavailable_signals"]]
        grouped_keys = []
        for group in compact["unavailable_signal_groups"]:
            grouped_keys.extend([(group["signal"], group["explanation"])] * group["count"])
        self.assertEqual(grouped_keys, keys)
        for field in ("version", "summary", "findings", "category_counts", "lockfiles"):
            self.assertEqual(compact[field], default[field], field)

        status, body = self._get("/api/doctor?scope=global&hygiene=1&signals_grouped=0")
        self.assertEqual(status, 200)
        off = json.loads(body)["hygiene"]
        self.assertIn("unavailable_signals", off)
        self.assertNotIn("unavailable_signal_groups", off)

    def test_safe_local_update_rest_review_apply_and_snapshots(self):
        boundary = "skillsmgr-update-test"
        document = b"---\nname: demo\ndescription: Demo skill\n---\nupdated\n"
        body = b"".join([
            b"--" + boundary.encode() + b"\r\nContent-Disposition: form-data; name=\"name\"\r\n\r\ndemo\r\n",
            b"--" + boundary.encode() + b"\r\nContent-Disposition: form-data; name=\"scope\"\r\n\r\nglobal\r\n",
            b"--" + boundary.encode() + b"\r\nContent-Disposition: form-data; name=\"files\"; filename=\"SKILL.md\"\r\n\r\n",
            document,
            b"\r\n--" + boundary.encode() + b"--\r\n",
        ])
        status, body, _ = self._request(
            "POST", "/api/source-updates/reviews", body=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        self.assertEqual(status, 201)
        review = json.loads(body)
        self.assertEqual(review["review_state"], "pending")
        self.assertEqual(review["source"]["value"], "browser-upload")
        self.assertNotIn("skillsmgr-update-", json.dumps(review))
        status, body, _ = self._request(
            "POST", f"/api/source-updates/reviews/{review['review_id']}/commit",
            body={"name": "demo", "scope": "global", "approve": True},
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertTrue(result["committed"])
        status, body, _ = self._request("GET", "/api/source-updates/snapshots?name=demo&scope=global")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)["snapshots"]), 1)

    def test_client_disconnect_during_response_is_ignored(self):
        class BrokenWriter:
            def write(self, body):
                raise BrokenPipeError()

        handler = object.__new__(WebAppHandler)
        handler.wfile = BrokenWriter()
        WebAppHandler._write_body(handler, b"response")

    def test_cross_origin_purge_is_rejected_before_mutation(self):
        self.server.httpd.store.create("csrf-demo", "CSRF demo")
        self.server.httpd.store.remove("csrf-demo")
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/trash/purge",
            headers={
                "Origin": "http://attacker.example",
                "Sec-Fetch-Site": "cross-site",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request)
        self.assertEqual(ctx.exception.code, 403)
        self.assertTrue(any(row["name"] == "csrf-demo" for row in self.server.httpd.store.trash_list()))
        self.server.httpd.store.purge_trash()

    def test_same_origin_purge_remains_allowed(self):
        self.server.httpd.store.create("same-origin-demo", "Same origin demo")
        self.server.httpd.store.remove("same-origin-demo")
        status, body, _ = self._request(
            "POST",
            "/api/trash/purge",
            headers={
                "Origin": f"http://127.0.0.1:{self.port}",
                "Sec-Fetch-Site": "same-origin",
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("same-origin-demo", body.decode("utf-8"))

    def test_host_fetch_metadata_and_referer_checks_reject_cross_site_requests(self):
        cases = (
            {"Host": f"attacker.example:{self.port}"},
            {"Sec-Fetch-Site": "cross-site"},
            {"Referer": "http://attacker.example/landing"},
        )
        for headers in cases:
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/trash/purge",
                headers=headers,
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request)
            self.assertEqual(ctx.exception.code, 403, headers)

    def test_cross_origin_is_rejected_for_every_mutating_method(self):
        for method, path in (
            ("POST", "/api/trash/purge"),
            ("PATCH", "/api/skills/demo"),
            ("DELETE", "/api/skills/demo"),
            ("PUT", "/api/import"),
        ):
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}{path}",
                data=b"{}" if method in ("POST", "PATCH") else None,
                headers={
                    "Origin": "http://attacker.example",
                    "Content-Type": "application/json",
                },
                method=method,
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request)
            self.assertEqual(ctx.exception.code, 403, (method, path))

    def test_cross_site_get_is_rejected_for_every_read_route(self):
        # A hostile page must not read the library or the export archive.
        for path in ("/api/skills", "/api/skills/demo", "/api/doctor", "/api/export?full=1"):
            for headers in (
                {"Host": f"attacker.example:{self.port}"},
                {"Sec-Fetch-Site": "cross-site"},
                {"Origin": "http://attacker.example"},
                {"Referer": "http://attacker.example/landing"},
            ):
                with self.subTest(path=path, headers=headers):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        self._request("GET", path, headers=headers)
                    self.assertEqual(ctx.exception.code, 403)

    def test_same_origin_get_remains_allowed(self):
        status, body, _ = self._request(
            "GET",
            "/api/skills",
            headers={
                "Origin": f"http://127.0.0.1:{self.port}",
                "Sec-Fetch-Site": "same-origin",
                "Host": f"127.0.0.1:{self.port}",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body))

    def test_json_mutation_rejects_browser_form_content_type(self):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/skills",
            data=json.dumps({"name": "form-demo", "description": "no"}).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request)
        self.assertEqual(ctx.exception.code, 415)

    def test_malformed_create_fields_return_json_400_without_mutation(self):
        store = self.server.httpd.store
        initial_names = {row["name"] for row in store.list()}
        initial_templates = set(store.templates_dir.glob("*.md"))
        cases = (
            ("/api/skills", {"name": 123, "description": "bad"}, "name must be a non-empty string"),
            ("/api/skills", {"name": "bad", "description": 123}, "description must be a non-empty string"),
            ("/api/skills", {"name": "bad-tools", "description": "bad", "allowed_tools": {}}, "allowed_tools must be a string"),
            ("/api/templates", {"name": 123}, "template name must be a non-empty string"),
            ("/api/sync", {"name": 123}, "name must be a string"),
            ("/api/validate", {"name": 123}, "skill name must be a non-empty string"),
        )
        for path, payload, message in cases:
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request)
            self.assertEqual(ctx.exception.code, 400, (path, payload))
            self.assertEqual(json.loads(ctx.exception.read()),
                             {"error": message, "code": "bad_request"})
        self.assertEqual({row["name"] for row in store.list()}, initial_names)
        self.assertEqual(set(store.templates_dir.glob("*.md")), initial_templates)

    def test_install_rejects_traversal_absolute_and_oversized_values(self):
        for payload in (
            {"source": "../../tmp/pwn"},
            {"source": "/etc/passwd"},
            {"source": "C:/Windows"},
            {"source": "owner/repo", "agents": ["../tmp"]},
            {"source": "owner/repo", "skills": ["/etc/passwd"]},
            {"source": "owner/repo", "agents": ["x" * 257]},
        ):
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/install",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request)
            self.assertEqual(ctx.exception.code, 400, payload)
            self.assertIn("invalid", json.loads(ctx.exception.read())["error"])

    def test_install_scalar_types_return_json_400(self):
        cases = (
            ({"source": 123}, "source must be a string"),
            ({"source": "owner/repo", "scope": 123}, "scope must be a string"),
            ({"source": "owner/repo", "runner": 123}, "runner must be a string"),
        )
        for payload, message in cases:
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/install",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request)
            self.assertEqual(ctx.exception.code, 400, payload)
            self.assertEqual(json.loads(ctx.exception.read()),
                             {"error": message, "code": "bad_request"})

    def test_scalar_metadata_types_return_json_400_without_mutation(self):
        store = self.server.httpd.store
        before = self._persisted(store, "demo")
        for method, path, base in (
            ("POST", "/api/skills", {"name": "bad-meta", "description": "bad"}),
            ("PATCH", "/api/skills/demo", {}),
        ):
            fields = ["category", "license", "version", "compatibility", "body"]
            if method == "PATCH":
                fields += ["description", "allowed_tools"]
            for field in fields:
                payload = {**base, field: 123}
                request = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method=method,
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(request)
                self.assertEqual(ctx.exception.code, 400, (method, field))
                self.assertEqual(
                    json.loads(ctx.exception.read()),
                    {"error": f"{field} must be a string", "code": "bad_request"},
                )
        self.assertEqual(self._persisted(store, "demo"), before)
        self.assertFalse((store.skills_dir / "bad-meta").exists())

    def test_allowed_tools_lists_are_rejected_for_global_and_agent_scopes(self):
        store = self.server.httpd.store
        for method, path in (("POST", "/api/skills"), ("PATCH", "/api/skills/demo")):
            payload = {"allowed_tools": ["git"]}
            if method == "POST":
                payload.update(name="global-list", description="Global list")
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method=method,
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request)
            self.assertEqual(ctx.exception.code, 400)
            self.assertEqual(
                    json.loads(ctx.exception.read()),
                    {"error": "allowed_tools must be a string", "code": "bad_request"},
                )
        self.assertFalse((store.skills_dir / "global-list").exists())

        old_home = os.environ.get("HOME")
        agent_home = Path(self._tmp.name) / "agent-home"
        os.environ["HOME"] = str(agent_home)
        try:
            (agent_home / ".agents" / "skills").mkdir(parents=True)
            for method, path, payload in (
                ("POST", "/api/skills?scope=agents", {"name": "agent-list", "description": "Agent list", "allowed_tools": ["git"]}),
                ("POST", "/api/skills?scope=agents", {"name": "agent-string", "description": "Agent string", "allowed_tools": "git"}),
            ):
                request = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method=method,
                )
                if payload["name"] == "agent-list":
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(request)
                    self.assertEqual(ctx.exception.code, 400)
                    self.assertEqual(
                    json.loads(ctx.exception.read()),
                    {"error": "allowed_tools must be a string", "code": "bad_request"},
                )
                else:
                    with urllib.request.urlopen(request) as response:
                        self.assertEqual(response.status, 201)
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/skills/agent-string?scope=agents",
                data=json.dumps({"allowed_tools": ["git"]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PATCH",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request)
            self.assertEqual(ctx.exception.code, 400)
            self.assertEqual(
                    json.loads(ctx.exception.read()),
                    {"error": "allowed_tools must be a string", "code": "bad_request"},
                )
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home

    def test_security_headers_are_present(self):
        status, _, headers = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("frame-ancestors 'none'", headers.get("Content-Security-Policy", ""))

    def test_history_lists_a_snapshot_that_can_be_restored(self):
        try:
            self._request("POST", "/api/skills", {"name": "route-demo", "description": "Original"}, {"Content-Type": "application/json"})
            self._request("PATCH", "/api/skills/route-demo", {"description": "Changed"}, {"Content-Type": "application/json"})
            status, body, _ = self._request("GET", "/api/history?name=route-demo&snapshots=1")
            self.assertEqual(status, 200)
            snapshots = json.loads(body)["snapshots"]
            self.assertEqual(len(snapshots), 1)
            status, body, _ = self._request("POST", f"/api/trash/route-demo?snapshot={quote(snapshots[0])}")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["snapshot"], snapshots[0])
        finally:
            try:
                self.server.httpd.store.remove("route-demo", purge=True)
            except Exception:
                pass

    def test_zip_import_route_accepts_archive_content(self):
        payload = b"---\nname: web-zip\ndescription: Use this ZIP route test.\n---\nZIP body.\n"
        manifest = json.dumps({"app": "skills-mgr", "version": "1.0.0", "created": "2026-09-08T00:00:00Z", "skills": [{"name": "web-zip"}]}).encode()
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("manifest.json", manifest)
            zipped.writestr("skills/web-zip/SKILL.md", payload)
        request = urllib.request.Request(
            self.server.url + "api/import?filename=web-zip.zip",
            data=archive.getvalue(),
            method="PUT",
        )
        with urllib.request.urlopen(request) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())["imported"], ["web-zip"])
        self.assertIn("ZIP body.", self.server.httpd.store.get("web-zip")["body"])

    def test_full_import_query_flag_restores_full_archive_payload(self):
        source = Store(data_dir=Path(self._tmp.name) / "full-source")
        source.init_db()
        source.create("full-route", "Full route skill")
        source.create("full-trash", "Full route trash")
        source.remove("full-trash")
        (source.templates_dir / "route-template.md").write_text("# Route\n", encoding="utf-8")
        archive = source.export(full=True)
        target = Store(data_dir=Path(self._tmp.name) / "full-target")
        target.init_db()
        server = WebAppServer(target, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            request = urllib.request.Request(
                server.url + "api/import?filename=full.tar.gz&full=1",
                data=Path(archive).read_bytes(),
                method="PUT",
            )
            with urllib.request.urlopen(request) as response:
                payload = json.loads(response.read())
            self.assertEqual(payload["imported"], ["full-route"])
            self.assertEqual(len(target.trash_list()), 1)
            self.assertEqual(payload["restored_templates"], ["route-template.md"])
            self.assertTrue((target.templates_dir / "route-template.md").is_file())
        finally:
            server.shutdown()
            thread.join(timeout=5)

    def test_multipart_folder_import_matches_the_content_type_in_any_case(self):
        body = (b"--edge\r\n"
                b'Content-Disposition: form-data; name="files"; filename="cased-upload/SKILL.md"\r\n\r\n'
                b"---\nname: cased-upload\ndescription: Uploaded folder.\n---\nBody.\n"
                b"\r\n--edge--\r\n")
        status, raw, _ = self._request(
            "PUT", "/api/import", body=body,
            headers={"Content-Type": "Multipart/Form-Data; boundary=edge"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["imported"], ["cased-upload"])

    def test_localhost_bind_accepts_localhost_origin(self):
        local_store = Store(data_dir=self._tmp.name)
        local_store.init_db()
        local_server = WebAppServer(local_store, host="localhost", port=0)
        local_thread = threading.Thread(target=local_server.serve_forever, daemon=True)
        local_thread.start()
        try:
            local_server.httpd.store.create("localhost-demo", "Localhost demo")
            local_server.httpd.store.remove("localhost-demo")
            request = urllib.request.Request(
                local_server.url + "api/trash/purge",
                headers={"Origin": local_server.url.rstrip("/"), "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request) as response:
                self.assertEqual(response.status, 200)
        finally:
            local_server.shutdown()
            local_thread.join(timeout=5)

    def test_host_is_normalized_for_url_and_allowed_hosts(self):
        local_store = Store(data_dir=self._tmp.name)
        local_store.init_db()
        local_server = WebAppServer(local_store, host=" LOCALHOST ", port=0)
        try:
            port = local_server.port
            self.assertEqual(local_server.host, "localhost")
            self.assertEqual(local_server.url, f"http://localhost:{port}/")
            self.assertNotIn(f" LOCALHOST :{port}", local_server.httpd.allowed_hosts)
            self.assertIn(f"localhost:{port}", local_server.httpd.allowed_hosts)
        finally:
            local_server.httpd.server_close()

    def _traversal_victim(self, directory):
        """A skill folder at the path ``../../<directory>`` escapes to."""
        skills = self.server.httpd.store.skills_dir
        victim = Path(os.path.normpath(skills / ".." / ".." / directory))
        self.assertTrue(victim.is_relative_to(Path(self._tmp.name).resolve()), victim)
        victim.mkdir()
        self.addCleanup(shutil.rmtree, victim, True)
        (victim / "SKILL.md").write_text(
            f"---\nname: {directory}\ndescription: must not leak\n---\nsecret\n", encoding="utf-8")
        return victim

    def test_encoded_skill_traversal_is_rejected_before_delete(self):
        victim = self._traversal_victim("webapp-victim")
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/skills/{quote('../../webapp-victim', safe='')}?purge=1",
            method="DELETE",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request)
        self.assertEqual(ctx.exception.code, 400)
        self.assertTrue((victim / "SKILL.md").is_file())

    def test_encoded_skill_traversal_is_rejected_before_raw_read(self):
        self._traversal_victim("webapp-raw-victim")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get(f"/api/skills/{quote('../../webapp-raw-victim', safe='')}/raw")
        self.assertEqual(ctx.exception.code, 400)
        self.assertNotIn("secret", ctx.exception.read().decode("utf-8"))


class DoctorScopeEnrichmentSeamTests(unittest.TestCase):
    """`/api/doctor?scope=all` builds `scopes` and `duplicates` from one tree scan."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        env = mock.patch.dict(os.environ, {
            "HOME": self._tmp.name, "SKILLS_MANAGER_DATA": str(Path(self._tmp.name) / "data")})
        env.start()
        self.addCleanup(env.stop)

        data_dir = Path(self._tmp.name) / "data" / "skills-manager"
        (data_dir / "skills").mkdir(parents=True, mode=0o700)
        self.store = Store(data_dir)
        self.store.init_db()
        for index in range(6):
            skill = self.store.skills_dir / f"skill-{index:02d}"
            skill.mkdir()
            (skill / "SKILL.md").write_text(
                f"---\nname: skill-{index:02d}\ndescription: number {index}\n---\n\nbody\n",
                encoding="utf-8",
            )
        # A same-name copy in an agent scope, so `duplicates` is non-empty and a
        # silent drop of the section would be visible.
        duplicate = Path(self._tmp.name) / ".agents" / "skills" / "skill-03"
        duplicate.mkdir(parents=True)
        (duplicate / "SKILL.md").write_text(
            "---\nname: skill-03\ndescription: a different description\n---\n\nbody\n",
            encoding="utf-8",
        )
        self.store.resync()

        context.set_active_store(self.store)
        self.addCleanup(context.set_active_store, None)

    def test_enrichment_merges_once_and_reports_identical_values(self):
        from skillsmgr import scopes
        from skillsmgr import doctor

        calls = []
        real_list_all = scopes.list_all

        def counting():
            calls.append(1)
            return real_list_all()

        expected_scopes = scopes.list_scopes()
        expected_duplicates = scopes.find_duplicates()

        with unittest.mock.patch.object(scopes, "list_all", counting):
            report = doctor.doctor_report(self.store, "all")

        self.assertEqual(len(calls), 1, "the enrichment scanned the tree more than once")
        self.assertEqual(report["scopes"], expected_scopes)
        self.assertEqual(report["duplicates"], expected_duplicates)
        self.assertFalse([d for d in report.get("degraded", []) if d.get("section") == "scopes/duplicates"])
        # The section must be genuinely populated, so this cannot pass by
        # comparing two empty results.
        self.assertEqual([d["name"] for d in report["duplicates"]], ["skill-03"])
        self.assertTrue(report["scopes"])

    def test_a_failing_scan_still_reports_degraded_evidence(self):
        from skillsmgr import scopes
        from skillsmgr import doctor

        with unittest.mock.patch.object(
            scopes, "list_all", unittest.mock.Mock(side_effect=OSError("scan failed"))
        ):
            report = doctor.doctor_report(self.store, "all")

        self.assertEqual(report["scopes"], [])
        self.assertEqual(report["duplicates"], [])
        self.assertEqual(report["degraded"][0]["section"], "scopes/duplicates")
        self.assertIn("scan failed", report["degraded"][0]["reason"])


class RawRouteErrorContractTests(unittest.TestCase):
    """The raw route never answers with interpreter error text."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        data_dir = Path(self._tmp.name) / "data" / "skills-manager"
        (data_dir / "skills").mkdir(parents=True, mode=0o700)
        self.store = Store(data_dir)
        self.store.init_db()
        self.store.create("demo", "demo skill")

        self.server = WebAppServer(self.store, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.url = f"http://127.0.0.1:{self.server.httpd.server_port}"

    def _stop(self):
        self.server.shutdown()
        self.thread.join(timeout=5)

    def _get_raw(self):
        request = urllib.request.Request(f"{self.url}/api/skills/demo/raw", method="GET")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", "replace")

    def test_a_non_utf8_document_never_leaks_the_codec_message(self):
        document = self.store.skills_dir / "demo" / "SKILL.md"
        original = document.read_bytes()
        try:
            document.write_bytes(b"---\nname: demo\n---\n\ncaf\xe9 latin-1\n")
            status, body = self._get_raw()
            self.assertNotIn("codec can't decode", body)
            self.assertNotIn("UnicodeDecodeError", body)
            # A readable answer, either the tolerant text or a clean 404/400 --
            # what matters is that the interpreter's own wording never escapes.
            self.assertIn(status, (200, 400, 404))
            if status == 200:
                self.assertIn("caf", body)
        finally:
            document.write_bytes(original)

    def test_an_unreadable_document_is_not_an_unhandled_500(self):
        document = self.store.skills_dir / "demo" / "SKILL.md"
        original = document.read_bytes()
        try:
            document.write_bytes(b"---\nname: demo\n---\n\nbody\n")
            os.chmod(document, 0o000)
            status, body = self._get_raw()
            self.assertNotEqual(status, 500)
            self.assertNotIn("PermissionError", body)
        finally:
            os.chmod(document, 0o600)
            document.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
