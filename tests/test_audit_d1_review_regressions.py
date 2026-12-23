"""Partial index, broken layout, doctor repair and interrupted reads."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sneck import context, scopes
from sneck.read_flights import coalesced_read
from sneck.store import Store, StoreError, StoreLayoutError

MINIMAL_SKILLS_TABLE = """
CREATE TABLE skills (
  name TEXT PRIMARY KEY, status TEXT, description TEXT, body TEXT,
  category TEXT, license TEXT, version TEXT, disabled INTEGER,
  added_at TEXT, updated_at TEXT
);
"""


class ReviewTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.data_dir = self.root / "data"
        self._saved = {k: os.environ.get(k) for k in ("SNECK_DATA", "HOME")}
        self.addCleanup(self._restore)
        home = self.root / "home"
        home.mkdir(mode=0o700)
        os.environ["HOME"] = str(home)
        os.environ["SNECK_DATA"] = str(self.data_dir)
        self.store = Store()
        self.store.init_db()
        store_token = context.ACTIVE_STORE.set(self.store)
        self.addCleanup(context.ACTIVE_STORE.reset, store_token)

    def _restore(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def serve(self):
        from sneck.webapp import WebAppServer

        server = WebAppServer(self.store, port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return server

    def get(self, server, path):
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.port}{path}",
            headers={"Host": f"127.0.0.1:{server.port}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()


class PartialIndexTests(ReviewTestCase):
    def _skills_only_index(self) -> None:
        self.store.create("demo", "a demo skill")
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(self.store.db_path) + suffix).unlink(missing_ok=True)
        conn = sqlite3.connect(self.store.db_path)
        try:
            conn.executescript(MINIMAL_SKILLS_TABLE)
            conn.commit()
        finally:
            conn.close()

    def test_no_sqlite_error_text_reaches_the_client(self):
        self._skills_only_index()
        server = self.serve()
        for path in ("/api/history?limit=5", "/api/skills", "/api/stats", "/api/doctor"):
            with self.subTest(path=path):
                status, body = self.get(server, path)
                self.assertNotIn(b"no such table", body)
                self.assertNotIn(b"OperationalError", body)
                self.assertNotEqual(500, status)

    def test_it_is_a_clean_store_error_naming_the_repair(self):
        self._skills_only_index()
        with self.assertRaises(StoreError) as caught:
            self.store.history(limit=5)
        self.assertIn("db rebuild", str(caught.exception))

class WritePathLayoutTests(ReviewTestCase):
    def _break_skills_dir(self) -> None:
        shutil.rmtree(self.store.skills_dir)
        self.store.skills_dir.write_text("not a directory", encoding="utf-8")

    def test_every_write_fails_cleanly_without_interpreter_text(self):
        self._break_skills_dir()
        for label, call in (
            ("create", lambda: self.store.create("new-skill", "a skill")),
            ("remove", lambda: self.store.remove("demo")),
            ("resync", self.store.resync),
        ):
            with self.subTest(call=label):
                expected = StoreError if label == "remove" else StoreLayoutError
                with self.assertRaises(expected) as caught:
                    call()
                self.assertNotIn("cannot create directory below non-directory",
                                 str(caught.exception))

    def test_a_write_route_answers_with_the_same_status_as_a_read(self):
        self._break_skills_dir()
        server = self.serve()
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.port}/api/rebuild",
            data=b"{}",
            headers={"Host": f"127.0.0.1:{server.port}", "Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=20)
        self.assertEqual(404, caught.exception.code)
        self.assertNotIn(b"cannot create directory below non-directory", caught.exception.read())


class DanglingLayoutLinkTests(ReviewTestCase):
    def _make_dangling(self) -> None:
        self.store.create("demo", "a demo skill")
        shutil.rmtree(self.store.skills_dir)
        os.symlink(str(self.store.data_dir / "nowhere-at-all"), str(self.store.skills_dir))

    def test_every_read_names_the_path_rather_than_reporting_nothing_installed(self):
        self._make_dangling()
        for label, call in (
            ("list", self.store.list),
            ("search", lambda: self.store.search("x")),
            ("stats", self.store.stats),
            ("history", self.store.history),
            ("doctor", self.store.doctor),
            ("scopes", scopes.list_scopes),
        ):
            with self.subTest(read=label):
                with self.assertRaises(StoreLayoutError) as caught:
                    call()
                self.assertIn(str(self.store.skills_dir), str(caught.exception))

class DoctorRepairIsReadableTests(ReviewTestCase):
    def test_the_repair_line_names_the_command_a_user_can_run(self):
        self.store.create("demo", "a demo skill")
        self.store.db_path.unlink(missing_ok=True)
        report = self.store.doctor()
        self.assertTrue(report["repair"], "doctor reported drift with no repair guidance")
        self.assertTrue(
            any("db rebuild" in line for line in report["repair"]),
            f"the repair line does not name a command: {report['repair']}",
        )
        self.assertEqual("unindexed", report["db_integrity"])
        self.assertFalse(report["ok"])

    def test_the_cli_prints_it(self):
        script = (
            "import os, sys\n"
            f"os.environ['SNECK_DATA'] = {str(self.data_dir)!r}\n"
            f"sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r})\n"
            "from sneck.store import Store\n"
            "store = Store()\n"
            "store.init_db()\n"
            "store.create('demo', 'a demo skill')\n"
            "store.db_path.unlink(missing_ok=True)\n"
            "from sneck.cli import main\n"
            "sys.exit(main(['doctor']))\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            cwd=str(Path(__file__).resolve().parents[1]),
        )
        output = proc.stdout + proc.stderr
        self.assertIn(
            "db rebuild", output,
            f"the CLI never showed the repair it computed:\n{output}",
        )
        self.assertNotIn("database integrity check failed", output)

class CoalescedReadInterruptTests(unittest.TestCase):
    def test_the_next_caller_after_an_interrupt_still_reads(self):
        flights: dict = {}
        lock = threading.Lock()
        entered = threading.Event()
        results: list = []

        def interrupted():
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            coalesced_read(flights, lock, ("list",), interrupted)

        def read():
            entered.set()
            results.append(coalesced_read(flights, lock, ("list",), lambda: ["ok"]))

        worker = threading.Thread(target=read, daemon=True)
        worker.start()
        self.assertTrue(entered.wait(timeout=5))
        worker.join(timeout=5)
        self.assertFalse(worker.is_alive(), "the reader after an interrupt hung")
        self.assertEqual([["ok"]], results)


class ExportReadPurityTests(ReviewTestCase):
    def test_a_download_on_a_missing_data_dir_creates_nothing(self):
        shutil.rmtree(self.data_dir)
        server = self.serve()
        status, _ = self.get(server, "/api/export")
        self.assertEqual(200, status)
        created = sorted(p.name for p in self.data_dir.iterdir()) if self.data_dir.exists() else []
        self.assertEqual(
            [], created,
            f"GET /api/export created {created} in a data directory that did not exist",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
