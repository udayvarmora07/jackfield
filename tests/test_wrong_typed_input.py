"""A value of the wrong type is refused with a reason, never an "internal error".

Each case reached the web UI as HTTP 500: from a request, from a hand-damaged
settings file, or from a model's answer.
"""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import ast
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from sneck import ai, ai_budget, ai_explain, ai_port, ai_settings, ai_transport, evals, source_update, stale_lines, tracking
from sneck import backup_sync, registry, registry_provenance, review_artifacts, sidecar_binding, source_lock
from sneck.ai_errors import AiError
from sneck.catalog import CatalogError, update_tags
from sneck.registry import RegistryError
from sneck.store import Store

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


class WrongTypedChoiceTests(unittest.TestCase):
    """A list where one of a few words belongs cannot be looked up in a set."""

    def refused(self, error, call):
        for value in NOT_TEXT:
            with self.subTest(value=value), self.assertRaises(error):
                call(value)

    def test_status_of_a_saved_review(self):
        def record(status):
            return {"version": 1, "review_id": "a" * 32, "status": status, "expires_epoch": time.time() + 60}

        self.refused(backup_sync.BackupSyncError, lambda value: backup_sync._validate_review(record(value)))
        self.refused(RegistryError, lambda value: registry._validate_review(record(value)))

    def test_status_of_a_saved_update_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, review_id = Path(tmp).resolve(), "a" * 32
            folder = source_update._review_dir(data, review_id)
            review_artifacts.ensure_private_directory(folder.parent)
            review_artifacts.ensure_private_directory(folder)

            def load(status):
                (folder / "review.json").write_text(json.dumps(
                    {"version": 1, "review_id": review_id, "status": status}), encoding="utf-8")
                source_update.load_record(data, review_id)

            load("pending")
            self.refused(source_update.SourceUpdateError, load)

    def test_sync_strategy(self):
        empty = {"skills": {}}
        self.refused(backup_sync.BackupSyncError,
                     lambda value: backup_sync.three_way_plan(empty, empty, empty, strategy=value))

    def test_source_lock_kind_and_state(self):
        self.refused(source_lock.SourceLockError, lambda value: source_lock.source_identity(value, "x"))
        lock = {"version": 1, "source": {"kind": "local", "value": "x"}, "content_hash": "0" * 64, "target": {"physical_path": "/x"},
                "checked_at": "2026-12-17T00:00:00Z"}
        self.assertEqual(source_lock._validate_lock(lock)["state"], "local-only")
        self.refused(source_lock.SourceLockError,
                     lambda value: source_lock._validate_lock({**lock, "state": value}))

    def test_registry_cache_state(self):
        self.refused(RegistryError,
                     lambda value: registry_provenance._validate_provenance_notes({"cache_state": value}))


class WrongTypedModelAnswerTests(unittest.TestCase):
    def test_answer_text_that_is_not_text(self):
        for value in (5, None, ["x"], {}):
            with self.subTest(value=value):
                blocks = [{"type": "text", "text": value}, {"type": "text", "text": "kept"}]
                self.assertEqual(ai_transport._anthropic_text({"content": blocks})[0], "kept")
                message = {"choices": [{"message": {"content": value}}]}
                self.assertEqual(ai_transport.openai_text(message, {})[0], "")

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


class DeeplyNestedFileTests(unittest.TestCase):
    """What a downloaded skill or a project brings with it, and output checked as JSON."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def deep(self, relative):
        path = self.root / relative
        path.parent.mkdir(exist_ok=True)
        path.write_text(TOO_DEEP, encoding="utf-8")

    def test_eval_cases(self):
        self.deep("evals/evals.json")
        self.assertIn("evals.json is unreadable", evals.load_cases(self.root)["issues"][0]["message"])

    def test_source_files_kept_beside_a_skill(self):
        self.deep(sidecar_binding.SOURCE_LOCK_FILENAME)
        with self.assertRaises(source_lock.SourceLockError):
            source_lock.read_source_lock(self.root)
        self.deep(sidecar_binding.PROVENANCE_FILENAME)
        with self.assertRaises(RegistryError):
            registry_provenance.read_provenance(self.root)

    def test_a_projects_package_file(self):
        self.deep("package.json")
        self.assertIsNone(stale_lines.ProjectFacts(self.root).scripts)

    def test_output_checked_as_json(self):
        graded = evals.grade_output({"id": 1, "assertions": [{"type": "is_json"}]}, TOO_DEEP)
        self.assertFalse(graded["assertions"][0]["passed"])


class EveryJsonReadTests(unittest.TestCase):
    #: Their callers handle it, or the text was written or already read by the program itself.
    COVERED = {("ai_runs.py", "read_ai_json"), ("hygiene_base.py", "make_finding"),
               ("project_lock_commands.py", "_review_entries"), ("scopes.py", "_origin_parts")}
    ENOUGH = {"RecursionError", "RuntimeError", "Exception", "BaseException"}

    @staticmethod
    def reads(tree):
        """(function name, line, exception names caught around it) for each JSON read."""
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and ast.unparse(node.func) in
                    ("json.loads", "json.load", "decoder.raw_decode")):
                continue
            caught, function, child = set(), None, node
            while child in parents:
                parent = parents[child]
                if isinstance(parent, ast.Try) and child in parent.body:
                    caught |= {name.id for handler in parent.handlers if handler.type is not None
                               for name in ast.walk(handler.type) if isinstance(name, ast.Name)}
                if function is None and isinstance(parent, ast.FunctionDef):
                    function = parent.name
                child = parent
            yield function, node.lineno, caught

    def test_too_deep_nesting_is_handled_wherever_json_is_read(self):
        package = Path(__file__).resolve().parents[1] / "sneck"
        missing = [f"{path.name}:{line} in {function}"
                   for path in sorted(package.rglob("*.py"))
                   for function, line, caught in self.reads(ast.parse(path.read_text(encoding="utf-8")))
                   if not caught & self.ENOUGH and (path.name, function) not in self.COVERED]
        self.assertEqual([], missing, "catch RecursionError beside ValueError around these")


if __name__ == "__main__":
    unittest.main()
