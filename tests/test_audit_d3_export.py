"""GET /api/export is a read: it must not grow the store."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from sneck.archive import ExportWriter
from sneck.store import Store
from sneck.webapp import WebAppServer


class ExportDownloadTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._saved = {k: os.environ.get(k) for k in ("SNECK_DATA", "HOME")}
        self.addCleanup(self._restore)
        home = Path(self._tmp.name) / "home"
        home.mkdir(mode=0o700)
        os.environ["HOME"] = str(home)
        self.store = Store(data_dir=Path(self._tmp.name) / "data")
        self.store.init_db()
        for index in range(3):
            self.store.create(f"demo-{index}", f"demo skill {index}", body="body text\n")
        self.server = WebAppServer(self.store, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)

    def _restore(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _get(self, path: str):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.server.port}{path}",
            headers={"Host": f"127.0.0.1:{self.server.port}"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, dict(response.headers), response.read()

    def _backups(self) -> list[Path]:
        if not self.store.backups_dir.is_dir():
            return []
        return sorted(p for p in self.store.backups_dir.iterdir() if p.is_file())

    def test_repeated_downloads_leave_nothing_in_backups(self):
        self.store.remove("demo-2")
        for path in ("/api/export", "/api/export", "/api/export?full=1"):
            with self.subTest(path=path):
                status, headers, body = self._get(path)
                self.assertEqual(200, status)
                self.assertTrue(body, "the download was empty")
                self.assertEqual(len(body), int(headers["Content-Length"]))
        self.assertEqual(
            [], self._backups(),
            "GET /api/export wrote archives into <data>/backups",
        )

    def test_the_download_is_a_real_archive_with_every_skill(self):
        import io
        import tarfile

        status, headers, body = self._get("/api/export")
        self.assertEqual(200, status)
        self.assertIn("attachment;", headers["Content-Disposition"])
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as tar:
            names = {m.name for m in tar.getmembers()}
        for index in range(3):
            self.assertIn(f"skills/demo-{index}/SKILL.md", names)

    def test_a_source_change_returns_a_conflict_instead_of_an_attachment(self):
        add_tree = ExportWriter.add_tree

        def move_after_capture(writer, prefix, root, **options):
            digest = add_tree(writer, prefix, root, **options)
            if prefix == "skills/demo-0":
                self.store.remove("demo-0")
            return digest

        with mock.patch.object(ExportWriter, "add_tree", move_after_capture):
            with self.assertRaises(urllib.error.HTTPError) as failure:
                self._get("/api/export?full=1")
        with failure.exception as response:
            self.assertEqual(response.code, 409)
            self.assertIsNone(response.headers.get("Content-Disposition"))
            self.assertEqual(json.load(response)["code"], "backup_source_changed")
        self.assertEqual([], self._backups())
        self.assertEqual(self._get("/api/export?full=1")[0], 200)

    def test_head_reports_the_length_without_a_body(self):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.server.port}/api/export",
            headers={"Host": f"127.0.0.1:{self.server.port}"},
            method="HEAD",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            self.assertEqual(200, response.status)
            self.assertGreater(int(response.headers["Content-Length"]), 0)
            self.assertEqual(b"", response.read())
        self.assertEqual([], self._backups())

class StoreExportDefaultDestinationTests(unittest.TestCase):
    def test_export_with_no_destination_still_lands_in_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(data_dir=Path(tmp) / "data")
            store.init_db()
            store.create("kept", "a skill the user asked to back up")
            archive = store.export()
            self.assertTrue(archive.is_file())
            self.assertEqual(store.backups_dir, archive.parent)
            self.assertTrue(archive.name.startswith("export-"))

if __name__ == "__main__":  # pragma: no cover
    unittest.main()
