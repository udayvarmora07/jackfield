"""Contract tests for the file-based, advisory-only eval harness."""

from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.request import Request, urlopen

from skillsmgr import cli, evals


def _write_evals(skill_dir: Path, cases, skill_name="demo") -> Path:
    evals_dir = skill_dir / evals.EVALS_DIRNAME
    evals_dir.mkdir(parents=True, exist_ok=True)
    path = evals_dir / evals.EVALS_FILENAME
    path.write_text(json.dumps({"skill_name": skill_name, "evals": cases}), encoding="utf-8")
    return path


class LoadCasesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.skill = Path(self._tmp.name) / "demo"
        self.skill.mkdir()

    def test_missing_file_is_not_an_error(self):
        report = evals.load_cases(self.skill)
        self.assertFalse(report["present"])
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["cases"], [])

    def test_valid_file_is_normalized(self):
        _write_evals(self.skill, [
            {"id": 1, "prompt": "do the thing", "expected_output": "the thing done",
             "files": ["evals/files/input.csv"],
             "assertions": [{"type": "contains", "value": "done"}]},
        ])
        (self.skill / "evals" / "files").mkdir(parents=True)
        (self.skill / "evals" / "files" / "input.csv").write_text("a,b\n", encoding="utf-8")
        report = evals.load_cases(self.skill)
        self.assertTrue(report["present"])
        self.assertEqual(report["skill_name"], "demo")
        self.assertEqual(report["issues"], [])
        case = report["cases"][0]
        self.assertEqual(case["id"], 1)
        self.assertEqual(case["files"], ["evals/files/input.csv"])
        self.assertEqual(len(case["assertions"]), 1)

    def test_case_ids_default_to_position(self):
        _write_evals(self.skill, [{"prompt": "a", "expected_output": "b"}])
        report = evals.load_cases(self.skill)
        self.assertEqual([case["id"] for case in report["cases"]], [1])

    def test_malformed_documents_report_errors_without_raising(self):
        for body in ("{not json", "[1,2,3]", '{"evals": []}', '{"evals": "nope"}'):
            with self.subTest(body=body):
                (self.skill / "evals").mkdir(exist_ok=True)
                (self.skill / "evals" / "evals.json").write_text(body, encoding="utf-8")
                report = evals.load_cases(self.skill)
                self.assertEqual([issue["level"] for issue in report["issues"]], ["error"])
                self.assertEqual(report["cases"], [])

    def test_case_level_errors_and_duplicate_ids(self):
        _write_evals(self.skill, [
            {"id": 1, "prompt": "ok", "expected_output": "fine"},
            {"id": 1, "prompt": "dupe", "expected_output": "fine"},
            {"id": 2, "prompt": "", "expected_output": "fine"},
            {"id": 3, "prompt": "x", "expected_output": "y", "files": ["../escape.csv"]},
        ])
        report = evals.load_cases(self.skill)
        messages = [issue["message"] for issue in report["issues"]]
        self.assertEqual(len(report["cases"]), 1)
        self.assertTrue(any("duplicate id" in message for message in messages))
        self.assertTrue(any("prompt must be a non-empty string" in message for message in messages))
        self.assertTrue(any("stay inside the skill directory" in message for message in messages))

    def test_drive_prefixed_input_is_a_case_error_and_relative_paths_work(self):
        _write_evals(self.skill, [
            {"id": 1, "prompt": "windows input", "expected_output": "done",
             "files": ["C:/Windows/system32/input.csv"]},
            {"id": 2, "prompt": "relative input", "expected_output": "done",
             "files": ["inputs/input.csv"]},
        ])
        (self.skill / "inputs").mkdir()
        (self.skill / "inputs" / "input.csv").write_text("data\n", encoding="utf-8")

        report = evals.load_cases(self.skill)

        self.assertEqual([issue["level"] for issue in report["issues"]], ["error"])
        self.assertIn("case 1:", report["issues"][0]["message"])
        self.assertIn("stay inside the skill directory", report["issues"][0]["message"])
        self.assertEqual([case["id"] for case in report["cases"]], [2])
        self.assertEqual(report["cases"][0]["files"], ["inputs/input.csv"])

    def test_missing_input_file_is_a_warning(self):
        _write_evals(self.skill, [
            {"id": 1, "prompt": "x", "expected_output": "y", "files": ["evals/files/gone.csv"]},
        ])
        report = evals.load_cases(self.skill)
        self.assertEqual([issue["level"] for issue in report["issues"]], ["warning"])
        self.assertEqual(len(report["cases"]), 1)

    def _symlink(self, target: Path, link: Path) -> None:
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            link.symlink_to(target, target_is_directory=target.is_dir())
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlinks are unavailable on this platform: {exc}")

    def _outside_evals(self, name: str) -> Path:
        outside = Path(self._tmp.name) / name
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_text(json.dumps({
            "skill_name": "demo",
            "evals": [{"id": 1, "prompt": "outside-secret-prompt-7391",
                       "expected_output": "outside-secret-expected-7391",
                       "files": ["evals/files/input.csv"],
                       "assertions": [{"type": "contains", "value": "done"}]}],
        }), encoding="utf-8")
        (outside.parent / "files").mkdir(parents=True, exist_ok=True)
        (outside.parent / "files" / "input.csv").write_text("outside-secret-input-7391\n", encoding="utf-8")
        return outside

    def test_an_evals_file_link_outside_the_skill_is_missing(self):
        outside = self._outside_evals("outside/evals.json")
        self._symlink(outside, self.skill / "evals" / "evals.json")

        report = evals.load_cases(self.skill)

        self.assertFalse(report["present"])
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["cases"], [])
        self.assertNotIn("outside-secret", json.dumps(report))
        self.assertNotIn(str(outside), json.dumps(report))

    def test_an_evals_folder_link_outside_the_skill_is_missing(self):
        outside = self._outside_evals("outside/evals.json")
        self._symlink(outside.parent, self.skill / "evals")

        report = evals.load_cases(self.skill)

        self.assertFalse(report["present"])
        self.assertNotIn("outside-secret", json.dumps(report))

    def test_an_evals_file_link_inside_the_skill_still_loads(self):
        shared = self.skill / "shared-evals.json"
        shared.write_text(json.dumps({
            "skill_name": "demo",
            "evals": [{"id": 1, "prompt": "x", "expected_output": "y"}],
        }), encoding="utf-8")
        self._symlink(shared, self.skill / "evals" / "evals.json")

        report = evals.load_cases(self.skill)

        self.assertTrue(report["present"])
        self.assertEqual(report["cases"][0]["prompt"], "x")

    def test_case_files_are_read_when_the_skill_folder_is_reached_through_a_link(self):
        from skillsmgr.ai_evals import case_prompt

        _write_evals(self.skill, [
            {"id": 1, "prompt": "x", "expected_output": "y", "files": ["evals/files/input.csv"]},
        ])
        source = self.skill / "evals" / "files" / "input.csv"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("row-from-the-skill\n", encoding="utf-8")
        linked = Path(self._tmp.name) / "linked-skill"
        self._symlink(self.skill, linked)

        report = evals.load_cases(linked)

        self.assertEqual(report["issues"], [])
        self.assertIn("row-from-the-skill", case_prompt(linked, report["cases"][0]))

    def test_case_file_links_outside_the_skill_are_missing_and_unread(self):
        from skillsmgr.ai_evals import case_prompt

        outside = Path(self._tmp.name) / "outside-input-7391.csv"
        outside.write_text("outside-secret-input-7391\n", encoding="utf-8")
        _write_evals(self.skill, [
            {"id": 1, "prompt": "x", "expected_output": "y", "files": ["evals/files/input.csv"]},
        ])
        self._symlink(outside, self.skill / "evals" / "files" / "input.csv")

        report = evals.load_cases(self.skill)
        prompt = case_prompt(self.skill, report["cases"][0])

        self.assertEqual([issue["level"] for issue in report["issues"]], ["warning"])
        self.assertIn("input file(s) not found: evals/files/input.csv", report["issues"][0]["message"])
        self.assertNotIn("outside-secret", json.dumps(report))
        self.assertNotIn("outside-secret", prompt)

    def test_oversized_case_count_is_rejected(self):
        _write_evals(self.skill, [
            {"id": index, "prompt": "x", "expected_output": "y"}
            for index in range(evals.MAX_CASES + 1)
        ])
        report = evals.load_cases(self.skill)
        self.assertEqual([issue["level"] for issue in report["issues"]], ["error"])
        self.assertIn("more than", report["issues"][0]["message"])

    def test_assertion_validation(self):
        for assertion, expected in (
            ({"type": "unknown", "value": "x"}, "unsupported assertion type"),
            ({"type": "regex", "value": "("}, "invalid regex assertion pattern"),
            ({"type": "contains"}, "must be a non-empty string"),
            ({"type": "regex", "value": "a" * (evals.MAX_PATTERN_LENGTH + 1)}, "exceeds"),
        ):
            with self.subTest(assertion=assertion):
                _write_evals(self.skill, [
                    {"id": 1, "prompt": "x", "expected_output": "y", "assertions": [assertion]},
                ])
                report = evals.load_cases(self.skill)
                self.assertEqual([issue["level"] for issue in report["issues"]], ["error"])
                self.assertIn(expected, report["issues"][0]["message"])

    def test_action_assertion_names_are_bounded_ascii_identifiers(self):
        for kind in ("first_tool_call", "tool_called", "tool_not_called"):
            for value, valid in (("Read.File:1-x", True), ("pkg/Read", True), ("_" + "a" * 127, True),
                                 ("", False), ("a" * 129, False), (".tool", False),
                                 ("pkg/../tool", False), ("/tool", False), ("pkg/", False),
                                 ("two words", False), ("réad", False), (None, False)):
                with self.subTest(kind=kind, value=value):
                    _write_evals(self.skill, [{"prompt": "p", "expected_output": "e",
                                              "assertions": [{"type": kind, "value": value}]}])
                    report = evals.load_cases(self.skill)
                    self.assertEqual(not any(i["level"] == "error" for i in report["issues"]), valid)


