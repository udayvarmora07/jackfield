"""An unsafe upload part rejects the whole upload before anything is installed."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from sneck.store import Store, StoreError
from sneck.web_upload import staged_single_skill, upload_folder
from sneck.webapp import WebAppServer

SKILL_BYTES = b"---\nname: good\ndescription: A good skill.\n---\nbody\n"


def _part(filename: str, content: bytes = SKILL_BYTES) -> dict:
    return {"filename": filename, "content": content}


def _recording_add(installed: list[str]):
    def add_skill(source_dir: Path) -> dict:
        installed.append(source_dir.name)
        return {"name": source_dir.name}
    return add_skill


class UnsafeUploadPartTests(unittest.TestCase):
    def test_both_upload_helpers_reject_an_unsafe_path_and_name_it(self):
        for filename in ("../evil/SKILL.md", "/abs/SKILL.md", "..\\evil\\SKILL.md",
                         "a/b/../../../evil/SKILL.md"):
            with self.subTest(filename=filename):
                installed: list[str] = []
                with self.assertRaises(StoreError) as caught:
                    upload_folder(
                        [_part("good/SKILL.md"), _part(filename)],
                        _recording_add(installed),
                    )
                # The client-controlled name is rendered with ``repr``.
                self.assertIn(repr(filename), str(caught.exception))
                self.assertIn("unsafe", str(caught.exception))
                self.assertEqual([], installed)
                with self.assertRaises(StoreError):
                    with staged_single_skill([_part(filename)]):
                        pass

    def test_a_clean_upload_still_succeeds(self):
        installed: list[str] = []
        result = upload_folder(
            [
                _part("alpha/SKILL.md"),
                _part("alpha/references/notes.md", b"notes\n"),
                _part("beta/SKILL.md"),
            ],
            _recording_add(installed),
        )
        self.assertEqual({"imported": ["alpha", "beta"], "skipped": []}, result)
        self.assertEqual(["alpha", "beta"], sorted(installed))

    def test_a_part_with_no_filename_is_not_treated_as_an_unsafe_path(self):
        installed: list[str] = []
        result = upload_folder(
            [{"filename": "", "content": b"x"}, _part("alpha/SKILL.md")],
            _recording_add(installed),
        )
        self.assertEqual(["alpha"], result["imported"])

    def test_an_error_raised_by_the_caller_is_not_relabelled_as_a_staging_failure(self):
        for error in (OSError("disk exploded"), ValueError("caller said no")):
            with self.subTest(error=type(error).__name__):
                with self.assertRaises(type(error)) as raised:
                    with staged_single_skill([_part("good/SKILL.md")]):
                        raise error
                self.assertIs(raised.exception, error)


class UnsafeUploadOverHTTPTests(unittest.TestCase):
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

    def _upload(self, filenames):
        boundary = "----probe" + uuid.uuid4().hex
        chunks = []
        for name in filenames:
            chunks.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="files"; filename="{name}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n"
                ).encode()
                + SKILL_BYTES
                + b"\r\n"
            )
        chunks.append(f"--{boundary}--\r\n".encode())
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.server.port}/api/import",
            data=b"".join(chunks),
            headers={
                "Host": f"127.0.0.1:{self.server.port}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
            method="PUT",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_an_unsafe_part_is_a_400_and_installs_nothing(self):
        for names, bad in (
            (["good/SKILL.md", "../evil/SKILL.md"], "evil"),
            (["good/SKILL.md", "/abs/SKILL.md"], "abs"),
            (["../evil/SKILL.md", "/abs/SKILL.md"], "evil"),
        ):
            with self.subTest(names=names):
                status, payload = self._upload(names)
                self.assertEqual(400, status)
                self.assertNotIn("imported", payload)
                self.assertIn(bad, payload["error"])
                self.assertEqual(
                    [], [p.name for p in self.store.skills_dir.iterdir() if p.is_dir()]
                )

    def test_a_clean_upload_still_returns_200(self):
        status, payload = self._upload(["good/SKILL.md"])
        self.assertEqual(200, status)
        self.assertEqual(["good"], payload["imported"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
