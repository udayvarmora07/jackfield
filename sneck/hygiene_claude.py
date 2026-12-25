"""Claude Code hygiene analyses: the skill-listing budget and the agents-to-Claude bridge."""

from __future__ import annotations

import os
import unicodedata
from pathlib import Path

from . import cloud_reach, loader, native_state
from .report_text import bounded_text
from .tokens import DEFAULT_WINDOW, WINDOWS, count_tokens
from .hygiene_base import MAX_BRIDGE_NAMES, MAX_GROUP_INSTANCES, MAX_LISTING_CANDIDATES, MAX_LISTING_OVER_CAP, THIN_DESCRIPTION_CHARS, make_finding, frontmatter_value, current_home_prefix, record_identity, memoized_identity, record_scopes, record_sort_key, redacted_path
from .hygiene_plugins import claude_plugin_skill_records


#: A project ``.claude/skills`` root is the ``project-claude`` facade id.
_CLAUDE_PERSONAL_SCOPE = "claude-code"
_CLAUDE_PROJECT_SCOPE = "project-claude"
_CLAUDE_PLUGIN_SCOPE = "claude-plugin"
_CLAUDE_SYNCED_PLUGIN_SCOPE = "claude-synced-plugin"
_CLAUDE_SYNCED_SKILL_SCOPE = "claude-synced-skill"
_CLAUDE_LISTING_SOURCE = "https://code.claude.com/docs/en/skills"
_LISTING_SEPARATOR = "\n"
LISTING_CHARS_PER_TOKEN = 4
BUNDLED_SKILLS_NOTE = (
    "Bundled skills ship inside the Claude Code program and cannot be read from "
    "disk; they are not counted, so the real listing is larger."
)


LISTING_ESTIMATE_ASSUMPTION = (
    "4 characters per token; the documented budget is in characters but scales "
    "from a token window and the conversion is not documented"
)
LISTING_TEXT_BASIS = (
    "'<name>: <description>' per entry, joined by one newline; the documented "
    "listing serialization is not published"
)
LISTING_CANDIDATE_WORDING = (
    "Candidates by size only. Claude Code drops descriptions starting with the "
    "least-invoked skills, which this tool cannot observe, so it cannot say "
    "which descriptions are actually dropped."
)


def _listing_path(record: dict, home_prefix: str) -> str:
    return redacted_path(record.get("physical_path") or record.get("path") or "", home_prefix)


def _listing_description(record: dict) -> str:
    """The two fields the description cap applies to."""
    description = record.get("description")
    description = description if isinstance(description, str) else ""
    extensions = record.get("frontmatter_extensions")
    when = extensions.get("when_to_use") if isinstance(extensions, dict) else None
    return description + (when if isinstance(when, str) else "")


def _project_claude_roots(project_root) -> tuple[list[Path], bool]:
    try:
        start = Path(str(project_root)).expanduser().resolve()
    except (OSError, RuntimeError, TypeError, ValueError):
        return [], True
    chain = []
    current = start
    while True:
        chain.append(current)
        if os.path.lexists(current / ".git"):
            return chain, True
        parent = current.parent
        if parent == current:
            break
        current = parent
    return [start], False


def _scan_project_root(root: Path, degraded: list[dict], home_prefix: str) -> list[dict]:
    if not os.path.lexists(root):
        return []
    if not root.is_dir():
        degraded.append({
            "section": "claude-listing",
            "instance": redacted_path(str(root), home_prefix),
            "reason": "project .claude/skills is not a readable directory",
        })
        return []
    events: list[dict] = []
    try:
        rows = loader.scan_dir(root, annotate_paths=True, collector=events)
    except (OSError, RuntimeError, ValueError) as exc:
        degraded.append({
            "section": "claude-listing",
            "instance": redacted_path(str(root), home_prefix),
            "reason": bounded_text(str(exc), 256),
        })
        return []
    for event in events:
        degraded.append({
            "section": "claude-listing",
            "instance": redacted_path(str(root), home_prefix),
            "reason": bounded_text(str(event.get("reason", "project skills scan failed")), 256),
        })
    for row in rows:
        row["scope"] = _CLAUDE_PROJECT_SCOPE
        row["scope_label"] = "Project .claude"
        row["consumer"] = "claude-code"
        row["path"] = row.get("path") or str(root / str(row.get("name", "")))
        row["physical_path"] = memoized_identity(row["path"])
    return rows


