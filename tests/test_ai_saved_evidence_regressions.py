"""Offline regression checks for saved AI evidence and review descriptions."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import ai, ai_review, ai_runs, registry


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

    def test_review_briefing_sends_the_description_a_block_scalar_declares(self):
        examples = [
            ("---\nname: demo\ndescription: >\n  Use for\n  demos.\n---\nbody", "Use for demos."),
            ("---\ndescription: |\n  First line\n  Second line\n---\n", "First line\nSecond line"),
            ("---\ndescription: >- # Fold the lines\n  Use for\n  demos.\n---\n", "Use for demos."),
            ("description: 'plain text'\nbody", "plain text"),
            ("---\ndescription: >\n  missing closing marker", ">"),
            ("no description", "(none)"),
        ]
        config = {"provider": "custom", "label": "Fake", "model": "m", "local": True,
                  "base_url": "http://127.0.0.1:9/v1", "max_run_tokens": 10 ** 9, "max_day_tokens": 10 ** 9}
        for text, expected in examples:
            record = {"snapshot": {"files": [{"path": "SKILL.md", "contents": text}]}}
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(registry, "read_registry_review", return_value=record), \
                    mock.patch.object(ai, "resolve_config", return_value=dict(config)), \
                    mock.patch.object(ai.AiRun, "ask_json", return_value={}) as ask:
                ai_review.review_briefing(Path(tmp), {"kind": "registry", "review_id": "r"})
                self.assertIn(f"Declared description: {expected}\n\n", ask.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
