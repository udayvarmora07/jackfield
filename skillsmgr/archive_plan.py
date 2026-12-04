"""Review and plan an archive import before anything is written.

Reads the archive into staging, decides what each entry would do to the library
(add, replace, skip), and fingerprints the destinations so ``Store.import_`` can
refuse an apply whose targets changed after review.  Applying the plan stays in
``store``: this module never writes to the library.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import zipfile
from pathlib import Path

from . import archive as _archive
from . import path_safety
from .catalog import catalog_path, load_catalog
from .clock import trash_entry_name
from .errors import StoreError
from .file_reads import read_regular_file
from .names import validate_skill_name
from .tree_hash import reviewed_tree_hash


def _validate_full_payload(kind: str, source: Path) -> bool:
    """Return whether one preflighted full-import payload is usable."""
    if kind == "trash":
        return source.is_dir() and trash_entry_name(source) is not None
    return source.is_file()


def _full_catalog_entry(store, tmp: Path, *, replace: bool) -> tuple[str, str, Path, Path]:
    source = catalog_path(tmp)
    if not source.is_file():
        raise StoreError("archive catalog metadata is missing or invalid")
    try:
        load_catalog(tmp)
        catalog = catalog_path(store.data_dir)
        if os.path.lexists(catalog.parent) and (catalog.parent.is_symlink() or not catalog.parent.is_dir()):
            raise ValueError("catalog destination must be an unlinked directory")
        dest = path_safety.contained_entry(store.data_dir, catalog.parent.name, catalog.name)
    except (OSError, ValueError) as exc:
        raise StoreError(f"could not prepare archive catalog: {exc}") from exc
    _archive.check_full_destination(source, dest, replace=replace)
    return "catalog", source.name, source, dest


def plan_full_restore(
    store, tmp: Path, manifest: dict, *, replace: bool
) -> list[tuple[str, str, Path, Path]]:
    """Validate full-archive trash/templates payloads before any mutation.

    Every manifest entry must resolve to a safe contained destination and to an
    existing archive payload; otherwise the whole import fails before a single
    live skill or metadata file is touched.
    """
    entries: list[tuple[str, str, Path, Path]] = []
    for kind in ("trash", "templates"):
        dest_root = (store.trash_dir if kind == "trash" else store.templates_dir).resolve()
        for label in manifest.get(kind) or []:
            source = tmp / kind / label
            if not _validate_full_payload(kind, source):
                raise StoreError(f"archive {kind} entry is missing or invalid: {label!r}")
            try:
                dest = path_safety.contained_entry_under(dest_root, label, check_name=False)
            except ValueError as exc:
                raise StoreError(f"archive {kind} entry escapes the data directory: {label!r}") from exc
            _archive.check_full_destination(source, dest, replace=replace)
            entries.append((kind, label, source, dest))
    if manifest.get("catalog"):
        entries.append(_full_catalog_entry(store, tmp, replace=replace))
    return entries


def _plan_unlisted_skills(store, tmp: Path, planned: list, planned_names: set, skipped: list, checked: bool) -> None:
    for source in sorted((tmp / "skills").iterdir()):
        if not source.is_dir():
            continue
        try:
            name = validate_skill_name(source.name)
        except ValueError:
            skipped.append(source.name)
            continue
        if name in planned_names:
            raise StoreError(f"duplicate skill in archive: {name!r}")
        planned_names.add(name)
        if not _archive.has_unambiguous_skill_document(source):
            skipped.append(source.name)
            continue
        _archive.validate_imported_skill(source, name)
        if not checked:
            path_safety.require_safe_skill_path(store.skills_dir, name)
        planned.append((name, source, {"name": name})
        )


def plan_import_skills(store, tmp: Path, skills: list[dict], skipped: list[str], checked: bool) -> list:
    planned: list[tuple[str, Path, dict]] = []
    planned_names: set[str] = set()
    for entry in skills:
        name = entry["name"]
        if name in planned_names:
            raise StoreError(f"duplicate skill in archive manifest: {name!r}")
        planned_names.add(name)
        source = tmp / "skills" / name
        if not source.is_dir():
            raise StoreError(f"archive manifest skill path is missing: {name!r}")
        if not _archive.has_unambiguous_skill_document(source):
            raise StoreError(f"archive manifest skill has no SKILL.md: {name!r}")
        _archive.validate_imported_skill(source, name)
        if not checked:
            path_safety.require_safe_skill_path(store.skills_dir, name)
        planned.append((name, source, entry))

    if not skills and (tmp / "skills").is_dir():
        _plan_unlisted_skills(store, tmp, planned, planned_names, skipped, checked)

    if skills and (tmp / "skills").is_dir():
        unexpected = sorted(
            p.name for p in (tmp / "skills").iterdir()
            if p.is_dir() and p.name not in planned_names
        )
        if unexpected:
            raise StoreError(
                f"archive contains skills missing from manifest: {unexpected[0]!r}"
            )

    return planned


def import_destination_evidence(path: Path, *, presence_only: bool = False) -> dict:
    """Describe an exact target without following links; fail closed on unsafe trees."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {"type": "missing"}
    if presence_only:
        return {"type": "occupied", "mode": stat.S_IFMT(info.st_mode)}
    if stat.S_ISLNK(info.st_mode):
        return {"type": "link", "target": os.readlink(path)}
    if stat.S_ISDIR(info.st_mode):
        return {"type": "directory", "hash": reviewed_tree_hash(path)}
    if stat.S_ISREG(info.st_mode):
        return {"type": "file", "mode": stat.S_IMODE(info.st_mode),
                "hash": hashlib.sha256(read_regular_file(path, 16 * 1024 * 1024, follow_symlinks=False)).hexdigest()}
    raise StoreError("cannot safely review a special-file import destination")


