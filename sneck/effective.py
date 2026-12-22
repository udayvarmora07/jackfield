"""Read-only effective-resolution diagnostic for one consumer and project.

Precedence rows cite sources recorded in
``docs/12-agent-root-discovery-2026-09-08.md`` (refreshed from
``docs/34-agent-skill-loading-research-2026-11-07.md``). An undocumented order
(Grok Build) or unknown consumer is reported as such, never guessed.

A ``disabled`` document (``SKILL.md.disabled``) is invisible to consumers.
"""

from __future__ import annotations

import os
from pathlib import Path

from . import agents
from . import loader as loader_module
from . import native_state
from . import path_safety
from . import paths
from . import root_discovery
from . import scopes
from . import skill_checks
from .documents import ACTIVE_DOCUMENT, DISABLED_DOCUMENT, DOCUMENT_NAMES
from .errors import SkillNotFound, StoreError
from .file_reads import read_regular_file
from .frontmatter import parse_frontmatter
from .loader import required_field_gaps, scan_dir
from .names import validate_skill_name

#: SEC-2: bounds on entries and depth, not results, or ``project=/`` never
#: returns.
MAX_ROOTS = 32
MAX_INSTANCES = 500
MAX_WALK_ENTRIES = 2000
MAX_WALK_DEPTH = 8
MAX_STANDALONE_SKILL_BYTES = 1024 * 1024

#: SEC-3: HTTP callers see these for paths outside the allowlisted root.
REDACTED_PROJECT = "<redacted: outside the managed skill directories>"
REDACTED_ROOT = "<redacted>"
REDACTION_NOTE = (
    "paths outside this manager's data directory are redacted; pass "
    "--project with a path inside the data directory, or run the CLI with "
    "--disclose-paths for the full local view"
)

UNRESOLVED = "unresolved"

POLICY_OUTCOMES = {
    "ordered": "resolved",
    "no-merge": "no-merge",
    "undocumented": "undocumented-precedence",
}

#: The terminal and the app read different folders, so no single copy wins for both.
_ANTIGRAVITY_SPLIT = ("the terminal (agy) uses the copy in ~/.gemini/skills or "
                      "~/.gemini/antigravity-cli/skills, and the app does not read those folders")