def _project_no_git_reason(project_root) -> str | None:
    _roots, complete = _project_claude_roots(project_root)
    if complete:
        return None
    return (
        "no .git repository root was found above the project folder, so "
        "parent .claude/skills folders were not observed"
    )


def _scan_project_claude_listing(project_root, degraded: list[dict],
                                 home_prefix: str = "") -> list[dict]:
    roots, _complete = _project_claude_roots(project_root)
    rows: list[dict] = []
    for base in roots:
        rows.extend(_scan_project_root(base / ".claude" / "skills", degraded, home_prefix))
    return rows


def _project_scan_reasons(degraded: list[dict], start: int) -> list[str]:
    reasons = []
    for item in degraded[start:]:
        if item.get("section") == "claude-listing" and item.get("reason"):
            reasons.append(str(item["reason"]))
    return reasons


def _project_reasons_for_listing(degraded: list[dict], start: int,
                                 project_root) -> list[str]:
    reasons = _project_scan_reasons(degraded, start)
    if project_root is not None:
        no_git = _project_no_git_reason(project_root)
        if no_git is not None:
            reasons.append(no_git)
    return reasons


def _claude_listing_records(prepared: list[dict], project_root,
                            degraded: list[dict], home_prefix: str = "") -> tuple[list[dict], list[dict]]:
    personal, project = [], []
    for record in prepared:
        scopes = record_scopes(record)
        if _CLAUDE_PERSONAL_SCOPE in scopes:
            personal.append(record)
        elif _CLAUDE_PROJECT_SCOPE in scopes and project_root is None:
            project.append(record)
    seen = {record_identity(record) for record in personal + project}
    if project_root is not None:
        for row in _scan_project_claude_listing(project_root, degraded, home_prefix):
            if record_identity(row) not in seen:
                project.append(row)
                seen.add(record_identity(row))
    return personal, project


def _listing_hidden_reason(record: dict, state) -> str | None:
    """Per code.claude.com/docs/en/skills: skillOverrides "off" and
    "user-invocable-only" are "Hidden" from the listing, and frontmatter
    ``disable-model-invocation: true`` keeps the description out of context.
    """
    if record.get("disabled"):
        return "disabled"
    if record.get("document_missing") or record.get("decode_error"):
        return "unreadable"
    if state == "off":
        return "skillOverrides_off"
    if state == "user-invocable-only":
        return "skillOverrides_user_invocable_only"
    if frontmatter_value(record, "disable-model-invocation") is True:
        return "disable_model_invocation"
    return None


def _listing_source(record: dict) -> str:
    scope = str(record.get("scope", ""))
    if scope == _CLAUDE_PROJECT_SCOPE:
        return "project"
    if scope == _CLAUDE_PLUGIN_SCOPE:
        return "plugins"
    if scope == _CLAUDE_SYNCED_PLUGIN_SCOPE:
        return "synced_plugins"
    if scope == _CLAUDE_SYNCED_SKILL_SCOPE:
        return "synced_skills"
    return "personal"


