"""Root-containment primitives for filesystem-derived paths."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from . import earlier_names
from .clock import trash_stamp
from .errors import StoreError
from .names import validate_skill_name


def fchmod_private(fd: int) -> None:
    """Make a descriptor owner-only; Windows has no ``os.fchmod`` and does not need it."""
    fchmod = getattr(os, "fchmod", None)
    if fchmod is not None:
        fchmod(fd, 0o600)


def canonical_mkdtemp(prefix: str) -> Path:
    """``tempfile.mkdtemp`` returning the canonical path.

    macOS ``$TMPDIR`` sits behind the ``/var`` symlink, which staging code
    refuses.
    """
    return Path(tempfile.mkdtemp(prefix=prefix)).resolve()


@contextmanager
def canonical_temporary_directory(prefix: str) -> Iterator[Path]:
    path = canonical_mkdtemp(prefix)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def mkdir_private(path: Path) -> Path:
    target = Path(path)
    missing: list[Path] = []
    current = target
    while not current.exists():
        missing.append(current)
        parent = current.parent
        if parent == current:
            break
        current = parent
    if not current.is_dir():
        raise ValueError(f"cannot create directory below non-directory {current}")
    for directory in reversed(missing):
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            if not directory.is_dir():
                raise ValueError(f"cannot create directory {directory}")
    return target


#: Names inside a data root: the one place the layout is spelled.
SKILLS_DIRNAME = "skills"
TRASH_DIRNAME = "trash"
TEMPLATES_DIRNAME = "templates"
BACKUPS_DIRNAME = "backups"
DB_FILENAME = "sneck.db"

#: Used only to decide whether a too-permissive root may be tightened, never to
#: grant access.
_OWNED_ROOT_ENTRIES = (SKILLS_DIRNAME, TRASH_DIRNAME, TEMPLATES_DIRNAME, BACKUPS_DIRNAME, DB_FILENAME,
                       earlier_names.DATABASE)


def tighten_private_root(root: Path, *, label: str = "data root") -> Path | None:
    """Tighten an over-permissive but recognisably-owned root to ``0o700``.

    Upgrade path for data directories :func:`trusted_root` would reject. Only
    ever reduces access; returns ``None`` when unsure.
    """
    target = Path(root)
    try:
        info = target.stat()
    except OSError:
        return None
    if not os.path.isdir(target):
        return None
    if not info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        return None
    if os.name == "posix" and info.st_uid not in (0, os.getuid()):
        return None
    try:
        trusted_root(target.parent, label=label)
    except ValueError:
        return None
    try:
        if not any(entry.exists() for entry in
                   (target / name for name in _OWNED_ROOT_ENTRIES)):
            return None
        os.chmod(target, 0o700)
    except OSError:
        return None
    return target


def trusted_root(root: Path, *, label: str = "data root") -> Path:
    """Return a canonical root only when it is safe to read and write.

    The root is the boundary for every containment check, so it and its nearest
    existing ancestor must be private; shared sticky directories such as
    ``/tmp`` are allowed only above that.
    """
    try:
        candidate = Path(root).expanduser().resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"unsafe {label}: could not resolve the path") from exc
    if candidate.parent == candidate:
        raise ValueError(f"unsafe {label}: filesystem root is not a data directory")

    existing = candidate
    try:
        while not existing.exists():
            parent = existing.parent
            if parent == existing:
                break
            existing = parent
        if not existing.is_dir():
            raise ValueError(f"unsafe {label}: {_root_path_display(existing)} is not a directory")
        if not os.access(existing, os.W_OK | os.X_OK):
            raise ValueError(f"unsafe {label}: {_root_path_display(existing)} is not writable")

        if os.name == "posix":
            uid = os.getuid()
            component = existing
            while True:
                info = component.stat()
                if info.st_uid not in (0, uid):
                    raise ValueError(
                        f"unsafe {label}: {_root_path_display(component)} is owned by another user"
                    )
                writable = info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
                if writable and not (
                    info.st_mode & stat.S_ISVTX and component != existing
                ):
                    raise ValueError(
                        f"unsafe {label}: {_root_path_display(component)} is writable by another user"
                        + _private_root_remedy(component, info, uid)
                    )
                if component.parent == component:
                    break
                component = component.parent
    except (OSError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("unsafe "):
            raise
        raise ValueError(f"unsafe {label}: could not inspect the path") from exc

    return candidate


def _root_path_display(path: Path) -> str:
    """Keep printable paths readable and escape terminal controls in errors."""
    text = str(path)
    return text if text.isprintable() else ascii(text)


def _private_root_remedy(path: Path, info, uid: int) -> str:
    if info.st_uid != uid or info.st_mode & stat.S_ISVTX:
        return "; choose a private directory owned by your user"
    if not str(path).isprintable():
        return "; choose a private directory with a printable path"
    import shlex

    return f"; run: chmod 700 {shlex.quote(str(path))}"


def _reject_windows_separators(parts: tuple[Path, ...]) -> None:
    """Reject ``\\`` and drive-letter prefixes on every host, as Windows reads them."""
    for part in parts:
        text = str(part)
        if "\\" in text:
            raise ValueError("absolute paths are not valid below a managed root")
        if len(text) >= 2 and text[1] == ":" and text[0].isalpha():
            raise ValueError("absolute paths are not valid below a managed root")


def _lexical_below(resolved_root: str, parts: tuple[str, ...]) -> str | None:
    """The resolved spelling of ``resolved_root/parts``, or ``None`` to defer.

    **[SPEC]** Answers only when certain it equals ``os.path.realpath`` (POSIX,
    plain single components, all present, no symlink). Saves a full-path walk
    per row: about a third of a 1,000-skill ``scope=all`` request.
    """
    if os.name != "posix":
        return None
    current = resolved_root
    for part in parts:
        if not part or part in (".", "..") or os.sep in part or "\0" in part:
            return None
        current = current + part if current.endswith(os.sep) else current + os.sep + part
        try:
            if stat.S_ISLNK(os.lstat(current).st_mode):
                return None
        except (OSError, ValueError):
            return None
    return current


def parts_below(target: Path, root: Path) -> tuple[str, ...] | None:
    """``target.relative_to(root).parts``, or ``None`` when *target* is not below.

    ``()`` means the root itself. Like ``pathlib`` this compares spellings only,
    so both sides must already be resolved. ``pathlib`` rebuilds every parent of
    the target per check: about a third of a scan with many linked skills. It
    still answers wherever text could differ (Windows ignores case) or the root
    is relative or a bare ``/``.
    """
    text, base = str(target), str(root)
    if os.name != "posix" or not base.startswith("/") or base.endswith("/"):
        return target.relative_to(root).parts if target.is_relative_to(root) else None
    if text == base:
        return ()
    if not text.startswith(base + "/"):
        return None
    return tuple(text[len(base) + 1 :].split("/"))


def contained_path(root: Path, *parts: str | Path) -> Path:
    return contained_path_under(Path(root).expanduser().resolve(), *parts)


def contained_path_under(resolved_root: Path, *parts: str | Path) -> Path:
    """:func:`contained_path` with the root already resolved.

    ``resolved_root`` **must** be resolved or the prefix check is wrong.
    Re-resolving it was about a quarter of the read path at 1,200 skills
    (docs/24 §D1). Use :func:`contained_entry_under` to act on the named entry.
    """
    path_parts = tuple(Path(part) for part in parts)
    if any(part.is_absolute() for part in path_parts):
        raise ValueError("absolute paths are not valid below a managed root")
    _reject_windows_separators(path_parts)
    below = _lexical_below(str(resolved_root), tuple(str(part) for part in path_parts))
    if below is not None:
        return Path(below)
    candidate = Path(os.path.realpath(Path(resolved_root).joinpath(*path_parts)))
    if parts_below(candidate, resolved_root) is None:
        raise ValueError(f"path escapes managed root: {candidate}")
    return candidate


def safe_skill_path(root: Path, name: str) -> Path:
    return safe_skill_path_under(Path(root).expanduser().resolve(), name)


def require_safe_skill_path(root: Path, name: str) -> Path:
    """:func:`safe_skill_path`, refusing with :class:`StoreError` for callers that answer a user."""
    try:
        return safe_skill_path(root, name)
    except ValueError as exc:
        raise StoreError(str(exc)) from exc


def is_link(path: Path) -> bool:
    """True for a symbolic link or a directory junction, on Python 3.11 too."""
    try:
        info = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(reparse and getattr(info, "st_file_attributes", 0) & reparse)


def skill_entry(root: Path, name: str) -> Path:
    """The named skill entry under *root*, refusing escapes with StoreError."""
    try:
        return contained_entry(root, name)
    except ValueError as exc:
        raise StoreError(str(exc)) from exc


def writable_skill_entry(root: Path, name: str) -> Path:
    """The named Library skill entry, refusing links and escapes for writes."""
    path = skill_entry(root, name)
    if is_link(path):
        target = Path(os.path.realpath(path))
        try:
            label = target.relative_to(Path(root).expanduser().resolve()).as_posix()
        except ValueError:
            label = str(target)
        if not target.exists():
            raise StoreError(
                f"skill '{name}' is a link to missing Library skill '{label}'; "
                f"delete the link at {path}"
            )
        raise StoreError(
            f"skill '{name}' is a link to Library skill '{label}'; "
            f"change '{label}' instead, or delete the link at {path}"
        )
    return path


def safe_skill_path_under(resolved_root: Path, name: str) -> Path:
    """:func:`safe_skill_path` with the root already resolved (docs/24 §D1)."""
    validate_skill_name(name)
    return contained_path_under(resolved_root, name)


def contained_entry(root: Path, *parts: str | Path) -> Path:
    """Return the *named* entry under ``root``, requiring containment of its target.

    SCOPE-3: resolving the final component would let a write through an in-root
    alias act on another skill.
    """
    return contained_entry_under(Path(root).expanduser().resolve(), *parts)


_containment_local = threading.local()


@contextmanager
def containment_memo() -> Iterator[dict]:
    """Memoize successful containment checks for one sweep.

    **SPEC** The filesystem stays the source of truth: each sweep starts a
    fresh memo, so every sweep re-observes links and paths. The memo only
    avoids re-``lstat``ing the same components inside one pass (e.g. a scan
    then a row stamp). Nested callers share the outer memo. Never open one for
    a whole request: a link swapped between two steps would keep the first
    step's verdict (tests/test_containment_memo_scope.py).
    """
    current = getattr(_containment_local, "memo", None)
    if current is not None:
        yield current
        return
    fresh: dict[tuple[str, tuple[str, ...]], Path] = {}
    _containment_local.memo = fresh
    try:
        yield fresh
    finally:
        _containment_local.memo = None


def _contained_entry_slow(
    resolved_root: Path, parts: tuple[str | Path, ...], check_name: bool
) -> Path:
    """The original conversion path for unusual components."""
    path_parts = tuple(Path(part) for part in parts)
    if not path_parts or any(part.is_absolute() for part in path_parts):
        raise ValueError("absolute paths are not valid below a managed root")
    _reject_windows_separators(path_parts)
    # A single part is a skill name; a deeper path is constrained by the
    # containment check below.
    if check_name and len(path_parts) == 1:
        validate_skill_name(str(path_parts[0]))
    candidate = resolved_root.joinpath(*path_parts)
    if _lexical_below(str(resolved_root), tuple(str(part) for part in path_parts)) is not None:
        return candidate
    target = Path(os.path.realpath(candidate))
    if parts_below(target, resolved_root) is None:
        raise ValueError(f"path escapes managed root: {target}")
    return candidate


def contained_entry_under(
    resolved_root: Path, *parts: str | Path, check_name: bool = True
) -> Path:
    """:func:`contained_entry` with the root already resolved.

    ``resolved_root`` **must** be resolved. Re-resolving it was about a third of
    a merged-scope request's CPU (SEC-10). Plain components use string joins
    and a per-sweep memo (:func:`containment_memo`) instead of building
    intermediate ``Path`` objects; unusual components defer to the original
    conversion.
    """
    if parts:
        texts: list[str] = []
        simple = True
        for part in parts:
            if type(part) is str:
                text = part
            elif isinstance(part, Path):
                text = os.fspath(part)
            else:
                simple = False
                break
            if (
                not text or text in (".", "..") or "/" in text or "\\" in text
                or "\0" in text or ":" in text
            ):
                simple = False
                break
            texts.append(text)
        if simple:
            if check_name and len(texts) == 1:
                validate_skill_name(texts[0])
            key = (str(resolved_root), tuple(texts))
            memo = getattr(_containment_local, "memo", None)
            if memo is not None:
                cached = memo.get(key)
                if cached is not None:
                    return cached
            below = _lexical_below(key[0], tuple(texts))
            if below is not None:
                candidate = Path(below)
                if memo is not None:
                    memo[key] = candidate
                return candidate
            candidate = Path(os.path.join(key[0], *texts))
            target = Path(os.path.realpath(candidate))
            if parts_below(target, resolved_root) is None:
                raise ValueError(f"path escapes managed root: {target}")
            if memo is not None:
                memo[key] = candidate
            return candidate
    return _contained_entry_slow(resolved_root, parts, check_name)


def new_trash_path(directory: Path, name: str) -> Path:
    """Choose an unused entry with a new address even after the old one moves."""
    for _ in range(5):
        candidate = contained_path(directory, f"{name}-{trash_stamp()}")
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
    raise ValueError("could not allocate a unique trash entry; retry the removal")


def peer_target(target: Path, peer_roots: tuple[Path, ...]) -> tuple[Path, Path] | None:
    """``(peer_root, contained)`` where *target* lands in *peer_roots*, else ``None``.

    ``None`` also for a peer root itself or a guard failure. Roots must be
    resolved.
    """
    for peer_root in peer_roots:
        relative = parts_below(target, peer_root)
        if not relative:
            continue
        try:
            return peer_root, contained_entry_under(peer_root, *relative)
        except ValueError:
            continue
    return None
