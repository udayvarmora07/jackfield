"""Canonical names and filesystem containment."""

import io
import json
import os
import shutil
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

from skillsmgr import cli
from skillsmgr.loader import scan_dir
from skillsmgr.path_safety import contained_path
from skillsmgr.scopes import (
    edit_skill,
    get_raw,
    remove_skill,
    toggle_skill,
)
from skillsmgr.context import set_active_store
from skillsmgr.store import Store, StoreError
from skillsmgr.validator import validate_skill_name


class TestSkillNameValidation(unittest.TestCase):
    def test_accepts_canonical_skill_name(self):
        self.assertEqual(validate_skill_name("review-pr"), "review-pr")

    def test_rejects_path_fragments_and_invalid_names(self):
        for name in ("", ".", "..", "../victim", "Bad Name", "--bad", "a/"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    validate_skill_name(name)


class TestContainedPath(unittest.TestCase):
    def test_resolves_normal_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            root.mkdir()
            # contained_path() resolves the root it guards, and on macOS the
            # temporary directory lives behind the /var -> /private/var
            # symlink, so the expectation must resolve too.
            self.assertEqual(contained_path(root, "child"), root.resolve() / "child")

    def test_rejects_parent_escape_and_symlink_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "root"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()
            (root / "link").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                contained_path(root, "..", "outside")
            with self.assertRaises(ValueError):
                contained_path(root, Path(tmp) / "outside")
            with self.assertRaises(ValueError):
                contained_path(root, "link", "file.txt")
            (outside / "SKILL.md").write_text(
                "---\nname: outside\ndescription: outside\n---\nbody\n",
                encoding="utf-8",
            )
            # An escaping link is reported, not silently dropped.
            rows = scan_dir(root)
            self.assertEqual([row["name"] for row in rows], ["link"])
            self.assertTrue(rows[0]["malformed"])
            self.assertTrue(rows[0]["link_escape"])
            self.assertIn("escapes managed root", rows[0]["decode_error"])
            # The linked-out content is never read into the view.
            self.assertEqual(rows[0]["body"], "")
            self.assertNotIn("outside", rows[0]["description"])


class TestStoreAndEntryPointGuards(unittest.TestCase):
    def test_store_mutations_reject_traversal_without_touching_victim(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            data_dir = base / "manager"
            victim = base / "victim"
            victim.mkdir()
            (victim / "sentinel").write_text("keep", encoding="utf-8")
            store = Store(data_dir=data_dir)
            store.init_db()
            for operation in (
                lambda: store.get("../../victim"),
                lambda: store.edit("../../victim", description="x"),
                lambda: store.remove("../../victim", purge=True),
                lambda: store.disable("../../victim"),
                lambda: store.enable("../../victim"),
            ):
                with self.subTest(operation=operation):
                    if victim.exists():
                        shutil.rmtree(victim)
                    victim.mkdir()
                    (victim / "sentinel").write_text("keep", encoding="utf-8")
                    with self.assertRaises((StoreError, ValueError)):
                        operation()
                    self.assertTrue(victim.is_dir())
                    self.assertTrue((victim / "sentinel").is_file())

    def test_agent_scope_mutations_reject_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_home = os.environ.get("HOME")
            os.environ["HOME"] = tmp
            try:
                victim = Path(tmp) / "victim"
                victim.mkdir()
                global_store = Store(data_dir=Path(tmp) / "data")
                global_store.init_db()
                set_active_store(global_store)
                with self.assertRaises((StoreError, ValueError)):
                    remove_skill("agents", "../../victim", purge=True)
                for operation in (
                    lambda: get_raw("agents", "../../victim"),
                    lambda: edit_skill("agents", "../../victim", description="x"),
                    lambda: toggle_skill("agents", "../../victim", enable=False),
                ):
                    with self.assertRaises((StoreError, ValueError)):
                        operation()
                self.assertTrue(victim.is_dir())
            finally:
                set_active_store(None)
                if old_home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = old_home

    def test_cli_rejects_traversal_before_purge(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            victim = base / "victim"
            victim.mkdir()
            error = StringIO()
            with redirect_stderr(error):
                code = cli.main(
                    [
                        "--data-dir",
                        str(base / "manager"),
                        "remove",
                        "../../victim",
                        "--purge",
                    ]
                )
            self.assertEqual(code, 1)
            self.assertIn("invalid skill name", error.getvalue())
            self.assertFalse((base / "manager" / "skills-manager.db").exists())
            self.assertTrue(victim.is_dir())

    def test_manifestless_fallback_rejects_invalid_skill_directory_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(data_dir=Path(tmp) / "manager")
            store.init_db()
            archive = Path(tmp) / "invalid-name.tar.gz"
            content = (
                "---\nname: weird-name\ndescription: invalid directory test\n---\nbody\n"
            ).encode("utf-8")
            with tarfile.open(archive, "w:gz") as tar:
                manifest = json.dumps({
                    "app": "skills-mgr",
                    "version": "1.0.0",
                    "created": "2026-09-08T00:00:00Z",
                    "skills": [],
                }).encode("utf-8")
                manifest_info = tarfile.TarInfo("manifest.json")
                manifest_info.size = len(manifest)
                tar.addfile(manifest_info, io.BytesIO(manifest))
                skill_info = tarfile.TarInfo("skills/weird name/SKILL.md")
                skill_info.size = len(content)
                tar.addfile(skill_info, io.BytesIO(content))

            result = store.import_(archive)
            self.assertEqual(result["imported"], [])
            self.assertIn("weird name", result["skipped"])
            self.assertFalse((store.skills_dir / "weird name").exists())

    def test_force_import_invalid_manifest_name_cannot_delete_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            store = Store(data_dir=base / "manager")
            store.init_db()
            victim = base / "victim"
            victim.mkdir()
            (victim / "sentinel").write_text("keep", encoding="utf-8")
            archive = base / "invalid-force.tar.gz"
            manifest = json.dumps({
                "app": "skills-mgr",
                "version": "1.0.0",
                "created": "2026-09-08T00:00:00Z",
                "skills": [{"name": "../victim"}],
            }).encode("utf-8")
            with tarfile.open(archive, "w:gz") as tar:
                info = tarfile.TarInfo("manifest.json")
                info.size = len(manifest)
                tar.addfile(info, io.BytesIO(manifest))

            with self.assertRaises(StoreError):
                store.import_(archive, force=True)
            self.assertTrue(victim.is_dir())
            self.assertTrue((victim / "sentinel").is_file())

    def test_force_import_rejects_unsafe_member_before_deleting_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            store = Store(data_dir=base / "manager")
            store.init_db()
            store.create("demo", "Original demo", body="original")
            archive = base / "force-traversal.tar.gz"
            manifest = json.dumps({
                "app": "skills-mgr",
                "version": "1.0.0",
                "created": "2026-09-08T00:00:00Z",
                "skills": [{"name": "demo"}],
            }).encode("utf-8")
            with tarfile.open(archive, "w:gz") as tar:
                manifest_info = tarfile.TarInfo("manifest.json")
                manifest_info.size = len(manifest)
                tar.addfile(manifest_info, io.BytesIO(manifest))
                evil = tarfile.TarInfo("skills/demo/../../victim")
                evil.size = 6
                tar.addfile(evil, io.BytesIO(b"escape"))

            with self.assertRaises(StoreError):
                store.import_(archive, force=True)
            self.assertEqual(store.get("demo")["description"], "Original demo")
            self.assertFalse((base / "victim").exists())

    def test_force_import_of_a_skill_without_a_document_keeps_the_installed_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            store = Store(data_dir=base / "manager")
            store.init_db()
            store.create("existing", "Keep me", body="original")
            archive = base / "no-document.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                manifest = json.dumps({
                    "app": "skills-mgr",
                    "version": "1.0.0",
                    "created": "2026-09-08T00:00:00Z",
                    "skills": [{"name": "existing"}],
                }).encode()
                info = tarfile.TarInfo("manifest.json")
                info.size = len(manifest)
                tar.addfile(info, io.BytesIO(manifest))
                info = tarfile.TarInfo("skills/existing/extra.txt")
                info.size = 1
                tar.addfile(info, io.BytesIO(b"x"))
            with self.assertRaisesRegex(StoreError, "has no SKILL.md"):
                store.import_(archive, force=True)
            self.assertEqual(store.get("existing")["body"], "original\n")

    def test_manifest_schema_and_name_path_mismatch_are_rejected(self):
        cases = [
            {"app": "other", "version": "1.0.0", "created": "2026-09-08T00:00:00Z", "skills": []},
            {"app": "skills-mgr", "version": "", "created": "2026-09-08T00:00:00Z", "skills": []},
            {"app": "skills-mgr", "version": "1.0.0", "created": "2026-09-08T00:00:00Z", "skills": [{"name": "declared"}]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for index, manifest_obj in enumerate(cases):
                store = Store(data_dir=base / f"manager-{index}")
                store.init_db()
                archive = base / f"manifest-{index}.tar.gz"
                with tarfile.open(archive, "w:gz") as tar:
                    manifest = json.dumps(manifest_obj).encode()
                    info = tarfile.TarInfo("manifest.json")
                    info.size = len(manifest)
                    tar.addfile(info, io.BytesIO(manifest))
                    if index == 2:
                        body = b"---\nname: wrong\ndescription: mismatch\n---\nbody\n"
                        info = tarfile.TarInfo("skills/other/SKILL.md")
                        info.size = len(body)
                        tar.addfile(info, io.BytesIO(body))
                with self.assertRaises(StoreError):
                    store.import_(archive)

    def test_malformed_trash_entries_are_ignored_by_all_trash_operations(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(data_dir=Path(tmp) / "manager")
            store.init_db()
            store.create("demo", "Demo skill")
            store.remove("demo")

            malformed = store.trash_dir / "demo_x-2026-09-08_00-00-00Z"
            malformed.mkdir()
            (malformed / "sentinel").write_text("keep", encoding="utf-8")

            listed = store.trash_list()
            self.assertEqual([row["name"] for row in listed], ["demo"])
            with self.assertRaises(StoreError):
                store.restore("demo_x")
            purge = store.purge_trash()
            self.assertEqual(purge["purged"], ["demo"])
            self.assertTrue(malformed.is_dir())
            self.assertTrue((malformed / "sentinel").is_file())
            self.assertEqual(store.doctor()["trash_count"], 0)


class TarDataFilterTests(unittest.TestCase):
    """Import must not depend on ``tarfile.data_filter`` being present or sound."""

    def _archive(self, tmp: str, name: str, member) -> Path:
        archive = Path(tmp) / name
        manifest = json.dumps({
            "app": "skills-mgr",
            "version": "1.0.0",
            "created": "2026-09-08T00:00:00Z",
            "skills": [],
        }).encode("utf-8")
        with tarfile.open(archive, "w:gz") as tar:
            manifest_info = tarfile.TarInfo("manifest.json")
            manifest_info.size = len(manifest)
            tar.addfile(manifest_info, io.BytesIO(manifest))
            member(tar)
        return archive

    def test_filter_bypass_shape_is_rejected_by_our_own_validator(self):
        """``data_filter`` has been bypassed before (CVE-2025-4138)."""
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(data_dir=Path(tmp) / "manager")
            store.init_db()

            def add_symlink(tar):
                link = tarfile.TarInfo("skills/demo/link")
                link.type = tarfile.SYMTYPE
                link.linkname = "../../outside"
                tar.addfile(link)

            archive = self._archive(tmp, "escape.tar.gz", add_symlink)

            def permissive_filter(member, dest_path):
                return member, dest_path

            original_filter = getattr(tarfile, "data_filter", None)
            had_filter = hasattr(tarfile, "data_filter")
            tarfile.data_filter = permissive_filter
            try:
                with self.assertRaises(StoreError) as caught:
                    store.import_(archive)
                self.assertIn("unsupported archive member type", str(caught.exception))
            finally:
                if had_filter:
                    tarfile.data_filter = original_filter
                else:
                    delattr(tarfile, "data_filter")
            # Nothing was extracted anywhere near the archive.
            self.assertEqual(
                sorted(path.name for path in Path(tmp).iterdir()),
                ["escape.tar.gz", "manager"],
            )

    def test_traversal_member_is_refused_by_the_no_filter_fallback(self):
        """Interpreters without ``data_filter`` take the manual extractor."""
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(data_dir=Path(tmp) / "manager")
            store.init_db()

            def add_traversal(tar):
                evil = tarfile.TarInfo("../escaped.txt")
                payload = b"owned"
                evil.size = len(payload)
                tar.addfile(evil, io.BytesIO(payload))

            archive = self._archive(tmp, "traversal.tar.gz", add_traversal)

            original_filter = getattr(tarfile, "data_filter", None)
            had_filter = hasattr(tarfile, "data_filter")
            if had_filter:
                delattr(tarfile, "data_filter")
            try:
                with self.assertRaises(StoreError) as caught:
                    store.import_(archive)
                self.assertIn("unsafe archive member", str(caught.exception))
            finally:
                if had_filter:
                    tarfile.data_filter = original_filter
            self.assertFalse((Path(tmp) / "escaped.txt").exists())
            self.assertFalse((Path(tmp) / "manager" / "escaped.txt").exists())

    def test_import_never_requires_the_filter_to_be_present(self):
        """Both capability branches stay exercised: filter present and absent."""
        with tempfile.TemporaryDirectory() as tmp:
            source = Store(data_dir=Path(tmp) / "source")
            source.init_db()
            source.create("demo", "Demo skill", body="both branches")
            archive = source.export()

            original_filter = getattr(tarfile, "data_filter", None)
            had_filter = hasattr(tarfile, "data_filter")
            try:
                # Branch 1: filter absent.
                if had_filter:
                    delattr(tarfile, "data_filter")
                without_filter = Store(data_dir=Path(tmp) / "target-a")
                without_filter.init_db()
                self.assertEqual(without_filter.import_(archive)["imported"], ["demo"])

                # Branch 2: filter present.
                if had_filter:
                    tarfile.data_filter = original_filter
                with_filter = Store(data_dir=Path(tmp) / "target-b")
                with_filter.init_db()
                self.assertEqual(with_filter.import_(archive)["imported"], ["demo"])
            finally:
                if had_filter:
                    tarfile.data_filter = original_filter


if __name__ == "__main__":
    unittest.main()


class PathSafetyMutationGapTests(unittest.TestCase):
    """Behaviour the weekly mutation run showed no test was pinning (2026-12-12)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name).resolve()
        self.root = base / "root"
        self.outside = base / "outside"
        (self.outside / "x").mkdir(parents=True)
        self.root.mkdir()
        self.root.chmod(0o700)
        self.addCleanup(self._tmp.cleanup)

    def _escape_link(self):
        try:
            (self.root / "escape").symlink_to(self.outside, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks need extra privilege here")

    def test_a_part_with_a_separator_cannot_take_the_lexical_path_through_a_link(self):
        from skillsmgr import path_safety

        self._escape_link()
        # Windows turns "/" into "\\" and refuses it earlier, for another reason.
        reason = "escapes managed root" if os.name == "posix" else "."
        with self.assertRaisesRegex(ValueError, reason):
            path_safety.contained_path(self.root, "escape/x")
        with self.assertRaisesRegex(ValueError, reason):
            path_safety.contained_entry_under(self.root, "escape/x", check_name=False)

    def test_plain_names_take_the_lexical_path_without_resolving(self):
        from unittest import mock
        from skillsmgr import path_safety

        if os.name != "posix":
            self.skipTest("the lexical shortcut is POSIX-only")
        (self.root / "plain").mkdir()
        with mock.patch("os.path.realpath", side_effect=AssertionError("resolved a plain name")):
            self.assertEqual(path_safety.contained_path_under(self.root, "plain"), self.root / "plain")
        # A missing component is checked by resolving, by design.
        self.assertEqual(path_safety.contained_path_under(self.root, "plain", "missing"),
                         self.root / "plain" / "missing")

    def test_a_bare_drive_and_an_empty_entry_are_refused_with_the_same_reason(self):
        from skillsmgr import path_safety

        for parts in (("C:",), ("c:skill",), ("/abs",)):
            with self.subTest(parts=parts):
                with self.assertRaisesRegex(ValueError, "^absolute paths are not valid below a managed root$"):
                    path_safety.contained_path(self.root, *parts)
        with self.assertRaisesRegex(ValueError, "^absolute paths are not valid below a managed root$"):
            path_safety.contained_entry(self.root)

    def test_a_new_trash_path_never_reuses_an_existing_entry(self):
        from unittest import mock
        from skillsmgr import path_safety

        with mock.patch.object(path_safety, "trash_stamp", return_value="2026-12-12_00-00-00Z-1"):
            (self.root / "demo-2026-12-12_00-00-00Z-1").mkdir()
            with self.assertRaisesRegex(ValueError, "^could not allocate a unique trash entry; retry the removal$"):
                path_safety.new_trash_path(self.root, "demo")

    def test_a_target_in_a_later_peer_root_is_still_found(self):
        from skillsmgr import path_safety

        first, second = self.root / "first", self.root / "second"
        first.mkdir()
        (second / "skill").mkdir(parents=True)
        found = path_safety.peer_target(second / "skill", (first, second))
        self.assertEqual(found, (second, second / "skill"))

    def test_a_peer_root_itself_does_not_hide_a_wider_peer_root(self):
        from skillsmgr import path_safety

        skill = self.root / "skill"
        skill.mkdir()
        self.assertEqual(path_safety.peer_target(skill, (skill, self.root)), (self.root, skill))
        self.assertIsNone(path_safety.peer_target(skill, (skill,)))

    def test_a_folder_created_by_someone_else_meanwhile_is_accepted(self):
        from unittest import mock
        from skillsmgr import path_safety

        real = Path.mkdir

        def lost_race(path, *args, **kwargs):
            real(path, *args, **kwargs)
            raise FileExistsError(path)

        target = self.root / "a" / "b"
        with mock.patch.object(Path, "mkdir", lost_race):
            self.assertEqual(path_safety.mkdir_private(target), target)
        self.assertTrue(target.is_dir())

    @unittest.skipUnless(os.name == "posix" and os.geteuid() != 0, "POSIX ownership")
    def test_a_root_owned_by_another_user_is_named_and_never_tightened(self):
        from unittest import mock
        from skillsmgr import path_safety

        (self.root / "skills").mkdir()  # recognisably a data root
        self.root.chmod(0o770)
        with mock.patch.object(path_safety.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaisesRegex(ValueError, f"unsafe data root: {self.root} is owned by another user$"):
                path_safety.trusted_root(self.root)
            # The parent check would refuse too; the root's own owner must be enough.
            with mock.patch.object(path_safety, "trusted_root"):
                self.assertIsNone(path_safety.tighten_private_root(self.root))
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o770)
        with mock.patch.object(path_safety, "trusted_root"):
            self.assertEqual(path_safety.tighten_private_root(self.root), self.root)
            self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
            self.assertIsNone(path_safety.tighten_private_root(self.root), "already private")

    @unittest.skipUnless(os.name == "posix", "POSIX permission bits")
    def test_a_root_that_cannot_be_written_is_named(self):
        from unittest import mock
        from skillsmgr import path_safety

        with mock.patch.object(path_safety.os, "access", return_value=False):
            with self.assertRaisesRegex(ValueError, f"unsafe data root: {self.root} is not writable$"):
                path_safety.trusted_root(self.root)

    @unittest.skipUnless(os.name == "posix", "POSIX permission bits")
    def test_a_world_writable_ancestor_without_the_sticky_bit_is_refused(self):
        from skillsmgr import path_safety

        shared = self.root / "shared"
        data = shared / "data"
        data.mkdir(parents=True)
        data.chmod(0o700)
        shared.chmod(0o777)
        self.addCleanup(shared.chmod, 0o700)
        with self.assertRaisesRegex(ValueError, r"unsafe data root: .*shared is writable by another user"):
            path_safety.trusted_root(data)
        shared.chmod(0o1777)  # a sticky shared directory, like /tmp, is allowed above the root
        self.assertEqual(path_safety.trusted_root(data), data)


class LinkDetectionTests(unittest.TestCase):
    def test_reparse_point_is_a_link_even_without_is_junction(self):
        import stat
        from types import SimpleNamespace
        from unittest import mock
        from skillsmgr import path_safety

        reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        junction = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=reparse)
        with mock.patch.object(Path, "lstat", return_value=junction):
            self.assertTrue(path_safety.is_link(Path("junction")))
        folder = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0)
        with mock.patch.object(Path, "lstat", return_value=folder):
            self.assertFalse(path_safety.is_link(Path("folder")))
        with mock.patch.object(Path, "lstat", side_effect=FileNotFoundError):
            self.assertFalse(path_safety.is_link(Path("missing")))