def _listing_entry(record: dict, cap: int, state: str | None,
                   excluded: dict, home_prefix: str) -> tuple[dict, str]:
    name = bounded_text(record.get("name", ""), 128)
    combined = _listing_description(record)
    listing = "name-only" if state == "name-only" else "full"
    if listing == "name-only":
        excluded["name_only"] += 1
    text = name if listing == "name-only" or not combined else f"{name}: {combined[:cap]}"
    counted = min(len(combined), cap) if listing == "full" else 0
    entry = {
        "name": name,
        "source": _listing_source(record),
        "scope": bounded_text(record.get("scope", ""), 128),
        "path": _listing_path(record, home_prefix),
        "listing": listing,
        "description_chars": len(combined),
        "counted_description_chars": counted,
        "over_cap": listing == "full" and len(combined) > cap,
        "cut_chars": (len(combined) - counted) * (listing == "full"),
        "thin": min(listing == "full", len(combined) < THIN_DESCRIPTION_CHARS),
        "entry_chars": len(text),
    }
    return entry, text


def _claude_name_refused(name: object) -> bool:
    if not isinstance(name, str) or not name:
        return True
    return any(unicodedata.category(ch).startswith("C") for ch in name)


def _note_refused_listing_names(records: list[dict], degraded: list[dict]) -> None:
    count = sum(1 for record in records if _claude_name_refused(record.get("name", "")))
    if count:
        degraded.append({
            "section": "claude-listing",
            "reason": f"{count} skill name(s) contain characters Claude Code refuses",
        })


def _listing_eligible_records(records: list[dict], settings: dict, excluded: dict):
    seen_names: set[str] = set()
    for record in records:
        raw_name = record.get("name", "")
        if _claude_name_refused(raw_name):
            excluded["refused_name"] += 1
            continue
        if record.get("_claude_marketplace_plugin"):
            state = None
        else:
            setting = settings.get(str(raw_name))
            state = (setting or {}).get("observed_setting")
        hidden = _listing_hidden_reason(record, state)
        if hidden:
            excluded[hidden] += 1
            continue
        name = bounded_text(raw_name, 128)
        if name in seen_names:
            excluded["duplicate_name"] += 1
            continue
        seen_names.add(name)
        yield record, state


def _collect_listing(records: list[dict], cap: int, settings: dict,
                     home_prefix: str) -> tuple[list[tuple[dict, str, dict]], list[str], dict]:
    pairs: list[tuple[dict, str, dict]] = []
    over_cap: list[str] = []
    excluded = {"disabled": 0, "skillOverrides_off": 0, "unreadable": 0, "name_only": 0,
                "skillOverrides_user_invocable_only": 0, "disable_model_invocation": 0,
                "duplicate_name": 0, "refused_name": 0}
    for record, state in _listing_eligible_records(records, settings, excluded):
        entry, text = _listing_entry(record, cap, state, excluded, home_prefix)
        pairs.append((entry, text, record))
        if entry["over_cap"]:
            over_cap.append(entry["name"])
    return pairs, over_cap, excluded


def _name_only_candidates(pairs: list[tuple[dict, str, dict]],
                          limit: int) -> tuple[dict, list[dict]]:
    ranked = sorted(
        ((entry, record) for entry, _text, record in pairs if entry["listing"] == "full"),
        key=lambda item: (
            -item[0]["description_chars"],
            str(item[0]["name"]).casefold(),
            str(item[0]["path"]),
        ),
    )
    shown = ranked[:limit]
    section = {
        "candidates": [
            {
                "name": entry["name"],
                "path": entry["path"],
                "description_chars": entry["description_chars"],
                "freed_chars": max(0, entry["entry_chars"] - len(entry["name"])),
            }
            for entry, _record in shown
        ],
        "total": len(ranked),
        "omitted": max(0, len(ranked) - len(shown)),
        "wording": LISTING_CANDIDATE_WORDING,
    }
    return section, [record for _entry, record in shown]


