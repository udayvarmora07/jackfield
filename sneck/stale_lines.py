"""Instruction lines that name a file, script or make target the project no longer has.

A stale command costs extra tool calls and never errors (arXiv 2611.09802).
No model is used. A line is reported only when the project itself contradicts
it, so an unclear case stays silent: examples, files a task will create, files
Git ignores and folders the project does not have are left out.
"""
from __future__ import annotations

import json
import os
import re
from fnmatch import fnmatchcase
from functools import cached_property
from pathlib import Path

from . import file_reads

MAX_FILE_BYTES = 256 * 1024
MAX_STALE = 200
MAX_QUOTE = 400
MAX_WALK = 50_000
MAX_MANIFESTS = 200
_SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".tox"})

_LINES = re.compile(r"\r\n|\n|\r")
_CODE_SPAN = re.compile(r"`([^`\n]{2,200})`")
_PATH_REF = re.compile(r"^@?(?:\./)?([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+/?)$")
# A lone document or settings name ("SKILL.md", "mcp.json") is usually a kind of file, not one file.
_NAME_REF = re.compile(r"^@?(?:\./)?([A-Za-z0-9_-]+\.(?:py|js|ts|sh))$")
# Only forms that must be a script: `yarn eslint` or `bun run x.ts` can run a program or a file.
_SCRIPT_REF = re.compile(r"^(?:(?:npm|pnpm|yarn|bun)\s+run|(?:npm|pnpm|yarn)(?=\s+(?:test|start)(?:\s|$)))"
                         r"\s+([A-Za-z0-9][A-Za-z0-9:_-]*)(?=\s|$)")
_MAKE_REF = re.compile(r"^make\s+([A-Za-z0-9_][A-Za-z0-9_.-]*)(?=\s|$)")
_PY_REF = re.compile(r"^python3?\s+([A-Za-z0-9_./-]+\.py)(?=\s|$)")
_MAKEFILES = ("Makefile", "makefile", "GNUmakefile")

_NOT_A_CLAIM = re.compile(r"\be\.g\b|\bfor example\b|\bfor instance\b|\bexamples?\b|\bsuch as\b|\bno longer\b|"
                          r"\b(?:was|were|been|got) (?:removed|deleted|renamed|moved)\b|"
                          r"\b(?:if|when|where) (?:it |they )?(?:exists?|present)\b|\boptional", re.I)
# Files a task makes, and files an agent is told to leave alone, may be absent for good reason.
_MAY_BE_ABSENT = re.compile(r"\b(?:creat|generat|sav|stor|produc)(?:e|es|ed|ing)\b|\bwrit(?:e|es|ten) (?:it |them )?(?:to|in)\b|"
                         r"\boutputs?\b|\b(?:never|do not|don.t) (?:touch|commit|edit|modify|change|read|open)\b", re.I)
_NEGATED = re.compile(r"\b(?:not|never|instead of|rather than)\s+$", re.I)
_PLACEHOLDER = re.compile(r"YYYY|XXX|\bfoo\b|\bexample\b|\bmy-|(?:kebab|camel|pascal|snake)[-_]?case", re.I)


def _read(path: Path) -> str | None:
    try:
        return file_reads.read_regular_file(path, MAX_FILE_BYTES, follow_symlinks=False).decode("utf-8")
    except (OSError, ValueError, UnicodeError):
        return None


class ProjectFacts:
    """What one project holds, read at most once and only when a line needs it."""

    def __init__(self, project: Path, max_entries: int = MAX_WALK):
        self.project = project
        self.max_entries = max_entries
        self.entries = 0
        self.complete = True
        self._ignore_rules: dict[str, list[str]] = {}

    @cached_property
    def places(self) -> dict[str, list[str]]:
        """File and folder name -> project paths; ``complete`` says whether all were seen."""
        found: dict[str, list[str]] = {}
        for root, dirs, files in os.walk(self.project, onerror=self._unreadable):
            dirs[:] = [name for name in dirs if name not in _SKIP_DIRS]
            self.entries += len(files) + len(dirs)
            if self.entries > self.max_entries:
                self.complete = False
                break
            base = Path(root).relative_to(self.project).as_posix()
            for name in (*dirs, *files):
                found.setdefault(name, []).append(name if base == "." else f"{base}/{name}")
        return found

    @cached_property
    def stems(self) -> dict[str, list[str]]:
        """Name without its extension -> project paths, for lines that leave the extension out."""
        found: dict[str, list[str]] = {}
        for name, paths in self.places.items():
            found.setdefault(name.rpartition(".")[0], []).extend(paths)
        return found

    def _unreadable(self, _error: OSError) -> None:
        self.complete = False

    def _merged(self, names: tuple, parse) -> set | None:
        """What *parse* finds in every file with one of these names; None when one stays unknown."""
        paths = [path for name in names for path in self.places.get(name, [])]
        if not self.complete or len(paths) > MAX_MANIFESTS:
            return None
        merged: set = set()
        for path in paths:
            text = _read(self.project / path)
            found = None if text is None else parse(text)
            if found is None:
                return None
            merged |= found
        return merged

    @cached_property
    def scripts(self) -> set | None:
        """Script names of every package.json; None when they are not all known."""
        names = self._merged(("package.json",), _package_names)
        # `npm start` runs server.js when no script is named.
        return names | {"start"} if names is not None and self.has("server.js") else names

    @cached_property
    def targets(self) -> set | None:
        """Targets of every makefile; None when they are not all known."""
        return self._merged(_MAKEFILES, _make_targets)

    def has(self, *names: str) -> bool:
        return any(name in self.places for name in names)

    def holds(self, path: str) -> bool:
        """The path exists below some folder of the project, also when written without its extension."""
        name = path.rpartition("/")[2]
        return any(f"/{place}".endswith(f"/{path}") for place in self.places.get(name, [])) or any(
            f"/{place.rpartition('.')[0]}".endswith(f"/{path}") for place in self.stems.get(name, []))

    def ignored(self, path: str) -> bool:
        """A .gitignore in the project names the path or a folder above it."""
        parts = path.split("/")
        return any(self._ignored_from("/".join(parts[:depth]), parts[depth:]) for depth in range(len(parts)))

    def _ignored_from(self, folder: str, parts: list[str]) -> bool:
        if folder not in self._ignore_rules:
            lines = [line.strip() for line in (_read(self.project / folder / ".gitignore") or "").splitlines()]
            self._ignore_rules[folder] = [line.strip("/") for line in lines if line and line[0] not in "#!"]
        places = {*parts, *("/".join(parts[:end]) for end in range(1, len(parts) + 1))}
        return any(fnmatchcase(place, rule) for rule in self._ignore_rules[folder] for place in places)


