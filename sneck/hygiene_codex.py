"""Codex hygiene analyses: the config file and the skill-listing budget."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from typing import Any, cast

from . import agents, file_reads, loader, native_state, paths
from .errors import SkillNotFound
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
    "Codex reads $CODEX_HOME/skills, ~/.agents/skills and "
    "$CODEX_HOME/skills/.system in that order, then enabled plugin skill roots "
    "and project .agents/skills. Skills that resolve to the same SKILL.md count "
    "once from the first root; same names in different folders are both kept. "
    "Only the user config is observed for budget, plugin enablement and "
    "bundled-skill enablement; CLI flags, profiles and managed settings can "
    "change them. /etc/codex/skills is not read. The installed Codex version "
    "is not run or read, so the description-mode rule is version dependent."
)
_CODEX_MANIFEST_PATHS = (
    (".codex-plugin", "plugin.json"),
    (".claude-plugin", "plugin.json"),
    (".cursor-plugin", "plugin.json"),
)
_CODEX_MANIFEST_LIMIT = 64 * 1024
_CODEX_MANIFEST_DOCUMENTS = ("SKILL.md", "SKILL.md.disabled")
_CODEX_DESCRIPTION_SOURCE = "https://learn.chatgpt.com/docs/build-skills.md"
_CODEX_DESCRIPTION_ISSUE = "https://github.com/openai/codex/issues/67374"
_CODEX_DESCRIPTION_EXPLANATION = (
    "Codex CLI 0.176.0 and later omit skill descriptions from the model's initial "
    "skill list by default, leaving names and locations only. Set "
    "[features] omit_skill_descriptions = false in the user config.toml to include "
    "descriptions again. Only the user config layer is read; project, profile, CLI "
    "and managed feature settings are not observed. Doctor does not run Codex or "
    "read its installed version, so this rule is version dependent."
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


def _codex_sources_unknown(sources: list) -> bool:
    return any(isinstance(row, dict) and row.get("state") in ("partial", "unavailable")
               for row in sources)


def _codex_listing_status(listed: list, total: int, budget_tokens: int | None,
                         unknown_metadata: int = 0, description_unknown: bool = False,
                         sources_unknown: bool = False) -> str:
    if any((unknown_metadata, budget_tokens is None, description_unknown, sources_unknown)):
        return "unknown"
    if not listed:
        return "no_instances"
    # A None budget returned "unknown" above.
    return "over_budget_estimate" if total > cast(int, budget_tokens) else "within_budget"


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


def _codex_user_home(home) -> Path | None:
    try:
        return Path(str(home)).expanduser() if home is not None else paths.home_dir()
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def _codex_home_path(home) -> Path | None:
    base = _codex_user_home(home)
    if base is None:
        return None
    try:
        return agents.config_root("codex", base, blank_is_unset=True)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def _codex_skill_name(record: dict) -> str:
    portable = record.get("portable_frontmatter")
    raw = portable.get("name") if isinstance(portable, dict) else None
    name = raw.strip() if isinstance(raw, str) and raw.strip() else str(record.get("name", ""))
    return bounded_text(name, 128)


def _codex_copy_records(records: list[dict], source_id: str,
                        plugin_prefix: str | None = None) -> list[dict]:
    copied = []
    for record in records:
        item = dict(record)
        nested = item.pop("_codex_nested_namespace", None)
        prefix = plugin_prefix or nested
        name = _codex_skill_name(item)
        if prefix:
            name = name if name.startswith(prefix + ":") else f"{prefix}:{name}"
        item["name"] = bounded_text(name, 128)
        item["_codex_source_id"] = source_id
        provenance = item.get("provenance")
        path = item.get("path") or (provenance.get("path")
                                    if isinstance(provenance, dict) else None)
        if path:
            item["path"] = str(path)
        copied.append(item)
    return copied


def _codex_nested_namespace(folder: Path) -> str | None:
    present, manifest = _codex_read_manifest(folder)
    raw = manifest.get("name") if present and isinstance(manifest, dict) else None
    if isinstance(raw, str) and raw.strip():
        return bounded_text(raw, 128)
    return None


def _codex_skill_children(root: Path) -> list[Path]:
    try:
        with os.scandir(root) as scanner:
            entries = sorted(scanner, key=lambda entry: entry.name)
    except OSError:
        return []
    children = []
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            if not entry.is_dir(follow_symlinks=True):
                continue
        except OSError:
            continue
        child = Path(entry.path)
        if any(os.path.lexists(child / name) for name in _CODEX_MANIFEST_DOCUMENTS):
            children.append(child)
    return children


def _codex_scan_root(root: Path | None, source_id: str,
                     plugin_prefix: str | None = None) -> list[dict]:
    if root is None or not root.is_dir():
        return []
    rows: list[dict] = []
    if any(os.path.lexists(root / name) for name in _CODEX_MANIFEST_DOCUMENTS):
        try:
            record = loader.load_skill(root)
            record["path"] = str(root)
            rows = [record]
        except (SkillNotFound, OSError):
            rows = []
        return _codex_copy_records(rows, source_id, plugin_prefix)
    for child in _codex_skill_children(root):
        try:
            record = loader.load_skill(child)
        except (SkillNotFound, OSError):
            continue
        record["path"] = str(child)
        nested = _codex_nested_namespace(child)
        if nested:
            record["_codex_nested_namespace"] = nested
        rows.append(record)
    return _codex_copy_records(rows, source_id, plugin_prefix)


def _codex_root_or_prepared(base: Path | None, prepared_rows: list[dict],
                            source_id: str) -> list[dict]:
    if base is not None and base.is_dir():
        records = _codex_scan_root(base, source_id)
        if records:
            return records
    return _codex_copy_records(prepared_rows, source_id)


def _codex_select_prepared(prepared: list[dict]) -> tuple[list[dict], list[dict]]:
    codex_rows, agents_rows = [], []
    for record in prepared:
        scopes = record_scopes(record)
        if "codex" in scopes:
            codex_rows.append(record)
        elif "agents" in scopes:
            agents_rows.append(record)
    return codex_rows, agents_rows


def _codex_read_manifest(root: Path) -> tuple[bool, dict | None]:
    for parts in _CODEX_MANIFEST_PATHS:
        path = root.joinpath(*parts)
        try:
            if not stat.S_ISREG(os.lstat(path).st_mode):
                return True, None
            data = file_reads.read_regular_file(path, _CODEX_MANIFEST_LIMIT, follow_symlinks=False)
            parsed = json.loads(data.decode("utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RecursionError):
            return True, None
        return True, parsed if isinstance(parsed, dict) else None
    return False, None


def _codex_version_key(version: str) -> tuple:
    return tuple((0, int(part)) if part.isdigit() else (1, part)
                 for part in re.split(r"([0-9]+)", version) if part)


def _codex_active_plugin_root(base: Path) -> Path | None:
    try:
        with os.scandir(base) as entries:
            versions = [entry.name for entry in entries
                        if entry.is_dir(follow_symlinks=False)
                        and entry.name not in (".", "..")
                        and all(ch.isalnum() or ch in "-_.+" for ch in entry.name)]
    except OSError:
        return None
    if not versions:
        return None
    if "local" in versions:
        return base / "local"
    return base / max(versions, key=_codex_version_key)


def _codex_contained_dir(root: Path, value: object) -> Path | None:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        return None
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    if relative.parts and ":" in relative.parts[0]:
        return None
    try:
        candidate = (root / relative).resolve()
        if not candidate.is_relative_to(root.resolve()):
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return candidate if candidate.is_dir() else None


def _codex_plugin_skill_roots(root: Path, manifest: dict) -> list[Path]:
    declared = manifest.get("skills")
    values = [declared] if isinstance(declared, str) else declared if isinstance(declared, list) else []
    roots = []
    if values:
        for value in values:
            folder = _codex_contained_dir(root, value)
            if folder is not None:
                roots.append(folder)
    else:
        default = root / "skills"
        if default.is_dir():
            roots.append(default)
    migrated = root / ".codex-plugin" / "migrated-command-skills"
    if migrated.is_dir():
        roots.append(migrated)
    return sorted(set(roots), key=str)


def _codex_plugin_records(codex_home: Path, plugin_id: str) -> tuple[list[dict], bool]:
    if "@" not in plugin_id:
        return [], False
    plugin_name_id, marketplace = plugin_id.rsplit("@", 1)
    if not plugin_name_id or not marketplace:
        return [], False
    root = _codex_active_plugin_root(
        codex_home / "plugins" / "cache" / marketplace / plugin_name_id)
    if root is None:
        return [], False
    present, manifest = _codex_read_manifest(root)
    if not present or manifest is None:
        return [], False
    plugin_name = manifest.get("name") if isinstance(manifest.get("name"), str) else plugin_name_id
    records = []
    for skill_root in _codex_plugin_skill_roots(root, manifest):
        records.extend(_codex_scan_root(skill_root, "plugins", bounded_text(plugin_name, 128)))
    return records, True


def _codex_display_path(path: Path | None, fallback: str, prefix: str) -> str:
    if path is None:
        return fallback
    return redacted_path(str(path), prefix)


def _codex_plugin_source(codex_home: Path | None, config: dict,
                         home_prefix: str) -> tuple[list[dict], dict]:
    cache = codex_home / "plugins" / "cache" if codex_home else None
    info: dict[str, Any] = {"id": "plugins", "kind": "folder",
            "path": _codex_display_path(cache, "~/.codex/plugins/cache", home_prefix),
            "state": "observed", "enabled_plugins": 0, "disabled_plugins": 0}
    if (codex_home is None or config.get("status") not in ("ok", "missing")
            or config.get("plugins_status") == "invalid"):
        info["state"] = "unavailable"
        return [], info
    plugins = config.get("plugins", {})
    if not isinstance(plugins, dict):
        info["state"] = "unavailable"
        return [], info
    records, partial = [], False
    for plugin_id in sorted(plugins):
        if not plugins[plugin_id]:
            info["disabled_plugins"] += 1
            continue
        info["enabled_plugins"] += 1
        rows, ok = _codex_plugin_records(codex_home, plugin_id)
        if not ok:
            partial = True
        records.extend(rows)
    if partial:
        info["state"] = "partial"
    return records, info


def _codex_bundled_state(config: dict) -> str:
    if config.get("status") not in ("ok", "missing"):
        return "unavailable"
    if config.get("bundled_skills_status") == "invalid":
        return "unavailable"
    return "disabled" if config.get("bundled_skills_enabled") is False else "enabled"


def _codex_root_key(path: Path) -> str:
    try:
        return os.path.realpath(str(path))
    except (OSError, RuntimeError, ValueError):
        return str(path)


def _codex_push_root(roots: list, seen: set[str], path: Path | None, row: dict) -> None:
    if path is not None:
        key = _codex_root_key(path)
        if key in seen:
            return
        seen.add(key)
    roots.append(row)


def _codex_agents_chain(project_root) -> list[Path]:
    try:
        start = Path(str(project_root)).expanduser().resolve()
    except (OSError, RuntimeError, TypeError, ValueError):
        return []
    current = start
    repo_root = None
    while True:
        if os.path.lexists(current / ".git"):
            repo_root = current
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    if repo_root is None:
        return [start]
    chain = [repo_root]
    current = start
    upwards = []
    while current != repo_root:
        upwards.append(current)
        parent = current.parent
        if parent == current:
            break
        current = parent
    chain.extend(reversed(upwards))
    return chain


def _codex_append_project_codex(roots: list, seen: set[str], project_root,
                                prefix: str) -> None:
    if project_root is None:
        return
    try:
        start = Path(str(project_root)).expanduser()
    except (OSError, RuntimeError, TypeError, ValueError):
        return
    if not (start / ".codex" / "config.toml").is_file():
        return
    base = start / ".codex" / "skills"
    if not base.is_dir():
        return
    _codex_push_root(roots, seen, base, {
        "id": "project_codex", "kind": "folder", "state": "observed",
        "path": _codex_display_path(base, "project .codex/skills", prefix),
        "records": _codex_scan_root(base, "project_codex"),
    })


def _codex_append_project_agents(roots: list, seen: set[str], project_root,
                                 home_prefix: str) -> None:
    if project_root is None:
        return
    for index, base_dir in enumerate(_codex_agents_chain(project_root)):
        base = base_dir / ".agents" / "skills"
        if not base.is_dir():
            continue
        source_id = "project_agents" if index == 0 else f"project_agents_{index + 1}"
        _codex_push_root(roots, seen, base, {
            "id": source_id, "kind": "folder", "state": "observed",
            "path": _codex_display_path(base, "project .agents/skills", home_prefix),
            "records": _codex_scan_root(base, source_id),
        })


def _codex_root_rows(prepared: list[dict], home, scope: str, project_root,
                     config: dict) -> list[dict]:
    if scope not in ("agents", "codex", "all"):
        return []
    user_home = _codex_user_home(home)
    home_path = _codex_home_path(home)
    prefix = current_home_prefix(home)
    codex_rows, agents_rows = _codex_select_prepared(prepared)
    roots: list[dict] = []
    seen_roots: set[str] = set()
    _codex_append_project_codex(roots, seen_roots, project_root, prefix)
    codex_base = home_path / "skills" if home_path else None
    codex_records = _codex_root_or_prepared(codex_base, codex_rows, "codex_home")
    _codex_push_root(roots, seen_roots, codex_base, {
        "id": "codex_home", "kind": "folder", "state": "observed",
        "path": _codex_display_path(codex_base, "~/.codex/skills", prefix),
        "records": codex_records,
    })
    agents_base = user_home / ".agents" / "skills" if user_home else None
    agents_records = _codex_root_or_prepared(agents_base, agents_rows, "agents")
    _codex_push_root(roots, seen_roots, agents_base, {
        "id": "agents", "kind": "folder", "state": "observed",
        "path": _codex_display_path(agents_base, "~/.agents/skills", prefix),
        "records": agents_records,
    })
    system_base = (home_path / "skills" / ".system") if home_path else None
    bundled = _codex_bundled_state(config)
    system_state = "observed" if bundled == "enabled" else bundled
    system_records = _codex_scan_root(system_base, "system") if bundled == "enabled" else []
    _codex_push_root(roots, seen_roots, system_base, {
        "id": "system", "kind": "folder", "state": system_state,
        "path": _codex_display_path(system_base, "~/.codex/skills/.system", prefix),
        "records": system_records,
    })
    plugin_records, plugin_info = _codex_plugin_source(home_path, config, prefix)
    _codex_push_root(roots, seen_roots,
                     (home_path / "plugins" / "cache") if home_path else None,
                     {**plugin_info, "records": plugin_records})
    _codex_append_project_agents(roots, seen_roots, project_root, prefix)
    return roots


def _codex_candidates_for_root(records: list[dict], excluded: dict) -> list[tuple]:
    candidates = []
    for record in records:
        if record.get("disabled"):
            excluded["disabled"] += 1
        elif record.get("document_missing") or record.get("decode_error"):
            excluded["unreadable"] += 1
        else:
            candidates.append((record, Path(str(record.get("path") or "")) / "SKILL.md"))
    return candidates


def _codex_canonical_document(document: Path) -> str:
    try:
        return os.path.realpath(str(document))
    except (OSError, RuntimeError, ValueError):
        return str(document)


def _codex_root_listing(records: list[dict], home, seen_paths: set[str],
                        excluded: dict) -> tuple[list[tuple], list[str], list, int, int, int]:
    candidates = _codex_candidates_for_root(records, excluded)
    observed = len(candidates)
    unique, duplicates = [], 0
    for record, document in candidates:
        key = _codex_canonical_document(document)
        if key in seen_paths:
            duplicates += 1
            excluded["duplicate_path"] += 1
            continue
        seen_paths.add(key)
        unique.append((record, document))
    states = native_state.observe_codex_states(
        [(str(record.get("name", "")), document) for record, document in unique], home=home)
    listed, explicit, unknown, config_disabled, missing = _codex_partition_candidates(
        unique, states)
    excluded["config_disabled"] += config_disabled
    excluded["explicit_only"] += len(explicit)
    excluded["unknown_metadata"] += len(unknown)
    return listed, explicit, unknown, missing, observed, duplicates


def _codex_root_source(root: dict, listed: int, observed: int, duplicates: int) -> dict:
    source = {key: value for key, value in root.items() if key != "records"}
    source.update({"listed": listed, "observed": observed, "duplicates": duplicates})
    return source


def _codex_root_listing_rows(prepared: list[dict], home, scope: str,
                             project_root, config: dict):
    excluded = {"disabled": 0, "unreadable": 0, "config_disabled": 0,
                "explicit_only": 0, "unknown_metadata": 0, "duplicate_path": 0}
    seen_paths: set[str] = set()
    listed_all, explicit_all, unknown_all, sources = [], [], [], []
    missing_metadata = 0
    for root in _codex_root_rows(prepared, home, scope, project_root, config):
        if root["state"] != "observed":
            sources.append(_codex_root_source(root, 0, 0, 0))
            continue
        listed, explicit, unknown, missing, observed, duplicates = _codex_root_listing(
            root["records"], home, seen_paths, excluded)
        listed_all.extend(listed)
        explicit_all.extend(explicit)
        unknown_all.extend(unknown)
        missing_metadata += missing
        sources.append(_codex_root_source(root, len(listed), observed, duplicates))
    unknown_block = _codex_unknown_metadata_block(unknown_all, missing_metadata)
    return listed_all, excluded, sorted(explicit_all), unknown_block, sources


def _codex_listing_rows(prepared: list[dict], home, scope: str = "all",
                        project_root=None, config: dict | None = None):
    if config is None:
        config = native_state.observe_codex_listing(home=home)
    return _codex_root_listing_rows(prepared, home, scope, project_root, config)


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


def codex_listing_section(prepared: list[dict], *, home, window: str,
                          scope: str = "all", project_root=None) -> tuple[dict, list[dict]]:
    config = native_state.observe_codex_listing(home=home)
    listed, excluded, explicit, unknown_metadata, sources = _codex_listing_rows(
        prepared, home, scope=scope, project_root=project_root, config=config)
    explicit_block = _codex_explicit_block(explicit)
    description = _codex_description_listing(config)
    descriptions_listed = _codex_descriptions_listed(description)
    total, cut, entries = _codex_listing_entries(listed, descriptions_listed is not False)
    budget = _codex_budget_from_config(window, config)
    budget_tokens = budget["budget_tokens"]
    status = _codex_listing_status(
        listed, total, budget_tokens, unknown_metadata["total"], descriptions_listed is None,
        _codex_sources_unknown(sources),
    )
    section = {
        "version": 1, "consumer": "codex", "source": _CODEX_LISTING_SOURCE,
        "effective_state": "unknown", "confidence": "partial", "limits": _CODEX_LISTING_LIMITS,
        "status": status, "instances_observed": len(listed) + sum(excluded.values()),
        "listed_skills": len(listed), "excluded": excluded, "sources": sources,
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
