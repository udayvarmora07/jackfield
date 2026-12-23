"""Cross-process races, nested skills under symlinked homes, sync failure handling and multipart fidelity."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from sneck import context
from sneck import scopes
from sneck.store import Store, StoreError


class BatchSixCase(unittest.TestCase):
    """Base: fresh HOME + data root per test, no environment leakage."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self._old = {key: os.environ.get(key) for key in ("HOME", "SNECK_DATA")}
        os.environ["HOME"] = str(self.home)
        os.environ["SNECK_DATA"] = str(self.base / "data")
        context.set_active_store(None)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        context.set_active_store(None)
        for key, old in self._old.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    @staticmethod
    def _document(name: str, description: str = "A skill for tests.") -> str:
        return f"---\nname: {name}\ndescription: {description}\n---\nbody\n"

    def _agent_skill(self, scope_id: str, name: str, relative: str | None = None) -> Path:
        roots = {
            "agents": self.home / ".agents" / "skills",
            "cursor": self.home / ".cursor" / "skills",
            "gemini": self.home / ".gemini" / "skills",
            "codex": self.home / ".codex" / "skills",
        }
        target = roots[scope_id] / (relative or name)
        target.mkdir(parents=True, exist_ok=True)
        (target / "SKILL.md").write_text(self._document(name), encoding="utf-8")
        return target

    def _store(self) -> Store:
        store = Store()
        store.init_db()
        return store


class ConcurrentMutationResilienceTests(BatchSixCase):
    def _racing_rename(self, original):
        """A ``Path.rename`` that loses the race to a second process."""

        def rename(self, target, *args, **kwargs):
            try:
                os.unlink(self)
            except OSError:
                pass
            return original(self, target, *args, **kwargs)

        return rename

    def test_disable_reports_a_concurrent_change_instead_of_a_raw_oserror(self):
        store = self._store()
        store.create("raced", "A skill another process will move.")
        original = Path.rename
        with mock.patch.object(Path, "rename", self._racing_rename(original)):
            with self.assertRaises(StoreError) as ctx:
                store.disable("raced")
        message = str(ctx.exception)
        self.assertIn("raced", message)
        self.assertTrue(
            "concurrent" in message.lower() or "changed" in message.lower(),
            f"the message must name the cross-process cause: {message!r}",
        )

    def test_enable_reports_a_concurrent_change_instead_of_a_raw_oserror(self):
        store = self._store()
        store.create("raced-enable", "A skill another process will move.")
        store.disable("raced-enable")
        original = Path.rename
        with mock.patch.object(Path, "rename", self._racing_rename(original)):
            with self.assertRaises(StoreError) as ctx:
                store.enable("raced-enable")
        self.assertIn("raced-enable", str(ctx.exception))

    def test_a_scope_toggle_reports_a_concurrent_change_cleanly(self):
        self._agent_skill("agents", "scope-raced")
        original = Path.rename
        with mock.patch.object(Path, "rename", self._racing_rename(original)):
            with self.assertRaises(StoreError):
                scopes.toggle_skill("agents", "scope-raced", enable=False)

    def test_resync_clears_abandoned_transaction_residue(self):
        # Sweep residue beside trash entries. The same filename inside a
        # recovery tree may be the only surviving copy of a supporting file.
        store = self._store()
        store.create("residue", "A skill that will be trashed.")
        store.remove("residue")
        trash_dirs = sorted((store.data_dir / "trash").iterdir())
        self.assertTrue(trash_dirs, "the trash copy must exist for this regression")
        stale = store.trash_dir / ".SKILL.md.abc123.sneck-tmp"
        stale.write_text("half-written", encoding="utf-8")
        recovered = trash_dirs[-1] / stale.name
        recovered.write_text("only copy of this file", encoding="utf-8")
        old = time.time() - 3600
        os.utime(stale, (old, old))
        os.utime(recovered, (old, old))

        before = store.doctor()
        self.assertIn(
            str(stale.relative_to(store.data_dir)), before["temporary_files"]
        )
        self.assertFalse(before["ok"])

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            store.resync()
        self.assertIn("sneck-tmp", stderr.getvalue(), "the sweep must be reported")
        self.assertFalse(stale.exists(), "resync must clear abandoned residue")
        self.assertEqual(recovered.read_text(encoding="utf-8"), "only copy of this file")

        after = store.doctor()
        self.assertEqual(after["transaction_artifacts"], [])
        self.assertTrue(after["ok"], f"doctor must be repairable: {after}")

    def test_a_fresh_transaction_artifact_is_never_swept(self):
        # A concurrent writer's staging file must survive: only artifacts older
        # than the documented grace window are abandoned.
        store = self._store()
        store.create("live-artifact", "A skill with a live staging file.")
        fresh = store.skills_dir / ".SKILL.md.live.sneck-tmp"
        fresh.write_text("mid-write", encoding="utf-8")

        store.resync()

        self.assertTrue(fresh.exists(), "a fresh staging file is a live writer's")
        self.assertFalse(store.doctor()["ok"])
        fresh.unlink()


