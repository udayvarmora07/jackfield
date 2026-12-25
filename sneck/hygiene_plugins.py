"""Plugin hygiene analyses: plugin-owned skills and grouped personal skill folders."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

from . import agents, file_reads, loader, paths
from .errors import SkillNotFound
from .report_text import bounded_text
from .hygiene_base import (
    make_finding, frontmatter_value, current_home_prefix, memoized_identity, redacted_path,
)


# Claude Code loads a skills-directory folder holding .claude-plugin/plugin.json
# as a plugin <manifest name>@skills-dir (code.claude.com/docs/en/skills,
# "Skill folder as a plugin"); its skills live under skills/<skill>/.
_PLUGIN_MANIFEST = (".claude-plugin", "plugin.json")
_PLUGIN_MANIFEST_LIMIT = 64 * 1024
_PLUGIN_SOURCE = "https://code.claude.com/docs/en/skills#choose-where-skills-load"
_CLAUDE_PLUGINS_SOURCE = "https://code.claude.com/docs/en/plugins/loading"
_CLAUDE_PLUGIN_SCOPE = "claude-plugin"
_CLAUDE_PLUGIN_LABEL = "Claude plugin"
_CLAUDE_SYNCED_PLUGIN_SCOPE = "claude-synced-plugin"
_CLAUDE_SYNCED_PLUGIN_LABEL = "Synced plugin"
_CLAUDE_SYNCED_SKILL_SCOPE = "claude-synced-skill"
_CLAUDE_SYNCED_SKILL_LABEL = "Synced skill"
_CLAUDE_SETTINGS_LIMIT = 1024 * 1024
_MAX_SYNCED_SCAN = 2000
_MAX_SYNCED_SKILLS = 500
MAX_SKILLS_DIR_PLUGINS = 50
_MAX_PLUGIN_SCAN = 2000
_MAX_PLUGIN_SKILLS = 200
_MAX_CLAUDE_PLUGINS = 256
_PLUGIN_DOCUMENTS = ("SKILL.md", "SKILL.md.disabled")


def _plugin_manifest_data(folder: Path) -> tuple[bool, dict | None]:
    """``(present, parsed manifest)``; a linked or non-regular manifest is absent."""
    manifest = folder.joinpath(*_PLUGIN_MANIFEST)
    try:
        if not stat.S_ISREG(os.lstat(manifest).st_mode):
            return False, None
        data = file_reads.read_regular_file(manifest, _PLUGIN_MANIFEST_LIMIT, follow_symlinks=False)
        parsed = json.loads(data.decode("utf-8"))
    except FileNotFoundError:
        return False, None
    except (OSError, ValueError, RecursionError):
        return True, None
    return True, parsed if isinstance(parsed, dict) else None


def _plugin_manifest(folder: Path) -> tuple[bool, str | None]:
    """``(present, manifest name)``; a linked or non-regular manifest is absent."""
    present, parsed = _plugin_manifest_data(folder)
    name = parsed.get("name") if isinstance(parsed, dict) else None
    return present, (bounded_text(name, 128) if isinstance(name, str) and name.strip() else None)


def _plugin_member_finding(record: dict, cache: dict, home_prefix: str) -> dict | None:
    path = Path(str(record.get("path") or ""))
    if path.parent.name != "skills" or not str(path.parent.parent).strip(os.sep):
        return None
    folder = path.parent.parent
    if folder not in cache:
        cache[folder] = _plugin_manifest(folder)
    present, name = cache[folder]
    if not present:
        return None
    return make_finding(
        "plugin-member-skill", "info", "observed",
        f"{record.get('name', '')} is part of a plugin folder",
        ("A plugin manifest was observed for this folder; actual plugin loading is unknown. "
         "The skill may depend on its manifest, hooks and ${CLAUDE_PLUGIN_ROOT}. Copying only the skill folder, as "
         "sync and `npx skills add` do, drops them (vercel-labs/skills#2609)."),
        [record], {"plugin_dir": redacted_path(str(folder), home_prefix), "plugin_name": name,
                   "source": _PLUGIN_SOURCE},
        "Copy the whole plugin folder into the agent's skills directory instead of this skill alone.",
    )


def plugin_member_findings(prepared: list[dict], home) -> list[dict]:
    cache: dict = {}
    home_prefix = current_home_prefix(home)
    findings = []
    for record in prepared:
        member = _plugin_member_finding(record, cache, home_prefix)
        if member:
            findings.append(member)
            invocation = _plugin_invocation_finding(record, member)
            if invocation:
                findings.append(invocation)
    return findings


def _plugin_invocation_finding(record: dict, member: dict) -> dict | None:
    if (not member['evidence'].get('plugin_name') or record.get('disabled') or
            record.get('document_missing') or record.get('decode_error') or
            frontmatter_value(record, 'disable-model-invocation') is not True):
        return None
    return make_finding(
        'plugin-invocation-policy', 'info', 'partial',
        'Manual-only intent in a plugin member needs runtime verification',
        'This plugin member declares disable-model-invocation: true. Claude Code documents '
        'that key as preventing automatic invocation. Issue #22345 reported contrary plugin '
        'behavior in version 2.1.29; it does not establish behavior in the installed version. '
        'The separate documented skillOverrides limitation is not evidence about this key.',
        [record], {**member['evidence'], 'disable_model_invocation': True,
                   'runtime_state': 'unknown',
                   'source': 'https://code.claude.com/docs/en/skills#control-who-invokes-a-skill',
                   'issue': 'https://github.com/anthropics/claude-code/issues/22345'},
        'Verify invocation in your installed Claude Code version; local frontmatter alone does not prove native behavior.',
    )


def _count_plugin_skills(folder: Path) -> int:
    count = 0
    try:
        with os.scandir(folder / "skills") as entries:
            for entry in entries:
                if count >= _MAX_PLUGIN_SKILLS:
                    break
                if entry.is_dir(follow_symlinks=False) and os.path.lexists(os.path.join(entry.path, "SKILL.md")):
                    count += 1
    except OSError:
        return count
    return count


def _skills_dir_plugin(entry) -> dict | None:
    if not entry.is_dir(follow_symlinks=False):
        return None
    folder = Path(entry.path)
    present, name = _plugin_manifest(folder)
    if not present:
        return None
    return {
        "dir": bounded_text(entry.name, 128),
        "manifest_name": name,
        "loads_as": f"{name}@skills-dir" if name else None,
        "root_document": os.path.lexists(folder / "SKILL.md"),
        "nested_skills": _count_plugin_skills(folder),
    }


def skills_dir_plugins_section(scope: str, home, degraded: list[dict]) -> dict:
    section = {"version": 1, "consumer": "claude-code", "source": _PLUGIN_SOURCE,
               "plugins": [], "total": 0, "omitted": 0, "writes_nothing": True}
    if scope not in ("claude-code", "all"):
        section["state"], section["reason"] = "unavailable", "needs scope claude-code or all"
        return section
    try:
        base = Path(str(home)) if home is not None else paths.home_dir()
    except (OSError, RuntimeError) as exc:
        section["state"], section["reason"] = "unavailable", bounded_text(str(exc))
        return section
    plugins: list[dict] = []
    try:
        with os.scandir(base / ".claude" / "skills") as entries:
            for index, entry in enumerate(entries):
                if index >= _MAX_PLUGIN_SCAN:
                    section["truncated"] = True
                    break
                item = _skills_dir_plugin(entry)
                if item:
                    plugins.append(item)
    except FileNotFoundError:
        pass
    except OSError as exc:
        degraded.append({"instance": "~/.claude/skills", "section": "skills-dir-plugins",
                         "reason": bounded_text(str(exc))})
    plugins.sort(key=lambda item: item["dir"])
    section["state"] = "observed"
    section["plugins"] = plugins[:MAX_SKILLS_DIR_PLUGINS]
    section["total"] = len(plugins)
    section["omitted"] = max(0, len(plugins) - MAX_SKILLS_DIR_PLUGINS)
    return section


def _load_claude_json(path: Path, *, follow_symlinks: bool = False) -> tuple[str, dict | None]:
    try:
        data = file_reads.read_regular_file(
            path, _CLAUDE_SETTINGS_LIMIT, follow_symlinks=follow_symlinks)
    except FileNotFoundError:
        return "missing", None
    except (OSError, UnicodeError, ValueError, RecursionError):
        return "invalid", None
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError):
        return "invalid", None
    return ("ok", parsed) if isinstance(parsed, dict) else ("invalid", None)


def _claude_managed_settings_paths() -> list[Path]:
    if sys.platform == "darwin":
        directory = Path("/Library/Application Support/ClaudeCode")
    elif os.name == "nt":
        directory = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "ClaudeCode"
    else:
        directory = Path("/etc/claude-code")
    paths = [directory / "managed-settings.json"]
    extra = directory / "managed-settings.d"
    try:
        if extra.is_dir():
            for entry in sorted(extra.iterdir(), key=lambda item: item.name):
                if entry.name.startswith(".") or not entry.name.endswith(".json"):
                    continue
                if entry.is_dir():
                    continue
                paths.append(entry)
    except OSError:
        pass
    return paths


def _plugin_degraded(degraded: list[dict], instance: str, reason: str) -> None:
    degraded.append({"section": "claude-plugins", "instance": instance,
                     "reason": bounded_text(reason, 256)})


def _path_identity(path: Path) -> str:
    try:
        return os.path.realpath(str(path))
    except (OSError, RuntimeError, ValueError):
        return str(path)


def _apply_enabled_plugin_entries(data: dict, effective: dict, degraded: list[dict],
                                  instance: str) -> bool:
    if "enabledPlugins" not in data:
        return True
    entries = data.get("enabledPlugins")
    if not isinstance(entries, dict):
        _plugin_degraded(degraded, instance, "enabledPlugins is not an object")
        return False
    ok = True
    for plugin_id, value in entries.items():
        if not isinstance(plugin_id, str) or not plugin_id:
            ok = False
            _plugin_degraded(degraded, instance, "an enabledPlugins key is not a plugin id")
            continue
        if isinstance(value, bool):
            effective[plugin_id] = value
        else:
            ok = False
            _plugin_degraded(degraded, instance, "an enabledPlugins value is not true or false")
    return ok


def _apply_synced_settings(data: dict, flags: dict, degraded: list[dict],
                           instance: str) -> bool:
    ok = True
    for key in ("syncClaudeAiPlugins", "syncClaudeAiSkills"):
        if key not in data:
            continue
        if isinstance(data[key], bool):
            flags[key] = data[key]
        else:
            ok = False
            _plugin_degraded(degraded, instance, f"{key} is not true or false")
    return ok


def _claude_settings_sources(config_dir: Path, project_root: Path | None) -> list[tuple[Path, bool]]:
    sources = [(config_dir / "settings.json", False)]
    if project_root is not None:
        sources.extend(((project_root / ".claude" / "settings.json", False),
                        (project_root / ".claude" / "settings.local.json", False)))
    sources.extend((path, True) for path in _claude_managed_settings_paths())
    return sources


def _claude_settings(config_dir: Path, project_root: Path | None,
                     degraded: list[dict], home_prefix: str) -> tuple[dict, dict, bool]:
    effective: dict = {}
    flags: dict = {}
    ok = True
    seen_paths: set[str] = set()
    for path, follow_symlinks in _claude_settings_sources(config_dir, project_root):
        key = _path_identity(path)
        if key in seen_paths:
            continue
        seen_paths.add(key)
        status, data = _load_claude_json(path, follow_symlinks=follow_symlinks)
        if status == "missing":
            continue
        if status != "ok" or data is None:
            ok = False
            _plugin_degraded(degraded, redacted_path(str(path), home_prefix),
                             "Claude Code settings could not be read as JSON")
            continue
        instance = redacted_path(str(path), home_prefix)
        entries_ok = _apply_enabled_plugin_entries(data, effective, degraded, instance)
        flags_ok = _apply_synced_settings(data, flags, degraded, instance)
        ok = ok and entries_ok and flags_ok
    return effective, flags, ok


def _install_paths(entries: object, degraded: list[dict], instance: str) -> list[Path]:
    if isinstance(entries, dict):
        entries = [entries]
    if not isinstance(entries, list):
        _plugin_degraded(degraded, instance, "an installed plugin record is not a list")
        return []
    paths: list[Path] = []
    for entry in entries:
        raw = entry.get("installPath") if isinstance(entry, dict) else None
        if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
            _plugin_degraded(degraded, instance, "an installed plugin record has no installPath")
            continue
        expanded = Path(raw).expanduser()
        if not expanded.is_absolute():
            _plugin_degraded(degraded, instance, "installPath is not absolute")
            continue
        paths.append(expanded)
    return paths


def _installed_plugin_paths(plugins_root: Path, degraded: list[dict],
                            home_prefix: str) -> tuple[dict[str, list[Path]], bool]:
    path = plugins_root / "installed_plugins.json"
    status, data = _load_claude_json(path)
    if status == "missing":
        return {}, True
    instance = redacted_path(str(path), home_prefix)
    if status != "ok" or data is None:
        _plugin_degraded(degraded, instance, "installed_plugins.json could not be read as JSON")
        return {}, False
    plugins = data.get("plugins")
    if not isinstance(plugins, dict):
        _plugin_degraded(degraded, instance, "installed_plugins.json has no plugins object")
        return {}, False
    result: dict[str, list[Path]] = {}
    ok = True
    for index, plugin_id in enumerate(sorted(plugins)):
        if index >= _MAX_CLAUDE_PLUGINS:
            _plugin_degraded(degraded, instance, "installed plugin records were truncated")
            ok = False
            break
        if not isinstance(plugin_id, str) or not plugin_id:
            ok = False
            continue
        paths = _install_paths(plugins[plugin_id], degraded, instance)
        ok = ok and bool(paths)
        if paths:
            result[plugin_id] = paths
    return result, ok


def _plugin_directory_status(path: Path) -> str:
    try:
        with os.scandir(path):
            return "ok"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"


def _contained_plugin_dir(plugin_root: Path, value: object) -> Path | None:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        return None
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    if relative.parts and ":" in relative.parts[0]:
        return None
    try:
        candidate = (plugin_root / relative).resolve()
        if not candidate.is_relative_to(plugin_root.resolve()):
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return candidate if candidate.is_dir() else None


def _plugin_has_document(folder: Path) -> bool:
    return any(os.path.lexists(folder / name) for name in _PLUGIN_DOCUMENTS)


def _plugin_skill_roots(plugin_root: Path, manifest: dict | None) -> list[Path]:
    roots: list[Path] = []
    default = plugin_root / "skills"
    if default.is_dir():
        roots.append(default)
    declared = manifest.get("skills") if isinstance(manifest, dict) else None
    declared_present = isinstance(declared, (str, list)) and declared is not None
    values = [declared] if isinstance(declared, str) else declared if isinstance(declared, list) else []
    for value in values:
        folder = _contained_plugin_dir(plugin_root, value)
        if folder is not None and folder not in roots:
            roots.append(folder)
    if not default.is_dir() and not declared_present and _plugin_has_document(plugin_root):
        roots.append(plugin_root)
    return roots


def _load_plugin_root_records(root: Path, scan_errors: list[dict]) -> list[dict]:
    if _plugin_has_document(root):
        try:
            record = loader.load_skill(root)
        except (SkillNotFound, OSError):
            return []
        record["path"] = str(root)
        return [record]
    try:
        return loader.scan_dir(root, annotate_paths=True, collector=scan_errors)
    except (OSError, RuntimeError, ValueError):
        return []


def _plugin_skill_name(record: dict, plugin_name: str) -> str:
    portable = record.get("portable_frontmatter")
    raw = portable.get("name") if isinstance(portable, dict) else None
    segment = raw.strip() if isinstance(raw, str) and raw.strip() else str(record.get("name", ""))
    if not plugin_name:
        return segment
    prefix = f"{plugin_name}:"
    return segment if segment.startswith(prefix) else prefix + segment


def _decorate_plugin_record(record: dict, plugin_name: str, *,
                            scope: str = _CLAUDE_PLUGIN_SCOPE,
                            label: str = _CLAUDE_PLUGIN_LABEL) -> None:
    path = record.get("path") or record.get("provenance", {}).get("path")
    if path:
        record["path"] = str(path)
        record["physical_path"] = memoized_identity(path)
    elif record.get("name"):
        record["path"] = str(record["name"])
    record["scope"] = scope
    record["scope_label"] = label
    record["consumer"] = "claude-code"
    record["name"] = _plugin_skill_name(record, plugin_name)


def _plugin_skill_records(plugin_root: Path, manifest: dict | None, plugin_name: str,
                          degraded: list[dict], instance: str,
                          home_prefix: str, *, scope: str = _CLAUDE_PLUGIN_SCOPE,
                          label: str = _CLAUDE_PLUGIN_LABEL) -> tuple[list[dict], bool]:
    records: list[dict] = []
    seen: set[str] = set()
    scan_errors: list[dict] = []
    truncated = False
    for root in _plugin_skill_roots(plugin_root, manifest):
        status = _plugin_directory_status(root)
        if status != "ok":
            _plugin_degraded(degraded, redacted_path(str(root), home_prefix),
                             "a plugin skill folder is missing or unreadable")
            continue
        for record in _load_plugin_root_records(root, scan_errors):
            path = str(record.get("path") or root)
            key = _path_identity(Path(path))
            if key in seen:
                continue
            seen.add(key)
            if len(records) >= _MAX_PLUGIN_SKILLS:
                truncated = True
                break
            _decorate_plugin_record(record, plugin_name, scope=scope, label=label)
            records.append(record)
        if truncated:
            break
    if scan_errors:
        _plugin_degraded(degraded, instance, "some plugin skill folders could not be read")
    if truncated:
        _plugin_degraded(degraded, instance, "plugin skill folders were truncated")
    return records, truncated


def _plugin_name_from_manifest(manifest: dict | None, fallback: str) -> str:
    raw = manifest.get("name") if isinstance(manifest, dict) else None
    if isinstance(raw, str) and raw.strip():
        return bounded_text(raw, 128)
    return bounded_text(fallback, 128)


def _installed_plugin_records(plugin_root: Path, effective: dict,
                              degraded: list[dict], home_prefix: str,
                              summary: dict) -> list[dict]:
    installed, installed_ok = _installed_plugin_paths(plugin_root, degraded, home_prefix)
    if not installed_ok:
        summary["state"] = "partial"
    records: list[dict] = []
    seen_paths: set[str] = set()
    for plugin_id in sorted(installed):
        if effective.get(plugin_id) is not True:
            summary["disabled_plugins"] += 1
            continue
        summary["enabled_plugins"] += 1
        for install_path in installed[plugin_id]:
            key = _path_identity(install_path)
            if key in seen_paths:
                continue
            seen_paths.add(key)
            if _plugin_directory_status(install_path) != "ok":
                summary["state"] = "partial"
                _plugin_degraded(degraded, redacted_path(str(install_path), home_prefix),
                                 "installed plugin folder is missing or unreadable")
                continue
            present, manifest = _plugin_manifest_data(install_path)
            if not present:
                summary["state"] = "partial"
                _plugin_degraded(degraded, redacted_path(str(install_path), home_prefix),
                                 "installed plugin folder has no .claude-plugin/plugin.json")
                continue
            name = _plugin_name_from_manifest(manifest, plugin_id.split("@", 1)[0])
            rows, truncated = _plugin_skill_records(
                install_path, manifest, name, degraded,
                redacted_path(str(install_path), home_prefix), home_prefix)
            for row in rows:
                row["_claude_marketplace_plugin"] = True
            records.extend(rows)
            if truncated:
                summary["state"] = "partial"
    return records


def _manifest_default_enabled(manifest: dict | None, degraded: list[dict],
                              instance: str) -> tuple[bool, bool]:
    if not isinstance(manifest, dict) or "defaultEnabled" not in manifest:
        return True, True
    value = manifest.get("defaultEnabled")
    if isinstance(value, bool):
        return value, True
    _plugin_degraded(degraded, instance, "plugin defaultEnabled is not true or false")
    return False, False


def _skills_dir_plugin_roots(config_dir: Path, project_root: Path | None,
                             degraded: list[dict], home_prefix: str,
                             summary: dict) -> list[tuple[Path, dict | None]]:
    roots = [config_dir / "skills"]
    if project_root is not None:
        roots.append(Path(str(project_root)).expanduser() / ".claude" / "skills")
    found: list[tuple[Path, dict | None]] = []
    seen_bases: set[str] = set()
    seen_folders: set[str] = set()
    seen_names: set[str] = set()
    for base in roots:
        base_key = _path_identity(base)
        if base_key in seen_bases:
            continue
        seen_bases.add(base_key)
        status = _plugin_directory_status(base)
        if status == "missing":
            continue
        if status != "ok":
            summary["state"] = "partial"
            _plugin_degraded(degraded, redacted_path(str(base), home_prefix),
                             "skills-dir plugin folder is unreadable")
            continue
        try:
            with os.scandir(base) as entries:
                children = sorted(entries, key=lambda entry: entry.name)
        except OSError:
            summary["state"] = "partial"
            _plugin_degraded(degraded, redacted_path(str(base), home_prefix),
                             "skills-dir plugin folder is unreadable")
            continue
        for index, entry in enumerate(children):
            if index >= _MAX_PLUGIN_SCAN:
                summary["state"] = "partial"
                _plugin_degraded(degraded, redacted_path(str(base), home_prefix),
                                 "skills-dir plugin folders were truncated")
                break
            try:
                if not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            folder = Path(entry.path)
            present, manifest = _plugin_manifest_data(folder)
            if not present:
                continue
            folder_key = _path_identity(folder)
            if folder_key in seen_folders:
                continue
            name = _plugin_name_from_manifest(manifest, folder.name)
            if name in seen_names:
                continue
            seen_folders.add(folder_key)
            seen_names.add(name)
            found.append((folder, manifest))
    return found


def _skills_dir_plugin_records(config_dir: Path, project_root: Path | None,
                               effective: dict, degraded: list[dict],
                               home_prefix: str, summary: dict) -> list[dict]:
    records: list[dict] = []
    for folder, manifest in _skills_dir_plugin_roots(
            config_dir, project_root, degraded, home_prefix, summary):
        name = _plugin_name_from_manifest(manifest, folder.name)
        plugin_id = f"{name}@skills-dir"
        enabled = effective.get(plugin_id)
        if enabled is None:
            enabled, default_ok = _manifest_default_enabled(
                manifest, degraded, redacted_path(str(folder), home_prefix))
            if not default_ok:
                summary["state"] = "partial"
        if not enabled:
            summary["disabled_plugins"] += 1
            continue
        summary["enabled_plugins"] += 1
        rows, truncated = _plugin_skill_records(
            folder, manifest, name, degraded,
            redacted_path(str(folder), home_prefix), home_prefix)
        records.extend(rows)
        if truncated:
            summary["state"] = "partial"
    return records


def _synced_items(folder: Path, degraded: list[dict], home_prefix: str):
    try:
        with os.scandir(folder) as entries:
            return list(entries), True
    except OSError:
        _plugin_degraded(degraded, redacted_path(str(folder), home_prefix),
                         "synced folder could not be read")
        return [], False


def _queue_synced_children(stack: list, items: list, depth: int, budget: int) -> bool:
    ok = True
    queued = 0
    for item in items:
        if queued >= budget:
            break
        try:
            if item.is_dir(follow_symlinks=False) and not item.name.startswith("."):
                stack.append((Path(item.path), depth + 1))
                queued += 1
        except OSError:
            ok = False
    return ok


def _synced_hit(folder: Path, names: set, want_manifest: bool):
    if want_manifest:
        if ".claude-plugin" not in names:
            return None
        present, manifest = _plugin_manifest_data(folder)
        return (folder, manifest, ".in_use" in names) if present else None
    return (folder, None, True) if "SKILL.md" in names else None


def _synced_folders(base: Path, degraded: list[dict], home_prefix: str, *,
                    want_manifest: bool) -> tuple[list[tuple[Path, dict | None, bool]], bool]:
    status = _plugin_directory_status(base)
    if status == "missing":
        return [], True
    if status != "ok":
        _plugin_degraded(degraded, redacted_path(str(base), home_prefix),
                         "synced skill or plugin folder is unreadable")
        return [], False
    found: list[tuple[Path, dict | None, bool]] = []
    stack = [(base, 0)]
    scanned = 0
    ok = True
    while stack and scanned < _MAX_SYNCED_SCAN:
        folder, depth = stack.pop()
        if depth > 4:
            continue
        items, readable = _synced_items(folder, degraded, home_prefix)
        ok = ok and readable
        scanned += len(items)
        names = {item.name for item in items}
        hit = _synced_hit(folder, names, want_manifest) if depth > 0 else None
        if hit is not None:
            found.append(hit)
            continue
        ok = _queue_synced_children(stack, items, depth, _MAX_SYNCED_SCAN - scanned) and ok
    if scanned >= _MAX_SYNCED_SCAN:
        ok = False
        _plugin_degraded(degraded, redacted_path(str(base), home_prefix),
                         "synced folder scan was truncated")
    return sorted(found, key=lambda item: str(item[0])), ok


def _synced_plugin_records(home_path: Path, effective: dict, flags: dict,
                           degraded: list[dict], home_prefix: str,
                           summary: dict) -> list[dict]:
    synced = summary["synced_plugins"]
    if flags.get("syncClaudeAiPlugins") is False:
        synced["state"] = "disabled"
        return []
    base = home_path / ".claude" / "plugins" / "synced"
    entries, ok = _synced_folders(base, degraded, home_prefix, want_manifest=True)
    if not ok:
        synced["state"] = "partial"
    use_markers = any(in_use for _folder, _manifest, in_use in entries)
    records: list[dict] = []
    for folder, manifest, in_use in entries:
        if use_markers and not in_use:
            continue
        name = _plugin_name_from_manifest(manifest, folder.name)
        plugin_id = f"{name}@synced"
        enabled = effective.get(plugin_id)
        if enabled is None:
            enabled, default_ok = _manifest_default_enabled(
                manifest, degraded, redacted_path(str(folder), home_prefix))
            if not default_ok:
                synced["state"] = "partial"
        if not enabled:
            synced["disabled_plugins"] += 1
            continue
        synced["enabled_plugins"] += 1
        rows, truncated = _plugin_skill_records(
            folder, manifest, name, degraded, redacted_path(str(folder), home_prefix),
            home_prefix, scope=_CLAUDE_SYNCED_PLUGIN_SCOPE,
            label=_CLAUDE_SYNCED_PLUGIN_LABEL)
        records.extend(rows)
        if truncated:
            synced["state"] = "partial"
    return records


def synced_skill_folders(home, project_root) -> tuple[Path, list[Path], bool]:
    """``(base, folders, complete)`` for claude.ai skills Claude Code synced to this computer.

    ``complete`` is false when syncing is turned off, because the folder then
    keeps an old list, or when settings or the folder could not be read in full.
    """
    home_path = Path(str(home)).expanduser()
    config_dir = agents.config_root("claude-code", home_path)
    project_path = Path(str(project_root)).expanduser() if project_root is not None else None
    _effective, flags, settings_ok = _claude_settings(config_dir, project_path, [], "")
    base = config_dir / "skills" / "synced"
    entries, ok = _synced_folders(base, [], "", want_manifest=False)
    complete = ok and settings_ok and flags.get("syncClaudeAiSkills") is not False
    return base, [folder for folder, _manifest, _in_use in entries], complete


def _synced_skill_records(config_dir: Path, flags: dict, degraded: list[dict],
                          home_prefix: str, summary: dict) -> list[dict]:
    synced = summary["synced_skills"]
    if flags.get("syncClaudeAiSkills") is False:
        synced["state"] = "disabled"
        return []
    base = config_dir / "skills" / "synced"
    folders, ok = _synced_folders(base, degraded, home_prefix, want_manifest=False)
    if not ok:
        synced["state"] = "partial"
    records: list[dict] = []
    for folder, _unused, _flag in folders[:_MAX_SYNCED_SKILLS]:
        try:
            record = loader.load_skill(folder)
        except (SkillNotFound, OSError):
            continue
        _decorate_plugin_record(
            record, "anthropic-skills", scope=_CLAUDE_SYNCED_SKILL_SCOPE,
            label=_CLAUDE_SYNCED_SKILL_LABEL)
        records.append(record)
    if len(folders) > _MAX_SYNCED_SKILLS:
        synced["state"] = "partial"
        _plugin_degraded(degraded, redacted_path(str(base), home_prefix),
                         "synced skill folders were truncated")
    return records


def claude_plugin_skill_records(home, project_root, degraded: list[dict]) -> tuple[list[dict], dict]:
    """Enabled Claude Code plugin and synced skill records observable on disk.

    Reuses the existing plugin manifest discovery. Installed marketplace plugins
    are enabled by ``enabledPlugins`` in user, project and local settings (highest
    precedence wins); skills-dir plugins use the manifest's ``defaultEnabled``
    unless settings override ``<name>@skills-dir``. Synced plugins on disk under
    ``~/.claude/plugins/synced`` default on unless settings disable them, and
    synced skills under ``~/.claude/skills/synced`` are namespaced as
    ``anthropic-skills:<name>``.
    """
    summary: dict[str, Any] = {"state": "observed", "enabled_plugins": 0, "disabled_plugins": 0,
               "synced_plugins": {"state": "observed", "enabled_plugins": 0,
                                  "disabled_plugins": 0},
               "synced_skills": {"state": "observed"},
               "source": _CLAUDE_PLUGINS_SOURCE, "writes_nothing": True}
    home_prefix = current_home_prefix(home)
    try:
        home_path = Path(str(home)) if home is not None else paths.home_dir()
        home_path = Path(str(home_path)).expanduser()
        config_dir = agents.config_root("claude-code", home_path)
        project_path = Path(str(project_root)).expanduser() if project_root is not None else None
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        summary["state"] = "unavailable"
        summary["synced_plugins"]["state"] = "unavailable"
        summary["synced_skills"]["state"] = "unavailable"
        _plugin_degraded(degraded, "~/.claude", bounded_text(str(exc), 256))
        return [], summary
    plugins_root = config_dir / "plugins"
    override = os.environ.get("CLAUDE_CODE_PLUGIN_CACHE_DIR", "").strip()
    if override:
        plugins_root = Path(override).expanduser()
    effective, flags, settings_ok = _claude_settings(
        config_dir, project_path, degraded, home_prefix)
    if not settings_ok:
        summary["state"] = "partial"
        summary["synced_plugins"]["state"] = "partial"
        summary["synced_skills"]["state"] = "partial"
    records = _installed_plugin_records(
        plugins_root, effective, degraded, home_prefix, summary)
    records.extend(_skills_dir_plugin_records(
        config_dir, project_path, effective, degraded, home_prefix, summary))
    records.extend(_synced_plugin_records(
        home_path, effective, flags, degraded, home_prefix, summary))
    records.extend(_synced_skill_records(
        config_dir, flags, degraded, home_prefix, summary))
    summary["observed"] = len(records)
    return records, summary
