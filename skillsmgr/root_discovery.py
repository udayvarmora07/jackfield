"""Internal root discovery and observation helpers for scope adapters."""

from __future__ import annotations

import os
from pathlib import Path, PurePath
from typing import NamedTuple

from .agents import AGENTS


def resolved_root(scope) -> Path:
    # realpath, unlike Path.resolve before 3.13, does not raise for a link loop.
    return Path(os.path.realpath(scope.base.expanduser()))


def unique_physical_scopes(scopes: list) -> list:
    seen: set[Path] = set()
    unique: list = []
    for scope in scopes:
        root = resolved_root(scope)
        if root in seen:
            continue
        seen.add(root)
        unique.append(scope)
    return unique


def home_label(path: str | PurePath, home: str | PurePath | None) -> str:
    if not home:
        return str(path)
    where, base = PurePath(path) if isinstance(path, str) else path, PurePath(home) if isinstance(home, str) else home
    if not where.is_relative_to(base):
        return str(path)
    relative = where.relative_to(base)
    return "~/" + relative.as_posix() if relative.parts else "~"


def cannot_open(folder: Path) -> bool:
    """Something is there but cannot be listed (locked, or a link loop); ``isdir`` calls that absent."""
    try:
        with os.scandir(folder):
            return False
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True


def availability(scope) -> str:
    if not scope.supported:
        return "unsupported"
    if not os.path.isdir(scope.base):
        return "missing"
    if not scope.writable or not os.access(scope.base, os.W_OK | os.X_OK):
        return "read-only"
    return "writable"


def annotate_instance_states(records: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for record in records:
        groups.setdefault(record["name"], []).append(record)
    for record in records:
        group = groups[record["name"]]
        states: list[str] = []
        if record.get("malformed"):
            states.append("invalid")
        if record.get("disabled"):
            states.append("disabled")
        if record.get("addressable") is False:
            # SCOPE-14: no name-addressed operation can reach this name, so the UI must not
            # offer a row that errors when clicked.
            states.append("unaddressable")
        if len(group) > 1:
            states.append("duplicated")
            descriptions = {(item.get("description") or "").strip() for item in group}
            if len(descriptions) > 1:
                states.append("divergent")
        if record.get("consumer") is None and record.get("scope") != "global":
            states.append("unmanaged")
        if not states:
            states.append("active")
        record["instance_states"] = states
        record["instance_state"] = states[0]
        record["effective_state"] = "unresolved"
    return records


class ProjectScope(NamedTuple):
    label: str
    rel: str
    recursive: bool
    consumer: str | None


def project_scope_specs() -> tuple[ProjectScope, ...]:
    specs = tuple(
        ProjectScope(f"Project {agent.project_dir}", f"{agent.project_dir}/skills",
                     agent.recursive, consumer)
        for consumer, agent in AGENTS.items() if agent.project_dir)
    return specs + (ProjectScope("Project skills", "skills", False, None),)
