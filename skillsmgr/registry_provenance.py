"""The skills.sh provenance sidecar, and the registry rules it is checked against.

A registry install leaves ``.registry-provenance.json`` beside ``SKILL.md``.  This module
reads, validates and writes that sidecar, together with the small set of
registry facts the check needs: the URL policy, the snapshot path rules, the
size limits and the snapshot hash.  It never touches the network, so the
loader can read a sidecar without importing the registry client.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from . import sidecar_binding
from .atomic_io import is_sha256_hex
from .errors import StoreError
from .file_reads import FileTooLarge, NotRegularFile, SymlinkNotAllowed, read_regular_file
from .path_safety import fchmod_private
from .review_artifacts import reject_symlink_ancestors
from .sidecar_binding import PROVENANCE_FILENAME
from .tree_walk import sorted_tree

MAX_QUERY_LENGTH = 256
MAX_URL_LENGTH = 2048
MAX_FILES = 128
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_FILE_BYTES = 8 * 1024 * 1024
MAX_PATH_DEPTH = 8
_ALLOWED_HOSTS = frozenset({"skills.sh", "www.skills.sh"})
_CACHE_STATES = frozenset({"miss", "fresh", "stale", "refreshed"})


class RegistryError(StoreError):
    """Raised when a registry request, response, cache, or snapshot is unsafe."""

def origin_fault(parsed) -> str | None:
    """Name why a parsed URL is not a plain skills.sh HTTPS origin, or ``None``."""
    if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_HOSTS:
        return "host"
    try:
        port = parsed.port
    except ValueError:
        return "port"
    if parsed.username or parsed.password or port is not None:
        return "credentials"
    return None

def registry_url(url: str) -> str:
    """Validate that *url* is a registry HTTPS URL with no user-controlled host."""
    if not isinstance(url, str) or len(url) > MAX_URL_LENGTH:
        raise RegistryError("registry URL is invalid or too long")
    parsed = urlparse(url)
    fault = origin_fault(parsed)
    if fault == "host":
        raise RegistryError("registry URL must use the skills.sh HTTPS host")
    if fault == "port":
        raise RegistryError("registry URL cannot carry a custom port")
    if fault:
        raise RegistryError("registry URL cannot carry credentials or a custom port")
    if not parsed.path.startswith("/api/"):
        raise RegistryError("registry URL must target a documented API endpoint")
    return url

def safe_join(root: Path, relative: str, *, inspect_symlinks: bool = True) -> Path:
    """Return a path below *root*, rejecting traversal and symlink components."""
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise RegistryError("snapshot path is invalid")
    if "\\" in relative:
        raise RegistryError("snapshot paths must use POSIX separators")
    path = PurePosixPath(relative)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise RegistryError("snapshot path escapes its staging directory")
    if relative != "/".join(path.parts):
        raise RegistryError("snapshot path is not canonical")
    if len(path.parts) > MAX_PATH_DEPTH:
        raise RegistryError(f"snapshot path exceeds depth {MAX_PATH_DEPTH}")
    candidate = root.joinpath(*path.parts)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise RegistryError("snapshot path escapes its staging directory") from exc
    if inspect_symlinks:
        _reject_symlinked_components(root, path.parts, candidate)
    return candidate


def _reject_symlinked_components(root: Path, parts: tuple[str, ...], candidate: Path) -> None:
    """Refuse a snapshot path whose directories or leaf are symlinks."""
    current = root
    try:
        for part in parts[:-1]:
            current = current / part
            if current.is_symlink():
                raise RegistryError("snapshot path contains a symlink")
        if candidate.is_symlink():
            raise RegistryError("snapshot path contains a symlink")
    except OSError as exc:
        raise RegistryError(f"could not inspect snapshot path: {exc}") from exc


def reject_registry_symlink_ancestors(path: Path) -> None:
    """Reject existing symlinks in a caller-provided destination ancestry."""
    reject_symlink_ancestors(
        path,
        RegistryError,
        symlink_message="staging path contains a symlink ancestor",
        inspect_message="could not inspect staging path: {exc}",
    )

def snapshot_hash(files: list[dict]) -> str:
    """Hash a snapshot with explicit path/content boundaries.

    Length framing prevents a path/content pair from being confused with a
    different pair that has the same concatenated byte stream.  The result is
    stable across platforms because paths are sorted POSIX text and all
    framing uses big-endian unsigned lengths.
    """
    digest = hashlib.sha256()
    for entry in sorted(files, key=lambda item: item["path"]):
        path = entry["path"].encode("utf-8")
        contents = entry["contents"].encode("utf-8")
        digest.update(len(path).to_bytes(8, "big"))
        digest.update(path)
        digest.update(len(contents).to_bytes(8, "big"))
        digest.update(contents)
    return digest.hexdigest()

_PROVENANCE_FIELDS = frozenset({
    "version", "kind", "id", "source", "slug", "page_url", "api_url",
    "remote_hash", "remote_hash_verified", "registry_hash", "local_snapshot_hash",
    "hash_verified", "fetched_at", "normalization", "cache_state", "files",
})

def _is_text(value: object, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit and "\x00" not in value

def _validate_provenance(value: object) -> dict:
    if not isinstance(value, dict) or value.get("version") != 1 or value.get("kind") != "skills.sh":
        raise RegistryError("registry provenance sidecar has an invalid header")
    if set(value) - _PROVENANCE_FIELDS:
        raise RegistryError("registry provenance sidecar contains unsupported fields")
    if {"id", "source", "slug", "api_url", "local_snapshot_hash", "files"} - set(value):
        raise RegistryError("registry provenance sidecar is missing required fields")
    _validate_provenance_identity(value)
    _validate_provenance_urls(value)
    _validate_provenance_hashes(value)
    _validate_provenance_notes(value)
    _validate_provenance_files(value["files"])
    return dict(value)


def _validate_provenance_identity(value: dict) -> None:
    for field in ("id", "source", "slug"):
        text = value[field]
        if not _is_text(text, MAX_QUERY_LENGTH) or not text.strip() or text != text.strip():
            raise RegistryError(f"registry provenance field {field!r} is invalid")
    if value["id"] != f"{value['source']}/{value['slug']}":
        raise RegistryError("registry provenance id does not match source and slug")


def _validate_provenance_notes(value: dict) -> None:
    normalization = value.get("normalization")
    if normalization is not None and not (_is_text(normalization, MAX_QUERY_LENGTH) and normalization.strip()):
        raise RegistryError("registry provenance normalization is invalid")
    if value.get("fetched_at") is not None and not _is_text(value["fetched_at"], 64):
        raise RegistryError("registry provenance fetched_at is invalid")
    if value.get("cache_state", "unknown") not in _CACHE_STATES | {"unknown"}:
        raise RegistryError("registry provenance cache state is invalid")


def _validate_provenance_urls(value: dict) -> None:
    api_url, page = value["api_url"], value.get("page_url")
    if not isinstance(api_url, str) or not api_url:
        raise RegistryError("registry provenance API URL is invalid")
    registry_url(api_url)
    parsed = urlparse(api_url)
    if parsed.query or parsed.fragment:
        raise RegistryError("registry provenance API URL cannot contain query data")
    if page is None:
        return
    if not isinstance(page, str) or len(page) > MAX_URL_LENGTH:
        raise RegistryError("registry provenance page URL is invalid")
    parsed = urlparse(page)
    if origin_fault(parsed) or parsed.query or parsed.fragment:
        raise RegistryError("registry provenance page URL is invalid")

def _validate_provenance_hashes(value: dict) -> None:
    remote, registry = value.get("remote_hash"), value.get("registry_hash")
    if remote is not None and not is_sha256_hex(remote):
        raise RegistryError("registry provenance field 'remote_hash' is invalid")
    if registry is not None and not is_sha256_hex(registry):
        raise RegistryError("registry provenance registry hash is invalid")
    if not is_sha256_hex(value["local_snapshot_hash"]):
        raise RegistryError("registry provenance local hash is invalid")
    for field in ("remote_hash_verified", "hash_verified"):
        if not isinstance(value.get(field, False), bool):
            raise RegistryError(f"registry provenance {field} is invalid")
    if (remote is not None and registry is not None and remote.lower() != registry.lower()
            and value.get("remote_hash_verified", True) and value.get("normalization") is None):
        raise RegistryError("registry provenance hashes disagree")

def _validate_provenance_files(files: object) -> None:
    if not isinstance(files, list) or not files or len(files) > MAX_FILES:
        raise RegistryError("registry provenance file manifest is invalid")
    sizes: dict[str, int] = {}
    for entry in files:
        if (not isinstance(entry, dict) or set(entry) - {"path", "sha256", "bytes"}
                or not isinstance(entry.get("path"), str)):
            raise RegistryError("registry provenance file manifest entry is invalid")
        path, size = entry["path"], entry.get("bytes")
        safe_join(Path("."), path, inspect_symlinks=False)
        if path in sizes:
            raise RegistryError("registry provenance file manifest has duplicate paths")
        if not is_sha256_hex(entry.get("sha256")):
            raise RegistryError("registry provenance file hash is invalid")
        if not isinstance(size, int) or size < 0:
            raise RegistryError("registry provenance file size is invalid")
        if size > MAX_FILE_BYTES:
            raise RegistryError("registry provenance file size exceeds the registry limit")
        sizes[path] = size
    if sum(sizes.values()) > MAX_TOTAL_FILE_BYTES or "SKILL.md" not in sizes:
        raise RegistryError("registry provenance file manifest is incomplete")

def _local_file_manifest(root: Path) -> tuple[list[dict], str]:
    """Hash the local text files represented by a provenance sidecar."""
    files: list[dict] = []
    total = 0
    try:
        paths = sorted_tree(
            root, lambda path: path.relative_to(root).as_posix(), Path.is_file)
    except OSError as exc:
        raise RegistryError(f"could not inspect skill files: {exc}") from exc
    for path in paths:
        if path.name == PROVENANCE_FILENAME:
            continue
        relative = path.relative_to(root).as_posix()
        safe_join(root, relative)
        try:
            if path.is_symlink():
                raise RegistryError("provenance cannot describe symlinked files")
            try:
                raw = read_regular_file(path, MAX_FILE_BYTES, follow_symlinks=False)
            except FileTooLarge:
                raise RegistryError("local skill files exceed the registry limit") from None
            if total + len(raw) > MAX_TOTAL_FILE_BYTES:
                raise RegistryError("local skill files exceed the registry limit")
            # ``read_text`` semantics: universal newlines, as the digest has always used.
            contents = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        except (OSError, UnicodeError, NotRegularFile, SymlinkNotAllowed) as exc:
            raise RegistryError(f"could not read skill file {relative!r}: {exc}") from exc
        size = len(contents.encode("utf-8"))
        if size > MAX_FILE_BYTES:
            raise RegistryError("local skill file exceeds the registry limit")
        total += size
        files.append({
            "path": relative,
            "sha256": hashlib.sha256(contents.encode("utf-8")).hexdigest(),
            "bytes": size,
            "contents": contents,
        })
    if len(files) > MAX_FILES or total > MAX_TOTAL_FILE_BYTES or not any(
        entry["path"] == "SKILL.md" for entry in files
    ):
        raise RegistryError("local skill files do not form a valid registry snapshot")
    return files, snapshot_hash(files)

def _reconcile_provenance(root: Path, value: dict) -> None:
    actual, actual_hash = _local_file_manifest(root)
    expected = sorted([
        {key: entry[key] for key in ("path", "sha256", "bytes")}
        for entry in value["files"]
    ], key=lambda entry: entry["path"])
    actual_public = [
        {key: entry[key] for key in ("path", "sha256", "bytes")}
        for entry in actual
    ]
    if expected != actual_public:
        raise RegistryError("registry provenance does not match local skill files")
    if actual_hash != value["local_snapshot_hash"]:
        raise RegistryError("registry provenance local hash does not match local files")

def _provenance_bytes(value: dict) -> bytes:
    """Serialize a validated provenance record to the exact sidecar bytes."""
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)
    except (TypeError, ValueError) as exc:
        raise RegistryError(f"could not serialize registry provenance: {exc}") from exc
    return (text + "\n").encode("utf-8")

def write_provenance(skill_dir: str | Path, provenance: dict) -> Path:
    """Atomically write a validated credential-free registry sidecar."""
    root = Path(skill_dir).expanduser()
    reject_registry_symlink_ancestors(root)
    if not root.is_dir() or root.is_symlink():
        raise RegistryError("skill directory for provenance does not exist safely")
    value = _validate_provenance(provenance)
    _reconcile_provenance(root, value)
    destination = root / PROVENANCE_FILENAME
    encoded = _provenance_bytes(value)
    fd, temporary = tempfile.mkstemp(prefix=".provenance-", suffix=".tmp", dir=root)
    try:
        fchmod_private(fd)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    except (OSError, TypeError, ValueError) as exc:
        Path(temporary).unlink(missing_ok=True)
        raise RegistryError(f"could not write registry provenance: {exc}") from exc
    sidecar_binding.bind_or_remove(root, PROVENANCE_FILENAME, destination, encoded, RegistryError)
    return destination

def _with_install_binding(value: dict, root: Path, raw: bytes) -> dict:
    """Return a copy carrying the read-time install-binding annotations.

    ``install_binding`` and ``trusted`` are annotations, never file fields: a
    sidecar that carries them is rejected by :func:`_validate_provenance`, so a
    forgery cannot claim its own trust.
    """
    state = sidecar_binding.binding_state(root, PROVENANCE_FILENAME, raw)
    result = dict(value)
    result["install_binding"] = state
    if state == "recorded":
        result["trusted"] = True
    else:
        result["trusted"] = False
        result["hash_verified"] = False
        result["remote_hash_verified"] = False
    return result

def locate_sidecar(skill_dir: str | Path) -> tuple[Path, Path] | None:
    """``(directory, sidecar path)`` when a sidecar exists there, else ``None``.

    The common answer -- no sidecar -- needs no ``Path``: building two of them
    (``expanduser`` and ``/``) cost more than the ``lstat`` they fed, once per
    skill on every list.  A leading ``~`` is the only spelling ``expanduser``
    rewrites, so it keeps the original path.
    """
    raw_dir = os.fspath(skill_dir)
    if raw_dir and not raw_dir.startswith("~") and not os.path.lexists(
        os.path.join(raw_dir, PROVENANCE_FILENAME)
    ):
        return None
    root = Path(skill_dir).expanduser()
    path = root / PROVENANCE_FILENAME
    return (root, path) if os.path.lexists(path) else None

def read_provenance(skill_dir: str | Path) -> dict | None:
    """Read and validate a registry provenance sidecar, if present.

    The existence probe comes first on purpose.  The ancestry walk below
    costs one ``lstat`` per component from the skill directory to the
    filesystem root, and it exists to protect *reading this file* -- so a
    library where nothing came from the registry was paying that walk for
    every skill on every read to guard a file that was not there
    (docs/24 §D1).  When the sidecar is present the guard still runs first,
    unchanged.
    """
    located = locate_sidecar(skill_dir)
    if located is None:
        return None
    root, path = located
    reject_registry_symlink_ancestors(root)
    if path.is_symlink():
        raise RegistryError("registry provenance sidecar cannot be a symlink")
    try:
        try:
            raw = read_regular_file(path, 256 * 1024, follow_symlinks=False)
        except FileTooLarge:
            raise RegistryError("registry provenance sidecar is too large") from None
        value = json.loads(raw.decode("utf-8"))
    except RegistryError:
        raise
    except (OSError, UnicodeError, ValueError) as exc:
        raise RegistryError(f"registry provenance sidecar is unreadable: {exc}") from exc
    value = _validate_provenance(value)
    _reconcile_provenance(root, value)
    return _with_install_binding(value, root, raw)
