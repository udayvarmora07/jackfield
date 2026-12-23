"""Playwright takes the promise from an async ``waitForFunction`` predicate as met.

The wait then returns at once, whatever the predicate resolves to.
"""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import unittest
from pathlib import Path


SUITE = Path(__file__).resolve().parents[1] / "tools" / "e2e_v2"


class BrowserSuiteWaitTests(unittest.TestCase):
    def test_no_wait_uses_an_async_predicate(self):
        for script in sorted(SUITE.glob("*.cjs")):
            with self.subTest(script=script.name):
                self.assertNotRegex(script.read_text(encoding="utf-8"), r"waitForFunction\(\s*async\b")