class GradingTests(unittest.TestCase):
    def _case(self, assertions):
        return {"id": 1, "prompt": "p", "expected_output": "e", "assertions": assertions}

    def test_equals_contains_and_not_contains(self):
        cases = [
            ("equals", "Hello   World", "hello world", True),
            ("equals", "Hello", "Goodbye", False),
            ("contains", "the BAR chart", "bar", True),
            ("not_contains", "I cannot help", "I cannot", False),
        ]
        for kind, output, value, expected in cases:
            with self.subTest(kind=kind, output=output):
                case = self._case([{"type": kind, "value": value}])
                result = evals.grade_output(case, output)
                self.assertEqual(result["passed"], 1 if expected else 0)
                self.assertTrue(result["graded"])

    def test_case_sensitive_option(self):
        case = self._case([{"type": "contains", "value": "Bar", "case_sensitive": True}])
        self.assertEqual(evals.grade_output(case, "bar chart")["passed"], 0)
        self.assertEqual(evals.grade_output(case, "Bar chart")["passed"], 1)

    @unittest.skipUnless(hasattr(signal, "SIGALRM"), "regex assertions need SIGALRM (absent on Windows)")
    def test_regex_assertion(self):
        case = self._case([{"type": "regex", "value": r"\b\d+\b"}])
        self.assertEqual(evals.grade_output(case, "cleaned 4 rows")["passed"], 1)
        self.assertEqual(evals.grade_output(case, "no digits here")["passed"], 0)

    @unittest.skipIf(hasattr(signal, "SIGALRM"), "this platform can time a regex out")
    def test_regex_is_refused_where_it_cannot_be_timed_out(self):
        case = self._case([{"type": "regex", "value": "(a+)+$"}])
        result = evals.grade_output(case, "a" * 40000 + "b")
        self.assertEqual(result["passed"], 0)
        self.assertIn("not evaluated on this platform", result["assertions"][0]["detail"])

    def test_is_json(self):
        plain = self._case([{"type": "is_json"}])
        self.assertEqual(evals.grade_output(plain, '{"a": 1}')["passed"], 1)
        self.assertEqual(evals.grade_output(plain, "not json")["passed"], 0)
        valued = self._case([{"type": "is_json", "value": {"a": 1}}])
        self.assertEqual(evals.grade_output(valued, '{"a": 1}')["passed"], 1)
        self.assertEqual(evals.grade_output(valued, '{"a": 2}')["passed"], 0)

    @unittest.skipUnless(hasattr(signal, "SIGALRM"), "regex assertions need SIGALRM (absent on Windows)")
    def test_catastrophic_regex_is_aborted_instead_of_hanging(self):
        # A pattern that compiles can still hold the GIL for ever.
        case = self._case([{"type": "regex", "value": "(a+)+$"}])
        started = time.monotonic()
        result = evals.grade_output(case, "a" * 40000 + "b")
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, evals.REGEX_TIMEOUT_SECONDS + 3)
        self.assertEqual(result["passed"], 0)
        detail = result["assertions"][0]["detail"]
        self.assertIn("exceeded", detail)

    def test_a_pattern_longer_than_the_documented_limit_is_refused(self):
        case = {"assertions": [{"type": "regex", "value": "a" * (evals.MAX_PATTERN_LENGTH + 1)}]}
        result = evals.grade_output(case, "anything")
        self.assertEqual(result["passed"], 0)
        self.assertIn("exceeds", result["assertions"][0]["detail"])

    def test_case_without_assertions_is_ungraded(self):
        result = evals.grade_output(self._case([]), "anything")
        self.assertFalse(result["graded"])
        self.assertIsNone(result["passed"])
        self.assertEqual(result["total"], 0)

    def test_output_bounds(self):
        with self.assertRaises(ValueError):
            evals.grade_output(self._case([]), "x" * (evals.MAX_OUTPUT_TEXT + 1))
        with self.assertRaises(ValueError):
            evals.grade_output(self._case([]), 5)

    def test_action_assertions_use_exact_case_and_order(self):
        assertions = [
            {"type": "first_tool_call", "value": "Read.File"},
            {"type": "tool_called", "value": "edit_file"},
            {"type": "tool_not_called", "value": "read.file"},
        ]
        case = self._case(assertions)
        trace = {"complete": True, "tool_calls": ["Read.File", "edit_file", "edit_file"]}
        result = evals.grade_output(case, "", action_trace=trace)
        self.assertTrue(result["graded"])
        self.assertEqual(result["passed"], 3)
        self.assertEqual([a["passed"] for a in result["assertions"]], [True, True, True])
        reversed_trace = {"complete": True, "tool_calls": ["edit_file", "Read.File"]}
        self.assertEqual(evals.grade_output(case, "", action_trace=reversed_trace)["passed"], 2)
        empty = evals.grade_output(case, "", action_trace={"complete": True, "tool_calls": []})
        self.assertEqual([a["passed"] for a in empty["assertions"]], [False, False, True])

    def test_missing_and_partial_action_evidence_make_mixed_case_ungraded(self):
        case = self._case([{"type": "contains", "value": "done"},
                           {"type": "tool_called", "value": "Read"},
                           {"type": "tool_not_called", "value": "Write"}])
        for trace in (None, {"complete": False, "tool_calls": ["Read"]}):
            with self.subTest(trace=trace):
                result = evals.grade_output(case, "done", action_trace=trace)
                self.assertFalse(result["graded"])
                self.assertIsNone(result["passed"])
                self.assertEqual([a["passed"] for a in result["assertions"]], [True, None, None])


