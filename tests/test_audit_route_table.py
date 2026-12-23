"""The web route table over real HTTP: status, body shape, error ``code`` and headers.

Every ``GET`` and ``POST`` route answers with the pinned status; a success
carries the keys that identify its branch, a failure the ``{"error", "code"}``
shape; the security headers are present on both; and near-miss paths stay
``unknown_endpoint``.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import http.client
import json
import os
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from sneck import webapp
from sneck.store import Store
from sneck.webapp import WebAppServer
from smoke_fixtures import start_server_thread

# The security header set every routed answer carries, errors included.
SECURITY_HEADERS = (
    "X-Content-Type-Options",
    "X-Frame-Options",
    "Referrer-Policy",
    "Cross-Origin-Resource-Policy",
    "Content-Security-Policy",
)

# --- GET routes ---------------------------------------------------------------
# (path, expected_status, expected_error_code_or_None, expected_body_kind,
#  keys_that_must_be_present)
#
# ``body_kind`` is "dict", "list" or "text".  ``keys`` is a subset assertion:
# it pins the fields that identify *which branch* answered, not every
# incidental field the branch happens to emit.
GET_ROUTES = (
    # -- root / workspace discovery ------------------------------------------
    ("/api/scopes", 200, None, "list", ()),
    ("/api/workspaces", 200, None, "dict", ("adapters", "model", "project")),
    ("/api/workspaces?project=/nope", 200, None, "dict", ("adapters", "model", "project")),
    ("/api/catalog", 200, None, "dict", ("profiles", "tags", "version")),
    ("/api/catalog/profiles/nope/preview", 404, "not_found", "dict", ("code", "error")),
    # -- the skill list, every scope/search/paging variant --------------------
    ("/api/skills", 200, None, "list", ()),
    ("/api/skills?scope=global", 200, None, "list", ()),
    ("/api/skills?scope=all", 200, None, "list", ()),
    ("/api/skills?scope=claude-code", 200, None, "list", ()),
    ("/api/skills?q=demo", 200, None, "list", ()),
    ("/api/skills?scope=all&q=demo", 200, None, "list", ()),
    ("/api/skills?limit=1", 200, None, "list", ()),
    ("/api/skills?offset=99", 200, None, "list", ()),
    ("/api/skills?limit=abc", 400, "bad_request", "dict", ("code", "error")),
    ("/api/skills?limit=0", 400, "bad_request", "dict", ("code", "error")),
    ("/api/skills?page=2", 400, "bad_request", "dict", ("code", "error")),
    # -- one skill: detail and raw -------------------------------------------
    ("/api/skills/demo", 200, None, "dict", ("name", "body", "path", "tokens")),
    ("/api/skills/nope", 404, "not_found", "dict", ("code", "error")),
    ("/api/skills/demo/raw", 200, None, "text", ()),
    ("/api/skills/nope/raw", 404, "not_found", "dict", ("code", "error")),
    # -- search ---------------------------------------------------------------
    ("/api/search", 200, None, "list", ()),
    ("/api/search?q=demo", 200, None, "list", ()),
    ("/api/search?q=demo&scope=all", 200, None, "list", ()),
    ("/api/search?q=demo&scope=global", 200, None, "list", ()),
    ("/api/search?q=demo&scope=claude-code", 200, None, "list", ()),
    ("/api/search?q=" + "x" * 400, 400, "bad_request", "dict", ("code", "error")),
    ("/api/search?q=*a*b*c*d*e*f*g*h*i*j*k*l*", 400, "bad_request", "dict", ("code", "error")),
    # -- trash / templates / history -----------------------------------------
    ("/api/trash", 200, None, "list", ()),
    ("/api/templates", 200, None, "dict", ("templates",)),
    ("/api/history", 200, None, "list", ()),
    ("/api/history?limit=abc", 400, "bad_request", "dict", ("code", "error")),
    ("/api/history?name=demo&snapshots=1", 200, None, "dict", ("name", "scope", "snapshots")),
    ("/api/history?name=demo&snapshots=1&scope=global", 200, None, "dict",
     ("name", "scope", "snapshots")),
    # -- stats / tokens ------------------------------------------------------
    ("/api/stats", 200, None, "dict",
     ("scopes", "all_total", "all_tokens", "window", "window_tokens", "largest", "about")),
    ("/api/stats?window=gpt-5", 200, None, "dict", ("window", "window_tokens")),
    ("/api/stats?window=bogus", 400, "bad_request", "dict", ("code", "error")),
    ("/api/tokens", 200, None, "dict", ("total_tokens", "count", "window", "pct_window")),
    ("/api/tokens?text=hello", 200, None, "dict", ("tokens", "chars", "lines")),
    ("/api/tokens?name=demo", 200, None, "dict", ("tokens", "chars", "lines")),
    ("/api/tokens?name=demo&scope=global", 200, None, "dict", ("tokens", "chars", "lines")),
    ("/api/tokens?name=nope", 404, "not_found", "dict", ("code", "error")),
    ("/api/tokens?scope=global", 200, None, "dict", ("total_tokens", "count")),
    ("/api/tokens?scope=claude-code", 200, None, "dict", ("total_tokens", "count")),
    ("/api/tokens?window=bogus", 400, "bad_request", "dict", ("code", "error")),
    # -- doctor --------------------------------------------------------------
    ("/api/doctor", 200, None, "dict", ("data_dir", "db_integrity", "conflicting_documents")),
    ("/api/doctor?scope=all", 200, None, "dict", ("scopes", "duplicates")),
    ("/api/doctor?scope=all&hygiene=1", 200, None, "dict", ("hygiene",)),
    ("/api/doctor?explain=bogus", 200, None, "dict", ("explain",)),
    ("/api/doctor?explain=claude-code&project=/nope", 200, None, "dict", ("explain",)),
    # -- export --------------------------------------------------------------
    ("/api/export", 200, None, "text", ()),
    ("/api/export?full=1", 200, None, "text", ()),
    ("/api/export?scope=claude-code", 400, "bad_request", "dict", ("code", "error")),
    # -- source updates (the already-extracted guard, kept as the precedent) --
    ("/api/source-updates/snapshots?name=demo&scope=global", 200, None, "dict",
     ("name", "scope", "snapshots")),
    ("/api/source-updates/reviews/deadbeef", 400, "invalid-review-id", "dict",
     ("code", "error")),
    # -- unrouted ------------------------------------------------------------
    ("/api/nope", 404, "unknown_endpoint", "dict", ("code", "error")),
)

# Every one of these must keep answering unknown_endpoint.  A route
# table that matches a prefix, or an entry copied with the wrong segment
# count, turns one of these into a 200.
GET_UNROUTED = (
    "/api/skill", "/api/skillsx", "/api/searchx", "/api/doctorx", "/api/tokensx",
    "/api/trashx", "/api/scopes/extra", "/api/stats/extra", "/api/history/extra",
    "/api/export/extra", "/api/workspaces/extra", "/api/templates/example/extra",
    "/api/resync/extra", "/api/rebuild/extra", "/api/search/extra",
    "/api/validate/extra", "/api/skills/demo/bogus", "/api/trash/x/y/z",
    "/api/catalog/profiles/nope", "/api/catalog/profiles/nope/preview/extra",
)

# POST bodies rejected for shape.  ``code`` is pinned because these
# are the branches that decide whether a request is refused or coerced.
POST_ROUTES = (
    ("/api/sync", {"name": ""}, 400, "bad_request"),
    ("/api/sync", {"name": 5}, 400, "bad_request"),
    ("/api/sync", {"name": "demo", "to_scopes": "global"}, 400, "bad_request"),
    ("/api/sync", {"name": "demo", "to_scopes": [7]}, 400, "bad_request"),
    ("/api/install", {"source": 7}, 400, "bad_request"),
    ("/api/install", {"source": ""}, 400, "bad_request"),
    ("/api/install", {}, 400, "bad_request"),
    ("/api/install", {"source": "o/r", "runner": "uvx"}, 400, "bad_request"),
    ("/api/install", {"source": "o/r", "runner": "bogus"}, 400, "bad_request"),
    ("/api/install", {"source": "o/r", "runner": 7}, 400, "bad_request"),
    # A browse request is refused locally, without a network round trip: the
    # leaderboard route needs a project token a laptop binary cannot mint.
    ("/api/install", {"browse": True}, 400, "bad_request"),
    ("/api/skills", {"description": "no name"}, 400, "bad_request"),
    ("/api/skills", {"name": "x"}, 400, "bad_request"),
    ("/api/skills", {"name": 7, "description": "d"}, 400, "bad_request"),
    ("/api/skills/nope/disable", None, 404, "not_found"),
    ("/api/skills/nope/bogus", None, 404, "unknown_endpoint"),
    ("/api/templates", {"name": ""}, 400, "bad_request"),
    ("/api/templates", {"name": "t", "body": 7}, 400, "bad_request"),
    ("/api/validate", {"name": ""}, 400, "bad_request"),
    ("/api/validate", {"name": "demo", "scope": "  "}, 400, "bad_request"),
    ("/api/validate", {"name": "nope"}, 404, "not_found"),
    ("/api/batch/preview", {"operation": "bogus"}, 400, "bad_request"),
    ("/api/batch/preview", {"operation": "sync"}, 400, "bad_request"),
    ("/api/catalog/tags", {"names": "x", "tags": []}, 400, "bad_request"),
    ("/api/catalog/profiles", {"name": 7}, 400, "bad_request"),
    ("/api/nope", None, 404, "unknown_endpoint"),
    ("/api/trash", None, 404, "unknown_endpoint"),
)

POST_UNROUTED = (
    ("/api/syncx", {"name": "demo"}),
    ("/api/installx", {"source": "o/r"}),
    ("/api/skills/demo/reset", None),
    ("/api/trash/purge/extra", None),
    ("/api/trash/demo/extra", None),
    ("/api/validatex", {"name": "demo"}),
    ("/api/resyncx", None),
    ("/api/rebuildx", None),
    ("/api/templatesx", {"name": "t"}),
)


class RouteTableTestCase(unittest.TestCase):
    """Serve a real server over a hermetic data dir and isolated ``HOME``."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._saved = {key: os.environ.get(key) for key in ("SNECK_DATA", "HOME")}
        self.addCleanup(self._restore_env)
        home = Path(self._tmp.name) / "home"
        home.mkdir(mode=0o700)
        os.environ["HOME"] = str(home)
        os.environ["SNECK_DATA"] = str(Path(self._tmp.name) / "data")
        self.store = Store()
        self.store.init_db()
        self.store.create("demo", "A demo skill for route characterisation.",
                          body="Hello.\n\n## Section\n\nBody text.")
        self.server = WebAppServer(self.store, port=0)
        self.port = self.server.port
        self._thread = start_server_thread(self.server)
        self.addCleanup(self._thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def _restore_env(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    # -- request helpers -----------------------------------------------------

    def request(self, method, path, body=None, headers=None):
        """Return ``(status, raw_body, headers)``; an HTTPError is not raised."""
        request_headers = {"Host": f"127.0.0.1:{self.port}"}
        request_headers.update(headers or {})
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        elif method == "POST":
            # A bodyless POST still declares JSON, as the UI does.
            request_headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data, headers=request_headers, method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return response.status, response.read(), dict(response.headers)
        except urllib.error.HTTPError as error:
            return error.code, error.read(), dict(error.headers)

    def raw_request(self, method, path, headers, body=None):
        """Issue a request urllib would rewrite -- needed for a custom ``Host``."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            connection.close()

    # -- assertions ----------------------------------------------------------

    def assert_json_shape(self, raw, kind, required, where):
        self.assertTrue(
            all(header in self._last_headers for header in SECURITY_HEADERS),
            f"{where}: missing a security header in {sorted(self._last_headers)}",
        )
        if kind == "text":
            return None
        try:
            payload = json.loads(raw)
        except ValueError:
            self.fail(f"{where}: body is not JSON: {raw[:200]!r}")
        if kind == "list":
            self.assertIsInstance(payload, list, f"{where}: expected a list")
        else:
            self.assertIsInstance(payload, dict, f"{where}: expected an object")
            missing = [key for key in required if key not in payload]
            self.assertEqual(missing, [], f"{where}: missing keys {missing}")
        return payload

    # -- GET -----------------------------------------------------------------

    def test_every_get_route_answers_its_status_and_shape(self):
        for path, status, code, kind, required in GET_ROUTES:
            with self.subTest(path=path):
                got_status, raw, headers = self.request("GET", path)
                self._last_headers = headers
                self.assertEqual(got_status, status, f"GET {path} status")
                payload = self.assert_json_shape(raw, kind, required, f"GET {path}")
                if code is not None:
                    self.assertIsInstance(payload, dict, f"GET {path}: error body")
                    self.assertEqual(payload.get("code"), code, f"GET {path} code")
                    self.assertIn("error", payload, f"GET {path}: error message")

    def test_get_near_miss_paths_stay_unrouted(self):
        """A route table must not match more than the path it names."""
        for path in GET_UNROUTED:
            with self.subTest(path=path):
                status, raw, headers = self.request("GET", path)
                self._last_headers = headers
                self.assertEqual(status, 404, f"GET {path} status")
                payload = self.assert_json_shape(raw, "dict", ("code", "error"), f"GET {path}")
                self.assertEqual(payload["code"], "unknown_endpoint", f"GET {path} code")

    # -- POST ----------------------------------------------------------------

    def test_every_post_route_answers_its_status_and_code(self):
        for path, body, status, code in POST_ROUTES:
            with self.subTest(path=path, body=body):
                got_status, raw, headers = self.request("POST", path, body)
                self._last_headers = headers
                self.assertEqual(got_status, status, f"POST {path} {body} status")
                payload = self.assert_json_shape(raw, "dict", ("code", "error"), f"POST {path}")
                self.assertEqual(payload.get("code"), code, f"POST {path} {body} code")

    def test_post_near_miss_paths_stay_unrouted(self):
        for path, body in POST_UNROUTED:
            with self.subTest(path=path):
                status, raw, headers = self.request("POST", path, body)
                self._last_headers = headers
                self.assertEqual(status, 404, f"POST {path} status")
                payload = self.assert_json_shape(raw, "dict", ("code", "error"), f"POST {path}")
                self.assertEqual(payload["code"], "unknown_endpoint", f"POST {path} code")

    def test_a_refusal_arrives_when_a_large_body_goes_unread(self):
        """Closing on unread input reset the connection ahead of the answer."""
        own = f"127.0.0.1:{self.port}"
        body = b"x" * 4_000_000
        for method, path, host, ctype, status in (
            ("POST", "/api/installx", own, "application/json", 404),
            ("POST", "/api/install", own, "text/plain", 415),
            ("POST", "/api/install", "attacker.example", "application/json", 403),
            ("PUT", "/api/nowhere", own, "application/json", 404),
        ):
            with self.subTest(method=method, path=path, status=status):
                got, _, _ = self.raw_request(
                    method, path, {"Host": host, "Content-Type": ctype}, body)
                self.assertEqual(got, status)

    def test_a_body_that_never_arrives_does_not_hold_the_connection(self):
        head = (f"POST /api/installx HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                "Content-Type: application/json\r\nContent-Length: 1000\r\n\r\n")
        with mock.patch.object(webapp, "DRAIN_SECONDS", 0.2):
            with socket.create_connection(("127.0.0.1", self.port), timeout=10) as client:
                client.sendall(head.encode("ascii"))
                reply = b""
                while chunk := client.recv(65536):
                    reply += chunk
        self.assertIn(b" 404 ", reply.split(b"\r\n", 1)[0])

    def test_post_success_shapes(self):
        """The success bodies, which the error tables above cannot reach."""
        expected = (
            ("POST", "/api/install", {"source": "o/r"}, 200,
             ("command", "runner", "source", "executed")),
            ("POST", "/api/rebuild", None, 200, ("added", "updated", "removed")),
            ("POST", "/api/resync", None, 200, ("added", "updated", "removed")),
            ("POST", "/api/validate", {"name": "demo"}, 200, ("valid", "issues")),
            ("POST", "/api/trash/purge", None, 200, ("purged",)),
        )
        for method, path, body, status, required in expected:
            with self.subTest(path=path):
                got_status, raw, headers = self.request(method, path, body)
                self._last_headers = headers
                self.assertEqual(got_status, status, f"{method} {path} status")
                self.assert_json_shape(raw, "dict", required, f"{method} {path}")

    def test_install_preview_is_not_executed(self):
        """A preview request never runs the runner."""
        status, raw, _ = self.request("POST", "/api/install", {"source": "o/r"})
        self.assertEqual(status, 200)
        payload = json.loads(raw)
        self.assertEqual(payload["command"], "npx skills add o/r -g")
        self.assertIs(payload["executed"], False)

    def test_skill_toggle_lifecycle_routes(self):
        status, raw, _ = self.request(
            "POST", "/api/skills",
            {"name": "toggled", "description": "A skill to toggle."},
        )
        self.assertEqual(status, 201)
        for verb, key in (("disable", "disable"), ("enable", "enable")):
            with self.subTest(verb=verb):
                status, raw, _ = self.request("POST", f"/api/skills/toggled/{verb}")
                self.assertEqual(status, 200)
                payload = json.loads(raw)
                self.assertEqual(payload, {"name": "toggled", key: True})

    def test_trash_restore_without_a_snapshot(self):
        status, raw, _ = self.request("POST", "/api/skills",
                                      {"name": "restorable", "description": "To trash."})
        self.assertEqual(status, 201)
        self.request("DELETE", "/api/skills/restorable")
        status, raw, _ = self.request("GET", "/api/trash")
        self.assertEqual(status, 200)
        self.assertIn("restorable", [row["name"] for row in json.loads(raw)])
        status, raw, _ = self.request("POST", "/api/trash/restorable")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["name"], "restorable")

    def test_trash_restore_selects_the_requested_global_copy(self):
        name = "restorable"
        self.store.create(name, "Older fixture.", body="Older version.")
        older = self.store.remove(name)["trash_path"]
        self.store.create(name, "Newer fixture.", body="Newer version.")
        newer = self.store.remove(name)["trash_path"]
        os.utime(older, (1_700_000_000, 1_700_000_000))
        os.utime(newer, (1_700_000_060, 1_700_000_060))

        endpoint = f"/api/trash/{name}?scope=global"
        status, _, _ = self.request("POST", endpoint, {"trash_path": older})
        self.assertEqual(status, 200)
        self.assertIn("Older version.", (self.store.skills_dir / name / "SKILL.md").read_text())
        self.assertFalse(Path(older).exists())
        self.assertTrue(Path(newer).exists())
        self.store.remove(name)
        self.assertEqual(self.request("POST", endpoint, {"trash_path": str(Path(older).with_name("missing"))})[0], 400)
        self.assertTrue(Path(newer).exists())
        self.assertFalse((self.store.skills_dir / name).exists())

    def test_trash_restore_accepts_a_skill_named_purge(self):
        self.store.create("purge", "Use this fixture to verify recovery.")
        selected = self.store.remove("purge")["trash_path"]
        other = self.store.remove("demo")["trash_path"]
        status, raw, _ = self.request("POST", "/api/trash/purge?scope=global", {"trash_path": selected})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["name"], "purge")
        self.assertTrue(Path(other).exists())
        self.assertTrue((self.store.skills_dir / "purge" / "SKILL.md").is_file())

    def test_purge_path_with_a_body_but_no_scope_restores_and_never_empties(self):
        # A documented restore body without ?scope= must not empty the trash.
        self.store.create("purge", "Use this fixture to verify recovery.")
        selected = self.store.remove("purge")["trash_path"]
        other = self.store.remove("demo")["trash_path"]
        status, raw, _ = self.request("POST", "/api/trash/purge", {"trash_path": selected})
        self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(raw)["name"], "purge")
        self.assertTrue(Path(other).exists())
        status, raw, _ = self.request("POST", "/api/trash/purge", {"unexpected": True})
        self.assertEqual(status, 400, raw)
        self.assertTrue(Path(other).exists())

    # -- boundaries that are not the route table's business ------------------

    def test_a_read_with_a_foreign_host_is_403_not_a_silent_success(self):
        """The request policy guards ``GET`` as well as mutations."""
        status, raw, headers = self.raw_request(
            "GET", "/api/skills", {"Host": "evil.example"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["code"], "forbidden")
        for header in SECURITY_HEADERS:
            self.assertIn(header, headers)

    def test_head_mirrors_get_with_the_body_suppressed(self):
        """``HEAD`` answers with the ``GET`` headers and no body."""
        status, raw, headers = self.request("HEAD", "/api/skills")
        self.assertEqual(status, 200)
        self.assertEqual(raw, b"")
        get_status, get_raw, get_headers = self.request("GET", "/api/skills")
        self.assertEqual(headers.get("Content-Length"),
                         get_headers.get("Content-Length"))
        self.assertEqual(len(raw), 0)
        self.assertGreater(len(get_raw), 0)
        for header in SECURITY_HEADERS:
            self.assertIn(header, headers)

    def test_options_and_trace_are_json_405_with_allow_and_security_headers(self):
        for verb in ("OPTIONS", "TRACE"):
            with self.subTest(verb=verb):
                status, raw, headers = self.request(verb, "/api/skills")
                self.assertEqual(status, 405)
                self.assertEqual(headers.get("Allow"),
                                 "GET, HEAD, POST, PATCH, PUT, DELETE")
                self.assertEqual(json.loads(raw)["error"], "method not allowed")
                for header in SECURITY_HEADERS:
                    self.assertIn(header, headers)

    def test_doctor_explain_nests_its_own_report(self):
        """``explain`` is nested under the ordinary Doctor payload."""
        status, raw, _ = self.request("GET", "/api/doctor?explain=bogus")
        self.assertEqual(status, 200)
        report = json.loads(raw)["explain"]
        self.assertEqual(report["resolution"], "unknown-consumer")
        self.assertIn("known_consumers", report)
        # The diagnostic writes nothing and never claims a persisted winner.
        self.assertIs(report["read_only"], True)
        self.assertIs(report["persists_nothing"], True)
        self.assertEqual(report["effective_state"], "unresolved")

        status, raw, _ = self.request(
            "GET", "/api/doctor?explain=claude-code&project=/nope")
        self.assertEqual(status, 200)
        report = json.loads(raw)["explain"]
        self.assertEqual(report["resolution"], "missing-project")

    def test_a_get_does_not_create_anything_on_disk(self):
        """Reads create, change and remove no file or directory."""
        data_dir = Path(os.environ["SNECK_DATA"])

        def snapshot():
            return {path.relative_to(data_dir).as_posix(): path.is_file() and path.read_bytes()
                    for path in data_dir.rglob("*")}

        before = snapshot()
        self.assertTrue(before)
        for path in ("/api/skills", "/api/stats", "/api/doctor", "/api/history",
                     "/api/tokens", "/api/trash", "/api/search?q=demo"):
            self.assertEqual(self.request("GET", path)[0], 200, path)
        after = snapshot()
        self.assertEqual(sorted(before), sorted(after))
        self.assertEqual([name for name in before if before[name] != after[name]], [])


if __name__ == "__main__":
    unittest.main()