def import_review(skills_dir: Path, archive: Path, force: bool, full: bool, planned: list, full_entries: list, skipped: list, archive_hash: str) -> dict:
    entries, evidence = [], []
    for name, source, entry in planned:
        dest = skills_dir.resolve() / name
        state = import_destination_evidence(dest, presence_only=not force)
        exists = state["type"] != "missing"
        compatible = not exists or _archive.compatible_destination(source, dest)
        action = "add" if not exists else "replace" if force and compatible else "skip"
        row = {"name": name, "place": "library", "action": action}
        if action == "skip":
            row["reason"] = "already exists" if not force else "destination is not an unlinked skill directory"
        elif entry.get("content_hash") and not _archive.tree_hash_matches(source, entry["content_hash"]):
            row.update(action="skip", reason="archive content hash mismatch")
        entries.append(row)
        evidence.append([str(dest), state])
    for kind, label, source, dest in full_entries:
        state = import_destination_evidence(dest, presence_only=not force)
        exists = state["type"] != "missing"
        row = {"name": label, "place": kind, "action": "add" if not exists else "replace" if force else "skip"}
        if row["action"] == "skip":
            row["reason"] = "already exists"
        entries.append(row)
        evidence.append([str(dest), state])
    entries.extend({"name": name, "place": "library", "action": "skip", "reason": "invalid or missing skill document"} for name in skipped)
    payload = {"archive": archive_hash, "force": force, "full": full, "entries": entries, "evidence": evidence}
    plan_id = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"plan_id": plan_id, "entries": entries, "source": archive.name, "force": force, "full": full,
            "_evidence": dict(evidence)}


def check_reviewed_destination(evidence: dict, dest: Path) -> None:
    expected = evidence[str(dest)]
    if import_destination_evidence(dest, presence_only=expected.get("type") == "occupied") != expected:
        raise StoreError("An import destination changed after review. Review the archive again.")


def _snapshot_import_archive(source: Path, tmp: Path) -> tuple[Path, str]:
    """Bind the plan to exactly the bounded bytes subsequently extracted."""
    try:
        payload = read_regular_file(source, _archive.MAX_ARCHIVE_COMPRESSED_BYTES)
        snapshot = tmp / ".archive-input"
        snapshot.write_bytes(payload)
    except (OSError, ValueError) as exc:
        raise StoreError(f"could not read the archive safely: {exc}") from exc
    return snapshot, hashlib.sha256(payload).hexdigest()


def review_archive_input(archive: Path, tmp: Path, preview: bool, plan_id: str | None):
    if preview or plan_id is not None:
        return _snapshot_import_archive(archive, tmp)
    return archive, ""


def extract_import_archive(archive: Path, dest: Path) -> None:
    """Sniff and safely extract either supported archive format into staging."""
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive, "r") as zipped:
            members = _archive.validate_zip_members(zipped, archive.stat().st_size)
            _archive.extract_zip_members(zipped, dest, members)
    else:
        _extract_tar_archive(archive, dest)


def _extract_tar_archive(archive: Path, dest: Path) -> None:
    """Walk a tar behind the streamed caps in ``archive.open_tar`` (R1/S1)."""
    with _archive.open_tar(archive) as tar:
        members = _archive.validate_members(tar, archive.stat().st_size)
        _archive.extract_members(tar, dest, members)
