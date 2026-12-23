"""Every way of running the tests stays away from the developer's library."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
DATA_VARIABLES = ("SNECK_DATA", "SKILLS_MANAGER_DATA", "XDG_DATA_HOME")


def _first_statement(path: Path):
    body = ast.parse(path.read_text(encoding="utf-8")).body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return next((node for node in body
                 if not (isinstance(node, ast.ImportFrom) and node.module == "__future__")), None)


class IsolationTests(unittest.TestCase):
    def test_every_module_imports_the_isolation_first(self):
        missing = []
        for path in sorted(TESTS.glob("test_*.py")):
            node = _first_statement(path)
            if not (isinstance(node, ast.Import) and node.names[0].name == "isolate_home"):
                missing.append(path.name)
        self.assertEqual(missing, [], "put 'import isolate_home' before every other import")

    def test_probe_the_data_folder_is_in_a_throwaway_home(self):
        from sneck import paths

        with mock.patch.dict(os.environ):
            for name in DATA_VARIABLES:
                os.environ.pop(name, None)
            paths.data_dir()

    def test_a_partial_run_leaves_an_old_library_alone(self):
        one = ["-k", "probe"]
        runs = (
            (ROOT, ["discover", "-s", "tests", "-p", "test_isolation.py", *one]),
            (ROOT, ["tests.test_isolation", *one]),
            (TESTS, ["test_isolation", *one]),
        )
        for folder, arguments in runs:
            with self.subTest(arguments=arguments), tempfile.TemporaryDirectory() as temporary:
                home = Path(os.path.realpath(temporary))
                library = home / ".local" / "share" / "skills-manager"
                library.mkdir(parents=True)
                for part in (home, home / ".local", library.parent, library):
                    part.chmod(0o700)
                # A developer's shell: their home folder, and no sign of a suite run.
                env = {name: value for name, value in os.environ.items()
                       if name not in (isolate_home.MARKER, *DATA_VARIABLES)}
                env.update(HOME=str(home), USERPROFILE=str(home), PYTHONPATH=str(ROOT),
                           PYTHONDONTWRITEBYTECODE="1")
                result = subprocess.run([sys.executable, "-m", "unittest", *arguments], cwd=folder,
                                        env=env, capture_output=True, text=True, timeout=120)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Ran 1 test", result.stderr)
                self.assertEqual([entry.name for entry in library.parent.iterdir()], ["skills-manager"])
                self.assertFalse(library.is_symlink())


if __name__ == "__main__":
    unittest.main()
