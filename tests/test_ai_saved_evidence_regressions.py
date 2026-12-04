"""Offline regression checks for saved AI evidence and review descriptions."""
import tempfile
import unittest
from pathlib import Path

from skillsmgr import ai_review, ai_runs


class SavedEvidenceTests(unittest.TestCase):
    def test_save_filters_review_fields_without_mutating_result(self):
        result = {"kind": "explain-findings", "plan": "secret-plan",
                  "destination": "https://example.invalid/v1", "answer": "ok"}
        with tempfile.TemporaryDirectory() as tmp:
            run_id = ai_runs.save_run(Path(tmp), result)
            self.assertEqual(ai_runs.read_run(Path(tmp), run_id),
                             {"kind": "explain-findings", "answer": "ok"})
        self.assertEqual(result["plan"], "secret-plan")
        self.assertEqual(result["destination"], "https://example.invalid/v1")

    def test_evidence_still_filters_review_and_extra_fields(self):
        self.assertEqual(ai_runs.evidence({"plan": "p", "destination": "d", "extra": 1,
                                           "keep": 2}, "extra"), {"keep": 2})

    def test_description_block_scalars_and_legacy_fallback(self):
        examples = [
            ("---\nname: demo\ndescription: >\n  Use for\n  demos.\n---\nbody", "Use for demos."),
            ("---\ndescription: |\n  First line\n  Second line\n---\n", "First line\nSecond line"),
            ("---\ndescription: >- # Fold the lines\n  Use for\n  demos.\n---\n", "Use for demos."),
            ("description: 'plain text'\nbody", "plain text"),
            ("---\ndescription: >\n  missing closing marker", ">"),
            ("description: >\n  no frontmatter", ">"),
            ("no description", ""),
        ]
        for text, expected in examples:
            with self.subTest(text=text):
                self.assertEqual(ai_review._skill_description(text), expected)


if __name__ == "__main__":
    unittest.main()
