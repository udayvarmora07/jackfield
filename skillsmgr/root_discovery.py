"""Internal root discovery and observation helpers for scope adapters."""

from __future__ import annotations

import os
from pathlib import Path, PurePath
from typing import NamedTuple

from .agents import AGENTS


def resolved_root(scope) -> Path:
    """Return the physical root identity used for deduplication."""
    return scope.base.expanduser().resolve()


def unique_physical_scopes(scopes: list) -> list:
    """Keep the first descriptor for each resolved physical root."""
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
    """*path* with the home folder shown as ``~`` and ``/`` as the separator."""
    if not home:
        return str(path)
    where, base = PurePath(path) if isinstance(path, str) else path, PurePath(home) if isinstance(home, str) else home
    if not where.is_relative_to(base):
        return str(path)
    relative = where.relative_to(base)
    return "~/" + relative.as_posix() if relative.parts else "~"


def availability(scope) -> str:
    """Classify a root as writable, read-only, missing, or unsupported."""
    if not scope.supported:
        return "unsupported"
    if not scope.base.is_dir():
        return "missing"
    if not scope.writable or not os.access(scope.base, os.W_OK):
        return "read-only"
    return "writable"


def annotate_instance_states(records: list[dict]) -> list[dict]:
    """Add observed states without making precedence/effective-state claims."""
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
            # SCOPE-14: this name fails the canonical rule, so no name-addressed
            # operation can reach it.  Say so instead of letting the UI offer a
            # row that errors the moment it is clicked.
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
    """Return project-local scope descriptors and discovery capabilities."""
    specs = tuple(
        ProjectScope(f"Project {agent.project_dir}", f"{agent.project_dir}/skills",
                     agent.recursive, consumer)
        for consumer, agent in AGENTS.items() if agent.project_dir)
    return specs + (ProjectScope("Project skills", "skills", False, None),)
