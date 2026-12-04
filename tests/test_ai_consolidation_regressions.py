"""Offline checks for shared review and grading behavior."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skillsmgr import ai, ai_edit, ai_errors, ai_runs, cli_ai, evals, trial_stats


class ConsolidationTests(unittest.TestCase):
    def test_reviewed_plan_requires_literal_true(self):
        run = ai.AiRun.__new__(ai.AiRun)
        inputs = ["scope", "request"]
        with mock.patch.object(ai.AiRun, "review_plan", return_value={"plan": "p"}) as review:
            for value in (None, False, 1, "true"):
                self.assertEqual(run.reviewed_plan({"reviewed": value}, inputs), {})
            review.assert_not_called()
            payload = {"reviewed": True}
            self.assertEqual(run.reviewed_plan(payload, inputs), {"plan": "p"})
            review.assert_called_once_with(payload, inputs)

    def test_trial_grading_keeps_incomplete_and_ungraded_results_unknown(self):
        grade = {"graded": True, "passed": 1, "total": 1,
                 "assertions": [{"passed": True}]}
        for complete, expected in ((False, None), (True, True)):
            self.assertEqual(ai_edit._passed({"complete": complete, "grade": grade}), expected)
        self.assertIsNone(ai_edit._passed({"complete": True, "grade": None}))
        self.assertIsNone(trial_stats.observation(1, "v", 1, None, 0)["passed"])
        self.assertIsNone(trial_stats.observation(1, "v", 1,
                          {"graded": True, "passed": None, "total": 1}, 0)["passed"])
        self.assertTrue(trial_stats.observation(1, "v", 1, grade, 0)["passed"])
        self.assertFalse(ai_edit._passed({"complete": True, "grade": {**grade, "passed": 0}}))

    def test_record_grades_once_and_benchmark_ignores_unknown_case(self):
        cases = [{"id": 1, "assertions": [{"type": "contains", "value": "yes"}]}]
        runs = [{"case": 1, "output": "yes"}]
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(evals, "grade_output", wraps=evals.grade_output) as grade:
                result = evals.record_runs(Path(tmp), 1, cases, runs)
                self.assertEqual(grade.call_count, 1)
            self.assertEqual(result["benchmark"]["variants"]["with_skill"]["pass_rate"], 1.0)
        self.assertEqual(evals.benchmark(cases, [{"case": 2, "output": "x", "variant": "with_skill"}])["variants"], {})

    def test_cli_damaged_newer_run_remains_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_runs.save_run(root, {"kind": "trigger-test", "scope": "agents", "prompt_source": "saved"})
            damaged = ai_runs.runs_dir(root) / "trigger-test-20990101T000000Z-deadbeef.json"
            damaged.write_text("{broken", encoding="utf-8")
            # Sort uses mtime, not the timestamp in the filename.
            import os
            os.utime(damaged, (2_000_000_000, 2_000_000_000))
            with self.assertRaises(ai_errors.AiError):
                cli_ai._baseline(root, "agents", None)


if __name__ == "__main__":
    unittest.main()
