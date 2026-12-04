"""Skill templates: plain ``.md`` files in ``<data>/templates``."""

from __future__ import annotations

from pathlib import Path

from .atomic_io import atomic_write_text, mutation_lock
from .names import NAME_RE, validate_skill_name

__all__ = [
    "TEMPLATE_NAME_RE",
    "DEFAULT_TEMPLATE",
    "list_templates",
    "template_path",
    "read_template",
    "create_template",
]

TEMPLATE_NAME_RE = NAME_RE

DEFAULT_TEMPLATE = """---
name: {name}
description: A concise one-line summary of what this skill does.
metadata:
  category: uncategorized
---

# {name}

Explain what the skill does, when it should be invoked, and how it behaves.
"""


def list_templates(templates_dir: Path) -> list[str]:
    if not templates_dir.is_dir():
        return []
    names = []
    for path in sorted(templates_dir.glob("*.md")):
        if path.is_file():
            names.append(path.stem)
    return names


def template_path(templates_dir: Path, name: str) -> Path:
    validate_skill_name(name)
    return templates_dir / f"{name}.md"


def read_template(templates_dir: Path, name: str) -> str:
    """Raises ``FileNotFoundError``."""
    return template_path(templates_dir, name).read_text(encoding="utf-8")


def create_template(
    templates_dir: Path, name: str, body: str | None = None
) -> Path:
    path = template_path(templates_dir, name)
    # BUG-11: the directory must exist before the lock is taken, or the lock file would be
    # created inside a directory that does not exist yet.
    templates_dir.mkdir(parents=True, exist_ok=True)
    # Full imports share this directory lock so they can restore an entire
    # template set without keeping one advisory descriptor per file open.
    with mutation_lock(templates_dir), mutation_lock(path):
        if path.exists():
            raise FileExistsError(f"template '{name}' already exists")
        content = body if body is not None else DEFAULT_TEMPLATE.format(name=name)
        atomic_write_text(path, content)
    return path
