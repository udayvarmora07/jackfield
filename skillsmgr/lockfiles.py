"""Read-only evidence for lockfiles written by the ``skills`` CLI.

The filesystem remains the source of truth.  This module never writes, caches,
or contacts the network: it only parses ``skills-lock.json`` (project lock,
versions 1 and 2) and ``.skill-lock.json`` (global lock, version 3), compares each
declared skill with its installed copy, and reports what the recorded hashes
say.  A hash mismatch is evidence that bytes or ordering differ -- never proof
of tampering or of an available update.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse, urlunparse

from .file_reads import FileTooLarge, NotRegularFile, SymlinkNotAllowed, read_regular_file, read_regular_file_with_stat, unique_keys


MAX_LOCK_BYTES = 4 * 1024 * 1024
MAX_LOCK_ENTRIES = 500
MAX_UNDECLARED = 500
MAX_HASH_FILES = 2_000
MAX_HASH_BYTES = 64 * 1024 * 1024
MAX_STRING = 512

PROJECT_LOCK_VERSION = 2
GLOBAL_LOCK_VERSION = 3
PROJECT_LOCK_FILENAME = "skills-lock.json"
GLOBAL_LOCK_FILENAME = ".skill-lock.json"
APM_LOCK_FILENAME = "apm.lock.yaml"
_APM_PROJECT_FILES = (("apm.yml", "apm-manifest"), (APM_LOCK_FILENAME, "apm-lock"))

_SKIP_DIRS = frozenset({".git", "node_modules"})
_SANITIZE_RE = re.compile(r"[^a-z0-9._]+")
_LOCK_VERSIONS = {"project": PROJECT_LOCK_VERSION, "global": GLOBAL_LOCK_VERSION}
_VERSION_KINDS = {1: "project", 2: "project", 3: "global"}
_ENTRY_FIELDS = (
    "source",
    "sourceType",
    "sourceUrl",
    "ref",
    "commit",
    "skillName",
    "skillPath",
    "version",
    "via",
    "subagents",
    "wellKnownDigest",
    "installMode",
    "installedAt",
    "updatedAt",
    "pluginName",
    "sourceBaseUrl",
)


class LockfileError(ValueError):
    """Raised when a bounded lockfile operation cannot be completed."""


class LockfileTooLarge(LockfileError):
    """Raised when a skill folder exceeds the local hashing budget."""


# One report request hashes at most this much in total, across every entry of
# every lock. Without it the per-skill budget alone allowed ~500 x 64 MiB per
# unauthenticated /api/doctor?hygiene=1 request (independent review, 2026-11-07).
MAX_REQUEST_HASH_FILES = 20_000
MAX_REQUEST_HASH_BYTES = 256 * 1024 * 1024


class _RequestBudget:
    __slots__ = ("files", "bytes")

    def __init__(self) -> None:
        self.files = 0
        self.bytes = 0

    def add(self, size: int) -> None:
        self.files += 1
        self.bytes += max(0, size)
        if self.files > MAX_REQUEST_HASH_FILES or self.bytes > MAX_REQUEST_HASH_BYTES:
            raise LockfileTooLarge("the report's total hashing budget is spent; "
                                   "remaining entries were not hashed")


_REQUEST_BUDGET: contextvars.ContextVar[_RequestBudget | None] = contextvars.ContextVar(
    "skillsmgr_lockfile_request_budget", default=None)


@contextmanager
def request_budget():
    """Bound the total file and byte work of one lock request."""
    token = _REQUEST_BUDGET.set(_RequestBudget())
    try:
        yield
    finally:
        _REQUEST_BUDGET.reset(token)


class _HashBudget:
    """Shared per-skill file/byte budget for both hash algorithms.

    It also charges the request-wide budget when one is active.
    """

    __slots__ = ("files", "bytes", "request")

    def __init__(self) -> None:
        self.files = 0
        self.bytes = 0
        self.request = _REQUEST_BUDGET.get()

    def add(self, size: int) -> None:
        self.files += 1
        self.bytes += max(0, size)
        _enforce_skill_budget(self.files, self.bytes)
        if self.request is not None:
            self.request.add(size)


def _enforce_skill_budget(files: int, size: int) -> None:
    if files > MAX_HASH_FILES:
        raise LockfileTooLarge(f"skill folder exceeds {MAX_HASH_FILES} files")
    if size > MAX_HASH_BYTES:
        raise LockfileTooLarge(f"skill folder exceeds {MAX_HASH_BYTES} bytes")


def bounded_text(value: object, limit: int = MAX_STRING) -> str:
    """Untrusted text as a bounded, NUL-free string for a JSON report."""
    text = value if isinstance(value, str) else str(value)
    text = text.replace("\x00", "\ufffd")
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "\u2026"


def sanitize_name(name: object) -> str:
    """Reproduce the ``skills`` CLI directory-name sanitisation."""
    text = (name if isinstance(name, str) else str(name)).lower()
    text = _SANITIZE_RE.sub("-", text)
    text = text.strip(".-")
    text = text[:255]
    return text or "unnamed-skill"


_WITHHELD_SOURCE = "source withheld (unparseable)"


def _parse_source(text: str):
    """Return ``(parsed_url, None)`` or ``(None, safe_label)``.

    Anything that cannot be parsed and rebuilt is withheld rather than echoed,
    because an unparsed string may still carry userinfo or a token.
    """
    if len(text) > 2048 or "\x00" in text:
        return None, _WITHHELD_SOURCE
    try:
        parsed = urlparse(text)
    except ValueError:
        return None, _WITHHELD_SOURCE
    if not parsed.scheme or not parsed.netloc:
        return None, (_WITHHELD_SOURCE if "@" in text else bounded_text(text))
    return parsed, None


def safe_source_url(value: object) -> str:
    """Return a credential-free source label with userinfo/query removed."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = value.strip()
    parsed, fallback = _parse_source(text)
    if parsed is None:
        return fallback
    host = parsed.hostname or ""
    netloc = f"[{host}]" if ":" in host else host
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    return bounded_text(urlunparse((parsed.scheme, netloc, parsed.path, "", "", "")))


