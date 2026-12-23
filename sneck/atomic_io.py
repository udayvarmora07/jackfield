"""Atomic filesystem primitives used by Store and scope adapters."""

from __future__ import annotations

import ctypes
import errno
import hashlib
import os
import shutil
import sys
import tempfile
import threading
import time

_fcntl: ModuleType | None
try:
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - Windows fallback below
    _fcntl = None
_msvcrt: ModuleType | None
try:
    import msvcrt as _msvcrt
except ImportError:  # pragma: no cover - POSIX
    _msvcrt = None
from collections import OrderedDict
from pathlib import Path
from types import ModuleType
from typing import TypeGuard

from . import earlier_names
from .diagnostics import diagnose as _diagnose
from .errors import LockTimeoutError
from .tree_hash import tree_content_hash
from . import paths
from .path_safety import mkdir_private


_MUTATION_LOCKS: "OrderedDict[str, _CrossProcessLock]" = OrderedDict()
_MUTATION_LOCKS_GUARD = threading.Lock()
#: BUG-12: bounds the table; only idle locks are evicted.
MAX_MUTATION_LOCKS = 512


def _lock_is_free(lock: "_CrossProcessLock") -> bool:
    """True only when *lock* is provably held by no thread.

    ``acquire(blocking=False)`` succeeds for an ``RLock``'s owner, so the
    depth the owner maintains is checked first: it is set before
    ``acquire`` returns and cleared before the thread lock is released, and
    the try-acquire below covers both windows.
    """
    if lock._depth:
        return False
    try:
        if lock.acquire(blocking=False):
            lock.release()
            return True
    except (BlockingIOError, OSError):
        # Another process may hold the advisory sidecar; not evictable either.
        return False
    return False


def _evict_idle_locks() -> None:
    """Caller must hold ``_MUTATION_LOCKS_GUARD``."""
    while len(_MUTATION_LOCKS) >= MAX_MUTATION_LOCKS:
        for key, lock in list(_MUTATION_LOCKS.items()):
            if _lock_is_free(lock):
                del _MUTATION_LOCKS[key]
                break
        else:
            # All held: overshoot rather than break exclusion.
            return


#: R5/S3: how long to wait for *another process* before ``LockTimeoutError``.
#: In-process contention is not bounded.
MUTATION_LOCK_TIMEOUT = 60.0

#: Markers in transaction artifact names. Producers must use these constants so
#: the detectors below match.
STAGE_MARKER = ".sneck-stage"
BACKUP_MARKER = ".sneck-backup"
TMP_MARKER = ".sneck-tmp"


#: Staging and backup markers, including those an earlier release left behind.
_PARKED_MARKERS = (STAGE_MARKER, BACKUP_MARKER, earlier_names.STAGE_MARKER, earlier_names.BACKUP_MARKER)
_TEMPORARY_MARKERS = (TMP_MARKER, earlier_names.TMP_MARKER, *_PARKED_MARKERS)


def is_transaction_artifact(name: str) -> bool:
    """True for a staging or parked-backup name ``doctor()`` reports."""
    return (
        name.endswith(_PARKED_MARKERS)
        or any(f"{marker}." in name for marker in _PARKED_MARKERS)
    )


def is_parked_backup(name: str) -> bool:
    """True for a folder or file parked as a backup, also by an earlier release."""
    return BACKUP_MARKER in name or earlier_names.BACKUP_MARKER in name


def is_temporary_file(name: str) -> bool:
    """True only for *our* temporary files, never a user's ``notes.tmp``."""
    return any(marker in name for marker in _TEMPORARY_MARKERS)


#: A sibling of ``skills/``, so locking an absent path cannot create a fake
#: skill directory.
LOCK_DIRNAME = "locks"

#: Data roots registered by ``Store``, most recent last. Bounded.
_LOCK_ROOTS: "OrderedDict[str, Path]" = OrderedDict()
_LOCK_ROOTS_GUARD = threading.Lock()
MAX_LOCK_ROOTS = 64


def register_lock_root(data_dir: Path) -> None:
    """Record *data_dir* as a root for lock files. Creates nothing (docs/24 §D3-4)."""
    resolved = Path(os.path.realpath(Path(data_dir).expanduser()))
    with _LOCK_ROOTS_GUARD:
        _LOCK_ROOTS.pop(str(resolved), None)
        _LOCK_ROOTS[str(resolved)] = resolved
        while len(_LOCK_ROOTS) > MAX_LOCK_ROOTS:
            _LOCK_ROOTS.popitem(last=False)


def registered_root_containing(path: Path) -> Path | None:
    """The longest registered data root that contains *path*, if any."""
    with _LOCK_ROOTS_GUARD:
        roots = list(_LOCK_ROOTS.values())
    matches = [root for root in roots if path.is_relative_to(root)]
    return max(matches, key=lambda root: len(root.parts)) if matches else None