def _listing_budget(observation: dict, window: str) -> dict:
    env = observation.get("env_budget") or {}
    window_tokens = WINDOWS[window]
    if env.get("status") == "set":
        chars = int(env["value"])
        return {
            "basis": f"env {native_state.LISTING_BUDGET_ENV}",
            "budget_chars": chars,
            "budget_tokens": None,
            "budget_chars_estimate": chars,
            "window": window,
            "window_tokens": window_tokens,
            "fraction": None,
            "env_status": env.get("status"),
            "assumption": (
                "the environment variable states the budget directly in characters; "
                "no token conversion is applied"
            ),
        }
    fraction = observation.get("budget_fraction")
    basis = "skillListingBudgetFraction setting"
    if fraction is None:
        fraction = native_state.DEFAULT_LISTING_BUDGET_FRACTION
        basis = "default 1% of the context window (no skillListingBudgetFraction setting observed)"
    tokens = fraction * window_tokens
    return {
        "basis": basis,
        "budget_chars": None,
        "budget_tokens": int(round(tokens)),
        "budget_chars_estimate": int(round(tokens * LISTING_CHARS_PER_TOKEN)),
        "window": window,
        "window_tokens": window_tokens,
        "fraction": fraction,
        "env_status": env.get("status"),
        "assumption": LISTING_ESTIMATE_ASSUMPTION,
    }


def _listing_verdict(listing_chars: int, budget_chars: int, incomplete: bool) -> str:
    if listing_chars > budget_chars:
        return "over_budget_estimate"
    if incomplete:
        return "incomplete"
    return "within_budget"


def _listing_status(listing_chars: int, budget_chars: int, partial: bool,
                    incomplete: bool = False) -> str:
    if partial:
        return "unknown"
    return _listing_verdict(listing_chars, budget_chars, incomplete)


def _listing_partial_reasons(unreadable: bool, project_root) -> list[str]:
    """Project settings can override personal skills too, so no project root means partial.

    Only an unreadable settings file makes the verdict ``unknown``.
    """
    reasons = []
    if unreadable:
        reasons.append("a Claude Code settings file could not be parsed, so an "
                       "override may be hidden; the budget verdict is unknown")
    if project_root is None:
        reasons.append("project settings were not read (no project root), so a "
                       "project skillOverrides entry could change this estimate")
    return reasons


def _claude_partial_reasons(partial: bool, project_root, plugin_state: dict,
                             project_reasons: list[str] | None = None) -> list[str]:
    reasons = _listing_partial_reasons(partial, project_root)
    for reason in project_reasons or []:
        if reason not in reasons:
            reasons.append(reason)
    reasons.append(BUNDLED_SKILLS_NOTE)
    reasons.append(
        "command-line --settings and --add-dir settings and non-file managed settings "
        "are not observed, so enabledPlugins precedence could differ"
    )
    state = plugin_state.get("state") if isinstance(plugin_state, dict) else None
    if state == "partial":
        reasons.append("some Claude Code plugin settings or folders could not be read, "
                       "so plugin skills may be missing")
    elif state == "unavailable":
        reasons.append("Claude Code plugin settings and folders could not be observed")
    for key in ("synced_plugins", "synced_skills"):
        item = plugin_state.get(key) if isinstance(plugin_state, dict) else None
        if isinstance(item, dict) and item.get("state") == "partial":
            reasons.append("some synced Claude Code plugin or skill files could not be read, "
                           "so synced skills may be missing")
    return reasons


def _native_partial(observation: object) -> bool:
    """``missing`` and ``unobserved`` cannot hide a declaration; unreadable or invalid can."""
    if not isinstance(observation, dict):
        return True
    return any(
        isinstance(entry, dict) and entry.get("status") in ("unavailable", "invalid")
        for entry in observation.get("sources", [])
    )


