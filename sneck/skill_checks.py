"""Per-skill checks for the "Why isn’t this skill used?" page.

Additive evidence for ``effective.explain(..., skill=NAME)``.  Every check is
derived from the existing resolution, validator, key support and hygiene
listing sections; nothing here claims that an agent loaded or did not load a
skill.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

from . import cloud_reach, documents, key_support, names, native_state, paths, setting_checks, validator
from .hygiene_base import THIN_DESCRIPTION_CHARS
from .report_text import bounded_text
from .tokens import DEFAULT_WINDOW

SPEC_SOURCE = "https://agentskills.io/specification"
LISTING_CONSUMERS = frozenset({"claude-code", "codex", "antigravity"})
CODEX_DESCRIPTION_CAP = 1024  # hygiene_codex._CODEX_DESCRIPTION_CAP (openai/codex#19679)
CHECK_ORDER = ("winner", "settings", "name", "header", "paths", "description", "cloud", "listing")
_LINE_RE = re.compile(r"\bline (\d+)\b")
_DUPLICATE_RE = re.compile(r"duplicate frontmatter key: '([^']*)'")
_STATE_RANK = {"fail": 5, "warn": 4, "unknown": 3, "info": 2, "ok": 1}


def _rule(state: str, word: str, text: str, fix: str | None = None) -> dict:
    return {"state": state, "word": word, "text": text, "fix": fix}


def _sourced_rule(source: str, state: str, word: str, text: str) -> dict:
    rule = _rule(state, word, text)
    rule["source"] = source
    return rule


# Per-agent name and missing-header rules, with the source URL for each row.
# A fail is used only where the source says the skill is refused or skipped.
AGENT_RULES: dict[str, dict] = {
    "claude-code": {
        "source": "https://code.claude.com/docs/en/skills",
        "mismatch": _rule(
            "info", "Name sets the command",
            "Claude Code uses the name line as the command when set; the folder name also invokes the skill.",
        ),
        "pattern": _rule(
            "warn", "Standard asks for lowercase names",
            "The skill standard asks for matching names; Claude Code doesn’t document what it does otherwise. The standard also asks for lowercase names.",
        ),
        "length": _rule(
            "warn", "Standard asks for 64 or fewer",
            "The skill standard asks for matching names; Claude Code doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "refused": _rule(
            "fail", "Name may be refused",
            "Claude Code refuses names with control, direction, private-use or unassigned characters, certain blanks, < or >.",
        ),
        "missing_name": _rule(
            "info", "Uses folder name",
            "Claude Code uses the folder name as the command when there is no name line.",
        ),
        "missing_description": _rule(
            "info", "Uses first line",
            "Claude Code uses the first non-empty line of the body as the description when there is no description line.",
        ),
    },
    "codex": {
        "source": "https://learn.chatgpt.com/docs/build-skills",
        "mismatch": _rule(
            "warn", "Standard asks for matching names",
            "The skill standard asks for matching names; Codex doesn’t document what it does otherwise.",
        ),
        "pattern": _rule(
            "warn", "Standard asks for lowercase names",
            "The skill standard asks for matching names; Codex doesn’t document what it does otherwise. The standard also asks for lowercase names.",
        ),
        "length": _rule(
            "warn", "Standard asks for 64 or fewer",
            "The skill standard asks for matching names; Codex doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "missing_name": _rule(
            "warn", "Header incomplete",
            "Codex documents name and description as required, but doesn’t say whether a skill without them is skipped.",
        ),
        "missing_description": _rule(
            "warn", "Header incomplete",
            "Codex documents name and description as required, but doesn’t say whether a skill without them is skipped.",
        ),
    },
    "cursor": {
        "source": "https://docs.grok.com/build/agents-window/skills",
        "mismatch": _rule(
            "warn", "Name must match folder",
            "Grok Build documents that the name must match the parent folder and use lowercase letters, numbers and hyphens, but doesn’t say whether it refuses other names.",
        ),
        "pattern": _rule(
            "warn", "Lowercase documented",
            "Grok Build documents lowercase letters, numbers and hyphens only for names, but doesn’t say whether it refuses other names.",
        ),
        "length": _rule(
            "warn", "Standard asks for 64 or fewer",
            "The skill standard asks for matching names; Grok Build doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "missing_name": _rule(
            "warn", "Header incomplete",
            "Grok Build documents name as required, but doesn’t say whether a skill without one is skipped.",
        ),
        "missing_description": _rule(
            "warn", "Description missing",
            "Grok Build shows a warning without a description, but you can still invoke the skill by name.",
            "Add a description so the agent can pick the skill on its own",
        ),
    },
    "opencode": {
        "source": "https://opencode.ai/docs/skills/",
        "mismatch": _rule(
            "info", "Display label only",
            "OpenCode uses the folder name as the skill ID and the name line only as a display label.",
        ),
        "pattern": _rule(
            "info", "Not enforced",
            "OpenCode V2 doesn’t enforce the lowercase name pattern or a match between the name line and the folder.",
        ),
        "length": _rule(
            "info", "Not enforced",
            "OpenCode V2 doesn’t enforce the 1–64 character name recommendation.",
        ),
        "missing_name": _rule(
            "info", "Optional",
            "OpenCode doesn’t require a name line; the folder name is the skill ID.",
        ),
        "missing_description": _rule(
            "warn", "Not advertised",
            "OpenCode doesn’t advertise a skill without a description, though it can still be loaded by ID.",
            "Add a description so the model can discover the skill",
        ),
    },
    "gemini": {
        "source": "https://geminicli.com/docs/cli/creating-skills/",
        "mismatch": _rule(
            "warn", "Name should match folder",
            "Gemini CLI says the name should match the directory name, but doesn’t say what it does otherwise.",
        ),
        "pattern": _rule(
            "warn", "Standard asks for lowercase names",
            "The skill standard asks for matching names; Gemini CLI doesn’t document what it does otherwise. The standard also asks for lowercase names.",
        ),
        "length": _rule(
            "warn", "Standard asks for 64 or fewer",
            "The skill standard asks for matching names; Gemini CLI doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "missing_name": _sourced_rule(
            setting_checks.GEMINI_LOADER_SOURCE, "fail", "Skill skipped",
            "Gemini CLI skips a skill without a name.",
        ),
        "missing_description": _sourced_rule(
            setting_checks.GEMINI_LOADER_SOURCE, "fail", "Skill skipped",
            "Gemini CLI skips a skill without a description.",
        ),
    },
    "antigravity": {
        "source": "https://antigravity.google/docs/skills/",
        "mismatch": _rule(
            "info", "Name is the identifier",
            "Antigravity uses the name line as the skill identifier when set; the folder name is only the default.",
        ),
        "pattern": _rule(
            "warn", "Lowercase documented",
            "Antigravity documents lowercase names with hyphens for spaces, but doesn’t say whether it refuses other names.",
        ),
        "length": _rule(
            "warn", "Standard asks for 64 or fewer",
            "The skill standard asks for matching names; Antigravity doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "missing_name": _rule(
            "info", "Uses folder name",
            "Antigravity uses the folder name when there is no name line.",
        ),
        "missing_description": _rule(
            "warn", "Description required",
            "Antigravity documents description as required, but doesn’t say whether a skill without one is skipped.",
        ),
    },
    "commandcode": {
        "source": "https://commandcode.ai/docs/skills",
        "mismatch": _rule(
            "fail", "Skill skipped",
            "Command Code skips a skill whose name does not match its folder.",
        ),
        "pattern": _rule(
            "fail", "Skill skipped",
            "Command Code skips a skill whose name is not lowercase letters, numbers and hyphens only, or starts or ends with a hyphen, or has two hyphens in a row.",
        ),
        "length": _rule(
            "fail", "Skill skipped",
            "Command Code skips a skill whose name is longer than 64 characters.",
        ),
        "missing_name": _rule(
            "fail", "Header incomplete",
            "Command Code skips a skill whose frontmatter is missing a name.",
        ),
        "missing_description": _rule(
            "fail", "Not loaded",
            "Command Code always prevents loading when description is missing or empty.",
        ),
    },
    "cline": {
        "source": "https://docs.cline.bot/customization/skills",
        "mismatch": _rule(
            "warn", "Name must match folder",
            "Cline documents that the name must match the folder name exactly, but doesn’t say whether it refuses other names.",
        ),
        "pattern": _rule(
            "warn", "Lowercase documented",
            "Cline documents lowercase kebab-case names, but doesn’t say whether it refuses other names.",
        ),
        "length": _rule(
            "warn", "Standard asks for 64 or fewer",
            "The skill standard asks for matching names; Cline doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "missing_name": _rule(
            "warn", "Header incomplete",
            "Cline documents name as a required field, but doesn’t say whether a skill without one is skipped.",
        ),
        "missing_description": _rule(
            "warn", "Header incomplete",
            "Cline documents description as a required field, but doesn’t say whether a skill without one is skipped.",
        ),
    },
    "kiro": {
        "source": "https://kiro.dev/docs/skills/",
        "mismatch": _rule(
            "fail", "Skill not found",
            "Kiro requires the name to match the folder and says a skill with invalid frontmatter is not found.",
        ),
        "pattern": _rule(
            "fail", "Skill not found",
            "Kiro requires lowercase letters, numbers and hyphens only for names and says a skill with invalid frontmatter is not found.",
        ),
        "length": _rule(
            "fail", "Skill not found",
            "Kiro limits names to 64 characters and says a skill with invalid frontmatter is not found.",
        ),
        "missing_name": _rule(
            "fail", "Skill not found",
            "Kiro documents name as required and says a skill with invalid frontmatter is not found.",
        ),
        "missing_description": _rule(
            "fail", "Skill not found",
            "Kiro documents description as required and says a skill with invalid frontmatter is not found.",
        ),
    },
    "amp": {
        "source": "https://ampcode.com/docs/customize/skills",
        "mismatch": _rule(
            "warn", "Name must match folder",
            "Amp documents that the folder name and the name in SKILL.md must match, but doesn’t say whether it refuses other names.",
        ),
        "pattern": _rule(
            "warn", "Standard asks for lowercase names",
            "The skill standard asks for matching names; Amp doesn’t document what it does otherwise. The standard also asks for lowercase names.",
        ),
        "length": _rule(
            "warn", "Standard asks for 64 or fewer",
            "The skill standard asks for matching names; Amp doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "missing_name": _rule(
            "warn", "Header incomplete",
            "The skill standard asks for a name; Amp doesn’t document what it does without one.",
        ),
        "missing_description": _rule(
            "warn", "Header incomplete",
            "The skill standard asks for a description; Amp doesn’t document what it does without one.",
        ),
    },
    "roo": {
        "source": "https://roocodeinc.github.io/Roo-Code/features/skills/",
        "mismatch": _rule(
            "fail", "Skill may not load",
            "Roo Code says a skill whose name does not match its folder isn’t loading.",
        ),
        "pattern": _rule(
            "fail", "Skill may not load",
            "Roo Code says names must be 1–64 lowercase letters, numbers and single hyphens, and a skill that breaks the rule isn’t loading.",
        ),
        "length": _rule(
            "fail", "Skill may not load",
            "Roo Code says names must be 1–64 characters, and a skill that breaks the rule isn’t loading.",
        ),
        "missing_name": _rule(
            "fail", "Skill may not load",
            "Roo Code says both name and description are required, and a skill with missing required fields isn’t loading.",
        ),
        "missing_description": _rule(
            "fail", "Skill may not load",
            "Roo Code says both name and description are required, and a skill with missing required fields isn’t loading.",
        ),
    },
    "zed": {
        "source": "https://zed.dev/docs/ai/skills",
        "mismatch": _rule(
            "warn", "Name should match folder",
            "Zed says the name should match the folder name by convention, but doesn’t say what it does otherwise.",
        ),
        "pattern": _rule(
            "fail", "Skill won’t load",
            "Zed says skills with invalid names fail to load and show an error.",
        ),
        "length": _rule(
            "fail", "Skill won’t load",
            "Zed says skills with names longer than 64 characters fail to load and show an error.",
        ),
        "missing_name": _rule(
            "fail", "Skill won’t load",
            "Zed lists name as required and says skills with invalid names fail to load.",
        ),
        "missing_description": _rule(
            "warn", "Header incomplete",
            "Zed lists description as required, but doesn’t say whether a skill without one is skipped.",
        ),
    },
    "copilot": {
        "source": "https://docs.github.com/en/copilot/concepts/customizations/agent-skills",
        "mismatch": _rule(
            "warn", "Standard asks for matching names",
            "The skill standard asks for matching names; Copilot doesn’t document what it does otherwise.",
        ),
        "pattern": _rule(
            "warn", "Standard asks for matching names",
            "The skill standard asks for matching names; Copilot doesn’t document what it does otherwise. The standard also asks for lowercase names.",
        ),
        "length": _rule(
            "warn", "Standard asks for matching names",
            "The skill standard asks for matching names; Copilot doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "missing_name": _rule(
            "warn", "Header incomplete",
            "The skill standard asks for a name; Copilot doesn’t document what it does without one.",
        ),
        "missing_description": _rule(
            "warn", "Header incomplete",
            "The skill standard asks for a description; Copilot doesn’t document what it does without one.",
        ),
    },
    "devin": {
        "source": "https://docs.devin.ai/desktop/devin-local/customizations",
        "mismatch": _rule(
            "info", "Name is the identifier",
            "Devin uses the name line as the skill’s identifier when set.",
        ),
        "pattern": _rule(
            "warn", "Lowercase documented",
            "Devin documents lowercase letters, numbers and hyphens for names, but doesn’t say whether it refuses other names.",
        ),
        "length": _rule(
            "warn", "Standard asks for matching names",
            "The skill standard asks for matching names; Devin doesn’t document what it does otherwise. The standard also limits names to 64 characters.",
        ),
        "missing_name": _rule(
            "warn", "Header incomplete",
            "Devin documents a name as part of the skill’s frontmatter, but doesn’t say whether a skill without one is skipped.",
        ),
        "missing_description": _rule(
            "warn", "Header incomplete",
            "Devin documents a description as part of the skill’s frontmatter, but doesn’t say whether a skill without one is skipped.",
        ),
    },
}


def _sentence(text: object) -> str:
    value = str(text or "").strip()
    if not value:
        return value
    if value[-1] not in ".!?":
        value += "."
    return value


def _evidence(path=None, line=None, source_url=None) -> dict | None:
    if path is None and line is None and source_url is None:
        return None
    return {
        "path": str(path) if path is not None else None,
        "line": line,
        "source_url": source_url,
        "place": None,
    }


def _public_place(path, project) -> str | None:
    """Home- or project-relative place already public to the page, else None.

    Uses the lexical entry path (not its resolved link target) so a symlinked
    skill is named by the entry the agent sees.
    """
    if not path:
        return None
    try:
        target = Path(os.path.abspath(os.fspath(path)))
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    if project is not None:
        try:
            base = Path(os.path.abspath(os.fspath(project)))
            if target.is_relative_to(base):
                relative = target.relative_to(base)
                return relative.as_posix() if str(relative) != "." else "."
        except (OSError, RuntimeError, TypeError, ValueError):
            pass
    try:
        home = Path(os.path.abspath(os.fspath(paths.home_dir())))
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    from . import scopes

    try:
        known = scopes.builtin_agent_scopes()
    except (OSError, RuntimeError, ValueError):
        return None
    for scope in known:
        if scope.id == "global" or scope.kind != "agent":
            continue
        try:
            base = Path(os.path.abspath(os.fspath(scope.base)))
            if not target.is_relative_to(base):
                continue
            relative = target.relative_to(base)
            base_relative = base.relative_to(home)
        except (OSError, RuntimeError, TypeError, ValueError):
            continue
        return "~/" + (base_relative / relative).as_posix()
    return None


def _add_places(checks: list[dict], project) -> None:
    for check in checks:
        evidence = check.get("evidence")
        if isinstance(evidence, dict):
            evidence["place"] = _public_place(evidence.get("path"), project)


def _join_sentences(parts: list[str]) -> str:
    return " ".join(_sentence(part) for part in parts if str(part or "").strip())


def _check(check_id: str, state: str, word: str, text: str,
           fix: str | None = None, evidence: dict | None = None) -> dict:
    return {
        "id": check_id,
        "state": state,
        "word": word,
        "text": _sentence(text),
        "fix": _sentence(fix) if fix else None,
        "evidence": evidence,
    }


def _label(consumer: str, spec: dict) -> str:
    return str(spec.get("label") or key_support.label(consumer) or consumer)


def _prose_place(path, project) -> str:
    return _public_place(path, project) or "its own skill folder"


def _root_place(item: dict, project) -> str:
    root = item.get("root")
    if root:
        return _prose_place(root, project)
    path = item.get("path")
    return _prose_place(Path(str(path)).parent if path else None, project)


def _key_line(text: str | None, key: str) -> int | None:
    if not text or not key:
        return None
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or not lines[0].strip().startswith("---"):
        return None
    for index, line in enumerate(lines[1:], start=2):
        if line[:1].isspace() or not line:
            continue
        stripped = line.strip()
        if stripped.startswith("---"):
            break
        if stripped.startswith(key + ":"):
            return index
    return None


def _issue_line(message: str, text: str | None = None, key: str | None = None) -> int | None:
    match = _LINE_RE.search(message or "")
    if match:
        return int(match.group(1))
    if "byte-order mark" in (message or ""):
        return 1
    if key:
        return _key_line(text, key)
    return None


def _add_copy(ordered: list[dict], seen: set[str], item) -> None:
    if not isinstance(item, dict):
        return
    path = item.get("path")
    if not path or str(path) in seen:
        return
    seen.add(str(path))
    ordered.append(item)


def _tier_items(report: dict, skill: str, key: str) -> list[dict]:
    return [
        item for tier in report.get("tiers") or []
        for item in tier.get(key) or []
        if item.get("name") == skill
    ]


def _ordered_copies(report: dict, skill: str, facade_instances=None) -> list[dict]:
    entry = (report.get("skills") or {}).get(skill) or {}
    ordered: list[dict] = []
    seen: set[str] = set()
    lead = [entry.get("winner"), *(entry.get("candidates") or []), *(entry.get("also_loads") or [])]
    for item in lead:
        _add_copy(ordered, seen, item)
    for key in ("instances", "skipped"):
        for item in _tier_items(report, skill, key):
            _add_copy(ordered, seen, item)
    for item in facade_instances or []:
        if isinstance(item, dict) and item.get("name") == skill:
            _add_copy(ordered, seen, item)
    return ordered


def _skipped_copies(report: dict, skill: str) -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    for item in _tier_items(report, skill, "skipped"):
        path = str(item.get("path") or "")
        if not path or path in seen:
            continue
        seen.add(path)
        found.append(item)
    return found


def _read_copy(copy: dict | None) -> dict | None:
    if not copy or not copy.get("path"):
        return None
    folder = Path(str(copy["path"]))
    if copy.get("state") == "linked":
        return {"status": "linked", "folder": folder, "document": None}
    try:
        document = documents.document_path(folder)
    except OSError:
        return {"status": "unreadable", "folder": folder, "document": None}
    if document is None:
        return {"status": "missing", "folder": folder, "document": None}
    try:
        text, decode_error = documents.read_skill_text(document)
    except OSError:
        return {"status": "unreadable", "folder": folder, "document": document}
    if decode_error:
        return {"status": "undecodable", "folder": folder, "document": document}
    try:
        directory_name = folder.name
    except (OSError, RuntimeError, ValueError):
        directory_name = str(folder)
    result = validator.validate_text(text, name=None, skill_dir=None)
    frontmatter_name = result.data.get("name")
    if isinstance(frontmatter_name, str) and frontmatter_name and frontmatter_name != directory_name:
        result.add(
            "error",
            f"frontmatter name {frontmatter_name!r} does not match directory name "
            f"{directory_name!r}",
            "name",
        )
    return {
        "status": "ok",
        "folder": folder,
        "document": document,
        "text": text,
        "directory_name": directory_name,
        "validation": result,
    }


def _copy_path(doc: dict | None, copy: dict | None):
    if doc is not None:
        return doc.get("document") or doc.get("folder")
    if copy is not None:
        return copy.get("path")
    return None


def _facade_copies(facade_instances, skill: str) -> list[dict]:
    return [
        item for item in facade_instances or []
        if isinstance(item, dict) and item.get("name") == skill
    ]


def _winner_compat(facade: list[dict], source) -> dict:
    return _check(
        "winner", "info", "Compatibility copy",
        "This copy is in Codex’s older folder ~/.codex/skills; Codex still reads this older folder, "
        "but documents ~/.agents/skills instead",
        None, _evidence(facade[0].get("path"), None, source),
    )


def _winner_missing(skill: str, label: str, source, facade: list[dict]) -> dict:
    if facade:
        return _winner_compat(facade, source)
    return _check(
        "winner", "fail", "No copy found",
        f"Sneck found no copy of {skill} in the folders {label} reads",
        f"Open the skill page to add a copy to {label}’s folder",
        _evidence(None, None, source),
    )


def _refuses_missing_fields(consumer: str, gaps: list[str]) -> bool:
    rules = AGENT_RULES.get(consumer) or {}
    return any((rules.get(f"missing_{gap}") or {}).get("state") == "fail" for gap in gaps)


def _incomplete_rival(consumer: str, skill: str, winner: dict, report: dict) -> dict | None:
    """A copy ranked level with or above the winner that the agent may still load."""
    for tier in report.get("tiers") or []:
        for copy in tier.get("skipped") or []:
            if copy.get("name") != skill or copy.get("state") != "invalid":
                continue
            parsed = _missing_header_fields(copy)
            if parsed is not None and not _refuses_missing_fields(consumer, parsed[1]):
                return copy
        if tier.get("id") == winner.get("tier"):
            return None
    return None


def _winner_ranked(consumer: str, skill: str, entry: dict, label: str, report: dict,
                   project, source) -> dict:
    winner = entry.get("winner") or {}
    rival = _incomplete_rival(consumer, skill, winner, report)
    if rival is not None:
        return _check(
            "winner", "unknown", "Unknown",
            f"The copy in {_root_place(rival, project)} has an incomplete header. {label} may still "
            f"load it before the copy in {_root_place(winner, project)}, so Sneck can’t tell which "
            "copy comes first",
            "Open the skill page to complete or remove that copy",
            _evidence(rival.get("path"), None, source))
    return _winner_resolved(winner, label, report, project, source)


def _winner_resolved(winner: dict, label: str, report: dict, project, source) -> dict:
    text = f"The copy in {_root_place(winner, project)} comes first for {label}"
    if any("provisional" in str(warning) for warning in report.get("warnings") or []):
        text += ". A higher folder Sneck can’t read could still hold another copy"
    return _check("winner", "ok", "One copy wins", text, None,
                  _evidence(winner.get("path"), None, source))


def _winner_both_load(entry: dict, label: str, project, source) -> dict:
    loads = entry.get("also_loads") or entry.get("candidates") or []
    place = _root_place(loads[0], project) if loads else "its own skill folder"
    return _check(
        "winner", "info", "Nested copy loads",
        f"{label} loads the nested copy in {place} through its documented both-load rule, "
        "so no single folder wins",
        None, _evidence(loads[0].get("path") if loads else None, None, source),
    )


def _winner_ambiguous(entry: dict, label: str, source) -> dict:
    reason = str(entry.get("reason") or "")
    if "terminal" in reason or "the app does not read" in reason:
        text = f"{label}’s terminal and app read different folders, so Sneck can’t say which copy wins"
    else:
        text = f"More than one folder can supply this skill and {label} doesn’t document which one wins"
    return _check("winner", "warn", "No single winner", text,
                  "Open the skill page to compare copies", _evidence(None, None, source))


def _winner_undocumented(entry: dict, label: str, source) -> dict | None:
    candidates = entry.get("candidates") or []
    if len(candidates) > 1:
        return _check(
            "winner", "unknown", "Unknown",
            f"Unknown: {label} doesn’t document which copy it picks when copies share a name",
            None, _evidence(None, None, source),
        )
    if len(candidates) == 1:
        return _check(
            "winner", "ok", "Only copy",
            f"{label} has one copy in the folders Sneck read, so there is no copy to choose between",
            None, _evidence(candidates[0].get("path"), None, source),
        )
    return None


def _winner_no_merge(entry: dict, label: str, source) -> dict | None:
    candidates = entry.get("candidates") or []
    if len(candidates) > 1:
        return _check(
            "winner", "info", "Both copies can appear",
            f"{label} doesn’t merge copies with the same name; both can appear in its skill list",
            None, _evidence(None, None, source),
        )
    if len(candidates) == 1:
        return _check(
            "winner", "ok", "Only copy",
            f"{label} has one copy in the folders Sneck read",
            None, _evidence(candidates[0].get("path"), None, source),
        )
    return None


def _missing_header_fields(copy: dict) -> tuple[dict, list[str]] | None:
    doc = _read_copy(copy)
    if doc is None or doc.get("status") != "ok":
        return None
    result = doc["validation"]
    if not result.frontmatter_ok:
        return None
    gaps = [key for key in ("name", "description")
            if not _header_text_field(result.data, key)]
    if not gaps:
        return None
    return doc, gaps


def _missing_phrase(gaps: list[str]) -> str:
    if gaps == ["description"]:
        return "no description"
    if gaps == ["name"]:
        return "no name"
    return "no name or description"


def _missing_without_a(gaps: list[str]) -> str:
    if gaps == ["description"]:
        return "a description"
    if gaps == ["name"]:
        return "a name"
    return "a name or description"


def _missing_description_winner(consumer: str, label: str, skipped: list[dict], project,
                                source) -> dict | None:
    first = skipped[0]
    if first.get("state") != "invalid":
        return None
    parsed = _missing_header_fields(first)
    if parsed is None:
        return None
    _doc, gaps = parsed
    place = _root_place(first, project)
    path = first.get("path")
    if consumer == "gemini":
        phrase = _missing_without_a(gaps)
        return _check(
            "winner", "fail", "No loadable copy",
            f"The copy in {place} can’t be loaded because Gemini CLI skips a skill without {phrase}",
            "Open the skill page to add the missing lines", _evidence(path, None, source),
        )
    if _refuses_missing_fields(consumer, gaps):
        return _check(
            "winner", "fail", "No loadable copy",
            f"The copy in {place} can’t be loaded because its header has {_missing_phrase(gaps)}",
            "Open the skill page to repair the copy", _evidence(path, None, source),
        )
    prefix = f"The copy in {place} has {_missing_phrase(gaps)}."
    if len(skipped) > 1:
        text = prefix + f" {label} may still load it, so Sneck can’t tell which copy comes first"
        return _check("winner", "unknown", "Unknown", text, None, _evidence(path, None, source))
    text = prefix + f" {label} may still load it"
    return _check("winner", "info", "Only copy", text, None, _evidence(path, None, source))


def _skipped_winner(consumer: str, label: str, skipped: list[dict], project, source) -> dict:
    if skipped:
        missing = _missing_description_winner(consumer, label, skipped, project, source)
        if missing is not None:
            return missing
    return _skipped_winner_plain(skipped, project, source)


def _skipped_winner_plain(skipped: list[dict], project, source) -> dict:
    first = skipped[0]
    state = first.get("state")
    if state == "disabled":
        why = "it is switched off"
    elif state == "linked":
        why = "it is a link Sneck did not follow"
    else:
        why = "its header can’t be read"
    place = _root_place(first, project)
    return _check(
        "winner", "fail", "No loadable copy",
        f"The copy in {place} can’t be loaded because {why}",
        "Open the skill page to repair or turn on the copy",
        _evidence(first.get("path"), None, source),
    )


def _winner_no_instances(consumer: str, label: str, report: dict, skill: str, project,
                         source, facade: list[dict]) -> dict:
    if facade:
        return _winner_compat(facade, source)
    skipped = _skipped_copies(report, skill)
    if skipped:
        return _skipped_winner(consumer, label, skipped, project, source)
    return _check(
        "winner", "fail", "No copy found",
        f"Sneck found no copy of {skill} in the folders {label} reads",
        f"Open the skill page to add a copy to {label}’s folder",
        _evidence(None, None, source),
    )


def _winner_fallback(entry: dict, label: str, source) -> dict:
    candidates = entry.get("candidates") or []
    if len(candidates) == 1:
        return _check(
            "winner", "ok", "Only copy",
            f"{label} has one copy in the folders Sneck read",
            None, _evidence(candidates[0].get("path"), None, source),
        )
    return _check("winner", "unknown", "Unknown",
                  f"Sneck can’t tell which copy {label} would use",
                  None, _evidence(None, None, source))


def _winner_incomplete(report: dict, source) -> dict:
    reason = next(
        (str(warning) for warning in report.get("warnings") or []
         if any(part in str(warning) for part in (
             "truncated", "incomplete", "could not be opened", "walk", "links outside",
             "standalone"))),
        "the scan was incomplete",
    )
    return _check(
        "winner", "unknown", "Unknown",
        f"Sneck’s scan was incomplete ({reason}), so it can’t tell whether a copy exists "
        "or which one wins",
        None, _evidence(None, None, source),
    )


def _winner_for(consumer: str, spec: dict, report: dict, skill: str, project,
                facade_instances=None, scan_complete: bool = True) -> dict:
    if not scan_complete:
        return _winner_incomplete(report, spec.get("source"))
    return _winner_check(consumer, spec, report, skill, project, facade_instances)


def _winner_check(consumer: str, spec: dict, report: dict, skill: str, project,
                  facade_instances=None) -> dict:
    label = _label(consumer, spec)
    source = spec.get("source")
    entry = (report.get("skills") or {}).get(skill)
    facade = _facade_copies(facade_instances, skill)
    if entry is None:
        return _winner_missing(skill, label, source, facade)
    resolution = entry.get("resolution")
    if resolution == "resolved":
        return _winner_ranked(consumer, skill, entry, label, report, project, source)
    if resolution == "both-load-only":
        return _winner_both_load(entry, label, project, source)
    if resolution == "ambiguous":
        return _winner_ambiguous(entry, label, source)
    if resolution == "undocumented-precedence":
        return _winner_undocumented(entry, label, source) or _winner_fallback(entry, label, source)
    if resolution == "no-merge":
        return _winner_no_merge(entry, label, source) or _winner_fallback(entry, label, source)
    if resolution == "no-instances":
        return _winner_no_instances(consumer, label, report, skill, project, source, facade)
    return _winner_fallback(entry, label, source)


def _name_rule(consumer: str) -> bool:
    return consumer in AGENT_RULES


def _claude_refused_name(value: str) -> bool:
    if any(unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cn", "Cs") for ch in value):
        return True
    if "<" in value or ">" in value:
        return True
    if value != value.strip() or "  " in value:
        return True
    return any(ch.isspace() and ch != " " for ch in value)


def _bad_pattern(value: str) -> bool:
    if not names.NAME_RE.fullmatch(value):
        return True
    if len(value) > names.MAX_NAME:
        return False
    try:
        names.validate_skill_name(value)
    except ValueError:
        return True
    return False


def _name_problem_data(doc: dict, frontmatter_name: str, consumer: str) -> dict:
    folder_name = doc["directory_name"]
    kinds: list[str] = []
    sentences: list[str] = []
    lines: list[int | None] = []
    if frontmatter_name != folder_name:
        kinds.append("mismatch")
        sentences.append(
            f"The folder is named “{bounded_text(folder_name, 128)}” but the name line is "
            f"“{bounded_text(frontmatter_name, 128)}”"
        )
        lines.append(_key_line(doc["text"], "name"))
    for label, value in (("folder name", folder_name), ("name line", frontmatter_name)):
        if _bad_pattern(value):
            kinds.append("pattern")
            sentences.append(
                f"The {label} “{bounded_text(value, 128)}” isn’t lowercase letters, digits and single hyphens"
            )
            lines.append(_key_line(doc["text"], "name") if label == "name line" else None)
        if len(value) > names.MAX_NAME:
            kinds.append("length")
            sentences.append(
                f"The {label} is {len(value)} characters long; the limit is 64"
            )
            lines.append(_key_line(doc["text"], "name") if label == "name line" else None)
        if consumer == "claude-code" and _claude_refused_name(value):
            kinds.append("refused")
            sentences.append(f"The {label} contains characters Claude Code refuses")
            lines.append(_key_line(doc["text"], "name") if label == "name line" else None)
    return {"kinds": list(dict.fromkeys(kinds)), "sentences": sentences, "lines": lines}


def _name_fixes(kinds: list[str]) -> str | None:
    fixes: list[str] = []
    if "mismatch" in kinds:
        fixes.append("Give the folder and the name line the same name")
    if "pattern" in kinds:
        fixes.append("Use lowercase letters, digits and single hyphens in the name")
    if "length" in kinds:
        fixes.append("Shorten the name to 64 characters or fewer")
    if "refused" in kinds:
        fixes.append("Remove the characters Claude Code refuses from the name")
    return _join_sentences(fixes) or None


def _name_check(consumer: str, copy: dict | None, doc: dict | None, label: str) -> dict | None:
    entry = AGENT_RULES.get(consumer)
    if entry is None:
        return None
    source = entry["source"]
    if copy is None:
        return _check("name", "unknown", "Unknown",
                      f"Sneck found no copy of this skill to read for {label}",
                      None, _evidence(None, None, source))
    if doc is None or doc.get("status") != "ok" or not doc["validation"].frontmatter_ok:
        return _check("name", "unknown", "Unknown",
                      "The header can’t be read, so the name can’t be checked",
                      None, _evidence(_copy_path(doc, copy), None, source))
    result = doc["validation"]
    frontmatter_name = result.data.get("name")
    if not isinstance(frontmatter_name, str) or not frontmatter_name.strip():
        return None
    problems = _name_problem_data(doc, frontmatter_name, consumer)
    kinds = problems["kinds"]
    if not kinds:
        return _check("name", "ok", "Name fine",
                      "The folder and name line match the skill name rule",
                      None, _evidence(doc["document"], _key_line(doc["text"], "name"), source))
    rules = [entry[kind] for kind in kinds if kind in entry]
    worst = max(rules, key=lambda rule: _STATE_RANK.get(rule["state"], 0))
    texts = list(problems["sentences"])
    for rule in rules:
        if rule["text"] not in texts:
            texts.append(rule["text"])
    line = next((item for item in problems["lines"] if item is not None), None)
    return _check(
        "name", worst["state"], worst["word"], _join_sentences(texts),
        _name_fixes(kinds),
        _evidence(doc["document"], line, source),
    )


def _header_finding(level: str, word: str, text: str, fix: str | None, line, source: str | None = None) -> dict:
    return {"level": level, "word": word, "text": text, "fix": fix, "line": line, "source": source}


def _no_document_check(copy: dict, source) -> dict:
    path = copy.get("path")
    evidence = _evidence(path, None, source)
    if path and documents.holds_special_document(Path(str(path))):
        return _check("header", "fail", "Can’t open file",
                      "The skill file is a pipe or another special file, so it can’t be read",
                      "Replace it with an ordinary SKILL.md file", evidence)
    return _check("header", "fail", "No skill file",
                  "This folder has no SKILL.md file", "Add a SKILL.md file to the folder", evidence)


def _header_doc_check(copy: dict | None, doc: dict | None, label: str, source) -> dict | None:
    if copy is None:
        return _check("header", "unknown", "Unknown",
                      f"Sneck found no copy of this skill to read for {label}",
                      None, _evidence(None, None, source))
    if doc is None or doc.get("status") == "missing":
        return _no_document_check(copy, source)
    if doc.get("status") == "linked":
        return _check("header", "unknown", "Unknown",
                      "This copy is a link outside the folders Sneck reads, so its header was not read",
                      "Copy the real folder into the agent’s folder instead of linking it",
                      _evidence(copy.get("path"), None, source))
    if doc.get("status") == "undecodable":
        return _check("header", "fail", "Not readable text",
                      "The file is not saved as UTF-8 text, so agents can’t read it",
                      "Open it in a text editor and save it as UTF-8",
                      _evidence(doc.get("document") or copy.get("path"), None, source))
    if doc.get("status") == "unreadable":
        return _check("header", "fail", "Can’t open file",
                      "The file could not be opened; check its permissions",
                      "Check the file permissions so Sneck and the agent can read it",
                      _evidence(doc.get("document") or copy.get("path"), None, source))
    return None


def _header_malformed_finding(message: str, text: str) -> dict:
    detail = message.split(":", 1)[1].strip() if ":" in message else message
    line = _issue_line(message, text)
    duplicate = _DUPLICATE_RE.search(detail)
    detail = detail.replace("'", "’")
    if duplicate:
        key = duplicate.group(1)
        return _header_finding(
            "fail", "Broken header",
            f"The top of the file has a duplicate frontmatter key “{key}”" + (f" (line {line})" if line else ""),
            "Remove the duplicate line and keep one value", line,
        )
    return _header_finding(
        "fail", "Broken header",
        f"The top of the file can’t be read as frontmatter ({detail})",
        "Repair the top of the file: start with ---, add name: and description: lines, then ---",
        line,
    )


def _header_text_field(data: dict, key: str) -> str:
    value = data.get(key)
    return value.strip() if isinstance(value, str) else ""


def _header_missing_rule(consumer: str, gap: str, label: str) -> dict:
    entry = AGENT_RULES.get(consumer) or {}
    key = "missing_name" if gap == "name" else "missing_description"
    rule = entry.get(key)
    if rule is not None:
        return dict(rule)
    return _rule(
        "warn", "Header incomplete",
        f"The skill standard asks for a {gap}; {label} doesn’t document what it does otherwise.",
    )


def _header_missing_findings(consumer: str, result, text: str, label: str) -> list[dict]:
    gaps = [key for key in ("name", "description") if not _header_text_field(result.data, key)]
    if not gaps:
        return []
    empty_warning = next(
        (issue for issue in result.issues if "frontmatter block is present but empty" in issue.message),
        None,
    )
    findings: list[dict] = []
    for index, gap in enumerate(gaps):
        rule = _header_missing_rule(consumer, gap, label)
        if index == 0 and empty_warning is not None:
            missing = "name or description" if len(gaps) == 2 else gap
            prefix = f"The top of the file has an empty frontmatter block, so there is no {missing}."
        else:
            prefix = f"The top of the file has no {gap}."
        fix = rule.get("fix")
        if not fix and rule["state"] in ("warn", "fail"):
            fix = f"Add a {gap}: line to the top of the file"
        source = rule.get(
            "source", (AGENT_RULES.get(consumer) or {}).get("source") or SPEC_SOURCE)
        findings.append(_header_finding(
            rule["state"], rule["word"], f"{prefix} {rule['text']}", fix, None,
            source=source,
        ))
    return findings


def _header_warning_findings(consumer: str, issues, text: str) -> list[dict]:
    findings: list[dict] = []
    if "byte-order mark" in " ".join(issue.message for issue in issues):
        if consumer == "codex":
            findings.append(_header_finding(
                "fail", "Byte-order mark",
                "The file starts with a byte-order mark before the opening ---; Codex reports "
                "“missing YAML frontmatter” and skips the skill",
                "Save the file without the byte-order mark", 1,
            ))
        else:
            findings.append(_header_finding(
                "warn", "Byte-order mark",
                "The file starts with a byte-order mark before the opening ---; some agents "
                "skip such files",
                "Save the file without the byte-order mark", 1,
            ))
    unquoted = next((issue for issue in issues if "unquoted ': '" in issue.message), None)
    if unquoted is not None:
        findings.append(_header_finding(
            "warn", "Unquoted colon",
            "A frontmatter value contains an unquoted “: ”; strict YAML parsers used by "
            "agents reject this",
            "Put quotes around that value", _key_line(text, unquoted.key),
        ))
    return findings


def _header_findings(consumer: str, result, text: str, label: str) -> list[dict]:
    findings: list[dict] = []
    if not result.frontmatter_ok:
        malformed = next((issue for issue in result.issues if issue.message.startswith("frontmatter is malformed")), None)
        findings.append(_header_malformed_finding(malformed.message if malformed else "frontmatter is malformed", text))
    else:
        findings.extend(_header_missing_findings(consumer, result, text, label))
    findings.extend(_header_warning_findings(consumer, result.issues, text))
    return findings


def _header_result(findings: list[dict], doc: dict, source) -> dict:
    ranked = sorted(findings, key=lambda item: -_STATE_RANK.get(item["level"], 0))
    state = ranked[0]["level"]
    line = next((item["line"] for item in ranked if item.get("line") is not None), None)
    fixes = list(dict.fromkeys(item["fix"] for item in ranked if item.get("fix")))
    return _check(
        "header", state, ranked[0]["word"],
        _join_sentences([item["text"] for item in ranked]),
        _join_sentences(fixes) or None,
        _evidence(doc["document"], line, ranked[0].get("source") or source),
    )


def _header_check(consumer: str, copy: dict | None, doc: dict | None, label: str) -> dict | None:
    source = SPEC_SOURCE
    early = _header_doc_check(copy, doc, label, source)
    if early is not None or doc is None:
        return early
    result = doc["validation"]
    findings = _header_findings(consumer, result, doc["text"], label)
    if findings:
        return _header_result(findings, doc, source)
    return _check("header", "ok", "Header fine",
                  "The top of the file has a name and a description and reads cleanly",
                  None, _evidence(doc["document"], _key_line(doc["text"], "name"), source))


def _format_patterns(value: object) -> str:
    if isinstance(value, str):
        patterns = value.strip()
    elif isinstance(value, list):
        patterns = ", ".join(str(item).strip() for item in value if item is not None and str(item).strip())
    elif value is None:
        patterns = ""
    else:
        patterns = str(value).strip()
    return bounded_text(patterns, 200)


def _documented_path_key(consumer: str, data: dict) -> str | None:
    if "paths" in data and key_support.documents(consumer, "paths"):
        return "paths"
    if "globs" in data and key_support.documents(consumer, "globs"):
        return "globs"
    return None


def _paths_condition_check(doc: dict, data: dict, key: str, source) -> dict:
    patterns = _format_patterns(data.get(key))
    line = _key_line(doc["text"], key)
    if not patterns:
        return _check("paths", "info", "Empty paths rule",
                      "The paths rule lists no file patterns",
                      "Add file patterns such as src/** or remove the key",
                      _evidence(doc["document"], line, source))
    text = f"Only offered when you work on files matching: {patterns}"
    if key == "globs":
        text += " (from the legacy globs key)"
    return _check("paths", "info", "Only some files", text, None,
                  _evidence(doc["document"], line, source))


def _paths_check(consumer: str, copy: dict | None, doc: dict | None, label: str) -> dict | None:
    if consumer not in key_support.DOCUMENTED_KEYS:
        return None
    if copy is None or doc is None or doc.get("status") != "ok":
        return None
    result = doc["validation"]
    if not result.frontmatter_ok:
        return None
    data = result.data
    if not ("paths" in data or "globs" in data):
        return None
    source = key_support.source(consumer) or SPEC_SOURCE
    documented = _documented_path_key(consumer, data)
    if documented:
        return _paths_condition_check(doc, data, documented, source)
    key_name = "paths" if "paths" in data else "globs"
    return _check(
        "paths", "info", "No documented effect",
        f"{label} does not document {key_name}, so this rule has no documented effect in {label}",
        None, _evidence(doc["document"], _key_line(doc["text"], key_name), source),
    )


def _partial_cap_issue(default: int, combined: int, source) -> tuple:
    text = (
        f"Claude Code’s description cap could not be read, so Sneck used the default cap "
        f"of {default} characters; the real cap may differ"
    )
    if combined > default:
        text += (
            f". At that default, Claude Code would shorten this description from "
            f"{combined} to {default} characters"
        )
    return (
        "unknown", "Unknown", text,
        f"Shorten the description and when_to_use to {default} characters or fewer, or "
        "check the Claude Code settings that could not be read",
        source,
    )


def _codex_cap_issue(description: str) -> tuple | None:
    if len(description) <= CODEX_DESCRIPTION_CAP:
        return None
    return (
        "warn", "Description over cap",
        f"Codex cuts this description at {CODEX_DESCRIPTION_CAP} characters "
        f"(from {len(description)} to {CODEX_DESCRIPTION_CAP - 3} shown)",
        f"Shorten the description to {CODEX_DESCRIPTION_CAP} characters or fewer",
        key_support.source("codex") or SPEC_SOURCE,
    )


def _description_cap_issue(consumer: str, data: dict, description: str, project) -> tuple | None:
    if consumer == "claude-code":
        default = native_state.DEFAULT_LISTING_MAX_DESC_CHARS
        try:
            observation = native_state.observe_claude_listing(project=project)
            partial = bool(observation.get("partial"))
            cap = observation.get("max_desc_chars") or default
        except (OSError, RuntimeError, ValueError):
            partial = True
            cap = default
        when = data.get("when_to_use")
        combined = len(description) + (len(when) if isinstance(when, str) else 0)
        source = key_support.source(consumer) or SPEC_SOURCE
        if partial:
            return _partial_cap_issue(default, combined, source)
        if combined > cap:
            return (
                "warn", "Description over cap",
                f"Claude Code shortens this description from {combined} to {cap} characters",
                f"Shorten the description and when_to_use to {cap} characters or fewer",
                source,
            )
        return None
    if consumer == "codex" and description:
        return _codex_cap_issue(description)
    return None


def _description_issues(consumer: str, data: dict, description: str, project) -> list[tuple]:
    issues: list[tuple] = []
    if len(description) < THIN_DESCRIPTION_CHARS:
        issues.append((
            "warn", "Description short",
            f"The description is only {len(description)} characters long; agents may not "
            "understand when to use it",
            "Expand it to a full sentence that says what the skill does and when to use it",
            SPEC_SOURCE,
        ))
    if not validator.description_score(description)["has_use_context"]:
        issues.append((
            "warn", "No when-to-use cue",
            "The description has no cue like “Use ... when ...”, so agents may not trigger this skill",
            "Add a sentence such as “Use this when ...”",
            SPEC_SOURCE,
        ))
    cap = _description_cap_issue(consumer, data, description, project)
    if cap:
        issues.append(cap)
    return issues


def _description_check(consumer: str, copy: dict | None, doc: dict | None,
                       label: str, project) -> dict:
    if copy is None:
        return _check("description", "unknown", "Unknown",
                      f"Sneck found no copy of this skill to read for {label}",
                      None, _evidence(None, None, SPEC_SOURCE))
    if doc is None or doc.get("status") != "ok" or not doc["validation"].frontmatter_ok:
        return _check("description", "unknown", "Unknown",
                      "The description can’t be read because the header can’t be read",
                      None, _evidence(_copy_path(doc, copy), None, SPEC_SOURCE))
    data = doc["validation"].data
    description = data.get("description") if isinstance(data.get("description"), str) else ""
    document = doc["document"]
    line = _key_line(doc["text"], "description")
    if not description.strip():
        return _check(
            "description", "warn", "No description",
            "The skill has no description, so agents can’t tell when to use it",
            "Add a description that says what the skill does and when to use it",
            _evidence(document, None, SPEC_SOURCE),
        )
    issues = _description_issues(consumer, data, description, project)
    if issues:
        ranked = sorted(issues, key=lambda item: -_STATE_RANK.get(item[0], 0))
        fixes = list(dict.fromkeys(item[3] for item in issues))
        return _check(
            "description", ranked[0][0], ranked[0][1],
            _join_sentences([item[2] for item in ranked]), _join_sentences(fixes),
            _evidence(document, line, ranked[0][4]),
        )
    return _check("description", "ok", "Description fine",
                  "The description is long enough and says when to use the skill",
                  None, _evidence(document, line, SPEC_SOURCE))


def _listing_doc_parts(doc: dict | None, copy: dict | None) -> tuple[dict, str, str]:
    if doc is not None and doc.get("status") == "ok" and doc["validation"].frontmatter_ok:
        data = doc["validation"].data
        description = data.get("description") if isinstance(data.get("description"), str) else ""
        document = doc.get("document")
    else:
        data, description, document = {}, "", _copy_path(doc, copy)
    return data, description, str(document) if document else ""


def _doc_readable(doc: dict | None) -> bool:
    return doc is not None and doc.get("status") == "ok" and doc["validation"].frontmatter_ok


def _listing_unreadable(document, source) -> dict:
    return _check("listing", "unknown", "Unknown",
                  "The description can’t be read, so Sneck can’t tell how this skill fits the listing",
                  None, _evidence(document, None, source))


def _claude_hidden_check(copy: dict, data: dict, observed, document, source) -> dict | None:
    if copy.get("state") == "disabled":
        return _check("listing", "info", "Not listed",
                      "The copy is switched off, so Claude Code does not list it",
                      "Turn the skill on in Sneck to list it", _evidence(document, None, source))
    if observed == "off":
        return _check("listing", "info", "Not listed",
                      "Claude Code’s settings turn this skill off, so it does not list it",
                      "Change the skill override in Claude Code settings",
                      _evidence(document, None, source))
    if observed == "user-invocable-only":
        return _check("listing", "info", "Not listed",
                      "Claude Code’s settings hide this skill from the model’s list",
                      "Change the skill override in Claude Code settings",
                      _evidence(document, None, source))
    if data.get("disable-model-invocation") is True:
        return _check("listing", "info", "Not listed",
                      "This skill’s disable-model-invocation setting keeps it out of Claude Code’s "
                      "model listing",
                      "Remove disable-model-invocation if Claude Code should see it",
                      _evidence(document, None, source))
    if observed == "name-only":
        return _check("listing", "warn", "Listed without description",
                      "Claude Code lists this skill by name only, without its description",
                      "Change the skill override in Claude Code settings if you want the "
                      "description shown",
                      _evidence(document, None, source))
    return None


def _claude_listing_unknown(section: dict, combined: int, document, source) -> dict:
    reasons = section.get("partial_reasons") or []
    reason = reasons[0] if reasons else "some Claude Code settings or folders could not be read"
    default = native_state.DEFAULT_LISTING_MAX_DESC_CHARS
    text = f"Sneck can’t tell whether this description fits: {reason}."
    if combined > default:
        text += (
            f" With the default cap of {default} characters it would be shortened, but the "
            "settings could not be read so the cap may differ"
        )
    else:
        text += (
            f" Sneck used the default cap of {default} characters, but the settings could not "
            "be read so the cap may differ"
        )
    return _check("listing", "unknown", "Unknown", text,
                  None, _evidence(document, None, source))


def _claude_listing_result(section: dict, doc: dict | None, data: dict, description: str,
                           document, source) -> dict:
    cap = section.get("max_description_chars") or native_state.DEFAULT_LISTING_MAX_DESC_CHARS
    when = data.get("when_to_use")
    combined = len(description) + (len(when) if isinstance(when, str) else 0)
    status = section.get("status")
    if status == "unknown":
        return _claude_listing_unknown(section, combined, document, source)
    if combined > cap and description:
        return _check(
            "listing", "warn", "Description cut",
            f"Claude Code shortens this description from {combined} to {cap} characters",
            f"Shorten it to {cap} characters or fewer",
            _evidence(document, _key_line((doc or {}).get("text"), "description"), source),
        )
    if status == "over_budget_estimate" and cap:
        budget = section.get("budget") or {}
        return _check(
            "listing", "warn", "May be dropped",
            f"The Claude Code listing is over its estimated budget ({section.get('listing_chars')} "
            f"of {budget.get('budget_chars_estimate')} characters), so Claude Code may drop this "
            "skill’s description first if it is used less often",
            "Shorten other descriptions or set some skills to name-only",
            _evidence(document, None, source),
        )
    return _check(
        "listing", "ok", "Fits",
        "The observed Claude Code listing fits its estimated budget. Bundled skills are not "
        "counted, so this estimate is partial",
        None, _evidence(document, None, source),
    )


def _claude_listing_check(consumer: str, spec: dict, skill: str, project,
                          copy: dict | None, doc: dict | None) -> dict:
    from . import hygiene_claude, scopes

    source = key_support.source(consumer) or spec.get("source") or SPEC_SOURCE
    if copy is None:
        return _check("listing", "unknown", "Unknown",
                      f"Sneck found no copy of {skill} to check in the Claude Code listing",
                      None, _evidence(None, None, source))
    try:
        prepared = scopes.scan_scope("claude-code", annotate_states=False)
    except (OSError, RuntimeError, ValueError):
        prepared = []
    section, _findings = hygiene_claude.claude_listing_section(
        prepared, home=None, project_root=project, window=DEFAULT_WINDOW,
        degraded=[], scope="claude-code",
    )
    source = section.get("source") or source
    document = _copy_path(doc, copy)
    if not _doc_readable(doc):
        return _listing_unreadable(document, source)
    data, description, _document = _listing_doc_parts(doc, copy)
    try:
        state = native_state.observe_native_states(
            "claude-code", [skill], home=None, project=project).get(skill) or {}
    except (OSError, RuntimeError, ValueError):
        state = {}
    hidden = _claude_hidden_check(copy, data, state.get("observed_setting"), document, source)
    if hidden is not None:
        return hidden
    return _claude_listing_result(section, doc, data, description, document, source)


def _codex_mode_check(section: dict, description: str, document, source) -> dict | None:
    descriptions_listed = section.get("descriptions_listed")
    if descriptions_listed is False:
        return _check(
            "listing", "warn", "Description not listed",
            "Codex lists skill names only in this mode, so this skill’s description is not shown",
            "Set [features] omit_skill_descriptions = false in ~/.codex/config.toml",
            _evidence(document, None, source),
        )
    if descriptions_listed is None:
        return _check(
            "listing", "unknown", "Unknown",
            "Sneck can’t tell whether Codex lists descriptions because the feature setting could "
            "not be read",
            None, _evidence(document, None, source),
        )
    cap = (section.get("truncated_descriptions") or {}).get("cap_chars") or CODEX_DESCRIPTION_CAP
    if len(description) > cap:
        return _check(
            "listing", "warn", "Description cut",
            f"Codex cuts this description at {cap} characters (from {len(description)} to "
            f"{cap - 3} shown)",
            f"Shorten it to {cap} characters or fewer",
            _evidence(document, None, source),
        )
    return None


def _codex_status_check(section: dict, document, source) -> dict:
    status = section.get("status")
    if status == "unknown":
        budget = section.get("budget") or {}
        reason = ("the Codex listing budget could not be read"
                  if budget.get("budget_tokens") is None
                  else "some Codex settings or metadata could not be read")
        return _check("listing", "unknown", "Unknown",
                      f"Sneck can’t tell whether this description fits: {reason}",
                      None, _evidence(document, None, source))
    if status == "over_budget_estimate":
        budget = section.get("budget") or {}
        return _check(
            "listing", "warn", "May be dropped",
            f"The Codex listing is over budget ({section.get('listing_tokens_estimate')} tokens "
            f"against {budget.get('budget_tokens')}), so Codex may shorten this skill’s "
            "description or omit skills",
            "Shorten descriptions or switch off skills you don’t use",
            _evidence(document, None, source),
        )
    if status == "within_budget":
        return _check(
            "listing", "ok", "Fits",
            "The observed Codex listing fits its budget. Skills with unknown metadata are not "
            "counted",
            None, _evidence(document, None, source),
        )
    return _check("listing", "unknown", "Unknown",
                  "Sneck found no Codex listing to check for this skill",
                  None, _evidence(document, None, source))


def _codex_listing_check(consumer: str, spec: dict, skill: str, project,
                         copy: dict | None, doc: dict | None) -> dict:
    from . import hygiene_codex

    source = key_support.source(consumer) or spec.get("source") or SPEC_SOURCE
    if copy is None:
        return _check("listing", "unknown", "Unknown",
                      f"Sneck found no copy of {skill} to check in the Codex listing",
                      None, _evidence(None, None, source))
    section, _findings = hygiene_codex.codex_listing_section(
        [], home=None, window=DEFAULT_WINDOW, scope="codex", project_root=project)
    source = section.get("source") or source
    data, description, document = _listing_doc_parts(doc, copy)
    if not _doc_readable(doc):
        return _listing_unreadable(document, source)
    mode = _codex_mode_check(section, description, document, source)
    if mode is not None:
        return mode
    return _codex_status_check(section, document, source)


def _antigravity_status_check(section: dict, skill: str, document, source) -> dict:
    status = section.get("status")
    if status == "no_instances":
        return _check("listing", "unknown", "Unknown",
                      "Sneck found no Antigravity user skills to check",
                      None, _evidence(document, None, source))
    if status == "unknown":
        total = section.get("listing_tokens_estimate") or 0
        return _check(
            "listing", "unknown", "Unknown",
            f"The observed user skills cost about {total:,} tokens, under Antigravity’s "
            "20,000-token budget, but Sneck cannot see the subagents, workflows and MCP tools "
            "that share it",
            None, _evidence(document, None, source),
        )
    order = section.get("eviction_order") or []
    if skill in order:
        return _check(
            "listing", "warn", "Description dropped",
            "Antigravity’s user skills exceed its 20,000-token shared budget, and it drops the "
            "largest descriptions first, so this skill would be listed by name only",
            "Shorten the largest descriptions or remove unused user skills",
            _evidence(document, None, source),
        )
    if section.get("eviction_order_truncated"):
        return _check(
            "listing", "unknown", "Unknown",
            "Antigravity’s shared budget is over, and Sneck can’t tell whether this skill is "
            "dropped because more than 25 skills would be evicted",
            None, _evidence(document, None, source),
        )
    return _check(
        "listing", "unknown", "Unknown",
        "The observed user skills exceed Antigravity’s 20,000-token budget, but the estimate "
        "does not evict this skill; other shared items are not observed, so Sneck can’t tell "
        "whether its description stays",
        None, _evidence(document, None, source),
    )


def _antigravity_listing_check(consumer: str, spec: dict, skill: str, project,
                               copy: dict | None, doc: dict | None) -> dict:
    from . import hygiene_antigravity, scopes

    source = key_support.source(consumer) or spec.get("source") or SPEC_SOURCE
    if copy is None:
        return _check("listing", "unknown", "Unknown",
                      f"Sneck found no copy of {skill} to check in the Antigravity listing",
                      None, _evidence(None, None, source))
    document = _copy_path(doc, copy)
    if copy.get("tier") == "project":
        return _check(
            "listing", "unknown", "Unknown",
            "This copy is in a project folder; Antigravity’s listing check only counts user "
            "skills, so Sneck can’t tell whether it fits",
            None, _evidence(document, None, source),
        )
    try:
        prepared = (scopes.scan_scope("antigravity", annotate_states=False)
                    + scopes.scan_scope("agents", annotate_states=False))
    except (OSError, RuntimeError, ValueError):
        prepared = []
    section, _findings = hygiene_antigravity.antigravity_listing_section(
        prepared, home=None, scope="all")
    source = section.get("source") or source
    if not _doc_readable(doc):
        return _listing_unreadable(document, source)
    return _antigravity_status_check(section, skill, document, source)


def _listing_check(consumer: str, spec: dict, skill: str, project,
                   copy: dict | None, doc: dict | None) -> dict | None:
    if consumer == "claude-code":
        return _claude_listing_check(consumer, spec, skill, project, copy, doc)
    if consumer == "codex":
        return _codex_listing_check(consumer, spec, skill, project, copy, doc)
    if consumer == "antigravity":
        return _antigravity_listing_check(consumer, spec, skill, project, copy, doc)
    return None


def _copy_place(copy: dict | None, doc: dict | None, project) -> str | None:
    if copy is None:
        return None
    path = (doc or {}).get("document") or (doc or {}).get("folder") or copy.get("path")
    return _prose_place(path, project)


def _merge_copy_checks(entries: list[tuple[dict | None, str | None]], multi: bool = False) -> dict | None:
    present = [(check, place) for check, place in entries if check is not None]
    if not present:
        return None
    if len(present) == 1:
        check, place = present[0]
        if multi and place and check["state"] != "ok":
            check = dict(check)
            check["text"] = _join_sentences([f"In {place}: {check['text']}"])
        return check
    ranked = sorted(present, key=lambda item: -_STATE_RANK.get(item[0]["state"], 0))
    worst_state = ranked[0][0]["state"]
    if worst_state == "ok":
        return ranked[0][0]
    worst = [item for item in ranked if item[0]["state"] == worst_state]
    texts = []
    for check, place in worst:
        prefix = f"In {place}: " if place else ""
        texts.append(prefix + check["text"])
    base = dict(ranked[0][0])
    base["text"] = _join_sentences(texts)
    fixes = list(dict.fromkeys(check["fix"] for check, _ in worst if check.get("fix")))
    base["fix"] = _join_sentences(fixes) or None
    return base


def _cloud_check(consumer: str, skill: str, project, copies: list[dict]) -> dict | None:
    """Whether a Claude cloud session can load the skill; no other agent is covered yet."""
    if consumer != "claude-code":
        return None
    folders: dict[bool, list[Path]] = {True: [], False: []}
    for copy in copies:
        if copy.get("path"):
            folders[copy.get("tier") == "personal"].append(Path(str(copy["path"])))
    if not copies and skill not in cloud_reach.account_skills(project=project)["all"]:
        return None
    state, word, text, fix = cloud_reach.describe(
        skill, folders[True], folders[False], project_root=project)
    return _check("cloud", state, word, text, fix, _evidence(None, None, cloud_reach.SOURCE))


def _unread(copies: list[dict]) -> list[tuple[dict, dict | None]]:
    """Copies past the read limit; settings can still name them by path."""
    return [(copy, None) for copy in copies]


def build_checks(consumer: str, spec: dict, project, skill: str, report: dict, *,
                 include_listing: bool = True, facade_instances=None,
                 scan_complete: bool = True) -> list[dict]:
    every_copy = _ordered_copies(report, skill, facade_instances)
    copies = every_copy[:20]
    docs = [(copy, _read_copy(copy)) for copy in copies]
    label = _label(consumer, spec)
    checks: list[dict] = [
        _winner_for(consumer, spec, report, skill, project, facade_instances, scan_complete)
    ]
    checks.extend(filter(None, [setting_checks.settings_check(
        consumer, spec, project, skill, docs + _unread(every_copy[20:]))]))

    def copy_entries(run):
        if not docs:
            return [(run(None, None), None)]
        return [(run(copy, doc), _copy_place(copy, doc, project)) for copy, doc in docs]

    multi = len(docs) > 1
    for run in (
        lambda copy, doc: _name_check(consumer, copy, doc, label),
        lambda copy, doc: _header_check(consumer, copy, doc, label),
        lambda copy, doc: _paths_check(consumer, copy, doc, label),
        lambda copy, doc: _description_check(consumer, copy, doc, label, project),
    ):
        merged = _merge_copy_checks(copy_entries(run), multi)
        if merged is not None:
            checks.append(merged)
    checks.extend(filter(None, [_cloud_check(consumer, skill, project, every_copy)]))
    if include_listing:
        copy = copies[0] if copies else None
        doc = docs[0][1] if docs else None
        listing = _listing_check(consumer, spec, skill, project, copy, doc)
        if listing is not None:
            checks.append(listing)
    _add_places(checks, project)
    return checks


def text_lines(checks: list[dict]) -> list[str]:
    """Short terminal lines for ``doctor --explain ... --skill ...``."""
    lines: list[str] = []
    for check in checks:
        fix = f" Fix: {check['fix']}" if check.get("fix") else ""
        lines.append(f"  {check['id']}: {check['word']} - {check['text']}{fix}")
    return lines


def _settings_ids(consumer: str) -> list[str]:
    return ["settings"] if consumer in setting_checks.SETTINGS_CONSUMERS else []


def unknown_checks(consumer: str, spec: dict, skill: str, reason: str, *,
                   include_listing: bool = True) -> list[dict]:
    """Checks for a report that could not read the project at all."""
    sources = {"header": SPEC_SOURCE, "cloud": cloud_reach.SOURCE}
    ids = ["winner"]
    ids.extend(_settings_ids(consumer))
    if _name_rule(consumer):
        ids.append("name")
    ids.extend(["header", "description"])
    if consumer == "claude-code":
        ids.append("cloud")
    if include_listing and consumer in LISTING_CONSUMERS:
        ids.append("listing")
    text = _sentence(reason)
    return [
        _check(check_id, "unknown", "Unknown", text, None,
               _evidence(None, None, sources.get(check_id, spec.get("source"))))
        for check_id in ids
    ]


__all__ = ["CHECK_ORDER", "LISTING_CONSUMERS", "SPEC_SOURCE", "build_checks", "text_lines", "unknown_checks"]
