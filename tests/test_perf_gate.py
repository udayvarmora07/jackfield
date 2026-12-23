"""Hermetic tests for benchmarks/perf_gate.py (decision rule and round order).

Real timing runs only in CI's perf-gate job; these tests feed fixed numbers.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
from pathlib import Path
import unittest
from unittest import mock

from benchmarks import perf_gate


class PerfGateDecisionTests(unittest.TestCase):
    def test_a_small_change_passes(self):
        result = perf_gate.decide([100, 102, 101], [101, 100, 103], [98, 99, 100], threshold=0.25, noise_factor=3)
        self.assertEqual(result["status"], "PASS")

    def test_a_slowdown_beyond_threshold_and_noise_fails(self):
        result = perf_gate.decide([160, 158, 161], [159, 162, 160], [100, 101, 99], threshold=0.25, noise_factor=3)
        self.assertEqual(result["status"], "FAIL")
        self.assertGreater(result["delta"], 0.5)

    def test_noise_widens_the_gate_instead_of_failing_at_random(self):
        # A/A differ by 10%, so 3x noise (30%) allows a 28% slowdown that a
        # fixed 25% threshold alone would have failed.
        result = perf_gate.decide([110, 110], [121, 121], [90, 90], threshold=0.25, noise_factor=3)
        self.assertEqual(result["status"], "PASS")
        self.assertAlmostEqual(result["allowed"], 0.3, places=2)

    def test_a_run_too_noisy_to_judge_says_so_and_does_not_fail(self):
        result = perf_gate.decide([100, 100], [140, 140], [100, 100], threshold=0.25, noise_factor=3)
        self.assertEqual(result["status"], "NOISY")

    def test_a_speedup_passes(self):
        result = perf_gate.decide([50, 51], [50, 52], [100, 101], threshold=0.25, noise_factor=3)
        self.assertEqual(result["status"], "PASS")
        self.assertLess(result["delta"], 0)


class PerfGateRunTests(unittest.TestCase):
    def test_rounds_rotate_variant_order_and_use_separate_fixtures(self):
        calls = []

        def fake_time(tree, fixture, repeat):
            calls.append((tree, fixture.name))
            return 100.0

        with mock.patch.object(perf_gate, "export_tree"), \
                mock.patch.object(perf_gate, "_list_perf", return_value=""), \
                mock.patch.object(perf_gate, "time_once", side_effect=fake_time):
            result = perf_gate.run("HEAD", skills=10, rounds=3, repeat=1, threshold=0.25, noise_factor=3)
        self.assertEqual(result["status"], "PASS")
        firsts = [calls[i][1] for i in (0, 3, 6)]
        self.assertEqual(firsts, ["fixture-a", "fixture-b", "fixture-a2"])
        self.assertEqual({fixture for _tree, fixture in calls}, {"fixture-a", "fixture-a2", "fixture-b"})
        base_trees = {tree for tree, fixture in calls if fixture == "fixture-b"}
        self.assertEqual(len(base_trees), 1)
        self.assertNotIn(perf_gate.ROOT, base_trees)

    def test_cli_reports_a_measurement_failure_as_error(self):
        with mock.patch.object(perf_gate, "run", side_effect=perf_gate.GateError("boom")), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(perf_gate.main(["--base", "HEAD"]), 2)
        self.assertIn("PERF_GATE: status=ERROR boom", out.getvalue())

    def test_cli_exits_1_only_for_fail(self):
        for status, code in (("PASS", 0), ("NOISY", 0), ("FAIL", 1)):
            fake = {"status": status, "head_ms": 1.0, "base_ms": 1.0, "delta": 0.0, "aa_noise": 0.0, "allowed": 0.25}
            with mock.patch.object(perf_gate, "run", return_value=fake), \
                    mock.patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(perf_gate.main(["--base", "HEAD"]), code, status)

    def test_cli_bounds_its_arguments(self):
        with mock.patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit):
            perf_gate.main(["--base", "HEAD", "--rounds", "0"])
        self.assertTrue(Path(perf_gate.LIST_PERF).is_file())


if __name__ == "__main__":
    unittest.main()