# ``undecided_with`` names the higher tiers a tier has no single documented order against.
# ``home`` roots are never inside the manager data directory, so the HTTP boundary
# redacts them like ``path`` roots (SEC-2/SEC-3). ``path_known`` False marks a
# documented tier whose path this tool cannot read.
CONSUMERS: dict[str, dict] = {
    "claude-code": {
        "label": "Claude Code",
        "source": "https://code.claude.com/docs/en/skills",
        "policy": "ordered",
        "tiers": (
            {
                "id": "enterprise",
                "label": "Enterprise (managed)",
                "roots": ({"path_known": False},),
                "note": "documented as the highest tier, but no enterprise path is "
                "recorded in docs/12-agent-root-discovery-2026-09-08.md, so this "
                "tier is unobservable here and any lower-tier win is provisional",
            },
            {
                "id": "personal",
                "label": "Personal (user)",
                "roots": ({"scope": "claude-code"},),
            },
            {
                "id": "project",
                "label": "Project",
                "roots": ({"rel": ".claude/skills"},),
            },
        ),
        "both_load": {
            "rel": ".claude/skills",
            "reason": "project-root and nested skills both load (directory-qualified "
            "form), so nested copies are not shadowed by the project winner",
        },
        "notes": (
            "skills beat .claude/commands/ files; user skills replace bundled skills "
            "but not their aliases; claude.ai-synced skills always lose to any other "
            "command (not detectable from the filesystem here)",
        ),
    },
    "codex": {
        "label": "Codex",
        "source": "https://learn.chatgpt.com/docs/build-skills",
        "policy": "no-merge",
        "tiers": (
            {
                "id": "repo",
                "label": "REPO (.agents/skills, CWD to repo root)",
                "roots": ({"rel": ".agents/skills", "recursive": True},),
            },
            {"id": "user", "label": "USER ($HOME/.agents/skills)", "roots": ({"scope": "agents", "recursive": True},)},
            {"id": "admin", "label": "ADMIN (/etc/codex/skills)", "roots": ({"path": "/etc/codex/skills"},)},
            {
                "id": "system",
                "label": "SYSTEM (bundled with Codex)",
                "roots": ({"path_known": False},),
                "note": "bundled skills ship inside Codex and are not on the paths read here",
            },
        ),
        "notes": (
            "same-name skills do NOT merge: both copies can appear in selectors, so "
            "no winner is elected",
        ),
        "facade_scope": "codex",
        "facade_warning": (
            "the facade scope id 'codex' (~/.codex/skills) is compatibility-only and "
            "is NOT a documented Codex skills root; anything found there is reported "
            "as a facade-only observation, never as a REPO/USER/ADMIN win. "
            "codex-cli 0.175.0 does load it, and a project .codex/skills folder "
            "(checked offline 2026-12-11), so those skills can appear in Codex"
        ),
    },
    "cursor": {
        "label": "Grok Build (formerly Cursor)",
        "source": "https://docs.grok.com/build/agents-window/skills",
        "policy": "undocumented",
        "tiers": (
            {"id": "user", "label": "User (~/.cursor/skills)", "roots": ({"scope": "cursor"},)},
            {"id": "user-agents", "label": "User (~/.agents/skills)", "roots": ({"scope": "agents"},)},
            {"id": "project", "label": "Project (.cursor/skills)", "roots": ({"rel": ".cursor/skills"},)},
            {"id": "project-agents", "label": "Project (.agents/skills)", "roots": ({"rel": ".agents/skills"},)},
            {"id": "user-claude", "label": "Claude compatibility (~/.claude/skills)", "roots": ({"scope": "claude-code"},)},
            {"id": "user-codex", "label": "Codex compatibility (~/.codex/skills)", "roots": ({"scope": "codex"},)},
            {"id": "project-claude", "label": "Claude compatibility (.claude/skills)", "roots": ({"rel": ".claude/skills"},)},
            {"id": "project-codex", "label": "Codex compatibility (.codex/skills)", "roots": ({"rel": ".codex/skills"},)},
            {
                "id": "nested",
                "label": "Nested project roots",
                "roots": ({"rel": ".cursor/skills", "nested": True},),
                "note": "nested skills are scoped to files below their own directory",
            },
        ),
        "notes": (
            "Grok Build documents nested/project scoping and startup discovery but no "
            "same-name order across roots, so no winner is derived",
            "these are the app's folders; its terminal (grok) also reads ~/.grok/skills "
            "and project .grok/skills, which are not read here",
        ),
    },
    "opencode": {
        "label": "OpenCode",
        "source": "https://opencode.ai/docs/skills/",
        "policy": "ordered",
        "stop_at_skill": True,
        "tiers": (
            {
                "id": "config",
                "label": "Explicit skills config (opencode.json)",
                "roots": ({"path_known": False},),
                "note": "skills registered in opencode.json are the highest documented "
                "source, but this diagnostic does not read opencode.json, so a "
                "lower-tier winner is provisional",
            },
            {"id": "project", "label": "Project (.opencode/skills)", "roots": ({"rel": ".opencode/skills", "recursive": True},)},
            {"id": "user", "label": "User (~/.config/opencode/skills)", "roots": ({"scope": "opencode", "recursive": True},)},
            {
                "id": "agents-compat",
                "label": "Agents compatibility (.agents/skills)",
                "roots": ({"rel": ".agents/skills", "recursive": True}, {"scope": "agents", "recursive": True}),
                "note": "the documented .agents/skills source does not say whether that "
                "means the project or the home copy, so both are one tier and a clash "
                "between them is reported as ambiguous",
            },
            {
                "id": "claude-compat",
                "label": "Claude compatibility (.claude/skills)",
                "roots": ({"rel": ".claude/skills", "recursive": True}, {"scope": "claude-code", "recursive": True}),
                "note": "the documented .claude/skills source does not say whether that "
                "means the project or the home copy, so both are one tier and a clash "
                "between them is reported as ambiguous",
            },
            {
                "id": "built-in",
                "label": "Built-in",
                "roots": ({"path_known": False},),
                "note": "bundled skills are not on the paths read here",
            },
        ),
        "notes": (
            "documented order, lowest to highest: built-in < .claude/skills < "
            ".agents/skills < ~/.config/opencode/skills < project .opencode/skills < "
            "explicit skills config; a later source overrides an earlier one with the "
            "same ID",
        ),
    },
    "cline": {
        "label": "Cline",
        "source": "https://docs.cline.bot/features/skills",
        "policy": "ordered",
        "tiers": (
            {"id": "global", "label": "Global (~/.cline/skills)", "roots": ({"home": ".cline/skills"},)},
            {
                "id": "project",
                "label": "Project",
                "roots": (
                    {"rel": ".cline/skills"},
                    {"rel": ".clinerules/skills"},
                    {"rel": ".claude/skills"},
                ),
                "note": "the three documented project roots have no recorded order "
                "between them, so a same-tier tie is reported as ambiguous",
            },
        ),
        "notes": (
            "documented: the global skill takes precedence over a project skill; the "
            "order among the three project roots is not documented",
        ),
    },
    "kiro": {
        "label": "Kiro",
        "source": "https://kiro.dev/docs/skills/",
        "policy": "ordered",
        "tiers": (
            {"id": "workspace", "label": "Workspace (.kiro/skills)", "roots": ({"rel": ".kiro/skills"},)},
            {"id": "global", "label": "Global (~/.kiro/skills)", "roots": ({"home": ".kiro/skills"},)},
        ),
        "notes": "documented: workspace skills take priority over global skills",
    },
    "amp": {
        "label": "Amp",
        "source": "https://ampcode.com/docs/customize/skills",
        "policy": "ordered",
        "tiers": (
            {
                "id": "config-agents",
                "label": "User (~/.config/agents/skills)",
                "roots": ({"home": ".config/agents/skills"},),
            },
            {"id": "user-agents", "label": "User (~/.agents/skills)", "roots": ({"scope": "agents"},)},
            {
                "id": "config-amp",
                "label": "User (~/.config/amp/skills)",
                "roots": ({"home": ".config/amp/skills"},),
            },
            {
                "id": "repo-agents",
                "label": "Project and parents (.agents/skills)",
                "roots": ({"rel": ".agents/skills", "recursive": True},),
                "note": "the documented search walks project parents; this diagnostic "
                "receives one project root and applies the same bounded recursive read "
                "the Codex REPO tier uses, so copies above the project are not included",
            },
            {"id": "project-claude", "label": "Project (.claude/skills)", "roots": ({"rel": ".claude/skills"},)},
            {"id": "user-claude", "label": "User (~/.claude/skills)", "roots": ({"scope": "claude-code"},)},
            {
                "id": "plugins",
                "label": "Plugins (~/.claude/plugins/cache)",
                "roots": ({"home": ".claude/plugins/cache", "recursive": True},),
                "note": "Amp searches up to five levels below this root; the read here "
                "is recursive and bounded by the shared instance budget",
            },
            {
                "id": "configured",
                "label": "amp.skills.path, personal/workspace repositories, official skills",
                "roots": ({"path_known": False},),
                "note": "these locations are configured outside the paths read here, so "
                "a lower-tier winner is provisional",
            },
        ),
        "notes": (
            "documented: Amp uses the first skill with a given frontmatter `name` in "
            "this search order",
        ),
    },
    "roo": {
        "label": "Roo Code",
        "source": "https://roocodeinc.github.io/Roo-Code/features/skills",
        "policy": "ordered",
        "tiers": (
            {
                "id": "project-roo-mode",
                "label": "Project mode-specific (.roo/skills-<mode>)",
                "roots": ({"path_known": False},),
                "note": "mode-specific directories need a mode slug this diagnostic "
                "does not have",
            },
            {"id": "project-roo", "label": "Project (.roo/skills)", "roots": ({"rel": ".roo/skills"},)},
            {
                "id": "project-agents-mode",
                "label": "Project mode-specific (.agents/skills-<mode>)",
                "roots": ({"path_known": False},),
                "note": "mode-specific directories need a mode slug this diagnostic "
                "does not have",
            },
            {"id": "project-agents", "label": "Project (.agents/skills)", "roots": ({"rel": ".agents/skills"},)},
            {
                "id": "global-roo-mode",
                "label": "Global mode-specific (~/.roo/skills-<mode>)",
                "roots": ({"path_known": False},),
                "note": "mode-specific directories need a mode slug this diagnostic "
                "does not have",
            },
            {"id": "global-roo", "label": "Global (~/.roo/skills)", "roots": ({"home": ".roo/skills"},)},
            {
                "id": "global-agents-mode",
                "label": "Global mode-specific (~/.agents/skills-<mode>)",
                "roots": ({"path_known": False},),
                "note": "mode-specific directories need a mode slug this diagnostic "
                "does not have",
            },
            {
                "id": "global-agents",
                "label": "Global (~/.agents/skills)",
                "roots": ({"scope": "agents"},),
            },
        ),
        "notes": (
            "documented order: project > global; .roo > .agents; mode-specific > "
            "generic (eight tiers)",
        ),
    },
    "zed": {
        "label": "Zed",
        "source": "https://zed.dev/docs/ai/skills",
        "policy": "ordered",
        "tiers": (
            {
                "id": "project",
                "label": "Project (<worktree>/.agents/skills)",
                "roots": ({"rel": ".agents/skills"},),
                "note": "only the direct children of this root are skills, not a "
                "recursive walk",
            },
            {"id": "user", "label": "User (~/.agents/skills)", "roots": ({"scope": "agents"},)},
        ),
        "notes": "documented: the project-local skill takes precedence",
    },
    "copilot": {
        "label": "GitHub Copilot",
        "source": "https://docs.github.com/en/copilot/concepts/agents/about-agent-skills",
        "policy": "undocumented",
        "tiers": (
            {
                "id": "project",
                "label": "Project",
                "roots": (
                    {"rel": ".github/skills"},
                    {"rel": ".claude/skills"},
                    {"rel": ".agents/skills"},
                ),
            },
            {
                "id": "user",
                "label": "User",
                "roots": ({"home": ".copilot/skills"}, {"scope": "agents"}),
            },
        ),
        "notes": (
            "the documentation lists these locations but states no same-name "
            "precedence, so no winner is elected",
        ),
    },
    "devin": {
        "label": "Windsurf / Devin",
        "source": "https://docs.devin.ai/desktop/cascade/skills",
        "policy": "undocumented",
        "tiers": (
            {
                "id": "project",
                "label": "Project",
                "roots": (
                    {"rel": ".devin/skills"},
                    {"rel": ".agents/skills"},
                    {"rel": ".windsurf/skills"},
                ),
                "note": ".windsurf/skills is the legacy location",
            },
            {
                "id": "user",
                "label": "User",
                "roots": ({"home": ".config/devin/skills"}, {"scope": "agents"}),
            },
        ),
        "notes": (
            "the documentation lists these locations but states no same-name "
            "precedence, so no winner is elected",
        ),
    },
    "gemini": {
        "label": "Gemini CLI",
        "source": "https://geminicli.com/docs/cli/skills/",
        "policy": "ordered",
        "standalone_document": True,
        "tiers": (
            {
                "id": "workspace-agents",
                "label": "Workspace (.agents/skills)",
                "roots": ({"rel": ".agents/skills"},),
                "note": "within the workspace, .agents/skills takes precedence over .gemini/skills",
            },
            {"id": "workspace", "label": "Workspace (.gemini/skills)", "roots": ({"rel": ".gemini/skills"},)},
            {
                "id": "user-agents",
                "label": "User (~/.agents/skills)",
                "roots": ({"scope": "agents"},),
                "note": "within the user folders, ~/.agents/skills takes precedence over ~/.gemini/skills",
            },
            {"id": "user", "label": "User (~/.gemini/skills)", "roots": ({"scope": "gemini"},)},
            {
                "id": "extension",
                "label": "Extension",
                "roots": ({"path_known": False},),
                "note": "extensions install skills outside the paths read here",
            },
            {
                "id": "built-in",
                "label": "Built-in",
                "roots": ({"path_known": False},),
                "note": "bundled skills are not on the paths read here",
            },
        ),
        "notes": "documented order, lowest to highest: built-in < extension < user < workspace; "
        "within user and workspace, .agents/skills beats .gemini/skills",
    },
    "antigravity": {
        "label": "Antigravity",
        "source": "https://antigravity.google/docs/customization-discovery",
        "policy": "ordered",
        "tiers": (
            {
                "id": "terminal",
                "label": "Terminal only (~/.gemini/skills, ~/.gemini/antigravity-cli/skills)",
                "roots": ({"scope": "gemini"}, {"home": ".gemini/antigravity-cli/skills"}),
                "note": "only the terminal (agy) reads these, and there they beat every other "
                "folder; no order between the two is documented",
            },
            {
                "id": "repo-personal",
                "label": "Personal folder inside the repository (.gemini/config.json)",
                "roots": ({"path_known": False},),
                "note": "a repository can give each person a folder that beats its own .agents; "
                "this diagnostic does not read .gemini/config.json",
            },
            {
                "id": "project",
                "label": "Project (.agents/skills)",
                "roots": ({"rel": ".agents/skills"}, {"rel": ".agent/skills"},
                          {"rel": "_agents/skills"}, {"rel": "_agent/skills"}),
                "note": "Antigravity also reads each parent folder up to the repository root, "
                "which is not read here",
                "undecided_with": {"terminal": _ANTIGRAVITY_SPLIT},
            },
            {
                "id": "user",
                "label": "User (~/.gemini/config/skills)",
                "roots": ({"scope": "antigravity"},),
                "undecided_with": {"terminal": _ANTIGRAVITY_SPLIT},
            },
            {
                "id": "user-agents",
                "label": "User (~/.agents/skills)",
                "roots": ({"scope": "agents"},),
                "note": "documented only in the changelog, as losing to the copies in ~/.gemini",
                "undecided_with": {
                    "terminal": _ANTIGRAVITY_SPLIT,
                    "project": "no order between the project's .agents/skills and ~/.agents/skills is documented",
                },
            },
            {
                "id": "built-in",
                "label": "Built-in",
                "roots": ({"path_known": False},),
                "note": "bundled skills are not on the paths read here",
            },
        ),
        "notes": "documented order, highest first: a personal folder inside the repository > project "
        "> ~/.gemini/config/skills > built-in. Skills sit one folder deep. skills.json files can add "
        "or hide skills and are not read here. The IDE also reads the older ~/.gemini/antigravity/skills",
    },
    "commandcode": {
        "label": "Command Code",
        "source": "https://commandcode.ai/docs/skills",
        "policy": "ordered",
        "stop_at_skill": True,
        "tiers": (
            {"id": "project-commandcode", "label": "Project .commandcode/", "roots": ({"rel": ".commandcode/skills", "recursive": True},)},
            {
                "id": "project-agents",
                "label": "Project .agents/ (walked from CWD, stops at $HOME)",
                "roots": ({"rel": ".agents/skills", "recursive": True},),
            },
            {"id": "user-commandcode", "label": "User ~/.commandcode/", "roots": ({"scope": "commandcode", "recursive": True},)},
            {"id": "user-agents", "label": "User ~/.agents/", "roots": ({"scope": "agents", "recursive": True},)},
            {
                "id": "extras",
                "label": "Extra locations (--skill flags, settings.json skills)",
                "roots": ({"path_known": False},),
                "note": "extra locations come from CLI flags and settings.json, which "
                "this read-only diagnostic does not parse, so a lower observed tier "
                "win is provisional and an extra location could outrank it",
            },
            {
                "id": "bundled",
                "label": "Bundled",
                "roots": ({"path_known": False},),
                "note": "bundled skills are not on the paths read here",
            },
        ),
        "notes": (
            "full six-way order: project .commandcode/ > project .agents/ > user "
            "~/.commandcode/ > user ~/.agents/ > extras > bundled; same-name losers "
            "surface as 'Duplicate names' warnings and are never dropped silently "
            "(the /skill:<name> hatch can still force a lower instance)",
        ),
    },
}


