"""Local-edit warning evidence for source updates."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from sneck import cli_render, context, source_lock
from sneck.source_lock import (
    SourceLockError,
    local_manifest,
    preview_local_update,
    read_source_lock,
    source_identity,
    source_lock_record,
    write_source_lock,
)
from sneck.source_update import (
    SourceUpdateError,
    commit_update_review,
    prepare_local_update,
    prepare_snapshot_update,
    read_update_review,
)
from sneck.sidecar_binding import SOURCE_LOCK_FILENAME
from sneck.store import Store


DOC_TEMPLATE = "---\nname: {name}\ndescription: Use {name} when testing.\n---\n{body}"


class UpdateLocalEditsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        os.chmod(self.root, 0o700)
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.data = self.root / "manager"
        self._saved_env = {
            key: os.environ.get(key)
            for key in ("HOME", "SNECK_DATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME")
        }
        os.environ["HOME"] = str(self.home)
        os.environ["SNECK_DATA"] = str(self.data)
        os.environ["XDG_DATA_HOME"] = str(self.root / "xdg-data")
        os.environ["XDG_CONFIG_HOME"] = str(self.root / "xdg-config")
        self.addCleanup(self._restore_env)
        context.set_active_store(None)
        self.addCleanup(context.set_active_store, None)
        self.store = Store(data_dir=self.data)
        self._sources = 0

    def _restore_env(self):
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    @staticmethod
    def _document(name: str, body: str) -> bytes:
        return DOC_TEMPLATE.format(name=name, body=body).encode("utf-8")

    def _target(self, name: str = "demo") -> Path:
        return self.store.skills_dir / name

    def _source(self, body: str = "Version 1\n", *, name: str = "demo",
                files: dict | None = None, document: bytes | None = None) -> Path:
        self._sources += 1
        source = self.root / f"source-{self._sources}"
        source.mkdir()
        (source / "SKILL.md").write_bytes(
            document if document is not None else self._document(name, body)
        )
        for relative, value in (files or {}).items():
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            mode = None
            if isinstance(value, tuple):
                value, mode = value
            raw = value.encode("utf-8") if isinstance(value, str) else value
            path.write_bytes(raw)
            if mode is not None:
                path.chmod(mode)
        return source

    def _seed(self, body: str = "Version 1\n", *, files: dict | None = None,
              name: str = "demo") -> tuple[dict, dict]:
        self.store.create(name, f"Use {name} when testing.", body="Version 0\n")
        source = self._source(body, name=name, files=files)
        preview = prepare_local_update(self.data, name, "global", source)
        self.assertEqual(preview["review_state"], "pending")
        committed = commit_update_review(
            self.data, preview["review_id"], name=name, scope="global", approve=True
        )
        return preview, committed

    def _write(self, root: Path, relative: str, value: str | bytes) -> None:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode("utf-8") if isinstance(value, str) else value)

    def _old_lock(self, target: Path, content_hash: str, *,
                  name: str = "demo") -> None:
        lock = source_lock_record(
            source_identity("git", "owner/repo", revision="old"),
            content_hash,
            {
                "scope": "global",
                "physical_root": str(self.data),
                "physical_path": str(target),
                "contained": True,
            },
            state="known-unverified",
        )
        write_source_lock(target, lock)

    def _raw_lock(self, target: Path, record: dict) -> None:
        (target / SOURCE_LOCK_FILENAME).write_text(
            json.dumps(record, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )

    def _base_lock_dict(self, target: Path, content_hash: str) -> dict:
        return {
            "version": 1,
            "source": source_identity("git", "owner/repo", revision="old"),
            "content_hash": content_hash,
            "checked_at": "2026-12-01T00:00:00Z",
            "state": "known-unverified",
            "target": {
                "scope": "global",
                "physical_root": str(self.data),
                "physical_path": str(target),
                "contained": True,
            },
        }

    def test_edited_files_are_listed_with_replaced_and_kept(self):
        preview, _ = self._seed(
            "Version 1\n",
            files={
                "references/guide.md": "guide v1\n",
                "notes/keep.md": "keep v1\n",
                "old.txt": "old\n",
            },
        )
        target = self._target()
        self._write(target, "SKILL.md", self._document("demo", "Version 1 mine\n"))
        self._write(target, "references/guide.md", "guide mine\n")
        self._write(target, "extra/new.txt", "mine\n")
        (target / "notes/keep.md").unlink()
        candidate = self._source(
            "Version 2\n",
            files={
                "references/guide.md": "guide v2\n",
                "extra/new.txt": "mine\n",
            },
            name="demo",
        )
        # The new skill doc replaces SKILL.md and guide.md; the other edits are kept.
        review = prepare_local_update(self.data, "demo", "global", candidate)
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [
            {"path": "SKILL.md", "change": "edited"},
            {"path": "extra/new.txt", "change": "added"},
            {"path": "notes/keep.md", "change": "deleted"},
            {"path": "references/guide.md", "change": "edited"},
        ])
        self.assertEqual(edits["files_total"], 4)
        self.assertEqual(edits["replaced"], ["SKILL.md", "references/guide.md"])
        self.assertEqual(edits["replaced_total"], 2)
        self.assertEqual(edits["removed"], [])
        self.assertEqual(edits["kept"], ["extra/new.txt"])
        self.assertEqual(
            edits["sentence"],
            "You edited 4 files after installing. "
            "This update replaces 2 of them, keeps 1, and leaves 1 deleted.",
        )
        snapshot = edits["snapshot"]
        self.assertIs(snapshot["will_be_saved"], True)
        self.assertIn(review["review_id"], snapshot["where"])
        self.assertTrue(snapshot["how_to_restore"])

    def test_all_replaced_uses_the_plain_sentence_and_commit_saves_snapshot(self):
        self._seed("Version 1\n", files={"references/guide.md": "guide v1\n"})
        target = self._target()
        self._write(target, "SKILL.md", self._document("demo", "mine\n"))
        self._write(target, "references/guide.md", "guide mine\n")
        candidate = self._source(
            "Version 2\n", files={"references/guide.md": "guide v2\n"}
        )
        review = prepare_local_update(self.data, "demo", "global", candidate)
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files_total"], 2)
        self.assertEqual(edits["replaced_total"], 2)
        self.assertEqual(edits["kept"], [])
        self.assertEqual(
            edits["sentence"],
            "You edited 2 files after installing. This update replaces them.",
        )
        where = Path(edits["snapshot"]["where"].replace("~", str(self.home), 1))
        self.assertFalse(where.exists())
        committed = commit_update_review(
            self.data, review["review_id"], name="demo", scope="global", approve=True
        )
        self.assertEqual(committed["snapshot_id"], review["review_id"])
        self.assertTrue(where.is_dir())
        self.assertTrue(list(where.iterdir()))
        restored = prepare_snapshot_update(
            self.data, "demo", "global", committed["snapshot_id"]
        )
        self.assertEqual(restored["review_state"], "pending")
        commit_update_review(
            self.data, restored["review_id"], name="demo", scope="global", approve=True
        )
        self.assertEqual(
            (target / "SKILL.md").read_bytes(), self._document("demo", "mine\n")
        )
        self.assertEqual((target / "references/guide.md").read_text(encoding="utf-8"), "guide mine\n")

    def test_clean_state_and_sneck_updates_are_not_local_edits(self):
        self._seed("Version 1\n")
        review = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "clean")
        self.assertEqual(edits["files"], [])
        self.assertEqual(edits["files_total"], 0)
        self.assertEqual(edits["replaced"], [])
        self.assertEqual(edits["replaced_total"], 0)
        self.assertEqual(edits["kept"], [])
        self.assertTrue(edits["sentence"])
        commit_update_review(
            self.data, review["review_id"], name="demo", scope="global", approve=True
        )
        # The Sneck update we just applied is the installed baseline, not a local edit.
        later = prepare_local_update(self.data, "demo", "global", self._source("Version 3\n"))
        self.assertEqual(later["local_edits"]["state"], "clean")

    def test_no_lock_is_unknown_and_names_the_replaced_files(self):
        self.store.create("demo", "Use demo when testing.", body="Version 0\n")
        candidate = self._source("Version 1\n")
        review = prepare_local_update(self.data, "demo", "global", candidate)
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "unknown")
        self.assertEqual(
            edits["sentence"],
            "Sneck has no record of the version you installed, so it can’t tell "
            "your edits apart.",
        )
        self.assertEqual(edits["files"], [])
        self.assertEqual(edits["files_total"], 0)
        self.assertEqual(edits["replaced"], ["SKILL.md"])
        self.assertEqual(edits["replaced_total"], 1)
        self.assertIs(edits["snapshot"]["will_be_saved"], True)

    def test_old_lock_uses_matching_snapshot_for_changed_files(self):
        preview_v1, _ = self._seed("Version 1\n")
        target = self._target()
        v1_hash = preview_v1["candidate_hash"]
        # Commit v2: this keeps a snapshot of v1.
        v2 = self._source("Version 2\n", files={"added.txt": "new in v2\n"})
        review_v2 = prepare_local_update(self.data, "demo", "global", v2)
        commit_update_review(
            self.data, review_v2["review_id"], name="demo", scope="global", approve=True
        )
        self._old_lock(target, v1_hash)
        candidate = self._source("Version 3\n", files={"added.txt": "new in v2\n"})
        review = prepare_local_update(self.data, "demo", "global", candidate)
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [
            {"path": "SKILL.md", "change": "edited"},
            {"path": "added.txt", "change": "added"},
        ])
        self.assertEqual(edits["files_total"], 2)
        self.assertEqual(edits["replaced"], ["SKILL.md"])
        self.assertEqual(edits["replaced_total"], 1)
        self.assertEqual(edits["kept"], ["added.txt"])
        self.assertTrue(edits["sentence"].startswith("You edited 2 files after installing."))

    def test_old_lock_without_matching_snapshot_is_honest(self):
        self._seed("Version 1\n")
        target = self._target()
        self._write(target, "SKILL.md", self._document("demo", "Version 1 edited\n"))
        self._old_lock(target, "a" * 64)
        review = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [])
        self.assertEqual(edits["files_total"], 0)
        self.assertEqual(edits["replaced"], ["SKILL.md"])
        self.assertEqual(edits["replaced_total"], 1)
        self.assertEqual(
            edits["sentence"],
            "You changed this skill after installing it, but Sneck can’t tell "
            "which files. These files will be replaced:",
        )

    @staticmethod
    def _map_digest(files: dict, line_endings: dict | None = None) -> str:
        payload = {"version": 1, "files": files}
        if line_endings:
            payload["line_endings"] = line_endings
        encoded = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def test_damaged_and_newer_maps_read_as_today(self):
        self._seed("Version 1\n", files={"a.txt": "a\n"})
        target = self._target()
        base = self._base_lock_dict(target, local_manifest(target)["sha256"])
        good_files = {"SKILL.md": "a" * 64, "a.txt": "b" * 64}
        good_digest = self._map_digest(good_files)
        cases = {
            "missing": None,
            "newer": {"version": 2, "files": good_files, "digest": good_digest},
            "not-object": "bad",
            "files-not-object": {"version": 1, "files": ["SKILL.md"]},
            "empty": {"version": 1, "files": {}},
            "bad-hash": {"version": 1, "files": {"SKILL.md": "nope"}},
            "bad-path": {"version": 1, "files": {"../escape": "a" * 64}},
            "wrong-digest": {"version": 1, "files": {"SKILL.md": "a" * 64},
                             "digest": good_digest},
            "line-endings-not-object": {
                "version": 1, "files": good_files, "line_endings": [],
                "digest": good_digest,
            },
            "line-endings-bad-path": {
                "version": 1, "files": good_files,
                "line_endings": {"other.txt": "c" * 64},
                "digest": self._map_digest(good_files, {"other.txt": "c" * 64}),
            },
            "unknown-key": {
                "version": 1, "files": good_files, "future": True,
                "digest": good_digest,
            },
        }
        for label, file_hashes in cases.items():
            with self.subTest(case=label):
                record = dict(base)
                if file_hashes is not None:
                    record["file_hashes"] = file_hashes
                self._raw_lock(target, record)
                loaded = read_source_lock(target)
                self.assertIsNotNone(loaded)
                self.assertEqual(loaded["content_hash"], base["content_hash"])
                self.assertNotIn("file_hashes", loaded)

    def test_large_skill_keeps_a_lock_that_released_versions_can_read(self):
        # Released versions refuse a source lock over 32 KiB, so the map is left out.
        files = {f"references/chapter-{index:04}-with-a-name-long-enough-that-the-hash-map-passes-the-size-limit.md": f"{index}\n" for index in range(240)}
        self._seed("Version 1\n", files=files)
        target = self._target()
        self.assertLessEqual((target / SOURCE_LOCK_FILENAME).stat().st_size, 32 * 1024)
        self.assertNotIn("file_hashes", read_source_lock(target))
        self._write(target, "references/chapter-0001-with-a-name-long-enough-that-the-hash-map-passes-the-size-limit.md", "mine\n")
        review = prepare_local_update(
            self.data, "demo", "global", self._source("Version 2\n", files=files))
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertIn("can’t tell which files", edits["sentence"])
        self.assertEqual(edits["replaced"], ["SKILL.md", "references/chapter-0001-with-a-name-long-enough-that-the-hash-map-passes-the-size-limit.md"])
        self.assertIs(edits["snapshot"]["will_be_saved"], True)

    def test_new_lock_records_the_per_file_map_and_keeps_version_one(self):
        self._seed("Version 1\n", files={"a.txt": "a\n"})
        lock = read_source_lock(self._target())
        self.assertEqual(lock["version"], 1)
        files = lock["file_hashes"]["files"]
        self.assertEqual(set(files), {"SKILL.md", "a.txt"})
        manifest_files = {item["path"]: item["sha256"]
                          for item in local_manifest(self._target())["files"]}
        self.assertEqual(files, manifest_files)

    def test_line_ending_only_changes_are_not_called_edits(self):
        self._seed("Version 1\n", files={"guide.txt": "one\ntwo\n"})
        target = self._target()
        self._write(target, "guide.txt", b"one\r\ntwo\r\n")
        candidate = self._source("Version 2\n", files={"guide.txt": "one\ntwo v2\n"})
        review = prepare_local_update(self.data, "demo", "global", candidate)
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [{"path": "guide.txt", "change": "edited"}])
        self.assertIn("Only line endings changed in 1 file", edits["sentence"])
        self.assertNotIn("You edited", edits["sentence"])
        self.assertIn("replaces it", edits["sentence"])

    def test_line_ending_only_from_crlf_installed_baseline(self):
        self._seed("Version 1\r\n")
        target = self._target()
        self._write(target, "SKILL.md", self._document("demo", "Version 1\n"))
        review = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertIn("Only line endings changed in 1 file", edits["sentence"])

    def test_binary_rename_and_executable_only_changes(self):
        self._seed(
            "Version 1\n",
            files={
                "assets/blob.bin": b"\x00\x01old",
                "references/a.md": "a\n",
                "scripts/run.sh": ("#!/bin/sh\necho v1\n", 0o755),
            },
        )
        target = self._target()
        self._write(target, "assets/blob.bin", b"\x00\x02new")
        (target / "references/a.md").rename(target / "references/b.md")
        candidate = self._source(
            "Version 2\n",
            files={"assets/blob.bin": b"\x00\x02new", "references/b.md": "a\n"},
        )
        review = prepare_local_update(self.data, "demo", "global", candidate)
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [
            {"path": "assets/blob.bin", "change": "edited"},
            {"path": "references/a.md", "change": "deleted"},
            {"path": "references/b.md", "change": "added"},
        ])
        self.assertEqual(edits["files_total"], 3)
        self.assertEqual(edits["replaced"], [])
        self.assertEqual(edits["removed"], [])
        self.assertEqual(edits["kept"], ["assets/blob.bin", "references/b.md"])
        self.assertEqual(
            edits["sentence"],
            "You edited 3 files after installing. "
            "This update keeps 2 of them and leaves 1 deleted.",
        )

    def test_executable_bit_only_change_is_not_in_the_raw_byte_hash(self):
        self._seed(
            "Version 1\n",
            files={"scripts/run.sh": ("#!/bin/sh\necho v1\n", 0o755)},
        )
        if os.name != "posix":
            self.skipTest("POSIX mode bits are unavailable")
        target = self._target()
        (target / "scripts/run.sh").chmod(0o644)
        review = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        self.assertEqual(review["local_edits"]["state"], "clean")
        self.assertEqual(review["local_edits"]["files"], [])

    def test_unreadable_lock_is_unknown_without_crashing(self):
        self._seed("Version 1\n")
        target = self._target()
        lock_path = target / SOURCE_LOCK_FILENAME
        if os.name == "posix" and os.geteuid() != 0:
            lock_path.chmod(0)
            try:
                review = prepare_local_update(
                    self.data, "demo", "global", self._source("Version 2\n")
                )
            finally:
                lock_path.chmod(0o600)
            self.assertEqual(review["review_state"], "pending")
            edits = review["local_edits"]
            self.assertEqual(edits["state"], "unknown")
            self.assertIn("can’t read", edits["sentence"])
            self.assertEqual(edits["replaced"], ["SKILL.md"])
        else:
            self.skipTest("permission bits are not enforced for this user")

    def test_unreadable_installed_file_keeps_clean_preview_failure(self):
        self._seed("Version 1\n")
        target = self._target()
        skill_file = target / "SKILL.md"
        if os.name == "posix" and os.geteuid() != 0:
            skill_file.chmod(0)
            try:
                result = prepare_local_update(
                    self.data, "demo", "global", self._source("Version 2\n")
                )
            finally:
                skill_file.chmod(0o644)
            self.assertEqual(result["review_state"], "target-unavailable")
            self.assertIsNone(result.get("review_id"))
        else:
            self.skipTest("permission bits are not enforced for this user")

    def test_local_edit_from_ai_editor_counts_as_a_local_edit(self):
        self._seed("Version 1\n")
        candidate = self._source("Version 1 AI edited\n")
        edits_review = prepare_local_update(
            self.data, "demo", "global", candidate,
            source_value="sneck-ai-edit",
            local_edit=True,
            provenance={"feature": "edit-skill"},
        )
        self.assertEqual(edits_review["review_state"], "pending")
        commit_update_review(
            self.data, edits_review["review_id"], name="demo", scope="global", approve=True
        )
        later = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        edits = later["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [{"path": "SKILL.md", "change": "edited"}])
        self.assertEqual(edits["replaced"], ["SKILL.md"])
        self.assertEqual(edits["files_total"], 1)

    def test_edit_between_review_and_commit_is_refused(self):
        self._seed("Version 1\n")
        target = self._target()
        review = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        self._write(target, "SKILL.md", self._document("demo", "edited after review\n"))
        with self.assertRaises(SourceUpdateError) as caught:
            commit_update_review(
                self.data, review["review_id"], name="demo", scope="global", approve=True
            )
        self.assertEqual(caught.exception.code, "target-changed")
        self.assertEqual((target / "SKILL.md").read_bytes(),
                         self._document("demo", "edited after review\n"))

    def test_double_commit_is_refused(self):
        self._seed("Version 1\n")
        review = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        first = commit_update_review(
            self.data, review["review_id"], name="demo", scope="global", approve=True
        )
        snapshot_bytes = (self._target() / "SKILL.md").read_bytes()
        with self.assertRaises(SourceUpdateError) as caught:
            commit_update_review(
                self.data, review["review_id"], name="demo", scope="global", approve=True
            )
        self.assertEqual(caught.exception.code, "review-not-pending")
        self.assertEqual((self._target() / "SKILL.md").read_bytes(), snapshot_bytes)
        self.assertEqual(first["snapshot_id"], review["review_id"])

    def test_identical_version_is_no_change(self):
        self._seed("Version 1\n")
        same = self._source("Version 1\n")
        review = prepare_local_update(self.data, "demo", "global", same)
        self.assertEqual(review["review_state"], "no-change")
        self.assertIsNone(review["review_id"])
        self.assertEqual(review["local_edits"]["state"], "clean")
        self.assertEqual(review["local_edits"]["replaced"], [])
        self.assertIs(review["local_edits"]["snapshot"]["will_be_saved"], False)
        # A candidate identical to the edited copy changes nothing and keeps the edits.
        self._write(self._target(), "SKILL.md", self._document("demo", "my version\n"))
        same_edited = self._source("my version\n")
        unchanged = prepare_local_update(self.data, "demo", "global", same_edited)
        self.assertEqual(unchanged["review_state"], "no-change")
        edits = unchanged["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [{"path": "SKILL.md", "change": "edited"}])
        self.assertEqual(edits["replaced"], [])
        self.assertEqual(edits["kept"], ["SKILL.md"])
        self.assertEqual(edits["sentence"], "You edited 1 file after installing. This update keeps it.")
        self.assertIs(edits["snapshot"]["will_be_saved"], False)

    def test_snapshot_failure_stops_the_update(self):
        self._seed("Version 1\n")
        target = self._target()
        self._write(target, "SKILL.md", self._document("demo", "mine\n"))
        review = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        self.assertTrue(review["local_edits"]["snapshot"]["will_be_saved"])
        snapshots_before = list((self.data / "source-update-snapshots").rglob("SKILL.md"))
        with mock.patch(
            "sneck.source_lock._snapshot_tree",
            side_effect=SourceLockError("could not create rollback snapshot: disk full"),
        ):
            with self.assertRaises(SourceUpdateError) as caught:
                commit_update_review(
                    self.data, review["review_id"], name="demo", scope="global", approve=True
                )
        self.assertEqual(caught.exception.code, "commit-failed")
        self.assertEqual((target / "SKILL.md").read_bytes(),
                         self._document("demo", "mine\n"))
        self.assertEqual(list((self.data / "source-update-snapshots").rglob("SKILL.md")),
                         snapshots_before)
        pending = read_update_review(self.data, review["review_id"])
        self.assertEqual(pending["review_state"], "pending")

    def test_snapshot_holds_replaced_files_before_swap_and_restores_edits(self):
        self._seed(
            "Version 1\n",
            files={
                "references/guide.md": "guide v1\n",
                "scripts/run.sh": ("#!/bin/sh\necho v1\n", 0o755),
            },
        )
        target = self._target()
        old_skill = self._document("demo", "my version\n")
        self._write(target, "SKILL.md", old_skill)
        self._write(target, "references/guide.md", b"my guide\r\n")
        candidate = self._source("Version 2\n", files={"references/guide.md": "guide v2\n"})
        # The candidate removes scripts/run.sh as well as changing SKILL.md and guide.md.
        review = prepare_local_update(self.data, "demo", "global", candidate)
        self.assertEqual(review["local_edits"]["replaced"], ["SKILL.md", "references/guide.md"])
        real_replace = source_lock.os.replace
        inspected = []

        def fail_swap(src, dst):
            if Path(dst) == target and Path(src).name == "demo" and \
                    Path(src).parent.name.startswith(".demo-source-"):
                copies = [
                    child
                    for review_dir in (self.data / "source-update-snapshots").rglob(review["review_id"])
                    for child in review_dir.iterdir()
                    if child.is_dir()
                ]
                self.assertTrue(copies)
                snapshot_root = copies[-1]
                inspected.append({
                    "skill": (snapshot_root / "SKILL.md").read_bytes(),
                    "guide": (snapshot_root / "references/guide.md").read_bytes(),
                    "script": (snapshot_root / "scripts/run.sh").read_bytes(),
                    "mode": stat.S_IMODE((snapshot_root / "scripts/run.sh").stat().st_mode),
                })
                raise OSError("swap failed")
            return real_replace(src, dst)

        with mock.patch.object(source_lock.os, "replace", side_effect=fail_swap):
            with self.assertRaises(SourceUpdateError) as caught:
                commit_update_review(
                    self.data, review["review_id"], name="demo", scope="global", approve=True
                )
        self.assertEqual(caught.exception.code, "commit-failed")
        self.assertEqual(len(inspected), 1)
        self.assertEqual(inspected[0]["skill"], old_skill)
        self.assertEqual(inspected[0]["guide"], b"my guide\r\n")
        self.assertEqual(inspected[0]["script"], b"#!/bin/sh\necho v1\n")
        if os.name == "posix":
            self.assertEqual(inspected[0]["mode"] & 0o111, 0o111)
        self.assertEqual((target / "SKILL.md").read_bytes(), old_skill)
        self.assertEqual((target / "references/guide.md").read_bytes(), b"my guide\r\n")
        # Retrying the pending review succeeds and keeps the old copy.
        committed = commit_update_review(
            self.data, review["review_id"], name="demo", scope="global", approve=True
        )
        self.assertTrue((target / "scripts/run.sh").exists() is False)
        restore = prepare_snapshot_update(
            self.data, "demo", "global", committed["snapshot_id"]
        )
        commit_update_review(
            self.data, restore["review_id"], name="demo", scope="global", approve=True
        )
        self.assertEqual((target / "SKILL.md").read_bytes(), old_skill)
        self.assertEqual((target / "references/guide.md").read_bytes(), b"my guide\r\n")
        self.assertEqual((target / "scripts/run.sh").read_bytes(), b"#!/bin/sh\necho v1\n")
        if os.name == "posix":
            self.assertEqual(
                stat.S_IMODE((target / "scripts/run.sh").stat().st_mode) & 0o111, 0o111
            )

    def test_agent_scope_copy_reports_and_saves_local_edits(self):
        scope_root = self.home / ".agents" / "skills"
        skill = scope_root / "demo"
        skill.mkdir(parents=True)
        self._write(skill, "SKILL.md", self._document("demo", "Version 0\n"))
        first = self._source("Version 1\n")
        preview = prepare_local_update(self.data, "demo", "agents", first)
        self.assertEqual(preview["review_state"], "pending")
        self.assertEqual(preview["local_edits"]["state"], "unknown")
        commit_update_review(
            self.data, preview["review_id"], name="demo", scope="agents", approve=True
        )
        self._write(skill, "SKILL.md", self._document("demo", "my agent edit\n"))
        second = prepare_local_update(self.data, "demo", "agents", self._source("Version 2\n"))
        edits = second["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [{"path": "SKILL.md", "change": "edited"}])
        self.assertIn("/source-update-snapshots/agents/demo/", edits["snapshot"]["where"].replace(os.sep, "/"))
        committed = commit_update_review(
            self.data, second["review_id"], name="demo", scope="agents", approve=True
        )
        snapshots = list((self.data / "source-update-snapshots" / "agents" / "demo").rglob("SKILL.md"))
        self.assertTrue(any(path.read_bytes() == self._document("demo", "my agent edit\n")
                            for path in snapshots))
        self.assertEqual(committed["snapshot_id"], second["review_id"])

    def test_linked_skill_folder_is_still_refused(self):
        if not hasattr(os, "symlink"):
            self.skipTest("symlinks are unavailable on this platform")
        real = self.root / "real-skill"
        real.mkdir()
        self._write(real, "SKILL.md", self._document("demo", "Version 1\n"))
        linked = self.root / "linked-skill"
        linked.symlink_to(real, target_is_directory=True)
        candidate = self._source("Version 2\n")
        preview = preview_local_update(linked, candidate, target={"physical_path": str(linked)})
        self.assertEqual(preview["review_state"], "target-unavailable")
        self.assertEqual(preview["source_state"], "inaccessible")
        scope_root = self.home / ".agents" / "skills"
        scope_root.mkdir(parents=True)
        (scope_root / "demo").symlink_to(real, target_is_directory=True)
        with self.assertRaises(SourceUpdateError) as caught:
            prepare_local_update(self.data, "demo", "agents", candidate)
        self.assertEqual(caught.exception.code, "target-not-found")
        # Direct guarded commit also refuses a linked target.
        from sneck.source_lock import commit_local_update
        with self.assertRaises(SourceLockError):
            commit_local_update(
                linked, candidate, target={"physical_path": str(linked), "contained": True},
                review={"review_id": "x" * 32}, approve=True,
                snapshot_root=self.root / "snapshots",
            )

    def test_activation_toggle_only_is_clean_in_both_directions(self):
        self._seed("Version 1\n", files={"references/a.md": "a\n", "zz.txt": "z\n"})
        target = self._target()
        baseline_hash = read_source_lock(target)["content_hash"]
        self.store.disable("demo")
        self.assertTrue((target / "SKILL.md.disabled").is_file())
        disabled = prepare_local_update(
            self.data, "demo", "global", self._source("Version 2\n")
        )
        edits = disabled["local_edits"]
        self.assertEqual(edits["state"], "clean")
        self.assertEqual(edits["files"], [])
        self.assertEqual(edits["files_total"], 0)
        self.assertEqual(edits["replaced"], [])
        self.assertEqual(edits["removed"], [])
        self.assertEqual(edits["kept"], [])
        self.store.enable("demo")
        self.assertTrue((target / "SKILL.md").is_file())
        enabled = prepare_local_update(
            self.data, "demo", "global", self._source("Version 2\n")
        )
        self.assertEqual(enabled["local_edits"]["state"], "clean")
        # Toggle-only stays clean even when an older lock has no file map.
        self._old_lock(target, baseline_hash)
        self.store.disable("demo")
        old_lock = prepare_local_update(
            self.data, "demo", "global", self._source("Version 2\n")
        )
        self.assertEqual(old_lock["local_edits"]["state"], "clean")
        # Disabled installed baseline toggled on, and back, is also not an edit.
        self.store.create("rev", "Use rev when testing.", body="Version 0\n")
        self.store.disable("rev")
        first = self._source("Version 1\n", name="rev")
        preview = prepare_local_update(self.data, "rev", "global", first)
        self.assertEqual(preview["review_state"], "pending")
        commit_update_review(
            self.data, preview["review_id"], name="rev", scope="global", approve=True
        )
        rev_target = self._target("rev")
        rev_lock = read_source_lock(rev_target)
        self.assertIn("SKILL.md.disabled", rev_lock["file_hashes"]["files"])
        self._old_lock(rev_target, rev_lock["content_hash"])
        self.store.enable("rev")
        on = prepare_local_update(
            self.data, "rev", "global", self._source("Version 2\n", name="rev")
        )
        self.assertEqual(on["local_edits"]["state"], "clean")
        self.store.disable("rev")
        off = prepare_local_update(
            self.data, "rev", "global", self._source("Version 2\n", name="rev")
        )
        self.assertEqual(off["local_edits"]["state"], "clean")

    def test_activation_toggle_with_edited_document_is_one_row_at_current_name(self):
        self._seed("Version 1\n")
        target = self._target()
        self.store.disable("demo")
        self._write(target, "SKILL.md.disabled", self._document("demo", "Version 1 mine\n"))
        review = prepare_local_update(
            self.data, "demo", "global", self._source("Version 2\n")
        )
        edits = review["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [{"path": "SKILL.md.disabled", "change": "edited"}])
        self.assertEqual(edits["files_total"], 1)
        self.assertEqual(edits["replaced"], ["SKILL.md.disabled"])
        self.assertEqual(edits["replaced_total"], 1)
        self.assertEqual(edits["removed"], [])
        self.assertEqual(edits["kept"], [])
        self.assertEqual(
            edits["sentence"],
            "You edited 1 file after installing. This update replaces it.",
        )
        # Reverse: installed disabled, toggled on, document edited under SKILL.md.
        self.store.create("rev", "Use rev when testing.", body="Version 0\n")
        self.store.disable("rev")
        first = prepare_local_update(
            self.data, "rev", "global", self._source("Version 1\n", name="rev")
        )
        commit_update_review(
            self.data, first["review_id"], name="rev", scope="global", approve=True
        )
        rev_target = self._target("rev")
        self.store.enable("rev")
        self._write(rev_target, "SKILL.md", self._document("rev", "Version 1 mine\n"))
        second = prepare_local_update(
            self.data, "rev", "global", self._source("Version 2\n", name="rev")
        )
        edits = second["local_edits"]
        self.assertEqual(edits["state"], "edited")
        self.assertEqual(edits["files"], [{"path": "SKILL.md", "change": "edited"}])
        self.assertEqual(edits["replaced"], ["SKILL.md"])
        self.assertEqual(edits["removed"], [])
        self.assertEqual(edits["kept"], [])

    def test_local_edit_update_matrix_replaced_removed_kept_are_true(self):
        cases = [
            ("edited-unchanged", b"base\n", b"mine\n", b"base\n"),
            ("edited-changed", b"base\n", b"mine\n", b"v2\n"),
            ("edited-same-as-update", b"base\n", b"mine\n", b"mine\n"),
            ("edited-removed", b"base\n", b"mine\n", None),
            ("added-absent", None, b"mine\n", None),
            ("added-new-same", None, b"mine\n", b"mine\n"),
            ("added-new-diff", None, b"mine\n", b"v2\n"),
            ("deleted-unchanged", b"base\n", None, b"base\n"),
            ("deleted-changed", b"base\n", None, b"v2\n"),
            ("deleted-removed", b"base\n", None, None),
        ]
        for index, (label, baseline_item, local_item, update_item) in enumerate(cases):
            with self.subTest(case=label):
                name = f"matrix{index}"
                baseline_files = {"driver.txt": "driver v1\n"}
                if baseline_item is not None:
                    baseline_files["item.txt"] = baseline_item
                self._seed("Version 1\n", name=name, files=baseline_files)
                target = self._target(name)
                if local_item is None:
                    (target / "item.txt").unlink()
                else:
                    self._write(target, "item.txt", local_item)
                update_files = {"driver.txt": "driver v2\n"}
                if update_item is not None:
                    update_files["item.txt"] = update_item
                review = prepare_local_update(
                    self.data, name, "global",
                    self._source("Version 1\n", name=name, files=update_files),
                )
                edits = review["local_edits"]
                if baseline_item is None:
                    expected_change = "added"
                elif local_item is None:
                    expected_change = "deleted"
                else:
                    expected_change = "edited"
                touched = (
                    update_item is not None if local_item is None
                    else update_item != local_item
                )
                replaced = touched
                removed = touched and update_item is None
                kept = not touched and local_item is not None
                still_deleted = not touched and local_item is None
                written = replaced and not removed
                self.assertEqual(edits["state"], "edited")
                self.assertEqual(
                    edits["files"], [{"path": "item.txt", "change": expected_change}]
                )
                self.assertEqual(edits["replaced"], ["item.txt"] if replaced else [])
                self.assertEqual(edits["replaced_total"], 1 if replaced else 0)
                self.assertEqual(edits["removed"], ["item.txt"] if removed else [])
                self.assertEqual(edits["kept"], ["item.txt"] if kept else [])
                self.assertLessEqual(set(edits["removed"]), set(edits["replaced"]))
                sentence = edits["sentence"]
                self.assertEqual("replaces" in sentence, bool(written))
                self.assertEqual("removes" in sentence, bool(removed))
                self.assertEqual("keeps" in sentence, bool(kept))
                self.assertEqual("deleted" in sentence, bool(still_deleted))
                commit_update_review(
                    self.data, review["review_id"], name=name, scope="global", approve=True
                )
                item_after = target / "item.txt"
                if kept:
                    self.assertTrue(item_after.is_file())
                    self.assertEqual(item_after.read_bytes(), local_item)
                elif removed:
                    self.assertFalse(item_after.exists())
                elif replaced:
                    self.assertTrue(item_after.is_file())
                    self.assertEqual(item_after.read_bytes(), update_item)
                else:
                    self.assertFalse(item_after.exists())

    def test_binary_line_ending_difference_is_not_line_ending_only(self):
        self._seed("Version 1\n", files={"data.bin": b"\x00\x01\r\n\x02"})
        target = self._target()
        lock = read_source_lock(target)
        self.assertNotIn("data.bin", lock["file_hashes"].get("line_endings", {}))
        (target / "data.bin").write_bytes(b"\x00\x01\n\x02")
        changes = source_lock.local_file_changes(local_manifest(target), lock["file_hashes"])
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["path"], "data.bin")
        self.assertEqual(changes[0]["change"], "edited")
        self.assertIs(changes[0]["line_ending_only"], False)
        # Even a legacy map claiming a normalized hash must not claim line endings.
        legacy = json.loads(json.dumps(lock["file_hashes"]))
        legacy.setdefault("line_endings", {})["data.bin"] = hashlib.sha256(
            b"\x00\x01\n\x02"
        ).hexdigest()
        legacy_changes = source_lock.local_file_changes(local_manifest(target), legacy)
        self.assertIs(legacy_changes[0]["line_ending_only"], False)
        review = prepare_local_update(
            self.data, "demo", "global",
            self._source("Version 2\n", files={"data.bin": b"\x00\x01\n\x02"}),
        )
        edits = review["local_edits"]
        self.assertEqual(edits["files"], [{"path": "data.bin", "change": "edited"}])
        self.assertEqual(edits["kept"], ["data.bin"])
        self.assertNotIn("line ending", edits["sentence"].lower())
        self.assertEqual(
            edits["sentence"],
            "You edited 1 file after installing. This update keeps it.",
        )

    def test_cli_preview_prints_local_edits(self):
        self._seed("Version 1\n")
        target = self._target()
        self._write(target, "SKILL.md", self._document("demo", "mine\n"))
        review = prepare_local_update(self.data, "demo", "global", self._source("Version 2\n"))
        out = io.StringIO()
        with redirect_stdout(out):
            cli_render.render_update_preview(review)
        text = out.getvalue()
        self.assertIn("local edits: edited", text)
        self.assertIn("You edited 1 file after installing. This update replaces it.", text)
        self.assertIn("SKILL.md", text)
        self.assertIn(review["local_edits"]["snapshot"]["where"], text)



ROOT = Path(__file__).resolve().parent.parent
WEBUI = ROOT / "sneck" / "webui"
UI_HARNESS = r"""
const fs=require('fs'),vm=require('vm');
const loadSneck=require('./tests/fixtures/load_sneck.cjs');
let calls=[],events=[],handler=async()=>({});
const api=async(url,opts={})=>{calls.push({url,opts});return handler(url,opts)};
class Form { constructor(){this.parts=[]} append(...part){this.parts.push(part)} }
const components={};
const ctx={components,window:{Sneck:{register:(fn)=>fn({component:(name,def)=>{components[name]=def}})},SkillManagerDomain:{api,enc:encodeURIComponent,esc:s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),observeRecord:()=>({linkEscape:false})}},console,
 localStorage:{getItem:()=>null,setItem:()=>{}},matchMedia:()=>({matches:false}),
 URLSearchParams,FormData:Form,confirm:()=>true,navigator:{clipboard:{writeText:async()=>{}},locks:{request:async(name,options,fn)=>fn()}},location:{hash:''},
 Vue:{createApp(def){ctx.appDef=def;return {component(){return this},mount(){}}},markRaw:v=>v}};
