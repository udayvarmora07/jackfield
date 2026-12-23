"""A read must not create, repair or hide the data layout."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sneck.store import (
    SkillNotFound,
    Store,
    StoreLayoutError,
)
from sneck.webapp import WebAppServer


class ReadPurityTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.data_dir = self.root / "data"
        self._saved_env = {
            key: os.environ.get(key)
            for key in ("SNECK_DATA", "XDG_DATA_HOME", "HOME")
        }
        self.addCleanup(self._restore_env)
        # Scope routes read the agent roots under HOME.
        home = self.root / "home"
        home.mkdir(mode=0o700)
        os.environ["HOME"] = str(home)

    def _restore_env(self):
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _store(self) -> Store:
        """A Store bound to the private root, without bootstrapping anything."""
        return Store(data_dir=self.data_dir)

    def seed(self, count: int = 3) -> Store:
        store = self._store()
        store.init_db()
        for i in range(count):
            store.create(f"demo-{i}", f"demo skill {i}")
        self.addCleanup(shutil.rmtree, self.data_dir, True)
        return store


class ReadDoesNotCreateTheLayoutTests(ReadPurityTestCase):
    def test_reads_of_a_missing_tree_report_nothing_and_create_nothing(self):
        store = self._store()
        self.assertEqual([], store.list())
        self.assertEqual([], store.search("anything"))
        self.assertEqual([], store.history())
        stats = store.stats()
        self.assertEqual((0, 0), (stats["total"], stats["active"]))
        store.doctor()
        with self.assertRaises(SkillNotFound):
            store.get("nothing-here")
        self.assertFalse(
            self.data_dir.exists(),
            "a read created the data directory; nothing was installed",
        )

    def test_a_get_over_http_creates_nothing(self):
        store = self._store()
        server = WebAppServer(store, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        for route in ("/api/skills", "/api/stats", "/api/trash", "/api/templates"):
            with self.subTest(route=route):
                request = urllib.request.Request(
                    f"http://127.0.0.1:{server.port}{route}",
                    headers={"Host": f"127.0.0.1:{server.port}"},
                )
                with urllib.request.urlopen(request, timeout=10) as response:
                    self.assertEqual(200, response.status)
                    json.loads(response.read())
        self.assertFalse(
            self.data_dir.exists(),
            "a GET created the data directory and its SQLite index",
        )


class BrokenLayoutIsReportedNotHiddenTests(ReadPurityTestCase):
    def _break_skills_dir(self) -> Store:
        store = self._store()
        store.init_db()
        self.addCleanup(shutil.rmtree, self.data_dir, True)
        shutil.rmtree(store.skills_dir)
        store.skills_dir.write_text("not a directory", encoding="utf-8")
        return store

    def test_reads_fail_with_a_repairable_layout_error(self):
        store = self._break_skills_dir()
        for label, call in (
            ("list", store.list),
            ("search", lambda: store.search("x")),
            ("get", lambda: store.get("anything")),
            ("stats", store.stats),
        ):
            with self.subTest(read=label):
                with self.assertRaises(StoreLayoutError) as caught:
                    call()
                message = str(caught.exception)
                self.assertIn(str(store.skills_dir), message)
                self.assertIn(
                    "mv", message,
                    "the error must name the fix, not only the condition",
                )
                self.assertNotIn("cannot create directory below non-directory", message)

    def test_every_broken_route_answers_the_same_status_and_shape(self):
        store = self._break_skills_dir()
        server = WebAppServer(store, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        seen = {}
        for route in ("/api/skills", "/api/stats", "/api/doctor", "/api/search?q=x",
                      "/api/scopes", "/api/trash", "/api/history"):
            with self.subTest(route=route):
                request = urllib.request.Request(
                    f"http://127.0.0.1:{server.port}{route}",
                    headers={"Host": f"127.0.0.1:{server.port}"},
                )
                try:
                    with urllib.request.urlopen(request, timeout=10) as response:
                        seen[route] = (response.status, response.read())
                except urllib.error.HTTPError as error:
                    seen[route] = (error.code, error.read())
        statuses = {route: status for route, (status, _) in seen.items()}
        self.assertEqual(
            {404}, set(statuses.values()),
            f"a broken layout must not answer a mixture of statuses: {statuses}",
        )
        for route, (status, body) in seen.items():
            with self.subTest(route=route):
                payload = json.loads(body)
                self.assertIn("error", payload)
                self.assertIn("skills", payload["error"])


class DeletedIndexTests(ReadPurityTestCase):
    def test_a_deleted_index_is_reported_not_silently_rebuilt_on_read(self):
        store = self.seed()
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(store.db_path) + suffix).unlink(missing_ok=True)
        self.assertEqual([], store.list())
        self.assertFalse(store.db_path.exists(), "a read rebuilt the index file")
        store.create("demo-9", "written after the index was removed")
        self.assertIn("demo-9", [row["name"] for row in store.list()])

if __name__ == "__main__":  # pragma: no cover
    unittest.main()