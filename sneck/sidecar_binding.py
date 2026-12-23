"""``.sneck-provenance.json`` and ``.sneck-source-lock.json`` live inside a skill
directory, which any other installer can write, so a well-formed forgery would read as
trusted evidence. A binding record in the manager's private data directory, which a skill
package cannot write, makes a sidecar trusted only for the exact install path and bytes this
tool recorded.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import earlier_names
from . import atomic_io
from .context import active_store
from .file_reads import read_regular_file
from . import paths
from .path_safety import mkdir_private
from .clock import now_iso


PROVENANCE_FILENAME = ".sneck-provenance.json"
SOURCE_LOCK_FILENAME = ".sneck-source-lock.json"
MANAGER_SIDECARS = frozenset({PROVENANCE_FILENAME, SOURCE_LOCK_FILENAME, *earlier_names.SIDECARS.values()})

BINDING_DIRNAME = "sidecar-bindings"
MAX_BINDING_BYTES = 4096
BINDING_VERSION = 1


def _real_skill_dir(skill_dir: str | Path) -> Path:
    return Path(os.path.realpath(Path(skill_dir).expanduser()))


def _binding_root(resolved: Path) -> Path:
    store = active_store()
    if store is not None:
        return Path(os.path.realpath(Path(store.data_dir).expanduser()))
    # An unrelated Store registration must not redirect external scope records.
    containing = atomic_io.registered_root_containing(resolved)
    return containing if containing is not None else paths.data_dir()


def _record_name(resolved: Path, sidecar_name: str) -> str:
    key = str(resolved).encode("utf-8") + b"\x00" + sidecar_name.encode("utf-8")
    return hashlib.sha256(key).hexdigest() + ".json"


def record_path(skill_dir: str | Path, sidecar_name: str) -> Path:
    resolved = _real_skill_dir(skill_dir)
    return _binding_root(resolved) / BINDING_DIRNAME / _record_name(
        resolved, sidecar_name
    )


def _ensure_binding_dir(root: Path) -> Path:

    directory = root / BINDING_DIRNAME
    mkdir_private(directory)
    info = os.lstat(directory)
    if not os.path.isdir(directory) or os.path.islink(directory):
        raise OSError(f"sidecar binding directory is not a plain directory: {directory}")
    getuid = getattr(os, "getuid", None)
    if getuid is not None:
        if info.st_uid != getuid():
            raise OSError(f"sidecar binding directory is owned by another user: {directory}")
        if info.st_mode & 0o077:
            os.chmod(directory, 0o700)
    return directory


def record_binding(skill_dir: str | Path, sidecar_name: str, sidecar_bytes: bytes) -> Path:
    """Raises on failure, so the caller can remove the unbound sidecar."""
    if not isinstance(sidecar_name, str) or not sidecar_name:
        raise ValueError("sidecar name must be a non-empty string")
    if not isinstance(sidecar_bytes, (bytes, bytearray)):
        raise TypeError("sidecar bytes must be bytes")
    resolved = _real_skill_dir(skill_dir)
    directory = _ensure_binding_dir(_binding_root(resolved))
    destination = directory / _record_name(resolved, sidecar_name)
    value = {
        "version": BINDING_VERSION,
        "path": str(resolved),
        "sidecar": sidecar_name,
        "sha256": hashlib.sha256(bytes(sidecar_bytes)).hexdigest(),
        "recorded_at": now_iso(),
    }
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n"
    if os.path.lexists(destination) and os.path.islink(destination):
        raise OSError("sidecar binding record cannot be a symlink")
    atomic_io.atomic_write_text(destination, encoded)
    os.chmod(destination, 0o600)
    return destination


def _read_record(path: Path) -> dict | None:
    try:
        raw = read_regular_file(path, MAX_BINDING_BYTES, follow_symlinks=False)
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _record_matches(value: object, resolved: Path, sidecar_name: str,
                    expected: str) -> bool:
    if not isinstance(value, dict) or value.get("version") != BINDING_VERSION:
        return False
    if value.get("path") != str(resolved) or value.get("sidecar") != sidecar_name:
        return False
    recorded = value.get("sha256")
    return isinstance(recorded, str) and recorded.lower() == expected


def binding_state(skill_dir: str | Path, sidecar_name: str, sidecar_bytes: bytes) -> str:
    """``"recorded"``, ``"mismatch"`` (record disagrees) or ``"unrecorded"``.

    Creates nothing and never raises.
    """
    try:
        resolved = _real_skill_dir(skill_dir)
        directory = _binding_root(resolved) / BINDING_DIRNAME
    except Exception:
        return "unrecorded"
    if not os.path.lexists(directory):
        return "unrecorded"
    if os.path.islink(directory) or not os.path.isdir(directory):
        return "mismatch"
    try:
        found = _find_record(directory, resolved, sidecar_name)
        if found is None:
            return "unrecorded"
        path, recorded_dir, recorded_name = found
        expected = hashlib.sha256(bytes(sidecar_bytes)).hexdigest()
        record = _read_record(path)
    except Exception:
        return "mismatch"
    if record is None:
        return "mismatch"
    return "recorded" if _record_matches(record, recorded_dir, recorded_name, expected) else "mismatch"


def _find_record(directory: Path, resolved: Path, sidecar_name: str) -> tuple[Path, Path, str] | None:
    """The record for this sidecar, also as an earlier release would have filed it."""
    names = [sidecar_name, earlier_names.SIDECARS.get(sidecar_name, sidecar_name)]
    for skill_dir in (resolved, *earlier_names.earlier_paths(resolved, directory.parent)):
        for name in dict.fromkeys(names):
            path = directory / _record_name(skill_dir, name)
            if os.path.lexists(path):
                return path, skill_dir, name
    return None


__all__ = ["BINDING_DIRNAME", "binding_state", "record_binding"]


def bind_or_remove(root: Path, sidecar_name: str, destination: Path, encoded: bytes, error: type) -> None:
    try:
        record_binding(root, sidecar_name, encoded)
    except Exception as exc:
        try:
            destination.unlink(missing_ok=True)
        except OSError:
            pass
        raise error(f"could not bind {sidecar_name} to this install: {exc}") from exc
