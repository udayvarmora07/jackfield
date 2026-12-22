"""The source-lock module owns tree comparison and atomic replacement; this module owns the
review and recovery envelope around it."""

from __future__ import annotations

import copy
import hashlib
import os
import re
import shutil
import stat
import contextlib
from datetime import datetime, timezone
from pathlib import Path

from . import scopes
from .documents import ACTIVE_DOCUMENT, DISABLED_DOCUMENT
from .context import bound_store
from .sidecar_binding import MANAGER_SIDECARS
from .atomic_io import atomic_write_text, mutation_lock
from . import frontmatter
from .path_safety import mkdir_private
from .review_artifacts import (
    encode_review,
    enforce_review_size,
    has_review_header,
    is_valid_review_id,
    new_review_id,
    read_bounded_json,
    require_status,
    review_expiry,
)
from .source_lock import (
    SourceLockError,
    activation_toggled_hash,
    commit_local_update,
    local_file_changes,
    local_manifest,
    lock_file_hashes,
    read_source_lock,
    review_local_update,
    source_identity,
)
from .errors import StoreError
from .store import Store, index_lock_path
from .names import validate_skill_name
from .clock import iso
from .external_scan import skillspector_evidence


_SCOPE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_REVIEW_TTL = 24 * 60 * 60
_MAX_REVIEW_BYTES = 2 * 1024 * 1024
_SNAPSHOT_KEEP = 5
#: A tuple, not a set: a damaged file can hold an unhashable value here.
_REVIEW_STATUSES = ("pending", "committed", "cancelled", "expired")


