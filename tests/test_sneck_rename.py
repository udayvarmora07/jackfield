"""Contracts for the Jackfield -> Sneck rename.

The public names changed; existing data and settings must keep working:

- a fresh base gets a ``sneck`` library;
- a library in ``<base>/jackfield`` or ``<base>/skills-manager`` is used in place
  and is never moved, copied or renamed;
- ``SNECK_*`` variables win, then ``JACKFIELD_*``, then ``SKILLS_MANAGER_*``;
- ``--data-dir`` applies to one CLI command and does not leak into the process;
- a backup written before the rename still imports.
"""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from skillsmgr import ai_settings, cli, paths
from skillsmgr.ai_errors import AiError
from skillsmgr.registry import RegistryClient, RegistryError

DATA_VARIABLES = ("SNECK_DATA", "JACKFIELD_DATA", "SKILLS_MANAGER_DATA", "XDG_DATA_HOME")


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

    def library(self, name: str) -> Path:
        root = self.base / name
        (root / "skills" / "demo").mkdir(parents=True, mode=0o700)
        root.chmod(0o700)
        (root / "skills").chmod(0o700)
        return root


class DataRootSelectionTests(_Env):
    def test_a_fresh_base_gets_a_sneck_root(self):
        os.environ["SNECK_DATA"] = str(self.base)
        self.assertEqual(paths.data_dir(), self.base / "sneck")
        self.assertFalse((self.base / "jackfield").exists())
        self.assertFalse((self.base / "skills-manager").exists())

    def test_an_existing_jackfield_library_is_used_in_place(self):
        old = self.library("jackfield")
        os.environ["SNECK_DATA"] = str(self.base)
        self.assertEqual(paths.data_dir(), old)
        self.assertFalse((self.base / "sneck").exists(), "nothing may be created beside the old library")
        self.assertTrue((old / "skills" / "demo").is_dir(), "the old library must not move")

    def test_an_existing_skills_manager_library_is_used_in_place(self):
        old = self.library("skills-manager")
        os.environ["SKILLS_MANAGER_DATA"] = str(self.base)
        self.assertEqual(paths.data_dir(), old)
        self.assertFalse((self.base / "sneck").exists())
        self.assertFalse((self.base / "jackfield").exists())
        self.assertTrue((old / "skills" / "demo").is_dir())

    def test_the_newest_name_wins_when_several_exist(self):
        for name in ("skills-manager", "jackfield"):
            (self.base / name).mkdir(mode=0o700)
        os.environ["SNECK_DATA"] = str(self.base)
        self.assertEqual(paths.data_dir(), self.base / "jackfield")
        (self.base / "sneck").mkdir(mode=0o700)
        self.assertEqual(paths.data_dir(), self.base / "sneck")

    def test_an_old_library_is_never_modified_by_resolving_it(self):
        old = self.library("jackfield")
        before = sorted(str(p.relative_to(self.base)) for p in self.base.rglob("*"))
        os.environ["SNECK_DATA"] = str(self.base)
        paths.data_dir()
        paths.data_dir()
        after = sorted(str(p.relative_to(self.base)) for p in self.base.rglob("*"))
        self.assertEqual(before, after)
        self.assertTrue(old.is_dir())

    def test_variables_are_read_newest_first_and_blank_ones_fall_back(self):
        sneck, jack, legacy = (self.base / n for n in ("a", "b", "c"))
        for folder in (sneck, jack, legacy):
            folder.mkdir(mode=0o700)
        os.environ["SNECK_DATA"] = str(sneck)
        os.environ["JACKFIELD_DATA"] = str(jack)
        os.environ["SKILLS_MANAGER_DATA"] = str(legacy)
        self.assertEqual(paths.data_dir(), sneck / "sneck")
        os.environ["SNECK_DATA"] = "  "
        self.assertEqual(paths.data_dir(), jack / "sneck")
        os.environ["JACKFIELD_DATA"] = ""
        self.assertEqual(paths.data_dir(), legacy / "sneck")

    @unittest.skipUnless(os.name == "posix", "POSIX permission contract")
    def test_the_unsafe_root_hint_names_the_new_variable(self):
        old = self.base / "jackfield"
        old.mkdir(mode=0o700)
        (old / "not-ours.txt").write_text("x", encoding="utf-8")
        old.chmod(0o770)
        os.environ["SNECK_DATA"] = str(self.base)
        with self.assertRaises(ValueError) as ctx:
            paths.data_dir()
        self.assertIn("export SNECK_DATA=", str(ctx.exception))
        self.assertNotIn("JACKFIELD_DATA", str(ctx.exception))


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

    def test_data_dir_beats_an_old_variable_and_leaves_it_alone(self):
        os.environ["JACKFIELD_DATA"] = str(self.base / "outer")
        self._run("--data-dir", str(self.base / "inner"), "list")
        self.assertEqual(os.environ.get("JACKFIELD_DATA"), str(self.base / "outer"))
        self.assertNotIn("SNECK_DATA", os.environ)
        self.assertFalse((self.base / "outer").exists(), "the old variable's folder must not be used or created")


