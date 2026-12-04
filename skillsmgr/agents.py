"""Per-agent facts that several modules used to repeat beside ``effective.CONSUMERS``.

One row per agent: the reload note, its project folder, the project settings
file this tool reads or writes, the user instruction file, and the environment
variable that moves its config root.  Capability tables that genuinely differ
per agent (documented keys, transcript formats, settings semantics) stay with
the module that owns them; ``tests/test_agent_tables.py`` checks that every
consumer in ``effective.CONSUMERS`` is present in, or exempt from, each table.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import NamedTuple

UNDOCUMENTED_RELOAD = "reload behavior is undocumented"


class Agent(NamedTuple):
    reload: str = UNDOCUMENTED_RELOAD
    #: Hidden project folder holding ``skills/`` (``.claude``), or ``None``.
    project_dir: str | None = None
    #: Whether a project discovery scan descends into subfolders.
    recursive: bool = False
    #: Project-relative settings file this tool reads and writes.
    settings: str | None = None
    #: User instruction file, relative to the home folder.
    instructions: str | None = None
    #: ``(environment variable, default folder under home)`` for the config root.
    config_root: tuple[str, str] | None = None
    #: Name shown for the agent's own skills folder, and that folder relative to home.
    label: str = ""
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
        project_dir=".cursor", recursive=True, label="Cursor", home_skills=".cursor/skills"),
    "opencode": Agent(
        reload="runtime loads the winning definition; cross-root refresh is undocumented",
        project_dir=".opencode", recursive=True, settings="opencode.json",
        label="OpenCode", home_skills=".config/opencode/skills"),
    "gemini": Agent(
        reload="use /skills reload", project_dir=".gemini",
        settings=".gemini/settings.json", instructions=".gemini/GEMINI.md",
        label="Gemini", home_skills=".gemini/skills"),
    "commandcode": Agent(
        reload="live discovery and edits are documented", project_dir=".commandcode",
        recursive=True, settings=".commandcode/settings.local.json",
        label="Command Code", home_skills=".commandcode/skills"),
}


def home_skill_folders() -> list[tuple[str, str, str, bool, str]]:
    """``(scope id, label, folder under home, recursive, consumer)`` for every agent's own skills folder.

    The shared folder comes last: it is the one every agent may read.
    """
    keys = [key for key in AGENTS if key != "shared-agent-skills"] + ["shared-agent-skills"]
    return [(AGENTS[key].scope_id or key, AGENTS[key].label, AGENTS[key].home_skills,
             AGENTS[key].recursive, key) for key in keys]


def reload_note(agent: str) -> str:
    return AGENTS.get(agent, Agent()).reload


def config_root(agent: str, home: Path, *, blank_is_unset: bool = False) -> Path:
    """The agent's config folder: its environment variable, else ``home/<default>``.

    ``blank_is_unset`` treats an empty or whitespace value as absent.  Usage
    scanning has always taken the raw value (an empty one resolves to the
    current directory) while settings observation ignores it, so each caller
    keeps its own behaviour.
    """
    variable, default = AGENTS[agent].config_root
    if blank_is_unset:
        value = (os.environ.get(variable) or "").strip()
        return Path(value).expanduser() if value else home / default
    return Path(os.environ.get(variable, str(home / default))).expanduser()
