"""Scope-root inventory for archive candidates: which skills each scope holds, their
document mtimes, and shared-root de-duplication so one folder is scanned once."""

import stat
from pathlib import Path

from .clock import iso
from .documents import ACTIVE_DOCUMENT, DISABLED_DOCUMENT
from .errors import StoreError
from .names import validate_skill_name


def _candidate_mtime(record):
    if record.get("malformed") or record.get("read_only"):
        return None
    name = DISABLED_DOCUMENT if record["disabled"] else ACTIVE_DOCUMENT
    # The loader's provenance keeps the named entry, even when the global
    # scope row's path has already resolved an in-library directory alias.
    document = Path(record["provenance"]["path"]) / name
    try:
        # Use the chosen on-disk document. Skip links, including links in an
        # ancestor, and files that can no longer be inspected after scanning.
        if document.resolve(strict=True) != document:
            return None
        info = document.lstat()
        if stat.S_ISREG(info.st_mode):
            return iso(info.st_mtime)
    except (OSError, RuntimeError, ValueError, OverflowError):
        return None
    return None


def _candidate_rows(records, physical_root, named_root):
    for record in records:
        try:
            validate_skill_name(record["name"])
        except ValueError:
            continue
        # The peer-link record's provenance names the target. Keep the named
        # entry in this scope, as we do for in-scope links and ordinary skills.
        entry = record.get("path") if record.get("read_only") else record["provenance"]["path"]
        path = Path(entry) if entry else None
        relative = None
        if path is not None:
            for root in (physical_root, named_root):
                if path.is_relative_to(root):
                    relative = path.relative_to(root).as_posix()
                    break
        yield {"scope": record["scope"], "name": record["name"], "relative_path": relative,
               "last_edit": _candidate_mtime(record)}


def _note_standalone_document(descriptor, diagnostics):
    if descriptor.consumer not in ("gemini", "shared-agent-skills"):
        return
    try:
        (descriptor.base / ACTIVE_DOCUMENT).lstat()
    except FileNotFoundError:
        return
    except OSError:
        reason = "standalone Gemini SKILL.md could not be inspected"
    else:
        reason = "standalone Gemini SKILL.md is outside the managed skill inventory"
    diagnostics.append({"section": "scope-scan", "reason": reason})


def _scan_root_key(descriptor, physical_root):
    # The global scan has no peer-link allowances. Command Code stops its
    # recursive scan at a skill folder, whereas other recursive scans descend.
    return (physical_root, descriptor.id == "global", descriptor.recursive,
            descriptor.consumer == "commandcode")


def _root_fingerprint(info):
    return info.st_dev, info.st_ino, info.st_mtime_ns


def _root_still_matches(base, physical_root, fingerprint):
    try:
        return base.resolve(strict=True) == physical_root and _root_fingerprint(base.stat()) == fingerprint
    except (OSError, RuntimeError):
        return False


def candidate_inventory(descriptors, inventory, observed_roots, scan_scope):
    completed_scans = {}
    for descriptor in descriptors:
        evidence = inventory[descriptor.id]
        diagnostics = evidence["diagnostics"]
        try:
            before = descriptor.base.stat()
            if not stat.S_ISDIR(before.st_mode):
                diagnostics.append({"section": "scope-scan", "reason": "scope root is not a directory"})
                evidence["status"] = "partial"
                continue
            physical_root = descriptor.base.resolve(strict=True)
        except FileNotFoundError:
            evidence["status"] = "missing"
            continue
        except (OSError, RuntimeError):
            diagnostics.append({"section": "scope-scan", "reason": "scope root could not be inspected"})
            evidence["status"] = "partial"
            continue
        _note_standalone_document(descriptor, diagnostics)
        key = _scan_root_key(descriptor, physical_root)
        fingerprint = _root_fingerprint(before)
        previous = completed_scans.get(key)
        if previous is not None and previous[1] == fingerprint and _root_still_matches(descriptor.base, physical_root, fingerprint):
            observed_roots[descriptor.id] = physical_root
            evidence.update(status="partial" if diagnostics else "shared-root", canonical_scope=previous[0])
            continue
        try:
            records = scan_scope(descriptor, collector=diagnostics)
        except (OSError, RuntimeError, StoreError):
            diagnostics.append({"section": "scope-scan", "reason": "scope scan failed"})
            evidence["status"] = "partial"
            continue
        if _root_still_matches(descriptor.base, physical_root, fingerprint):
            observed_roots[descriptor.id] = physical_root
        else:
            diagnostics.append({"section": "scope-scan", "reason": "scope root changed during scan"})
        if any(record.get("addressable") is False and not record.get("document_missing") for record in records):
            diagnostics.append({"section": "scope-scan", "reason": "one or more skill names are outside the managed inventory"})
        evidence["status"] = "partial" if diagnostics else "scanned"
        if evidence["status"] == "scanned":
            completed_scans[key] = (descriptor.id, fingerprint)
        yield from _candidate_rows(records, physical_root, descriptor.base)


def scan_candidate_scope(descriptor, *, collector):
    from . import scopes

    if descriptor.id == "global":
        return scopes.scan_scope("global", collector=collector)
    return scopes._scan_agent_scope(descriptor, collector=collector)
