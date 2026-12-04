"""Pre-write snapshots of a skill document, per scope: write, list, read.

Scope-agnostic: global and agent-scope edits keep their last ``SNAPSHOT_KEEP``
versions under ``<data>/snapshots/<scope>/<name>/``.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import path_safety
from .atomic_io import atomic_write_text, mutation_lock
from .clock import SNAPSHOT_ID_RE, stamp
from .documents import check_edit_target, read_skill_text_strict
from .errors import StoreError
from .names import validate_skill_name

__all__ = [
    "SNAPSHOT_KEEP",
    "begin_document_restore",
    "list_snapshots",
    "read_snapshot",
    "snapshots_root",
    "stale_snapshots",
    "write_snapshot",
    "write_snapshot_bytes",
]

SNAPSHOT_KEEP = 5
_SCOPE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def snapshots_root(data_dir: Path) -> Path:
    """``<data>/snapshots``; a snapshot is ``<scope>/<name>/<id>.md`` beneath it."""
    return Path(data_dir) / "snapshots"


def stale_snapshots(data_dir: Path) -> list[str]:
    """Files under the snapshots folder that do not follow the layout, relative to *data_dir*."""
    root = snapshots_root(data_dir)
    if not root.is_dir():
        return []
    return sorted(
        str(path.relative_to(data_dir))
        for path in root.rglob("*")
        if path.is_file()
        and (
            path.suffix != ".md"
            or not SNAPSHOT_ID_RE.fullmatch(path.stem)
            or len(path.relative_to(root).parts) != 3
        )
    )


def _check_snapshot_target(scope: str, name: str) -> None:
    if not _SCOPE_ID_RE.fullmatch(scope) or scope in (".", ".."):
        raise StoreError(f"invalid scope {scope!r}")
    try:
        validate_skill_name(name)
    except ValueError as exc:
        raise StoreError(str(exc)) from exc


def write_snapshot(data_dir: Path, scope: str, name: str, text: str) -> str:
    """Save pre-write skill content and retain only the newest five snapshots."""
    return write_snapshot_bytes(data_dir, scope, name, text.encode("utf-8"))


def write_snapshot_bytes(data_dir: Path, scope: str, name: str, content: bytes) -> str:
    """Preserve exact bytes in the ordinary snapshot location."""
    _check_snapshot_target(scope, name)
    snap_dir = path_safety.contained_path(snapshots_root(data_dir), scope, name)
    snap_dir.mkdir(parents=True, exist_ok=True)
    with mutation_lock(snap_dir):
        snapshot_path = path_safety.unique_child(snap_dir, stamp(), ".md")
        snap_id = snapshot_path.stem
        atomic_write_text(snapshot_path, content.decode("latin-1"), encoding="latin-1")
        files = sorted(snap_dir.glob("*.md"), key=lambda p: p.name)
        while len(files) > SNAPSHOT_KEEP:
            files.pop(0).unlink()
    return snap_id


def list_snapshots(data_dir: Path, scope: str, name: str) -> list[str]:
    """Return valid snapshot ids for a skill, newest first."""
    _check_snapshot_target(scope, name)
    snap_dir = path_safety.contained_path(snapshots_root(data_dir), scope, name)
    if not snap_dir.is_dir():
        return []
    return sorted(
        (p.stem for p in snap_dir.glob("*.md") if SNAPSHOT_ID_RE.fullmatch(p.stem)),
        reverse=True,
    )


def read_snapshot(data_dir: Path, scope: str, name: str, snapshot: str) -> str:
    """Read a validated snapshot id for a skill."""
    _check_snapshot_target(scope, name)
    if not SNAPSHOT_ID_RE.fullmatch(snapshot):
        raise StoreError(f"invalid snapshot id {snapshot!r}")
    path = path_safety.contained_path(snapshots_root(data_dir), scope, name, f"{snapshot}.md")
    if not path.is_file():
        raise StoreError(f"no snapshot {snapshot!r} for '{name}' in scope '{scope}'")

    return read_skill_text_strict(path, subject=f"snapshot {snapshot!r} for '{name}'")


def begin_document_restore(
    document: Path, data_dir: Path, scope: str, name: str, *, subject: str,
    expected: tuple[str, str] | None,
) -> str:
    """Read the live document, check the caller's expectation, snapshot it.

    The shared first half of a snapshot restore (global and agent scopes);
    returns the current text so the caller can write the restored content and
    roll back to it.  The caller holds the locks.
    """
    current = read_skill_text_strict(document, subject=subject)
    check_edit_target(document, current, expected)
    write_snapshot(data_dir, scope, name, current)
    return current
