"""Centralized path resolution for Sneck.

Data base order: $SNECK_DATA (or an earlier name, $JACKFIELD_DATA then
$SKILLS_MANAGER_DATA), $XDG_DATA_HOME, ~/.local/share. A library under an earlier
name (``jackfield``, then ``skills-manager``) is used in place, never moved,
copied or renamed, when no ``sneck`` one exists.
"""

from __future__ import annotations

import os
from pathlib import Path

from .path_safety import SKILLS_DIRNAME, tighten_private_root, trusted_root


def home_dir() -> Path:
    """Return the home directory, treating an empty ``$HOME`` as unset.

    SCOPE-17: ``HOME=""`` makes ``Path.home()`` return ``/``.
    """
    raw = os.environ.get("HOME")
    if raw is not None and raw.strip():
        return Path(raw).expanduser()
    try:
        import pwd

        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, OSError):  # pragma: no cover - non-POSIX
        return Path.home()


def _absolute(base: Path) -> Path:
    """SCOPE-17: a relative override must not depend on the CWD."""
    return base if base.is_absolute() else (Path.cwd() / base)


DATA_ENV = "SNECK_DATA"
#: Earlier names of the data variable, newest first. They are still read.
LEGACY_DATA_ENVS = ("JACKFIELD_DATA", "SKILLS_MANAGER_DATA")
LEGACY_DATA_ENV = LEGACY_DATA_ENVS[-1]  # the first pre-rename name, kept for importers
MANAGER_DIR = "sneck"
#: Earlier names of the manager directory, newest first. An existing one is used in place.
LEGACY_MANAGER_DIRS = ("jackfield", "skills-manager")
LEGACY_MANAGER_DIR = LEGACY_MANAGER_DIRS[-1]  # the first pre-rename name, kept for importers


def data_override() -> str | None:
    """The explicit data-base override, preferring the current variable name."""
    for name in (DATA_ENV, *LEGACY_DATA_ENVS):
        value = os.environ.get(name)
        if value and value.strip():
            return value
    return None


def _earlier_library(base: Path) -> Path | None:
    """The newest earlier-named library folder under ``base`` that exists, if any."""
    for name in LEGACY_MANAGER_DIRS:
        if os.path.lexists(base / name):
            return base / name
    return None


def _manager_dir(base: Path) -> Path:
    """Pick the manager subdirectory under ``base`` without moving any data.

    ``sneck`` wins when it exists. Otherwise the newest earlier name that exists is
    used where it is, so a library created as ``jackfield`` or ``skills-manager``
    keeps working untouched.
    """
    current = base / MANAGER_DIR
    return current if os.path.lexists(current) else (_earlier_library(base) or current)


def data_dir() -> Path:
    """Return the validated root data directory, creating it if needed."""
    override = data_override()
    if override:
        base = _absolute(Path(override).expanduser())
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        if xdg and xdg.strip():
            base = _absolute(Path(xdg).expanduser())
        else:
            base = home_dir() / ".local" / "share"
    # Validate the base before appending, so ``/`` or ``/tmp`` is rejected even
    # when the manager directory does not exist yet.
    selected = trusted_root(base)
    manager = _manager_dir(selected)
    try:
        return trusted_root(manager)
    except ValueError as exc:
        # Upgrade path for a group/world-writable root; only ever reduces access.
        repaired = tighten_private_root(manager)
        if repaired is not None:
            return trusted_root(repaired)
        raise ValueError(
            f"{exc}\n"
            f"  fix: this directory is only readable and writable by your user.\n"
            f"       run: chmod 700 {manager}\n"
            f"  or point the manager somewhere private, e.g.:\n"
            f"       export SNECK_DATA=$HOME/.local/sneck-data"
        ) from None


def skills_dir() -> Path:
    """Directory holding one subdirectory per installed skill."""
    return data_dir() / SKILLS_DIRNAME
