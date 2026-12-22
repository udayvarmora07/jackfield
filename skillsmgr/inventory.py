"""Scope-wide summaries shared by the CLI and the web UI."""

from __future__ import annotations

from . import path_safety, scopes
from .tokens import aggregate, estimate


def total_skills(summary: list[dict]) -> int:
    return sum(s["count"] for s in summary)


def stats_summary(window: str) -> dict:
    # One request-level memo covers the merge scan and the summary rescan.
    with path_safety.containment_memo():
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
    record = scopes.find_skill(name, scope)
    return record, estimate(scopes.record_text(record), window=window)


def scope_tokens(scope: str | None, window: str) -> dict:
    return aggregate(scopes.rows_for_scope(scope), window)