def known_consumers() -> tuple[str, ...]:
    return tuple(sorted(CONSUMERS))


def _facade_root(scope_id: str) -> Path | None:
    for scope in scopes.known_scopes():
        if scope.id == scope_id:
            return scope.base
    return None


def _home_root(rel: str) -> Path | None:
    try:
        return paths.home_dir() / rel
    except (OSError, RuntimeError):
        return None


def _relative_root(root_spec: dict, project: Path | None) -> Path | None:
    if project is None:
        return None
    rel = root_spec.get("rel")
    if not rel:
        return None
    return project / str(rel)


def _resolve_root(root_spec: dict, project: Path | None) -> Path | None:
    if root_spec.get("scope"):
        return _facade_root(str(root_spec["scope"]))
    if root_spec.get("path"):
        return Path(str(root_spec["path"]))
    if root_spec.get("home"):
        return _home_root(str(root_spec["home"]))
    return _relative_root(root_spec, project)


def _physical(path: Path | str | None) -> Path | None:
    """So a root reached through a symlink is not scanned twice (ADR-002 invariant 1)."""
    if path is None:
        return None
    try:
        return Path(os.path.realpath(str(path)))
    except (OSError, ValueError):
        return None


def _scan_root_once(root: Path, budget: dict) -> bool:
    _note_unopened(root, budget)
    physical = _physical(root)
    if physical is None:
        return True
    if physical in budget["physical_roots"]:
        return False
    budget["physical_roots"].add(physical)
    return True


def _note_unopened(root: Path, budget: dict) -> None:
    """Warn about a folder that is there but cannot be listed."""
    if root_discovery.cannot_open(root):
        budget["unopened"] = True


