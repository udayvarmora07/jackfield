"""The doctor report shared by the CLI and ``GET /api/doctor``."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import root_discovery, scopes
from .diagnostics import diagnose as _diagnose
from .errors import StoreError
from .hygiene import hygiene_hints, hygiene_report, installed_code_report
from .loader import DOCTOR_RESCAN_EVENT

__all__ = ["doctor_report", "hygiene_evidence", "hygiene_hints_report", "installed_code_evidence", "require_scope", "scope_doctor_report"]

_MAX_REASON = 512


def require_scope(scope: str) -> None:
    if scope != "all" and scope not in {item.id for item in scopes.known_scopes()}:
        raise StoreError(f"unknown scope {scope!r}")


def reject_hygiene_with_explain(hygiene: bool, explain: object, *, flag_prefix: str = "") -> None:
    """``flag_prefix`` is ``--`` for CLI flag names."""
    if hygiene and explain:
        raise StoreError(
            f"doctor {flag_prefix}hygiene cannot be combined with {flag_prefix}explain"
        )


def scope_doctor_report(scope_id: str, *, _snapshot=None) -> dict:
    """Audit one agent scope from its filesystem tree."""
    scope, entries, scan_issues = _scope_snapshot(scope_id, _snapshot)

    def names(flag: str) -> list[str]:
        return sorted(str(entry["name"]) for entry in entries if entry.get(flag))

    malformed = names("malformed")
    report = {
        "scope": scope_id,
        "path": str(scope.base),
        "skills_on_disk": len(entries),
        "malformed_documents": malformed,
        "undecodable_documents": names("encoding_error"),
        "conflicting_documents": names("document_conflict"),
        "ok": not malformed,
    }
    report.update(scan_issues)
    return report


def _scope_doctor_scan(scope_id: str, *, collector=None):
    scope = scopes.scope_by_id(scope_id)
    if scope is None:
        raise StoreError(f"unknown scope {scope_id!r}")
    degraded = []
    try:
        with os.scandir(scope.base):
            pass
    except FileNotFoundError:
        pass
    except OSError as exc:
        degraded.append({"section": "scope-scan", "reason": str(exc)[:_MAX_REASON]})
    entries = [] if degraded else scopes.scan_scope(scope_id, include_husks=True, collector=collector)

    issues = {"ok": False, "degraded": degraded} if degraded else {}
    return scope, entries, issues


def _scope_snapshot(scope_id, snapshot):
    # A call keeps the report within its complexity baseline.
    return _scope_doctor_scan(scope_id) if snapshot is None else snapshot


def _add_scope_summary(report: dict, read_rows) -> None:
    """BUG-8: a failure is reported under ``degraded``, not as "no duplicates"."""
    try:
        records = read_rows()
        report["scopes"] = scopes.list_scopes(records=records)
        report["duplicates"] = scopes.find_duplicates(records)
    except Exception as exc:
        _diagnose("doctor scope=all enrichment failed", exc)
        report["scopes"] = []
        report["duplicates"] = []
        report.setdefault("degraded", []).append({
            "section": "scopes/duplicates",
            "reason": f"the scope and duplicate scan failed: {exc}",
        })


def _scan_for_hygiene(store, scope_id: str, events: list[dict], clean: dict) -> list[dict]:
    """*clean* collects the rows of agent scopes read without an event."""
    if scope_id == "global":
        return scopes.scan_global(store, include_husks=True, collector=events)
    rows = scopes.scan_scope(scope_id, collector=events)
    if not events:
        clean[scope_id] = rows
    return rows


def _hygiene_records(store, scope: str, clean: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Never widens roots."""
    records: list[dict] = []
    degraded: list[dict] = []
    descriptors = [item for item in scopes.known_scopes() if scope == "all" or item.id == scope]
    for descriptor in descriptors:
        events: list[dict] = []
        try:
            records.extend(_scan_for_hygiene(store, descriptor.id, events, {} if clean is None else clean))
        except Exception as exc:
            _diagnose(f"hygiene scan of scope {descriptor.id!r} failed", exc)
            events.append({"section": "scope-scan", "reason": "scope scan failed"})
        degraded.extend({**event, "scope": descriptor.id} for event in events)
    return records, degraded


