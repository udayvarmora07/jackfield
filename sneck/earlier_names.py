"""Names Sneck used before, kept in one place so nothing a user already has is lost.

Releases up to 1.0.2 were published under earlier names. Their data folder, index
file, sidecar files, leftovers and backups are found here and moved to the current
names. Nothing else in the package may spell an earlier name.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

#: Data folder names, newest first.
DATA_DIRS = ("jackfield", "skills-manager")
DATA_ENV = "SKILLS_MANAGER_DATA"
DATABASE = "skills-manager.db"
PROVENANCE = ".skillsmgr-provenance.json"
SOURCE_LOCK = ".skillsmgr-source-lock.json"
#: Current sidecar name to the one written before.
SIDECARS = {".sneck-provenance.json": PROVENANCE, ".sneck-source-lock.json": SOURCE_LOCK}
STAGE_MARKER = ".skillsmgr-stage"
BACKUP_MARKER = ".skillsmgr-backup"
TMP_MARKER = ".skillsmgr-tmp"
#: ``app`` value in the manifest of an older backup archive.
ARCHIVE_APP = "skills-mgr"


def adopt_library(current: Path) -> Path:
    """Move an earlier data folder to ``current`` once, and return the folder to use.

    A link stays at the old path, so anything that points into the folder keeps
    working. If the folder cannot be moved, it is used where it is.
    """
    if os.path.lexists(current):
        return current
    for name in DATA_DIRS:
        earlier = current.parent / name
        if not os.path.lexists(earlier):
            continue
        try:
            os.rename(earlier, current)
        except OSError:
            # Another process may have just moved it.
            return current if os.path.lexists(current) else earlier
        try:
            os.symlink(current.name, earlier, target_is_directory=True)
        except OSError:
            pass  # Windows without the right to create links.
        print(f"sneck: moved your library from {earlier} to {current}", file=sys.stderr)
        break
    return current


def adopt_database(current: Path) -> None:
    """Rename an earlier index file to ``current``, keeping its history."""
    earlier = current.with_name(DATABASE)
    if os.path.lexists(current) or earlier.is_symlink() or not earlier.is_file():
        return
    try:
        # Companions first: SQLite finds a journal by the database's name.
        for suffix in ("-journal", "-wal", "-shm"):
            companion = Path(f"{earlier}{suffix}")
            if os.path.lexists(companion):
                os.replace(companion, f"{current}{suffix}")
        os.replace(earlier, current)
    except OSError:
        pass  # The index is rebuilt from the files.


def sidecar(directory: Path, name: str) -> Path:
    """The sidecar to read: ``name``, or its earlier spelling when only that exists."""
    current = directory / name
    if os.path.lexists(current):
        return current
    earlier = directory / SIDECARS[name]
    return earlier if os.path.lexists(earlier) else current


def has_sidecar(directory: str, name: str) -> bool:
    """Whether either spelling exists, without building a ``Path``."""
    return (os.path.lexists(os.path.join(directory, name))
            or os.path.lexists(os.path.join(directory, SIDECARS[name])))


def drop_earlier_sidecar(directory: Path, name: str) -> None:
    """Remove the earlier spelling once ``name`` has been written."""
    try:
        (directory / SIDECARS[name]).unlink(missing_ok=True)
    except OSError:
        pass  # The current file wins on every read.


def earlier_paths(path: Path, root: Path) -> Iterator[Path]:
    """Where ``path``, inside the data folder ``root``, was before the folder moved."""
    try:
        relative = path.relative_to(root)
    except ValueError:
        return
    for name in DATA_DIRS:
        yield root.with_name(name) / relative