def _contains(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(root.resolve())
    except (OSError, RuntimeError, ValueError):
        return False
    return True


def _allowed_roots(allowed_root) -> list[Path]:
    if allowed_root is None:
        return []
    if isinstance(allowed_root, (str, Path)):
        candidates = [allowed_root]
    else:
        candidates = list(allowed_root)
    roots: list[Path] = []
    for candidate in candidates:
        if candidate is None:
            continue
        roots.append(Path(candidate).expanduser().resolve())
    return roots


def under_any(roots: list[Path], candidate: Path) -> bool:
    return any(_contains(root, candidate) for root in roots)


def _bounded_walk(root: Path, rel: str, budget: dict) -> list[Path]:
    """Bounded by ``MAX_WALK_ENTRIES`` and ``MAX_WALK_DEPTH`` (SEC-2)."""
    wanted = Path(rel)
    if wanted.is_absolute() or ".." in wanted.parts:
        return []
    found: list[Path] = []
    stack: list[tuple[Path, int]] = [(root, 1)]
    while stack:
        base, depth = stack.pop()
        if budget["entries"] >= MAX_WALK_ENTRIES:
            budget["walk_truncated"] = True
            break
        try:
            entries = list(os.scandir(base))
        except OSError:
            continue
        budget["entries"] += len(entries)
        for entry in entries:
            try:
                if not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            child = Path(entry.path)
            if child.relative_to(root).parts[-len(wanted.parts):] == wanted.parts and child != root / rel:
                found.append(child)
                if len(found) >= MAX_ROOTS:
                    return sorted(found)
            if depth < MAX_WALK_DEPTH:
                stack.append((child, depth + 1))
    return sorted(found)


def _nested_roots(project: Path | None, rel: str, budget: dict) -> list[Path]:
    """*budget* is the caller's shared diagnostic budget, updated in place."""
    if project is None or not os.path.isdir(project) or not rel:
        return []
    return _bounded_walk(project, rel, budget)


def _real_dir(path: Path) -> Path | None:
    """The folder *path* leads to; a link loop or a locked parent must not stop the report."""
    try:
        return path.resolve(strict=True) if path.is_dir() else None
    except (OSError, RuntimeError):
        return None


def _own_folders(project: Path, inside: Path) -> list[Path]:
    folders: list[Path] = []
    for agent in agents.AGENTS.values():
        folder_name = agent.project_dir
        if folder_name is None:
            continue
        folder = _real_dir(project / folder_name / "skills")
        if folder is not None and folder.is_relative_to(inside):
            folders.append(folder)
    return folders


def _link_roots(project: Path | None) -> tuple[Path, ...]:
    """Folders a linked skill may point into and still be read (SCOPE-2).

    The per-user agent folders, which the app already reads, and the project's
    own skill folders when they stay inside the project. Project scopes are left
    out: a project folder that links elsewhere must not widen what gets read.
    """
    managed = scopes.known_scopes() + scopes.builtin_agent_scopes()
    found = [_real_dir(scope.base) for scope in managed if scope.id != "global" and scope.kind != "project"]
    inside = _real_dir(project) if project is not None else None
    if inside is not None and project is not None:
        found += _own_folders(project, inside)
    return tuple(dict.fromkeys(folder for folder in found if folder is not None))


def _scan_records(root: Path, recursive: bool, stop_at_skill: bool,
                  link_roots: tuple[Path, ...], scans: dict | None = None) -> list[dict]:
    if scans is not None:
        return _scan_or_cache(root, recursive, stop_at_skill, link_roots, scans)
    return _scan_uncached(root, recursive, stop_at_skill, link_roots)


def _scan_key(root: Path, recursive: bool, stop_at_skill: bool,
              link_roots: tuple[Path, ...]) -> tuple:
    return (os.fspath(root), bool(recursive), bool(stop_at_skill),
            tuple(os.fspath(path) for path in link_roots))


def _scan_or_cache(root: Path, recursive: bool, stop_at_skill: bool,
                   link_roots: tuple[Path, ...], scans: dict) -> list[dict]:
    key = _scan_key(root, recursive, stop_at_skill, link_roots)
    if key not in scans:
        scans[key] = _scan_uncached(root, recursive, stop_at_skill, link_roots)
    return scans[key]


def _scan_uncached(root: Path, recursive: bool, stop_at_skill: bool,
                   link_roots: tuple[Path, ...]) -> list[dict]:
    records = scan_dir(root, recursive=recursive, stop_at_skill=stop_at_skill, link_roots=link_roots)
    if not recursive:
        return records
    # The walk neither enters links nor sees into a locked folder; a flat scan reports both.
    seen = {(item.get("name"), _physical(item.get("path"))) for item in records}
    flat = scan_dir(root, annotate_paths=True, link_roots=link_roots)
    return records + [item for item in flat if not item.get("document_missing")
                      and (item.get("name"), _physical(item.get("path"))) not in seen]


def _read_root(root: Path | None, *, tier: str, recursive: bool = False,
               scope: str | None = None, stop_at_skill: bool = False,
               link_roots: tuple[Path, ...] = (), scans: dict | None = None) -> list[dict]:
    if root is None or not os.path.isdir(root):
        return []
    instances = []
    for record in _scan_records(root, recursive, stop_at_skill, link_roots, scans=scans):
        instance = dict(record)
        instance.setdefault("path", str(root / str(record.get("name", ""))))
        instance["root"] = str(root)
        instance["tier"] = tier
        instance["scope"] = scope
        instances.append(instance)
    return instances


def _read_standalone_skill(root: Path, tier: str, scope: str | None, budget: dict) -> dict | None:
    document = root / ACTIVE_DOCUMENT
    try:
        physical = root.resolve(strict=True)
        allowed = budget["allowed_roots"]
        if allowed and not under_any(allowed, physical):
            return None
        raw = read_regular_file(physical / ACTIVE_DOCUMENT, MAX_STANDALONE_SKILL_BYTES, follow_symlinks=False)
        header, _body = parse_frontmatter(raw.decode("utf-8"))
        if required_field_gaps(header):
            raise ValueError("missing required fields")
        name = validate_skill_name(header["name"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RuntimeError):
        budget["standalone_unavailable"] = True
        return None
    return {"name": name, "description": header["description"], "path": str(document),
            "root": str(root), "tier": tier, "scope": scope, "read_only": True}


def _observe_tier_root(root, tier, scope, budget, *, recursive, stop_at_skill, standalone_document,
                       scans: dict | None = None):
    records = _read_root(root, tier=tier, scope=scope, recursive=recursive, stop_at_skill=stop_at_skill,
                         link_roots=budget.get("link_roots", ()), scans=scans)
    if standalone_document:
        standalone = _read_standalone_skill(root, tier, scope, budget)
        if standalone is not None:
            records.insert(0, standalone)
    return records


#: Flag, state and reason a copy is not loadable, in the order they decide.
_SKIPS = (
    ("disabled", "disabled", "disabled (SKILL.md.disabled is not loadable as SKILL.md)"),
    ("link_escape", "linked",
     "a link that was not opened: it leads outside the skill folders Sneck reads, or to no skill; "
     "the agent may still load it"),
    ("malformed", "invalid", "invalid document (frontmatter or encoding)"),
)


def _skip(instance: dict) -> tuple[str, str] | None:
    return next(((state, reason) for flag, state, reason in _SKIPS if instance.get(flag)), None)


def _classify(instances: list[dict]) -> tuple[list[dict], list[dict]]:
    loadable: list[dict] = []
    skipped: list[dict] = []
    for instance in instances:
        skip = _skip(instance)
        if skip is None:
            loadable.append(instance)
        else:
            skipped.append(dict(instance, skipped_reason=skip[1]))
    return loadable, skipped


def _instance_state(instance: dict) -> str:
    skip = _skip(instance)
    return skip[0] if skip else "loadable"


def _public_instance(instance: dict) -> dict:
    return {
        "name": instance.get("name"),
        "path": instance.get("path"),
        "root": instance.get("root"),
        "tier": instance.get("tier"),
        "scope": instance.get("scope"),
        "state": _instance_state(instance),
        "skipped_reason": instance.get("skipped_reason"),
        "disabled": bool(instance.get("disabled")),
        "malformed": bool(instance.get("malformed")),
        "decode_error": instance.get("decode_error"),
        "description": instance.get("description") or "",
        "read_only": bool(instance.get("read_only")),
        "effective_state": UNRESOLVED,
    }


def _detailed_instance(instance: dict) -> dict:
    """A public instance plus what a settings writer needs to name the skill."""
    return {
        **_public_instance(instance),
        "declared_name": instance.get("declared_name"),
        "missing_required": list(instance.get("missing_required") or ()),
    }


def _tier_report(tier: dict) -> dict:
    return {
        "id": tier["id"],
        "label": tier["label"],
        "roots": [str(root) for root in tier["roots"]],
        "aliases": list(tier.get("aliases") or []),
        "exists": any(os.path.isdir(root) for root in tier["roots"]),
        "path_known": tier["path_known"],
        "recursive": tier["recursive"],
        "note": tier["note"],
        "instances": [_public_instance(item) for item in tier["loadable"]],
        "skipped": [_public_instance(item) for item in tier["skipped"]],
    }


def _readable(root_spec: dict, project: Path | None, budget: dict) -> list[Path]:
    """Where a project root may lead over HTTP; empty when nothing is confined."""
    if not (budget["allowed_roots"] and project is not None and root_spec.get("rel")):
        return []
    return [project, *budget["allowed_roots"], *budget.get("link_roots", ())]


def _withheld(records: list[dict], root_spec: dict, project: Path | None, budget: dict) -> list[dict]:
    """A project skill whose document links out of every readable place is named, not read (SEC-3)."""
    readable = _readable(root_spec, project, budget)
    if not readable:
        return records
    for record in records:
        document = Path(str(record.get("path"))) / (DISABLED_DOCUMENT if record.get("disabled") else ACTIVE_DOCUMENT)
        if os.path.islink(document) and not under_any(readable, document):
            record.update(link_escape=True, description="", decode_error=None)
    return records


def _confined(roots: list[Path], root_spec: dict, project: Path | None, budget: dict) -> list[Path]:
    """Over HTTP, drop a project folder that links out of every readable place (SEC-2, SEC-3)."""
    readable = _readable(root_spec, project, budget)
    if not readable:
        return roots
    kept = [root for root in roots if _real_dir(root) is None or under_any(readable, root)]
    budget["left_project"] = budget.get("left_project", False) or len(kept) < len(roots)
    return kept


def _build_tier(tier_spec: dict, project: Path | None, budget: dict, *,
                stop_at_skill: bool = False, standalone_document: bool = False,
                scans: dict | None = None) -> dict:
    """A root already read by a higher tier is recorded as an *alias*, not read again."""
    roots: list[Path] = []
    aliases: list[str] = []
    instances: list[dict] = []
    path_known = True
    recursive = False
    limit = budget.get("limit", MAX_INSTANCES)
    for root_spec in tier_spec["roots"]:
        if root_spec.get("path_known") is False:
            path_known = False
            continue
        recursive = recursive or bool(root_spec.get("recursive"))
        if root_spec.get("nested"):
            scanned = _nested_roots(project, str(root_spec.get("rel", "")), budget)
        else:
            resolved = _resolve_root(root_spec, project)
            scanned = [resolved] if resolved is not None else []
        roots.extend(scanned)
        scanned = _confined(scanned, root_spec, project, budget)
        for root in scanned:
            if not _scan_root_once(root, budget):
                aliases.append(str(root))
                continue
            remaining = limit - budget["instances"]
            if remaining <= 0:
                budget["truncated"] = True
                break
            found = _withheld(_observe_tier_root(
                root, tier_spec["id"], root_spec.get("scope"), budget,
                recursive=recursive, stop_at_skill=stop_at_skill,
                standalone_document=standalone_document, scans=scans,
            ), root_spec, project, budget)
            instances.extend(found[:remaining])
            budget["instances"] += min(len(found), remaining)
    loadable, skipped = _classify(instances)
    return {
        "id": tier_spec["id"],
        "label": tier_spec["label"],
        "roots": roots,
        "aliases": aliases,
        "path_known": path_known,
        "recursive": recursive,
        "note": tier_spec.get("note"),
        "undecided_with": tier_spec.get("undecided_with", {}),
        "loadable": loadable,
        "skipped": skipped,
    }


def _build_tiers(spec: dict, project: Path | None, budget: dict, *,
                 scans: dict | None = None) -> list[dict]:
    return [_build_tier(tier_spec, project, budget, stop_at_skill=spec.get("stop_at_skill", False),
                        standalone_document=spec.get("standalone_document", False), scans=scans)
            for tier_spec in spec["tiers"]]


def _skipped_names(tiers: list[dict]) -> set[str]:
    return {
        str(item.get("name"))
        for tier in tiers
        for item in tier["skipped"]
        if item.get("name")
    }


def _skipped_note(tiers: list[dict], name: str) -> str:
    if any(item.get("link_escape") for tier in tiers for item in tier["skipped"] if item.get("name") == name):
        return " (a linked copy was not opened; the agent may still load it)"
    return " (only disabled or invalid copies were found)"


def _distinct(tiers: list[dict], skill: str) -> list[dict]:
    """The loadable copies of *skill*, one per folder: two links to it are not two copies."""
    found: dict = {}
    for tier in tiers:
        for item in tier["loadable"]:
            if item.get("name") == skill:
                found.setdefault(_physical(item.get("path")), item)
    return list(found.values())


def _undecided(skill: str, tier: dict, matches: list[dict], lower_tiers: list[dict]) -> tuple[list[dict], str]:
    """Why no single copy wins at *tier*, with any lower copies it cannot be ranked against; no reason when one does."""
    if len(matches) > 1:
        return [], (f"tier '{tier['id']}' holds {len(matches)} copies of "
                    f"'{skill}' and no order between its roots is recorded")
    winner = _physical(matches[0].get("path"))
    for lower in lower_tiers:
        rivals = [item for item in _distinct([lower], skill) if _physical(item.get("path")) != winner]
        if rivals:
            return rivals, lower["undecided_with"].get(tier["id"], "")
    return [], ""


def _without_winner(base: dict, rivals: list[dict], reason: str) -> dict:
    candidates = base["candidates"] + [_public_instance(item) for item in rivals]
    paths_left = {item["path"] for item in candidates}
    return {**base, "candidates": candidates, "resolution": "ambiguous", "winner": None, "reason": reason,
            "shadowed": [item for item in base["shadowed"] if item["path"] not in paths_left]}


def _resolve_ordered(skill: str, tiers: list[dict]) -> dict:
    for index, tier in enumerate(tiers):
        matches = _distinct([tier], skill)
        if not matches:
            continue
        winner_physical = _physical(matches[0].get("path"))
        shadowed = [
            dict(_public_instance(item), shadowed_by=tier["id"])
            for lower in tiers[index + 1:]
            for item in lower["loadable"]
            if item.get("name") == skill
            and _physical(item.get("path")) != winner_physical
        ]
        base = {
            "skill": skill,
            "winner_tier": tier["id"],
            "candidates": [_public_instance(item) for item in matches],
            "shadowed": shadowed,
        }
        rivals, reason = _undecided(skill, tier, matches, tiers[index + 1:])
        if reason:
            return _without_winner(base, rivals, reason)
        base.update({
            "resolution": "resolved",
            "winner": _public_instance(matches[0]),
            "reason": f"the highest documented tier containing '{skill}' is "
            f"'{tier['id']}'",
        })
        return base
    return _no_instance(skill)


def _resolve_without_winner(skill: str, tiers: list[dict], outcome: str,
                            reason: str) -> dict:
    instances = [_public_instance(item) for item in _distinct(tiers, skill)]
    if not instances:
        return _no_instance(skill)
    return {
        "skill": skill,
        "resolution": outcome,
        "winner": None,
        "winner_tier": None,
        "candidates": instances,
        "shadowed": [],
        "reason": reason,
    }


def _no_instance(skill: str) -> dict:
    return {
        "skill": skill,
        "resolution": "no-instances",
        "winner": None,
        "winner_tier": None,
        "candidates": [],
        "shadowed": [],
        "reason": f"no loadable instance of '{skill}' in any documented root",
    }


def _overall(policy: str, skills: dict[str, dict]) -> str:
    """``resolved`` is not reported when every skill is ``no-instances`` (SCOPE-6)."""
    if not skills:
        return "no-instances"
    resolutions = {entry["resolution"] for entry in skills.values()}
    if resolutions == {"no-instances"}:
        return "no-instances"
    if policy != "ordered":
        return POLICY_OUTCOMES[policy]
    if resolutions == {"ambiguous"}:
        return "ambiguous"
    if "ambiguous" in resolutions:
        return "partially-ambiguous"
    if resolutions == {"both-load-only"}:
        # No ordered tier elected a winner, so "resolved" would over-claim.
        return "both-load-only"
    if "no-instances" in resolutions or "both-load-only" in resolutions:
        return "partially-resolved"
    return POLICY_OUTCOMES[policy]


def _result(resolution: str, consumer: str | None = None, **extra) -> dict:
    payload = {
        "read_only": True,
        "persists_nothing": True,
        "resolution": resolution,
        "effective_state": UNRESOLVED,
        "policy_note": "derived at read time; effective_state stays 'unresolved' "
        "everywhere else",
    }
    if consumer is not None:
        payload["consumer"] = consumer
    payload.update(extra)
    return payload


_PATH_KEYS = frozenset({"project", "project_root", "roots", "path", "root"})
_PROJECT_KEYS = frozenset({"project", "project_root"})


def _redaction_key(key: str) -> str:
    return key if key in _PATH_KEYS else ""


def _redact_value(key: str, value, roots: list[Path]):
    """A path key keeps redacting the strings beneath it; a ``list`` keeps the key, a ``dict`` does not."""
    if isinstance(value, str):
        if not key or value == "" or under_any(roots, Path(value)):
            return value
        return REDACTED_PROJECT if key in _PROJECT_KEYS else REDACTED_ROOT
    if isinstance(value, list):
        return [_redact_value(key, item, roots) for item in value]
    if isinstance(value, dict):
        return {
            child: _redact_value(_redaction_key(child), item, roots)
            for child, item in value.items()
        }
    return value


def _redact_report(report: dict, roots: list[Path]) -> tuple[dict, bool]:
    """SEC-3. Returns ``(report, redacted_anything)``."""
    redacted = {
        key: _redact_value(_redaction_key(key), value, roots)
        for key, value in report.items()
    }
    return redacted, redacted != report


def _notes(spec: dict) -> list[str]:
    value = spec.get("notes")
    if isinstance(value, str):
        return [value]
    return list(value or ())


#: Budget flag and what the report says when it is set.
_BUDGET_WARNINGS = (
    ("truncated", f"read truncated at {MAX_INSTANCES} instances"),
    ("left_project", "a project skill folder links outside the allowed folders, so it was not read"),
    ("unopened", "a skill folder could not be opened, so it was not read"),
    ("nested_links", "nested project skills that are links were not opened, though the agent may still load them: {}"),
    ("standalone_unavailable", "a standalone Gemini SKILL.md could not be read or has unsupported frontmatter"),
    ("walk_truncated", f"the nested-root search stopped after {MAX_WALK_ENTRIES} directory "
                       f"entries or {MAX_WALK_DEPTH} levels"),
)


def _scan_warnings(budget: dict) -> list[str]:
    return [message.format(budget[flag]) for flag, message in _BUDGET_WARNINGS if budget.get(flag)]


def _both_load(spec: dict, project: Path | None, budget: dict, *,
               scans: dict | None = None, shape=_public_instance) -> dict[str, list[dict]]:
    config = spec.get("both_load")
    if not config:
        return {}
    limit = budget.get("limit", MAX_INSTANCES)
    collected: dict[str, list[dict]] = {}
    unread: set[str] = set()
    for root in _nested_roots(project, str(config["rel"]), budget):
        if not _scan_root_once(root, budget):
            continue
        remaining = limit - budget["instances"]
        if remaining <= 0:
            budget["truncated"] = True
            break
        found = _withheld(_read_root(root, tier="nested", link_roots=budget.get("link_roots", ()),
                                     scans=scans),
                          config, project, budget)[:remaining]
        budget["instances"] += len(found)
        loadable, skipped = _classify(found)
        unread.update(str(item["name"]) for item in skipped if item.get("link_escape"))
        for item in loadable:
            collected.setdefault(str(item["name"]), []).append(shape(item))
    budget["unread_link_names"] = unread
    budget["nested_links"] = ", ".join(sorted(unread))
    return collected


def _facade_warnings(spec: dict, budget: dict) -> list[str]:
    if not spec.get("facade_warning"):
        return []
    remaining = MAX_INSTANCES - budget["instances"]
    if remaining <= 0:
        budget["truncated"] = True
        return [spec["facade_warning"]]
    root = _facade_root(str(spec.get("facade_scope", "")))
    instances = _read_root(root, tier="facade", scope=spec.get("facade_scope"))[:remaining]
    budget["instances"] += len(instances)
    budget["facade_instances"] = instances
    warnings = [spec["facade_warning"]]
    if instances:
        warnings.append(
            f"facade-only instances observed in scope '{spec.get('facade_scope')}': "
            f"{', '.join(sorted({str(item['name']) for item in instances}))}"
        )
    return warnings


def _replace_tier_warning(report: dict, tier_id: str, text: str) -> None:
    prefix = f"tier '{tier_id}'"
    report["warnings"] = [text if warning.startswith(prefix) else warning
                          for warning in report.get("warnings") or []]


def _codex_bundled_observation(project: Path | None, report: dict) -> dict:
    """G6: surface ``[skills.bundled] enabled`` on the Codex system tier.

    Absent when no read config declares it, leaving the default report
    (system tier unobservable) unchanged.
    """
    observation = native_state.observe_codex_bundled(project=project)
    if observation is None:
        return {}
    if observation["state"] == "disabled":
        _replace_tier_warning(report, "system",
                              "tier 'system': the Codex config read declares "
                              "[skills.bundled] enabled = false, but Sneck cannot "
                              "confirm whether Codex loaded that setting; "
                              "a lower-tier winner may be provisional")
    elif observation["state"] == "unknown":
        _replace_tier_warning(report, "system",
                              "tier 'system': whether bundled skills are enabled is unknown "
                              "because a Codex config read is invalid or unreadable; "
                              "bundled skills may still load")
    return {"bundled_skills": observation}


def _opencode_config_warning(report: dict, observation: dict) -> None:
    sources = observation["sources"]
    listed = sum(len(source["skills"]) for source in sources)
    bad = any(source["status"] != "ok" for source in sources)
    http = any(entry["kind"] == "http-catalog" for source in sources for entry in source["skills"])
    if listed:
        text = (f"tier 'config': {listed} configured skill source(s) are listed in "
                "configured_skills but not scanned here")
        if http:
            text += "; HTTP catalog(s) are not observed"
        if bad:
            text += "; some config files could not be fully inspected (see source statuses)"
        _replace_tier_warning(report, "config", text + "; a lower-tier winner may be provisional")
    elif bad:
        _replace_tier_warning(report, "config",
                              "tier 'config': a skills config could not be fully inspected "
                              "(see configured_skills); a lower-tier winner may be provisional")


def _opencode_config_observation(project: Path | None, report: dict) -> dict:
    """G7: list OpenCode ``skills`` config entries without scanning them.

    Absent when no read config declares ``skills``, leaving the default
    report unchanged. The config tier stays unobservable either way,
    because the configured folders and catalogs are not read here.
    """
    observation = native_state.observe_opencode_skills(project=project)
    if observation is None:
        return {}
    _opencode_config_warning(report, observation)
    return {"configured_skills": observation}


def _config_observations(consumer: str, project: Path | None, report: dict) -> dict:
    if consumer == "codex":
        return _codex_bundled_observation(project, report)
    if consumer == "opencode":
        return _opencode_config_observation(project, report)
    return {}


def _project_paths(project: str | Path) -> tuple[Path, Path]:
    try:
        candidate = Path(str(project)).expanduser()
        return candidate, candidate.resolve()
    except (RuntimeError, OSError, ValueError):
        raise StoreError("invalid project path") from None


def _named_child_scan(base: Path, root: Path, skill: str, depth: int, found: list[Path],
                      stop_at_skill: bool) -> tuple[list[tuple[Path, int]], int] | None:
    try:
        scanned = list(os.scandir(base))
    except OSError:
        return None
    subdirs: list[tuple[Path, int]] = []
    has_doc = any(entry.name in DOCUMENT_NAMES for entry in scanned)
    if stop_at_skill and has_doc and base != root:
        return subdirs, len(scanned)
    for entry in scanned:
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError:
            continue
        if not is_dir:
            continue
        child = Path(entry.path)
        if base != root and child.name == skill and child not in found:
            found.append(child)
        if depth < MAX_WALK_DEPTH:
            subdirs.append((child, depth + 1))
    return subdirs, len(scanned)


def _named_dirs(root: Path, skill: str, *, recursive: bool,
                stop_at_skill: bool) -> tuple[list[Path], bool]:
    found: list[Path] = []
    direct = root / skill
    if os.path.lexists(direct):
        found.append(direct)
    if not recursive:
        return found, True
    complete = True
    entries = 0
    stack: list[tuple[Path, int]] = [(root, 1)]
    while stack:
        base, depth = stack.pop()
        if entries >= MAX_WALK_ENTRIES:
            complete = False
            break
        scanned = _named_child_scan(base, root, skill, depth, found, stop_at_skill)
        if scanned is None:
            complete = False
            continue
        subdirs, count = scanned
        entries += count
        if len(found) >= MAX_ROOTS:
            return sorted(found), False
        stack.extend(subdirs)
    return sorted(found), complete


def _named_escape_record(skill: str, candidate: Path, reason: str) -> dict:
    return {
        "name": skill, "disabled": 0, "malformed": True, "document_missing": False,
        "decode_error": reason, "document_conflict": False, "missing_required": [],
        "addressable": True, "description": "", "body": "", "link_escape": True,
        "path": str(candidate),
    }


def _named_peer_record(candidate: Path, skill: str, link_roots) -> dict | None:
    try:
        target = Path(os.path.realpath(candidate))
    except (OSError, RuntimeError, ValueError):
        return None
    for peer in link_roots:
        if not target.is_relative_to(peer) or target == peer:
            continue
        try:
            record = loader_module.load_skill(target)
        except (SkillNotFound, OSError):
            return None
        record.update({
            "name": skill, "path": str(candidate), "linked_to": str(target),
            "link_target_root": str(peer), "read_only": True, "link_followed": True,
        })
        return record
    return None


def _load_named_candidate(root: Path, root_resolved: Path, candidate: Path, skill: str,
                          tier: str, scope, link_roots) -> dict | None:
    try:
        parts = candidate.relative_to(root).parts
    except ValueError:
        return None
    try:
        path_safety.contained_entry_under(root_resolved, *parts, check_name=False)
    except ValueError as exc:
        if candidate.is_symlink():
            peer = _named_peer_record(candidate, skill, link_roots)
            if peer is not None:
                peer.update({"root": str(root), "tier": tier, "scope": scope})
                return peer
        return _named_escape_record(skill, candidate, str(exc))
    try:
        record = loader_module.load_skill(candidate)
    except (SkillNotFound, OSError):
        return None
    record.update({"name": skill, "path": str(candidate), "root": str(root),
                   "tier": tier, "scope": scope})
    return record


def _merge_named_record(tier: dict, record: dict) -> None:
    key = _physical(record.get("path"))
    seen = {_physical(item.get("path")) for item in tier["loadable"] + tier["skipped"]}
    if key in seen:
        return
    loadable, skipped = _classify([record])
    tier["loadable"].extend(loadable)
    tier["skipped"].extend(skipped)


def _augment_tier(tier_spec: dict, tier: dict, project: Path | None, skill: str,
                  link_roots, stop: bool) -> bool:
    complete = True
    for root_spec in tier_spec["roots"]:
        if root_spec.get("path_known") is False:
            continue
        roots: list[Path] = []
        if root_spec.get("nested"):
            walk_budget = {"entries": 0, "walk_truncated": False}
            roots = _nested_roots(project, str(root_spec.get("rel", "")), walk_budget)
            if walk_budget["walk_truncated"]:
                complete = False
        else:
            resolved = _resolve_root(root_spec, project)
            if resolved is not None:
                roots = [resolved]
        recursive = bool(root_spec.get("recursive"))
        for root in roots:
            if not os.path.isdir(root):
                if root_discovery.cannot_open(root):
                    complete = False
                continue
            root_resolved = _physical(root) or root
            candidates, root_complete = _named_dirs(
                root, skill, recursive=recursive, stop_at_skill=stop)
            if not root_complete:
                complete = False
            for candidate in candidates:
                record = _load_named_candidate(
                    root, root_resolved, candidate, skill, tier_spec["id"],
                    root_spec.get("scope"), link_roots)
                if record is not None:
                    _merge_named_record(tier, record)
    return complete


def _augment_both_load(spec: dict, project: Path | None, skill: str,
                       both_load: dict, link_roots) -> bool:
    config = spec.get("both_load")
    if not config:
        return True
    complete = True
    walk_budget = {"entries": 0, "walk_truncated": False}
    nested_roots = _nested_roots(project, str(config["rel"]), walk_budget)
    if walk_budget["walk_truncated"]:
        complete = False
    for root in nested_roots:
        candidates, root_complete = _named_dirs(root, skill, recursive=False, stop_at_skill=False)
        if not root_complete:
            complete = False
        for candidate in candidates:
            record = _load_named_candidate(
                root, _physical(root) or root, candidate, skill, "nested", None, link_roots)
            if record is None:
                continue
            public = _public_instance(record)
            existing = both_load.setdefault(skill, [])
            if all(_physical(item.get("path")) != _physical(public.get("path")) for item in existing):
                existing.append(public)
    return complete


def _augment_named_skill(spec: dict, project: Path | None, skill: str, tiers: list[dict],
                         both_load: dict, budget: dict) -> bool:
    complete = True
    link_roots = budget.get("link_roots", ())
    stop = bool(spec.get("stop_at_skill"))
    for tier_spec, tier in zip(spec["tiers"], tiers):
        if not _augment_tier(tier_spec, tier, project, skill, link_roots, stop):
            complete = False
    if not _augment_both_load(spec, project, skill, both_load, link_roots):
        complete = False
    return complete


def _is_folder_name(skill: str) -> bool:
    """One path component, so the lookup never asks about a place outside a root."""
    return skill not in ("", ".", "..") and "\0" not in skill and Path(skill).name == skill


def _named_lookup_state(skill: str | None, spec: dict, project: Path | None,
                        tiers: list[dict], both_load: dict, budget: dict) -> bool:
    lookup_complete = True
    if skill is not None and (budget.get("truncated") or budget.get("walk_truncated")):
        lookup_complete = _is_folder_name(skill) and _augment_named_skill(
            spec, project, skill, tiers, both_load, budget)
    return lookup_complete and skill not in budget.get("unread_link_names", ()) and not any(
        budget.get(flag) for flag in ("unopened", "left_project", "standalone_unavailable"))


def _merge_visible_facade(spec: dict, budget: dict, scans: dict | None,
                          loadable: list[dict], skipped: list[dict]) -> None:
    if not spec.get("facade_warning"):
        return
    seen = {_physical(item.get("path")) for item in loadable + skipped}
    root = _facade_root(str(spec.get("facade_scope", "")))
    remaining = budget["limit"] - budget["instances"]
    facade = (
        _read_root(root, tier="facade", scope=spec.get("facade_scope"), scans=scans)[:max(0, remaining)]
        if root is not None else []
    )
    budget["instances"] += len(facade)
    facade_loadable, facade_skipped = _classify(facade)
    for item in facade_loadable:
        key = _physical(item.get("path"))
        if key in seen:
            continue
        seen.add(key)
        loadable.append(_detailed_instance(item))
    for item in facade_skipped:
        key = _physical(item.get("path"))
        if key in seen:
            continue
        seen.add(key)
        skipped.append(_detailed_instance(item))


def visible_instances(consumer: str, project: str | Path, *,
                      scans: dict | None = None) -> dict:
    """Return every loadable and skipped instance for one consumer and project.

    Unlike :func:`explain` this applies no display cap and does not redact paths.
    ``scans`` is a request-owned dict; passing the same dict to several calls
    shares directory scans only within that caller's sweep. Never share it
    between requests. The result has ``loadable`` and ``skipped`` public
    instance lists plus ``also_loads`` for documented both-load copies.
    """
    if not isinstance(consumer, str) or not consumer.strip():
        raise StoreError("consumer must be a non-empty string")
    key = consumer.strip().lower()
    spec = CONSUMERS.get(key)
    if spec is None:
        raise StoreError(f"unknown consumer {key!r}")
    _candidate, resolved_project = _project_paths(project)
    if not resolved_project.is_dir():
        raise StoreError("project directory does not exist")
    budget = {
        "allowed_roots": [],
        "link_roots": _link_roots(resolved_project),
        "instances": 0,
        "truncated": False,
        "entries": 0,
        "walk_truncated": False,
        "physical_roots": set(),
        "limit": 10 ** 12,
    }
    tiers = _build_tiers(spec, resolved_project, budget, scans=scans)
    both_load = _both_load(spec, resolved_project, budget, scans=scans, shape=_detailed_instance)
    loadable: list[dict] = []
    skipped: list[dict] = []
    for tier in tiers:
        for item in tier["loadable"]:
            loadable.append(_detailed_instance(item))
        for item in tier["skipped"]:
            skipped.append(_detailed_instance(item))
    also_loads: list[dict] = []
    for values in both_load.values():
        for item in values:
            copy = dict(item)
            also_loads.append(copy)
            loadable.append(dict(item))
    _merge_visible_facade(spec, budget, scans, loadable, skipped)
    return {"consumer": key, "label": spec["label"], "loadable": loadable,
            "skipped": skipped, "also_loads": also_loads}


def _attach_unknown_checks(result: dict, key: str, spec: dict | None, skill: str | None,
                           reason: str, include_listing: bool) -> dict:
    if skill is not None:
        result["checks"] = (
            skill_checks.unknown_checks(key, spec, skill, reason, include_listing=include_listing)
            if spec is not None else []
        )
    return result


def _attach_checks(report: dict, key: str, spec: dict, project, skill: str | None,
                   include_listing: bool, facade_instances=None,
                   scan_complete: bool = True) -> dict:
    if skill is not None:
        report["checks"] = skill_checks.build_checks(
            key, spec, project, skill, report, include_listing=include_listing,
            facade_instances=facade_instances, scan_complete=scan_complete,
        )
    return report


def explain(consumer: str, project: str | Path | None = None, *,
            skill: str | None = None,
            allowed_root=None, include_listing: bool = True) -> dict:
    """Explain the effective instance for ``(consumer, project, skill)``.

    Unknown consumer or missing project are results, not exceptions.
    *allowed_root* (set by HTTP) redacts outside paths and skips walking an
    outside project (SEC-2, SEC-3); ``None`` discloses everything.  With
    *skill*, the report gains ``checks``; *include_listing* False defers the
    slower listing-budget check to a second request.
    """
    allowed = _allowed_roots(allowed_root)
    if not isinstance(consumer, str) or not consumer.strip():
        result = _result(
            "unknown-consumer",
            known_consumers=list(known_consumers()),
            reason="consumer must be a non-empty string",
        )
        return _attach_unknown_checks(result, "", None, skill, "", include_listing)
    key = consumer.strip().lower()
    spec = CONSUMERS.get(key)
    if spec is None:
        result = _result(
            "unknown-consumer",
            consumer=key,
            known_consumers=list(known_consumers()),
            reason=f"'{consumer}' has no recorded precedence row; no order is guessed",
        )
        return _attach_unknown_checks(result, key, None, skill, "", include_listing)

    resolved_project: Path | None = None
    project_outside = False
    if project is not None:
        candidate, resolved_project = _project_paths(project)
        if not candidate.is_dir():
            result = _result(
                "missing-project",
                consumer=key,
                label=spec["label"],
                source=spec["source"],
                reason=f"project directory does not exist: {candidate}",
            )
            return _attach_unknown_checks(
                result, key, spec, skill,
                "Sneck did not read the project folder because it was not found",
                include_listing,
            )
        project_outside = bool(allowed) and not under_any(allowed, resolved_project)

    if project_outside:
        # Walk nothing: a caller-chosen tree costs work and reveals its layout (SEC-2, SEC-3).
        result = _result(
            "project-outside-managed-roots",
            consumer=key,
            label=spec["label"],
            source=spec["source"],
            policy=spec["policy"],
            project=None,
            project_supplied=True,
            skill=skill,
            skills={},
            skill_count=0,
            tiers=[],
            notes=_notes(spec),
            warnings=[
                "the requested project is outside this manager's data directory, "
                "so it was not walked and its paths are not reported",
                REDACTION_NOTE,
            ],
            unobservable_tiers=[],
            paths_redacted=True,
        )
        return _attach_unknown_checks(
            result, key, spec, skill,
            "Sneck did not read this project folder because it is outside the folders "
            "this page may read",
            include_listing,
        )

    budget = {
        "allowed_roots": allowed,
        "link_roots": _link_roots(resolved_project),
        "instances": 0,
        "truncated": False,
        "entries": 0,
        "walk_truncated": False,
        "physical_roots": set(),
    }
    tiers = _build_tiers(spec, resolved_project, budget)
    policy = spec["policy"]
    outcome = POLICY_OUTCOMES[policy]
    both_load = _both_load(spec, resolved_project, budget)
    scan_complete = _named_lookup_state(skill, spec, resolved_project, tiers, both_load, budget)

    names = sorted(
        {
            str(item["name"])
            for tier in tiers
            for item in tier["loadable"] + tier["skipped"]
            if item.get("name")
        }
        | set(both_load)
    )
    if skill is not None:
        names = [name for name in names if name == skill]
        both_load = {name: value for name, value in both_load.items() if name == skill}

    reason = {
        "no-merge": "Codex documents an explicit no-merge policy: same-name skills "
        "do not merge and both can appear in selectors, so no winner is elected",
        "undocumented": f"{spec['label']} documents no same-name order across these "
        "roots, so no winner is elected",
    }.get(policy, "")

    skills: dict[str, dict] = {}
    for name in names:
        if policy == "ordered":
            entry = _resolve_ordered(name, tiers)
        else:
            entry = _resolve_without_winner(name, tiers, outcome, reason)
        entry["also_loads"] = both_load.get(name, [])
        entry["also_loads_reason"] = (
            str(spec["both_load"]["reason"]) if both_load.get(name) else None
        )
        if entry["resolution"] == "no-instances" and entry["also_loads"]:
            entry.update({
                "resolution": "both-load-only",
                "candidates": list(entry["also_loads"]),
                "reason": f"no documented tier holds '{name}'; the nested copy "
                "loads through the documented both-load rule, so no ordered "
                "winner is elected",
            })
        elif entry["resolution"] == "no-instances" and name in _skipped_names(tiers):
            entry["reason"] += _skipped_note(tiers, name)
        skills[name] = entry

    warnings = _facade_warnings(spec, budget)
    for tier in tiers:
        if not tier["path_known"]:
            warnings.append(
                f"tier '{tier['id']}' is documented but has no readable path in this "
                "facade; a lower-tier winner may be provisional"
            )
    warnings.extend(_scan_warnings(budget))

    report = _result(
        _overall(policy, skills),
        consumer=key,
        label=spec["label"],
        source=spec["source"],
        policy=policy,
        project=str(resolved_project) if resolved_project else None,
        project_supplied=project is not None,
        skill=skill,
        skills=skills,
        skill_count=len(skills),
        tiers=[_tier_report(tier) for tier in tiers],
        notes=_notes(spec),
        warnings=warnings,
        unobservable_tiers=[tier["id"] for tier in tiers if not tier["path_known"]],
    )
    report.update(_config_observations(key, resolved_project, report))
    report = _attach_checks(
        report, key, spec, resolved_project, skill, include_listing,
        budget.get("facade_instances"), scan_complete,
    )
    if not allowed:
        return report
    report, changed = _redact_report(report, allowed)
    if changed:
        report["paths_redacted"] = True
        report["warnings"] = list(report.get("warnings") or []) + [REDACTION_NOTE]
    return report
