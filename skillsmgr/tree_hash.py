"""Digests of a skill folder's tree: what a reviewed change was made against, and what an archive records.

Two families with different framing on purpose: :func:`reviewed_tree_hash` binds a
reviewed change to exact names, modes and bytes under tight size limits;
:func:`tree_content_hash` hashes relative file names and bytes for export manifests.
"""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Iterator
from pathlib import Path

from .errors import StoreError


def _file_digest(entry: Path, total: int, subject: str) -> tuple[bytes, int]:
    fd = os.open(entry, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise StoreError(f"{subject} contains a non-regular file")
        size = 0
        file_hash = hashlib.sha256()
        while chunk := stream.read(65536):
            size += len(chunk)
            total += len(chunk)
            if size > 4 * 1024 * 1024 or total > 16 * 1024 * 1024:
                raise StoreError(f"{subject} exceeds the size limit")
            file_hash.update(chunk)
        return file_hash.digest(), total


def _entry_mode(info: os.stat_result, subject: str) -> int:
    # Windows junctions and other reparse points can look like ordinary
    # directories to a walk with followlinks=False.
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise StoreError(f"{subject} contains a symlink or reparse point")
    return info.st_mode


def reviewed_tree_hash(path: object, *, subject: str = "skill tree") -> str:
    """Hash at most 256 entries, depth 16, 4 MiB per file and 16 MiB total.

    *subject* words the refusals, so each caller's users read their own noun.
    """
    root = Path(str(path or ""))
    digest = hashlib.sha256()
    count = total = 0
    try:
        root_mode = _entry_mode(root.lstat(), subject)
        if not stat.S_ISDIR(root_mode):
            raise StoreError(f"{subject} is unavailable or a symlink")
        digest.update(stat.S_IMODE(root_mode).to_bytes(2, "big"))
        for base, dirs, files in os.walk(root, followlinks=False, onerror=lambda exc: (_ for _ in ()).throw(exc)):
            dirs.sort()
            files.sort()
            for name in dirs + files:
                entry = Path(base) / name
                relative = entry.relative_to(root)
                count += 1
                if count > 256 or len(relative.parts) > 16:
                    raise StoreError(f"{subject} exceeds the entry or depth limit")
                mode = _entry_mode(entry.lstat(), subject)
                encoded = str(relative).encode("utf-8")
                digest.update(len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
                digest.update(stat.S_IMODE(mode).to_bytes(2, "big"))
                if stat.S_ISDIR(mode):
                    digest.update(b"D")
                    continue
                if not stat.S_ISREG(mode):
                    raise StoreError(f"{subject} contains a non-regular file")
                digest.update(b"F")
                file_digest, total = _file_digest(entry, total, subject)
                digest.update(file_digest)
        return digest.hexdigest()
    except (OSError, UnicodeError, ValueError) as exc:
        raise StoreError(f"could not inspect {subject}: {exc}") from exc


def regular_tree_files(root: Path, *, exclude: frozenset[str] = frozenset()) -> Iterator[Path]:
    """Yield regular files in tree-hash order, skipping links and excluded names."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = [
            name for name in sorted(dirnames)
            if name not in exclude and not (current / name).is_symlink()
        ]
        for name in sorted(filenames):
            path = current / name
            if name not in exclude and not path.is_symlink() and path.is_file():
                yield path


def strict_regular_tree_files(root: Path, *, exclude: frozenset[str]) -> Iterator[Path]:
    """Yield files in the same order, propagating directory and metadata errors."""
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            children = sorted(entries, key=lambda entry: entry.name)
        directories = []
        for child in children:
            if child.name in exclude:
                continue
            mode = child.stat(follow_symlinks=False).st_mode
            if stat.S_ISREG(mode):
                yield Path(child.path)
            elif stat.S_ISDIR(mode):
                directories.append(Path(child.path))
        pending.extend(reversed(directories))


def tree_content_hash(
    root: Path, *, separator: str = "/", exclude: frozenset[str] = frozenset()
) -> str:
    """Hash relative file names and bytes for a directory tree.

    Only regular, non-symlink files are hashed, and symlinked directories are
    never descended into (STORE-9). Excluded names are skipped at every depth.

    ``separator="\\"`` reproduces the digest Windows builds before 2026-11-20
    wrote into export manifests (``str(relative)`` used the OS separator); it
    exists only so :func:`tree_hash_matches` can verify those archives.
    """
    _require_separator(separator)
    digest = hashlib.sha256()
    root = Path(root)
    for path in regular_tree_files(root, exclude=exclude):
        _digest_member(digest, root, path, separator)
    return digest.hexdigest()


def _require_separator(separator: str) -> None:
    if separator not in ("/", "\\"):
        raise ValueError("separator must be '/' or '\\'")


def tree_hash_matches(root: Path, expected: str) -> bool:
    """True when *root* hashes to *expected* in the current or legacy form.

    The current form joins relative names with ``/`` on every OS.  An archive
    a Windows build exported before that change carries the ``\\`` form, and
    it described the same bytes, so it is accepted too -- the bytes are still
    fully hashed, only the name spelling differs.  Top-level files hash the
    same either way, so the second walk runs only for nested trees that missed.
    """
    if tree_content_hash(root) == expected:
        return True
    return tree_content_hash(root, separator="\\") == expected


def _digest_member(digest, root: Path, path: Path, separator: str = "/") -> None:
    """Add one regular file's name and bytes to ``digest``, streamed.

    Chunked reads give the same digest as hashing the whole file at once,
    without holding a large file in memory.
    """
    digest.update(separator.join(path.relative_to(root).parts).encode("utf-8"))
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
