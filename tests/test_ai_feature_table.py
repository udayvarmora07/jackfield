"""The /api/ai feature table: every feature runs under the disconnect check."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sneck import ai, ai_features, ai_runs

CONFIG = {"provider": "custom", "label": "Fake", "model": "m", "local": True,
          "base_url": "http://127.0.0.1:9/v1", "max_run_tokens": 10 ** 9, "max_day_tokens": 10 ** 9}


class FeatureTableTests(unittest.TestCase):
    def test_a_gone_client_stops_any_feature_and_saves_a_labelled_partial_run(self):
        def handler(context, payload):
            return ai.AiRun(context.data_dir, "ask").ask_json("system", "user")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(ai_features.FEATURES, {"ask": handler}), \
                patch.object(ai, "resolve_config", return_value=dict(CONFIG)):
            data = Path(tmp)
            context = ai_features.Context(data, object(), [data])
            with self.assertRaises(ai.ClientDisconnected):
                ai_features.run("ask", context, {"scope": "global", "name": "x" * 300, "other": "no"}, lambda: True)
            saved = ai_runs.read_run(data, ai_runs.list_runs(data)[0]["run_id"])
        self.assertEqual((saved["status"], saved["scope"], saved["name"]), ("disconnected", "global", "x" * 128))
        self.assertNotIn("other", saved)


if __name__ == "__main__":
    unittest.main()