def _directory_files(root: Path):
    """Yield regular-file entries without following symlinks or skipped dirs."""
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        is_symlink = entry.is_symlink()
                        is_dir = entry.is_dir(follow_symlinks=False)
                        is_file = entry.is_file(follow_symlinks=False)
                    except OSError as exc:
                        raise LockfileError("cannot inspect a skill folder entry") from exc
                    if is_symlink:
                        continue
                    if is_dir:
                        if entry.name not in _SKIP_DIRS:
                            stack.append(Path(entry.path))
                        continue
                    if is_file:
                        yield Path(entry.path)
        except OSError as exc:
            raise LockfileError("cannot read a skill folder directory") from exc


def _read_budgeted(path: Path, budget: _HashBudget) -> tuple[bytes, os.stat_result]:
    """Read one file under the hash budget; a file that grows still hits the cap."""
    size = path.stat().st_size
    budget.add(size)
    try:
        data, info = read_regular_file_with_stat(path, MAX_HASH_BYTES, follow_symlinks=False)
    except FileTooLarge:
        raise LockfileTooLarge(f"skill folder exceeds {MAX_HASH_BYTES} bytes") from None
    except (NotRegularFile, SymlinkNotAllowed) as exc:
        raise LockfileError(str(exc)) from exc
    if len(data) > size:
        budget.add(len(data) - size)
    return data, info


def computed_folder_hash(directory: str | Path, order: str = "codepoint") -> str:
    """Return the upstream ``computedHash`` for *directory* under *order*.

    ``order`` is ``"codepoint"`` (plain Python string order) or ``"casefold"``
    (a case-insensitive approximation of JavaScript's ICU ``localeCompare``).
    Neither is guaranteed to reproduce ICU ordering for arbitrary text; callers
    must treat a mismatch as one of the two possible explanations.
    """
    if order not in {"codepoint", "casefold"}:
        raise LockfileError(f"unsupported ordering {order!r}")
    root = Path(directory).expanduser()
    if not root.is_dir() or root.is_symlink():
        raise LockfileError("skill folder is not a readable directory")
    budget = _HashBudget()
    collected = []
    for path in _directory_files(root):
        try:
            relative = path.relative_to(root).as_posix()
            data, _ = _read_budgeted(path, budget)
        except OSError as exc:
            raise LockfileError(str(exc)) from exc
        key = (relative.casefold(), relative) if order == "casefold" else relative
        collected.append((key, relative, data))
    collected.sort(key=lambda item: item[0])
    digest = hashlib.sha256()
    for _key, relative, data in collected:
        digest.update(relative.encode("utf-8"))
        digest.update(data)
    return digest.hexdigest()


