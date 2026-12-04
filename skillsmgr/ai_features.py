"""The ``POST /api/ai/<feature>`` handlers as one table: name -> ``fn(context, payload)``.

Every handler takes the same two arguments, so the web layer needs no
per-feature knowledge.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from . import (ai, ai_ablate, ai_ask, ai_budget, ai_concise, ai_conflicts, ai_draft, ai_edit,
               ai_evals, ai_explain, ai_overlap, ai_port, ai_profiles, ai_review, ai_skills)


class Context(NamedTuple):
    """What a handler may need besides the request body."""

    data_dir: Path
    store: Any
    allowed_roots: list[Path]


FEATURES: dict[str, Callable[[Context, dict], dict]] = {
    "settings": lambda c, p: ai.save_settings(c.data_dir, p),
    "test-connection": lambda c, p: ai.test_connection(c.data_dir),
    "suggest-profile": lambda c, p: ai_profiles.suggest_profile(
        c.data_dir, p, allowed_roots=c.allowed_roots),
    "concise": lambda c, p: ai_concise.concise_skill(c.data_dir, p),
    "draft-skill": lambda c, p: ai_draft.draft_skill(c.data_dir, p),
    "edit-skill": lambda c, p: ai_edit.propose_edit(c.data_dir, p),
    "compare-edit": lambda c, p: ai_edit.compare_edit(c.data_dir, p),
    "edit-select": lambda c, p: ai_edit.select_hunks(c.data_dir, p),
    "copy-diff": lambda c, p: ai_review.explain_copy_diff(c.data_dir, p),
    "trigger-test": lambda c, p: ai_skills.trigger_test(c.data_dir, p),
    "improve-description": lambda c, p: ai_skills.improve_description(c.data_dir, p),
    "overlap-judge": lambda c, p: ai_overlap.overlap_judge(c.data_dir, p),
    "fit-budget": lambda c, p: ai_budget.fit_budget(c.data_dir, p),
    "review-briefing": lambda c, p: ai_review.review_briefing(c.data_dir, p),
    "prompt-sets": lambda c, p: ai_skills.save_prompt_set(c.data_dir, p),
    "evals": lambda c, p: ai_evals.run_evals(c.store, p),
    "ablate": lambda c, p: ai_ablate.ablate(c.store, p),
    "conflicts": lambda c, p: ai_conflicts.check(c.data_dir, p, allowed_roots=c.allowed_roots),
    "ask": lambda c, p: ai_ask.ask_library(c.data_dir, p),
    "porting-notes": lambda c, p: ai_port.porting_notes(c.data_dir, p),
    "explain-findings": lambda c, p: ai_explain.explain_findings(c.data_dir, p),
}


def run(name: str, context: Context, payload: dict, client_gone: Callable[[], bool]) -> dict:
    """Run feature ``name``; raises ``ai.ClientDisconnected`` if ``client_gone()`` turns true mid-run.

    A disconnected run is saved with the request's ``scope`` and ``name`` (at
    most 128 characters each) so the partial work can be found again.
    """
    labels = {key: payload[key][:128] for key in ("scope", "name") if isinstance(payload.get(key), str)}
    with ai.client_disconnect_check(client_gone, labels):
        return FEATURES[name](context, payload)
