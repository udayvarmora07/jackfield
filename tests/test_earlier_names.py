"""Contracts for data made by releases before the name Sneck.

The product has one name. What an earlier release left on disk must still work:

- its data folder is moved to ``sneck`` once, and the old path still leads to it;
- its index file, sidecar files, trust records, leftovers and backups are read;
- only ``SNECK_*`` variables are read, apart from the old data-base variable, so
  a custom library location is not lost;
- ``--data-dir`` applies to one CLI command and does not leak into the process.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import json
import os
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from sneck import archive, atomic_io, cli, earlier_names, paths, sidecar_binding

DATA_VARIABLES = ("SNECK_DATA", earlier_names.DATA_ENV, "XDG_DATA_HOME")


class _Env(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in DATA_VARIABLES:
            os.environ.pop(name, None)
        self.errors = io.StringIO()

    def library(self, name: str) -> Path:
        root = self.base / name
        (root / "skills" / "demo").mkdir(parents=True, mode=0o700)
        root.chmod(0o700)
        (root / "skills").chmod(0o700)
        (root / "skills" / "demo" / "SKILL.md").write_text(
            "---\nname: demo\ndescription: kept across the rename\n---\nBody.\n", encoding="utf-8")
        return root

    def resolve(self) -> Path:
        with redirect_stderr(self.errors):
            return paths.data_dir()


class MoveTests(_Env):
    def setUp(self):
        super().setUp()
        os.environ["SNECK_DATA"] = str(self.base)

    def test_a_fresh_base_resolves_to_sneck_and_moves_nothing(self):
        self.assertEqual(self.resolve(), self.base / "sneck")
        self.assertEqual(self.errors.getvalue(), "")
        self.assertEqual([p.name for p in self.base.iterdir() if p.name != "sneck"], [])

    def test_an_old_folder_is_moved_once_and_the_old_path_still_works(self):
        for name in earlier_names.DATA_DIRS:
            with self.subTest(name), tempfile.TemporaryDirectory() as temporary:
                self.base = Path(temporary).resolve()
                os.environ["SNECK_DATA"] = str(self.base)
                old = self.library(name)
                self.assertEqual(self.resolve(), self.base / "sneck")
                self.assertTrue((self.base / "sneck" / "skills" / "demo" / "SKILL.md").is_file())
                if os.name == "posix":
                    self.assertTrue(old.is_symlink())
                    self.assertEqual(old.resolve(), self.base / "sneck")
                self.assertEqual(self.resolve(), self.base / "sneck")
                self.assertEqual(self.errors.getvalue().count(str(old)), 1, "the move is announced once")

    def test_an_existing_sneck_folder_wins_and_the_old_one_is_left_alone(self):
        old = self.library("skills-manager")
        (self.base / "sneck").mkdir(mode=0o700)
        self.assertEqual(self.resolve(), self.base / "sneck")
        self.assertFalse(old.is_symlink())
        self.assertTrue((old / "skills" / "demo").is_dir())

    def test_a_folder_that_cannot_be_moved_is_used_where_it_is(self):
        old = self.library("skills-manager")
        with mock.patch("os.rename", side_effect=PermissionError("busy")):
            self.assertEqual(self.resolve(), old)
        self.assertFalse((self.base / "sneck").exists())

    def test_the_folder_still_moves_when_no_link_can_be_made(self):
        old = self.library("skills-manager")
        with mock.patch("os.symlink", side_effect=OSError("not allowed")):
            self.assertEqual(self.resolve(), self.base / "sneck")
        self.assertFalse(os.path.lexists(old))

    def test_another_process_moving_it_first_is_not_an_error(self):
        self.library("skills-manager")
        real = os.rename

        def raced(source, target):
            real(source, target)
            raise FileNotFoundError(source)

        with mock.patch("os.rename", side_effect=raced):
            self.assertEqual(self.resolve(), self.base / "sneck")

    def test_the_old_data_variable_still_finds_the_library(self):
        del os.environ["SNECK_DATA"]
        self.library("skills-manager")
        os.environ[earlier_names.DATA_ENV] = str(self.base)
        self.assertEqual(self.resolve(), self.base / "sneck")
        self.assertTrue((self.base / "sneck" / "skills" / "demo").is_dir())


class IndexTests(_Env):
    def test_the_old_index_is_renamed_with_its_history(self):
        os.environ["SNECK_DATA"] = str(self.base)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["create", "demo", "-d", "kept"]), cli.EXIT_OK)
        root = self.base / "sneck"
        os.replace(root / "sneck.db", root / earlier_names.DATABASE)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["history", "--json"]), cli.EXIT_OK)
        self.assertFalse((root / earlier_names.DATABASE).exists())
        self.assertTrue((root / "sneck.db").is_file())
        self.assertIn("demo", out.getvalue())


class SidecarTests(_Env):
    PAYLOAD = b'{"version": 1}\n'

    def setUp(self):
        super().setUp()
        os.environ["SNECK_DATA"] = str(self.base)

    def test_the_old_spelling_is_read_until_the_new_one_exists(self):
        for current, earlier in earlier_names.SIDECARS.items():
            folder = self.base / current.strip(".")
            folder.mkdir()
            self.assertEqual(earlier_names.sidecar(folder, current), folder / current)
            (folder / earlier).write_bytes(self.PAYLOAD)
            self.assertEqual(earlier_names.sidecar(folder, current), folder / earlier)
            (folder / current).write_bytes(self.PAYLOAD)
            self.assertEqual(earlier_names.sidecar(folder, current), folder / current)
            earlier_names.drop_earlier_sidecar(folder, current)
            self.assertFalse((folder / earlier).exists())

    def test_a_record_made_before_the_move_still_trusts_the_skill(self):
        old = self.library("skills-manager")
        current = "." + "sneck-source-lock.json"
        earlier = earlier_names.SIDECARS[current]
        (old / "skills" / "demo" / earlier).write_bytes(self.PAYLOAD)
        # What 1.0.2 recorded: the old folder path and the old file name.
        with mock.patch.object(sidecar_binding, "_binding_root", return_value=old):
            sidecar_binding.record_binding(old / "skills" / "demo", earlier, self.PAYLOAD)
        root = self.resolve()
        skill = root / "skills" / "demo"
        with mock.patch.object(sidecar_binding, "_binding_root", return_value=root):
            self.assertEqual(sidecar_binding.binding_state(skill, current, self.PAYLOAD), "recorded")
            self.assertEqual(sidecar_binding.binding_state(skill, current, b"forged"), "mismatch")

    def test_old_sidecars_stay_out_of_skill_contents(self):
        self.assertLessEqual(set(earlier_names.SIDECARS.values()), sidecar_binding.MANAGER_SIDECARS)


class LeftoverTests(unittest.TestCase):
    def test_leftovers_of_an_earlier_release_are_still_recognised(self):
        for marker in (earlier_names.STAGE_MARKER, earlier_names.BACKUP_MARKER):
            self.assertTrue(atomic_io.is_transaction_artifact(f".demo{marker}"))
            self.assertTrue(atomic_io.is_temporary_file(f".demo{marker}.x1"))
        self.assertTrue(atomic_io.is_temporary_file(f".SKILL.md.x1{earlier_names.TMP_MARKER}"))
        self.assertFalse(atomic_io.is_temporary_file("notes.tmp"))


class OldBackupTests(_Env):
    def test_a_backup_marked_by_an_earlier_release_imports(self):
        os.environ["SNECK_DATA"] = str(self.base)
        self.library("sneck")
        exported = self.base / "backup.tar.gz"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["export", "--dest", str(exported)]), cli.EXIT_OK)
        old = self.base / "old-backup.tar.gz"
        with tarfile.open(exported) as source, tarfile.open(old, "w:gz") as target:
            for member in source.getmembers():
                data = source.extractfile(member).read() if member.isfile() else None
                if data is not None and member.name.endswith("manifest.json"):
                    manifest = json.loads(data)
                    self.assertEqual(manifest["app"], "sneck")
                    manifest["app"] = earlier_names.ARCHIVE_APP
                    data = json.dumps(manifest).encode()
                    member.size = len(data)
                target.addfile(member, None if data is None else io.BytesIO(data))
        fresh = self.base / "elsewhere"
        fresh.mkdir(mode=0o700)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["--data-dir", str(fresh), "import", str(old)]), cli.EXIT_OK)
        self.assertTrue((fresh / "sneck" / "skills" / "demo" / "SKILL.md").is_file())
        self.assertEqual(archive.ARCHIVE_APP, "sneck")


class CliDataDirScopeTests(_Env):
    def _run(self, *argv):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return cli.main(list(argv))

    def test_data_dir_does_not_leak_past_the_command(self):
        os.environ["SNECK_DATA"] = str(self.base / "outer")
        self.assertEqual(self._run("--data-dir", str(self.base / "inner"), "list"), cli.EXIT_OK)
        self.assertEqual(os.environ.get("SNECK_DATA"), str(self.base / "outer"))
        os.environ.pop("SNECK_DATA")
        self._run("--data-dir", str(self.base / "inner"), "list")
        self.assertNotIn("SNECK_DATA", os.environ)

    def test_help_names_the_sneck_command(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(["--help"])
        self.assertIn("usage: sneck", out.getvalue())


if __name__ == "__main__":
    unittest.main()