def portable_folder_hash(directory: str | Path) -> str:
    """Hash a project skill using the upstream version 2 portable format."""
    root = Path(directory).expanduser()
    if not root.is_dir() or root.is_symlink():
        raise LockfileError("skill folder is not a readable directory")
    root = root.resolve(strict=True)
    budget = _HashBudget()
    files = []
    _collect_portable_files(root, root, "", frozenset(), budget, files)
    digest = hashlib.sha256()
    for name, data in sorted(files, key=lambda item: item[0]):
        digest.update(name + b"\0" + str(len(data)).encode("ascii") + b"\0" + data)
    return digest.hexdigest()


def _collect_portable_files(root, directory, prefix, ancestors, budget, files):
    if directory in ancestors:
        return
    branch = ancestors | {directory}
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                budget.add(0)
                if entry.name == "metadata.json":
                    continue
                path = Path(entry.path)
                try:
                    target = path.resolve(strict=True)
                except (FileNotFoundError, RuntimeError):
                    if entry.is_symlink():
                        continue
                    raise
                if not target.is_relative_to(root):
                    continue
                relative = prefix + entry.name
                if target.is_dir():
                    if entry.name not in {".git", "__pycache__", "__pypackages__"}:
                        _collect_portable_files(root, target, relative + "/", branch, budget, files)
                elif target.is_file():
                    data, _ = _read_budgeted(target, budget)
                    if b"\0" not in data:
                        data = data.replace(b"\r\n", b"\n")
                    files.append((relative.replace("\\", "/").encode("utf-8"), data))
    except (OSError, ValueError) as exc:
        if isinstance(exc, LockfileError):
            raise
        raise LockfileError("cannot safely read skill folder") from exc


def _git_blob_digest(data: bytes) -> bytes:
    # SHA-1 is the Git object identifier format, not a security/trust digest.
    return hashlib.sha1(b"blob %d\x00" % len(data) + data, usedforsecurity=False).digest()


def _tree_entry_name(entry, as_enabled: bool) -> bytes:
    # This tool disables a skill by renaming SKILL.md to SKILL.md.disabled.
    # Compared under its enabled name, a disabled-but-unchanged skill matches
    # the upstream tree instead of reading as drift.
    name = "SKILL.md" if as_enabled and entry.name == "SKILL.md.disabled" else entry.name
    return name.encode("utf-8", "surrogateescape")


def _git_tree_digest(directory: Path, budget: _HashBudget, as_enabled: bool = False) -> bytes:
    rows = []
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                try:
                    if entry.is_symlink():
                        target = os.fsencode(os.readlink(entry.path))
                        budget.add(len(target))
                        rows.append((entry.name.encode("utf-8", "surrogateescape"),
                                     b"120000", _git_blob_digest(target)))
                    elif entry.is_dir(follow_symlinks=False):
                        if entry.name == ".git":
                            continue
                        child = _git_tree_digest(Path(entry.path), budget)
                        rows.append((entry.name.encode("utf-8", "surrogateescape"),
                                     b"40000", child))
                    elif entry.is_file(follow_symlinks=False):
                        path = Path(entry.path)
                        data, info = _read_budgeted(path, budget)
                        mode = b"100755" if info.st_mode & stat.S_IXUSR else b"100644"
                        rows.append((_tree_entry_name(entry, as_enabled),
                                     mode, _git_blob_digest(data)))
                except OSError as exc:
                    # An unreadable entry makes the tree unknowable; skipping
                    # it would report a false "differs".
                    raise LockfileError(f"cannot read {entry.name!r}") from exc
    except OSError as exc:
        raise LockfileError(str(exc)) from exc
    rows.sort(key=lambda row: row[0] + (b"/" if row[1] == b"40000" else b""))
    body = b"".join(
        mode + b" " + name + b"\x00" + digest for name, mode, digest in rows
    )
    return hashlib.sha1(b"tree %d\x00" % len(body) + body, usedforsecurity=False).digest()


