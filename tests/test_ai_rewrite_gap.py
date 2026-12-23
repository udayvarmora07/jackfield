"""Description rewrites report their held-out gap and selection optimism."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import ai, ai_routing, ai_skills

CONFIG = {"provider": "custom", "label": "Fake", "model": "m", "local": True,
          "base_url": "http://127.0.0.1:9/v1", "max_run_tokens": 10 ** 9, "max_day_tokens": 10 ** 9}
LISTING = {"scope": "agents", "entries": [{"name": "demo", "description": "Current text."}],
           "hidden": 0, "over_cap": []}


class GapTests(unittest.TestCase):
    def improve(self, hits, *, per_split=4, repeats=1):
        """Run a rewrite where ``hits[label]`` is (train, held-out) prompts routed to the skill.

        ``None`` for a split means the router returns no answer for it. The
        label "current" is the baseline; every other label is a proposal.
        """
        proposals = [{"description": f"Proposed description {label}"} for label in hits if label != "current"]

        def route(run, listing, prompts, overrides, seed):
            label = overrides["demo"].split()[-1] if overrides else "current"
            seen, answers = {"train": 0, "holdout": 0}, {}
            for prompt in prompts:
                split = prompt["split"]
                wanted = hits[label][split == "holdout"]
                if wanted is not None:
                    answers[prompt["id"]] = ("demo" if seen[split] < wanted else None, None)
                seen[split] += 1
            return answers

        prompts = [{"text": f"request {n}", "expected": "demo"} for n in range(2 * per_split)]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(ai, "resolve_config", return_value=dict(CONFIG)), \
                mock.patch.object(ai.AiRun, "ask_json", return_value={"candidates": proposals}), \
                mock.patch.object(ai_skills, "build_listing", return_value=LISTING), \
                mock.patch.object(ai_skills, "route", side_effect=route):
            result = ai_skills.improve_description(Path(tmp), {
                "scope": "agents", "name": "demo", "prompts": prompts, "repeats": repeats,
                "candidates": len(proposals)})
        result["by_label"] = {c["description"].split()[-1]: c for c in result["candidates"]}
        return result

    def test_gap_is_train_minus_held_out_and_flags_overfitting(self):
        result = self.improve({"current": (2, 2), "fits": (4, 1), "general": (3, 3)})
        fits, general = result["by_label"]["fits"], result["by_label"]["general"]
        self.assertEqual((fits["gap"], fits["overfit"]), (0.75, True))
        self.assertEqual((general["gap"], general["overfit"]), (0.0, False))
        self.assertIn("best of 2", result["selection_note"])
        self.assertEqual(self.improve({"current": (2, 2), "only": (3, 3)})["selection_note"], "")

    def test_tiny_splits_give_no_gap_however_often_they_are_repeated(self):
        for repeats in (1, 5):
            with self.subTest(repeats=repeats):
                result = self.improve({"current": (0, 0), "fits": (3, 0)}, per_split=3, repeats=repeats)
                fits = result["by_label"]["fits"]
                self.assertEqual((fits["gap"], fits["overfit"]), (None, False))

    def test_missing_holdout_scores_cannot_support_a_recommendation(self):
        result = self.improve({"current": (2, None), "fits": (4, None)})
        self.assertFalse(result["by_label"]["fits"]["recommended"])
        self.assertEqual(result["verdict"], "no-better-candidate")

    def test_malformed_routing_answers_are_ignored_or_counted_as_invalid(self):
        answers = {}
        batch = [{"id": "p1"}, {"id": "p2"}]
        names = {"x"}
        ai_routing.record_answers({"answers": 1}, batch, names, answers)
        self.assertEqual(answers, {})
        ai_routing.record_answers({"answers": [
            {"id": ["p1"], "skill": "x"},
            {"id": "p1", "skill": "x", "runner_up": {"name": "x"}},
            {"id": "p2", "skill": ["x"]},
        ]}, batch, names, answers)
        self.assertEqual(answers, {"p1": ("x", None), "p2": ("?invalid", None)})


if __name__ == "__main__":
    unittest.main()
