"""Paging on GET /api/skills is opt-in; unsupported paging parameters are refused."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sneck.store import Store
from sneck.webapp import WebAppServer
from smoke_fixtures import start_server_thread


class PagingTests(unittest.TestCase):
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
        for index in range(12):
            self.store.create(f"skill-{index:02d}", f"demo skill {index}")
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
                return response.status, dict(response.headers), json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), json.loads(error.read())

    def test_limit_bounds_the_rows(self):
        status, _, rows = self.get("/api/skills?limit=5")
        self.assertEqual(200, status)
        self.assertEqual(5, len(rows))
        self.assertEqual("skill-00", rows[0]["name"])

    def test_offset_skips_rows(self):
        status, _, rows = self.get("/api/skills?offset=10")
        self.assertEqual(200, status)
        self.assertEqual(2, len(rows))
        self.assertEqual("skill-10", rows[0]["name"])

    def test_limit_and_offset_page_together(self):
        status, _, rows = self.get("/api/skills?limit=3&offset=4")
        self.assertEqual(200, status)
        self.assertEqual(["skill-04", "skill-05", "skill-06"],
                         [r["name"] for r in rows])

    def test_total_count_is_reported_and_is_the_unpaged_total(self):
        _, headers, _ = self.get("/api/skills?limit=2")
        self.assertEqual("12", headers["X-Total-Count"])
        _, headers, rows = self.get("/api/skills")
        self.assertEqual("12", headers["X-Total-Count"])
        self.assertEqual(12, len(rows))

    def test_an_offset_past_the_end_is_an_empty_page_not_an_error(self):
        status, _, rows = self.get("/api/skills?offset=999")
        self.assertEqual(200, status)
        self.assertEqual([], rows)

    def test_a_huge_offset_or_limit_is_handled_like_any_large_number(self):
        huge = "9" * 5000  # beyond CPython's 4,300-digit int() limit
        status, _, rows = self.get(f"/api/skills?offset={huge}")
        self.assertEqual((200, []), (status, rows))
        status, headers, rows = self.get(f"/api/skills?limit={huge}")
        self.assertEqual(200, status)
        self.assertEqual(int(headers["X-Total-Count"]), len(rows))
        status, _, rows = self.get("/api/skills?limit=" + "0" * 5000 + "3")
        self.assertEqual((200, 3), (status, len(rows)))

    def test_paging_works_on_every_scope(self):
        for query in ("", "&scope=global", "&scope=all"):
            with self.subTest(scope=query or "(default)"):
                _, headers, rows = self.get(f"/api/skills?limit=3{query}")
                self.assertEqual(3, len(rows))
                self.assertIn("X-Total-Count", headers)

    def test_paging_works_with_a_search_query(self):
        status, _, rows = self.get("/api/skills?q=skill&limit=4")
        self.assertEqual(200, status)
        self.assertEqual(4, len(rows))

    def test_an_unimplemented_paging_parameter_is_refused_not_ignored(self):
        for name in ("page", "per_page", "cursor", "before", "after", "start"):
            with self.subTest(param=name):
                status, _, payload = self.get(f"/api/skills?{name}=2")
                self.assertEqual(400, status, f"?{name}=2 was silently ignored")
                for word in (name, "limit", "offset"):
                    self.assertIn(word, payload["error"])

    def test_a_bad_limit_is_a_400(self):
        for value in ("abc", "-1", "0", "1.5"):
            with self.subTest(limit=value):
                status, _, _ = self.get(f"/api/skills?limit={value}")
                self.assertEqual(400, status)

if __name__ == "__main__":  # pragma: no cover
    unittest.main()