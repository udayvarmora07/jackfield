"""Codex hygiene analyses: the config file and the skill-listing budget."""

from __future__ import annotations

import os
from pathlib import Path

from . import native_state
from .report_text import bounded_text
from .tokens import WINDOWS
from .hygiene_base import MAX_BRIDGE_NAMES, MAX_GROUP_INSTANCES, MAX_LISTING_OVER_CAP, THIN_DESCRIPTION_CHARS, make_finding, current_home_prefix, record_scopes, redacted_path


_CODEX_CONFIG_SCOPES = frozenset({"codex", "all"})
_CODEX_CONFIG_EXPLANATION = (
    "Codex compares a [[skills.config]] path entry with the skill's SKILL.md file. "
    "An entry naming the skill folder, a missing file or another file matches no "
    "skill, so the setting it declares never applies (openai/codex#51044)."
)


def codex_config_section(scope: str, home) -> tuple[dict, list[dict]]:
    if scope not in _CODEX_CONFIG_SCOPES:
        return {"version": 1, "state": "unavailable", "reason": "needs the codex or all scope",
                "entries": [], "total": 0, "omitted": 0, "writes_nothing": True}, []
    report = native_state.codex_config_dead_entries(home=home)
    prefix = current_home_prefix(home)
    entries = [dict(entry, path=redacted_path(entry["path"], prefix),
                    suggested_path=redacted_path(entry["suggested_path"], prefix)
                    if entry["suggested_path"] else None) for entry in report["entries"]]
    section = {"version": 1, "state": report["state"],
               "config_path": redacted_path(report["config_path"], prefix),
               "explanation": _CODEX_CONFIG_EXPLANATION, "entries": entries,
               "total": report["total"], "omitted": report["omitted"], "writes_nothing": True}
    if not report["total"]:
        return section, []
    finding = make_finding(
        "codex-config-dead-entry", "warning", "observed",
        f"{report['total']} Codex skills.config path entr{'y matches' if report['total'] == 1 else 'ies match'} no skill",
        _CODEX_CONFIG_EXPLANATION, [], {"entries": entries[:MAX_GROUP_INSTANCES], "total": report["total"]},
        "Point each path entry at the skill's SKILL.md file (suggested_path when shown) or use name = ...; nothing was changed.",
    )
    return section, [finding]


# Codex's skill listing, from codex-rs/ext/skills/src/render.rs (read
# 2026-11-13): 2% of the model's context window in tokens, a line costs
# ceil(bytes / 4), descriptions are capped at 1,024 characters, and the line
# is "- name: description (file: path)".  openai/codex#19679.
_CODEX_LISTING_SOURCE = "https://github.com/openai/codex/issues/19679"
_CODEX_LISTING_SCOPE = "agents"
_CODEX_LISTING_PERCENT = 2
_CODEX_DESCRIPTION_CAP = 1024
_CODEX_BYTES_PER_TOKEN = 4
_CODEX_DEFAULT_WINDOW = "gpt-5.6"
_CODEX_LISTING_LIMITS = (
    "Codex also lists project .agents/skills, /etc/codex/skills and bundled "
    "system skills, which this report does not read. Only the user config's "
    "skills.max_context_tokens is observed; CLI flags, profiles, managed and "
    "project settings can change that budget. Bundled-skill settings do not "
    "change this user-root-only estimate. The installed Codex version is not "
    "run or read, so the description-mode rule is version dependent."
)
_CODEX_DESCRIPTION_SOURCE = "https://learn.chatgpt.com/docs/build-skills.md"
_CODEX_DESCRIPTION_ISSUE = "https://github.com/openai/codex/issues/67374"
_CODEX_DESCRIPTION_EXPLANATION = (
    "Codex CLI 0.176.0 and later omit skill descriptions from the model's initial "
    "skill list by default, leaving names and locations only. Set "
    "[features] omit_skill_descriptions = false in the user config.toml to include "
    "descriptions again. Doctor does not run Codex or read its installed version, "
    "so this rule is version dependent."
)


