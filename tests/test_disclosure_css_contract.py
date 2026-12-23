"""The shared disclosure chevron must not shrink beside a long summary.

Its size, rotation and per-screen exceptions are checked as computed style by
``tools/e2e_v2``; those viewports do not squeeze it, so shrinking is pinned here.
"""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import re
import unittest
from pathlib import Path


WEB = Path(__file__).resolve().parents[1] / "sneck" / "webui"


class DisclosureCssContract(unittest.TestCase):
    def test_shared_chevron_does_not_shrink_in_flex_summary(self):
        css = (WEB / "system.css").read_text(encoding="utf-8")
        rule = re.search(r"details>summary::before\s*\{([^{}]*)\}", css)
        self.assertIsNotNone(rule)
        self.assertRegex(rule.group(1), r"(?:^|;)\s*(?:flex\s*:\s*none|flex-shrink\s*:\s*0)\s*(?:;|$)")