def _lock_root_for(identity: Path) -> Path:
    """Choose the data root whose ``locks/`` directory serialises *identity*.

    Longest containing root, else the most recently registered, else
    ``paths.data_dir()``. Never depends on ``TMPDIR`` (S3).
    """
    containing = registered_root_containing(identity)
    if containing is not None:
        return containing
    with _LOCK_ROOTS_GUARD:
        latest = next(reversed(_LOCK_ROOTS.values()), None)
    return latest if latest is not None else paths.data_dir()


def _private_lock_dir(root: Path) -> Path:
    """Create or verify ``<root>/locks`` as an owner-only, non-symlink directory."""

    directory = root / LOCK_DIRNAME
    mkdir_private(directory)
    info = os.lstat(directory)
    if not os.path.isdir(directory) or os.path.islink(directory):
        raise OSError(f"lock directory is not a plain directory: {directory}")
    getuid = getattr(os, "getuid", None)
    if getuid is not None:
        if info.st_uid != getuid():
            raise OSError(f"lock directory is owned by another user: {directory}")
        if info.st_mode & 0o077:
            os.chmod(directory, 0o700)
    return directory


def _lock_file_path(path: Path) -> Path:
    """The lock file for *path*.

    The caller opens it with ``O_NOFOLLOW`` so a planted symlink cannot
    redirect the create (S3).
    """
    identity = Path(os.path.realpath(Path(path).expanduser()))
    digest = hashlib.sha256(str(identity).encode("utf-8")).hexdigest()
    return _private_lock_dir(_lock_root_for(identity)) / f"{digest}.lock"


def _open_lock_file(path: Path):
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path, flags, 0o600)
    return os.fdopen(fd, "r+b")


def _lock_timeout_error(path: Path, waited: float):
    return LockTimeoutError(
        f"timed out after {waited:g}s waiting for another process to release the "
        f"lock on {path}; retry, or stop the other sneck process"
    )


