"""Plugin hygiene analyses: plugin-owned skills and grouped personal skill folders."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from . import file_reads, paths
from .report_text import bounded_text
from .hygiene_base import make_finding, frontmatter_value, current_home_prefix, redacted_path


# Claude Code loads a skills-directory folder holding .claude-plugin/plugin.json
# as a plugin <manifest name>@skills-dir (code.claude.com/docs/en/skills,
# "Skill folder as a plugin"); its skills live under skills/<skill>/.
_PLUGIN_MANIFEST = (".claude-plugin", "plugin.json")
_PLUGIN_MANIFEST_LIMIT = 64 * 1024
_PLUGIN_SOURCE = "https://code.claude.com/docs/en/skills#choose-where-skills-load"
MAX_SKILLS_DIR_PLUGINS = 50
_MAX_PLUGIN_SCAN = 2000
_MAX_PLUGIN_SKILLS = 200


def _plugin_manifest(folder: Path) -> tuple[bool, str | None]:
    """``(present, manifest name)``; a linked or non-regular manifest is absent."""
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
    name = parsed.get("name") if isinstance(parsed, dict) else None
    return True, (bounded_text(name, 128) if isinstance(name, str) and name.strip() else None)


def _plugin_member_finding(record: dict, cache: dict, home_prefix: str) -> dict | None:
    """Name the plugin a nested skills/<skill>/ instance belongs to."""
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
    """Separate a portable manual-only declaration from observed native behavior."""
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
    """List ~/.claude/skills folders Claude Code loads as plugins (read-only)."""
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