def skill_folder_tree_sha(directory: str | Path, *, as_enabled: bool = False) -> str:
    """Return the local git tree object SHA-1 for *directory*.

    This is the same object hash GitHub reports as ``skillFolderHash`` for a
    skill folder, computed with the standard library only.
    """
    root = Path(directory).expanduser()
    if not root.is_dir() or root.is_symlink():
        raise LockfileError("skill folder is not a readable directory")
    return _git_tree_digest(root, _HashBudget(), as_enabled).hex()


def _invalid(path: Path, kind: str, reason: str) -> dict:
    return {
        "path": bounded_text(str(path)),
        "kind": kind,
        "state": "invalid",
        "reason": bounded_text(reason),
        "version": None,
        "entries": [],
        "omitted": 0,
        "total_entries": 0,
    }


def _lock_kind(version: object, kind: str | None) -> str | None:
    if isinstance(version, bool) or not isinstance(version, int):
        return None
    if kind is not None:
        return kind if _VERSION_KINDS.get(version) == kind else None
    return _VERSION_KINDS.get(version)


def _normalized_entry(name: str, value: dict) -> dict:
    entry = {"name": bounded_text(name, 128), "installed_name": sanitize_name(name),
             "source_path": _declared_source_path(value)}
    for key in _ENTRY_FIELDS:
        if key in value:
            entry[key] = bounded_text(value[key])
    for key in ("computedHash", "skillFolderHash"):
        if key in value:
            entry[key] = bounded_text(value[key], 128)
    return entry


def _missing_lock(target: Path, kind: str) -> dict:
    return {
        "path": bounded_text(str(target)),
        "kind": kind,
        "state": "missing",
        "reason": "lockfile is not present",
        "version": None,
        "entries": [],
        "omitted": 0,
        "total_entries": 0,
    }


unique_lock_object = unique_keys(lambda: LockfileError("duplicate JSON key in lockfile"))


def _load_lock_document(target: Path, kind: str) -> tuple[dict | None, dict | None]:
    """Return ``(payload, invalid_record)``; exactly one of the two is set."""
    try:
        raw = read_regular_file(target, MAX_LOCK_BYTES, follow_symlinks=False)
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_lock_object)
    except FileNotFoundError:
        return None, _missing_lock(target, kind)
    except SymlinkNotAllowed:
        return None, _invalid(target, kind, "lockfile is a symlink")
    except NotRegularFile:
        return None, _invalid(target, kind, "lock path is not a regular file")
    except FileTooLarge:
        return None, _invalid(target, kind, f"lockfile exceeds {MAX_LOCK_BYTES} bytes")
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        return None, _invalid(target, kind, f"lockfile cannot be read: {exc}")
    if not isinstance(data, dict):
        return None, _invalid(target, kind, "lockfile root is not an object")
    return data, None


def read_lock(path: str | Path, *, kind: str | None = None) -> dict:
    """Parse one lockfile into a bounded, JSON-safe evidence record."""
    target = Path(path).expanduser()
    if kind is not None and kind not in _LOCK_VERSIONS:
        raise LockfileError(f"unsupported lock kind {kind!r}")
    data, problem = _load_lock_document(target, kind or "unknown")
    if problem is not None:
        return problem
    resolved_kind = _lock_kind(data.get("version"), kind)
    if resolved_kind is None:
        return _invalid(
            target,
            kind or "unknown",
            f"unsupported lockfile version {data.get('version')!r}",
        )
    skills = data.get("skills")
    if not isinstance(skills, dict):
        return _invalid(target, resolved_kind, "lockfile skills is not an object")
    entries = []
    for name in sorted(skills, key=lambda item: (str(item).casefold(), str(item))):
        value = skills[name]
        if not isinstance(value, dict):
            return _invalid(target, resolved_kind, f"skill entry {name!r} is not an object")
        entries.append(_normalized_entry(str(name), value))
    omitted = max(0, len(entries) - MAX_LOCK_ENTRIES)
    return {
        "path": bounded_text(str(target)),
        "kind": resolved_kind,
        "state": "ok",
        "reason": "",
        "version": int(data["version"]),
        "entries": entries[:MAX_LOCK_ENTRIES],
        "omitted": omitted,
        "total_entries": len(entries),
    }


