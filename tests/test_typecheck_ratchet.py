"""Hermetic tests for tools/typecheck.py, the gradual mypy ratchet.

mypy itself runs only in CI's typecheck job; these tests feed the parser and
the ratchet canned output, so the suite stays stdlib-only.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools import typecheck

_OUTPUT = """\
skillsmgr/store.py:10: error: Incompatible types in assignment  [assignment]
skillsmgr/store.py:12:5: error: Missing return statement  [return]
skillsmgr/store.py:13: note: See https://mypy.readthedocs.io
skillsmgr\\scopes.py:4: error: Name "x" is not defined  [name-defined]
"""


class TypecheckRatchetTests(unittest.TestCase):
    def test_counts_errors_per_file_and_ignores_notes(self):
        self.assertEqual(typecheck.count_errors(_OUTPUT), {"skillsmgr/scopes.py": 1, "skillsmgr/store.py": 2})

    def test_a_file_may_not_gain_errors_and_a_new_file_must_have_none(self):
        regressions, improvements = typecheck.compare(
            {"skillsmgr/store.py": 2, "skillsmgr/old.py": 3},
            {"skillsmgr/store.py": 3, "skillsmgr/new.py": 1, "skillsmgr/old.py": 1})
        self.assertEqual(regressions, ["skillsmgr/new.py: 1 errors, baseline 0",
                                       "skillsmgr/store.py: 3 errors, baseline 2"])
        self.assertEqual(improvements, ["skillsmgr/old.py: 1 errors, baseline 3"])

    def test_update_only_lowers_counts_and_drops_clean_files(self):
        self.assertEqual(
            typecheck.lowered({"a.py": 3, "b.py": 2, "c.py": 1}, {"a.py": 1, "b.py": 5}),
            {"a.py": 1, "b.py": 2})

    def _baseline(self, files, mypy="2.4.1") -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "typecheck-baseline.json"
        path.write_text(json.dumps({"version": 1, "mypy": mypy, "files": files}), encoding="utf-8")
        return path

    def _main(self, baseline: Path, output: str, *args, version="2.4.1"):
        with mock.patch.object(typecheck, "BASELINE", baseline), \
                mock.patch.object(typecheck, "mypy_version", return_value=version), \
                mock.patch.object(typecheck, "run_mypy", return_value=output), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            code = typecheck.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_main_fails_on_a_regression_and_passes_otherwise(self):
        baseline = self._baseline({"skillsmgr/store.py": 2, "skillsmgr/scopes.py": 1})
        code, out, _ = self._main(baseline, _OUTPUT)
        self.assertEqual(code, 0)
        self.assertIn("TYPECHECK: status=GREEN errors=3 baseline=3", out)
        baseline = self._baseline({"skillsmgr/store.py": 1, "skillsmgr/scopes.py": 1})
        code, out, _ = self._main(baseline, _OUTPUT)
        self.assertEqual(code, 1)
        self.assertIn("REGRESSION skillsmgr/store.py: 2 errors, baseline 1", out)

    def test_main_update_writes_only_the_lowered_counts(self):
        baseline = self._baseline({"skillsmgr/store.py": 5, "skillsmgr/scopes.py": 1})
        code, out, _ = self._main(baseline, _OUTPUT, "--update")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(baseline.read_text(encoding="utf-8"))["files"],
                         {"skillsmgr/scopes.py": 1, "skillsmgr/store.py": 2})

    def test_a_different_mypy_version_is_refused(self):
        code, _, err = self._main(self._baseline({"skillsmgr/store.py": 2}), _OUTPUT, version="9.9")
        self.assertEqual(code, 1)
        self.assertIn("recorded with mypy 2.4.1", err)

    def test_the_committed_baseline_is_well_formed_and_only_names_package_files(self):
        data = typecheck.load_baseline()
        self.assertRegex(data["mypy"], r"^\d+\.\d+")
        lock = (typecheck.ROOT / "requirements-typecheck.txt").read_text(encoding="utf-8")
        self.assertIn(f"mypy=={data['mypy']} \\", lock)
        for path in data["files"]:
            self.assertTrue(path.startswith("skillsmgr/") and (typecheck.ROOT / path).is_file(), path)


if __name__ == "__main__":
    unittest.main()
