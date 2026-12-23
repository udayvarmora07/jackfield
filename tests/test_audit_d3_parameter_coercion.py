"""Bad numeric and scope parameters are rejected, not guessed at."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from sneck.store import Store
from sneck.webapp import WebAppServer
from smoke_fixtures import start_server_thread


class RouteTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._saved = {k: os.environ.get(k) for k in ("SNECK_DATA", "HOME")}
        self.addCleanup(self._restore)
        home = Path(self._tmp.name) / "home"
        home.mkdir(mode=0o700)
        os.environ["HOME"] = str(home)
        os.environ["SNECK_DATA"] = str(Path(self._tmp.name) / "data")
        self.store = Store()
        self.store.init_db()
        self.store.create("demo", "a demo skill")
        self.server = WebAppServer(self.store, port=0)
        start_server_thread(self.server)
        self.addCleanup(self.server.shutdown)

    def _restore(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def get(self, path):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.server.port}{path}",
            headers={"Host": f"127.0.0.1:{self.server.port}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def post(self, path, payload):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.server.port}{path}",
            data=json.dumps(payload).encode(),
            headers={
                "Host": f"127.0.0.1:{self.server.port}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()


class NumericParameterTests(RouteTestCase):
    BAD = ("abc", "1.5", "", " ", "1e3", "0x10", "NaN", "١٢٣", "9,9")

    def test_history_limit_rejects_an_unparseable_value(self):
        for value in self.BAD:
            with self.subTest(limit=value):
                status, body = self.get(
                    f"/api/history?limit={quote(value, safe='')}"
                )
                self.assertEqual(400, status, f"limit={value!r} was silently ignored")
                self.assertIn("limit", json.loads(body)["error"])

    def test_a_valid_limit_still_works(self):
        for value in ("1", "5", "1000"):
            with self.subTest(limit=value):
                status, body = self.get(f"/api/history?limit={value}")
                self.assertEqual(200, status)
                self.assertIsInstance(json.loads(body), list)

    def test_a_known_window_still_works(self):
        for query, window in (("", "claude"), ("?window=claude", "claude"),
                              ("?window=gpt-5", "gpt-5"), ("?window=gemini", "gemini")):
            with self.subTest(query=query):
                status, body = self.get(f"/api/tokens{query}")
                self.assertEqual(200, status)
                self.assertEqual(window, json.loads(body)["window"])

class ScopeParameterTests(RouteTestCase):
    def test_a_non_string_from_scope_is_rejected(self):
        status, body = self.post(
            "/api/sync", {"name": "demo", "from_scope": 7, "to_scopes": ["agents"]}
        )
        self.assertEqual(400, status)

    def test_an_empty_or_blank_scope_is_rejected(self):
        for value in ("", "   "):
            with self.subTest(scope=value):
                status, _ = self.post(
                    "/api/sync", {"name": "demo", "from_scope": "global", "to_scopes": [value]}
                )
                self.assertEqual(400, status)

    def test_an_unknown_but_well_formed_scope_is_still_reported_as_skipped(self):
        status, body = self.post(
            "/api/sync", {"name": "demo", "from_scope": "global", "to_scopes": ["no-such-scope"]}
        )
        self.assertEqual(200, status)
        self.assertEqual(
            [{"scope": "no-such-scope", "reason": "unknown scope"}],
            json.loads(body)["skipped"],
        )

    def test_the_batch_plan_validates_the_same_way(self):
        status, body = self.post(
            "/api/batch/preview",
            {
                "operation": "sync",
                "targets": [{"name": "demo", "scope": "global"}],
                "to_scopes": [123],
            },
        )
        self.assertEqual(400, status)
        self.assertIn("to_scopes", json.loads(body)["error"])

if __name__ == "__main__":  # pragma: no cover
    unittest.main()