def _source_label(entry: dict) -> dict:
    label = safe_source_url(entry.get("sourceUrl"))
    if not label:
        # The fallback goes through the same credential stripping.
        label = safe_source_url(entry.get("source", ""))
    return {
        "label": label,
        "source_type": bounded_text(entry.get("sourceType", ""), 64),
    }


_TREE_DIFFERS = (
    "the local folder differs from the recorded upstream tree; this is not a "
    "tampering verdict (the upstream installer also omits metadata.json, "
    "__pycache__ and __pypackages__, so a folder that held them never matches)"
)
_ICU_ORDERING = (
    "ICU localeCompare ordering is not reproducible with the standard "
    "library; a mismatch may be ordering, not content"
)


def _computed_outcome(directory: Path, recorded: str) -> tuple[str, str]:
    for order in ("codepoint", "casefold"):
        if computed_folder_hash(directory, order) == recorded:
            return "match", ""
    return "mismatch_or_unverifiable", _ICU_ORDERING


def _portable_outcome(directory: Path, recorded: str) -> tuple[str, str]:
    if portable_folder_hash(directory) == recorded:
        return "match", ""
    return "differs_from_recorded_tree", "the local folder differs from the recorded portable hash"


def _tree_outcome(directory: Path, recorded: str) -> tuple[str, str]:
    if skill_folder_tree_sha(directory) == recorded:
        return "match", ""
    # Only a lone SKILL.md.disabled is renamed; with both documents present a
    # rename would create a duplicate tree entry.
    lone_disabled = (directory / "SKILL.md.disabled").is_file() and not (directory / "SKILL.md").exists()
    if lone_disabled and skill_folder_tree_sha(directory, as_enabled=True) == recorded:
        return "match", "matches the recorded tree once SKILL.md.disabled is read as SKILL.md"
    return "differs_from_recorded_tree", _TREE_DIFFERS


def _hash_outcome(directory: Path, entry: dict, mode: str) -> tuple[str, str]:
    """Return ``(hash_status, hash_reason)`` for one installed copy."""
    if _unsafe_portable_root(directory, mode):
        return "unverifiable", "symlinked installed root"
    recorded_key = "computedHash" if mode in {"computed", "portable"} else "skillFolderHash"
    recorded = entry.get(recorded_key, "")
    if not isinstance(recorded, str) or not recorded.strip():
        return "not_recorded", "the lockfile does not record a hash for this skill"
    recorded = recorded.strip().lower()
    outcome = {"computed": _computed_outcome, "portable": _portable_outcome,
               "tree": _tree_outcome}[mode]
    try:
        return outcome(directory, recorded)
    except LockfileTooLarge as exc:
        return "too_large", str(exc)
    except (LockfileError, OSError, RecursionError) as exc:
        return "unverifiable", _unverifiable_reason(exc)


def _unsafe_portable_root(directory: Path, mode: str) -> bool:
    return mode == "portable" and (directory.parent.is_symlink() or directory.parent.parent.is_symlink())


def _unverifiable_reason(exc: BaseException) -> str:
    if isinstance(exc, RecursionError):
        return "the skill folder nests too deeply to hash"
    return bounded_text(str(exc))


