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
from .names import require_skill_name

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
    """A snapshot is ``<scope>/<name>/<id>.md`` beneath this."""
    return Path(data_dir) / "snapshots"


def stale_snapshots(data_dir: Path) -> list[str]:
    """Files not following the layout, relative to *data_dir*."""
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
    require_skill_name(name)


def _age(snapshot_id: str) -> tuple[str, int]:
    """The second written in, then the ``-N`` collision number within it."""
    return snapshot_id[:19], int(snapshot_id[19:].lstrip("Z-") or 0)


def _oldest_first(snap_dir: Path) -> list[Path]:
    return sorted(
        (p for p in snap_dir.glob("*.md") if SNAPSHOT_ID_RE.fullmatch(p.stem)),
        key=lambda p: _age(p.stem),
    )


def write_snapshot(data_dir: Path, scope: str, name: str, text: str) -> str:
    """Retains only the newest five."""
    return write_snapshot_bytes(data_dir, scope, name, text.encode("utf-8"))


def write_snapshot_bytes(data_dir: Path, scope: str, name: str, content: bytes) -> str:
    _check_snapshot_target(scope, name)
    snap_dir = path_safety.contained_path(snapshots_root(data_dir), scope, name)
    snap_dir.mkdir(parents=True, exist_ok=True)
    with mutation_lock(snap_dir):
        now = stamp()
        # Never reuse a number that pruning freed: it would sort as the oldest.
        taken = [_age(p.stem)[1] for p in _oldest_first(snap_dir) if p.stem.startswith(now)]
        snap_id = f"{now}-{max(taken) + 1}" if taken else now
        snapshot_path = path_safety.contained_path(snap_dir, f"{snap_id}.md")
        atomic_write_text(snapshot_path, content.decode("latin-1"), encoding="latin-1")
        files = _oldest_first(snap_dir)
        while len(files) > SNAPSHOT_KEEP:
            files.pop(0).unlink()
    return snap_id


def list_snapshots(data_dir: Path, scope: str, name: str) -> list[str]:
    """Newest first."""
    _check_snapshot_target(scope, name)
    snap_dir = path_safety.contained_path(snapshots_root(data_dir), scope, name)
    if not snap_dir.is_dir():
        return []
    return [p.stem for p in reversed(_oldest_first(snap_dir))]


def read_snapshot(data_dir: Path, scope: str, name: str, snapshot: str) -> str:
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
    """Check the expectation, snapshot, and return the current text for rollback.

    The caller holds the locks.
    """
    current = read_skill_text_strict(document, subject=subject)
    check_edit_target(document, current, expected)
    write_snapshot(data_dir, scope, name, current)
    return current
