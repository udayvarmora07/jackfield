"""Whole-tree digest that binds a reviewed change to exact names, modes and bytes."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from .errors import StoreError


def _file_digest(entry: Path, total: int) -> tuple[bytes, int]:
    fd = os.open(entry, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise StoreError("batch skill tree contains a non-regular file")
        size = 0
        file_hash = hashlib.sha256()
        while chunk := stream.read(65536):
            size += len(chunk)
            total += len(chunk)
            if size > 4 * 1024 * 1024 or total > 16 * 1024 * 1024:
                raise StoreError("batch skill tree exceeds the size limit")
            file_hash.update(chunk)
        return file_hash.digest(), total


def _entry_mode(info: os.stat_result) -> int:
    # Windows junctions and other reparse points can look like ordinary
    # directories to a walk with followlinks=False.
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise StoreError("batch skill tree contains a symlink or reparse point")
    return info.st_mode


def reviewed_tree_hash(path: object) -> str:
    """Hash at most 256 entries, depth 16, 4 MiB per file and 16 MiB total."""
    root = Path(str(path or ""))
    digest = hashlib.sha256()
    count = total = 0
    try:
        root_mode = _entry_mode(root.lstat())
        if not stat.S_ISDIR(root_mode):
            raise StoreError("batch skill tree is unavailable or a symlink")
        digest.update(stat.S_IMODE(root_mode).to_bytes(2, "big"))
        for base, dirs, files in os.walk(root, followlinks=False, onerror=lambda exc: (_ for _ in ()).throw(exc)):
            dirs.sort()
            files.sort()
            for name in dirs + files:
                entry = Path(base) / name
                relative = entry.relative_to(root)
                count += 1
                if count > 256 or len(relative.parts) > 16:
                    raise StoreError("batch skill tree exceeds the entry or depth limit")
                mode = _entry_mode(entry.lstat())
                encoded = str(relative).encode("utf-8")
                digest.update(len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
                digest.update(stat.S_IMODE(mode).to_bytes(2, "big"))
                if stat.S_ISDIR(mode):
                    digest.update(b"D")
                    continue
                if not stat.S_ISREG(mode):
                    raise StoreError("batch skill tree contains a non-regular file")
                digest.update(b"F")
                file_digest, total = _file_digest(entry, total)
                digest.update(file_digest)
        return digest.hexdigest()
    except (OSError, UnicodeError, ValueError) as exc:
        raise StoreError(f"could not inspect batch skill tree: {exc}") from exc