def _entry_evidence(entry: dict, installed_root: Path, mode: str) -> dict:
    directory = installed_root / entry.get('installed_name', sanitize_name(entry.get("name", "")))
    row = {
        "name": bounded_text(entry.get("name", ""), 128),
        "installed_path": bounded_text(str(directory)),
        "present": directory.is_dir(),
        "disabled": (directory / "SKILL.md.disabled").is_file(),
        "hash_status": "missing",
        "hash_reason": "",
        "source": _source_label(entry),
        "source_path": entry.get('source_path', {'state': 'not_recorded', 'resolution': 'unverified'}),
    }
    if not row["present"]:
        row["hash_reason"] = "the declared skill folder is not installed"
        return row
    if directory.is_symlink():
        row["hash_status"] = "unverifiable"
        row["hash_reason"] = "symlinked directory"
        return row
    row["hash_status"], row["hash_reason"] = _hash_outcome(directory, entry, mode)
    return row


def _declared_source_path(entry: dict) -> dict:
    """Observe source-path syntax, never resolve it against the installed root."""
    if 'skillPath' not in entry:
        return {'state': 'not_recorded', 'resolution': 'unverified'}
    value = entry['skillPath']
    if not isinstance(value, str):
        return {'state': 'unrecognized', 'resolution': 'unverified'}
    normalized = value.replace('\\', '/')
    if normalized in ('', '.', './', 'SKILL.md', './SKILL.md'):
        form = 'repository_root'
    else:
        form = 'document' if normalized.endswith('/SKILL.md') else 'directory_or_other'
    return {'state': 'declared', 'form': form, 'resolution': 'unverified',
            'parent_segments': '..' in normalized.split('/'),
            'truncated': len(value) > MAX_STRING}


def _installed_name_collisions(rows: list[dict], entries: list[dict]) -> list[dict]:
    """Different lock keys can normalize to the same local folder name."""
    groups: dict[str, list[dict]] = {}
    for row, entry in zip(rows, entries):
        key = entry.get('installed_name', sanitize_name(entry['name']))
        groups.setdefault(key, []).append(row)
    return [{'installed_path': group[0]['installed_path'], 'names': sorted(row['name'] for row in group)}
            for _key, group in sorted(groups.items()) if len(group) > 1]


def counts(rows: list[dict]) -> dict:
    result = {
        "declared": len(rows),
        "present": 0,
        "missing": 0,
        "match": 0,
        "differs": 0,
        "unverifiable": 0,
        "not_recorded": 0,
        "too_large": 0,
    }
    differing = {"mismatch_or_unverifiable", "differs_from_recorded_tree"}
    for row in rows:
        status = row["hash_status"]
        result["present"] += int(row["present"])
        result["missing"] += int(not row["present"])
        result["match"] += int(status == "match")
        result["differs"] += int(status in differing)
        result["unverifiable"] += int(status == "unverifiable")
        result["not_recorded"] += int(status == "not_recorded")
        result["too_large"] += int(status == "too_large")
    return result


def evaluated_lock(lock: dict, installed_root: Path, mode: str) -> dict:
    result = dict(lock)
    result["installed_root"] = bounded_text(str(installed_root))
    if lock.get("state") != "ok":
        result["entries"] = []
        result["counts"] = counts([])
        result["name_collisions"] = []
        return result
    rows = [
        _entry_evidence(entry, installed_root, mode)
        for entry in lock.get("entries", [])
    ]
    result["entries"] = rows
    result["counts"] = counts(rows)
    result["name_collisions"] = _installed_name_collisions(rows, lock.get('entries', []))
    return result


def _unavailable_lock(kind: str, reason: str) -> dict:
    return {
        "path": "",
        "kind": kind,
        "state": "unavailable",
        "reason": bounded_text(reason),
        "version": None,
        "entries": [],
        "omitted": 0,
        "total_entries": 0,
        "installed_root": "",
        "counts": counts([]),
    }


def _undeclared(installed_root: Path, lock: dict) -> dict:
    result = {"names": [], "total": 0, "truncated": False}
    if lock.get("state") != "ok" or not installed_root.is_dir():
        return result
    declared = {entry.get('installed_name', sanitize_name(entry.get("name", ""))) for entry in lock.get("entries", [])}
    try:
        names = sorted(
            item.name
            for item in installed_root.iterdir()
            if item.is_dir() and not item.is_symlink() and not item.name.startswith(".")
        )
    except OSError:
        return result
    names = [name for name in names if name not in declared]
    result["total"] = len(names)
    result["names"] = names[:MAX_UNDECLARED]
    result["truncated"] = len(names) > MAX_UNDECLARED
    return result