class SourceUpdateError(StoreError):
    """A clean, stable error from the local source-update service."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        self.status = {
            "review-not-found": 404,
            "snapshot-not-found": 404,
            "snapshot-unavailable": 404,
            "target-not-found": 404,
            "target-changed": 409,
            "review-candidate-changed": 409,
            "candidate-too-large": 413,
        }.get(code, 400)
        super().__init__(f"{code}: {message}")

    def as_dict(self) -> dict:
        return {"code": self.code, "error": self.message}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def data_path(data_dir: str | Path) -> Path:
    return Path(data_dir).expanduser().resolve()


def _root(data_dir: Path, name: str) -> Path:
    path = data_dir / name
    if path.exists() and path.is_symlink():
        raise SourceUpdateError("commit-failed", "manager-owned update storage is not safe")
    try:
        mkdir_private(path)
        os.chmod(path, 0o700)
    except (OSError, ValueError) as exc:
        raise SourceUpdateError("commit-failed", "manager-owned update storage is unavailable") from exc
    return path


def _valid_review_id(review_id: object) -> str:
    if not is_valid_review_id(review_id):
        raise SourceUpdateError("invalid-review-id", "review id must be 32 lowercase hexadecimal characters")
    return review_id


def _valid_scope(scope: object) -> str:
    if not isinstance(scope, str) or scope == "all" or not _SCOPE_ID_RE.fullmatch(scope):
        raise SourceUpdateError("target-not-found", "a concrete writable scope is required")
    return scope


def _review_dir(data_dir: Path, review_id: str) -> Path:
    root = _root(data_dir, "source-update-reviews")
    directory = root / _valid_review_id(review_id)
    if directory.exists() and directory.is_symlink():
        raise SourceUpdateError("review-not-found", "update review is unavailable")
    if not directory.resolve().is_relative_to(root.resolve()):
        raise SourceUpdateError("review-not-found", "update review is unavailable")
    return directory


def _review_fail(message: str) -> SourceUpdateError:
    return SourceUpdateError("review-not-found", message)


def _not_pending(message: str) -> SourceUpdateError:
    return SourceUpdateError("review-not-pending", message)


def _write_record(directory: Path, record: dict) -> None:
    encoded = encode_review(record, separators=(",", ":")) + b"\n"
    enforce_review_size(
        encoded,
        _MAX_REVIEW_BYTES,
        lambda message: SourceUpdateError("candidate-unsafe", message),
        "review evidence exceeds the persistent size limit",
    )
    path = directory / "review.json"
    atomic_write_text(path, encoded.decode("utf-8"))
    try:
        os.chmod(path, 0o600)
    except OSError as exc:
        raise SourceUpdateError("commit-failed", "could not protect update review evidence") from exc


def load_record(data_dir: Path, review_id: str) -> tuple[Path, dict]:
    directory = _review_dir(data_dir, review_id)
    path = directory / "review.json"
    record = read_bounded_json(
        path,
        _MAX_REVIEW_BYTES,
        _review_fail,
        missing_message="update review is unavailable",
        size_message="update review is unavailable",
        unreadable_message="update review is unavailable",
    )
    if (
        not has_review_header(record)
        or record.get("review_id") != review_id
        or record.get("status") not in _REVIEW_STATUSES
    ):
        raise _review_fail("update review is unavailable")
    return directory, record


def _expired(record: dict) -> bool:
    expiry = review_expiry(record, numeric_strings=True)
    return expiry is None or expiry <= _now().timestamp()


def _mark_expired(directory: Path, record: dict) -> None:
    record["status"] = "expired"
    record["expired_at"] = iso(_now())
    try:
        _write_record(directory, record)
        candidate = directory / "candidate"
        if candidate.exists() and not candidate.is_symlink():
            shutil.rmtree(candidate)
    except (OSError, SourceUpdateError):
        pass


def _copy_public_preview(record: dict, *, status: str | None = None) -> dict:
    preview = copy.deepcopy(record.get("preview", {}))
    state = status or record.get("status", "pending")
    result = {
        "review_id": record.get("review_id"),
        "review_expires_at": record.get("review_expires_at"),
        "review_state": state,
        "target": copy.deepcopy(record.get("target", preview.get("target", {}))),
        "source": copy.deepcopy(record.get("source", preview.get("source", {}))),
        "current_hash": preview.get("current_hash"),
        "candidate_hash": preview.get("candidate_hash"),
        "comparison": copy.deepcopy(preview.get("comparison", {})),
        "validation": copy.deepcopy(preview.get("validation", {})),
        "risk": copy.deepcopy(preview.get("risk", {})),
        "external_scan": copy.deepcopy(preview.get("external_scan")),
        "activation_preserved": bool(record.get("activation_preserved")),
        "resulting_disabled": bool(record.get("resulting_disabled")),
        "snapshot_required_before_commit": bool(preview.get("snapshot_required_before_commit")),
        "commit_allowed": False,
        "staged": state == "pending",
        "rollback_from_snapshot": record.get("rollback_from_snapshot"),
        "source_review": copy.deepcopy(record.get("source_review", {})),
        "source_lock_preview": preview,
        "local_edits": copy.deepcopy(preview.get("local_edits")),
    }
    if record.get("committed_at"):
        result["committed_at"] = record["committed_at"]
    if record.get("snapshot_id"):
        result["snapshot_id"] = record["snapshot_id"]
    result.update(_provenance_field(record.get("provenance")))
    return result


def _scope_store(data_dir: Path, scope: str):
    return bound_store(Store(data_dir=data_dir)) if scope == "global" else contextlib.nullcontext()


def _resolved(path: str | Path) -> Path:
    try:
        return Path(path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise SourceUpdateError("target-mismatch", "target path is not an observed directory") from exc


def _has_write_access(path: Path) -> bool:
    try:
        mode = path.stat().st_mode
        if not mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH):
            return False
        return os.access(path, os.W_OK | os.X_OK)
    except OSError:
        return False


def _target_writable(path: Path, root: Path, record: dict) -> bool:
    return (
        record.get("root_availability", "writable") == "writable"
        and path.is_dir()
        and not path.is_symlink()
        and _has_write_access(path)
        and _has_write_access(path.parent)
        and _has_write_access(root)
    )


def _target_record(record: dict, scope: str, name: str, ambiguous: bool) -> dict:
    try:
        physical_root = _resolved(record["physical_root"])
        physical_path = _resolved(record.get("physical_path") or record["path"])
    except (KeyError, SourceUpdateError):
        raise SourceUpdateError("target-not-found", "the observed target is unavailable")
    if physical_path == physical_root or not physical_path.is_relative_to(physical_root):
        raise SourceUpdateError("target-mismatch", "the observed target is outside its scope root")
    if not _target_writable(physical_path, physical_root, record):
        raise SourceUpdateError("target-not-writable", "the observed target is not writable")
    return {
        "name": name,
        "scope": scope,
        "consumer": record.get("consumer"),
        "physical_root": str(physical_root),
        "physical_path": str(physical_path),
        "contained": True,
        "exists": True,
        "writable": True,
        "disabled": bool(record.get("disabled")),
        "ambiguous": ambiguous,
    }


def resolve_target(data_dir: Path, name: object, scope: object, target_path: str | Path | None) -> dict:
    try:
        name = validate_skill_name(name)
    except ValueError as exc:
        raise SourceUpdateError("target-not-found", "the requested skill name is not addressable") from exc
    scope = _valid_scope(scope)
    try:
        with _scope_store(data_dir, scope):
            records = [row for row in scopes.scan_scope(scope) if row.get("name") == name]
    except (StoreError, OSError, ValueError) as exc:
        raise SourceUpdateError("target-not-found", "the requested scope or skill is unavailable") from exc
    if not records:
        raise SourceUpdateError("target-not-found", "the requested skill instance was not observed")
    ambiguous = len(records) > 1
    if ambiguous and target_path is None:
        raise SourceUpdateError("target-ambiguous", "target_path is required for multiple observed instances")
    chosen = records[0]
    if target_path is not None:
        requested = _resolved(target_path)
        matches = [row for row in records if _record_path(row) == requested]
        if not matches:
            raise SourceUpdateError("target-mismatch", "target_path is not an observed skill instance")
        chosen = matches[0]
    return _target_record(chosen, scope, name, ambiguous)


def _record_path(record: dict) -> Path:
    try:
        return Path(record.get("physical_path") or record["path"]).expanduser().resolve(strict=True)
    except (KeyError, OSError, RuntimeError):
        return Path("/").joinpath("__unavailable-target__")


def _reject_unsafe_tree(source: Path) -> None:
    if source.is_symlink() or not source.is_dir():
        raise SourceUpdateError("candidate-unsafe", "candidate source must be a real directory")
    pending = [source]
    try:
        while pending:
            current = pending.pop()
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_symlink():
                        raise SourceUpdateError("candidate-unsafe", "candidate contains a symlink")
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                    elif not entry.is_file(follow_symlinks=False):
                        raise SourceUpdateError("candidate-unsafe", "candidate contains a non-regular file")
    except OSError as exc:
        raise SourceUpdateError("candidate-invalid", "candidate source is inaccessible") from exc


def _primary_document(source: Path) -> str:
    present = [name for name in (ACTIVE_DOCUMENT, DISABLED_DOCUMENT) if (source / name).is_file()]
    if len(present) != 1:
        code = "candidate-invalid" if not present else "candidate-unsafe"
        raise SourceUpdateError(code, "candidate must contain exactly one skill document")
    return present[0]


def _manifest(source: Path) -> dict:
    _reject_unsafe_tree(source)
    try:
        return local_manifest(source)
    except SourceLockError as exc:
        raise SourceUpdateError("candidate-unsafe", "candidate source failed safety checks") from exc


def _strip_sidecars(root: Path) -> None:
    for path in sorted(root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        if path.name not in MANAGER_SIDECARS:
            continue
        try:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError as exc:
            raise SourceUpdateError("candidate-unsafe", "candidate manager sidecar could not be removed") from exc


def _stage_candidate(source: Path, review_dir: Path, disabled: bool) -> dict:
    before = _manifest(source)
    primary = _primary_document(source)
    candidate = review_dir / "candidate"
    try:
        # A link added after the pre-scan must be rejected, not followed.
        shutil.copytree(source, candidate, symlinks=True)
    except (OSError, shutil.Error) as exc:
        raise SourceUpdateError("candidate-invalid", "candidate source could not be staged") from exc
    _strip_sidecars(candidate)
    desired = "SKILL.md.disabled" if disabled else "SKILL.md"
    if primary != desired:
        try:
            os.replace(candidate / primary, candidate / desired)
        except OSError as exc:
            raise SourceUpdateError("candidate-invalid", "candidate activation could not be normalized") from exc
    after = _manifest(source)
    if before["sha256"] != after["sha256"]:
        raise SourceUpdateError("candidate-invalid", "candidate source changed while it was being staged")
    staged = _manifest(candidate)
    if _primary_document(candidate) != desired:
        raise SourceUpdateError("candidate-invalid", "candidate activation could not be preserved")
    return staged


def _candidate_summary(manifest: dict) -> dict:
    return {
        "content_hash": manifest["sha256"],
        "file_count": len(manifest["files"]),
        "total_bytes": sum(item["bytes"] for item in manifest["files"]),
    }


def _frontmatter_matches(candidate: Path, name: str) -> bool:
    document = candidate / ("SKILL.md.disabled" if (candidate / "SKILL.md.disabled").is_file() else "SKILL.md")
    try:
        data, _ = frontmatter.parse_frontmatter(document.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, frontmatter.FrontmatterError):
        return False
    return data.get("name") == name


def _unpersisted_preview(preview: dict, target: dict, source: dict, disabled: bool) -> dict:
    record = {
        "review_id": None,
        "review_expires_at": None,
        "status": preview.get("review_state", "blocked"),
        "target": target,
        "source": source,
        "preview": preview,
        "activation_preserved": True,
        "resulting_disabled": disabled,
        "source_review": {},
        "rollback_from_snapshot": None,
    }
    result = _copy_public_preview(record, status=preview.get("review_state", "blocked"))
    result["staged"] = False
    return result


def _with_external_evidence(source_review: dict, staged: Path, options: dict | None) -> dict:
    if options is None:
        return source_review
    source_review = copy.deepcopy(source_review)
    source_review["external_scan"] = skillspector_evidence(staged, llm=options["llm"])
    return source_review


def _with_local_edit(record: dict, local_edit: bool) -> dict:
    if local_edit:
        record['local_edit'] = True
    return record


def _prepare_from_source(
    data_dir: Path,
    name: str,
    scope: str,
    source: Path,
    target_path: str | Path | None,
    *,
    source_record: dict,
    rollback_from_snapshot: str | None = None,
    external_scan: dict | None = None,
    local_edit: bool = False,
    provenance: dict | None = None,
) -> dict:
    target = resolve_target(data_dir, name, scope, target_path)
    try:
        source_identity("local", source_record["value"])
    except (KeyError, SourceLockError) as exc:
        raise SourceUpdateError("candidate-unsafe", "source identity is not safe to retain") from exc
    review_id = new_review_id()
    reviews_root = _root(data_dir, "source-update-reviews")
    directory = reviews_root / review_id
    try:
        directory.mkdir(mode=0o700)
        os.chmod(directory, 0o700)
        staged_manifest = _stage_candidate(source, directory, target["disabled"])
        staged = directory / "candidate"
        source_review = review_local_update(
            target["physical_path"],
            staged,
            target=target,
            name=name,
            source=source_record,
        )
        if not _frontmatter_matches(staged, name):
            source_review = copy.deepcopy(source_review)
            source_review["review_state"] = "blocked"
            source_review["review_id"] = None
            source_review["validation"] = {
                "valid": False,
                "errors": [{
                    "level": "error",
                    "key": "name",
                    "message": "frontmatter name does not match the target skill name",
                }],
                "warnings": source_review.get("validation", {}).get("warnings", []),
            }
        source_review = _with_external_evidence(source_review, staged, external_scan)
        source_review = _with_local_edits(source_review, data_dir, target, review_id)
        review_state = source_review.get("review_state")
        if review_state != "review-required" or not source_review.get("review_id"):
            result = _unpersisted_preview(source_review, target, source_record, target["disabled"])
            shutil.rmtree(directory, ignore_errors=True)
            return result
        created = _now()
        candidate_summary = _candidate_summary(staged_manifest)
        candidate_summary["current_hash"] = source_review.get("current_hash")
        record = {
            "version": 1,
            "review_id": review_id,
            "status": "pending",
            "created_at": iso(created),
            "expires_epoch": created.timestamp() + _REVIEW_TTL,
            "review_expires_at": iso(datetime.fromtimestamp(created.timestamp() + _REVIEW_TTL, timezone.utc)),
            "target": target,
            "source": source_record,
            "candidate": candidate_summary,
            "source_review": {
                "review_id": source_review["review_id"],
                "current_hash": source_review.get("current_hash"),
                "candidate_hash": source_review.get("candidate_hash"),
            },
            "preview": source_review,
            "activation_preserved": True,
            "resulting_disabled": target["disabled"],
            "rollback_from_snapshot": rollback_from_snapshot,
        }
        record.update(_provenance_field(provenance))
        _write_record(directory, _with_local_edit(record, local_edit))
        return _copy_public_preview(record)
    except SourceUpdateError:
        if directory.exists() and directory.is_dir() and not directory.is_symlink():
            shutil.rmtree(directory, ignore_errors=True)
        raise
    except (OSError, ValueError, SourceLockError) as exc:
        if directory.exists() and directory.is_dir() and not directory.is_symlink():
            shutil.rmtree(directory, ignore_errors=True)
        raise SourceUpdateError("candidate-invalid", "candidate review could not be prepared") from exc


def prepare_local_update(
    data_dir: str | Path,
    name: str,
    scope: str,
    source_dir: str | Path,
    *,
    target_path: str | Path | None = None,
    source_value: str | None = None,
    external_scan: dict | None = None,
    local_edit: bool = False,
    provenance: dict | None = None,
) -> dict:
    """``provenance`` describes an AI-generated candidate, so Recovery can name the change."""
    data = data_path(data_dir)
    source = Path(source_dir).expanduser()
    try:
        value = source_value if source_value is not None else str(source)
        source_record = source_identity("local", value)
    except (SourceLockError, OSError) as exc:
        raise SourceUpdateError("candidate-unsafe", "source identity is not safe to retain") from exc
    return _prepare_from_source(data, name, scope, source, target_path, source_record=source_record,
                                external_scan=external_scan, local_edit=local_edit, provenance=provenance)


_PROVENANCE_TEXT = {"feature": 40, "model": 160, "provider": 80, "request": 200, "section": 40}
_PROVENANCE_COUNTS = ("accepted_hunks", "total_hunks")


def _clean_provenance(value: dict) -> dict:
    clean: dict = {}
    for key, limit in _PROVENANCE_TEXT.items():
        if isinstance(value.get(key), str):
            clean[key] = value[key][:limit]
    if isinstance(value.get("local"), bool):
        clean["local"] = value["local"]
    for key in _PROVENANCE_COUNTS:
        if type(value.get(key)) is int and 0 <= value[key] <= 100_000:
            clean[key] = value[key]
    return clean


def _provenance_field(value) -> dict:
    return {"provenance": _clean_provenance(value)} if isinstance(value, dict) and value else {}


def _snapshot_provenance(data_dir: Path, target: dict, snapshot_id: str) -> dict | None:
    try:
        _, record = load_record(data_dir, snapshot_id)
    except SourceUpdateError:
        return None
    if record.get("status") != "committed" or not same_target(record.get("target", {}), target):
        return None
    provenance = record.get("provenance")
    return _clean_provenance(provenance) if isinstance(provenance, dict) else None


def _path_digest(target: dict) -> str:
    return hashlib.sha256(target["physical_path"].encode("utf-8")).hexdigest()[:32]


def _snapshot_base(data_dir: Path, target: dict) -> Path:
    try:
        validate_skill_name(target["name"])
        if not _SCOPE_ID_RE.fullmatch(target["scope"]):
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise SourceUpdateError("snapshot-unavailable", "snapshot target identity is invalid") from exc
    base = _root(data_dir, "source-update-snapshots") / target["scope"] / target["name"] / _path_digest(target)
    try:
        mkdir_private(base)
        os.chmod(base, 0o700)
    except (OSError, ValueError) as exc:
        raise SourceUpdateError("snapshot-unavailable", "snapshot storage is unavailable") from exc
    return base


def _snapshot_folder(data_dir: Path, target: dict, snapshot_id: str) -> Path:
    base = _snapshot_base(data_dir, target)
    folder = base / _valid_review_id(snapshot_id)
    if folder.is_symlink() or not folder.is_dir():
        raise SourceUpdateError("snapshot-not-found", "recovery snapshot was not found")
    if not folder.resolve().is_relative_to(base.resolve()):
        raise SourceUpdateError("snapshot-unavailable", "recovery snapshot is outside managed storage")
    children = [item for item in folder.iterdir() if item.is_dir() and not item.is_symlink()]
    for child in sorted(children, reverse=True):
        if (child / "SKILL.md").is_file() or (child / "SKILL.md.disabled").is_file():
            return child
    raise SourceUpdateError("snapshot-unavailable", "recovery snapshot is malformed or unreadable")


def _snapshot_entries(data_dir: Path, target: dict) -> list[dict]:
    base = _snapshot_base(data_dir, target)
    if not base.exists():
        return []
    entries = []
    for folder in sorted(base.iterdir(), key=lambda item: item.name, reverse=True):
        if folder.is_symlink() or not folder.is_dir() or not is_valid_review_id(folder.name):
            continue
        try:
            created_at = iso(datetime.fromtimestamp(folder.stat().st_mtime, timezone.utc))
        except OSError:
            entries.append({
                "snapshot_id": folder.name,
                "source_review_id": folder.name,
                "created_at": None,
                "tree_hash": None,
                "activation_state": "unknown",
                "readable": False,
                "available": False,
                "error": "snapshot is unreadable or malformed",
            })
            continue
        item = {
            "snapshot_id": folder.name,
            "source_review_id": folder.name,
            "created_at": created_at,
            "tree_hash": None,
            "activation_state": "unknown",
            "readable": False,
            "available": False,
        }
        try:
            snapshot = _snapshot_folder(data_dir, target, folder.name)
            manifest = local_manifest(snapshot)
            item["tree_hash"] = manifest["sha256"]
            item["activation_state"] = "disabled" if (snapshot / "SKILL.md.disabled").is_file() else "active"
            item["readable"] = True
            item["available"] = True
            item.update(_provenance_field(_snapshot_provenance(data_dir, target, folder.name)))
        except (OSError, SourceLockError, SourceUpdateError, ValueError):
            item["error"] = "snapshot is unreadable or malformed"
        entries.append(item)
    return sorted(entries, key=lambda item: (item["created_at"] or "", item["snapshot_id"]), reverse=True)


_LOCAL_EDIT_LIST = 50
_LOCAL_EDITS_CLEAN = "This copy matches the version you installed."
_LOCAL_EDITS_UNKNOWN = (
    "Sneck has no record of the version you installed, so it can’t tell your edits apart."
)
_LOCAL_EDITS_UNREADABLE = (
    "Sneck can’t read the record of the version you installed, so it can’t tell your edits apart."
)
_LOCAL_EDITS_UNCERTAIN = (
    "You changed this skill after installing it, but Sneck can’t tell which files. "
    "These files will be replaced:"
)
_LOCAL_EDITS_RESTORE = "After the update, use Earlier versions for this copy to restore it."
_LOCAL_EDITS_RULE = (
    "A timestamped copy folder is created inside this folder when the update is applied."
)


def _snapshot_display_path(data: Path, target: dict, review_id: str | None) -> str:
    try:
        validate_skill_name(target["name"])
        scope = target["scope"]
        if not isinstance(scope, str) or not _SCOPE_ID_RE.fullmatch(scope):
            return ""
        path = data / "source-update-snapshots" / scope / target["name"] / _path_digest(target)
        if isinstance(review_id, str) and review_id:
            path = path / review_id
    except (KeyError, TypeError, ValueError):
        return ""
    from .cli_output import home_display
    return home_display(str(path))


def _local_snapshot_block(data: Path, target: dict, review_id: str | None,
                          will_be_saved: bool) -> dict:
    return {
        "will_be_saved": bool(will_be_saved),
        "where": _snapshot_display_path(data, target, review_id),
        "how_to_restore": _LOCAL_EDITS_RESTORE,
        "rule": _LOCAL_EDITS_RULE,
    }


def _local_edit_sentence(changes: list[dict], replaced_total: int, removed_total: int = 0,
                         kept_total: int = 0) -> str:
    total = len(changes)
    line_ending_only = sum(1 for item in changes if item.get("line_ending_only"))
    edited = total - line_ending_only
    if edited == 0 and line_ending_only:
        lead = (
            f"Only line endings changed in {line_ending_only} "
            f"{'file' if line_ending_only == 1 else 'files'} after installing."
        )
    elif line_ending_only:
        lead = (
            f"You edited {edited} {'file' if edited == 1 else 'files'} after installing, "
            f"and line endings changed in {line_ending_only} "
            f"{'file' if line_ending_only == 1 else 'files'}."
        )
    else:
        lead = f"You edited {total} {'file' if total == 1 else 'files'} after installing."
    if replaced_total == total:
        tail = _all_replaced_tail(total, removed_total)
    elif replaced_total == 0:
        if kept_total == total:
            tail = "This update keeps it." if total == 1 else "This update keeps them."
        else:
            tail = _none_replaced_with_deleted_tail(total, kept_total)
    else:
        tail = _mixed_replaced_tail(total, replaced_total, removed_total, kept_total)
    return f"{lead} {tail}"


def _all_replaced_tail(total: int, removed_total: int) -> str:
    if removed_total == 0:
        return "This update replaces it." if total == 1 else "This update replaces them."
    if removed_total == total:
        return "This update removes it." if total == 1 else "This update removes them."
    return f"This update replaces {total - removed_total} of them and removes {removed_total}."


def _none_replaced_with_deleted_tail(total: int, kept_total: int) -> str:
    if kept_total == 0:
        return "This update leaves it deleted." if total == 1 else "This update leaves them deleted."
    return f"This update keeps {kept_total} of them and leaves {total - kept_total} deleted."


def _join_clause_words(parts: list[str]) -> str:
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return parts[0] + " and " + parts[1]
    return ", ".join(parts[:-1]) + ", and " + parts[-1]


def _mixed_replaced_tail(total: int, replaced_total: int, removed_total: int,
                         kept_total: int) -> str:
    written = replaced_total - removed_total
    still_deleted = total - replaced_total - kept_total
    if removed_total == 0 and still_deleted == 0:
        return f"This update replaces {replaced_total} of them and keeps the rest."
    parts: list[str] = []
    if written:
        parts.append(f"replaces {written} of them")
    if removed_total:
        parts.append(f"removes {removed_total}" if parts else f"removes {removed_total} of them")
    if kept_total:
        parts.append(f"keeps {kept_total}" if parts else f"keeps {kept_total} of them")
    if still_deleted:
        parts.append(f"leaves {still_deleted} deleted")
    return "This update " + _join_clause_words(parts) + "."


def _snapshot_baseline_changes(data: Path, target: dict, content_hash: str,
                               current_manifest: dict) -> list[dict] | None:
    try:
        scope = target["scope"]
        validate_skill_name(target["name"])
        if not isinstance(scope, str) or not _SCOPE_ID_RE.fullmatch(scope):
            return None
        base = data / "source-update-snapshots" / scope / target["name"] / _path_digest(target)
        if not base.is_dir() or base.is_symlink():
            return None
        entries = _snapshot_entries(data, target)
    except (OSError, KeyError, SourceUpdateError, TypeError, ValueError):
        return None
    for entry in entries:
        if entry.get("readable") is not True or entry.get("tree_hash") != content_hash:
            continue
        try:
            folder = _snapshot_folder(data, target, entry["snapshot_id"])
            manifest = local_manifest(folder)
        except (OSError, SourceLockError, SourceUpdateError, ValueError):
            continue
        if manifest["sha256"] != content_hash:
            continue
        changes = local_file_changes(current_manifest, lock_file_hashes(manifest))
        if changes is not None:
            return changes
    return None


def _comparison_paths(comparison: dict) -> tuple[dict[str, str], list[str], list[str]]:
    changed = [item for item in comparison.get("changed_files", []) if isinstance(item, dict)]
    statuses = {
        str(item["path"]): str(item.get("status", ""))
        for item in changed
        if isinstance(item.get("path"), str)
    }
    replaced = [path for path, status in statuses.items()
                if status in ("changed", "removed")]
    removed = [path for path, status in statuses.items() if status == "removed"]
    return statuses, replaced, removed


def _local_edits_unknown(replaced: list[str], removed: list[str], snapshot: dict,
                         unreadable: bool) -> dict:
    return {
        "state": "unknown",
        "files": [],
        "files_total": 0,
        "replaced": replaced[:_LOCAL_EDIT_LIST],
        "replaced_total": len(replaced),
        "removed": removed[:_LOCAL_EDIT_LIST],
        "kept": [],
        "sentence": _LOCAL_EDITS_UNREADABLE if unreadable else _LOCAL_EDITS_UNKNOWN,
        "snapshot": snapshot,
    }


def _local_edits_clean(snapshot: dict) -> dict:
    return {
        "state": "clean",
        "files": [],
        "files_total": 0,
        "replaced": [],
        "replaced_total": 0,
        "removed": [],
        "kept": [],
        "sentence": _LOCAL_EDITS_CLEAN,
        "snapshot": snapshot,
    }


def _removed_paths(paths: list[str], statuses: dict[str, str]) -> list[str]:
    return [path for path in paths if statuses.get(path) == "removed"]


def _local_edit_is_kept(item: dict, statuses: dict[str, str]) -> bool:
    return item["path"] not in statuses and item["change"] != "deleted"


def _local_edits_edited(changes: list[dict], statuses: dict[str, str], snapshot: dict) -> dict:
    replaced_paths = [item["path"] for item in changes if item["path"] in statuses]
    removed_paths = _removed_paths(replaced_paths, statuses)
    kept_paths = [item["path"] for item in changes if _local_edit_is_kept(item, statuses)]
    return {
        "state": "edited",
        "files": [
            {"path": item["path"], "change": item["change"]}
            for item in changes[:_LOCAL_EDIT_LIST]
        ],
        "files_total": len(changes),
        "replaced": replaced_paths[:_LOCAL_EDIT_LIST],
        "replaced_total": len(replaced_paths),
        "removed": removed_paths[:_LOCAL_EDIT_LIST],
        "kept": kept_paths[:_LOCAL_EDIT_LIST],
        "sentence": _local_edit_sentence(
            changes, len(replaced_paths), len(removed_paths), len(kept_paths)
        ),
        "snapshot": snapshot,
    }


def _local_edits_unmapped(replaced: list[str], removed: list[str], snapshot: dict) -> dict:
    return {
        "state": "edited",
        "files": [],
        "files_total": 0,
        "replaced": replaced[:_LOCAL_EDIT_LIST],
        "replaced_total": len(replaced),
        "removed": removed[:_LOCAL_EDIT_LIST],
        "kept": [],
        "sentence": _LOCAL_EDITS_UNCERTAIN,
        "snapshot": snapshot,
    }


def _lock_matches_current(current_manifest: dict, lock: dict) -> bool:
    if current_manifest["sha256"] == lock.get("content_hash"):
        return True
    return activation_toggled_hash(current_manifest) == lock.get("content_hash")


def _file_hashes_changes(current_manifest: dict, lock: dict) -> list[dict] | None:
    file_hashes = lock.get("file_hashes")
    if isinstance(file_hashes, dict):
        return local_file_changes(current_manifest, file_hashes)
    return None


def _local_edits_evidence(data: Path, target: dict, current: Path, preview: dict,
                          review_id: str | None) -> dict | None:
    comparison = preview.get("comparison")
    if not isinstance(comparison, dict):
        return None
    try:
        current_manifest = local_manifest(current)
    except SourceLockError:
        return None
    statuses, replaced_by_update, removed_by_update = _comparison_paths(comparison)
    will_be_saved = preview.get("review_state") == "review-required" and bool(statuses)
    snapshot = _local_snapshot_block(data, target, review_id, will_be_saved)
    lock = None
    lock_unreadable = False
    try:
        lock = read_source_lock(current)
    except SourceLockError:
        lock_unreadable = True
    if lock is None:
        return _local_edits_unknown(
            replaced_by_update, removed_by_update, snapshot, lock_unreadable
        )
    if _lock_matches_current(current_manifest, lock):
        return _local_edits_clean(snapshot)
    changes = _file_hashes_changes(current_manifest, lock)
    if changes is None:
        changes = _snapshot_baseline_changes(data, target, lock["content_hash"], current_manifest)
    if not changes:  # no baseline, or one that contradicts the recorded hash
        return _local_edits_unmapped(replaced_by_update, removed_by_update, snapshot)
    return _local_edits_edited(changes, statuses, snapshot)


def _with_local_edits(preview: dict, data: Path, target: dict, review_id: str | None) -> dict:
    if not isinstance(preview, dict):
        return preview
    evidence = _local_edits_evidence(data, target, Path(target["physical_path"]), preview, review_id)
    if evidence is not None:
        preview["local_edits"] = evidence
    return preview


def _active_rollback_ids(data_dir: Path, target: dict) -> set[str]:
    root = _root(data_dir, "source-update-reviews")
    protected: set = set()
    if not root.exists():
        return protected
    for directory in root.iterdir():
        if directory.is_symlink() or not directory.is_dir() or not is_valid_review_id(directory.name):
            continue
        try:
            _, record = load_record(data_dir, directory.name)
        except SourceUpdateError:
            continue
        if record.get("status") != "pending" or _expired(record):
            continue
        if record.get("rollback_from_snapshot") and same_target(record.get("target", {}), target):
            protected.add(record["rollback_from_snapshot"])
    return protected


def same_target(left: dict, right: dict) -> bool:
    return (
        left.get("scope") == right.get("scope")
        and left.get("name") == right.get("name")
        and left.get("physical_path") == right.get("physical_path")
    )


def _prune_snapshots(data_dir: Path, target: dict) -> None:
    entries = _snapshot_entries(data_dir, target)
    protected = _active_rollback_ids(data_dir, target)
    removable = [item for item in entries[_SNAPSHOT_KEEP:] if item["snapshot_id"] not in protected]
    for item in removable:
        folder = _snapshot_base(data_dir, target) / item["snapshot_id"]
        if folder.is_symlink() or not folder.is_dir():
            continue
        shutil.rmtree(folder)


def prepare_snapshot_update(
    data_dir: str | Path,
    name: str,
    scope: str,
    snapshot_id: str,
    *,
    target_path: str | Path | None = None,
    external_scan: dict | None = None,
) -> dict:
    data = data_path(data_dir)
    target = resolve_target(data, name, scope, target_path)
    snapshot = _snapshot_folder(data, target, _valid_review_id(snapshot_id))
    source_record = source_identity("local", f"snapshot:{snapshot_id}")
    return _prepare_from_source(
        data,
        name,
        scope,
        snapshot,
        target_path,
        source_record=source_record,
        rollback_from_snapshot=snapshot_id,
        external_scan=external_scan,
    )


def read_update_review(data_dir: str | Path, review_id: object) -> dict:
    data = data_path(data_dir)
    directory, record = load_record(data, _valid_review_id(review_id))
    if record["status"] == "pending" and _expired(record):
        with mutation_lock(directory / ".review.lock"):
            _mark_expired(directory, record)
        raise SourceUpdateError("review-expired", "update review has expired")
    return _copy_public_preview(record)


def cancel_update_review(data_dir: str | Path, review_id: str) -> dict:
    data = data_path(data_dir)
    directory, _ = load_record(data, _valid_review_id(review_id))
    with mutation_lock(directory / ".review.lock"):
        _, record = load_record(data, review_id)
        if record["status"] == "pending" and _expired(record):
            _mark_expired(directory, record)
            raise SourceUpdateError("review-expired", "update review has expired")
        require_status(record, "pending", _not_pending, "update review is no longer pending")
        record["status"] = "cancelled"
        record["cancelled_at"] = iso(_now())
        _write_record(directory, record)
        candidate = directory / "candidate"
        if candidate.exists() and not candidate.is_symlink():
            shutil.rmtree(candidate)
        return _copy_public_preview(record)


def review_candidate(data_dir: Path, review_id: str) -> Path:
    directory = _review_dir(data_dir, review_id)
    candidate = directory / "candidate"
    if candidate.is_symlink() or not candidate.is_dir():
        raise SourceUpdateError("review-candidate-changed", "staged review candidate is unavailable")
    return candidate


def _commit_error(exc: SourceLockError, current: Path, candidate: Path, record: dict) -> SourceUpdateError:
    try:
        if local_manifest(candidate)["sha256"] != record["candidate"]["content_hash"]:
            return SourceUpdateError("review-candidate-changed", "staged review candidate changed")
    except SourceLockError:
        return SourceUpdateError("review-candidate-changed", "staged review candidate is unavailable")
    try:
        if local_manifest(current)["sha256"] != record["candidate"]["current_hash"]:
            return SourceUpdateError("target-changed", "installed target changed after review")
    except SourceLockError:
        return SourceUpdateError("target-changed", "installed target changed after review")
    if "stale" in str(exc).lower():
        return SourceUpdateError("target-changed", "installed target or review candidate changed")
    return SourceUpdateError("commit-failed", "reviewed update could not be applied")


def _attach_commit_local_edits(response: dict, record: dict) -> None:
    preview = record.get("preview")
    if not isinstance(preview, dict):
        return
    local_edits = preview.get("local_edits")
    if isinstance(local_edits, dict):
        response["local_edits"] = copy.deepcopy(local_edits)


def _commit_response(record: dict, target: dict, result: dict, warning: str | None = None) -> dict:
    response = {
        "committed": True,
        "review_id": record["review_id"],
        "snapshot_id": record["review_id"],
        "target": target,
        "content_hash": result.get("content_hash"),
        "source_lock": result.get("source_lock"),
        "rollback_available": True,
    }
    _attach_commit_local_edits(response, record)
    if warning:
        response.update({"result": "committed_with_warning", "code": "committed-with-warning", "warning": warning})
    return response


def _reconcile_after_commit(
    data: Path, scope: str, target: dict, warning: str | None
) -> str | None:
    """Call after the index lock is released (``resync()`` takes it). Never raises."""
    if scope == "global":
        try:
            with _scope_store(data, scope):
                Store(data_dir=data).resync()
        except (OSError, StoreError, ValueError):
            warning = "filesystem update committed; global index reconciliation is pending"
    try:
        _prune_snapshots(data, target)
    except (OSError, SourceUpdateError, ValueError):
        warning = "filesystem update committed; snapshot retention could not be completed"
    return warning


def commit_update_review(
    data_dir: str | Path,
    review_id: str,
    *,
    name: str,
    scope: str,
    target_path: str | Path | None = None,
    approve: bool = False,
) -> dict:
    if approve is not True:
        raise SourceUpdateError("approval-required", "explicit approval is required to apply an update")
    data = data_path(data_dir)
    review_id = _valid_review_id(review_id)
    directory, _ = load_record(data, review_id)
    # STORE-11: the review lock does not exclude Store writes. Take the index lock
    # outermost (index-first, as in store.skill_and_index_locks).
    with mutation_lock(index_lock_path(Store(data_dir=data).skills_dir)):
        with mutation_lock(directory / ".review.lock"):
            _, record = load_record(data, review_id)
            if record["status"] == "pending" and _expired(record):
                _mark_expired(directory, record)
                raise SourceUpdateError("review-expired", "update review has expired")
            require_status(record, "pending", _not_pending, "update review is no longer pending")
            if record.get("target", {}).get("name") != name or record.get("target", {}).get("scope") != scope:
                raise SourceUpdateError("target-mismatch", "apply arguments do not match the reviewed target")
            target = resolve_target(data, name, scope, target_path)
            if not same_target(record["target"], target) or record["target"].get("disabled") != target.get("disabled"):
                raise SourceUpdateError("target-changed", "installed target identity changed after review")
            candidate = review_candidate(data, review_id)
            try:
                if local_manifest(candidate)["sha256"] != record["candidate"]["content_hash"]:
                    raise SourceUpdateError("review-candidate-changed", "staged review candidate changed")
                if local_manifest(Path(target["physical_path"]))["sha256"] != record["candidate"]["current_hash"]:
                    raise SourceUpdateError("target-changed", "installed target changed after review")
            except SourceLockError as exc:
                raise _commit_error(exc, Path(target["physical_path"]), candidate, record) from exc
            snapshot_root = _snapshot_base(data, target) / review_id
            try:
                result = commit_local_update(
                    target["physical_path"],
                    candidate,
                    target=target,
                    review=record["source_review"],
                    approve=True,
                    snapshot_root=snapshot_root,
                    name=name,
                    source=record["source"],
                    local_edit=record.get("local_edit") is True,
                )
            except SourceLockError as exc:
                raise _commit_error(exc, Path(target["physical_path"]), candidate, record) from exc
            # Mark committed under the lock: that makes the review single-use.
            warning = None
            record["status"] = "committed"
            record["committed_at"] = iso(_now())
            record["snapshot_id"] = review_id
            try:
                _write_record(directory, record)
            except (OSError, SourceUpdateError):
                warning = "filesystem update committed; review status could not be persisted"
    warning = _reconcile_after_commit(data, scope, target, warning)
    return _commit_response(record, target, result, warning)


def list_update_snapshots(
    data_dir: str | Path,
    name: str,
    scope: str,
    *,
    target_path: str | Path | None = None,
) -> list[dict]:
    data = data_path(data_dir)
    target = resolve_target(data, name, scope, target_path)
    return _snapshot_entries(data, target)


__all__ = [
    "SourceUpdateError",
    "cancel_update_review",
    "commit_update_review",
    "data_path",
    "list_update_snapshots",
    "load_record",
    "prepare_local_update",
    "prepare_snapshot_update",
    "read_update_review",
    "resolve_target",
    "review_candidate",
    "same_target",
]
