"""Reads from checked regular-file descriptors."""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Callable
from pathlib import Path


class FileTooLarge(ValueError):
    """The file contains more bytes than the caller permits."""


class NotRegularFile(ValueError):
    """The opened object is not a regular file."""


class SymlinkNotAllowed(ValueError):
    """The caller forbids following a final symlink."""


def _verify_identity(path: Path, before, opened) -> None:
    after = os.lstat(path)
    if stat.S_ISLNK(after.st_mode):
        raise SymlinkNotAllowed(str(path))
    identities = [(getattr(item, "st_dev", None), getattr(item, "st_ino", None))
                  for item in (before, opened, after)]
    if any(dev is None or not ino for dev, ino in identities) or len(set(identities)) != 1:
        raise OSError(getattr(errno, "ESTALE", errno.EIO),
                      "file identity changed or is unavailable", str(path))


def read_bounded(descriptor: int, limit: int, path: Path) -> bytes:
    chunks = []
    remaining = limit + 1
    while remaining:
        chunk = os.read(descriptor, remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    data = b"".join(chunks)
    if len(data) > limit:
        raise FileTooLarge(str(path))
    return data


def file_revision(info: os.stat_result | None) -> list[int] | None:
    """Identify the regular file published by a same-filesystem rename."""
    if info is None or not stat.S_ISREG(info.st_mode) or not info.st_ino:
        return None
    return [info.st_dev, info.st_ino, info.st_mtime_ns]


def read_regular_file(path: Path, limit: int, *, follow_symlinks: bool = True) -> bytes:
    data, _ = read_regular_file_with_stat(path, limit, follow_symlinks=follow_symlinks)
    return data


def read_regular_file_with_stat(
    path: Path, limit: int, *, follow_symlinks: bool = True,
) -> tuple[bytes, os.stat_result]:
    """Read at most ``limit + 1`` bytes; reject non-regular or oversized files.

    Without O_NOFOLLOW, path identity is compared before and after opening.
    """
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    verify_identity = not follow_symlinks and not nofollow
    if not follow_symlinks and nofollow:
        flags |= nofollow
    if verify_identity:
        before = os.lstat(path)
        if stat.S_ISLNK(before.st_mode):
            raise SymlinkNotAllowed(str(path))
        if not stat.S_ISREG(before.st_mode):
            raise NotRegularFile(str(path))
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        if not follow_symlinks and exc.errno == errno.ELOOP:
            raise SymlinkNotAllowed(str(path)) from exc
        raise
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise NotRegularFile(str(path))
        if verify_identity:
            _verify_identity(path, before, opened)
        return read_bounded(descriptor, limit, path), opened
    finally:
        os.close(descriptor)


def _regular_file_opener(path: str, flags: int) -> int:
    """An ``open()`` opener that never waits for a pipe's writer."""
    descriptor = os.open(path, flags | getattr(os, "O_NONBLOCK", 0))
    try:
        mode = os.fstat(descriptor).st_mode
        # ``open()`` refuses a folder itself, with its usual error.
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise OSError(errno.EINVAL, "Not a regular file", str(path))
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def read_whole_regular_file(path: Path | str) -> bytes:
    """Read a file of any size, following links; every refusal is an ``OSError``."""
    with open(path, "rb", buffering=0, opener=_regular_file_opener) as handle:
        return handle.read()


def read_child_file(
    directory_fd: int, name: str, limit: int, path: Path,
) -> tuple[bytes, os.stat_result]:
    """Never follows a link; a missing child or final symlink raises ``OSError``.

    ``path`` is only shown in refusals.
    """
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(name, flags, dir_fd=directory_fd)
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise NotRegularFile(str(path))
        return read_bounded(descriptor, limit, path), opened
    finally:
        os.close(descriptor)


def open_directory(path: Path) -> int:
    """Open an absolute directory, refusing a link at every component."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    descriptor = os.open(path.anchor, flags)
    try:
        for component in path.parts[1:]:
            child = os.open(component, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def unique_keys(fail: Callable[[], Exception]):
    def collect(pairs: list) -> dict:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise fail()
        return result
    return collect
