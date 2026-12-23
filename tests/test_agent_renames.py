"""Data saved before Cursor became Grok Build and Gemini became Gemini CLI still works.

The scope ids ``cursor`` and ``gemini`` are stored in Trash folder names, snapshot
folders, pins and tracking choices, so each test writes the old form literally.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import unittest
from pathlib import Path

from sneck import context, lifecycle, scopes
from sneck.store import Store

HOME_FOLDERS = {"cursor": ".cursor", "gemini": ".gemini"}
STAMP = "2026-11-01_10-10-10Z"


def document(name: str, description: str) -> str:
    return f"---\nname: {name}\ndescription: {description}\n---\nBody.\n"


def write_skill(folder: Path, description: str) -> Path:
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(document("demo", description), encoding="utf-8")
    return folder


class OldDataCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.home = self.root / "home"
        self.home.mkdir()
        self.data = self.root / "data"
        saved = {key: os.environ.get(key) for key in ("HOME", "SNECK_DATA")}
        os.environ.update(HOME=str(self.home), SNECK_DATA=str(self.data))
        cwd = os.getcwd()
        os.chdir(self.home)

        def restore():
            os.chdir(cwd)
            for key, value in saved.items():
                os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)
            context.set_active_store(None)
        self.addCleanup(restore)
        self.store = Store()
        self.store.init_db()


class TestOldScopeIds(OldDataCase):
    def test_trash_made_before_the_rename_is_listed_and_restored(self):
        for scope_id, folder in HOME_FOLDERS.items():
            with self.subTest(scope=scope_id):
                trashed = write_skill(self.home / folder / "trash" / f"{scope_id}__demo-{STAMP}", "old")
                (self.home / folder / "skills").mkdir()
                self.assertEqual([row["name"] for row in scopes.scope_trash_list(scope_id)], ["demo"])
                scopes.restore_trashed(scope_id, "demo")
                self.assertFalse(trashed.exists())
                self.assertEqual(scopes.get_skill(scope_id, "demo")["description"], "old")

    def test_snapshots_made_before_the_rename_are_listed_and_restored(self):
        for scope_id, folder in HOME_FOLDERS.items():
            with self.subTest(scope=scope_id):
                write_skill(self.home / folder / "skills/demo", "new")
                kept = self.store.data_dir / "snapshots" / scope_id / "demo" / f"{STAMP}.md"
                kept.parent.mkdir(parents=True)
                kept.write_text(document("demo", "old"), encoding="utf-8")
                self.assertIn(STAMP, scopes.list_snapshots(self.store.data_dir, scope_id, "demo"))
                scopes.restore_snapshot(scope_id, "demo", STAMP)
                self.assertEqual(scopes.get_skill(scope_id, "demo")["description"], "old")

    def test_pins_made_before_the_rename_still_count(self):
        pins = {f"{scope_id}/demo": {"note": "mine"} for scope_id in HOME_FOLDERS}
        path = self.store.data_dir / "pins.json"
        path.write_text(json.dumps({"version": 1, "pins": pins}), encoding="utf-8")
        path.chmod(0o600)
        for scope_id in HOME_FOLDERS:
            with self.subTest(scope=scope_id):
                plan = lifecycle.preview_pin_change(self.store.data_dir, scope_id, "demo", True, note="mine")
                self.assertEqual((plan["previous"], plan["changed"]), ({"note": "mine"}, False))

    def test_a_full_backup_leaves_agent_folders_alone_and_imports(self):
        self.store.create("library-skill", "kept")
        for folder in HOME_FOLDERS.values():
            write_skill(self.home / folder / "skills/demo", "mine")
        before = {str(p): p.read_bytes() for p in self.home.rglob("SKILL.md")}
        archive = self.store.export(self.root / "backup.tar.gz", full=True)
        other = Store(self.root / "other")
        other.init_db()
        other.import_(archive, full=True)
        self.assertEqual([row["name"] for row in other.list()], ["library-skill"])
        self.assertEqual({str(p): p.read_bytes() for p in self.home.rglob("SKILL.md")}, before)


if __name__ == "__main__":
    unittest.main()