class LegacyVariableTests(_Env):
    CUSTOM = "https://models.example.test/v1"

    def _sent_key(self) -> str | None:
        try:
            return ai_settings.resolve_config(self.base)["key"]
        except AiError:
            return None

    def test_ai_endpoint_opt_in_reads_all_three_names_newest_first(self):
        os.environ["OPENAI_API_KEY"] = "sk-env"
        for name in ("SNECK_AI_ENV_KEY_ENDPOINT", "JACKFIELD_AI_ENV_KEY_ENDPOINT", "SKILLS_MANAGER_AI_ENV_KEY_ENDPOINT"):
            os.environ.pop(name, None)
        ai_settings.save_settings(self.base, {"provider": "openai", "model": "m", "base_url": self.CUSTOM})
        self.assertIsNone(self._sent_key(), "no opt-in, no key to a custom endpoint")
        os.environ["SKILLS_MANAGER_AI_ENV_KEY_ENDPOINT"] = self.CUSTOM
        self.assertEqual(self._sent_key(), "sk-env")
        os.environ["JACKFIELD_AI_ENV_KEY_ENDPOINT"] = ""
        self.assertIsNone(self._sent_key(), "a blank newer name switches the opt-in off")
        os.environ["JACKFIELD_AI_ENV_KEY_ENDPOINT"] = self.CUSTOM
        self.assertEqual(self._sent_key(), "sk-env")
        os.environ["SNECK_AI_ENV_KEY_ENDPOINT"] = "https://other.example/v1"
        self.assertIsNone(self._sent_key(), "the Sneck name wins over both older ones")
        os.environ["SNECK_AI_ENV_KEY_ENDPOINT"] = self.CUSTOM
        self.assertEqual(self._sent_key(), "sk-env")

    def _sent_authorization(self) -> str | None:
        seen = []

        def opener(request, timeout):
            seen.append(request.get_header("Authorization"))
            raise OSError("offline")

        with self.assertRaises(RegistryError):
            RegistryClient(self.base, opener=opener).search("demo")
        return seen[0]

    def test_registry_token_reads_all_three_names_newest_first(self):
        for name in ("VERCEL_OIDC_TOKEN", "SNECK_REGISTRY_TOKEN", "JACKFIELD_REGISTRY_TOKEN", "SKILLS_MANAGER_REGISTRY_TOKEN"):
            os.environ.pop(name, None)
        os.environ["SKILLS_MANAGER_REGISTRY_TOKEN"] = "oldest"
        self.assertEqual(self._sent_authorization(), "Bearer oldest")
        os.environ["JACKFIELD_REGISTRY_TOKEN"] = "middle"
        self.assertEqual(self._sent_authorization(), "Bearer middle")
        os.environ["SNECK_REGISTRY_TOKEN"] = "newest"
        self.assertEqual(self._sent_authorization(), "Bearer newest")


class OldBackupTests(_Env):
    def test_a_backup_made_from_a_jackfield_library_imports_into_a_fresh_sneck_one(self):
        old = self.library("jackfield")
        (old / "skills" / "demo" / "SKILL.md").write_text(
            "---\nname: demo\ndescription: kept across the rename\n---\nBody.\n", encoding="utf-8")
        archive = self.base / "old-backup.tar.gz"
        os.environ["SNECK_DATA"] = str(self.base)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["export", "--dest", str(archive)]), cli.EXIT_OK)
        self.assertTrue(archive.is_file())
        fresh = self.base / "elsewhere"
        fresh.mkdir(mode=0o700)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = cli.main(["--data-dir", str(fresh), "import", str(archive)])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertTrue((fresh / "sneck" / "skills" / "demo" / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
