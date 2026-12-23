"""Hermetic tests for tools/factory/golden.py, the frozen golden set of past fixes.

Each test builds a tiny git repository with one bug and its fix, so nothing
depends on this repository's own history or a network.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tools.factory import golden

ROOT = Path(__file__).resolve().parent.parent
_BUGGY = "def add(a, b):\n    return a - b\n"
_FIXED = "def add(a, b):\n    return a + b\n"
_TEST_BEFORE = (
    "import unittest\nfrom sneck import calc\n\n"
    "class CalcTests(unittest.TestCase):\n"
    "    def test_exists(self):\n        self.assertTrue(callable(calc.add))\n"
)
_TEST_AFTER = _TEST_BEFORE + "\n    def test_add(self):\n        self.assertEqual(calc.add(2, 3), 5)\n"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        cwd=repo, capture_output=True, text=True, check=True).stdout


@unittest.skipUnless(shutil.which("git"), "git is required")
class GoldenSetTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.repo = self.base / "repo"
        (self.repo / "sneck").mkdir(parents=True)
        (self.repo / "tests").mkdir()
        _git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "sneck" / "__init__.py").write_text("", encoding="utf-8")
        (self.repo / "sneck" / "calc.py").write_text(_BUGGY, encoding="utf-8")
        (self.repo / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.repo / "tests" / "test_calc.py").write_text(_TEST_BEFORE, encoding="utf-8")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "feat: add calc")
        self.parent = _git(self.repo, "rev-parse", "HEAD").strip()
        (self.repo / "sneck" / "calc.py").write_text(_FIXED, encoding="utf-8")
        (self.repo / "tests" / "test_calc.py").write_text(_TEST_AFTER, encoding="utf-8")
        _git(self.repo, "commit", "-qam", "fix: add numbers instead of subtracting\n\n"
             "calc.add returned a - b.\n\nCo-Authored-By: Someone <x@example.invalid>")
        self.fix = _git(self.repo, "rev-parse", "HEAD").strip()

    def tearDown(self):
        self._tmp.cleanup()

    def _case(self) -> dict:
        return golden.mine(self.repo, self.fix)

    def test_mine_finds_the_fail_to_pass_and_pass_to_pass_tests(self):
        case = self._case()
        self.assertEqual(case["fix"], self.fix)
        self.assertEqual(case["parent"], self.parent)
        self.assertEqual(case["tests"], ["tests/test_calc.py"])
        self.assertEqual(case["fail_to_pass"], ["tests.test_calc.CalcTests.test_add"])
        self.assertEqual(case["pass_to_pass"], ["tests.test_calc.CalcTests.test_exists"])
        self.assertEqual(case["id"], "add-numbers-instead-of-subtracting")
        self.assertIn("calc.add returned a - b.", case["issue"])
        self.assertNotIn("Co-Authored-By", case["issue"])
        golden._check_case(case, 0)
        self.assertEqual(_git(self.repo, "worktree", "list").count("\n"), 1, "no worktree left behind")

    def test_mine_refuses_a_commit_whose_tests_pass_without_it(self):
        (self.repo / "sneck" / "calc.py").write_text(_FIXED + "\n# comment\n", encoding="utf-8")
        (self.repo / "tests" / "test_calc.py").write_text(_TEST_AFTER + "\n", encoding="utf-8")
        _git(self.repo, "commit", "-qam", "fix: nothing that a test sees")
        with self.assertRaisesRegex(golden.GoldenError, "no test fails without the fix"):
            golden.mine(self.repo, "HEAD")

    def test_verify_accepts_a_sound_case_and_names_a_wrong_one(self):
        case = self._case()
        self.assertEqual(golden.verify_case(self.repo, case), [])
        wrong = dict(case, fail_to_pass=case["pass_to_pass"])
        problems = golden.verify_case(self.repo, wrong)
        self.assertEqual(problems, ["tests.test_calc.CalcTests.test_exists passes without the fix"])

    def test_prepared_tree_scores_unresolved_until_the_bug_is_fixed(self):
        case = self._case()
        tree = self.base / "agent"
        golden.prepare(self.repo, case, tree)
        try:
            self.assertEqual((tree / "ISSUE.md").read_text(encoding="utf-8"), case["issue"] + "\n")
            self.assertNotIn("test_add", (tree / "tests" / "test_calc.py").read_text(encoding="utf-8"))
            report = golden.score_tree(self.repo, case, tree)
            self.assertEqual((report["status"], report["f2p"], report["p2p"]), ("UNRESOLVED", "0/1", "1/1"))
            (tree / "sneck" / "calc.py").write_text(_FIXED, encoding="utf-8")
            report = golden.score_tree(self.repo, case, tree)
            self.assertEqual((report["status"], report["f2p"], report["p2p"]), ("RESOLVED", "1/1", "1/1"))
            # Scoring copies the tree, so the agent's tree keeps no hidden tests.
            self.assertNotIn("test_add", (tree / "tests" / "test_calc.py").read_text(encoding="utf-8"))
            with self.assertRaisesRegex(golden.GoldenError, "already exists"):
                golden.prepare(self.repo, case, tree)
        finally:
            _git(self.repo, "worktree", "remove", "--force", str(tree))


class GoldenSetFileTests(unittest.TestCase):
    def _write(self, cases) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "cases.json"
        path.write_text(json.dumps({"schema_version": 1, "cases": cases}), encoding="utf-8")
        return path

    def _valid(self, case_id="a-case") -> dict:
        return {"id": case_id, "fix": "a" * 40, "parent": "b" * 40, "tests": ["tests/test_calc.py"],
                "fail_to_pass": ["tests.test_calc.T.test_x"], "pass_to_pass": [], "issue": "Bug."}

    def test_every_fifth_case_is_held_out(self):
        cases = [self._valid(f"case-{i}") for i in range(10)]
        held = [c["id"] for c in golden.split(cases, "held-out")]
        self.assertEqual(held, ["case-4", "case-9"])
        self.assertEqual(len(golden.split(cases, "dev")), 8)

    def test_malformed_cases_are_refused_with_a_reason(self):
        broken = [
            (dict(self._valid(), fix="abc"), "full commit SHA"),
            (dict(self._valid(), fail_to_pass=[]), "fail_to_pass is empty"),
            (dict(self._valid(), fail_to_pass=["tests.test_other.T.test_x"]), "not in the case's test files"),
            (dict(self._valid(), tests=["../escape.py"]), "tests/test_"),
            (dict(self._valid(), id="Bad Id"), "id must be"),
            (dict(self._valid(), issue=" "), "issue text"),
        ]
        for case, message in broken:
            with self.subTest(message=message):
                with self.assertRaisesRegex(golden.GoldenError, message):
                    golden.load_cases(self._write([case]))
        with self.assertRaisesRegex(golden.GoldenError, "duplicate case id"):
            golden.load_cases(self._write([self._valid(), self._valid()]))

    def test_the_cli_reports_an_unknown_case_cleanly(self):
        path = self._write([self._valid()])
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            code = golden.main(["--cases", str(path), "verify", "--case", "missing"])
        self.assertEqual(code, 2)
        self.assertIn("unknown case: missing", err.getvalue())

    def test_the_committed_golden_set_is_well_formed_and_large_enough(self):
        cases = golden.load_cases()
        self.assertGreaterEqual(len(cases), 10)
        self.assertLessEqual(len(cases), 20)
        self.assertTrue(golden.split(cases, "held-out"))
        shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                                 capture_output=True, text=True)
        if shutil.which("git") and shallow.returncode == 0 and shallow.stdout.strip() == "false":
            for case in cases:
                for key in ("fix", "parent"):
                    found = subprocess.run(["git", "cat-file", "-e", case[key] + "^{commit}"], cwd=ROOT)
                    self.assertEqual(found.returncode, 0, f"{case['id']}: {key} is not in the history")


if __name__ == "__main__":
    unittest.main()
