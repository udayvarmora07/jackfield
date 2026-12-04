"""The /api/ai feature table: every feature runs under the disconnect check."""
import unittest
from pathlib import Path
from unittest.mock import patch

from skillsmgr import ai, ai_features


class FeatureTableTests(unittest.TestCase):
    CONTEXT = ai_features.Context(Path("/data"), object(), [Path("/data")])

    def test_features_run_under_the_check_with_labelled_metadata(self):
        seen = {}

        def handler(context, payload):
            seen["check"] = ai._disconnect_check.get()
            seen["labels"] = ai._run_context.get()
            return {"ok": True}

        gone = lambda: False  # noqa: E731
        with patch.dict(ai_features.FEATURES, {"ask": handler}):
            result = ai_features.run("ask", self.CONTEXT, {"scope": "global", "name": "x" * 300, "other": "no"}, gone)
        self.assertEqual(result, {"ok": True})
        self.assertIs(seen["check"], gone)
        self.assertEqual(seen["labels"], {"scope": "global", "name": "x" * 128})


if __name__ == "__main__":
    unittest.main()