def _make_targets(text: str) -> set | None:
    """None when an include, a pattern rule or a variable could add targets."""
    found: set = set()
    for line in text.splitlines():
        head, colon, rest = line.partition(":")
        if line.lstrip("-s").startswith("include "):
            return None
        if not colon or line[0] in "\t#" or rest.startswith(("=", ":=")) or "=" in head:
            continue
        if "%" in head or "$" in head:
            return None
        found.update(head.split())
    return found


def _package_names(text: str) -> set | None:
    """Script and dependency names; `yarn run eslint` runs a dependency."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    tables = [data.get(key) for key in ("scripts", "dependencies", "devDependencies")] if isinstance(data, dict) else []
    return {name for table in tables if isinstance(table, dict) for name in table}


def _inside(project: Path, relative: str) -> Path | None:
    parts = Path(relative).parts
    if not parts or Path(relative).is_absolute() or any(set(part) == {"."} for part in parts):
        return None
    try:
        target = (project / relative).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    return target if target.is_relative_to(project) else None


def _command_reason(facts: ProjectFacts, span: str) -> str | None:
    script = _SCRIPT_REF.match(span)
    if script:
        scripts = facts.scripts
        if scripts is None or script.group(1) in scripts:
            return None
        return (f"package.json has no {script.group(1)!r} script" if facts.has("package.json")
                else "the project has no readable package.json")
    make = _MAKE_REF.match(span)
    if not make:
        return None
    targets = facts.targets
    if targets is None or make.group(1) in targets:
        return None
    return (f"the Makefile has no {make.group(1)!r} target" if facts.has(*_MAKEFILES)
            else "the project has no readable Makefile")


def _missing(facts: ProjectFacts, path: str) -> bool:
    """The path is absent and nothing suggests it is expected to be."""
    target = _inside(facts.project, path)
    # Path.exists raises for a folder nobody may open before Python 3.14.
    if target is None or os.path.exists(target) or _SKIP_DIRS.intersection(path.split("/")):
        return False
    return not facts.ignored(path) and not facts.holds(path) and facts.complete


def _path_reason(facts: ProjectFacts, span: str) -> str | None:
    name = _NAME_REF.match(span)
    if name:
        return "no file with this name in the project" if _missing(facts, name.group(1)) else None
    python = _PY_REF.match(span)
    if python:
        return "not found in the project" if _missing(facts, python.group(1).removeprefix("./")) else None
    named = _PATH_REF.match(span)
    if not named:
        return None
    path = named.group(1).rstrip("/")
    # `origin/main`, `owner/repo` and `text/html` look like paths; a real one starts in a folder the project has.
    top = _inside(facts.project, path.split("/")[0])
    if top is None or not top.is_dir():
        return None
    return "not found in the project" if _missing(facts, path) else None


def _line_reasons(facts: ProjectFacts, line: str) -> list[tuple[str, str]]:
    """``(span, reason)`` for each code span on one line that the project contradicts."""
    spans = list(_CODE_SPAN.finditer(line))
    prose = _CODE_SPAN.sub(" ", line)
    if not spans or _NOT_A_CLAIM.search(prose):
        return []
    may_be_absent = _MAY_BE_ABSENT.search(prose)
    found = []
    for match in spans:
        span = match.group(1).strip()
        if _NEGATED.search(line[max(0, match.start() - 20):match.start()]) or _PLACEHOLDER.search(span):
            continue
        reason = _command_reason(facts, span) or (None if may_be_absent else _path_reason(facts, span))
        if reason:
            found.append((span, reason))
    return found


def stale_in_project(sources: list, project: Path | None) -> list:
    return [] if project is None else stale_references(sources, ProjectFacts(project))


def stale_references(sources: list, facts: ProjectFacts) -> list:
    """Code spans in project instruction files that the project contradicts."""
    found: list = []
    seen: set[str] = set()
    for source in sources:
        # CLAUDE.md is often a link to, or a copy of, AGENTS.md.
        if source.get("layer") != "project" or source["text"] in seen:
            continue
        seen.add(source["text"])
        for number, line in enumerate(_LINES.split(source["text"]), 1):
            found += [{"source": source["label"], "line": number, "quote": line.strip()[:MAX_QUOTE],
                       "reference": span, "reason": reason, "basis": "deterministic"}
                      for span, reason in _line_reasons(facts, line)]
            if len(found) >= MAX_STALE:
                return found[:MAX_STALE]
    return found
