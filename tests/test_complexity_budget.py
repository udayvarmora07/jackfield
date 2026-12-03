"""Unit tests for the repository complexity ratchet."""

from __future__ import annotations

import unittest

import check_complexity


class ComplexityMetricTests(unittest.TestCase):
    def test_synthetic_ast_reports_span_and_decisions(self) -> None:
        source = """
def sample(value, items):
    if value and items:
        for item in items:
            if item:
                return item
    return None

class Container:
    async def method(self, value):
        return value if value else 0
"""

        metrics = check_complexity.collect_metrics(source, "synthetic.py")
        by_key = {metric.key: metric for metric in metrics}

        self.assertEqual(by_key["synthetic.py::sample"].complexity, 5)
        self.assertEqual(by_key["synthetic.py::sample"].lineno, 2)
        self.assertEqual(by_key["synthetic.py::sample"].end_lineno, 7)
        self.assertEqual(by_key["synthetic.py::Container.method"].complexity, 2)
        self.assertEqual(by_key["synthetic.py::Container.method"].lineno, 10)

    def test_nested_function_is_measured_separately(self) -> None:
        source = """
def outer(value):
    def inner(item):
        if item:
            return item
        return None
    return inner(value)
"""

        metrics = check_complexity.collect_metrics(source, "nested.py")
        self.assertEqual(
            {metric.name: metric.complexity for metric in metrics},
            {"outer": 1, "outer.inner": 2},
        )


class ComplexityRatchetTests(unittest.TestCase):
    def test_new_function_over_threshold_is_a_violation(self) -> None:
        metrics = check_complexity.collect_metrics(
            "def new(value):\n    if value:\n        return 1\n    return 0\n",
            "synthetic.py",
        )
        baseline = check_complexity.build_baseline([], threshold=1)

        violations = check_complexity.evaluate_metrics(metrics, baseline)

        self.assertEqual([violation.kind for violation in violations], ["new violation"])
        self.assertIn("synthetic.py::new", violations[0].message())

    def test_new_function_at_threshold_is_allowed(self) -> None:
        metrics = check_complexity.collect_metrics(
            "def new(value):\n    if value:\n        return 1\n    return 0\n",
            "synthetic.py",
        )
        baseline = check_complexity.build_baseline([], threshold=2)

        self.assertEqual(check_complexity.evaluate_metrics(metrics, baseline), [])

    def test_existing_function_metric_increase_fails_even_below_threshold(self) -> None:
        current = check_complexity.collect_metrics(
            "def stable(value):\n    if value:\n        return 1\n    return 0\n",
            "synthetic.py",
        )
        baseline = check_complexity.build_baseline(
            [
                check_complexity.FunctionMetric(
                    path="synthetic.py",
                    name="stable",
                    lineno=1,
                    end_lineno=1,
                    complexity=1,
                )
            ],
            threshold=15,
        )

        violations = check_complexity.evaluate_metrics(current, baseline)

        self.assertEqual([violation.kind for violation in violations], ["metric increase"])
        self.assertEqual(violations[0].baseline_complexity, 1)
        self.assertIn("complexity 1 -> 2", violations[0].message())

    def test_baseline_contains_deterministic_function_records(self) -> None:
        metrics = [
            check_complexity.FunctionMetric("b.py", "second", 4, 5, 2),
            check_complexity.FunctionMetric("a.py", "first", 1, 2, 1),
        ]

        baseline = check_complexity.build_baseline(metrics, threshold=7)

        self.assertEqual(baseline["version"], 2)
        self.assertEqual(baseline["threshold"], 7)
        self.assertEqual(list(baseline["functions"]), ["a.py::first", "b.py::second"])

    def test_a_baseline_entry_that_no_longer_resolves_is_reported(self) -> None:
        """A renamed function must not silently stop being guarded.

        ``evaluate_metrics`` walks the *measured* metrics, so a baseline key for
        a function that no longer exists is never consulted. That is a gate
        reporting PASS about a path it cannot see, so it is surfaced instead.
        """
        metrics = [check_complexity.FunctionMetric("a.py", "kept", 1, 2, 1)]
        baseline = {
            "version": 2,
            "threshold": 15,
            "functions": {
                "a.py::kept": 1,
                "a.py::renamed_away": 3,
                "gone.py::removed": 2,
            },
        }

        stale = check_complexity.unresolved_baseline_keys(metrics, baseline)

        self.assertEqual(stale, ["a.py::renamed_away", "gone.py::removed"])
        # And it is not counted as a complexity violation -- it is its own class.
        self.assertEqual(check_complexity.evaluate_metrics(metrics, baseline), [])

    def test_a_baseline_entry_above_the_measured_metric_is_reported(self) -> None:
        """A stale-high entry is silent guard headroom (docs/24 A4).

        The ratchet only fails on *increase*, so a baseline that records a
        number higher than the function measures lets complexity grow back
        unnoticed.  ``_route_get`` sat recorded at 96 while the code measured
        13, which would have allowed a sevenfold regrowth with no complaint.
        """
        source = "def demo(v):\n" + "".join(
            f"    if v == {i}:\n        return {i}\n" for i in range(12)
        ) + "    return -1\n"
        metrics = check_complexity.collect_metrics(source, "synthetic.py")
        self.assertEqual(13, metrics[0].complexity)
        baseline = {"threshold": 15, "functions": {metrics[0].key: 96}}
        slack = check_complexity.slack_baseline_keys(metrics, baseline)
        self.assertEqual([f"{metrics[0].key}: baseline 96 > measured 13"], slack)
        # ... and it is not a violation-of-budget in its own right: 13 <= 15.
        self.assertEqual([], check_complexity.evaluate_metrics(metrics, baseline))

    def test_a_baseline_entry_at_or_below_the_measured_metric_is_not_slack(self) -> None:
        source = "def demo(v):\n" + "".join(
            f"    if v == {i}:\n        return {i}\n" for i in range(12)
        ) + "    return -1\n"
        metrics = check_complexity.collect_metrics(source, "synthetic.py")
        for recorded in (13, 12):
            with self.subTest(recorded=recorded):
                baseline = {
                    "threshold": 15,
                    "functions": {metrics[0].key: recorded},
                }
                self.assertEqual([], check_complexity.slack_baseline_keys(metrics, baseline))

    def test_no_real_repository_entry_is_above_its_measured_metric(self) -> None:
        """The checked-in baseline tracks reality, so the guard has no slack."""
        metrics, parse_errors = check_complexity.scan_repository()
        self.assertEqual([], parse_errors)
        baseline = check_complexity.load_baseline()
        self.assertEqual(
            [],
            check_complexity.slack_baseline_keys(metrics, baseline),
            "a baseline entry is above its measured metric; regenerate with --write-baseline",
        )

    def test_the_ratchet_covers_every_package_module(self) -> None:
        modules = {f"skillsmgr/{path.name}" for path in (check_complexity.ROOT / "skillsmgr").glob("*.py")}

        self.assertLessEqual(modules, set(check_complexity.TARGET_FILES))

    def test_every_baseline_entry_resolves_against_the_real_repository(self) -> None:
        """The live baseline must not contain a single orphaned key."""
        baseline = check_complexity.load_baseline()
        metrics, parse_errors = check_complexity.scan_repository()

        self.assertEqual(parse_errors, [])
        self.assertEqual(check_complexity.unresolved_baseline_keys(metrics, baseline), [])


if __name__ == "__main__":
    unittest.main()