def _codex_line_tokens(name: str, description: str, document: str) -> tuple[int, bool]:
    truncated = len(description) > _CODEX_DESCRIPTION_CAP
    if truncated:
        description = description[:_CODEX_DESCRIPTION_CAP - 3] + "..."
    body = f"{name}: {description}" if description else f"{name}:"
    line = f"- {body} (file: {document})\n"
    return -(-len(line.encode("utf-8")) // _CODEX_BYTES_PER_TOKEN), truncated


def _codex_entry(name: str, description: str, tokens: int, truncated: bool) -> dict:
    kept = _CODEX_DESCRIPTION_CAP - 3 if truncated else len(description)
    return {"name": bounded_text(name, 128), "description_chars": len(description),
            "delivered_description_chars": kept, "cut_chars": len(description) - kept,
            "tokens": tokens, "over_cap": truncated,
            "thin": len(description) < THIN_DESCRIPTION_CHARS}


def _codex_names_only_entry(name: str, description: str, tokens: int) -> dict:
    return {"name": bounded_text(name, 128), "description_chars": len(description),
            "delivered_description_chars": 0, "cut_chars": 0, "tokens": tokens,
            "over_cap": False, "thin": len(description) < THIN_DESCRIPTION_CHARS,
            "listing": "names-only"}


def _codex_full_entry(name: str, description: str, tokens: int, truncated: bool) -> dict:
    entry = _codex_entry(name, description, tokens, truncated)
    entry["listing"] = "full"
    return entry


def _codex_listing_entries(listed: list, descriptions_listed: bool) -> tuple[int, list, list]:
    total, cut, entries = 0, [], []
    for record, document in listed:
        name = str(record.get("name", ""))
        description = record.get("description") if isinstance(record.get("description"), str) else ""
        rendered = description if descriptions_listed else ""
        cost, truncated = _codex_line_tokens(name, rendered, str(document))
        total += cost
        if descriptions_listed and truncated:
            cut.append(name)
        if descriptions_listed:
            entries.append(_codex_full_entry(name, description, cost, truncated))
        else:
            entries.append(_codex_names_only_entry(name, description, cost))
    return total, cut, entries


def _codex_budget_from_config(window: str, config: dict) -> dict:
    basis = f"2% of the {window} context window"
    if not window.startswith("gpt"):
        basis = (f"2% of an assumed {_CODEX_DEFAULT_WINDOW} context window "
                 f"(the report window '{window}' is not a Codex model)")
        window = _CODEX_DEFAULT_WINDOW
    tokens: int | None = WINDOWS[window] * _CODEX_LISTING_PERCENT // 100
    if config['status'] not in ('ok', 'missing'):
        tokens = None
        basis = "Codex listing budget unknown: user settings are unreadable or invalid"
    elif config['max_context_tokens'] is not None:
        tokens = config['max_context_tokens']
        basis = "User skills.max_context_tokens (capped at 10,000 tokens)"
    return {"basis": basis, "window": window, "window_tokens": WINDOWS[window],
            "budget_tokens": tokens, "unknown_window_fallback_chars": 8000,
            "config_status": config['status']}


def _codex_budget(window: str, home=None) -> dict:
    return _codex_budget_from_config(window, native_state.observe_codex_listing(home=home))


def _codex_mode_from_config(config: dict) -> dict:
    if config.get("status") not in ("ok", "missing"):
        return {"mode": "unknown", "config_status": str(config.get("status", "unknown")),
                "configured": False, "config_value": None}
    observation = config.get("omit_skill_descriptions")
    if observation is None:
        return {"mode": "names-only", "config_status": "missing",
                "configured": False, "config_value": None}
    if not isinstance(observation, dict) or observation.get("status") != "ok":
        return {"mode": "unknown", "config_status": "invalid",
                "configured": False, "config_value": None}
    value = observation.get("value")
    return {"mode": "names-only" if value is True else "descriptions",
            "config_status": "ok", "configured": True, "config_value": value}


def _codex_description_listing(config: dict) -> dict:
    return {
        **_codex_mode_from_config(config),
        "default_mode": "names-only",
        "default_from_version": "0.176.0",
        "version_dependent": True,
        "version_observed": False,
        "config_key": "features.omit_skill_descriptions",
        "source": _CODEX_DESCRIPTION_SOURCE,
        "issue": _CODEX_DESCRIPTION_ISSUE,
        "explanation": _CODEX_DESCRIPTION_EXPLANATION,
    }


def _codex_descriptions_listed(description: dict) -> bool | None:
    mode = description.get("mode") if isinstance(description, dict) else None
    if mode == "names-only":
        return False
    if mode == "descriptions":
        return True
    return None


def _codex_listing_status(listed: list, total: int, budget_tokens: int | None,
                         unknown_metadata: int = 0, description_unknown: bool = False) -> str:
    if any((unknown_metadata, budget_tokens is None, description_unknown)):
        return "unknown"
    if not listed:
        return "no_instances"
    return "over_budget_estimate" if total > budget_tokens else "within_budget"


def _codex_tokens_to_free(total: int, budget_tokens: int | None, status: str) -> int | None:
    if status == "unknown" or budget_tokens is None:
        return None
    return max(0, total - budget_tokens)


def _codex_budget_explanation(total: int, budget: dict, descriptions_listed: bool) -> str:
    if descriptions_listed:
        return (f"The ~/.agents/skills listing costs about {total} tokens against "
                f"{budget['budget_tokens']} ({budget['basis']}); Codex then shortens every "
                "description (openai/codex#19679).")
    return (f"The ~/.agents/skills listing names cost about {total} tokens against "
            f"{budget['budget_tokens']} ({budget['basis']}); descriptions are omitted in "
            "this mode, so Codex would omit skills if the names alone exceed the budget "
            "(openai/codex#19679).")


def _codex_listing_candidates(prepared: list[dict]) -> tuple[list[tuple], dict]:
    excluded = {"disabled": 0, "unreadable": 0, "config_disabled": 0, "explicit_only": 0}
    candidates = []
    for record in prepared:
        if _CODEX_LISTING_SCOPE not in record_scopes(record):
            continue
        if record.get("disabled"):
            excluded["disabled"] += 1
        elif record.get("document_missing") or record.get("decode_error"):
            excluded["unreadable"] += 1
        else:
            candidates.append((record, Path(str(record.get("path") or "")) / "SKILL.md"))
    return candidates, excluded


def _codex_partition_candidates(candidates: list[tuple], states: list[dict]) -> tuple:
    listed, explicit, unknown = [], [], []
    excluded_config, missing_metadata = 0, 0
    for (record, document), state in zip(candidates, states):
        if state.get("observed_setting") == "disabled":
            excluded_config += 1
            continue
        invocation = native_state.codex_implicit_invocation(document.parent)
        if invocation["state"] == "unread":
            unknown.append((record, invocation.get("reason", "unreadable")))
        elif invocation["state"] == "explicit_only":
            explicit.append(str(record.get("name", "")))
        else:
            listed.append((record, document))
            if not os.path.lexists(document.parent / "agents" / "openai.yaml"):
                missing_metadata += 1
    return listed, explicit, unknown, excluded_config, missing_metadata


def _codex_unknown_reason(reason: object) -> str:
    reason_text = str(reason).lower()
    if "link" in reason_text or "symlink" in reason_text:
        return "linked"
    if "regular" in reason_text or "fifo" in reason_text:
        return "non_regular"
    if "large" in reason_text:
        return "oversized"
    if "unicode" in reason_text or "decode" in reason_text:
        return "undecodable"
    if "unrecognised" in reason_text or "unrecognized" in reason_text:
        return "unrecognized_value"
    return "unreadable"


def _codex_unknown_metadata_block(unknown: list[tuple], missing_metadata: int) -> dict:
    reason_counts = {"linked": 0, "non_regular": 0, "oversized": 0,
                     "undecodable": 0, "unrecognized_value": 0, "unreadable": 0}
    unknown_names: list[str] = []
    for record, reason in unknown:
        reason_counts[_codex_unknown_reason(reason)] += 1
        if len(unknown_names) < MAX_BRIDGE_NAMES:
            unknown_names.append(bounded_text(str(record.get("name", "")), 128))
    return {
        "total": len(unknown), "names": sorted(unknown_names),
        "omitted": max(0, len(unknown) - len(unknown_names)),
        "reasons": reason_counts,
        "missing_metadata_default_listed": missing_metadata,
    }


def _codex_listing_rows(prepared: list[dict], home) -> tuple[list[tuple], dict, list[str], dict]:
    candidates, excluded = _codex_listing_candidates(prepared)
    states = native_state.observe_codex_states(
        [(str(r.get("name", "")), doc) for r, doc in candidates], home=home)
    listed, explicit, unknown, config_disabled, missing_metadata = _codex_partition_candidates(
        candidates, states)
    excluded["config_disabled"] += config_disabled
    excluded["explicit_only"] = len(explicit)
    excluded["unknown_metadata"] = len(unknown)
    unknown_block = _codex_unknown_metadata_block(unknown, missing_metadata)
    return listed, excluded, sorted(explicit), unknown_block


_CODEX_EXPLICIT_EXPLANATION = (
    "agents/openai.yaml sets policy.allow_implicit_invocation: false, so Codex hides "
    "these skills from the model's skill list. Only an explicit $name reaches them, "
    "and the model may say such a skill does not exist (openai/codex#23454)."
)


def _codex_explicit_block(names: list[str]) -> dict:
    shown = names[:MAX_BRIDGE_NAMES]
    return {"names": shown, "total": len(names), "omitted": len(names) - len(shown),
            "explanation": _CODEX_EXPLICIT_EXPLANATION}


def _codex_explicit_finding(block: dict) -> list[dict]:
    if not block["total"]:
        return []
    first = block["names"][0]
    return [make_finding(
        "codex-explicit-only-skill", "info", "observed",
        f"{block['total']} skill{'s are' if block['total'] != 1 else ' is'} hidden from Codex's model",
        _CODEX_EXPLICIT_EXPLANATION, [], {"names": block["names"], "total": block["total"],
                                          "omitted": block["omitted"]},
        f"Invoke these with ${first} (and so on) by name, or set allow_implicit_invocation: true "
        "if the model should choose them itself; nothing was changed.",
    )]


def codex_listing_section(prepared: list[dict], *, home, window: str) -> tuple[dict, list[dict]]:
    listed, excluded, explicit, unknown_metadata = _codex_listing_rows(prepared, home)
    explicit_block = _codex_explicit_block(explicit)
    config = native_state.observe_codex_listing(home=home)
    description = _codex_description_listing(config)
    descriptions_listed = _codex_descriptions_listed(description)
    total, cut, entries = _codex_listing_entries(listed, descriptions_listed is not False)
    budget = _codex_budget_from_config(window, config)
    budget_tokens = budget["budget_tokens"]
    status = _codex_listing_status(
        listed, total, budget_tokens, unknown_metadata["total"], descriptions_listed is None
    )
    section = {
        "version": 1, "consumer": "codex", "source": _CODEX_LISTING_SOURCE,
        "effective_state": "unknown", "confidence": "partial", "limits": _CODEX_LISTING_LIMITS,
        "status": status, "instances_observed": len(listed) + sum(excluded.values()),
        "listed_skills": len(listed), "excluded": excluded,
        "entries": sorted(entries, key=lambda e: (-e["cut_chars"], e["name"]))[:MAX_GROUP_INSTANCES],
        "entries_total": len(entries), "entries_truncated": len(entries) > MAX_GROUP_INSTANCES,
        "unknown_metadata": unknown_metadata,
        "listing_tokens_estimate": total,
        "listing_estimate_scope": "known metadata only",
        "listing_tokens_method": "ceil(utf-8 bytes / 4) per line, as Codex counts",
        "budget": budget, "tokens_to_free": _codex_tokens_to_free(total, budget_tokens, status),
        "description_listing": description,
        "descriptions_listed": descriptions_listed,
        "truncated_descriptions": {"count": len(cut), "names": sorted(cut)[:MAX_LISTING_OVER_CAP],
                                   "cap_chars": _CODEX_DESCRIPTION_CAP},
        "explicit_only": explicit_block,
        "writes_nothing": True,
    }
    if status != "over_budget_estimate":
        return section, _codex_explicit_finding(explicit_block)
    finding = make_finding(
        "codex-listing-budget", "info", "heuristic",
        "Codex's skill listing may exceed its context budget",
        _codex_budget_explanation(total, budget, descriptions_listed is not False),
        [], {"listing_tokens_estimate": total, "budget": budget,
             "tokens_to_free": section["tokens_to_free"], "listed_skills": len(listed)},
        "Shorten the longest descriptions or disable unused skills; this estimate does not see project or bundled skills.",
    )
    return section, [finding] + _codex_explicit_finding(explicit_block)