def claude_skill_listing(name: str, frontmatter: dict, *, disabled: bool, home) -> dict:
    observation = native_state.observe_claude_listing(home=home)
    setting = native_state.observe_native_states("claude-code", [name], home=home).get(name)
    if observation.get("partial") or _native_partial(setting):
        return {"entry_chars": None, "budget_chars": None, "listing": "unknown",
                "basis": "User settings are incomplete. Project settings are unobserved."}

    record = {"name": name, "description": frontmatter.get("description"),
              "frontmatter_extensions": frontmatter, "disabled": disabled}
    cap = observation.get("max_desc_chars") or native_state.DEFAULT_LISTING_MAX_DESC_CHARS
    pairs, _, _ = _collect_listing([record], cap, {name: setting}, "")
    budget = _listing_budget(observation, DEFAULT_WINDOW)
    return {"entry_chars": pairs[0][0]["entry_chars"] if pairs else 0,
            "budget_chars": budget["budget_chars_estimate"],
            "listing": pairs[0][0]["listing"] if pairs else "hidden",
            "basis": f"Based on {budget['basis']}. Project settings not observed."}


def note_listing_scope(unavailable: list[dict], section: dict) -> None:
    if section.get("instances_observed"):
        return
    unavailable.append({
        "signal": "claude-listing-scope",
        "explanation": (
            "no Claude Code scope instances were observed in this report, so the "
            "skill-listing budget was not estimated"
        ),
    })


def _project_listing_state(project_root, project_records: list[dict],
                           home_prefix: str) -> dict:
    if project_root is None:
        return {
            "state": "unavailable",
            "reason": (
                "this report carries no project root, so project .claude/skills "
                "instances were not observed"
            ),
        }
    return {
        "state": "observed",
        "root": redacted_path(project_root, home_prefix),
        "instances": len(project_records),
    }


def _dedupe_listing_sources(*groups: list[dict]) -> tuple[list[dict], ...]:
    seen: set[str] = set()
    result: list[list[dict]] = []
    for rows in groups:
        kept = []
        for record in rows:
            identity = record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            kept.append(record)
        result.append(kept)
    return tuple(result)


def _claude_listing_partial(observation: dict, settings: dict, plugin_state: dict) -> bool:
    states = [plugin_state.get("state") if isinstance(plugin_state, dict) else None]
    if isinstance(plugin_state, dict):
        for key in ("synced_plugins", "synced_skills"):
            item = plugin_state.get(key)
            states.append(item.get("state") if isinstance(item, dict) else None)
    return (bool(observation.get("partial"))
            or any(_native_partial(item) for item in settings.values())
            or any(state in ("partial", "unavailable") for state in states))


def _claude_plugin_counts(plugin_state: dict) -> dict:
    state = plugin_state.get("state") if isinstance(plugin_state, dict) else "observed"
    enabled = plugin_state.get("enabled_plugins", 0) if isinstance(plugin_state, dict) else 0
    disabled = plugin_state.get("disabled_plugins", 0) if isinstance(plugin_state, dict) else 0
    return {"state": state, "enabled_plugins": int(enabled or 0),
            "disabled_plugins": int(disabled or 0)}


def _claude_nested_source_counts(plugin_state: dict, key: str,
                                 observed: int, listed: int) -> dict:
    item = plugin_state.get(key) if isinstance(plugin_state, dict) else None
    state = item.get("state", "observed") if isinstance(item, dict) else "observed"
    result = {"state": state, "observed": observed, "listed": listed}
    if isinstance(item, dict):
        result["enabled_plugins"] = int(item.get("enabled_plugins", 0) or 0)
        result["disabled_plugins"] = int(item.get("disabled_plugins", 0) or 0)
    return result