class WorkspaceTests(unittest.TestCase):
    def test_workspace_defaults_live_outside_the_skills_tree(self):
        data_dir = Path("/data")
        self.assertEqual(
            evals.workspace_for(data_dir, "demo"),
            Path("/data/evals/demo-workspace"),
        )
        self.assertEqual(
            evals.workspace_beside(Path("/repo/demo")),
            Path("/repo/demo-workspace"),
        )

    def test_workspace_rejects_a_traversal_name(self):
        with self.assertRaises(ValueError):
            evals.workspace_for(Path("/data"), "../escape")

    def test_iteration_and_directory_validation(self):
        with self.assertRaises(ValueError):
            evals.iteration_dir(Path("/w"), 0)
        with self.assertRaises(ValueError):
            evals.iteration_dir(Path("/w"), True)
        with self.assertRaises(ValueError):
            evals.case_dir(Path("/w"), 1, "../escape")
        with self.assertRaises(ValueError):
            evals.variant_dir(Path("/w"), 1, "eval-x", "wrong_variant")
        self.assertEqual(
            evals.variant_dir(Path("/w"), 2, "eval-x", "with_skill"),
            # The harness resolves paths, which adds the drive letter on Windows.
            Path("/w").resolve() / "iteration-2" / "eval-x" / "with_skill",
        )

    def test_next_iteration_is_numeric_and_ignores_other_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("iteration-2", "iteration-11", "iteration-x", "iteration-3z"):
                (root / name).mkdir()
            self.assertEqual(evals.next_iteration(root), 12)
            self.assertEqual(evals.iteration_dir(root, 12).name, "iteration-12")
            self.assertEqual(evals.next_iteration(root / "missing"), 1)

    def test_workspace_for_dir_keeps_the_store_skills_tree_clean(self):
        data_dir = Path("/data")
        self.assertEqual(
            evals.workspace_for_dir(Path("/data/skills/demo"), data_dir, "demo"),
            Path("/data/evals/demo-workspace"),
        )
        self.assertEqual(
            evals.workspace_for_dir(Path("/repo/demo"), data_dir, "demo"),
            Path("/repo/demo-workspace"),
        )

    def test_case_slugs_are_derived_and_deduplicated(self):
        cases = [
            {"id": 1, "prompt": "I have a CSV of monthly sales!", "slug": None},
            {"id": 2, "prompt": "I have a CSV of monthly sales!", "slug": None},
            {"id": 3, "prompt": "x", "slug": "Top Months Chart"},
        ]
        self.assertEqual(
            evals.case_slugs(cases),
            ["eval-i-have-a-csv-of-monthly", "eval-i-have-a-csv-of-monthly-2", "eval-top-months-chart"],
        )

    def test_case_slugs_fall_back_for_unnamable_prompts(self):
        self.assertEqual(evals.case_slugs([{"id": 7, "prompt": "!!!", "slug": None}]), ["eval-case-7"])


class ScoreAndRecordTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.cases = [
            {"id": 1, "prompt": "top months", "expected_output": "chart",
             "assertions": [{"type": "contains", "value": "bar chart"}]},
            {"id": 2, "prompt": "clean csv", "expected_output": "count", "assertions": []},
        ]
        self.runs = [
            {"case": 1, "variant": "with_skill", "output": "bar chart of top months", "duration_ms": 900, "tokens": 120},
            {"case": 1, "variant": "without_skill", "output": "no idea"},
            {"case": 2, "variant": "with_skill", "output": "cleaned"},
        ]

    def test_score_runs_reports_a_baseline_delta(self):
        scored = evals.score_runs(self.cases, self.runs)
        benchmark = scored["benchmark"]
        self.assertEqual(benchmark["variants"]["with_skill"]["cases_passed"], 1)
        self.assertEqual(benchmark["variants"]["with_skill"]["pass_rate"], 1.0)
        self.assertEqual(benchmark["variants"]["without_skill"]["pass_rate"], 0.0)
        self.assertEqual(benchmark["delta"], 1.0)
        self.assertEqual(benchmark["ungraded_cases"], 1)
        self.assertTrue(benchmark["advisory"])
        self.assertIn("advisory-only", benchmark["policy"])

    def test_duplicate_case_variant_pairs_are_rejected(self):
        runs = [{"case": 1, "output": "first"}, {"case": 1, "output": "second"}]
        with self.assertRaises(ValueError) as caught:
            evals.normalize_runs(self.cases, runs)
        self.assertIn("duplicate (case, variant) pair", str(caught.exception))

    def test_invalid_runs_are_rejected(self):
        for runs, expected in (
            ([{"case": 99, "output": "x"}], "unknown eval case"),
            ([{"case": True, "output": "x"}], "unknown eval case"),
            ([{"case": [1], "output": "x"}], "unknown eval case"),
            ([{"case": 1, "variant": "nope", "output": "x"}], "unsupported variant"),
            ([{"case": 1}], "output must be a string"),
            ([{"case": 1, "output": "x", "tokens": -1}], "non-negative"),
            ([{"case": 1, "output": "x" * (evals.MAX_OUTPUT_TEXT + 1)}], "exceeds"),
            ([{"case": 1, "output": "x"}, {"case": 1, "output": "y"}], "duplicate (case, variant) pair"),
            ("nope", "non-empty list"),
            ([], "non-empty list"),
        ):
            with self.subTest(runs=str(runs)[:40]):
                with self.assertRaises(ValueError) as caught:
                    evals.score_runs(self.cases, runs)
                self.assertIn(expected, str(caught.exception))

    def test_action_trace_validation_rejects_malformed_data_before_mutation(self):
        workspace = self.root / "workspace"
        evals.record_runs(workspace, 1, self.cases, self.runs)
        before = {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
        boundary = {"complete": True, "tool_calls": ["x" * 128] * 128}
        normalized = evals.normalize_runs(self.cases, [{"case": 1, "output": "ok", "action_trace": boundary}])
        self.assertEqual(normalized[0]["action_trace"], boundary)
        bad_traces = [None, {}, {"complete": True}, {"complete": 1, "tool_calls": []},
                      {"complete": True, "tool_calls": None},
                      {"complete": True, "tool_calls": [], "extra": 1},
                      {"complete": True, "tool_calls": ["x"] * 129},
                      {"complete": True, "tool_calls": [""]},
                      {"complete": True, "tool_calls": ["bad name"]},
                      {"complete": True, "tool_calls": ["é"]},
                      {"complete": True, "tool_calls": ["x" * 129]}]
        for trace in bad_traces:
            with self.subTest(trace=repr(trace)[:100]):
                with self.assertRaises(ValueError):
                    evals.record_runs(workspace, 1, self.cases,
                                      [{"case": 1, "output": "ok", "action_trace": trace}])
                after = {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
                self.assertEqual(after, before)

    def test_action_traces_flow_into_scoring_and_persisted_grading(self):
        cases = [{"id": 1, "prompt": "action", "expected_output": "done",
                  "assertions": [{"type": "contains", "value": "done"},
                                 {"type": "tool_called", "value": "Read"}]},
                 {"id": 2, "prompt": "incomplete", "expected_output": "done",
                  "assertions": [{"type": "tool_not_called", "value": "Write"}]}]
        trace = {"complete": True, "tool_calls": ["Read", "Read"]}
        runs = [{"case": 1, "output": "done", "action_trace": trace},
                {"case": 2, "output": "done", "action_trace": {"complete": False, "tool_calls": []}}]
        scored = evals.score_runs(cases, runs)
        bucket = scored["benchmark"]["variants"]["with_skill"]
        self.assertEqual((bucket["cases"], bucket["graded"], bucket["cases_passed"], bucket["pass_rate"]),
                         (2, 1, 1, 1.0))
        self.assertFalse(scored["runs"][1]["graded"])
        self.assertIsNone(scored["runs"][1]["passed"])
        workspace = self.root / "action-workspace"
        evals.record_runs(workspace, 1, cases, runs)
        grading = json.loads((workspace / "iteration-1" / "eval-action" / "with_skill" / "grading.json").read_text())
        self.assertEqual(grading["action_trace"], trace)

    def test_record_runs_writes_the_documented_workspace_layout(self):
        workspace = self.root / "workspace"
        recorded = evals.record_runs(workspace, 1, self.cases, self.runs)
        iteration = workspace / "iteration-1"
        self.assertEqual(recorded["workspace"], str(iteration))
        self.assertTrue((iteration / "benchmark.json").is_file())
        graded = iteration / "eval-top-months" / "with_skill"
        self.assertEqual((graded / "outputs" / "output.txt").read_text(), "bar chart of top months")
        self.assertTrue((graded / "grading.json").is_file())
        timing = json.loads((graded / "timing.json").read_text())
        self.assertEqual(timing["duration_ms"], 900)
        self.assertEqual(timing["tokens"], 120)
        self.assertTrue(timing["recorded_at"].endswith("Z"))
        ungraded = iteration / "eval-clean-csv" / "with_skill" / "grading.json"
        self.assertFalse(json.loads(ungraded.read_text())["graded"])
        self.assertEqual(
            sorted(path.name for path in iteration.rglob("*.skillsmgr-tmp")), []
        )
        self.assertEqual(
            json.loads((iteration / "benchmark.json").read_text())["delta"], 1.0
        )

    def test_record_runs_failure_keeps_prior_iteration_intact(self):
        workspace = self.root / "workspace"
        evals.record_runs(workspace, 1, self.cases, self.runs)
        before = {
            path.relative_to(workspace / "iteration-1"): path.read_bytes()
            for path in (workspace / "iteration-1").rglob("*")
            if path.is_file()
        }
        real_write = evals.atomic_write_text
        calls = 0

        def fail_mid_record(path, text, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected mid-record failure")
            return real_write(path, text, **kwargs)

        with mock.patch.object(evals, "atomic_write_text", side_effect=fail_mid_record):
            with self.assertRaises(OSError):
                evals.record_runs(workspace, 1, self.cases, self.runs[:2])

        after = {
            path.relative_to(workspace / "iteration-1"): path.read_bytes()
            for path in (workspace / "iteration-1").rglob("*")
            if path.is_file()
        }
        self.assertEqual(after, before)
        self.assertEqual(
            [path for path in workspace.iterdir() if "skillsmgr" in path.name], []
        )

    def test_record_runs_interrupt_during_commit_restores_prior_iteration(self):
        workspace = self.root / "workspace"
        evals.record_runs(workspace, 1, self.cases, self.runs)
        final = workspace / "iteration-1"
        before = {p.relative_to(final): p.read_bytes() for p in final.rglob("*") if p.is_file()}
        real_replace = evals.os.replace
        interrupted = []

        def interrupting_replace(source, destination):
            if not interrupted and Path(destination) == final and Path(source).is_dir():
                interrupted.append(source)
                raise KeyboardInterrupt("injected interrupt during commit")
            return real_replace(source, destination)

        with mock.patch.object(evals.os, "replace", side_effect=interrupting_replace):
            with self.assertRaises(KeyboardInterrupt):
                evals.record_runs(workspace, 1, self.cases[:1], self.runs[:1])

        self.assertEqual(len(interrupted), 1)
        self.assertEqual({p.relative_to(final): p.read_bytes() for p in final.rglob("*") if p.is_file()}, before)
        self.assertEqual([path for path in workspace.iterdir() if "skillsmgr" in path.name], [])

    def test_record_runs_keeps_written_paths_lexical_for_existing_iteration_symlink(self):
        workspace = self.root / "workspace"
        external = self.root / "external-iteration"
        external.mkdir()
        (external / "sentinel.txt").write_text("keep", encoding="utf-8")
        workspace.mkdir()
        (workspace / "iteration-1").symlink_to(external, target_is_directory=True)

        recorded = evals.record_runs(workspace, 1, self.cases[:1], self.runs[:1])

        iteration = workspace / "iteration-1"
        self.assertEqual(recorded["workspace"], str(iteration))
        self.assertTrue(all(
            Path(path).is_relative_to(iteration) for path in recorded["written"]
        ))
        self.assertTrue((external / "sentinel.txt").is_file())
        self.assertFalse(iteration.is_symlink())

    def test_record_runs_preserves_backup_when_rollback_is_interrupted(self):
        workspace = self.root / "workspace"
        evals.record_runs(workspace, 1, self.cases, self.runs)
        real_replace = evals.os.replace
        calls = 0

        def failing_rollback(source, destination):
            nonlocal calls
            if not Path(source).is_dir():
                # File writes replace their temp copy too; only the
                # iteration-directory moves are being interrupted.
                return real_replace(source, destination)
            calls += 1
            if calls == 2:
                raise KeyboardInterrupt("injected interrupt during commit")
            if calls == 3:
                raise OSError("injected rollback failure")
            return real_replace(source, destination)

        with mock.patch.object(evals.os, "replace", side_effect=failing_rollback):
            with self.assertRaises(OSError) as caught:
                evals.record_runs(workspace, 1, self.cases[:1], self.runs[:1])

        self.assertIn("previous iteration is staged at", str(caught.exception))
        backups = list(workspace.glob("*.skillsmgr-backup"))
        self.assertEqual(len(backups), 1)
        self.assertTrue((backups[0] / "iteration-1" / "benchmark.json").is_file())

    def test_record_runs_replaces_iteration_and_removes_stale_outputs(self):
        workspace = self.root / "workspace"
        evals.record_runs(workspace, 1, self.cases, self.runs)
        evals.record_runs(workspace, 1, self.cases, self.runs[:1])
        iteration = workspace / "iteration-1"
        self.assertTrue((iteration / "eval-top-months" / "with_skill" / "grading.json").is_file())
        self.assertFalse((iteration / "eval-clean-csv").exists())
        self.assertFalse((iteration / "eval-top-months" / "without_skill").exists())
        self.assertEqual(
            [path for path in workspace.iterdir() if "skillsmgr" in path.name], []
        )

    def test_record_runs_never_touches_skill_files_or_the_index(self):
        from skillsmgr.store import Store

        data_dir = self.root / "data"
        store = Store(data_dir=data_dir)
        store.init_db()
        store.create("demo", "Use this when demoing")
        skill_dir = data_dir / "skills" / "demo"
        _write_evals(skill_dir, [{"id": 1, "prompt": "p", "expected_output": "e",
                                  "assertions": [{"type": "contains", "value": "x"}]}])
        before_skill = (skill_dir / "SKILL.md").read_bytes()

        def persisted_rows():
            # ``observed_at`` is stamped at read time, not persisted.
            rows = list(store.list())
            for row in rows:
                row.pop("observed_at", None)
            return rows

        before_rows = persisted_rows()
        # ``locks/`` holds empty advisory lock files, not skill data.
        lock_dir = str(data_dir / "locks")
        before_files = sorted(
            str(path.relative_to(data_dir))
            for path in data_dir.rglob("*")
            if path.is_file() and not str(path).startswith(lock_dir)
        )
        workspace = evals.workspace_for(data_dir, "demo")
        evals.record_runs(workspace, 1, evals.load_cases(skill_dir)["cases"], [
            {"case": 1, "variant": "with_skill", "output": "x marks the spot"},
        ])
        self.assertEqual((skill_dir / "SKILL.md").read_bytes(), before_skill)
        self.assertEqual(persisted_rows(), before_rows)
        after_files = [
            str(path.relative_to(data_dir))
            for path in data_dir.rglob("*")
            if path.is_file()
            and not str(path).startswith(str(workspace))
            and not str(path).startswith(lock_dir)
        ]
        self.assertEqual(sorted(after_files), before_files)


class EvalCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old_data = os.environ.get("SKILLS_MANAGER_DATA")
        os.environ["SKILLS_MANAGER_DATA"] = self._tmp.name

    def tearDown(self):
        if self._old_data is None:
            os.environ.pop("SKILLS_MANAGER_DATA", None)
        else:
            os.environ["SKILLS_MANAGER_DATA"] = self._old_data

    def invoke(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--data-dir", self._tmp.name, *argv])
        return code, out.getvalue(), err.getvalue()

    def _skill_with_evals(self, name="demo"):
        self.invoke(["create", name, "-d", "Use this when demoing"])
        skill_dir = Path(self._tmp.name) / "sneck" / "skills" / name
        _write_evals(skill_dir, [
            {"id": 1, "prompt": "do the demo", "expected_output": "demo done",
             "assertions": [{"type": "contains", "value": "demo"}]},
        ], skill_name=name)
        return skill_dir

    def test_validate_without_evals_flag_does_not_mention_evals(self):
        self._skill_with_evals()
        code, out, _ = self.invoke(["validate", "demo"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertNotIn("evals", out)
        self.assertEqual(out.strip(), "demo: ok")

    def test_validate_evals_reports_advisory_status(self):
        self._skill_with_evals()
        code, out, err = self.invoke(["validate", "demo", "--evals"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("1 case(s) in evals/evals.json (advisory-only)", out)
        self.assertIn("demo-workspace", out)
        self.assertEqual(err, "")

    def test_validate_evals_run_records_results_and_stays_advisory(self):
        skill_dir = self._skill_with_evals()
        before = (skill_dir / "SKILL.md").read_bytes()
        runs = Path(self._tmp.name) / "runs.json"
        runs.write_text(json.dumps({
            "iteration": 3,
            "runs": [
                {"case": 1, "variant": "with_skill", "output": "demo complete"},
                {"case": 1, "variant": "without_skill", "output": "no"},
            ],
        }), encoding="utf-8")
        code, out, err = self.invoke(["validate", "demo", "--evals-run", str(runs)])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("with_skill 1/1 case(s)", out)
        self.assertIn("with_skill - without_skill = +1.0000", out)
        benchmark = Path(self._tmp.name) / "sneck" / "evals" / "demo-workspace" / "iteration-3" / "benchmark.json"
        self.assertTrue(benchmark.is_file())
        self.assertEqual(err, "")
        self.assertEqual((skill_dir / "SKILL.md").read_bytes(), before)

    def test_validate_evals_run_json_shape(self):
        self._skill_with_evals()
        runs = Path(self._tmp.name) / "runs.json"
        runs.write_text(json.dumps([
            {"case": 1, "variant": "with_skill", "output": "demo"},
        ]), encoding="utf-8")
        code, out, _ = self.invoke(["validate", "demo", "--evals-run", str(runs), "--json"])
        self.assertEqual(code, cli.EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["valid"])
        report = payload["skills"][0]["evals"]
        self.assertEqual(report["recording"]["iteration"], 1)
        self.assertEqual(report["recording"]["benchmark"]["variants"]["with_skill"]["pass_rate"], 1.0)

    def test_validate_evals_run_imports_action_trace(self):
        skill = self._skill_with_evals()
        _write_evals(skill, [{"id": 1, "prompt": "demo", "expected_output": "done",
                              "assertions": [{"type": "first_tool_call", "value": "Read"},
                                             {"type": "tool_not_called", "value": "Write"}]}])
        runs = Path(self._tmp.name) / "runs.json"
        trace = {"complete": True, "tool_calls": ["Read", "Read"]}
        runs.write_text(json.dumps([{"case": 1, "output": "done", "action_trace": trace}]), encoding="utf-8")
        code, out, err = self.invoke(["validate", "demo", "--evals-run", str(runs), "--json"])
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        recording = json.loads(out)["skills"][0]["evals"]["recording"]
        self.assertEqual(recording["benchmark"]["variants"]["with_skill"]["pass_rate"], 1.0)
        grading = Path(recording["workspace"]) / "eval-demo" / "with_skill" / "grading.json"
        self.assertEqual(json.loads(grading.read_text())["action_trace"], trace)

    def test_validate_evals_run_rejects_workspace_inside_managed_skills_tree(self):
        # Eval output must not become managed skill data.
        skill_dir = self._skill_with_evals()
        override = skill_dir / "eval-workspace"
        runs = Path(self._tmp.name) / "runs.json"
        runs.write_text(json.dumps([{"case": 1, "output": "demo"}]), encoding="utf-8")
        code, out, err = self.invoke([
            "validate", "demo", "--evals-run", str(runs), "--workspace", str(override),
        ])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertEqual(out, "")
        self.assertIn("managed skills tree", err)
        self.assertFalse((override / "iteration-1" / "benchmark.json").exists())

    def test_validate_evals_run_rejects_workspace_symlink_resolving_inside_skills_tree(self):
        skill_dir = self._skill_with_evals()
        link = Path(self._tmp.name) / "workspace-link"
        link.symlink_to(skill_dir, target_is_directory=True)
        override = link / "eval-workspace"
        runs = Path(self._tmp.name) / "runs.json"
        runs.write_text(json.dumps([{"case": 1, "output": "demo"}]), encoding="utf-8")
        code, out, err = self.invoke([
            "validate", "demo", "--evals-run", str(runs), "--workspace", str(override),
        ])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertEqual(out, "")
        self.assertIn("managed skills tree", err)
        self.assertFalse((skill_dir / "eval-workspace" / "iteration-1" / "benchmark.json").exists())

    def test_validate_workspace_override(self):
        self._skill_with_evals()
        override = Path(self._tmp.name) / "custom-workspace"
        runs = Path(self._tmp.name) / "runs.json"
        runs.write_text(json.dumps([{"case": 1, "output": "demo"}]), encoding="utf-8")
        code, out, _ = self.invoke([
            "validate", "demo", "--evals-run", str(runs), "--workspace", str(override),
        ])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertTrue((override / "iteration-1" / "benchmark.json").is_file())
        self.assertIn(str(override), out)

    def test_validate_bad_runs_input_fails_cleanly(self):
        self._skill_with_evals()
        code, out, err = self.invoke(["validate", "demo", "--evals-run", str(Path(self._tmp.name) / "missing.json")])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertEqual(out, "")
        self.assertIn("eval runs file not found", err)
        self.assertNotIn("Traceback", err)
        bad = Path(self._tmp.name) / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        code, _, err = self.invoke(["validate", "demo", "--evals-run", str(bad)])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("not valid JSON", err)

    def test_explicit_runs_file_requires_a_runs_list(self):
        self._skill_with_evals()
        runs = Path(self._tmp.name) / "runs.json"
        workspace = Path(self._tmp.name) / "workspace"
        for document in ({}, {"runs": None}, {"runs": "output"}):
            with self.subTest(document=document):
                runs.write_text(json.dumps(document), encoding="utf-8")
                code, out, err = self.invoke([
                    "validate", "demo", "--evals-run", str(runs), "--workspace", str(workspace),
                ])
                self.assertEqual(code, cli.EXIT_ERROR)
                self.assertEqual(out, "")
                self.assertIn("runs must be a list", err)
                self.assertNotIn("Traceback", err)
                self.assertFalse(workspace.exists())

    def test_validate_evals_run_requires_a_single_target(self):
        self._skill_with_evals()
        self._skill_with_evals("demo-two")
        runs = Path(self._tmp.name) / "runs.json"
        runs.write_text(json.dumps([{"case": 1, "output": "demo"}]), encoding="utf-8")
        code, _, err = self.invoke(["validate", "demo", "--all", "--evals-run", str(runs)])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("exactly one skill", err)

    def test_malformed_evals_file_stays_advisory(self):
        skill_dir = self._skill_with_evals()
        (skill_dir / "evals" / "evals.json").write_text("{not json", encoding="utf-8")
        code, out, _ = self.invoke(["validate", "demo", "--evals"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("evals.json is unreadable", out)

    def test_symlink_alias_to_external_skill_keeps_workspace_outside_skills(self):
        external = Path(self._tmp.name) / "external" / "demo"
        external.mkdir(parents=True)
        skills_root = Path(self._tmp.name) / "sneck" / "skills"
        skills_root.mkdir(parents=True, exist_ok=True)
        alias = skills_root / "alias"
        alias.symlink_to(external, target_is_directory=True)
        workspace = evals.workspace_for_dir(alias, Path(self._tmp.name) / "sneck", "demo")
        self.assertEqual(workspace, Path(self._tmp.name) / "sneck" / "evals" / "demo-workspace")
        cases = [{"id": 1, "prompt": "demo", "expected_output": "done"}]
        evals.record_runs(workspace, 1, cases, [{"case": 1, "output": "demo"}])
        self.assertTrue((workspace / "iteration-1" / "benchmark.json").is_file())
        self.assertFalse((skills_root / "alias-workspace").exists())

    def test_validate_path_on_a_store_skill_keeps_workspaces_out_of_skills(self):
        skill_dir = self._skill_with_evals()
        runs = Path(self._tmp.name) / "runs.json"
        runs.write_text(json.dumps([{"case": 1, "output": "demo"}]), encoding="utf-8")
        code, out, err = self.invoke(["validate", "--path", str(skill_dir), "--evals-run", str(runs)])
        self.assertEqual(code, cli.EXIT_OK)
        skills_root = Path(self._tmp.name) / "sneck" / "skills"
        self.assertEqual(
            [path.name for path in skills_root.iterdir() if path.is_dir()], ["demo"]
        )
        self.assertTrue(
            (Path(self._tmp.name) / "sneck" / "evals" / "demo-workspace" / "iteration-1" / "benchmark.json").is_file()
        )
        self.assertIn("demo-workspace", out)

    def test_validate_path_outside_the_store_uses_the_beside_workspace(self):
        skill_dir = Path(self._tmp.name) / "checkout" / "demo"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: demo\ndescription: Use this when demoing\n---\n# Demo\n",
            encoding="utf-8",
        )
        _write_evals(skill_dir, [
            {"id": 1, "prompt": "demo", "expected_output": "done",
             "assertions": [{"type": "contains", "value": "demo"}]},
        ])
        runs = Path(self._tmp.name) / "runs.json"
        runs.write_text(json.dumps([{"case": 1, "output": "demo"}]), encoding="utf-8")
        code, out, _ = self.invoke(["validate", "--path", str(skill_dir), "--evals-run", str(runs)])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertTrue((Path(self._tmp.name) / "checkout" / "demo-workspace" / "iteration-1" / "benchmark.json").is_file())
        self.assertIn("demo-workspace", out)



class EvalRestTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old_data = os.environ.get("SKILLS_MANAGER_DATA")
        os.environ["SKILLS_MANAGER_DATA"] = self._tmp.name
        from skillsmgr.store import Store
        from skillsmgr.webapp import WebAppServer

        self.store = Store(data_dir=self._tmp.name)
        self.store.init_db()
        self.store.create("demo", "Use this when demoing")
        self.skill_dir = Path(self._tmp.name) / "skills" / "demo"
        _write_evals(self.skill_dir, [
            {"id": 1, "prompt": "demo", "expected_output": "done",
             "assertions": [{"type": "contains", "value": "demo"}]},
        ])
        self.server = WebAppServer(self.store, "127.0.0.1", 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        if self._old_data is None:
            os.environ.pop("SKILLS_MANAGER_DATA", None)
        else:
            os.environ["SKILLS_MANAGER_DATA"] = self._old_data

    def _stop_server(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.httpd.server_close()

    def post(self, path, payload):
        request = Request(
            self.server.url + path,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request) as response:
            return json.loads(response.read())

    def test_validate_without_evals_returns_only_valid_and_issues(self):
        payload = self.post("api/validate", {"name": "demo"})
        self.assertEqual(sorted(payload), ["issues", "valid"])
        self.assertFalse((Path(self._tmp.name) / "evals").exists())

    def test_validate_reports_evals_read_only(self):
        before = (self.skill_dir / "SKILL.md").read_bytes()
        payload = self.post("api/validate", {"name": "demo", "evals": True})
        self.assertTrue(payload["evals"]["present"])
        self.assertEqual(len(payload["evals"]["cases"]), 1)
        self.assertNotIn("recording", payload["evals"])
        self.assertEqual((self.skill_dir / "SKILL.md").read_bytes(), before)

    def test_validate_records_runs_inside_the_data_dir(self):
        payload = self.post("api/validate", {
            "name": "demo",
            "runs": [{"case": 1, "variant": "with_skill", "output": "demo!"}],
            "iteration": 2,
        })
        workspace = Path(payload["evals"]["recording"]["workspace"])
        self.assertTrue(workspace.is_dir())
        self.assertTrue(str(workspace).startswith(str(Path(self._tmp.name))))
        self.assertTrue((workspace / "benchmark.json").is_file())

    def test_the_last_recorded_result_is_reported_and_goes_out_of_date(self):
        ask = {"name": "demo", "evals": True}
        self.assertIsNone(self.post("api/validate", ask)["evals"]["latest"])
        self.post("api/validate", {"name": "demo", "runs": [
            {"case": 1, "variant": "with_skill", "output": "demo!"},
            {"case": 1, "variant": "without_skill", "output": "no"}]})
        benchmark = Path(self._tmp.name) / "evals" / "demo-workspace" / "iteration-1" / "benchmark.json"
        for path in self.skill_dir.rglob("*"):
            os.utime(path, (1_000, 1_000))
        os.utime(benchmark, (2_000, 2_000))
        (self.skill_dir / ".cache").write_text("not part of the skill", encoding="utf-8")

        latest = self.post("api/validate", ask)["evals"]["latest"]
        self.assertEqual(
            {"iteration": 1, "finished": "1970-01-01T00:33:20Z", "cases": 1, "with_skill_pass_rate": 1.0,
             "without_skill_pass_rate": 0.0, "without_skill_cases": 1, "verdict": "helps",
             "changed_since": False, "changed_at": None},
            latest)

        os.utime(self.skill_dir / "SKILL.md", (3_000, 3_000))
        latest = self.post("api/validate", ask)["evals"]["latest"]
        self.assertEqual((True, "1970-01-01T00:50:00Z"), (latest["changed_since"], latest["changed_at"]))

        benchmark.write_text("[]", encoding="utf-8")
        self.assertIsNone(self.post("api/validate", ask)["evals"]["latest"])

    def _record_a_run(self):
        self.post("api/validate", {"name": "demo", "runs": [{"case": 1, "variant": "with_skill", "output": "demo!"}]})

    def _out_of_date(self):
        latest = self.post("api/validate", {"name": "demo", "evals": True})["evals"]["latest"]
        return latest["changed_since"], latest["changed_at"]

    def _old_file(self, relative):
        """A file whose own time cannot show that it appeared after the run."""
        path = self.skill_dir / relative
        path.parent.mkdir(exist_ok=True)
        path.write_text("notes", encoding="utf-8")
        os.utime(path, (1_000, 1_000))
        return path

    def test_a_removed_renamed_or_added_file_puts_the_result_out_of_date(self):
        notes = self._old_file("reference/notes.md")
        self._record_a_run()
        self.assertEqual((False, None), self._out_of_date())

        notes.unlink()
        self.assertEqual((True, None), self._out_of_date())
        self._old_file("reference/notes.md")
        self.assertEqual((False, None), self._out_of_date())

        moved = notes.rename(notes.with_name("moved.md"))
        self.assertEqual((True, None), self._out_of_date())
        moved.rename(notes)

        self._old_file("reference/extra.md")
        self.assertEqual((True, None), self._out_of_date())

    def test_turning_a_skill_off_and_on_or_writing_hidden_files_is_no_change(self):
        self._record_a_run()
        self.store.disable("demo")
        self.assertEqual((False, None), self._out_of_date())
        self.store.enable("demo")
        (self.skill_dir / ".swap").write_text("editor file", encoding="utf-8")
        (self.skill_dir / "__pycache__").mkdir()
        (self.skill_dir / "__pycache__" / "tool.pyc").write_bytes(b"cache")
        self.assertEqual((False, None), self._out_of_date())

    def test_a_result_with_no_readable_file_list_is_judged_by_file_times_only(self):
        notes = self._old_file("reference/notes.md")
        self._record_a_run()
        notes.unlink()
        listing = Path(self._tmp.name) / "evals" / "demo-workspace" / "iteration-1" / "skill-files.json"
        for damaged in ("[" * 100_000, "[]", "{", '{"files": 5}', None):
            with self.subTest(damaged=str(damaged)[:20]):
                if damaged is None:  # a result recorded before file lists were kept
                    listing.unlink()
                else:
                    listing.write_text(damaged, encoding="utf-8")
                self.assertEqual((False, None), self._out_of_date())

    def test_an_agent_copy_never_reports_the_library_record(self):
        from skillsmgr.webapp import _library_latest

        self.assertEqual({}, _library_latest({"scope": "agents"}, Path(self._tmp.name), self.skill_dir))

    def test_validate_rejects_unknown_case_and_bad_iteration(self):
        from urllib.error import HTTPError

        for payload, expected in (
            ({"name": "demo", "runs": [{"case": 42, "output": "x"}]}, "unknown eval case"),
            ({"name": "demo", "runs": [{"case": 1, "output": "x"}], "iteration": 0}, "positive integer"),
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(HTTPError) as caught:
                    self.post("api/validate", payload)
                self.assertEqual(caught.exception.code, 400)
                self.assertIn(expected, caught.exception.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