class SymlinkedScopeRootTests(BatchSixCase):
    def _linked_home(self) -> Path:
        real = self.base / "realhome"
        real.mkdir()
        link = self.base / "linkhome"
        try:
            os.symlink(real, link)
        except (OSError, NotImplementedError):  # pragma: no cover - platform guard
            self.skipTest("symlinks are unavailable on this platform")
        return link

    def test_nested_skills_stay_reachable_below_a_symlinked_home(self):
        linked = self._linked_home()
        os.environ["HOME"] = str(linked)
        context.set_active_store(None)
        base = linked / ".cursor" / "skills"
        for relative, name in (("cat/one", "one"), ("grp/sub/two", "two")):
            target = base / relative
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text(self._document(name), encoding="utf-8")

        self.assertEqual(
            [r["name"] for r in scopes.scan_scope("cursor")], ["one", "two"]
        )
        for name in ("one", "two"):
            with self.subTest(skill=name):
                self.assertEqual(scopes.get_skill("cursor", name)["name"], name)
                self.assertIn(f"name: {name}", scopes.get_raw("cursor", name))
                scopes.toggle_skill("cursor", name, enable=False)
                self.assertTrue(scopes.get_skill("cursor", name)["disabled"])
                scopes.toggle_skill("cursor", name, enable=True)

    def test_a_symlinked_scope_root_itself_stays_addressable(self):
        linked = self._linked_home()
        os.environ["HOME"] = str(linked)
        context.set_active_store(None)
        real_root = self.base / "real-cursor-skills"
        (real_root / "cat" / "nested").mkdir(parents=True)
        (real_root / "cat" / "nested" / "SKILL.md").write_text(
            self._document("nested"), encoding="utf-8"
        )
        (linked / ".cursor").mkdir(parents=True)
        os.symlink(real_root, linked / ".cursor" / "skills")

        self.assertEqual(scopes.get_skill("cursor", "nested")["name"], "nested")
        scopes.toggle_skill("cursor", "nested", enable=False)
        self.assertTrue(scopes.get_skill("cursor", "nested")["disabled"])