vm.createContext(ctx);{const d=ctx.window.SkillManagerDomain;d.enc=encodeURIComponent;d.post=(u,b)=>d.api(u,{method:'POST',body:b===undefined?undefined:JSON.stringify(b)});
 const real={window:{},fetch:async(url,opts)=>{const data=await api(url,opts);return {ok:true,headers:{get:()=>'application/json'},json:async()=>data}}};
 vm.runInNewContext(fs.readFileSync(V2+'/domain.js','utf8'),real);
 for(const name of ['batchPlan','discardReview','formatNumber','formatDate'])d[name]=real.window.SkillManagerDomain[name];}
vm.runInContext(fs.readFileSync(V2+'/preferences.js','utf8'),ctx);
vm.runInContext(fs.readFileSync(V2+'/model.js','utf8'),ctx);
for(const name of ['library-tools.js','tool-center.js'])vm.runInContext(fs.readFileSync(V2+'/'+name,'utf8'),ctx);
function mount(component,props={}){
 const h=Object.assign(component.data(),{records:[],scopes:[],names:[],agentFilter:'all',catalog:{},page:'tools',alive:true,target:null},props);
 h.$emit=(...args)=>events.push(args);h.$nextTick=fn=>Promise.resolve().then(fn);
 h.$refs={review:{showModal(){},close(){}}};
 for(const [name,fn] of Object.entries(component.methods))h[name]=fn.bind(h);
 for(const [name,fn] of Object.entries(component.computed))Object.defineProperty(h,name,{get:()=>fn.call(h),configurable:true});
 return h;
}
const tick=()=>new Promise(r=>setImmediate(r));
"""


def run_ui(body):
    script = ("const V2=" + json.dumps(str(WEBUI)) + ";" + UI_HARNESS + "\n(async()=>{"
              + body + "})().then(v=>console.log(JSON.stringify(v)))"
              + ".catch(e=>{console.error(e);process.exit(1)});")
    result = subprocess.run(["node", "-e", script], cwd=ROOT, encoding="utf-8",
                            capture_output=True, check=True)
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which("node"), "Node is required for frontend behavior checks")
class UpdateLocalEditsUiTests(unittest.TestCase):
    def test_approve_label_and_restore_action_follow_local_edits(self):
        out = run_ui(r"""
          const target={name:'demo',scope:'global',physical_path:'/skills/demo'};
          const h=mount(ctx.components['tool-center'],{page:'source-update',target});
          h.sourceReview={review_id:'r1',review_state:'pending',comparison:{changed_files:[{path:'SKILL.md',status:'changed'}]},
            local_edits:{state:'edited',files:[{path:'SKILL.md',change:'edited'}],replaced:['SKILL.md'],replaced_total:1,kept:[]}};
          const edited=h.replaceSourceText;
          const word=h.localEditWord('added'),fate=h.localEditFate('SKILL.md');
          h.sourceReview={...h.sourceReview,local_edits:{state:'clean',replaced_total:0}};
          const clean=h.replaceSourceText;
          h.sourceSuccess={snapshot_id:'r1'};
          handler=async(url,opts)=>({review_id:'rollback',review_state:'pending'});
          await h.restorePrevious();
          return {edited,clean,word,fate,calls:calls.map(c=>[c.url,c.opts.method]),
            restored:h.sourceReview&&h.sourceReview.review_id,success:h.sourceSuccess};
        """)
        self.assertEqual(out["edited"], "Replace my edits and update")
        self.assertEqual(out["clean"], "Replace the Your library copy")
        self.assertEqual(out["word"], "Added")
        self.assertEqual(out["fate"], "will be replaced")
        self.assertEqual(out["calls"], [["/api/source-updates/reviews/from-snapshot", "POST"]])
        self.assertEqual(out["restored"], "rollback")
        self.assertIsNone(out["success"])

    def test_deleted_file_stays_deleted_and_unclassified_is_not_sure(self):
        out = run_ui(r"""
          const target={name:'demo',scope:'global',physical_path:'/skills/demo'};
          const h=mount(ctx.components['tool-center'],{page:'source-update',target});
          h.sourceReview={review_id:'r1',review_state:'pending',comparison:{changed_files:[]},
            local_edits:{state:'edited',files:[
              {path:'gone',change:'deleted'},{path:'odd',change:'edited'},
              {path:'stay',change:'edited'},{path:'changed',change:'edited'}],
              files_total:4,replaced:['changed'],replaced_total:1,removed:[],kept:['stay'],
              sentence:'You edited 4 files after installing. This update keeps 1 of them and leaves 3 deleted.'}};
          return {deleted:h.localEditFate('gone','deleted'), odd:h.localEditFate('odd','edited'),
            kept:h.localEditFate('stay','edited'), changed:h.localEditFate('changed','edited'),
            title:h.localEditTitle,
            newText:h.localEditNewText, template:components['tool-center'].template};
        """)
        self.assertEqual(out["deleted"], "stays deleted")
        self.assertEqual(out["odd"], "not sure")
        self.assertEqual(out["kept"], "kept")
        self.assertEqual(out["changed"], "will be replaced")
        self.assertEqual(out["title"], "Your edit to 1 of 4 files will be replaced")
        self.assertEqual(out["newText"], "You edited 4 files after installing.")
        self.assertNotIn("|| 'kept'", out["template"])
        self.assertIn("localEditFate(file.path, file.change)", out["template"])
        self.assertIn("localEditFate(path)", out["template"])

    def test_unknown_local_edits_use_removal_aware_fate_and_uncut_title_counts(self):
        out = run_ui(r"""
          const target={name:'demo',scope:'global',physical_path:'/skills/demo'};
          const h=mount(ctx.components['tool-center'],{page:'source-update',target});
          const set=(edits)=>{ h.sourceReview={review_id:'r1',review_state:'pending',
            comparison:{changed_files:[]},local_edits:edits}; };
          const sentence='Sneck can’t tell which files you edited.';
          set({state:'unknown',files:[],files_total:1,replaced:['gone'],replaced_total:1,
            removed:['gone'],kept:[],sentence});
          const removed={fate:h.localEditFate('gone'),title:h.localEditTitle};
          set({state:'unknown',files:[],files_total:1,replaced:['old'],replaced_total:1,
            kept:[],sentence});
          const older={fate:h.localEditFate('old'),title:h.localEditTitle};
          set({state:'unknown',files:[],files_total:2,replaced:['a','b'],replaced_total:2,
            removed:['a'],removed_total:2,kept:[],sentence});
          const cut={fateA:h.localEditFate('a'),fateB:h.localEditFate('b'),title:h.localEditTitle};
          set({state:'edited',files:[{path:'a',change:'edited'},{path:'b',change:'edited'}],
            files_total:2,replaced:['a','b'],replaced_total:2,kept:[],
            sentence:'You edited 2 files after installing. This update replaces them.'});
          const oldTitle= h.localEditTitle;
          return {removed,older,cut,oldTitle,template:components['tool-center'].template};
        """)
        self.assertEqual(out["removed"], {"fate": "will be removed",
                                          "title": "Your edit to 1 file will be removed"})
        self.assertEqual(out["older"], {"fate": "will be replaced or removed",
                                        "title": "Your edit to 1 file will be replaced or removed"})
        self.assertEqual(out["cut"], {"fateA": "will be replaced or removed",
                                      "fateB": "will be replaced or removed",
                                      "title": "Your edits to all 2 files will be removed"})
        self.assertEqual(out["oldTitle"], "Your edits to all 2 files will be replaced or removed")
        self.assertNotIn("· will be replaced</span>", out["template"])

    def test_source_update_template_has_warning_block_and_restore_prompt(self):
        source = (WEBUI / "tool-center.js").read_text(encoding="utf-8")
        self.assertIn("localEdits.sentence", source)
        self.assertIn("The old copy is kept in a new folder inside", source)
        self.assertIn("A copy of your current files is kept in a new folder inside", source)
        self.assertIn("Your previous copy is saved. <button", source)
        self.assertIn(">Restore it</button>", source)

    def test_review_says_in_plain_words_whether_the_skill_stays_on(self):
        out = run_ui(r"""
          const target={name:'demo',scope:'global',physical_path:'/skills/demo'};
          const h=mount(ctx.components['tool-center'],{page:'source-update',target});
          const say=(over)=>{h.sourceReview={review_id:'r1',review_state:'pending',...over};
            return h.sourceStateText;};
          return {on:say({activation_preserved:true,resulting_disabled:false}),
            off:say({activation_preserved:true,resulting_disabled:true}),
            unknown:say({}),template:components['tool-center'].template};
        """)
        self.assertEqual(out["on"], "The skill stays on.")
        self.assertEqual(out["off"], "The skill stays off.")
        self.assertEqual(out["unknown"], "Sneck couldn’t confirm whether the skill stays on.")
        self.assertNotIn("On or off after applying", out["template"])
        self.assertIn("These checks can miss things, so read the changes yourself.", out["template"])

if __name__ == "__main__":
    unittest.main()