def _split_extra_sources(records: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    plugins, synced_plugins, synced_skills = [], [], []
    for record in records:
        scope = record.get("scope")
        if scope == _CLAUDE_SYNCED_PLUGIN_SCOPE:
            synced_plugins.append(record)
        elif scope == _CLAUDE_SYNCED_SKILL_SCOPE:
            synced_skills.append(record)
        else:
            plugins.append(record)
    return plugins, synced_plugins, synced_skills


def _claude_project_source(project_root, project_reasons: list[str],
                           observed: int, listed: int) -> dict:
    if project_root is None:
        state = "unavailable"
    elif project_reasons:
        state = "partial"
    else:
        state = "observed"
    result = {"state": state, "observed": observed, "listed": listed}
    if project_reasons:
        result["reason"] = project_reasons[0]
    return result


def _claude_source_counts(personal: list[dict], plugins: list[dict],
                          synced_plugins: list[dict], synced_skills: list[dict],
                          project: list[dict], project_root, plugin_state: dict,
                          pairs: list, project_reasons: list[str] | None = None) -> dict:
    listed = {"personal": 0, "plugins": 0, "synced_plugins": 0,
              "synced_skills": 0, "project": 0}
    for entry, _text, _record in pairs:
        source = entry.get("source")
        if source in listed:
            listed[source] += 1
    plugin_info = _claude_plugin_counts(plugin_state)
    plugin_info.update({"observed": len(plugins), "listed": listed["plugins"]})
    return {
        "personal": {"observed": len(personal), "listed": listed["personal"]},
        "plugins": plugin_info,
        "synced_plugins": _claude_nested_source_counts(
            plugin_state, "synced_plugins", len(synced_plugins), listed["synced_plugins"]),
        "synced_skills": _claude_nested_source_counts(
            plugin_state, "synced_skills", len(synced_skills), listed["synced_skills"]),
        "project": _claude_project_source(
            project_root, project_reasons or [], len(project), listed["project"]),
        "bundled": {
            "state": "unobserved",
            "counted": False,
            "observed": None,
            "listed": None,
            "note": BUNDLED_SKILLS_NOTE,
        },
    }


def _claude_listing_finding(section: dict, records: list[dict]) -> dict:
    budget = section["budget"]
    return make_finding(
        "claude-listing-budget", "info", "heuristic",
        "Claude Code's skill listing may exceed its character budget",
        (
            f"The observed listing is {section['listing_chars']} characters against an "
            f"estimated budget of {budget['budget_chars_estimate']} "
            f"({budget['basis']}); the conversion is an estimate, not a measurement."
        ),
        records,
        {
            "status": section["status"],
            "listing_chars": section["listing_chars"],
            "budget": budget,
            "chars_to_free": section["chars_to_free"],
            "name_only_candidates": section["name_only_candidates"]["total"],
            "candidates_by_size_only": True,
        },
        "Review the name-only candidates in the claude_listing section; this tool cannot know which descriptions are actually dropped.",
    )


def _largest_cuts(pairs: list, limit: int = 20) -> list[dict]:
    cut = [entry for entry, _text, _record in pairs if entry.get("cut_chars")]
    return sorted(cut, key=lambda entry: (-entry["cut_chars"], entry["name"]))[:limit]


def _claude_plugin_listing_records(scope: str, home, project_root,
                                   degraded: list[dict]) -> tuple[list[dict], dict]:
    if scope in ("all", "claude-code"):
        return claude_plugin_skill_records(home, project_root, degraded)
    return [], {"state": "observed", "enabled_plugins": 0, "disabled_plugins": 0,
                "synced_plugins": {"state": "observed", "enabled_plugins": 0,
                                   "disabled_plugins": 0},
                "synced_skills": {"state": "observed"},
                "source": "https://code.claude.com/docs/en/plugins/loading",
                "writes_nothing": True}


def claude_listing_section(prepared: list[dict], *, home, project_root, window: str,
                            degraded: list[dict], scope: str = "all") -> tuple[dict, list[dict]]:
    home_prefix = current_home_prefix(home)
    native_home = Path(home_prefix) if home_prefix else None
    observation = native_state.observe_claude_listing(
        home=native_home, project=project_root
    )
    before_project_degraded = len(degraded)
    personal, project = _claude_listing_records(
        prepared, project_root, degraded, home_prefix
    )
    project_reasons = _project_reasons_for_listing(
        degraded, before_project_degraded, project_root)
    extra_records, plugin_state = _claude_plugin_listing_records(
        scope, native_home, project_root, degraded
    )
    plugin_records, synced_plugin_records, synced_skill_records = _split_extra_sources(
        extra_records
    )
    personal, plugin_records, synced_plugin_records, synced_skill_records, project = (
        _dedupe_listing_sources(
            personal, plugin_records, synced_plugin_records, synced_skill_records, project
        )
    )
    combined_records = (personal + plugin_records + synced_plugin_records +
                        synced_skill_records + project)
    _note_refused_listing_names(combined_records, degraded)
    cap = observation.get("max_desc_chars") or native_state.DEFAULT_LISTING_MAX_DESC_CHARS
    names = sorted({str(r.get("name", "")) for r in combined_records if r.get("name")})
    settings = native_state.observe_native_states(
        "claude-code", names, home=native_home, project=project_root
    )
    partial = _claude_listing_partial(observation, settings, plugin_state)
    pairs, over_cap, excluded = _collect_listing(
        combined_records, cap, settings, home_prefix
    )
    listing_text = _LISTING_SEPARATOR.join(text for _entry, text, _record in pairs)
    listing_chars = len(listing_text)
    listing_tokens, method = count_tokens(listing_text)
    budget = _listing_budget(observation, window)
    budget_chars = int(budget["budget_chars_estimate"])
    candidates, candidate_records = _name_only_candidates(pairs, MAX_LISTING_CANDIDATES)
    section = {
        "version": 1,
        "consumer": "claude-code",
        "source": _CLAUDE_LISTING_SOURCE,
        "effective_state": "unknown",
        "confidence": "partial",
        "partial_reasons": _claude_partial_reasons(
            partial, project_root, plugin_state, project_reasons),
        "status": _listing_status(listing_chars, budget_chars, partial, True),
        "instances_observed": len(combined_records),
        "listed_skills": len(pairs),
        "sources": _claude_source_counts(
            personal, plugin_records, synced_plugin_records, synced_skill_records,
            project, project_root, plugin_state, pairs, project_reasons
        ),
        "entries": [entry for entry, _text, _record in pairs[:MAX_GROUP_INSTANCES]],
        "entries_total": len(pairs),
        "entries_truncated": len(pairs) > MAX_GROUP_INSTANCES,
        "largest_cuts": _largest_cuts(pairs),
        "listing_chars": listing_chars,
        "listing_tokens_estimate": listing_tokens,
        "listing_tokens_method": method,
        "listing_text_basis": LISTING_TEXT_BASIS,
        "max_description_chars": cap,
        "budget": budget,
        "chars_to_free": max(0, listing_chars - budget_chars),
        "name_only_candidates": candidates,
        "over_cap": {
            "count": len(over_cap),
            "names": over_cap[:MAX_LISTING_OVER_CAP],
            "omitted": max(0, len(over_cap) - MAX_LISTING_OVER_CAP),
            "max_description_chars": cap,
        },
        "excluded": excluded,
        "settings": observation,
        "project_skills": _project_listing_state(project_root, project, home_prefix),
        "plugin_skills": _claude_plugin_counts(plugin_state),
    }
    findings = []
    if section["status"] == "over_budget_estimate":
        findings.append(_claude_listing_finding(section, candidate_records))
    return section, findings


_BRIDGE_SOURCE_SCOPE = "agents"
_BRIDGE_COPY_COMMAND = "sneck sync <name> --from agents --to claude-code"
_BRIDGE_EXPLANATION = (
    "Claude Code documents ~/.claude/skills, project .claude/skills, managed and "
    "plugin skills, but not ~/.agents/skills, so a skill that exists only there "
    "is not loaded by Claude Code (anthropics/claude-code #31005 asks for it and "
    "is open)."
)
_BRIDGE_REMEDIES = (
    {
        "kind": "copy",
        "command": _BRIDGE_COPY_COMMAND,
        "note": "An independent copy; the hygiene report flags it if the copies later differ.",
    },
    {
        "kind": "link",
        "command": "ln -s ~/.agents/skills/<name> ~/.claude/skills/<name>",
        "note": (
            "Claude Code's handling of symlinked skill folders is reported unreliable "
            "(anthropics/claude-code #14836, open). This tool shows such a link "
            "read-only and keeps edits in ~/.agents/skills."
        ),
    },
)


def claude_cloud_section(prepared: list[dict], *, scope: str, home, project_root) -> dict:
    """Which Claude Code skills a cloud session can load (see ``cloud_reach``)."""
    covered = scope in {_CLAUDE_PERSONAL_SCOPE, "all"}
    personal, project = _claude_listing_records(prepared, project_root, []) if covered else ([], [])
    return cloud_reach.cloud_reach_section(
        [str(record.get("name", "")) for record in personal],
        [(str(record.get("name", "")), Path(str(record["path"]))) for record in project if record.get("path")],
        scope=scope, home=home, project_root=project_root)


def _bridge_candidate(record: dict) -> bool:
    scopes_seen = record_scopes(record)
    return (
        _BRIDGE_SOURCE_SCOPE in scopes_seen
        and _CLAUDE_PERSONAL_SCOPE not in scopes_seen
        and not record.get("disabled")
        and not record.get("malformed")
    )


def _bridge_missing(prepared: list[dict]) -> list[dict]:
    claude_names = {
        str(r.get("name", "")) for r in prepared if _CLAUDE_PERSONAL_SCOPE in record_scopes(r)
    }
    missing = [
        r for r in prepared
        if _bridge_candidate(r) and str(r.get("name", "")) not in claude_names
    ]
    return sorted(missing, key=record_sort_key)


def _instance_scan_truncated(degraded: list[dict]) -> bool:
    return any(item.get("truncated") and item.get("section") == "physical-instances" for item in degraded)


def _bridge_unavailable_reason(scope: str, degraded: list[dict]) -> tuple[str, str] | None:
    if scope != "all":
        return "unavailable", "Comparing ~/.agents/skills with ~/.claude/skills needs --scope all."
    if _instance_scan_truncated(degraded):
        # A truncated scan must not name anything as missing. Other bounded
        # sections, such as the similar-skills search, do not change this list.
        return "partial", "The physical-instance limit was reached, so the comparison is incomplete."
    return None


def agents_bridge_section(prepared: list[dict], *, scope: str, home,
                           degraded: list[dict]) -> tuple[dict, list[dict]]:
    section = {
        "version": 1,
        "consumer": "claude-code",
        "source_scope": _BRIDGE_SOURCE_SCOPE,
        "source": _CLAUDE_LISTING_SOURCE,
        "explanation": _BRIDGE_EXPLANATION,
        "remedies": [dict(item) for item in _BRIDGE_REMEDIES],
        "writes_nothing": True,
        "missing": [],
        "missing_total": 0,
        "omitted": 0,
    }
    blocked = _bridge_unavailable_reason(scope, degraded)
    if blocked is not None:
        section["state"], section["reason"] = blocked
        return section, []
    home_prefix = current_home_prefix(home)
    missing = _bridge_missing(prepared)
    section["state"] = "observed"
    section["missing"] = [
        {"name": bounded_text(r.get("name", ""), 128), "path": _listing_path(r, home_prefix)}
        for r in missing[:MAX_BRIDGE_NAMES]
    ]
    section["missing_total"] = len(missing)
    section["omitted"] = max(0, len(missing) - MAX_BRIDGE_NAMES)
    if not missing:
        return section, []
    finding = make_finding(
        "agents-bridge-gap", "info", "observed",
        f"{len(missing)} skill(s) in ~/.agents/skills are not visible to Claude Code",
        _BRIDGE_EXPLANATION,
        missing[:MAX_GROUP_INSTANCES],
        {"missing_total": len(missing), "copy_command": _BRIDGE_COPY_COMMAND},
        "Copy the ones Claude Code should use with the sync command; nothing was changed.",
    )
    return section, [finding]