def hygiene_evidence(store, scope: str, *, project_root=None, _snapshot=None) -> dict:
    records, degraded = _hygiene_snapshot(store, scope, _snapshot)
    try:
        result = hygiene_report(records, scope=scope, project_root=project_root)
    except Exception as exc:
        result = hygiene_report([], scope=scope, project_root=project_root)
        degraded.append({
            "section": "hygiene-report",
            "reason": "complete hygiene analysis was unavailable",
            "detail": str(exc)[:_MAX_REASON],
        })
    result["degraded"] = _sorted_degraded([*result["degraded"], *degraded])
    fingerprints = result["document_fingerprints"]
    try:
        context = ["document-fingerprints-v1", str(Path(store.data_dir).expanduser().resolve()), scope,
                   str(Path(project_root).expanduser().resolve()) if project_root is not None else None]
        payload = json.dumps(context, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        fingerprints["context_id"] = hashlib.sha256(payload).hexdigest()
    except (OSError, RuntimeError, ValueError, TypeError, UnicodeError) as exc:
        result["degraded"].append({"section": "fingerprint-context", "reason": str(exc)[:_MAX_REASON]})
    if result["degraded"] or result["summary"].get("partial"):
        result["summary"]["partial"] = True
        fingerprints["status"] = "partial"
    return result


def hygiene_hints_report(store, scope: str) -> dict:
    """Only the hints the attention page and the skill reader use; no health check."""
    require_scope(scope)
    records, degraded = _hygiene_records(store, scope)
    result = hygiene_hints(records, scope=scope)
    result["degraded"] = _sorted_degraded([*result["degraded"], *degraded])
    return {"hygiene": result}


def installed_code_evidence(store, scope: str) -> dict:
    """Only the hidden-code check of installed skills; it reads their bundled files."""
    require_scope(scope)
    records, degraded = _hygiene_records(store, scope)
    result = installed_code_report(records, scope=scope)
    result["degraded"] = _sorted_degraded([*result["degraded"], *degraded])
    return {"hygiene": result}


def _sorted_degraded(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda item: (
        str(item.get("section", "")), str(item.get("scope", "")), str(item.get("reason", ""))))


def _hygiene_snapshot(store, scope, snapshot):
    # A call keeps the report within its complexity baseline.
    return _hygiene_records(store, scope) if snapshot is None else snapshot


def _agent_report(store, scope, hygiene):
    if not hygiene:
        return scope_doctor_report(scope), None
    events = []
    snapshot = _scope_doctor_scan(scope, collector=events)
    if any(event.get('reason') == DOCTOR_RESCAN_EVENT for event in events):
        return _rescan_agent_report(store, scope, events)
    report = scope_doctor_report(scope, _snapshot=snapshot)
    if snapshot[2]:
        # Preserve the independent hygiene observation when the root probe fails.
        return report, None
    records = _without_husks(snapshot[1])
    return report, (records, [{**event, 'scope': scope} for event in events])


def _rescan_agent_report(store, scope, events):
    report = scope_doctor_report(scope)
    records, degraded = _hygiene_records(store, scope)
    degraded.extend({**event, 'scope': scope} for event in events
                    if event.get('reason') != DOCTOR_RESCAN_EVENT)
    return report, (records, degraded)


def _without_husks(entries):
    records = [row for row in entries if not row.get('document_missing')]
    if len(records) != len(entries):
        root_discovery.annotate_instance_states(records)
    return records


def _add_all_scopes(store, report, hygiene):
    if not hygiene:
        _add_scope_summary(report, lambda: scopes.list_all())
        return None
    clean: dict[str, list[dict]] = {}
    snapshot = _hygiene_records(store, "all", clean)
    _add_scope_summary(report, lambda: scopes.list_all_sharing(clean))
    return snapshot


def doctor_report(store, scope: str, *, hygiene: bool = False, project_root=None) -> dict:
    require_scope(scope)
    report, snapshot = (store.doctor(), None) if scope in ("global", "all") else _agent_report(store, scope, hygiene)
    if scope == "all":
        snapshot = _add_all_scopes(store, report, hygiene)
    if hygiene:
        report["hygiene"] = hygiene_evidence(store, scope, project_root=project_root, _snapshot=snapshot)
    return report
