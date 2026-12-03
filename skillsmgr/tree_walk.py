"""One ordered walk of a skill folder, shared by the registry and source-lock manifests."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path


def sorted_tree(root: Path, key: Callable[[Path], object],
                keep: Callable[[Path], bool]) -> list[Path]:
    """Return the entries under *root* that pass *keep*, ordered by *key*.

    Order the key on text or path parts, never on the ``Path`` objects:
    sorting those is case-insensitive on Windows, which would give the same
    tree a different digest there.  *keep* runs while walking, so entries a
    caller ignores are never held in memory.
    """
    return sorted((path for path in root.rglob("*") if keep(path)), key=key)