class SyncFailureHandlingTests(BatchSixCase):
    def test_non_force_collision_preserves_external_destination_and_backup(self):
        scopes.library_store().create("collision", "A skill synced to an empty target.")
        root = self.home / ".agents" / "skills"
        root.mkdir(parents=True)
        destination = root / "collision"
        backup = root / ".collision.sneck-backup"
        copy = scopes.copy_skill_tree

        def copy_then_create_destination(source, stage):
            copy(source, stage)
            destination.mkdir()
            (destination / "SKILL.md").write_text("external document", encoding="utf-8")
            backup.mkdir()
            (backup / "keep.txt").write_text("external backup", encoding="utf-8")

        with mock.patch.object(scopes, "copy_skill_tree", side_effect=copy_then_create_destination):
            with self.assertRaises(StoreError):
                scopes.sync_skill("collision", "global", ["agents"])

        self.assertEqual((destination / "SKILL.md").read_text(encoding="utf-8"), "external document")
        self.assertEqual((backup / "keep.txt").read_text(encoding="utf-8"), "external backup")
        self.assertFalse((root / ".collision.sneck-stage").exists())

    def test_non_force_collision_at_rename_preserves_nonempty_destination(self):
        scopes.library_store().create("late", "A skill synced to an empty target.")
        root = self.home / ".agents" / "skills"
        root.mkdir(parents=True)
        destination = root / "late"
        rename = Path.rename

        def create_then_rename(stage, target):
            destination.mkdir()
            (destination / "SKILL.md").write_text("late document", encoding="utf-8")
            return rename(stage, target)

        with mock.patch.object(Path, "rename", create_then_rename):
            with self.assertRaises(StoreError):
                scopes.sync_skill("late", "global", ["agents"])

        self.assertEqual((destination / "SKILL.md").read_text(encoding="utf-8"), "late document")
        self.assertFalse((root / ".late.sneck-stage").exists())

    def test_non_force_success_does_not_retire_new_external_backup(self):
        scopes.library_store().create("backup-race", "A skill synced to an empty target.")
        root = self.home / ".agents" / "skills"
        root.mkdir(parents=True)
        backup = root / ".backup-race.sneck-backup"
        copy = scopes.copy_skill_tree

        def copy_then_create_backup(source, stage):
            copy(source, stage)
            backup.mkdir()
            (backup / "keep.txt").write_text("external backup", encoding="utf-8")

        with mock.patch.object(scopes, "copy_skill_tree", side_effect=copy_then_create_backup):
            result = scopes.sync_skill("backup-race", "global", ["agents"])

        self.assertEqual(result["synced"], ["agents"])
        self.assertEqual((backup / "keep.txt").read_text(encoding="utf-8"), "external backup")
        self.assertNotIn("replaced_to_trash", result)

    def test_non_force_collision_rejects_dangling_symlink(self):
        scopes.library_store().create("linkrace", "A skill synced to an empty target.")
        root = self.home / ".agents" / "skills"
        root.mkdir(parents=True)
        destination = root / "linkrace"
        copy = scopes.copy_skill_tree

        def copy_then_link(source, stage):
            copy(source, stage)
            try:
                destination.symlink_to(root / "missing", target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("creating directory symlinks is unavailable")

        with mock.patch.object(scopes, "copy_skill_tree", side_effect=copy_then_link):
            with self.assertRaises(StoreError):
                scopes.sync_skill("linkrace", "global", ["agents"])

        self.assertTrue(destination.is_symlink())
        self.assertFalse((root / ".linkrace.sneck-stage").exists())

    def _read_only(self, scope_id: str) -> Path:
        """Create an existing scope root that cannot be written to."""
        target = self._agent_skill(scope_id, f"placeholder-{scope_id}")
        shutil.rmtree(target)
        root = target.parent
        os.chmod(root, 0o500)
        self.addCleanup(os.chmod, root, 0o700)
        if os.access(root, os.W_OK):  # pragma: no cover - e.g. running as root
            self.skipTest("this platform ignores directory write permissions")
        return root

    def test_a_read_only_target_is_not_an_implicit_target(self):
        # The default target list is documented as "every writable existing
        # scope"; a read-only root is not writable, so it is not a target and
        # the run must not fail.
        self._read_only("gemini")
        scopes.library_store().create("implicit", "A skill for the implicit target list.")

        result = scopes.sync_skill("implicit", "global", None)

        self.assertEqual(result["synced"], [])
        self.assertEqual(result["skipped"], [])

    def test_an_explicit_read_only_target_is_skipped_with_a_reason(self):
        self._read_only("gemini")
        scopes.library_store().create("explicit", "A skill for an explicit target.")

        result = scopes.sync_skill("explicit", "global", ["gemini"])

        self.assertEqual(result["synced"], [])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["skipped"][0]["scope"], "gemini")
        self.assertIn("read-only", result["skipped"][0]["reason"])

    def test_a_failed_target_does_not_discard_the_targets_that_succeeded(self):
        self._read_only("gemini")
        scopes.library_store().create("partial", "A skill synced to two targets.")

        with mock.patch.object(
            scopes.shutil, "copytree", side_effect=self._fail_for_stage("agents")
        ):
            result = scopes.sync_skill("partial", "global", ["codex", "agents"])

        self.assertEqual(result["synced"], ["codex"])
        self.assertEqual([entry["scope"] for entry in result["skipped"]], ["agents"])
        self.assertIn("copy failed", result["skipped"][0]["reason"])
        self.assertEqual(scopes.get_skill("codex", "partial")["name"], "partial")

    @staticmethod
    def _fail_for_stage(scope_id: str):
        original = shutil.copytree

        def copytree(source, destination, *args, **kwargs):
            if scope_id in str(destination):
                raise OSError("copy failed")
            return original(source, destination, *args, **kwargs)

        return copytree

    def test_a_total_failure_is_a_clean_store_error(self):
        scopes.library_store().create("total", "A skill whose only target fails.")

        with mock.patch.object(
            scopes.shutil, "copytree", side_effect=self._fail_for_stage("codex")
        ):
            with self.assertRaises(StoreError) as ctx:
                scopes.sync_skill("total", "global", ["codex"])

        self.assertIn("copy failed", str(ctx.exception))


