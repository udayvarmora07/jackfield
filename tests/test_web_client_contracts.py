"""The client contract a local, non-browser integration (an editor extension) needs.

The server is loopback-only with no authentication and advertises no CORS: a
client must call it from its own process (no browser origin headers), and a
cross-origin browser request stays rejected.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import http.client
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sneck.store import Store, StoreError
from sneck.webapp import WebAppServer


class LocalClientContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls._old_data = os.environ.get("SNECK_DATA")
        cls._old_home = os.environ.get("HOME")
        os.environ["SNECK_DATA"] = cls.tmp.name
        # HOME too: scope-aware routes read the agent folders under it.
        cls._home = tempfile.TemporaryDirectory()
        os.environ["HOME"] = cls._home.name
        cls.store = Store()
        cls.store.init_db()
        cls.store.create("demo", "Use this when demoing the client contract")
        cls.server = WebAppServer(cls.store, port=0)
        cls.port = cls.server.httpd.server_port
        cls.url = f"http://127.0.0.1:{cls.port}"
        cls._thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls._thread.join(timeout=5)
        cls.server.httpd.server_close()
        cls._home.cleanup()
        cls.tmp.cleanup()
        if cls._old_data is None:
            os.environ.pop("SNECK_DATA", None)
        else:
            os.environ["SNECK_DATA"] = cls._old_data
        if cls._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = cls._old_home

    @classmethod
    def call(cls, method: str, path: str, *, body=None, headers=None):
        """Issue a request the way a local non-browser client would."""
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request_headers = {"Content-Type": "application/json"} if data else {}
        request_headers.update(headers or {})
        request = urllib.request.Request(
            cls.url + path, data=data, headers=request_headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, cls._decode(response.read())
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, cls._decode(exc.read())

    @staticmethod
    def _decode(raw: bytes):
        """Return parsed JSON when the endpoint serves JSON, else the text."""
        if not raw:
            return None
        text = raw.decode("utf-8")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    # ---------------------------------------------------------- reads

    def test_raw_document_is_plain_text_for_an_editor_buffer(self):
        status, text = self.call("GET", "/api/skills/demo/raw")
        self.assertEqual(status, 200)
        self.assertIsInstance(text, str)
        self.assertIn("Use this when demoing", text)

    def test_skill_json_carries_the_fields_an_extension_needs(self):
        status, record = self.call("GET", "/api/skills/demo")
        self.assertEqual(status, 200)
        for field in ("name", "description", "body", "path", "disabled",
                      "category", "version", "license"):
            self.assertIn(field, record)

    # ------------------------------------------------------- mutations

    def test_header_absent_mutation_is_allowed_by_design(self):
        """The extension-host path: no Origin/Referer/Sec-Fetch-Site headers."""
        status, created = self.call(
            "POST", "/api/skills",
            body={"name": "from-client", "description": "Use this when testing clients"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["name"], "from-client")
        status, edited = self.call(
            "PATCH", "/api/skills/from-client",
            body={"description": "Use this when testing edited clients"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(edited, {"name": "from-client", "changed": True})
        # The edit is observable through the read endpoint the extension uses.
        status, record = self.call("GET", "/api/skills/from-client")
        self.assertEqual(status, 200)
        self.assertEqual(record["description"], "Use this when testing edited clients")
        status, removed = self.call("DELETE", "/api/skills/from-client")
        self.assertEqual(status, 200)
        self.assertEqual(removed["action"], "trashed")

    def _raw_request(self, method: str, path: str, headers: dict, body: bytes | None = None):
        """Send exact headers (urllib rewrites ``Host``, so use http.client)."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read().decode("utf-8")
            try:
                return response.status, json.loads(raw)
            except json.JSONDecodeError:
                return response.status, raw
        finally:
            connection.close()

    def test_localhost_host_header_is_accepted_for_a_loopback_bind(self):
        """``localhost:<port>`` is an accepted alias of the loopback bind."""
        status, payload = self._raw_request(
            "GET", "/api/scopes", {"Host": f"localhost:{self.port}"},
        )
        self.assertEqual(status, 200, payload)

    def test_localhost_alias_does_not_relax_origin_or_other_hosts(self):
        """The alias is exactly ``localhost:<port>``: no wildcard, no other port."""
        for host in (f"localhost:{self.port + 1}", "localhost", f"sub.localhost:{self.port}",
                     f"localhost.evil.example:{self.port}"):
            status, payload = self._raw_request("GET", "/api/scopes", {"Host": host})
            self.assertEqual(status, 403, host)
            self.assertIn("invalid Host header", payload["error"])
        status, payload = self._raw_request(
            "POST", "/api/skills",
            {"Host": f"localhost:{self.port}", "Origin": "http://evil.example",
             "Content-Type": "application/json"},
            json.dumps({"name": "nope", "description": "Use this when probing"}).encode(),
        )
        self.assertEqual(status, 403)

    def test_fetch_metadata_variants_are_all_rejected(self):
        """Case and surrounding whitespace do not get a cross-site value through."""
        # A newline cannot be sent at all: http.client rejects it as an illegal
        # header value, so it is a client limitation rather than a server case.
        for value in ("cross-site", "cross-site ", " cross-site", "CROSS-SITE",
                      "Cross-Site\t"):
            with self.subTest(value=value):
                status, payload = self.call(
                    "GET", "/api/skills",
                    headers={"Sec-Fetch-Site": value},
                )
                self.assertEqual(
                    status, 403,
                    f"Sec-Fetch-Site={value!r} was not rejected",
                )
                self.assertIn("error", payload)

    def test_same_origin_fetch_metadata_is_still_allowed(self):
        for value in ("same-origin", "none", "same-site"):
            with self.subTest(value=value):
                status, _ = self.call("GET", "/api/skills",
                                      headers={"Sec-Fetch-Site": value})
                self.assertEqual(status, 200)

    def test_no_cors_headers_are_advertised(self):
        request = urllib.request.Request(self.url + "/api/stats")
        with urllib.request.urlopen(request, timeout=10) as response:
            headers = {key.lower(): value for key, value in response.headers.items()}
        self.assertNotIn("access-control-allow-origin", headers)
        self.assertNotIn("access-control-allow-methods", headers)

    def test_client_can_verify_the_server_identity_before_trusting_it(self):
        """With no health endpoint, a client recognises the server by this payload."""
        status, stats = self.call("GET", "/api/stats")
        self.assertEqual(status, 200)
        for field in ("total", "disabled", "trashed", "size_bytes", "categories"):
            self.assertIn(field, stats)


class ServerBindingContractTests(unittest.TestCase):
    """The extension depends on the loopback-only binding staying true."""

    def test_non_loopback_bind_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(data_dir=Path(tmp) / "data")
            store.init_db()
            with self.assertRaises(StoreError) as caught:
                WebAppServer(store, host="0.0.0.0", port=0)
            self.assertIn("loopback", str(caught.exception))

    def test_default_bind_is_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(data_dir=Path(tmp) / "data")
            store.init_db()
            server = WebAppServer(store, port=0)
            try:
                self.assertEqual(server.host, "127.0.0.1")
                self.assertTrue(server.url.startswith("http://127.0.0.1:"))
                self.assertEqual(server.httpd.server_address[0], "127.0.0.1")
            finally:
                server.httpd.server_close()


if __name__ == "__main__":
    unittest.main()
