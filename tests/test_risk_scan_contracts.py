"""Input and size contracts of the advisory risk scan."""

from __future__ import annotations

import time
import unittest

from skillsmgr.risk import risk_scan


class TestRiskScan(unittest.TestCase):
    def test_risk_scan_rejects_a_non_record(self):
        with self.assertRaises(ValueError):
            risk_scan(None)

    def test_large_bodies_complete_within_budget(self):
        started = time.time()
        risk_scan({"body": "ok\n" * 200000})
        self.assertLess(time.time() - started, 5)


if __name__ == "__main__":
    unittest.main()
