"""Hermetic tests for tools/mutation.py, the weekly mutmut runner.

A fake mutmut stands in for the real one, so the suite stays stdlib-only and
fast; the real tool runs only in the weekly workflow.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tools import mutation

_FAKE_MUTMUT = r"""
import json, os, pathlib, sys, time
command = sys.argv[1]
mode = os.environ.get("FAKE_MUTMUT_MODE", "ok")
here = pathlib.Path.cwd()
if command == "run":
    pathlib.Path("seen-config.txt").write_text(pathlib.Path("setup.cfg").read_text())
    pathlib.Path("seen-tmpdir.txt").write_text(os.environ["TMPDIR"])
    if mode == "fail":
        print("Failed to run clean test")
        sys.exit(1)
    pathlib.Path("mutants").mkdir(exist_ok=True)
    if mode == "slow":
        time.sleep(60)
    sys.exit(0)
if command == "export-cicd-stats":
    (here / "mutants" / "mutmut-cicd-stats.json").write_text(json.dumps(
        {"killed": 7, "survived": 2, "total": 10, "no_tests": 1, "skipped": 0,
         "suspicious": 0, "timeout": 0, "segfault": 0}))
if command == "results":
    print("    sneck.path_safety.x_a__mutmut_1: survived")
    print("    sneck.path_safety.x_b__mutmut_3: no tests")
    print("    sneck.path_safety.x_c__mutmut_2: survived")
"""


@unittest.skipUnless(shutil.which("git"), "git is required")
class MutationToolTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.repo = base / "repo"
        for name in ("sneck/__init__.py", "sneck/path_safety.py", "tests/test_x.py",
                     "docs/a.md", "check_docs.py"):
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text("# fixture\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "add", "-A"], cwd=self.repo, check=True)
        self.fake = base / "fake_mutmut.py"
        self.fake.write_text(_FAKE_MUTMUT, encoding="utf-8")
        patcher = mock.patch.object(mutation, "mutmut_command", return_value=[sys.executable, str(self.fake)])
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def _keep_scratch(self):
        """Capture the scratch work tree before it is deleted."""
        seen = {}
        real_run = mutation._run

        def spy(command, cwd, env, timeout):
            result = real_run(command, cwd, env, timeout)
            if command[-1] == "run" and (cwd / "seen-config.txt").exists():
                seen["config"] = (cwd / "seen-config.txt").read_text(encoding="utf-8")
                seen["tmpdir"] = Path((cwd / "seen-tmpdir.txt").read_text(encoding="utf-8"))
                seen["tmpdir_mode"] = seen["tmpdir"].stat().st_mode & 0o777
            return result
        return seen, mock.patch.object(mutation, "_run", side_effect=spy)

    def test_runs_in_a_scratch_copy_and_reports_counts_and_survivors(self):
        seen, patch = self._keep_scratch()
        with patch:
            report = mutation.run_module(self.repo, "path_safety", time_limit=30)
        self.assertTrue(report["finished"])
        self.assertEqual(report["stats"]["killed"], 7)
        self.assertEqual(report["stats"]["survived"], 2)
        self.assertEqual(report["survivors"], ["sneck.path_safety.x_a__mutmut_1",
                                               "sneck.path_safety.x_c__mutmut_2"])
        self.assertIn("only_mutate=sneck/path_safety.py", seen["config"])
        self.assertIn("  docs\n", seen["config"])
        self.assertIn("  check_docs.py\n", seen["config"])
        self.assertNotIn("  sneck\n", seen["config"])
        if os.name == "posix":
            self.assertEqual(seen["tmpdir_mode"], 0o700)
        self.assertFalse((self.repo / "setup.cfg").exists())
        self.assertFalse((self.repo / "mutants").exists())
        text = mutation.summary(report)
        self.assertIn("Killed 7 of 9 tested mutants (77.8%)", text)
        self.assertIn("- `sneck.path_safety.x_c__mutmut_2`", text)
        self.assertNotIn("time limit", text)

    @unittest.skipUnless(os.name == "posix", "process-group kill is exercised on POSIX")
    def test_a_run_that_hits_its_time_limit_reports_partial_counts(self):
        with mock.patch.dict(os.environ, {"FAKE_MUTMUT_MODE": "slow"}):
            report = mutation.run_module(self.repo, "path_safety", time_limit=1)
        self.assertFalse(report["finished"])
        self.assertIn("hit its time limit", mutation.summary(report))

    def test_a_failed_clean_run_is_an_error_not_an_empty_report(self):
        with mock.patch.dict(os.environ, {"FAKE_MUTMUT_MODE": "fail"}):
            with self.assertRaisesRegex(mutation.MutationError, "Failed to run clean test"):
                mutation.run_module(self.repo, "path_safety", time_limit=30)

    def test_cli_writes_the_json_report_and_the_step_summary(self):
        out = Path(self._tmp.name) / "out"
        step = Path(self._tmp.name) / "summary.md"
        with mock.patch.object(mutation, "ROOT", self.repo), \
                mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(step)}), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(mutation.main(["path_safety", "--out", str(out)]), 0)
        report = json.loads((out / "path_safety.json").read_text(encoding="utf-8"))
        self.assertEqual(report["module"], "path_safety")
        self.assertIn("Mutation testing", step.read_text(encoding="utf-8"))


class MutationConfigTests(unittest.TestCase):
    def test_source_shape_tests_are_deselected_and_still_exist(self):
        config = mutation.mutmut_config("store", ["docs"])
        root = Path(mutation.__file__).resolve().parent.parent
        for node in mutation.SOURCE_SHAPE_TESTS:
            self.assertIn(f"  --deselect={node}\n", config)
            path, _cls, name = node.split("::")
            self.assertIn(f"def {name}(", (root / path).read_text(encoding="utf-8"), node)

    def test_only_the_listed_modules_can_be_mutated(self):
        with self.assertRaisesRegex(mutation.MutationError, "unknown module"):
            mutation.mutmut_config("../etc/passwd", ["docs"])
        with mock.patch("sys.stderr", new_callable=io.StringIO):
            with self.assertRaises(SystemExit):
                mutation.main(["store; rm -rf /", "--out", "x"])


if __name__ == "__main__":
    unittest.main()