class _CrossProcessLock:
    """Reentrant thread lock plus a cross-process advisory file lock.

    Platforms with neither ``fcntl`` nor ``msvcrt`` are thread-only.
    """

    def __init__(self, path: Path):
        self.path = path
        self._thread_lock = threading.RLock()
        self._depth = 0
        self._handle = None

    def acquire(self, blocking: bool = True) -> bool:
        if not blocking:
            acquired = self._thread_lock.acquire(False)
            if not acquired:
                return False
            if self._depth:
                self._depth += 1
                return True
            try:
                self._acquire_file(False)
            except BlockingIOError:
                self._thread_lock.release()
                return False
            except OSError:
                self._thread_lock.release()
                raise
            self._depth = 1
            return True
        self._thread_lock.acquire()
        if self._depth:
            self._depth += 1
            return True
        try:
            self._acquire_file(True, deadline=time.monotonic() + MUTATION_LOCK_TIMEOUT)
        except TimeoutError:
            self._thread_lock.release()
            raise _lock_timeout_error(self.path, MUTATION_LOCK_TIMEOUT) from None
        except Exception:
            self._thread_lock.release()
            raise
        self._depth = 1
        return True

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.release()
        return False

    def release(self):
        if self._depth <= 0:
            raise RuntimeError("cannot release an unlocked mutation lock")
        self._depth -= 1
        if self._depth == 0:
            try:
                self._release_file()
            finally:
                self._thread_lock.release()
        else:
            self._thread_lock.release()

    def _acquire_file(self, blocking: bool, deadline=None):
        handle = _open_lock_file(_lock_file_path(self.path))
        if _fcntl is not None:
            flags = _fcntl.LOCK_EX | (0 if blocking else _fcntl.LOCK_NB)
            if deadline is None:
                _fcntl.flock(handle.fileno(), flags)
            else:
                while True:
                    try:
                        _fcntl.flock(handle.fileno(), flags | _fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            handle.close()
                            raise TimeoutError("timed out acquiring mutation lock")
                        time.sleep(min(0.01, remaining))
        elif _msvcrt is not None:
            while True:
                try:
                    handle.seek(0)
                    # Also when blocking: LK_LOCK sleeps a whole second per retry.
                    _msvcrt.locking(handle.fileno(), _msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if not blocking:
                        handle.close()
                        raise BlockingIOError("mutation lock is held")
                    if deadline is not None and time.monotonic() >= deadline:
                        handle.close()
                        raise TimeoutError("timed out acquiring mutation lock")
                    time.sleep(0.01)
        self._handle = handle

    def _release_file(self):
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            if _fcntl is not None:
                _fcntl.flock(handle.fileno(), _fcntl.LOCK_UN)
            elif _msvcrt is not None:
                handle.seek(0)
                _msvcrt.locking(handle.fileno(), _msvcrt.LK_UNLCK, 1)
        finally:
            handle.close()


def mutation_lock(path: Path) -> _CrossProcessLock:
    key = str(Path(path).expanduser().resolve())
    with _MUTATION_LOCKS_GUARD:
        lock = _MUTATION_LOCKS.get(key)
        if lock is None:
            _evict_idle_locks()
            lock = _CrossProcessLock(Path(key))
            _MUTATION_LOCKS[key] = lock
        else:
            _MUTATION_LOCKS.move_to_end(key)
        return lock


#: Windows only: ``os.replace`` fails with ``PermissionError`` (WinError 5/32)
#: while a reader holds the destination open, because Python opens files without
#: ``FILE_SHARE_DELETE``.
_WINDOWS_REPLACE_ATTEMPTS = 100

#: Windows briefly refuses a file another handle is replacing ("delete pending");
#: ``_replace``, ``documents`` and ``loader`` retry that on this pause.
IS_WINDOWS = os.name == "nt"
WINDOWS_RETRY_DELAY = 0.01


def _replace(source: Path, destination: Path) -> None:
    """``os.replace`` that rides out a momentary reader on Windows."""
    if not IS_WINDOWS:
        os.replace(source, destination)
        return
    for attempt in range(_WINDOWS_REPLACE_ATTEMPTS):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if attempt == _WINDOWS_REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(WINDOWS_RETRY_DELAY)


def fsync_directory(directory: Path) -> None:
    """Best-effort directory fsync so a completed rename survives a crash."""
    try:
        directory_fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(directory_fd)
    except OSError:
        pass
    finally:
        os.close(directory_fd)


def atomic_write_text(
    path: Path,
    text: str,
    *,
    encoding: str = "utf-8",
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=TMP_MARKER, dir=path.parent
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(temp_path, path)
        fsync_directory(path.parent)
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        # A concurrent move of the whole directory carries the temp file with
        # it. Probe the siblings for that one unique name; never walk a tree.
        try:
            for sibling in path.parent.parent.iterdir():
                try:
                    (sibling / temp_path.name).unlink(missing_ok=True)
                except OSError:
                    pass
        except OSError:
            pass
        raise


def is_sha256_hex(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdefABCDEF" for c in value)


def stage_sibling(dest: Path) -> Path:
    """Return an unused staging path beside *dest*.

    The name matches ``is_transaction_artifact``, so ``doctor()`` reports a
    leftover.
    """
    base = dest.parent / f"{dest.name}{STAGE_MARKER}"
    candidate = base
    counter = 1
    while candidate.exists():
        candidate = Path(f"{base}.{counter}")
        counter += 1
    return candidate


EDIT_STAGE_PREFIX = f".sneck-edit{STAGE_MARKER}."


def rename_new_directory(source: Path, destination: Path) -> None:
    """Publish a staged directory without replacing any destination entry."""
    if os.name == "nt":
        os.rename(source, destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    paths = (os.fsencode(source), os.fsencode(destination))
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        at_fdcwd, rename_noreplace = -100, 1
        result = libc.renameat2(at_fdcwd, paths[0], at_fdcwd, paths[1], rename_noreplace)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        rename_excl = 4
        result = libc.renamex_np(*paths, rename_excl)
    else:
        raise OSError(errno.ENOTSUP, "Exclusive folder publication is unavailable on this system.")
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), destination)


def move_trash_tree(source: Path, destination: Path, *, exclusive: bool = False) -> None:
    """Move to an exact unoccupied path, including between mounted volumes."""
    if os.path.lexists(destination):
        raise FileExistsError(f"the destination is occupied: {destination}")
    publish = rename_new_directory if exclusive else os.rename
    try:
        publish(source, destination)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        # Copy beside the destination first, so a failure publishes nothing.
        with tempfile.TemporaryDirectory(prefix=f".trash-transfer{STAGE_MARKER}.", dir=destination.parent) as stage:
            staged = Path(stage) / source.name
            shutil.copytree(source, staged, symlinks=True)
            # Verify before anything is published or retired.
            if tree_content_hash(staged) != tree_content_hash(source):
                raise OSError(errno.EIO, f"the copy of {source} did not match the original")
            publish(staged, destination)
        # Park the old path atomically; if that fails, withdraw the copy so
        # exactly one tree remains.
        parked = stage_sibling(source)
        try:
            os.rename(source, parked)
        except OSError:
            discard_published_copy(destination)
            raise
        try:
            shutil.rmtree(parked)
        except OSError as cleanup_error:
            _diagnose(f"trash transfer completed but left a staged tree at {parked}", cleanup_error)


def discard_published_copy(destination: Path) -> None:
    """Remove a cross-volume copy whose original could not be retired."""
    try:
        withdrawn = stage_sibling(destination)
        os.rename(destination, withdrawn)
        shutil.rmtree(withdrawn)
    except OSError as cleanup_error:
        _diagnose(f"cross-volume move left a duplicate copy at {destination}", cleanup_error)
