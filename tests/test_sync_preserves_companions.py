"""A forced sync must not silently destroy files only the replaced copy had.

The text snapshot covers the skill document only. Companion files that
existed in the replaced copy and not (or differently) in the source go to
that scope's trash, where Recovery can restore them.
"""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import context, errors
from sneck import scopes


class SyncPreservesCompanionsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        patcher = mock.patch.dict(os.environ, {"HOME": tmp.name, "SNECK_DATA": str(self.home / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        store = scopes.Store()
        store.init_db()
        token = context.ACTIVE_STORE.set(store)
        self.addCleanup(context.ACTIVE_STORE.reset, token)
        self.source = Path(scopes.create_skill("agents", "demo", "source body")["path"])
        self.target = Path(scopes.create_skill("codex", "demo", "target body")["path"])

    def _trash_rows(self):
        return [row for row in scopes.scope_trash_list("codex") if row["name"] == "demo"]

    def test_target_only_file_goes_to_recovery(self):
        (self.target / "scripts").mkdir()
        (self.target / "scripts" / "run.sh").write_text("echo only here\n")
        result = scopes.sync_skill("demo", "agents", ["codex"], force=True)
        self.assertEqual(result["synced"], ["codex"])
        retired = Path(result["replaced_to_trash"]["codex"])
        self.assertEqual((retired / "scripts" / "run.sh").read_text(), "echo only here\n")
        self.assertIn("target body", (retired / "SKILL.md").read_text())
        self.assertFalse((self.target / "scripts").exists())
        self.assertEqual([row["trash_path"] for row in self._trash_rows()], [str(retired)])
        self.assertEqual(list(self.target.parent.glob(".demo.sneck-*")), [])

    def test_changed_companion_goes_to_recovery(self):
        (self.source / "notes.md").write_text("source notes\n")
        (self.target / "notes.md").write_text("target notes\n")
        result = scopes.sync_skill("demo", "agents", ["codex"], force=True)
        retired = Path(result["replaced_to_trash"]["codex"])
        self.assertEqual((retired / "notes.md").read_text(), "target notes\n")
        self.assertEqual((self.target / "notes.md").read_text(), "source notes\n")

    def test_document_only_difference_leaves_no_trash_entry(self):
        (self.source / "notes.md").write_text("same\n")
        (self.target / "notes.md").write_text("same\n")
        result = scopes.sync_skill("demo", "agents", ["codex"], force=True)
        self.assertNotIn("replaced_to_trash", result)
        self.assertEqual(self._trash_rows(), [])
        self.assertEqual(list(self.target.parent.glob(".demo.sneck-*")), [])

    def test_trash_failure_keeps_the_replaced_copy_for_review(self):
        (self.target / "only.txt").write_text("keep\n")
        with mock.patch.object(scopes, "move_trash_tree", side_effect=OSError("fixture refusal")):
            result = scopes.sync_skill("demo", "agents", ["codex"], force=True)
        self.assertNotIn("replaced_to_trash", result)
        kept = self.target.parent / ".demo.sneck-backup"
        self.assertEqual(result["retained_backup"], {"codex": str(kept)})
        self.assertEqual((kept / "only.txt").read_text(), "keep\n")

    def test_source_edit_after_copy_does_not_make_old_files_discardable(self):
        (self.source / "notes.md").write_text("installed version\n")
        (self.target / "notes.md").write_text("target original\n")
        copy = scopes.copy_skill_tree

        def copy_then_edit(source, stage):
            copy(source, stage)
            (source / "notes.md").write_text("target original\n")

        with mock.patch.object(scopes, "copy_skill_tree", side_effect=copy_then_edit):
            result = scopes.sync_skill("demo", "agents", ["codex"], force=True)
        retired = Path(result["replaced_to_trash"]["codex"])
        self.assertEqual((retired / "notes.md").read_text(), "target original\n")
        self.assertEqual((self.target / "notes.md").read_text(), "installed version\n")

    def test_empty_target_only_directory_goes_to_recovery(self):
        (self.target / "empty").mkdir()
        result = scopes.sync_skill("demo", "agents", ["codex"], force=True)
        retired = Path(result["replaced_to_trash"]["codex"])
        self.assertTrue((retired / "empty").is_dir())

    def test_global_target_uses_the_library_trash(self):
        store = context.ACTIVE_STORE.get()
        store.create("demo", "Library copy", body="library body")
        library = store.skills_dir / "demo"
        extra = library / "manual.sneck-tmp"
        extra.write_text("library only\n")
        os.utime(extra, (1_700_000_000, 1_700_000_000))
        result = scopes.sync_skill("demo", "agents", ["global"], force=True)
        retired = Path(result["replaced_to_trash"]["global"])
        self.assertEqual((retired / extra.name).read_text(), "library only\n")
        listed = [row["trash_path"] for row in store.trash_list() if row["name"] == "demo"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(Path(listed[0]).name, retired.name)
        self.assertEqual(store.get("demo")["description"], "source body")

    def test_resync_keeps_a_global_backup_when_trash_move_fails(self):
        store = context.ACTIVE_STORE.get()
        store.create("demo", "Library copy", body="library body")
        library = store.skills_dir / "demo"
        marker = library / "manual.sneck-tmp"
        marker.write_text("library only\n")
        for path in (marker, library):
            os.utime(path, (1_700_000_000, 1_700_000_000))
        with mock.patch.object(scopes, "move_trash_tree", side_effect=OSError("fixture refusal")):
            result = scopes.sync_skill("demo", "agents", ["global"], force=True)
        kept = Path(result["retained_backup"]["global"])
        self.assertEqual((kept / marker.name).read_text(), "library only\n")
        self.assertEqual(store.get("demo")["description"], "source body")

    def test_a_damaged_target_does_not_stop_the_targets_after_it(self):
        (self.target / "SKILL.md.disabled").write_text("a second document\n")
        before = sorted(path.read_bytes() for path in self.target.iterdir())
        result = scopes.sync_skill("demo", "agents", ["claude-code", "codex", "opencode"], force=True)
        self.assertEqual(result["synced"], ["claude-code", "opencode"])
        self.assertEqual([row["scope"] for row in result["skipped"]], ["codex"])
        self.assertIn("has both SKILL.md and SKILL.md.disabled", result["skipped"][0]["reason"])
        self.assertEqual(sorted(path.read_bytes() for path in self.target.iterdir()), before)
        self.assertIn("source body", (self.home / ".config/opencode/skills/demo/SKILL.md").read_text())

    def test_a_damaged_target_alone_is_an_error(self):
        (self.target / "SKILL.md.disabled").write_text("a second document\n")
        with self.assertRaisesRegex(scopes.StoreError, "has both SKILL.md and SKILL.md.disabled"):
            scopes.sync_skill("demo", "agents", ["codex"], force=True)

    def test_a_target_held_by_another_process_does_not_hide_the_others(self):
        held = errors.LockTimeoutError("busy")
        real = scopes.scope_mutation_lock

        def lock(path):
            if path == self.target:
                raise held
            return real(path)

        with mock.patch.object(scopes, "scope_mutation_lock", lock):
            result = scopes.sync_skill("demo", "agents", ["codex", "claude-code"], force=True)
            self.assertEqual(result["synced"], ["claude-code"])
            self.assertEqual(result["skipped"], [{"scope": "codex", "reason": "failed: busy"}])
            # Alone it keeps its own type, so the web layer still answers 409.
            with self.assertRaises(errors.LockTimeoutError):
                scopes.sync_skill("demo", "agents", ["codex"], force=True)

    def test_every_kind_of_skipped_target_leaves_the_next_one_to_sync(self):
        skipped_first = ["agents", "no-such-scope", "codex"]
        for scope_id in skipped_first:
            with self.subTest(skipped=scope_id):
                result = scopes.sync_skill("demo", "agents", [scope_id, "gemini"])
                self.assertEqual(result["synced"], ["gemini"])
                self.assertEqual([row["scope"] for row in result["skipped"]], [scope_id])
                scopes.remove_skill("gemini", "demo", purge=True)

    def test_nested_recovery_restores_exact_original_path(self):
        nested = self.source.parent / "group" / "demo"
        nested.parent.mkdir()
        self.source.rename(nested)
        (nested / "only.txt").write_text("unique\n")
        result = scopes.sync_skill("demo", "codex", ["agents"], force=True)
        saved = result["replaced_to_trash"]["agents"]
        removed = scopes.remove_skill("agents", "demo")
        self.assertFalse(nested.exists())
        restored = scopes.restore_trashed("agents", "demo", saved)
        self.assertEqual(Path(restored["path"]), nested)
        self.assertEqual((nested / "only.txt").read_text(), "unique\n")
        self.assertTrue(Path(removed["trash_path"]).is_dir())
        self.assertFalse(Path(saved + ".origin.json").exists())

    def test_nested_remove_restore_and_legacy_fallback(self):
        nested = self.source.parent / "group" / "demo"
        nested.parent.mkdir()
        self.source.rename(nested)
        removed = scopes.remove_skill("agents", "demo")
        restored = scopes.restore_trashed("agents", "demo", removed["trash_path"])
        self.assertEqual(Path(restored["path"]), nested)
        removed = scopes.remove_skill("agents", "demo")
        Path(removed["trash_path"] + ".origin.json").unlink()  # A legacy entry.
        restored = scopes.restore_trashed("agents", "demo", removed["trash_path"])
        self.assertEqual(Path(restored["path"]), self.source)

    def test_corrupt_or_unsafe_explicit_origin_refuses_restore(self):
        removed = scopes.remove_skill("agents", "demo")
        sidecar = Path(removed["trash_path"] + ".origin.json")
        original = json.loads(sidecar.read_text())
        for relative in ("../demo", "/demo", "other", "group/../demo"):
            record = dict(original, relative=relative)
            sidecar.write_text(json.dumps(record))
            with self.subTest(relative=relative), self.assertRaises(scopes.StoreError):
                scopes.restore_trashed("agents", "demo", removed["trash_path"])
            self.assertTrue(Path(removed["trash_path"]).is_dir())
        sidecar.write_text('{"version":1,"version":1}')
        with self.assertRaises(scopes.StoreError):
            scopes.restore_trashed("agents", "demo", removed["trash_path"])

    def test_origin_with_symlink_parent_refuses_restore(self):
        nested = self.source.parent / "group" / "demo"
        nested.parent.mkdir()
        self.source.rename(nested)
        removed = scopes.remove_skill("agents", "demo")
        nested.parent.rename(self.source.parent / "real-group")
        try:
            nested.parent.symlink_to("real-group", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaises(scopes.StoreError):
            scopes.restore_trashed("agents", "demo", removed["trash_path"])
        self.assertTrue(Path(removed["trash_path"]).is_dir())


if __name__ == "__main__":
    unittest.main()


class SkillDetailTests(unittest.TestCase):
    """The same bytes give the same measurements wherever the copy is."""

    FIELDS = {"license": "MIT", "category": "dev", "version": "2.0",
              "compatibility": "Python 3.11+", "allowed_tools": "Read, Grep"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        patcher = mock.patch.dict(os.environ, {"HOME": tmp.name, "SNECK_DATA": str(home / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        store = scopes.Store()
        store.init_db()
        token = context.ACTIVE_STORE.set(store)
        self.addCleanup(context.ACTIVE_STORE.reset, token)
        for scope_id in ("global", "codex"):
            scopes.create_skill(scope_id, "demo", "Use when testing.", body="# Demo\n\nline\n", **self.FIELDS)

    def test_library_and_agent_copies_measure_alike(self):
        library, agent = scopes.get_skill("global", "demo"), scopes.get_skill("codex", "demo")
        text = (Path(agent["path"]) / "SKILL.md").read_text(encoding="utf-8")
        for record in (library, agent):
            with self.subTest(scope=record["scope"]):
                self.assertEqual(record["lines"], len(text.splitlines()))
                self.assertEqual(record["chars"], len(text))
                self.assertGreater(record["body_tokens"], 0)
                self.assertEqual(record["body_tokens"] + record["frontmatter_tokens"], record["tokens"])
                self.assertEqual(record["status"], "active")
                for field in ("license", "category", "version"):
                    self.assertEqual(record[field], self.FIELDS[field])
        self.assertEqual((library["scope"], library["scope_label"]), ("global", scopes.GLOBAL_LABEL))
        self.assertEqual((agent["scope"], agent["scope_label"]), ("codex", "Codex"))
        self.assertEqual(agent["provenance"]["scope"], "codex")
        self.assertEqual(agent["provenance"]["consumer"], "codex")
        self.assertEqual(agent["compatibility"], self.FIELDS["compatibility"])
        self.assertEqual(agent["allowed_tools"], self.FIELDS["allowed_tools"])

    def test_duplicates_carry_each_copys_own_values(self):
        scopes.edit_skill("codex", "demo", description="Use when testing something else.")
        [found] = [row for row in scopes.find_duplicates() if row["name"] == "demo"]
        self.assertTrue(found["descriptions_differ"])
        self.assertEqual([(row["scope"], row["scope_label"], row["description"]) for row in found["records"]],
                         [("codex", "Codex", "Use when testing something else."),
                          ("global", scopes.GLOBAL_LABEL, "Use when testing.")])
        self.assertTrue(all(row["tokens"] > 0 for row in found["records"]))


class CompanionComparisonTests(unittest.TestCase):
    """What decides whether a replaced tree is deleted or kept in the trash."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old, self.new = Path(tmp.name) / "old", Path(tmp.name) / "new"
        for root in (self.old, self.new):
            (root / "scripts").mkdir(parents=True)
            (root / "SKILL.md").write_text(str(root))
            (root / "scripts" / "run.sh").write_text("same\n")

    def test_the_document_is_not_compared_but_files_after_it_are(self):
        self.assertTrue(scopes._companions_survive(self.old, self.new))
        (self.old / "zz-last.txt").write_text("only in the old copy\n")
        self.assertFalse(scopes._companions_survive(self.old, self.new))

    def test_a_retargeted_link_counts_as_a_change(self):
        try:
            (self.old / "link").symlink_to("scripts")
            (self.new / "link").symlink_to("SKILL.md")
        except OSError:
            self.skipTest("symlinks need extra privilege here")
        self.assertFalse(scopes._companions_survive(self.old, self.new))
        self.assertEqual(sorted(scopes._companion_entries(self.old)), ["link", "scripts", "scripts/run.sh"])

    def test_the_size_limit_covers_all_files_together(self):
        for name in ("a", "b", "c"):
            (self.old / name).write_bytes(b"12345678")
        with mock.patch.object(scopes, "_MAX_SYNC_COMPANION_BYTES", 5 + 24):
            self.assertEqual(len(scopes._companion_entries(self.old)), 5)
        for limit in (5 + 23, 20):
            with self.subTest(limit=limit), mock.patch.object(scopes, "_MAX_SYNC_COMPANION_BYTES", limit):
                with self.assertRaises((OSError, ValueError)):
                    scopes._companion_entries(self.old)
                # Too much to compare: keep the replaced copy rather than guess.
                self.assertFalse(scopes._companions_survive(self.old, self.old))

    def test_the_entry_limit_is_exact(self):
        with mock.patch.object(scopes, "_MAX_SYNC_COMPANION_ENTRIES", 2):
            self.assertEqual(sorted(scopes._companion_entries(self.old)), ["scripts", "scripts/run.sh"])
        with mock.patch.object(scopes, "_MAX_SYNC_COMPANION_ENTRIES", 1), self.assertRaises(ValueError):
            scopes._companion_entries(self.old)

    @unittest.skipUnless(os.name == "posix" and os.geteuid() != 0, "POSIX permission bits")
    def test_an_unreadable_folder_keeps_the_replaced_copy(self):
        (self.old / "scripts").chmod(0)
        self.addCleanup((self.old / "scripts").chmod, 0o700)
        with self.assertRaises(OSError):
            scopes._companion_entries(self.old)


class RecoveryOriginTests(unittest.TestCase):
    """The recorded origin decides where a restore writes, so it must be exact."""

    def origin(self, **changes):
        record = {"version": 1, "scope": "codex", "name": "demo", "trash_name": "t", "relative": "group/demo"}
        record.update(changes)
        return scopes._origin_parts(json.dumps(record).encode(), "codex", "demo", "t")

    def test_only_a_plain_relative_path_ending_in_the_name_is_accepted(self):
        self.assertEqual(self.origin(), ["group", "demo"])
        for relative in ("", "../demo", "./demo", "/demo", "group//demo", "group/other", "group\\demo",
                         "a\\b/demo", None, 5, ["demo"]):
            with self.subTest(relative=relative), self.assertRaises(ValueError):
                self.origin(relative=relative)

    def test_a_recorded_origin_is_a_path_inside_the_agents_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve() / "skills"
            (base / "group").mkdir(parents=True)
            scope = mock.Mock(base=base)
            self.assertEqual(scopes._origin_relative(scope, "demo", base / "group" / "demo"), "group/demo")
            for destination in (base, base / "other", base / ".." / "demo", base.parent / "demo"):
                with self.subTest(destination=destination), self.assertRaises(scopes.StoreError):
                    scopes._origin_relative(scope, "demo", destination)

    def test_only_version_one_is_accepted(self):
        for version in (2, True, "1", None, 1.0):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "invalid version"):
                self.origin(version=version)
        with self.assertRaisesRegex(ValueError, "invalid version"):
            scopes._origin_parts(b"[]", "codex", "demo", "t")

    def test_another_skills_origin_is_refused(self):
        for changes in ({"scope": "agents"}, {"name": "other"}, {"trash_name": "u"}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "identity mismatch"):
                self.origin(**changes)

    def test_a_repeated_key_is_refused(self):
        raw = (b'{"version": 1, "scope": "codex", "name": "demo", "trash_name": "t",'
               b' "relative": "a/demo", "relative": "b/demo"}')
        with self.assertRaises(ValueError):
            scopes._origin_parts(raw, "codex", "demo", "t")
