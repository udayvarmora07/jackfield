"""Per-skill ``settings`` check for the "Why isn’t this skill used?" page.

The rules read the structured observation from ``native_state`` rather than
the two off-name sets used by Project skills, so the check can name the level,
the settings file and what was seen.  Sneck reports only what a setting
declares; it never claims that an agent loaded or used a skill.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import paths
from .agents import config_root
from .report_text import bounded_text

SETTINGS_CONSUMERS = frozenset({"claude-code", "gemini", "opencode", "codex", "commandcode"})
GEMINI_LOADER_SOURCE = (
    "https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/"
    "skills/skillLoader.ts"
)
_CAVEATS = {
    "claude-code": "Claude Code managed settings are not read.",
    "gemini": "Gemini CLI ignores project settings in a folder it does not trust.",
    "opencode": "OpenCode agent rules can override this setting.",
}
_LEVELS = {
    "user": "your user settings",
    "user-jsonc": "your user settings",
    "project": "this project",
    "project-jsonc": "this project",
    "project-local": "this project",
    "project-dotdir": "this project",
    "project-dotdir-jsonc": "this project",
    "system-defaults": "system settings",
    "system": "system settings",
}
_SUBJECTS = {
    "your user settings": "Your user settings",
    "this project": "This project’s settings",
    "system settings": "System settings",
}
# Variables that move an agent's user folder: (variable, folder inside it, default place).
_MOVED_BY = {
    "claude-code": (("CLAUDE_CONFIG_DIR", "", ".claude"),),
    "gemini": (("GEMINI_CLI_HOME", ".gemini", ".gemini"),),
    "opencode": (("XDG_CONFIG_HOME", "opencode", ".config/opencode"),),
}
_ADDED_BY = {"opencode": ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT")}
_NO_PROJECT = "Only your user settings were checked."
_PROJECT_SOURCES = frozenset({
    "project", "project-jsonc", "project-local", "project-dotdir", "project-dotdir-jsonc",
})
_OPENCODE_PROJECT = frozenset({
    "project", "project-jsonc", "project-dotdir", "project-dotdir-jsonc",
})


def _out(state: str, word: str, text: str, fix: str | None = None, path=None) -> dict:
    return {"state": state, "word": word, "text": text, "fix": fix,
            "path": path}


def _join_words(items: list[str]) -> str:
    values = [item for item in items if item]
    if not values:
        return ""
    if len(values) == 1:
        return values[0]
    if len(values) == 2:
        return values[0] + " and " + values[1]
    return ", ".join(values[:-1]) + " and " + values[-1]


def _place(path, home: Path, project: Path | None) -> str | None:
    if path is None:
        return None
    try:
        target = Path(os.path.abspath(os.fspath(path)))
    except (OSError, TypeError, ValueError):
        return None
    if project is not None:
        try:
            base = Path(os.path.abspath(os.fspath(project)))
            if target.is_relative_to(base):
                relative = target.relative_to(base)
                return relative.as_posix() if str(relative) != "." else "."
        except (OSError, TypeError, ValueError):
            pass
    try:
        home_abs = Path(os.path.abspath(os.fspath(home)))
        if target.is_relative_to(home_abs):
            return "~/" + target.relative_to(home_abs).as_posix()
    except (OSError, TypeError, ValueError):
        pass
    return str(target)


def _claude_paths(home: Path, project: Path | None) -> dict[str, tuple]:
    return {
        "user": (home / ".claude/settings.json", "your user settings"),
        "project": (project / ".claude/settings.json" if project else None, "this project"),
        "project-local": (
            project / ".claude/settings.local.json" if project else None, "this project"),
    }


def _gemini_paths(home: Path, project: Path | None) -> dict[str, tuple]:
    defaults = os.environ.get("GEMINI_CLI_SYSTEM_DEFAULTS_PATH")
    settings = os.environ.get("GEMINI_CLI_SYSTEM_SETTINGS_PATH")
    linux = sys.platform.startswith("linux")
    default_path = Path("/etc/gemini-cli/system-defaults.json") if linux else None
    settings_path = Path("/etc/gemini-cli/settings.json") if linux else None
    return {
        "system-defaults": (Path(defaults) if defaults else default_path, "system settings"),
        "user": (home / ".gemini/settings.json", "your user settings"),
        "project": (project / ".gemini/settings.json" if project else None, "this project"),
        "system": (Path(settings) if settings else settings_path, "system settings"),
    }


def _opencode_paths(home: Path, project: Path | None) -> dict[str, tuple]:
    return {
        "user": (home / ".config/opencode/opencode.json", "your user settings"),
        "project": (project / "opencode.json" if project else None, "this project"),
        "user-jsonc": (home / ".config/opencode/opencode.jsonc", "your user settings"),
        "project-jsonc": (project / "opencode.jsonc" if project else None, "this project"),
        "project-dotdir": (
            project / ".opencode/opencode.json" if project else None, "this project"),
        "project-dotdir-jsonc": (
            project / ".opencode/opencode.jsonc" if project else None, "this project"),
    }


def _commandcode_paths(home: Path, project: Path | None) -> dict[str, tuple]:
    return {
        "user": (home / ".commandcode/settings.json", "your user settings"),
        "project": (
            project / ".commandcode/settings.json" if project else None, "this project"),
        "project-local": (
            project / ".commandcode/settings.local.json" if project else None,
            "this project"),
    }


def _codex_paths(home: Path) -> dict[str, tuple]:
    config = config_root("codex", home, blank_is_unset=True) / "config.toml"
    return {"user": (config, "your user settings")}


def _source_paths(consumer: str, home: Path, project: Path | None) -> dict[str, tuple]:
    builders = {
        "claude-code": _claude_paths,
        "gemini": _gemini_paths,
        "opencode": _opencode_paths,
        "commandcode": _commandcode_paths,
        "codex": lambda _home, _project: _codex_paths(home),
    }
    builder = builders.get(consumer)
    return builder(home, project) if builder else {}


def _file_label(path, level: str, home: Path, project: Path | None) -> str:
    return _place(path, home, project) or "a settings file"


def _rows(entries: list[dict], pathmap: dict, home: Path, project: Path | None) -> list[dict]:
    rows = []
    for entry in entries:
        source = str(entry.get("source") or "")
        path, level = pathmap.get(source, (None, _LEVELS.get(source, "your user settings")))
        rows.append({
            "entry": entry, "source": source, "path": path, "level": level,
            "place": _file_label(path, level, home, project),
        })
    return rows


def _unreadable_rows(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["entry"].get("status") in ("invalid", "unavailable")]


def _unreadable_notes(rows: list[dict]) -> list[str]:
    notes = []
    for row in rows:
        status = row["entry"].get("status")
        if status == "invalid":
            notes.append(f"{row['place']} is not valid settings")
        else:
            notes.append(f"it can’t read {row['place']}")
    return notes


def _unknown_with_seen(rows: list[dict], base: dict | None) -> dict:
    notes = _unreadable_notes(rows)
    text = "Sneck can’t tell whether this skill is turned off: " + " and ".join(notes) + "."
    if base is not None and base["state"] in ("fail", "warn"):
        text += " " + base["text"]
    path = rows[0]["path"] if rows else None
    return _out("unknown", "Unknown", text, None, path)


def _ok_out(rows: list[dict], project: Path | None, extra: str | None = None) -> dict:
    places = []
    first_path = None
    for row in rows:
        if row["entry"].get("status") != "ok" or row["path"] is None:
            continue
        if first_path is None:
            first_path = row["path"]
        if row["place"] not in places:
            places.append(row["place"])
    if places:
        text = f"Sneck found no setting that turns this skill off in {_join_words(places)}."
    elif project is None:
        text = "Sneck found no setting that turns this skill off in your user settings."
    else:
        text = "Sneck found no setting that turns this skill off in your user or project settings."
    if extra:
        text += " " + extra
    return _out("ok", "No block seen", text, None, first_path)


def _project_skills_can_help(rows: list[dict], key: str, project: Path | None) -> bool:
    """Whether Project skills can turn this back on; it writes project files only."""
    if project is None:
        return False
    if key == "skills.disabled":
        return all(row["source"] == "project" for row in rows)
    return key in ("skillOverrides", "permission.skill")


def _turn_off_fix(rows: list[dict], key: str, project: Path | None) -> str:
    places = _join_words(list(dict.fromkeys(row["place"] for row in rows)))
    if _project_skills_can_help(rows, key, project):
        return f"Open Project skills to keep it, or change {key} in {places}."
    return f"Change {key} in {places}."


def _turn_off_out(rows: list[dict], key: str, project: Path | None,
                  text: str | None = None) -> dict:
    row = rows[-1]
    place = row["place"]
    subject = _SUBJECTS.get(row["level"], "Your user settings")
    body = text or f"{subject} turn this skill off in {place}."
    fix = _turn_off_fix(rows, key, project)
    return _out("fail", "Turned off in settings", body, fix, row["path"])


def _env_mismatch(consumer: str, home: Path) -> str | None:
    """Say which variable makes the agent read settings Sneck does not read."""
    for variable, folder, default in _MOVED_BY.get(consumer, ()):
        raw = os.environ.get(variable, "").strip()
        if not raw:
            continue
        try:
            moved = os.path.realpath(Path(raw).expanduser() / folder)
            same = moved == os.path.realpath(home / default)
        except (OSError, RuntimeError, ValueError):
            same = False
        if not same:
            return (f"{variable} points somewhere other than ~/{default}, "
                    "so Sneck can’t tell which settings apply.")
    for variable in _ADDED_BY.get(consumer, ()):
        if os.environ.get(variable, "").strip():
            return (f"{variable} adds settings that Sneck doesn’t read, "
                    "so it can’t tell which settings apply.")
    return None


def _filter_sources(entries: list[dict], project: Path | None) -> list[dict]:
    if project is not None:
        return entries
    return [entry for entry in entries if entry.get("source") in ("user", "user-jsonc")]


def _observe(consumer: str, name: str, home: Path, project: Path | None) -> dict | None:
    from . import native_state

    try:
        result = native_state.observe_native_states(
            consumer, [name], home=home, project=project).get(name)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    return result if isinstance(result, dict) else {}


def _decision(consumer: str, name: str, home: Path, project: Path | None,
              docs: list[tuple[dict, dict | None]]) -> dict:
    if consumer == "codex":
        return _codex_decision(name, home, project, docs)
    observation = _observe(consumer, name, home, project)
    pathmap = _source_paths(consumer, home, project)
    if observation is None:
        return _out("unknown", "Unknown", "Sneck could not read this agent’s settings.", None, None)
    entries = _filter_sources(
        [entry for entry in observation.get("sources", ()) if isinstance(entry, dict)], project)
    rows = _rows(entries, pathmap, home, project)
    if consumer == "claude-code":
        return _claude_rows(rows, project)
    if consumer == "gemini":
        return _gemini_rows(rows, project)
    if consumer == "opencode":
        return _opencode_rows(rows, project)
    if consumer == "commandcode":
        return _commandcode_rows(rows, project)
    return _ok_out(rows, project)


def _claude_rows(rows: list[dict], project: Path | None) -> dict:
    declarations = [row for row in rows
                    if row["entry"].get("status") == "ok"
                    and row["entry"].get("declared") in
                    ("on", "name-only", "user-invocable-only", "off")]
    base = None
    if declarations:
        last = declarations[-1]
        declared = last["entry"].get("declared")
        if declared == "off":
            base = _turn_off_out([last], "skillOverrides", project)
        elif declared == "user-invocable-only":
            subject = _SUBJECTS.get(last["level"], "Your user settings")
            place = last["place"]
            base = _out(
                "warn", "Only when you call it",
                f"{subject} in {place} stop Claude from picking this skill by itself. "
                "You can still call it by name.",
                f"Change skillOverrides in {place}.", last["path"])
        else:
            base = _ok_out(rows, project)
    else:
        base = _ok_out(rows, project)
    bad = _unreadable_rows(rows)
    if bad:
        return _unknown_with_seen(bad, base)
    return base


def _gemini_disabled(rows: list[dict], project: Path | None) -> dict | None:
    matches = [row for row in rows
               if row["entry"].get("status") == "ok"
               and row["entry"].get("declared") == "disabled"]
    if not matches:
        return None
    last = matches[-1]
    subject = _SUBJECTS.get(last["level"], "Your user settings")
    text = f"{subject} turn this skill off in {last['place']}."
    return _turn_off_out(matches, "skills.disabled", project, text)


def _gemini_switches(rows: list[dict], project: Path | None) -> dict | None:
    off = []
    on = []
    for row in rows:
        if row["entry"].get("status") != "ok":
            continue
        for key in ("skills_enabled", "admin_skills_enabled"):
            if key not in row["entry"]:
                continue
            if row["entry"][key] is False:
                off.append((row, key))
            elif row["entry"][key] is True:
                on.append((row, key))
    if off and on:
        places = list(dict.fromkeys(item[0]["place"] for item in off + on))
        return _out(
            "unknown", "Unknown",
            "Gemini CLI settings disagree about whether skills are on in "
            f"{_join_words(places)}, so Sneck can’t tell whether this skill is turned off.",
            None, off[-1][0]["path"])
    if off:
        row, key = off[-1]
        return _turn_off_out(
            [row], "skills.enabled" if key == "skills_enabled" else "admin.skills.enabled",
            project,
            f"{_SUBJECTS.get(row['level'], 'Your user settings')} turn all skills off in "
            f"{row['place']}.")
    return None


def _gemini_rows(rows: list[dict], project: Path | None) -> dict:
    disabled = _gemini_disabled(rows, project)
    base = disabled or _gemini_switches(rows, project) or _ok_out(rows, project)
    bad = _unreadable_rows(rows)
    if bad:
        return _unknown_with_seen(bad, base)
    return base


def _opencode_layer(row: dict) -> str:
    return "project" if row["source"] in _OPENCODE_PROJECT else "user"


def _opencode_conflict(layers: dict[str, list[dict]]) -> dict | None:
    for name, items in layers.items():
        values = {item["entry"].get("declared") for item in items}
        if len(values) <= 1:
            continue
        where = "this project" if name == "project" else "your user settings"
        return _out(
            "unknown", "Unknown",
            f"OpenCode settings mix allow and deny rules in {where}, so Sneck can’t tell "
            "whether this skill is turned off.",
            None, items[-1]["path"])
    return None


def _opencode_unknown(rows: list[dict], declarations: list[dict]) -> dict | None:
    asks = [row for row in declarations if row["entry"].get("declared") == "ask"]
    if asks:
        return _out(
            "unknown", "Unknown",
            "OpenCode settings include an ask rule, so Sneck can’t tell whether this skill "
            "is turned off.", None, asks[-1]["path"])
    layers: dict[str, list[dict]] = {"user": [], "project": []}
    for row in declarations:
        layers[_opencode_layer(row)].append(row)
    return _opencode_conflict(layers)


def _opencode_decided(rows: list[dict], project: Path | None,
                      declarations: list[dict]) -> dict:
    layers: dict[str, list[dict]] = {"user": [], "project": []}
    for row in declarations:
        layers[_opencode_layer(row)].append(row)
    project_rows = [row for row in layers["project"]
                    if row["entry"].get("declared") == "deny"]
    user_rows = [row for row in layers["user"]
                 if row["entry"].get("declared") == "deny"]
    project_allow = [row for row in layers["project"]
                     if row["entry"].get("declared") == "allow"]
    if project_rows:
        return _turn_off_out(project_rows, "permission.skill", project)
    if project_allow and user_rows:
        project_places = list(dict.fromkeys(row["place"] for row in project_allow))
        user_places = list(dict.fromkeys(row["place"] for row in user_rows))
        return _out(
            "ok", "No block seen",
            "Sneck found no setting that turns this skill off in "
            f"{_join_words(project_places)}. Project settings allow it over the deny "
            f"in {_join_words(user_places)}.",
            None, project_allow[-1]["path"])
    if user_rows:
        return _turn_off_out(user_rows, "permission.skill", project)
    return _ok_out(rows, project)


def _opencode_rows(rows: list[dict], project: Path | None) -> dict:
    declarations = [row for row in rows
                    if row["entry"].get("status") == "ok"
                    and row["entry"].get("declared") in ("allow", "deny", "ask")]
    base = _opencode_unknown(rows, declarations) or _opencode_decided(
        rows, project, declarations)
    bad = _unreadable_rows(rows)
    if bad:
        return _unknown_with_seen(bad, base)
    return base


def _commandcode_rows(rows: list[dict], project: Path | None) -> dict:
    listed = [row for row in rows
              if row["entry"].get("status") == "ok"
              and row["entry"].get("declared") == "disabled"]
    base = _turn_off_out(listed, "disabledSkills", project) if listed else _ok_out(rows, project)
    bad = _unreadable_rows(rows)
    if bad:
        return _unknown_with_seen(bad, base)
    return base


def _codex_outcome(observation: dict | None, pathmap: dict, home: Path,
                   project: Path | None) -> dict:
    if observation is None:
        return _out("unknown", "Unknown", "Sneck could not read Codex settings.", None, None)
    entries = [entry for entry in observation.get("sources", ()) if isinstance(entry, dict)]
    rows = _rows(entries, pathmap, home, project)
    bad = _unreadable_rows(rows)
    malformed = [row for row in rows
                 if row["entry"].get("status") == "ok"
                 and row["entry"].get("invalid_entries")]
    matches = [row for row in rows
               if row["entry"].get("status") == "ok"
               and row["entry"].get("declared") in ("disabled", "enabled")]
    base = None
    if matches and matches[-1]["entry"].get("declared") == "disabled":
        base = _turn_off_out([matches[-1]], "skills.config", project)
    else:
        base = _ok_out(rows, project)
    if bad:
        return _unknown_with_seen(bad, base if base["state"] == "fail" else None)
    if malformed:
        row = malformed[0]
        text = f"Sneck can’t tell whether this skill is turned off: {row['place']} has a rule Sneck can’t read."
        if base["state"] == "fail":
            text += " " + base["text"]
        return _out("unknown", "Unknown", text, None, row["path"])
    return base


def _copy_place(copy: dict, home: Path, project: Path | None) -> str:
    path = copy.get("path")
    return _place(path, home, project) or "its skill folder"


def _document_path(copy: dict, doc: dict | None) -> Path | None:
    """The file a path rule would name; copies past the read limit have no *doc*."""
    if doc and doc.get("document"):
        return Path(str(doc["document"]))
    return Path(str(copy["path"])) / "SKILL.md" if copy.get("path") else None


def _codex_decision(name: str, home: Path, project: Path | None,
                    docs: list[tuple[dict, dict | None]]) -> dict:
    from . import native_state

    pathmap = _source_paths("codex", home, project)
    documents: list[tuple[dict | None, Path | None]] = [
        (copy_item, _document_path(copy_item, doc)) for copy_item, doc in docs]
    if not documents:
        documents = [(None, None)]
    observations: list[dict | None]
    try:
        observations = list(native_state.observe_codex_states(
            [(name, document) for _copy, document in documents], home=home))
    except (OSError, RuntimeError, TypeError, ValueError):
        observations = [None]
    outcomes = [_codex_outcome(item, pathmap, home, project) for item in observations]
    first = outcomes[0]
    signatures = {(item["state"], item["word"], item["text"], item["fix"]) for item in outcomes}
    if len(signatures) > 1:
        places = []
        for item_copy, _document in documents:
            if isinstance(item_copy, dict):
                place = _copy_place(item_copy, home, project)
                if place not in places:
                    places.append(place)
        if len(places) > 3:
            places = [*places[:3], f"{len(places) - 3} more places"]
        text = "Codex’s path rules give different answers for the copies in " + \
            _join_words(places) + "."
        return _out("unknown", "Unknown", text, None, first.get("path"))
    return first


def _header_names(docs: list[tuple[dict, dict | None]]) -> list[str]:
    found = []
    for _copy, doc in docs:
        if not isinstance(doc, dict) or doc.get("status") != "ok":
            continue
        validation = doc.get("validation")
        if validation is None or not validation.frontmatter_ok:
            continue
        value = validation.data.get("name")
        if isinstance(value, str) and value.strip() and value not in found:
            found.append(value)
    return found


def _finalize(consumer: str, spec: dict, project: Path | None, home: Path,
              outcome: dict) -> dict:
    text = outcome["text"].strip()
    if text and text[-1] not in ".!?":
        text += "."
    caveat = None if consumer == "gemini" and project is None else _CAVEATS.get(consumer)
    if caveat and caveat not in text:
        text += " " + caveat
    if project is None and _NO_PROJECT not in text:
        text += " " + _NO_PROJECT
    fix = outcome.get("fix")
    if fix and fix[-1] not in ".!?":
        fix += "."
    path = outcome.get("path")
    place = _place(path, home, project) if path is not None else None
    source = spec.get("source")
    evidence = None
    if path is not None or source is not None:
        evidence = {
            "path": str(path) if path is not None else None,
            "line": None,
            "source_url": source,
            "place": place,
        }
    return {
        "id": "settings",
        "state": outcome["state"],
        "word": outcome["word"],
        "text": text,
        "fix": fix,
        "evidence": evidence,
    }


def settings_check(consumer: str, spec: dict, project, skill: str,
                   docs: list[tuple[dict, dict | None]], *, home: Path | None = None) -> dict | None:
    if consumer not in SETTINGS_CONSUMERS:
        return None
    home_path = paths.home_dir() if home is None else Path(home)
    project_path = Path(project) if project is not None else None
    mismatch = _env_mismatch(consumer, home_path)
    if mismatch:
        outcome = _out("unknown", "Unknown", mismatch, None, None)
        return _finalize(consumer, spec, project_path, home_path, outcome)
    header_names = [name for name in _header_names(docs) if name and name != skill]
    names_to_query = [skill] + [name for name in header_names if name not in (skill,)]
    outcomes = [_decision(consumer, name, home_path, project_path, docs)
                for name in names_to_query]
    if len(outcomes) > 1:
        signatures = {(item["state"], item["word"], item["text"], item["fix"])
                      for item in outcomes}
        if len(signatures) > 1:
            header = header_names[0]
            text = (f"The folder is “{skill}” but the file says “{bounded_text(header, 128)}”. "
                    "Agents don’t agree on which name their settings use.")
            outcome = _out("unknown", "Unknown", text, None, None)
            return _finalize(consumer, spec, project_path, home_path, outcome)
    return _finalize(consumer, spec, project_path, home_path, outcomes[0])


__all__ = ["GEMINI_LOADER_SOURCE", "SETTINGS_CONSUMERS", "settings_check"]
