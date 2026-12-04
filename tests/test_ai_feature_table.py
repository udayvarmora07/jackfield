"""The /api/ai feature table: one signature, and only model callers watch for disconnects."""
import unittest
from pathlib import Path
from unittest.mock import patch

from skillsmgr import ai, ai_features


class FeatureTableTests(unittest.TestCase):
    CONTEXT = ai_features.Context(Path("/data"), object(), [Path("/data")])

    def test_names_are_the_documented_routes(self):
        self.assertEqual(set(ai_features.FEATURES), {
            "settings", "test-connection", "suggest-profile", "concise", "draft-skill", "edit-skill",
            "compare-edit", "edit-select", "copy-diff", "trigger-test", "improve-description",
            "overlap-judge", "fit-budget", "review-briefing", "prompt-sets", "evals", "ablate",
            "conflicts", "ask", "porting-notes", "explain-findings"})

    def test_only_handlers_that_never_build_a_run_skip_the_disconnect_check(self):
        quiet = {name for name, feature in ai_features.FEATURES.items() if not feature.calls_model}
        self.assertEqual(quiet, {"settings", "edit-select", "prompt-sets"})

    def test_model_callers_run_under_the_check_with_labelled_metadata(self):
        seen = {}

        def handler(context, payload):
            seen["check"] = ai._disconnect_check.get()
            seen["labels"] = ai._run_context.get()
            return {"ok": True}

        gone = lambda: False  # noqa: E731
        with patch.dict(ai_features.FEATURES, {"ask": ai_features.Feature(handler)}):
            result = ai_features.run("ask", self.CONTEXT, {"scope": "global", "name": "x" * 300, "other": "no"}, gone)
        self.assertEqual(result, {"ok": True})
        self.assertIs(seen["check"], gone)
        self.assertEqual(seen["labels"], {"scope": "global", "name": "x" * 128})

    def test_other_handlers_run_without_the_check(self):
        seen = {}

        def handler(context, payload):
            seen["check"] = ai._disconnect_check.get()
            return {}

        with patch.dict(ai_features.FEATURES, {"settings": ai_features.Feature(handler, calls_model=False)}):
            ai_features.run("settings", self.CONTEXT, {}, lambda: True)
        self.assertIsNone(seen["check"])


if __name__ == "__main__":
    unittest.main()
