"""Claude Code hygiene analyses: the skill-listing budget and the agents-to-Claude bridge."""

from __future__ import annotations

from pathlib import Path

from . import loader, native_state
from .report_text import bounded_text
from .tokens import DEFAULT_WINDOW, WINDOWS, count_tokens
from .hygiene_base import MAX_BRIDGE_NAMES, MAX_GROUP_INSTANCES, MAX_LISTING_CANDIDATES, MAX_LISTING_OVER_CAP, THIN_DESCRIPTION_CHARS, make_finding, frontmatter_value, current_home_prefix, record_identity, memoized_identity, record_scopes, record_sort_key, redacted_path


#: Claude Code scope ids.  ``claude-code`` is the personal ``~/.claude/skills``
#: root; a project ``.claude/skills`` root is the ``project-claude`` facade id.
_CLAUDE_PERSONAL_SCOPE = "claude-code"
_CLAUDE_PROJECT_SCOPE = "project-claude"
_CLAUDE_LISTING_SOURCE = "https://code.claude.com/docs/en/skills"
_LISTING_SEPARATOR = "\n"
LISTING_CHARS_PER_TOKEN = 4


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
    """A bounded, home-redacted path for the listing evidence."""
    return redacted_path(record.get("physical_path") or record.get("path") or "", home_prefix)


def _listing_description(record: dict) -> str:
    """``description`` plus ``when_to_use``, the two fields the cap applies to."""
    description = record.get("description")
    description = description if isinstance(description, str) else ""
    extensions = record.get("frontmatter_extensions")
    when = extensions.get("when_to_use") if isinstance(extensions, dict) else None
    return description + (when if isinstance(when, str) else "")


def _scan_project_claude_listing(project_root, degraded: list[dict]) -> list[dict]:
    """Observe project ``.claude/skills`` for a report that carries a project root."""
    try:
        root = Path(project_root).expanduser() / ".claude" / "skills"
        if not root.is_dir():
            return []
        rows = loader.scan_dir(root)
    except (OSError, RuntimeError, ValueError) as exc:
        degraded.append({"section": "claude-listing", "reason": bounded_text(str(exc))})
        return []
    for row in rows:
        row["scope"] = _CLAUDE_PROJECT_SCOPE
        row["scope_label"] = "Project .claude"
        row["consumer"] = "claude-code"
        row["path"] = row.get("path") or str(root / str(row.get("name", "")))
        row["physical_path"] = memoized_identity(row["path"])
    return rows