class MultipartFidelityTests(unittest.TestCase):
    BOUNDARY = "batch6boundary"

    @classmethod
    def _body(cls, parts, *, close: bool = True) -> bytes:
        body = b""
        for name, content in parts:
            body += (
                f"--{cls.BOUNDARY}\r\n"
                f'Content-Disposition: form-data; name="files"; filename="{name}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode("utf-8") + content + b"\r\n"
        if close:
            body += f"--{cls.BOUNDARY}--\r\n".encode("utf-8")
        return body

    def _parse(self, raw: bytes):
        from sneck.web_upload import parse_multipart as _parse_multipart

        return _parse_multipart(raw, self.BOUNDARY)

    def test_uploaded_content_keeps_its_trailing_newlines(self):
        original = b"---\nname: x\ndescription: d\n---\nline1\n\n\n"
        parts = self._parse(self._body([("x/SKILL.md", original)]))

        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["content"], original)

    def test_a_delimiter_lookalike_inside_content_does_not_split_the_part(self):
        original = f"before--{self.BOUNDARY}-after".encode("utf-8")
        parts = self._parse(self._body([("x/SKILL.md", original)]))

        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["content"], original)

    def test_a_boundary_prefix_on_a_new_line_is_still_file_content(self):
        original = f"before\r\n--{self.BOUNDARY}-not-a-delimiter\r\nafter".encode("utf-8")
        parts = self._parse(self._body([("x/SKILL.md", original)]))

        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["content"], original)

    def test_each_crlf_delimiter_starts_a_new_part(self):
        parts = self._parse(self._body([("x/SKILL.md", b"one"), ("y/SKILL.md", b"two")]))

        self.assertEqual([part["filename"] for part in parts], ["x/SKILL.md", "y/SKILL.md"])
        self.assertEqual([part["content"] for part in parts], [b"one", b"two"])

    def test_an_rfc2231_encoded_filename_is_decoded(self):
        # Browsers switch to RFC 5987/2231 when a filename needs it (non-ASCII,
        # quotes).  The previous regex matched either nothing or a truncated
        # prefix of the raw parameter.
        raw = (
            f"--{self.BOUNDARY}\r\n".encode()
            + b"Content-Disposition: form-data; name=\"files\"; "
            + b"filename*=UTF-8''caf%C3%A9%22x/SKILL.md\r\n\r\n"
            + b"body\r\n"
            + f"--{self.BOUNDARY}--\r\n".encode()
        )
        parts = self._parse(raw)

        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["filename"], 'café"x/SKILL.md')

    def test_a_part_without_a_closing_delimiter_is_still_read(self):
        parts = self._parse(self._body([("x/SKILL.md", b"body")], close=False))

        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["content"], b"body")

if __name__ == "__main__":
    unittest.main()
