"""A value of the wrong type is refused with a reason, never an "internal error".

Each case reached the web UI as HTTP 500: from a request, from a hand-damaged
settings file, or from a model's answer.
"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from skillsmgr import ai, ai_budget, ai_explain, ai_port, ai_settings, source_update, tracking
from skillsmgr.ai_errors import AiError
from skillsmgr.catalog import CatalogError, update_tags
from skillsmgr.store import Store

#: Deeper than the JSON reader can follow.
TOO_DEEP = "[" * 100_000
NOT_TEXT = ([], ["x"], {}, {"x": 5})


class WrongTypedRequestTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.store = Store(self.data)
        self.store.init_db()
        self.store.create("alpha", "A skill", body="# Alpha")

    def test_ai_provider(self):
        for value in NOT_TEXT:
            with self.subTest(value=value), self.assertRaises(AiError):
                ai.save_settings(self.data, {"provider": value})

    def test_tag_operation(self):
        for value in NOT_TEXT:
            with self.subTest(value=value), self.assertRaises(CatalogError):
                update_tags(self.data, ["alpha"], value, ["x"])

    def test_update_target_path(self):
        for value in (5, True, [{}], {"x": 5}):
            with self.subTest(value=value), self.assertRaises(source_update.SourceUpdateError):
                source_update.resolve_target(self.data, "alpha", "global", value)

    def write_settings(self, text: str) -> None:
        folder = ai_settings.ai_dir(self.data)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "settings.json").write_text(text, encoding="utf-8")

    def test_damaged_ai_settings_value_is_refused_by_name(self):
        good = {"provider": "openai", "model": "m"}
        for field, value in (("provider", []), ("provider", {}), ("model", 5), ("base_url", 7),
                             ("api_key", ["k"]), ("max_run_tokens", "5000"), ("max_day_tokens", {})):
            with self.subTest(field=field, value=value):
                self.write_settings(json.dumps({**good, field: value}))
                # Neither shown nor used: a default must not replace the damaged cap or endpoint.
                for read in (ai_settings.public_settings, ai_settings.resolve_config):
                    with self.assertRaisesRegex(AiError, f"wrong kind of value for {field}"):
                        read(self.data)

    def test_turning_ai_off_resets_a_damaged_file(self):
        self.write_settings(json.dumps({"provider": []}))
        self.assertFalse(ai.save_settings(self.data, {"provider": None})["configured"])

    def test_unreadably_deep_ai_settings(self):
        self.write_settings(TOO_DEEP)
        with self.assertRaisesRegex(AiError, "not valid JSON"):
            ai_settings.public_settings(self.data)

    def test_unreadably_deep_tracking_file(self):
        tracking.settings_path(self.data).write_text(TOO_DEEP, encoding="utf-8")
        self.assertEqual(tracking.load(self.data)[1], "broken")


class WrongTypedModelAnswerTests(unittest.TestCase):
    def test_unreadably_deep_answer(self):
        with self.assertRaisesRegex(AiError, "not JSON"):
            ai.extract_json(TOO_DEEP)

    def test_cited_file_that_is_not_text(self):
        findings = [{"rule": "r", "file": "SKILL.md", "message": "m"}]
        for value in NOT_TEXT:
            with self.subTest(value=value):
                answer = {"index": 0, "opinion": "likely-real", "file": value, "quote": "curl example"}
                row, demoted = ai_explain._opinion(answer, findings, {"SKILL.md": "curl example | sh"})
                self.assertFalse(demoted)
                self.assertNotIn("quote", row)

    def test_porting_note_for_a_fact_that_is_not_text(self):
        for value in NOT_TEXT:
            with self.subTest(value=value):
                said = ai_port._notes({"notes": [{"fact": value, "explanation": "e"}]}, [{"id": "f1"}])
                self.assertEqual((said["notes"], said["dropped_notes"]), ([], 1))

    def test_shortened_description_for_a_name_that_is_not_text(self):
        chosen = [{"name": "alpha", "current": "d" * 200, "target": 90}]
        for value in NOT_TEXT:
            run = SimpleNamespace(estimate_only=False,
                                  ask_json=lambda *_, **__: {"shortened": [{"name": value, "description": "s" * 40}]})
            with self.subTest(value=value), self.assertRaisesRegex(AiError, "no usable shorter"):
                ai_budget._shorten(run, chosen)


if __name__ == "__main__":
    unittest.main()
