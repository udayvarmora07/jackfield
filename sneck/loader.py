"""Shared SKILL.md loader and directory scanner. The filesystem is the source of truth."""

from __future__ import annotations

import hashlib
import os
import stat
import time
from collections.abc import Collection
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


def _skill_dir_name(skill_dir: Path | str) -> str:
    return skill_dir.name if isinstance(skill_dir, Path) else os.path.basename(skill_dir)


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


def _probe_document(skill_dir: Path | str, skill_dir_text: str | None = None) -> _Probe:
    attempts = documents.WINDOWS_READ_ATTEMPTS if IS_WINDOWS else 1
    for attempt in range(1, attempts + 1):
        try:
            return _probe_once(skill_dir, skill_dir_text)
        except _UnreadableDocument as exc:
            if not exc.transient or attempt == attempts:
                return exc.result
            time.sleep(WINDOWS_RETRY_DELAY)
    raise AssertionError("unreachable")  # pragma: no cover


class _UnreadableDocument(Exception):
    """The probe's "cannot be read" row; ``transient`` for a PermissionError."""

    def __init__(self, candidate: str | Path, disabled: int, exc: OSError):
        super().__init__()
        self.result = (None, disabled, f"{candidate} cannot be read ({exc.strerror or exc})", False, False)
        self.transient = isinstance(exc, PermissionError)


def _read_candidate(
    candidate: str | Path, skill_dir_text: str, disabled: int
) -> _Probe | None:
    """One document candidate, or ``None`` when it does not exist.

    A document that is a link out of the skill folder is reported as a link
    escape without reading it (SCOPE-2); a link staying inside is read.
    """
    try:
        mode = os.lstat(candidate).st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        raise _UnreadableDocument(candidate, disabled, exc)
    if stat.S_ISLNK(mode):
        try:
            os.stat(candidate)
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as exc:
            raise _UnreadableDocument(candidate, disabled, exc)
    if documents.document_link_escapes(candidate, skill_dir_text, mode=mode):
        return (None, disabled,
                f"{os.path.basename(candidate)} is a link to a file outside this skill's folder", False, True)
    try:
        text, decode_error = read_skill_text(candidate)
    except OSError as exc:
        raise _UnreadableDocument(candidate, disabled, exc)
    other = DISABLED_DOCUMENT if not disabled else ACTIVE_DOCUMENT
    # ``os.path.isfile`` never raises for an unreadable path, unlike
    # ``Path.is_file`` before 3.14, and is cheaper.
    return text, disabled, decode_error, os.path.isfile(os.path.join(skill_dir_text, other)), False


def _probe_once(skill_dir: Path | str, skill_dir_text: str | None = None) -> _Probe:
    """Pick a skill's document: ``(text, disabled, read_error, conflict, link_escape)``.

    Unreadable files are reported, not raised (SCOPE-4).

    **[SPEC]** Existence uses :func:`os.stat`: ``Path.is_file()`` raises
    ``PermissionError`` in an unreadable directory up to Python 3.13 and returns
    False in 3.14 (issue #13).
    """
    if skill_dir_text is None:
        skill_dir_text = str(skill_dir)
    for filename, disabled in ((ACTIVE_DOCUMENT, 0), (DISABLED_DOCUMENT, 1)):
        result = _read_candidate(
            os.path.join(skill_dir_text, filename), skill_dir_text, disabled
        )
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


def _registry_provenance_fields(skill_dir: Path | str) -> dict:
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


def _load_failure(skill_dir: Path | str, disabled: int, read_error: str | None,
                  link_escape: bool, include_husks: bool) -> dict:
    """The row for a skill whose document could not be used, or the husk/raise for none."""
    if isinstance(skill_dir, str):
        skill_dir = Path(skill_dir)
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


def _other_declared_name(data: dict, folder_name: str) -> dict:
    """The header's ``name`` when it differs from the folder, else nothing."""
    declared = data.get("name")
    if isinstance(declared, str) and declared != folder_name:
        return {"declared_name": declared}
    return {}


