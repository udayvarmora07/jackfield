"""Per-agent facts. ``tests/test_agent_tables.py`` checks every ``effective.CONSUMERS`` entry against each table."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import NamedTuple

from .errors import StoreError

UNDOCUMENTED_RELOAD = "reload behavior is undocumented"


class Agent(NamedTuple):
    reload: str = UNDOCUMENTED_RELOAD
    #: Hidden project folder holding ``skills/`` (``.claude``), or ``None``.
    project_dir: str | None = None
    #: Whether a project discovery scan descends into subfolders.
    recursive: bool = False
    #: Project-relative settings file this tool reads and writes.
    settings: str = ""
    #: User instruction file, relative to the home folder.
    instructions: str | None = None
    #: ``(environment variable, default folder under home)`` for the config root.
    config_root: tuple[str, str] | None = None
    #: Name shown for the agent's own skills folder, and that folder relative to home.
    label: str = ""
    #: The name the product had before, shown where there is room.
    formerly: str = ""
    home_skills: str = ""
    #: The skill scope id when it differs from the agent's key.
    scope_id: str | None = None


# Order matters: it is the project-scope order and the user-instruction order.
AGENTS: dict[str, Agent] = {
    "shared-agent-skills": Agent(
        project_dir=".agents", recursive=True, label="Agents", home_skills=".agents/skills", scope_id="agents"),
    "claude-code": Agent(
        reload="live change detection is documented", project_dir=".claude",
        settings=".claude/settings.local.json", instructions=".claude/CLAUDE.md",
        config_root=("CLAUDE_CONFIG_DIR", ".claude"), label="Claude Code", home_skills=".claude/skills"),
    "codex": Agent(
        reload="restart when auto-detection misses a change",
        instructions=".codex/AGENTS.md", config_root=("CODEX_HOME", ".codex"),
        label="Codex", home_skills=".codex/skills"),
    "cursor": Agent(
        reload="startup discovery is documented; refresh behavior is unknown",
        project_dir=".cursor", recursive=True, label="Grok Build", formerly="Cursor", home_skills=".cursor/skills"),
    "opencode": Agent(
        reload="runtime loads the winning definition; cross-root refresh is undocumented",
        project_dir=".opencode", recursive=True, settings="opencode.json",
        label="OpenCode", home_skills=".config/opencode/skills"),
    "gemini": Agent(
        reload="use /skills reload", project_dir=".gemini",
        settings=".gemini/settings.json", instructions=".gemini/GEMINI.md",
        label="Gemini CLI", home_skills=".gemini/skills"),
    "antigravity": Agent(
        reload="skills are reread before each turn; the terminal list needs /skills reload",
        label="Antigravity", home_skills=".gemini/config/skills"),
    "commandcode": Agent(
        reload="live discovery and edits are documented", project_dir=".commandcode",
        recursive=True, settings=".commandcode/settings.local.json",
        label="Command Code", home_skills=".commandcode/skills"),
}


def home_skill_folders() -> list[tuple[str, str, str, bool, str]]:
    """``(scope id, label, folder under home, recursive, consumer)``; the shared folder is last."""
    keys = [key for key in AGENTS if key != "shared-agent-skills"] + ["shared-agent-skills"]
    return [(AGENTS[key].scope_id or key, AGENTS[key].label, AGENTS[key].home_skills,
             AGENTS[key].recursive, key) for key in keys]


def formerly(scope_id: str) -> str:
    return AGENTS.get(scope_id, Agent()).formerly


def reload_note(agent: str) -> str:
    return AGENTS.get(agent, Agent()).reload


def _agent_config(agent: str) -> tuple[str, str]:
    entry = AGENTS.get(agent)
    if entry is None:
        raise StoreError(f"unknown agent {agent!r}")
    if entry.config_root is None:
        raise StoreError(f"agent {agent!r} has no config root")
    return entry.config_root


def _config_value(variable: str, *, blank_is_unset: bool, absolute_only: bool):
    raw = os.environ.get(variable)
    if absolute_only:
        return raw if raw and os.path.isabs(raw) else None
    if blank_is_unset:
        return (raw or "").strip() or None
    return raw


def config_root(agent: str, home: Path, *, blank_is_unset: bool = False,
                absolute_only: bool = False) -> Path:
    """The agent's config folder: its environment variable, else ``home/<default>``.

    ``blank_is_unset``: usage scanning takes an empty value as the current
    directory, settings observation ignores it. ``absolute_only`` ignores a
    blank or relative environment value, as the picker hook does.
    """
    variable, default = _agent_config(agent)
    value = _config_value(
        variable, blank_is_unset=blank_is_unset, absolute_only=absolute_only
    )
    if value is not None:
        return Path(value).expanduser()
    return home / default


def _gemini_system_folder() -> str:
    if sys.platform == "darwin":
        return "/Library/Application Support/GeminiCli"
    if sys.platform == "win32":
        return "C:\\ProgramData\\gemini-cli"
    return "/etc/gemini-cli"


def gemini_system_files() -> dict[str, Path]:
    """The machine-wide Gemini CLI settings files, by settings source.

    The same rule as Gemini CLI (settings.ts, ``getSystemSettingsPath`` and
    ``getSystemDefaultsPath``): a variable names a file, and the defaults file
    otherwise sits beside the settings file, wherever that is.
    """
    settings = os.environ.get("GEMINI_CLI_SYSTEM_SETTINGS_PATH")
    system = Path(settings) if settings else Path(_gemini_system_folder()) / "settings.json"
    defaults = os.environ.get("GEMINI_CLI_SYSTEM_DEFAULTS_PATH")
    return {
        "system-defaults": Path(defaults) if defaults else system.parent / "system-defaults.json",
        "system": system,
    }
