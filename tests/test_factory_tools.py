"""The factory's gate runner and test-proof tool report honestly."""
from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "factory"))
import gates  # noqa: E402
import prove  # noqa: E402


def _quiet(function, *args):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = function(*args)
    return code, out.getvalue()


class GateVerdicts(unittest.TestCase):
    def test_all_passing_is_green(self):
        line, code = gates.verdict_line("fast", 3, [], [])
        self.assertEqual(code, 0)
        self.assertIn("status=GREEN passed=3 failed=0 failing=none misconfigured=none", line)

    def test_a_gate_that_cannot_run_is_never_green(self):
        line, code = gates.verdict_line("full", 8, [], ["browser"])
        self.assertEqual(code, 2)
        self.assertIn("status=MISCONFIGURED", line)

    def test_a_failure_outranks_a_missing_gate(self):
        line, code = gates.verdict_line("deep", 1, ["docs"], ["browser"])
        self.assertEqual(code, 1)
        self.assertIn("status=RED", line)
        self.assertIn("failing=docs", line)

    def test_run_reports_failing_and_missing_steps(self):
        steps = [("good", [sys.executable, "-c", "pass"], {}, ""),
                 ("bad", [sys.executable, "-c", "raise SystemExit(3)"], {}, ""),
                 ("absent", None, {}, "no tool")]
        with tempfile.TemporaryDirectory() as out, mock.patch.object(gates, "plan", return_value=steps):
            code, text = _quiet(gates.run, "full", Path(out), Path(out))
        self.assertEqual(code, 1)
        self.assertIn("failing=bad misconfigured=absent", text.splitlines()[-1])

    def test_full_without_a_browser_driver_is_misconfigured(self):
        with tempfile.TemporaryDirectory() as out, mock.patch.dict("os.environ", {"NODE_PATH": out}):
            browser = [step for step in gates.plan("full", Path(out)) if step[0] == "browser"]
        self.assertIsNone(browser[0][1])


@unittest.skipUnless(shutil.which("git"), "git is required")
class TestProof(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name) / "repo"
        self.repo.mkdir()
        self._git("init", "--quiet")
        self._write("value.py", "VALUE = 1\n")
        self.base = self._commit("base")
        self._write("value.py", "VALUE = 2\n")
        self._write("check.py", "import value\nassert value.VALUE == 2\n")
        self._commit("change")

    def _git(self, *args):
        identity = ("-c", "user.email=t@example.test", "-c", "user.name=t", "-c", "commit.gpgsign=false")
        return subprocess.run(["git", *identity, *args], cwd=self.repo, check=True,
                              capture_output=True, text=True).stdout.strip()

    def _write(self, name, text):
        (self.repo / name).write_text(text, encoding="utf-8")

    def _commit(self, message):
        self._git("add", "-A")
        self._git("commit", "--quiet", "-m", message)
        return self._git("rev-parse", "HEAD")

    def _prove(self, code):
        return _quiet(prove.prove, self.repo, self.base, ["check.py"], [sys.executable, "-c", code])

    def test_a_test_that_needs_the_change_is_proven(self):
        code, text = self._prove("import runpy, sys; sys.path.insert(0, '.'); runpy.run_path('check.py')")
        self.assertEqual(code, 0, text)
        self.assertIn("status=PROVEN", text)

    def test_a_command_that_fails_anyway_proves_nothing(self):
        code, text = self._prove("raise SystemExit(1)")
        self.assertEqual(code, 2, text)
        self.assertIn("command-fails-with-the-change", text)

    def test_a_command_that_cannot_start_is_misconfigured(self):
        code, text = _quiet(prove.prove, self.repo, self.base, ["check.py"], ["no-such-program-here"])
        self.assertEqual(code, 2, text)

    def test_a_test_path_outside_the_change_is_misconfigured(self):
        code, text = _quiet(prove.prove, self.repo, self.base, ["chekc.py"], [sys.executable, "-c", "pass"])
        self.assertEqual(code, 2, text)
        self.assertIn("test-path-not-in-the-change", text)

    def test_a_dot_slash_test_path_is_still_kept(self):
        code, text = _quiet(prove.prove, self.repo, self.base, ["./check.py"], [sys.executable, "-c", "pass"])
        self.assertIn("status=VACUOUS", text)

    def test_a_test_that_passes_without_the_change_is_vacuous(self):
        code, text = self._prove("pass")
        self.assertEqual(code, 1, text)
        self.assertIn("status=VACUOUS", text)

    def test_the_command_line_takes_the_base_the_tests_and_the_command(self):
        with mock.patch.object(prove, "prove", return_value=0) as run:
            prove.main(["HEAD~1", "--test", "a.py", "--test", "b", "--", "run", "--test", "kept"])
        self.assertEqual(run.call_args.args[1:], ("HEAD~1", ["a.py", "b"], ["run", "--test", "kept"]))

    def test_the_callers_tree_is_left_alone(self):
        self._write("notes.txt", "uncommitted\n")
        self._prove("pass")
        self.assertEqual((self.repo / "value.py").read_text(encoding="utf-8"), "VALUE = 2\n")
        self.assertEqual((self.repo / "notes.txt").read_text(encoding="utf-8"), "uncommitted\n")
        self.assertEqual(len(self._git("worktree", "list").splitlines()), 1)

    def test_an_unknown_base_is_misconfigured(self):
        code, text = _quiet(prove.prove, self.repo, "no-such-ref", ["check.py"], [sys.executable, "-c", "pass"])
        self.assertEqual(code, 2)
        self.assertIn("status=MISCONFIGURED", text)


if __name__ == "__main__":
    unittest.main()
