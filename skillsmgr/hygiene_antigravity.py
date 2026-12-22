"""Antigravity's shared 20,000-token user customization budget (docs/66, read 2026-12-20).

Antigravity shares one 20,000-token budget between active user skills, custom
subagents, workflows and MCP tools; built-in skills do not count. Each user
skill counts its name, path and description; on overflow Antigravity evicts the
largest items first to name-only entries without descriptions. This estimates
direct user skill candidates; it does not model the full effective listing.
"""

from __future__ import annotations

import os
from pathlib import Path

from .hygiene_base import (MAX_GROUP_INSTANCES, MAX_LISTING_CANDIDATES, current_home_prefix,
                           make_finding, redacted_path)
from .report_text import bounded_text
from .tokens import count_tokens

_BUDGET_TOKENS = 20_000
_SOURCE = "https://antigravity.google/docs/skills/"
_LISTING_LIMITS = (
    "Antigravity shares a 20,000-token customization budget between active user skills, "
    "custom subagents, workflows and MCP tools. Built-in skills do not count. This estimate "
    "counts direct skills in the observed ~/.gemini/config/skills and ~/.agents/skills "
    "roots, preferring the former for the same name. Manifests, versioned packages, "
    "workspace overrides, CLI-only roots and other customizations are not evaluated; "
    "the effective total may be higher or lower."
)


def _tokens(*parts: str) -> tuple[int, str]:
    return count_tokens("\n".join(part for part in parts if part))


def _entry(record: dict, home_prefix: str) -> dict:
    name = bounded_text(record.get("name", ""), 128)
    raw_path = str(record.get("physical_path") or record.get("path") or "")
    description = record.get("description")
    description = description if isinstance(description, str) else ""
    full, method = _tokens(name, raw_path, description)
    name_only, _ = _tokens(name, raw_path)
    return {
        "name": name, "path": redacted_path(raw_path, home_prefix),
        "scope": bounded_text(record.get("scope", ""), 128),
        "description_chars": len(description), "tokens": full,
        "name_only_tokens": name_only,
        "freed_tokens_if_name_only": max(0, full - name_only), "method": method,
    }


def _eviction_order(entries: list[dict], total: int) -> list[str]:
    freed, order = 0, []
    for entry in entries:
        if total - freed <= _BUDGET_TOKENS:
            break
        freed += entry["freed_tokens_if_name_only"]
        if entry["freed_tokens_if_name_only"]:
            order.append(entry["name"])
    return order


def _direct_user_alias(record: dict, roots: dict[str, tuple[Path, Path]],
                       selected_scope: str) -> dict | None:
    eligible = {}
    for alias in record.get("_aliases") or [record]:
        scope = alias.get("scope")
        if selected_scope not in ("all", scope):
            continue
        spellings = roots.get(scope)
        path = alias.get("path")
        if spellings is not None and path and Path(path).parent in spellings:
            eligible[scope] = alias
    return eligible.get("antigravity") or eligible.get("agents")


def _observed_user_skills(prepared: list[dict], home: str, scope: str) -> tuple[dict, dict]:
    excluded = {"disabled": 0, "unreadable": 0, "shadowed": 0}
    winners: dict[str, dict] = {}
    if not home or scope not in ("all", "antigravity", "agents"):
        return winners, excluded
    direct = {"antigravity": Path(home, ".gemini/config/skills"), "agents": Path(home, ".agents/skills")}
    roots = {name: (path, Path(os.path.realpath(path))) for name, path in direct.items()}
    for record in prepared:
        alias = _direct_user_alias(record, roots, scope)
        if alias is None:
            continue
        if alias.get("disabled", record.get("disabled")):
            excluded["disabled"] += 1
        elif record.get("document_missing") or record.get("decode_error"):
            excluded["unreadable"] += 1
        else:
            name = record["name"]
            if name in winners:
                excluded["shadowed"] += 1
            if name not in winners or alias["scope"] == "antigravity":
                winners[name] = {**record, "scope": alias["scope"]}
    return winners, excluded


def antigravity_listing_section(prepared: list[dict], *, home,
                                scope: str = "all") -> tuple[dict, list[dict]]:
    home_prefix = current_home_prefix(home)
    winners, excluded = _observed_user_skills(prepared, home_prefix, scope)
    entries = sorted((_entry(record, home_prefix) for record in winners.values()),
                     key=lambda entry: (-entry["tokens"], entry["name"].casefold(), entry["path"]))
    total = sum(entry["tokens"] for entry in entries)
    status = "no_instances"
    if entries:
        status = "over_budget_estimate" if total > _BUDGET_TOKENS else "unknown"
    order = _eviction_order(entries, total)
    section = {
        "version": 1, "consumer": "antigravity", "source": _SOURCE,
        "effective_state": "unknown", "confidence": "partial", "limits": _LISTING_LIMITS,
        "status": status,
        "instances_observed": len(winners) + sum(excluded.values()),
        "listed_skills": len(entries), "excluded": excluded,
        "entries": entries[:MAX_GROUP_INSTANCES], "entries_total": len(entries),
        "entries_truncated": len(entries) > MAX_GROUP_INSTANCES,
        "listing_tokens_estimate": total,
        "listing_tokens_method": entries[0]["method"] if entries else "heuristic",
        "budget_tokens": _BUDGET_TOKENS, "tokens_to_free": max(0, total - _BUDGET_TOKENS),
        "eviction_order": order[:MAX_LISTING_CANDIDATES],
        "eviction_order_total": len(order),
        "eviction_order_truncated": len(order) > MAX_LISTING_CANDIDATES,
        "shared_budget_unobserved": True, "writes_nothing": True,
    }
    findings = []
    if status == "over_budget_estimate":
        findings.append(make_finding(
            "antigravity-listing-budget", "info", "heuristic",
            "Antigravity's user skill listing may exceed its shared 20,000-token budget",
            f"The observed user skills cost an estimated {total:,} tokens for name, path and "
            "description against Antigravity's 20,000-token shared customization budget. "
            "Workspace overrides, manifests and other customizations can change that total. "
            "Antigravity evicts the largest "
            "items first to name-only entries without descriptions.",
            [], {"listing_tokens_estimate": total, "budget_tokens": _BUDGET_TOKENS,
                 "tokens_to_free": section["tokens_to_free"], "listed_skills": len(entries),
                 "shared_budget_unobserved": True},
            "Shorten the largest paths or descriptions, or remove unused user skills; "
            "this estimate counts observed user skills only."))
    return section, findings
