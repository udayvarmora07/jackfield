"""Hygiene evidence from lockfiles and per-skill source-lock sidecars."""

from __future__ import annotations

import os

from . import lockfiles, paths, source_lock
from .hygiene_base import current_home_prefix, make_finding, record_fs_path, record_identity, redacted_path
from .report_text import bounded_text


def _source_lock_status(record: dict, path: str, degraded: list[dict]) -> dict:
    """Read one instance's source-lock state, degrading instead of raising."""
    try:
        return source_lock.source_lock_status(path)
    except Exception as exc:
        degraded.append({"instance": bounded_text(record_identity(record)), "section": "source-lock", "reason": bounded_text(str(exc))})
        return {"state": "inaccessible", "error": str(exc)}


def _source_lock_finding(record: dict, status: dict) -> dict:
    """Turn one present source-lock state into a hygiene finding."""
    state = status.get("state", "inaccessible")
    lock = status.get("lock") if isinstance(status.get("lock"), dict) else {}
    if state == "changed":
        return make_finding(
            "source-lock-drift", "warning", "observed",
            f"{record.get('name', '')} differs from its source lock",
            "The installed tree differs from the recorded source-lock content hash.",
            [record], {"state": state, "content_hash": status.get("content_hash")},
            "Inspect the exact source/update review before applying any deliberate change.",
        )
    if state == "inaccessible":
        return make_finding(
            "source-lock-inaccessible", "warning", "observed",
            f"{record.get('name', '')} source evidence is inaccessible",
            "The source-lock sidecar or current tree could not be safely read or manifested.",
            [record], {"state": state, "error": bounded_text(status.get("error", "source evidence unavailable"))},
            "Inspect the exact physical directory and source-lock sidecar permissions manually.",
        )
    if state == "unbound":
        return make_finding(
            "source-lock-unbound", "warning", "observed",
            f"{record.get('name', '')} source-lock sidecar is not bound to this install",
            "No binding recorded in the manager's private data directory matches this sidecar, so it may have been forged or copied from another install.",
            [record], {
                "state": state,
                "recorded_state": status.get("recorded_state"),
                "install_binding": status.get("install_binding"),
                "content_hash": status.get("content_hash"),
            },
            "Treat this source evidence as unverified until a reviewed source/update is applied here.",
        )
    return make_finding(
        "source-lock-evidence", "info", "observed",
        f"{record.get('name', '')} has source-lock evidence",
        "A source identity and recorded content hash are present; this is evidence, not a safety or trust verdict.",
        [record], {
            "state": state,
            "content_hash": status.get("content_hash"),
            "recorded_content_hash": lock.get("content_hash"),
            "checked_at": lock.get("checked_at"),
            "source": _safe_source(lock),
        },
        "Use the existing source/update review surface when inspecting this exact instance.",
    )


def source_lock_findings(records: list[dict], unavailable: list[dict], degraded: list[dict]) -> list[dict]:
    findings = []
    for record in records:
        path = record_fs_path(record)
        if path is None or record.get("addressable") is False:
            continue
        status = _source_lock_status(record, path, degraded)
        if status.get("state") == "missing":
            unavailable.append({
                "signal": "source-lock",
                "scope": record.get("scope", ""),
                "name": record.get("name", ""),
                "state": "missing",
                "explanation": "No source-lock sidecar is recorded for this physical instance; freshness and provenance are not observed.",
            })
            continue
        findings.append(_source_lock_finding(record, status))
    return findings


def _safe_source(lock: object) -> dict:
    if not isinstance(lock, dict):
        return {}
    source = lock.get("source")
    if not isinstance(source, dict):
        return {}
    return {
        key: bounded_text(source[key])
        for key in ("kind", "value", "revision", "digest")
        if source.get(key) is not None
    }


def lockfile_section(
    degraded: list[dict],
    *,
    project_root,
    home,
    xdg_state_home,
) -> dict:
    """Gather lockfile evidence without letting one unreadable lock abort the report."""
    try:
        # paths.home_dir() treats an empty HOME as unresolvable (SCOPE-17);
        # Path.home() would read /.agents instead.
        resolved_home = home if home is not None else paths.home_dir()
    except (OSError, RuntimeError, ValueError):
        resolved_home = None
    if xdg_state_home is None:
        xdg_state_home = os.environ.get("XDG_STATE_HOME") or None
    try:
        evidence = lockfiles.lockfile_evidence(
            resolved_home,
            project_root=project_root,
            xdg_state_home=xdg_state_home,
        )
        return _redact_lockfile_paths(evidence, current_home_prefix(resolved_home))
    except Exception as exc:  # bounded evidence, never a report failure
        reason = bounded_text(str(exc))
        degraded.append({"section": "lockfiles", "reason": reason})
        return lockfiles.unavailable_evidence(f"lockfile evidence was unavailable: {reason}")


def _redact_lockfile_paths(evidence: dict, home_prefix: str) -> dict:
    """Show home-relative lockfile paths as ``~``, like the rest of the report."""
    for kind in ("global", "project"):
        lock = evidence.get(kind)
        if not isinstance(lock, dict):
            continue
        for key in ("path", "installed_root"):
            if lock.get(key):
                lock[key] = redacted_path(lock[key], home_prefix)
        for row in lock.get("entries") or []:
            if isinstance(row, dict) and row.get("installed_path"):
                row["installed_path"] = redacted_path(row["installed_path"], home_prefix)
        _redact_collision_paths(lock.get('name_collisions', []), home_prefix)
    for signal in evidence.get("unavailable_signals") or []:
        if isinstance(signal, dict) and signal.get("path"):
            signal["path"] = redacted_path(signal["path"], home_prefix)
    return evidence


def _redact_collision_paths(collisions, home_prefix):
    for collision in collisions:
        collision['installed_path'] = redacted_path(collision['installed_path'], home_prefix)


def lockfile_path_findings(section):
    findings = []
    for kind in ('global', 'project'):
        lock = section.get(kind, {})
        collisions = lock.get('name_collisions', [])
        if collisions:
            findings.append(make_finding(
                'lockfile-name-collision', 'warning', 'observed',
                f'{kind.title()} lock names map to the same installed folder',
                'Different declared skill names normalize to one local folder. Per-entry '
                'presence and hashes therefore do not establish separate installed copies.',
                [], {'kind': kind, 'groups': collisions[:50], 'omitted': max(0, len(collisions) - 50)},
                'Review the original lock keys and installed folder before choosing an update. No source path is selected automatically.',
            ))
        uncertain = [row for row in lock.get('entries', []) if _uncertain_source_path(row)]
        if uncertain:
            findings.append(make_finding(
                'lockfile-source-path', 'info', 'partial',
                f'{kind.title()} lock source paths need review',
                'A source-path declaration has an unknown type, parent segments or an oversized value. '
                'This report does not inspect the source repository; installed-folder hashes '
                'cannot establish a unique upstream source match.',
                [], {'kind': kind, 'count': len(uncertain), 'source_resolution': 'unverified'},
                'Inspect skillPath in the original lockfile and its source checkout. A declaration is not proof of current source resolution.',
            ))
    return findings


def _uncertain_source_path(row):
    path = row.get('source_path', {})
    return path.get('state') == 'unrecognized' or path.get('parent_segments') or path.get('truncated')
