"""Small trust checks for executables discovered from ``PATH``.

The developer browser harness and optional desktop launcher execute programs
selected through the caller's environment. A PATH entry must therefore point
to a real executable whose file and containing directories are not writable by
another Unix user. On Windows, the POSIX ownership bits do not describe the
effective ACL, so the portable regular-file/executable checks remain in force
and the platform's normal executable policy applies.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path
from typing import Callable


def _inspect(path: str | os.PathLike[str] | None) -> tuple[str | None, str | None]:
    """Return ``(resolved, None)`` when the trust checks pass, else ``(None, reason)``."""
    if not path:
        return None, "rejected: no path"
    try:
        resolved = Path(path).expanduser().resolve(strict=True)
        file_info = resolved.stat()
    except (OSError, RuntimeError, ValueError) as exc:
        return None, f"rejected: {path} is not stat-able: {exc}"
    if not stat.S_ISREG(file_info.st_mode) or not os.access(resolved, os.X_OK):
        return None, "rejected: not a regular executable file"
    if os.name == "nt":
        return str(resolved), None

    trusted_uids = {os.getuid(), 0}
    if file_info.st_uid not in trusted_uids:
        return None, f"rejected: uid {file_info.st_uid} is not this user or root"
    if file_info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        return None, "rejected: the file is group/world writable"
    for parent in resolved.parents:
        try:
            directory_info = parent.stat()
        except OSError:
            return None, f"rejected: {parent} is not stat-able"
        if not stat.S_ISDIR(directory_info.st_mode):
            return None, f"rejected: {parent} is not a directory"
        if directory_info.st_uid not in trusted_uids:
            return None, f"rejected: {parent} is owned by uid {directory_info.st_uid}"
        writable_by_others = directory_info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
        if writable_by_others and not directory_info.st_mode & stat.S_ISVTX:
            return None, (f"rejected: {parent} is group/world writable "
                          f"(mode {oct(directory_info.st_mode & 0o777)})")
    return str(resolved), None


def _trusted_path(path: str | os.PathLike[str] | None) -> str | None:
    """Return a resolved executable path only when its trust checks pass."""
    return _inspect(path)[0]


def untrusted_reason(path: str | os.PathLike[str] | None) -> str | None:
    """Say why *path* fails the trust checks, or ``None`` when it passes."""
    return _inspect(path)[1]


def trusted_executable(
    name: str, *, which: Callable[[str], str | None] = shutil.which
) -> str | None:
    """Return the first trusted PATH match for *name*.

    The standard ``which`` API returns only one result. When it is the real
    :func:`shutil.which`, inspect every POSIX PATH entry so an unsafe earlier
    match is skipped rather than executed or allowed to mask a safe one. A
    custom resolver remains a single-candidate seam for callers and tests.
    """
    if which is shutil.which and os.name != "nt":
        for directory in os.get_exec_path():
            candidate = Path(directory or ".") / name
            trusted = _trusted_path(candidate)
            if trusted:
                return trusted
        return None
    try:
        candidate = which(name)
    except (OSError, ValueError):
        return None
    return _trusted_path(candidate)