def _total_counts(locks: list[dict]) -> dict:
    total = counts([])
    for lock in locks:
        for key, value in lock.get("counts", {}).items():
            total[key] = total.get(key, 0) + int(value)
    return total


def unavailable_evidence(reason: str) -> dict:
    """Return the lockfile section shape when evidence cannot be gathered."""
    return {
        "policy": "read-only evidence; a hash mismatch is not a tampering verdict",
        "global": _unavailable_lock("global", reason),
        "project": _unavailable_lock("project", "no project root context is available"),
        "undeclared": {"names": [], "total": 0, "truncated": False},
        "summary": counts([]),
        "unavailable_signals": [
            {"signal": "lockfiles", "explanation": bounded_text(reason)}
        ],
        "limits": {
            "max_lock_bytes": MAX_LOCK_BYTES,
            "max_lock_entries": MAX_LOCK_ENTRIES,
            "max_undeclared": MAX_UNDECLARED,
            "max_hash_files": MAX_HASH_FILES,
            "max_hash_bytes": MAX_HASH_BYTES,
        },
    }


def lockfile_evidence(
    home: str | Path | None,
    project_root: str | Path | None = None,
    xdg_state_home: str | Path | None = None,
) -> dict:
    """Build the read-only lockfile evidence section for a hygiene report."""
    with request_budget():
        return _lockfile_evidence(home, project_root, xdg_state_home)


def _apm_project_signals(project_path: Path) -> list[dict]:
    signals = []
    for filename, signal in _APM_PROJECT_FILES:
        path = project_path / filename
        try:
            mode = path.lstat().st_mode
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            explanation = f"{filename} could not be inspected"
        else:
            if not stat.S_ISREG(mode):
                continue
            explanation = f"{filename} is present; YAML parsing is not available in the standard library"
        signals.append({
            "signal": signal,
            "explanation": explanation,
            "path": bounded_text(str(path)),
        })
    return signals


def _lockfile_evidence(home, project_root, xdg_state_home) -> dict:
    if home is None:
        return unavailable_evidence("home directory is not resolvable")
    home_path = Path(home).expanduser()
    global_path = (
        Path(xdg_state_home).expanduser() / "skills" / GLOBAL_LOCK_FILENAME
        if xdg_state_home
        else home_path / ".agents" / GLOBAL_LOCK_FILENAME
    )
    global_lock = evaluated_lock(
        read_lock(global_path, kind="global"),
        home_path / ".agents" / "skills",
        "tree",
    )
    signals = []
    if project_root is None:
        project_lock = _unavailable_lock(
            "project", "no project root context is available to this report"
        )
    else:
        project_path = Path(project_root).expanduser()
        project_installed = project_path / ".agents" / "skills"
        project_document = read_lock(project_path / PROJECT_LOCK_FILENAME, kind="project")
        project_lock = evaluated_lock(
            project_document,
            project_installed,
            _project_hash_mode(project_document),
        )
        signals = _apm_project_signals(project_path)
    return {
        "policy": "read-only evidence; a hash mismatch is not a tampering verdict",
        "global": global_lock,
        "project": project_lock,
        "undeclared": _undeclared(home_path / ".agents" / "skills", global_lock),
        "summary": _total_counts([global_lock, project_lock]),
        "unavailable_signals": signals,
        "limits": {
            "max_lock_bytes": MAX_LOCK_BYTES,
            "max_lock_entries": MAX_LOCK_ENTRIES,
            "max_undeclared": MAX_UNDECLARED,
            "max_hash_files": MAX_HASH_FILES,
            "max_hash_bytes": MAX_HASH_BYTES,
        },
    }


def _project_hash_mode(document: dict) -> str:
    return "portable" if document.get("version") == 2 else "computed"


__all__ = [
    "LockfileError",
    "LockfileTooLarge",
    "sanitize_name",
    "safe_source_url",
    "computed_folder_hash",
    "portable_folder_hash",
    "skill_folder_tree_sha",
    "read_lock",
    "lockfile_evidence",
    "unavailable_evidence",
]
