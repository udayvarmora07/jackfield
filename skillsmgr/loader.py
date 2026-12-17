"""Shared SKILL.md loader and directory scanner. The filesystem is the source of truth."""

from __future__ import annotations

import os
import stat
import time
from pathlib import Path

from .atomic_io import EDIT_STAGE_PREFIX, IS_WINDOWS, WINDOWS_RETRY_DELAY
from .frontmatter import FrontmatterError, parse_frontmatter
from .observations import document_observations
from . import documents, path_safety
from .documents import (
    ACTIVE_DOCUMENT,
    DISABLED_DOCUMENT,
    DOCUMENT_NAMES,
    read_skill_text,
)
from .errors import SkillNotFound, StoreError
from .tokens import estimate as _estimate_tokens
from .registry_provenance import read_provenance
from .document_cache import (
    document_cache_key,
    document_cache_lookup,
    document_cache_store,
    document_reuse_worthwhile,
    isolated_record,
)
from .names import validate_skill_name


def _coerce_str(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def required_field_gaps(data: dict) -> list[str]:
    """Return the required frontmatter fields a document is missing.

    BUG-2: must agree with ``validator.validate_text``.
    """
    gaps: list[str] = []
    for field in ("name", "description"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            gaps.append(field)
    return gaps


# Windows reader retry: see ``documents.WINDOWS_READ_ATTEMPTS``. Only
# ``PermissionError`` ("delete pending") is retried, never an absent document.


#: ``(text, disabled, read_error, conflict, link_escape)``
_Probe = tuple[str | None, int, str | None, bool, bool]


def _probe_document(skill_dir: Path) -> _Probe:
    attempts = documents.WINDOWS_READ_ATTEMPTS if IS_WINDOWS else 1
    for attempt in range(1, attempts + 1):
        try:
            return _probe_once(skill_dir)
        except _UnreadableDocument as exc:
            if not exc.transient or attempt == attempts:
                return exc.result
            time.sleep(WINDOWS_RETRY_DELAY)
    raise AssertionError("unreachable")  # pragma: no cover


class _UnreadableDocument(Exception):
    """The probe's "cannot be read" row; ``transient`` for a PermissionError."""

    def __init__(self, candidate: Path, disabled: int, exc: OSError):
        super().__init__()
        self.result = (None, disabled, f"{candidate} cannot be read ({exc.strerror or exc})", False, False)
        self.transient = isinstance(exc, PermissionError)


def _read_candidate(candidate: Path, skill_dir: Path, disabled: int) -> _Probe | None:
    """One document candidate, or ``None`` when it does not exist.

    A document that is a link out of the skill folder is reported as a link
    escape without reading it (SCOPE-2); a link staying inside is read.
    """
    try:
        os.stat(candidate)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        raise _UnreadableDocument(candidate, disabled, exc)
    if documents.document_link_escapes(candidate, skill_dir):
        return (None, disabled,
                f"{candidate.name} is a link to a file outside this skill's folder", False, True)
    try:
        text, decode_error = read_skill_text(candidate)
    except OSError as exc:
        raise _UnreadableDocument(candidate, disabled, exc)
    other = DISABLED_DOCUMENT if not disabled else ACTIVE_DOCUMENT
    # ``os.path.isfile`` never raises for an unreadable path, unlike
    # ``Path.is_file`` before 3.14, and is cheaper.
    return text, disabled, decode_error, os.path.isfile(os.path.join(os.fspath(skill_dir), other)), False


def _probe_once(skill_dir: Path) -> _Probe:
    """Pick a skill's document: ``(text, disabled, read_error, conflict, link_escape)``.

    Unreadable files are reported, not raised (SCOPE-4).

    **[SPEC]** Existence uses :func:`os.stat`: ``Path.is_file()`` raises
    ``PermissionError`` in an unreadable directory up to Python 3.13 and returns
    False in 3.14 (issue #13).
    """
    for filename, disabled in ((ACTIVE_DOCUMENT, 0), (DISABLED_DOCUMENT, 1)):
        result = _read_candidate(skill_dir / filename, skill_dir, disabled)
        if result is not None:
            return result
    return None, 0, None, False, False


def name_is_addressable(name: str) -> bool:
    """True when *name* passes the canonical skill-name rule (BUG-10, SCOPE-14).

    The filesystem can hold names every writer refuses; those rows stay visible
    but marked.
    """
    try:
        validate_skill_name(name)
    except ValueError:
        return False
    return True


def _degraded_record(
    skill_dir: Path, decode_error: str, *, disabled: int = 0,
    document_missing: bool = False, missing_required: list[str] | None = None,
    link_escape: bool = False,
) -> dict:
    """The one malformed-row shape for a document that cannot be loaded."""
    token = _estimate_tokens("")
    record = {
        "name": skill_dir.name,
        "disabled": disabled,
        "malformed": True,
        "document_missing": document_missing,
        "decode_error": decode_error,
        "document_conflict": False,
        "missing_required": missing_required or [],
        "addressable": name_is_addressable(skill_dir.name),
        "description": "",
        "body": "",
        "category": "uncategorized",
        "license": None,
        "version": None,
        "tokens": token["tokens"],
        "tokens_method": token["method"],
        "tokens_pct": token["pct_window"],
        "chars": token["chars"],
    }
    if link_escape:
        record["link_escape"] = True
    record.update(document_observations(skill_dir, "", {}))
    return record


def _link_escape_record(skill_dir: Path, reason: str, *, disabled: int = 0) -> dict:
    return _degraded_record(skill_dir, reason, disabled=disabled, link_escape=True)


def _peer_link_record(skill_dir: Path, link_roots: tuple[Path, ...]) -> dict | None:
    """Read a skill directory that links into another managed scope root.

    SCOPE-2: followed only if the target is inside ``link_roots`` and passes
    that root's containment guard; the row is marked read-only. ``None`` means
    not followable.
    """
    if not link_roots:
        return None
    try:
        target = Path(os.path.realpath(skill_dir))
        if not target.is_dir():
            return None
    except OSError:
        return None
    peer = path_safety.peer_target(target, link_roots)
    if peer is None:
        return None
    peer_root, contained = peer
    try:
        record = load_skill(contained)
    except (SkillNotFound, OSError):
        return None
    # Named after the link: that is the entry in this folder, and what reads address.
    record["name"] = skill_dir.name
    record["addressable"] = name_is_addressable(skill_dir.name)
    record["path"] = str(skill_dir)
    record["linked_to"] = str(target)
    record["link_target_root"] = str(peer_root)
    record["read_only"] = True
    record["link_followed"] = True
    return record


def _unreadable_record(skill_dir: Path, read_error: str, disabled: int) -> dict:
    return _degraded_record(skill_dir, read_error, disabled=disabled)


def _registry_provenance_fields(skill_dir: Path) -> dict:
    """The registry sidecar answer for one skill.

    Never cached: the sidecar and the files it covers can change without
    ``SKILL.md`` changing.
    """
    try:
        provenance = read_provenance(skill_dir)
    except (OSError, StoreError) as exc:
        return {"registry_provenance_error": str(exc)}
    return {"registry_provenance": provenance} if provenance is not None else {}


def _apply_registry_provenance(record: dict, fields: dict) -> dict:
    record.pop("registry_provenance", None)
    record.pop("registry_provenance_error", None)
    record.update(fields)
    if "registry_provenance_error" in fields:
        # A stale or malformed sidecar is drift, never silent trust.
        record["malformed"] = True
    return record


def _load_failure(skill_dir: Path, disabled: int, read_error: str | None,
                  link_escape: bool, include_husks: bool) -> dict:
    """The row for a skill whose document could not be used, or the husk/raise for none."""
    if read_error is None:
        if include_husks:
            husk = husk_record(skill_dir)
            husk["path"] = str(skill_dir)
            return husk
        raise SkillNotFound(
            f"skill '{skill_dir.name}' has no SKILL.md (or SKILL.md.disabled)"
        )
    if link_escape:
        return _link_escape_record(skill_dir, read_error, disabled=disabled)
    return _unreadable_record(skill_dir, read_error, disabled)


def load_skill(
    skill_dir: Path, *, include_husks: bool = False, reuse: bool = True
) -> dict:
    """Load one skill directory (SKILL.md or SKILL.md.disabled).

    Undecodable or unreadable documents become ``malformed`` rows (issue #13,
    SCOPE-4). A directory with no document raises ``SkillNotFound`` unless
    ``include_husks`` (STORE-13). ``reuse=False`` skips the derived-record cache.
    """
    text, disabled, read_error, conflict, link_escape = _probe_document(skill_dir)
    if text is None:
        return _load_failure(skill_dir, disabled, read_error, link_escape, include_husks)
    decode_error = read_error
    cache_key = None
    if reuse:
        # Everything below depends only on these bytes plus ``disabled`` and
        # ``conflict``, so it can be reused. The probe still runs first, so
        # filesystem changes are observed (docs/24 §D1).
        cache_key = document_cache_key(
            skill_dir,
            DISABLED_DOCUMENT if disabled else ACTIVE_DOCUMENT,
            text,
            disabled,
            conflict,
            decode_error,
        )
        cached = document_cache_lookup(cache_key)
        if cached is not None:
            return _apply_registry_provenance(
                cached, _registry_provenance_fields(skill_dir)
            )
    # The next toggle would destroy the second document, so never report a
    # mixed state as healthy.
    malformed = decode_error is not None or conflict
    try:
        data, body = parse_frontmatter(text)
    except FrontmatterError:
        data, body = {}, text
        malformed = True
    gaps = required_field_gaps(data)
    if gaps:
        malformed = True
    metadata = data.get("metadata")
    category = "uncategorized"
    if isinstance(metadata, dict) and isinstance(metadata.get("category"), str):
        category = metadata["category"] or "uncategorized"
    raw_text = text or ""
    tok = _estimate_tokens(raw_text)
    # BUG-10: never show replacement-character text as a description.
    description = "" if decode_error is not None else _coerce_str(data.get("description"))
    record = {
        "name": skill_dir.name,
        "disabled": disabled,
        "malformed": malformed,
        "document_missing": False,
        "decode_error": decode_error,
        "encoding_error": decode_error is not None,
        "document_conflict": conflict,
        "missing_required": gaps,
        "addressable": name_is_addressable(skill_dir.name),
        "description": description,
        "body": body,
        "category": category,
        "license": data.get("license"),
        "version": _coerce_str(data.get("version")) if data.get("version") else None,
        "tokens": tok["tokens"],
        "tokens_method": tok["method"],
        "tokens_pct": tok["pct_window"],
        "chars": tok["chars"],
    }
    record.update(document_observations(skill_dir, raw_text, data))
    # Store a copy because callers annotate the record. The sidecar answer is
    # deliberately not cached.
    if cache_key is not None:
        document_cache_store(cache_key, isolated_record(record))
    return _apply_registry_provenance(record, _registry_provenance_fields(skill_dir))


def husk_record(skill_dir: Path) -> dict:
    """Build the drift row for a directory that holds no skill document (STORE-13)."""
    return _degraded_record(
        skill_dir, f"{skill_dir} holds no SKILL.md (or SKILL.md.disabled)",
        document_missing=True, missing_required=["name", "description"],
    )


def _document_dirs(entries) -> set[Path]:
    """Parent directories of every skill document among *entries*.

    One ``rglob("*")`` walk instead of one per document name.
    """
    return {path.parent for path in entries if path.name in DOCUMENT_NAMES}


_SCAN_EVENT_LIMIT = 100
DOCTOR_RESCAN_EVENT = "recursive document name is a directory; separate scans required"


def _scan_degraded(collector, reason: str) -> None:
    """Record bounded, fixed-text scan failures without exposing filesystem data."""
    if collector is None:
        return
    if len(collector) < _SCAN_EVENT_LIMIT:
        collector.append({"section": "scope-scan", "reason": reason})
    elif len(collector) == _SCAN_EVENT_LIMIT:
        collector.append({"section": "scope-scan", "reason": "additional scan failures omitted", "truncated": True})


def _diagnostic_document_dirs(
    root: Path, collector, include_husks: bool = False, *, stop_at_skill: bool = False,
) -> set[Path]:
    """Walk without following directory links, surfacing suppressed walk errors."""
    def onerror(_exc):
        _scan_degraded(collector, "recursive directory enumeration failed")

    candidates: set[Path] = set()
    needs_rescan = False
    for directory, dirs, files in os.walk(root, onerror=onerror, followlinks=False):
        folder = Path(directory)
        if stop_at_skill and folder == root:
            # Keep the flat scan's handling of top-level skill aliases.
            candidates.update(folder / name for name in dirs if (folder / name).is_symlink())
            continue
        has_file = any(name in DOCUMENT_NAMES for name in files)
        if has_file:
            candidates.add(folder)
            if stop_at_skill:
                dirs.clear()
        elif include_husks and any(name in DOCUMENT_NAMES for name in dirs):
            needs_rescan = True
    if needs_rescan and collector is not None:
        # Stays visible even when other collector events hit their cap.
        collector.append({'section': 'scope-scan', 'reason': DOCTOR_RESCAN_EVENT})
    return candidates


def _diagnostic_flat_candidates(root: Path, collector) -> list[Path]:
    """Enumerate directories explicitly, leaving symlink validation to the caller."""
    candidates = []
    for child in root.iterdir():
        try:
            mode = child.lstat().st_mode
        except OSError:
            _scan_degraded(collector, "candidate could not be inspected")
            continue
        if stat.S_ISLNK(mode):
            try:
                mode = child.stat().st_mode
            except FileNotFoundError:
                continue
            except OSError:
                _scan_degraded(collector, "candidate could not be inspected")
                continue
        if stat.S_ISDIR(mode):
            candidates.append(child)
    return sorted(candidates)


def _diagnostic_has_document(child: Path, collector) -> bool | None:
    """None means inspection failed."""
    found = False
    try:
        for name in DOCUMENT_NAMES:
            try:
                (child / name).lstat()
                found = True
            except FileNotFoundError:
                pass
        # Distinguish a missing candidate from an ordinary empty directory.
        if not found:
            child.lstat()
    except OSError:
        _scan_degraded(collector, "skill candidate could not be inspected")
        return None
    return found


def scan_dir(
    root: Path,
    *,
    recursive: bool = False,
    include_husks: bool = False,
    annotate_paths: bool = False,
    link_roots: tuple[Path, ...] = (),
    collector: list[dict] | None = None,
    stop_at_skill: bool = False,
) -> list[dict]:
    """Scan a skill root, optionally walking nested skill directories.

    ``stop_at_skill`` skips the children of each skill folder, disabled ones
    included. Unreadable documents are kept as ``malformed`` (issue #13).
    ``include_husks`` reports subdirectories with no document (STORE-13).
    ``annotate_paths`` sets ``path`` on every entry. ``link_roots`` are resolved
    peer roots whose links are followed read-only (SCOPE-2).
    """
    entries: list[dict] = []
    try:
        is_dir = stat.S_ISDIR(root.stat().st_mode) if collector is not None else root.is_dir()
    except FileNotFoundError:
        return entries
    except OSError:
        _scan_degraded(collector, "scope root could not be inspected")
        return entries
    if not is_dir:
        _scan_degraded(collector, "scope root is not a directory")
        return entries
    # SEC-10: resolve the root once per scan.
    try:
        resolved_root = Path(root).expanduser().resolve()
    except (OSError, RuntimeError):
        _scan_degraded(collector, "scope root could not be resolved")
        return entries
    if recursive:
        try:
            if collector is not None or stop_at_skill:
                candidates = sorted(_diagnostic_document_dirs(
                    root, collector, include_husks, stop_at_skill=stop_at_skill,
                ))
            else:
                candidates = sorted(_document_dirs(root.rglob("*")))
        except OSError:
            _scan_degraded(collector, "recursive directory enumeration failed")
            try:
                candidates = sorted(_document_dirs(root.glob("*")))
            except OSError:
                return entries
    else:
        try:
            candidates = (_diagnostic_flat_candidates(root, collector) if collector is not None else
                          sorted(path for path in root.iterdir() if os.path.isdir(path)))
        except OSError:
            _scan_degraded(collector, "scope directory enumeration failed")
            return entries
    reuse = document_reuse_worthwhile(len(candidates))
    for child in candidates:
        if child == root:
            continue
        # Fast path for direct children: ``relative_to`` was costly (docs/24 §D1).
        if child.parent == root:
            relative_parts: tuple[str, ...] = (child.name,)
        else:
            try:
                relative_parts = child.relative_to(root).parts
            except (ValueError, OSError):
                _scan_degraded(collector, "candidate path could not be inspected")
                continue
        if relative_parts[0].startswith(EDIT_STAGE_PREFIX):
            continue
        try:
            # A non-canonical name is not an escape (SCOPE-14).
            named = path_safety.contained_entry_under(
                resolved_root, *relative_parts, check_name=False
            )
        except ValueError as exc:
            # SCOPE-2: report an out-of-root link as drift rather than hiding it
            # (``sneck install`` symlinks unless ``--copy``). A link into a
            # peer root is followed read-only.
            followed = _peer_link_record(child, link_roots)
            if followed is not None:
                entries.append(followed)
                continue
            entry = _link_escape_record(child, str(exc))
            # No contained path exists, but callers must show where it is.
            entry["path"] = str(child)
            entries.append(entry)
            continue
        # A non-canonical directory with no document (Codex's `.system/`, an
        # empty `.git`) stays visible as a husk: the Inbox relies on it to say
        # "Not a skill" (docs/08).
        keep_husk = include_husks or (
            len(relative_parts) == 1 and not name_is_addressable(relative_parts[0])
        )
        observed_document: bool | None = True
        if collector is not None and not recursive:
            try:
                if not stat.S_ISDIR(named.stat().st_mode):
                    continue
            except OSError:
                _scan_degraded(collector, "skill candidate could not be inspected")
                continue
            observed_document = _diagnostic_has_document(named, collector)
            if observed_document is None:
                continue
            if not observed_document and not keep_husk:
                continue
        try:
            entry = load_skill(
                named, include_husks=keep_husk, reuse=reuse
            )
            if recursive:
                entry["path"] = str(child)
            elif annotate_paths:
                entry["path"] = str(named)
            entries.append(entry)
        except SkillNotFound:
            if observed_document:
                _scan_degraded(collector, "skill candidate could not be loaded")
            continue
        except OSError:
            _scan_degraded(collector, "skill candidate could not be loaded")
            continue
    return sorted(entries, key=lambda item: (item["name"].lower(), item.get("path", "")))
