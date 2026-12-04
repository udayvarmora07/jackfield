"""Scope-wide summaries shared by the CLI and the web UI: skill totals per scope and
token estimates for one skill or one scope. Builds on :mod:`scopes`; prints nothing."""

from __future__ import annotations

from . import scopes
from .tokens import aggregate, estimate


def total_skills(summary: list[dict]) -> int:
    """Skills across every scope row of ``scopes.list_scopes()``."""
    return sum(s["count"] for s in summary)


def stats_summary(window: str) -> dict:
    """Per-scope counts plus the token budget figures ``/api/stats`` reports."""
    records = scopes.list_all()
    summary = scopes.list_scopes(records=records)
    all_total = total_skills(summary)
    all_tokens = sum(s.get("tokens", 0) for s in summary)
    totals = aggregate(records, window)
    return {
        "scopes": summary,
        "all_total": all_total,
        "all_tokens": all_tokens,
        "all_avg_tokens": (all_tokens // all_total) if all_total else 0,
        "window": window,
        "window_tokens": totals["window_tokens"],
        "all_pct_window": round(all_tokens / totals["window_tokens"] * 100, 1),
        "largest": totals["largest"],
        "has_tiktoken": totals["has_tiktoken"],
    }


def skill_tokens(name: str, scope: str, window: str) -> tuple[dict, dict]:
    """``(record, estimate)`` for one skill found in ``scope`` (or across scopes)."""
    record = scopes.find_skill(name, scope)
    return record, estimate(scopes.record_text(record), window=window)


def scope_tokens(scope: str | None, window: str) -> dict:
    """Aggregate token statistics over one scope, or all of them."""
    return aggregate(scopes.rows_for_scope(scope), window)