def _claude_listing_records(prepared: list[dict], project_root,
                            degraded: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split observed instances into Claude Code's personal and project roots."""
    personal, project = [], []
    for record in prepared:
        scopes = record_scopes(record)
        if _CLAUDE_PERSONAL_SCOPE in scopes:
            personal.append(record)
        elif _CLAUDE_PROJECT_SCOPE in scopes and project_root is None:
            project.append(record)
    seen = {record_identity(record) for record in personal + project}
    if project_root is not None:
        for row in _scan_project_claude_listing(project_root, degraded):
            if record_identity(row) not in seen:
                project.append(row)
                seen.add(record_identity(row))
    return personal, project


def _listing_hidden_reason(record: dict, state) -> str | None:
    """Which documented rule keeps a skill out of Claude's listing, if any.

    Per code.claude.com/docs/en/skills: skillOverrides "off" and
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


def _listing_entry(record: dict, cap: int, setting: dict | None,
                   excluded: dict, home_prefix: str) -> tuple[dict, str] | None:
    """One listed entry and its listing text, or ``None`` when not listed."""
    hidden = _listing_hidden_reason(record, (setting or {}).get("observed_setting"))
    if hidden:
        excluded[hidden] += 1
        return None
    state = (setting or {}).get("observed_setting")
    name = bounded_text(record.get("name", ""), 128)
    combined = _listing_description(record)
    listing = "name-only" if state == "name-only" else "full"
    if listing == "name-only":
        excluded["name_only"] += 1
    text = name if listing == "name-only" or not combined else f"{name}: {combined[:cap]}"
    counted = min(len(combined), cap) if listing == "full" else 0
    entry = {
        "name": name,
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


def _collect_listing(records: list[dict], cap: int, settings: dict,
                     home_prefix: str) -> tuple[list[tuple[dict, str, dict]], list[str], dict]:
    """Build the listing entries in stable input order."""
    pairs: list[tuple[dict, str, dict]] = []
    over_cap: list[str] = []
    excluded = {"disabled": 0, "skillOverrides_off": 0, "unreadable": 0, "name_only": 0,
                "skillOverrides_user_invocable_only": 0, "disable_model_invocation": 0}
    for record in records:
        built = _listing_entry(
            record, cap, settings.get(str(record.get("name", ""))), excluded, home_prefix
        )
        if built is None:
            continue
        entry, text = built
        pairs.append((entry, text, record))
        if entry["over_cap"]:
            over_cap.append(entry["name"])
    return pairs, over_cap, excluded


def _name_only_candidates(pairs: list[tuple[dict, str, dict]],
                          limit: int) -> tuple[dict, list[dict]]:
    """Largest descriptions that switching to name-only would remove from the listing."""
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
    """Resolve the documented character budget, stating which basis was used."""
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


def _listing_status(listing_chars: int, budget_chars: int, partial: bool) -> str:
    """The budget verdict; partial settings evidence could hide overrides."""
    if partial:
        return "unknown"
    return "over_budget_estimate" if listing_chars > budget_chars else "within_budget"


def _listing_partial_reasons(unreadable: bool, project_root) -> list[str]:
    """Why the listing estimate is partial, in words.

    Project settings can set ``skillOverrides`` for personal skills too, so a
    report without a project root cannot have seen every override. That keeps
    the estimate but marks it partial; only an unreadable settings file makes
    the verdict itself ``unknown``.
    """
    reasons = []
    if unreadable:
        reasons.append("a Claude Code settings file could not be parsed, so an "
                       "override may be hidden; the budget verdict is unknown")
    if project_root is None:
        reasons.append("project settings were not read (no project root), so a "
                       "project skillOverrides entry could change this estimate")
    return reasons


def _native_partial(observation: object) -> bool:
    """True when a settings source exists but could not be parsed.

    ``missing`` (no file) and ``unobserved`` (no project context) cannot hide a
    declaration; only an unreadable or invalid file can, and that is the case
    the listing estimate must disclose.
    """
    if not isinstance(observation, dict):
        return True
    return any(
        isinstance(entry, dict) and entry.get("status") in ("unavailable", "invalid")
        for entry in observation.get("sources", [])
    )


def claude_skill_listing(name: str, frontmatter: dict, *, disabled: bool, home) -> dict:
    """Estimate a personal skill's listing entry from user settings only."""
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
    """Record that this report observed no Claude Code instances at all."""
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
    """Project-root context, or an explicit unavailable signal."""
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


def _claude_listing_finding(section: dict, records: list[dict]) -> dict:
    """One advisory finding when the estimate exceeds the budget."""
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
    """The entries losing the most description text, from all entries, not the first page."""
    cut = [entry for entry, _text, _record in pairs if entry.get("cut_chars")]
    return sorted(cut, key=lambda entry: (-entry["cut_chars"], entry["name"]))[:limit]


def claude_listing_section(prepared: list[dict], *, home, project_root, window: str,
                            degraded: list[dict]) -> tuple[dict, list[dict]]:
    """Estimate Claude Code's skill-listing budget from observed instances."""
    home_prefix = current_home_prefix(home)
    observation = native_state.observe_claude_listing(
        home=home_prefix or None, project=project_root
    )
    personal, project = _claude_listing_records(prepared, project_root, degraded)
    cap = observation.get("max_desc_chars") or native_state.DEFAULT_LISTING_MAX_DESC_CHARS
    names = sorted({str(r.get("name", "")) for r in personal + project if r.get("name")})
    settings = native_state.observe_native_states(
        "claude-code", names, home=home_prefix or None, project=project_root
    )
    partial = bool(observation.get("partial")) or any(
        _native_partial(item) for item in settings.values()
    )
    pairs, over_cap, excluded = _collect_listing(
        personal + project, cap, settings, home_prefix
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
        "confidence": "partial" if (partial or project_root is None) else "observed",
        "partial_reasons": _listing_partial_reasons(partial, project_root),
        "status": _listing_status(listing_chars, budget_chars, partial),
        "instances_observed": len(personal) + len(project),
        "listed_skills": len(pairs),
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
    }
    findings = []
    if section["status"] == "over_budget_estimate":
        findings.append(_claude_listing_finding(section, candidate_records))
    return section, findings


_BRIDGE_SOURCE_SCOPE = "agents"
_BRIDGE_COPY_COMMAND = "jackfield sync <name> --from agents --to claude-code"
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


def _bridge_candidate(record: dict) -> bool:
    """An enabled, readable copy in ``~/.agents/skills`` only."""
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


def _bridge_unavailable_reason(scope: str, degraded: list[dict]) -> tuple[str, str] | None:
    """Why the comparison cannot be made, as ``(state, reason)``, or ``None``."""
    if scope != "all":
        return "unavailable", "Comparing ~/.agents/skills with ~/.claude/skills needs --scope all."
    if any(item.get("truncated") for item in degraded):
        # A copy past the instance limit could be the one that closes a gap,
        # so a truncated scan must not name anything as missing.
        return "partial", "The physical-instance limit was reached, so the comparison is incomplete."
    return None


def agents_bridge_section(prepared: list[dict], *, scope: str, home,
                           degraded: list[dict]) -> tuple[dict, list[dict]]:
    """Explain, read-only, which ~/.agents/skills skills Claude Code cannot see."""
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
