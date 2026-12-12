"""Contracts for the Skills Manager -> Jackfield rename.

The public names changed; existing data and settings must keep working:

- a library in ``<base>/skills-manager`` is used in place and never moved;
- ``JACKFIELD_*`` variables win, the ``SKILLS_MANAGER_*`` ones are still read;
- ``--data-dir`` applies to one CLI command and does not leak into the process.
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


class _Env(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("SNECK_DATA", "JACKFIELD_DATA", "SKILLS_MANAGER_DATA", "XDG_DATA_HOME"):
            os.environ.pop(name, None)


class DataRootSelectionTests(_Env):
    def test_an_existing_jackfield_library_is_used_in_place(self):
        # Since the Sneck rename a fresh base gets ``sneck``; a ``jackfield`` one stays where it is.
        (self.base / "jackfield" / "skills").mkdir(parents=True, mode=0o700)
        (self.base / "jackfield").chmod(0o700)
        os.environ["JACKFIELD_DATA"] = str(self.base)
        self.assertEqual(paths.data_dir(), self.base / "jackfield")
        self.assertFalse((self.base / "sneck").exists(), "nothing may be created beside the old library")
        self.assertFalse((self.base / "skills-manager").exists())

    def test_an_existing_skills_manager_library_is_used_in_place(self):
        legacy = self.base / "skills-manager"
        (legacy / "skills" / "demo").mkdir(parents=True, mode=0o700)
        legacy.chmod(0o700)
        (legacy / "skills").chmod(0o700)
        os.environ["SKILLS_MANAGER_DATA"] = str(self.base)
        self.assertEqual(paths.data_dir(), legacy)
        self.assertFalse((self.base / "jackfield").exists(), "nothing may be created beside the old library")
        self.assertTrue((legacy / "skills" / "demo").is_dir(), "the old library must not move")

    def test_a_jackfield_root_wins_over_skills_manager_when_both_exist(self):
        for name in ("skills-manager", "jackfield"):
            (self.base / name).mkdir(mode=0o700)
        os.environ["JACKFIELD_DATA"] = str(self.base)
        self.assertEqual(paths.data_dir(), self.base / "jackfield")

    def test_the_new_variable_wins_and_a_blank_one_falls_back(self):
        new, old = self.base / "new", self.base / "old"
        new.mkdir(mode=0o700)
        old.mkdir(mode=0o700)
        os.environ["JACKFIELD_DATA"] = str(new)
        os.environ["SKILLS_MANAGER_DATA"] = str(old)
        self.assertEqual(paths.data_dir(), new / "sneck")
        os.environ["JACKFIELD_DATA"] = "  "
        self.assertEqual(paths.data_dir(), old / "sneck")

    @unittest.skipUnless(os.name == "posix", "symlinks and permissions are POSIX here")
    def test_a_symlinked_legacy_root_is_validated_as_before_the_rename(self):
        safe = self.base / "moved-library"
        safe.mkdir(mode=0o700)
        (self.base / "skills-manager").symlink_to(safe, target_is_directory=True)
        os.environ["JACKFIELD_DATA"] = str(self.base)
        self.assertEqual(paths.data_dir(), safe.resolve())
        self.assertFalse((self.base / "jackfield").exists())
        safe.chmod(0o777)
        self.addCleanup(safe.chmod, 0o700)
        with self.assertRaises(ValueError):
            paths.data_dir()

    @unittest.skipUnless(os.name == "posix", "POSIX permission contract")
    def test_the_unsafe_root_hint_points_at_a_fresh_private_root(self):
        legacy = self.base / "skills-manager"
        legacy.mkdir(mode=0o700)
        (legacy / "not-ours.txt").write_text("x", encoding="utf-8")
        legacy.chmod(0o770)
        os.environ["JACKFIELD_DATA"] = str(self.base)
        with self.assertRaises(ValueError) as ctx:
            paths.data_dir()
        prefix = "export SNECK_DATA="
        hint, = (line.strip()[len(prefix):] for line in str(ctx.exception).splitlines()
                 if line.strip().startswith(prefix))
        self.assertTrue(hint.startswith("$HOME/"))
        home = self.base / "home"
        home.mkdir(mode=0o700)
        os.environ["HOME"] = str(home)
        suggested_base = Path(os.path.expandvars(hint))
        os.environ["JACKFIELD_DATA"] = str(suggested_base)
        recovered = paths.data_dir()
        self.assertEqual(recovered, suggested_base / "sneck")
        self.assertNotIn(recovered.parent.name, ("sneck", "jackfield"))
        self.assertNotEqual(recovered, legacy)


class CliDataDirScopeTests(_Env):
    def test_data_dir_does_not_leak_past_the_command(self):
        os.environ["JACKFIELD_DATA"] = str(self.base / "outer")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = cli.main(["--data-dir", str(self.base / "inner"), "list"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(os.environ.get("JACKFIELD_DATA"), str(self.base / "outer"))
        os.environ.pop("JACKFIELD_DATA")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            cli.main(["--data-dir", str(self.base / "inner"), "list"])
        self.assertNotIn("JACKFIELD_DATA", os.environ)

    def test_help_names_the_sneck_command(self):
        # The command was renamed again in the Sneck rename; ``jackfield`` stays an alias.
        self.assertEqual(cli.build_parser().prog, "sneck")


class LegacyVariableTests(_Env):
    CUSTOM = "https://models.example.test/v1"

    def _sent_key(self) -> str | None:
        try:
            return ai_settings.resolve_config(self.base)["key"]
        except AiError:
            return None

    def test_ai_endpoint_opt_in_reads_both_names_and_honours_an_explicit_blank(self):
        os.environ["OPENAI_API_KEY"] = "sk-env"
        os.environ.pop("JACKFIELD_AI_ENV_KEY_ENDPOINT", None)
        os.environ.pop("SKILLS_MANAGER_AI_ENV_KEY_ENDPOINT", None)
        ai_settings.save_settings(self.base, {"provider": "openai", "model": "m", "base_url": self.CUSTOM})
        self.assertIsNone(self._sent_key(), "no opt-in, no key to a custom endpoint")
        os.environ["SKILLS_MANAGER_AI_ENV_KEY_ENDPOINT"] = self.CUSTOM
        self.assertEqual(self._sent_key(), "sk-env", "the pre-rename variable is still read")
        os.environ["JACKFIELD_AI_ENV_KEY_ENDPOINT"] = ""
        self.assertIsNone(self._sent_key(), "an explicitly blank new variable switches the opt-in off")
        os.environ["JACKFIELD_AI_ENV_KEY_ENDPOINT"] = "https://other.example/v1"
        self.assertIsNone(self._sent_key(), "the new variable wins over the old one")

    def _sent_authorization(self) -> str | None:
        seen = []

        def opener(request, timeout):
            seen.append(request.get_header("Authorization"))
            raise OSError("offline")

        with self.assertRaises(RegistryError):
            RegistryClient(self.base, opener=opener).search("demo")
        return seen[0]

    def test_registry_token_falls_back_to_the_pre_rename_name(self):
        os.environ.pop("VERCEL_OIDC_TOKEN", None)
        os.environ.pop("JACKFIELD_REGISTRY_TOKEN", None)
        os.environ["SKILLS_MANAGER_REGISTRY_TOKEN"] = "legacy-token"
        self.assertEqual(self._sent_authorization(), "Bearer legacy-token")
        os.environ["JACKFIELD_REGISTRY_TOKEN"] = "new-token"
        self.assertEqual(self._sent_authorization(), "Bearer new-token")


if __name__ == "__main__":
    unittest.main()