def load_skill(
    skill_dir: Path | str, *, include_husks: bool = False, reuse: bool = True
) -> dict:
    """Load one skill directory (SKILL.md or SKILL.md.disabled).

    Undecodable or unreadable documents become ``malformed`` rows (issue #13,
    SCOPE-4). A directory with no document raises ``SkillNotFound`` unless
    ``include_husks`` (STORE-13). ``reuse=False`` skips the derived-record cache.
    """
    if isinstance(skill_dir, Path):
        skill_dir_text = str(skill_dir)
        skill_name = skill_dir.name
    else:
        skill_dir_text = skill_dir
        skill_name = os.path.basename(skill_dir)
    text, disabled, read_error, conflict, link_escape = _probe_document(skill_dir, skill_dir_text)
    if text is None:
        return _load_failure(skill_dir, disabled, read_error, link_escape, include_husks)
    decode_error = read_error
    text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    cache_key = None
    if reuse:
        # Everything below depends only on these bytes plus ``disabled`` and
        # ``conflict``, so it can be reused. The probe still runs first, so
        # filesystem changes are observed (docs/24 §D1).
        cache_key = document_cache_key(
            skill_dir_text,
            DISABLED_DOCUMENT if disabled else ACTIVE_DOCUMENT,
            text,
            disabled,
            conflict,
            decode_error,
            content_hash=text_hash,
        )
        cached = document_cache_lookup(cache_key)
        if cached is not None:
            return _apply_registry_provenance(
                cached, _registry_provenance_fields(skill_dir_text)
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
    tok = _estimate_tokens(raw_text, content_hash=text_hash)
    # BUG-10: never show replacement-character text as a description.
    description = "" if decode_error is not None else _coerce_str(data.get("description"))
    record = {
        "name": skill_name,
        "disabled": disabled,
        "malformed": malformed,
        "document_missing": False,
        "decode_error": decode_error,
        "encoding_error": decode_error is not None,
        "document_conflict": conflict,
        "missing_required": gaps,
        "addressable": name_is_addressable(skill_name),
        "description": description,
        "body": body,
        "category": category,
        "license": data.get("license"),
        "version": _coerce_str(data.get("version")) if data.get("version") else None,
        "tokens": tok["tokens"],
        "tokens_method": tok["method"],
        "tokens_pct": tok["pct_window"],
        "chars": tok["chars"],
        **_other_declared_name(data, skill_name),
    }
    record.update(document_observations(
        skill_dir, raw_text, data, content_hash=text_hash, normalized_path=skill_dir_text
    ))
    # Store a copy because callers annotate the record. The sidecar answer is
    # deliberately not cached.
    if cache_key is not None:
        document_cache_store(cache_key, isolated_record(record))
    return _apply_registry_provenance(record, _registry_provenance_fields(skill_dir_text))


def husk_record(skill_dir: Path) -> dict:
    """Build the drift row for a directory that holds no skill document (STORE-13)."""
    return _degraded_record(
        skill_dir, f"{skill_dir} holds no SKILL.md (or SKILL.md.disabled)",
        document_missing=True, missing_required=["name", "description"],
    )


def _index_failure(
    skill_dir: Path | str, *, disabled: int = 0, document_missing: bool = False,
    path: str | None = None,
) -> dict:
    """Minimal loader row for a document that cannot feed the index."""
    name = skill_dir.name if isinstance(skill_dir, Path) else os.path.basename(skill_dir)
    record = {
        "name": name,
        "disabled": disabled,
        "document_missing": document_missing,
        "description": "",
        "body": "",
        "category": "uncategorized",
        "license": None,
        "version": None,
    }
    if path is not None:
        record["path"] = path
    return record


def _index_record(skill_dir: Path | str, text: str, decode_error: str | None, disabled: int) -> dict:
    """Derive only the fields a resync persists, using the full loader's rules."""
    try:
        data, body = parse_frontmatter(text)
    except FrontmatterError:
        data, body = {}, text
    metadata = data.get("metadata")
    category = "uncategorized"
    if isinstance(metadata, dict) and isinstance(metadata.get("category"), str):
        category = metadata["category"] or "uncategorized"
    name = skill_dir.name if isinstance(skill_dir, Path) else os.path.basename(skill_dir)
    return {
        "name": name,
        "disabled": disabled,
        "document_missing": False,
        # BUG-10: replacement-character text is never a description.
        "description": "" if decode_error is not None else _coerce_str(data.get("description")),
        "body": body,
        "category": category,
        "license": data.get("license"),
        "version": _coerce_str(data.get("version")) if data.get("version") else None,
    }


def load_skill_index(
    skill_dir: Path | str, *, include_husks: bool = False, reuse: bool = True
) -> dict:
    """Index-only load: no tokens, hashes, observations, cache or provenance.

    ``reuse`` is accepted so this can be passed as ``scan_dir``'s loader without
    a special call site; a fresh probe still observes every filesystem change.
    Only ``resync`` uses it -- readers and exports keep the full loader.
    """
    if isinstance(skill_dir, Path):
        skill_dir_text = str(skill_dir)
    else:
        skill_dir_text = skill_dir
    text, disabled, read_error, _conflict, _link_escape = _probe_document(skill_dir, skill_dir_text)
    if text is None:
        if read_error is None:
            if not include_husks:
                raise SkillNotFound(
                    f"skill '{_skill_dir_name(skill_dir)}' has no SKILL.md (or SKILL.md.disabled)"
                )
            return _index_failure(skill_dir, document_missing=True, path=skill_dir_text)
        return _index_failure(skill_dir, disabled=disabled)
    return _index_record(skill_dir, text, read_error, disabled)


def _document_dirs(entries) -> set[Path]:
    """Parent directories of every skill document among *entries*.

    One ``rglob("*")`` walk instead of one per document name.
    """
    return {path.parent for path in entries if path.name in DOCUMENT_NAMES}


def _recursive_document_dir_texts(root: Path) -> list[str]:
    """Folder texts spelled as ``str(root)`` is, so a root holding ``..`` still matches."""
    if IS_WINDOWS:
        return [str(path.parent) for path in root.rglob("*") if path.name in DOCUMENT_NAMES]
    # Only create paths for directories containing a document name. The
    # caller still checks containment after enumeration, before loading.
    found: list[str] = []
    for directory, subdirs, files in os.walk(root):
        if not DOCUMENT_NAMES.isdisjoint(files) or not DOCUMENT_NAMES.isdisjoint(subdirs):
            found.append(directory)
    return found


def _recursive_document_dirs(root: Path) -> set[Path]:
    if IS_WINDOWS:
        return _document_dirs(root.rglob("*"))
    return {Path(directory) for directory in _recursive_document_dir_texts(root)}


def _simple_parts(parts: tuple[str, ...]) -> bool:
    for part in parts:
        if (
            not part or part in (".", "..") or "/" in part or "\\" in part
            or ":" in part or "\0" in part
        ):
            return False
    return True


def _candidate_text(
    resolved_root: Path, resolved_text: str, relative_parts: tuple[str, ...], named: Path
) -> str:
    if os.name == "posix" and _simple_parts(relative_parts):
        return os.path.join(resolved_text, *relative_parts)
    return str(named)


def _recursive_candidate_texts(
    root: Path, *, include_husks: bool, collector, stop_at_skill: bool
) -> list[str]:
    if collector is not None or stop_at_skill:
        if collector is None and stop_at_skill and os.name == "posix":
            return _stop_at_skill_dir_texts(root)
        return [str(path) for path in sorted(_diagnostic_document_dirs(
            root, collector, include_husks, stop_at_skill=stop_at_skill,
        ))]
    if os.name != "posix":
        return [str(path) for path in sorted(_recursive_document_dirs(root))]
    return sorted(
        _recursive_document_dir_texts(root),
        key=lambda text: tuple(text.split(os.sep)),
    )


def _relative_parts(
    root: Path, root_text: str, child_text: str
) -> tuple[str, ...] | None:
    if child_text == root_text:
        return None
    prefix = root_text if root_text.endswith(os.sep) else root_text + os.sep
    if child_text.startswith(prefix):
        rest = child_text[len(prefix):]
        if rest:
            return tuple(rest.split(os.sep))
    try:
        return Path(child_text).relative_to(root).parts
    except (ValueError, OSError):
        return None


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


def _stop_at_skill_dir_texts(root: Path) -> list[str]:
    """The stop-at-skill walk for POSIX scans that collect no diagnostics."""
    root_text = str(root)
    found: set[str] = set()
    for directory, dirs, files in os.walk(root, followlinks=False):
        if directory == root_text:
            for name in dirs:
                candidate = os.path.join(directory, name)
                if os.path.islink(candidate):
                    found.add(candidate)
            continue
        if any(name in DOCUMENT_NAMES for name in files):
            found.add(directory)
            dirs.clear()
    return sorted(found, key=lambda text: tuple(text.split(os.sep)))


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
    candidates.sort(key=lambda path: os.path.normcase(str(path)))
    return candidates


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


def presence_loader(skill_dir: Path | str, *, include_husks: bool = False, reuse: bool = True) -> dict:
    """A :func:`scan_dir` loader that names a skill without reading its document.

    It keeps the same rows as :func:`load_skill`: a document that exists but
    cannot be inspected still counts, and a dangling link does not.
    """
    folder = os.fspath(skill_dir)
    if not include_husks and not any(_document_present(os.path.join(folder, name)) for name in DOCUMENT_NAMES):
        raise SkillNotFound(f"skill '{os.path.basename(folder)}' has no document")
    return {"name": os.path.basename(folder)}


def named_loader(names: Collection[str]):
    """A :func:`scan_dir` loader that loads only the skill folders called one of *names*."""
    def load(skill_dir: Path | str, *, include_husks: bool = False, reuse: bool = True) -> dict:
        folder_name = os.path.basename(os.fspath(skill_dir))
        if folder_name not in names:
            raise SkillNotFound(f"skill '{folder_name}' was not asked for")
        return load_skill(skill_dir, include_husks=include_husks, reuse=reuse)
    return load


def _document_present(path: str) -> bool:
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
    return True


def _resolve_loader(loader):
    """Resolve an internal scan loader at call time, so patching ``load_skill`` still works."""
    return load_skill if loader is None else loader


def _scan_load_entry(
    named: Path | str,
    relative_parts: tuple[str, ...],
    *,
    recursive: bool,
    annotate_paths: bool,
    keep_husk: bool,
    reuse: bool,
    collector: list[dict] | None,
    observed_document: bool | None,
    preloaded_tokens: dict[str, int] | None,
    loader,
) -> dict | None:
    """Load one scan candidate, reusing an observed summary token total if given."""
    can_reuse = (
        preloaded_tokens is not None
        and not recursive
        and not annotate_paths
        and collector is None
        and len(relative_parts) == 1
        and not keep_husk
        and relative_parts[0] in preloaded_tokens
    )
    if can_reuse and preloaded_tokens is not None:  # ``can_reuse`` implies it; mypy cannot see that
        return {"name": relative_parts[0], "tokens": preloaded_tokens[relative_parts[0]]}
    try:
        return loader(named, include_husks=keep_husk, reuse=reuse)
    except SkillNotFound:
        if observed_document:
            _scan_degraded(collector, "skill candidate could not be loaded")
        return None
    except OSError:
        _scan_degraded(collector, "skill candidate could not be loaded")
        return None


def scan_dir(
    root: Path,
    *,
    recursive: bool = False,
    include_husks: bool = False,
    annotate_paths: bool = False,
    link_roots: tuple[Path, ...] = (),
    collector: list[dict] | None = None,
    stop_at_skill: bool = False,
    preloaded_tokens: dict[str, int] | None = None,
    loader=None,
) -> list[dict]:
    """Scan a skill root, optionally walking nested skill directories.

    ``stop_at_skill`` skips the children of each skill folder, disabled ones
    included. Unreadable documents are kept as ``malformed`` (issue #13).
    ``include_husks`` reports subdirectories with no document (STORE-13).
    ``annotate_paths`` sets ``path`` on every entry. ``link_roots`` are resolved
    peer roots whose links are followed read-only (SCOPE-2). ``preloaded_tokens``
    reuses already observed token totals for flat, addressable candidates; it is
    an internal summary seam and returns minimal entries for those rows.
    ``loader`` is an internal seam: resync passes the index-only loader, while
    every other caller keeps the full one.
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
    root_text = str(root)
    resolved_text = str(resolved_root)
    if recursive:
        try:
            candidates = _recursive_candidate_texts(
                root, include_husks=include_husks, collector=collector,
                stop_at_skill=stop_at_skill,
            )
        except OSError:
            _scan_degraded(collector, "recursive directory enumeration failed")
            try:
                candidates = [str(path) for path in sorted(_document_dirs(root.glob("*")))]
            except OSError:
                return entries
    else:
        try:
            if collector is not None:
                candidates = [str(path) for path in _diagnostic_flat_candidates(root, collector)]
            else:
                names: list[str] = []
                with os.scandir(root) as scanned:
                    for dirent in scanned:
                        try:
                            if dirent.is_dir():
                                names.append(dirent.name)
                        except OSError:
                            continue
                names.sort(key=os.path.normcase)
                candidates = [os.path.join(root_text, name) for name in names]
        except OSError:
            _scan_degraded(collector, "scope directory enumeration failed")
            return entries
    if not candidates:
        return entries
    reuse = document_reuse_worthwhile(len(candidates), resolved_root)
    for child_text in candidates:
        if recursive:
            if child_text == root_text:
                continue
            if os.path.dirname(child_text) == root_text:
                relative_parts: tuple[str, ...] = (os.path.basename(child_text),)
            else:
                relative = _relative_parts(root, root_text, child_text)
                if relative is None:
                    _scan_degraded(collector, "candidate path could not be inspected")
                    continue
                relative_parts = relative
        else:
            relative_parts = (os.path.basename(child_text),)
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
            child = Path(child_text)
            followed = _peer_link_record(child, link_roots)
            if followed is not None:
                entries.append(followed)
                continue
            escaped = _link_escape_record(child, str(exc))
            # No contained path exists, but callers must show where it is.
            escaped["path"] = str(child)
            entries.append(escaped)
            continue
        named_text = _candidate_text(resolved_root, resolved_text, relative_parts, named)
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
        entry = _scan_load_entry(
            named_text,
            relative_parts,
            recursive=recursive,
            annotate_paths=annotate_paths,
            keep_husk=keep_husk,
            reuse=reuse,
            collector=collector,
            observed_document=observed_document,
            preloaded_tokens=preloaded_tokens,
            loader=_resolve_loader(loader),
        )
        if entry is None:
            continue
        if recursive:
            entry["path"] = child_text
        elif annotate_paths:
            entry["path"] = named_text
        entries.append(entry)
    return sorted(entries, key=lambda item: (item["name"].lower(), item.get("path", "")))
