"""One ordered walk of a skill folder, shared by the registry and source-lock manifests."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from pathlib import Path


def sorted_tree(root: Path, key: Callable[[Path], Any],
                keep: Callable[[Path], bool]) -> list[Path]:
    """Entries under *root* passing *keep*, ordered by *key*.

    Key on text or parts, never ``Path``: Windows sorts those case-insensitively,
    changing digests. *keep* runs during the walk, bounding memory.
    """
    return sorted((path for path in root.rglob("*") if keep(path)), key=key)
