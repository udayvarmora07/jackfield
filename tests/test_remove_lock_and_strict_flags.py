"""Removing an agent skill waits for its writer, and only a real ``true`` acts."""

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

from sneck import context, install, scopes
from sneck.documents import skill_lock
from sneck.store import SkillNotFound, Store, StoreError
from sneck.webapp import WebAppServer

LOOSE = ("false", "0", "no", 1, [0], {"a": 0})


class _Home(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name) / "home"
        self.home.mkdir(mode=0o700)
        patch = mock.patch.dict(os.environ, {
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "SNECK_DATA": str(Path(temporary.name) / "data")})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(context.set_active_store, None)
        self.store = Store()
        self.store.init_db()

    def make(self, scope="agents", name="demo", body="body"):
        return Path(scopes.create_skill(scope, name, "Demo skill", body=body)["path"])


class AgentRemovalTests(_Home):
    def _remove_while_locked(self, purge):
        skill_dir = self.make()
        done = threading.Event()
        worker = threading.Thread(
            target=lambda: (scopes.remove_skill("agents", "demo", purge=purge), done.set()), daemon=True)
        with skill_lock(skill_dir):
            worker.start()
            self.assertFalse(done.wait(0.5), "removed while another writer held the skill")
            self.assertTrue((skill_dir / "SKILL.md").is_file())
        self.assertTrue(done.wait(10))
        self.assertFalse(skill_dir.exists())

    def test_purge_waits_for_the_writer(self):
        self._remove_while_locked(True)

    def test_trash_waits_for_the_writer(self):
        self._remove_while_locked(False)

    def test_a_folder_that_cannot_be_deleted_is_a_clean_error(self):
        self.make()
        with mock.patch("sneck.scopes.shutil.rmtree", side_effect=OSError("Directory not empty")):
            with self.assertRaisesRegex(StoreError, "could not remove skill 'demo'"):
                scopes.remove_skill("agents", "demo", purge=True)

    def test_second_removal_says_the_skill_is_gone(self):
        self.make()
        scopes.remove_skill("agents", "demo", purge=True)
        with self.assertRaises(SkillNotFound):
            scopes.remove_skill("agents", "demo", purge=True)


class StrictFlagTests(_Home):
    def setUp(self):
        super().setUp()
        self.server = WebAppServer(self.store, port=0)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.httpd.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def post(self, path, body):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.server.httpd.server_port}{path}",
            data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def test_only_true_runs_the_install_command(self):
        for value in LOOSE:
            with self.subTest(run=value), mock.patch.object(install, "run_install") as runner:
                status, payload = self.post("/api/install", {"source": "owner/repo", "run": value})
                runner.assert_not_called()
                self.assertEqual(status, 200)
                self.assertFalse(payload.get("executed"))

    def test_only_true_overwrites_a_differing_copy(self):
        source = self.make("claude-code", body="new text")
        target = self.make("agents", body="keep me")
        before = (target / "SKILL.md").read_bytes()
        for value in LOOSE:
            with self.subTest(force=value):
                self.post("/api/sync", {"name": "demo", "from_scope": "claude-code",
                                        "to_scopes": ["agents"], "force": value})
                self.assertEqual((target / "SKILL.md").read_bytes(), before)
        self.post("/api/sync", {"name": "demo", "from_scope": "claude-code", "to_scopes": ["agents"], "force": True})
        self.assertEqual((target / "SKILL.md").read_bytes(), (source / "SKILL.md").read_bytes())

    def test_only_true_forces_a_batch(self):
        self.make("claude-code")
        for value in LOOSE:
            with self.subTest(force=value):
                status, payload = self.post("/api/batch/preview", {
                    "operation": "sync", "targets": [{"scope": "claude-code", "name": "demo"}],
                    "to_scopes": ["agents"], "force": value})
                self.assertEqual(status, 200, payload)
                self.assertNotIn('"force": true', json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
