"""Centralized path resolution for Sneck.

Data base order: $SNECK_DATA, $XDG_DATA_HOME, ~/.local/share. The library is the
``sneck`` folder there. One made by an earlier release is moved to that name once
(see :mod:`sneck.earlier_names`).
"""

from __future__ import annotations

import os
from pathlib import Path

from . import earlier_names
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
MANAGER_DIR = "sneck"


def data_override() -> str | None:
    """The explicit data-base override."""
    for name in (DATA_ENV, earlier_names.DATA_ENV):
        value = os.environ.get(name)
        if value and value.strip():
            return value
    return None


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
    manager = earlier_names.adopt_library(selected / MANAGER_DIR)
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
