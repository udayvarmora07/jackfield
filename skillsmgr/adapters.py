"""Read-only consumer adapter catalog and contained project observations."""

from __future__ import annotations

from pathlib import Path

from . import agents, effective
from .errors import StoreError
from .root_discovery import project_scope_specs

VERIFIED_ON = "2026-09-09"


def _root_record(root: dict) -> dict:
    known = bool(root.get("scope") or root.get("rel") or root.get("path")
                 or root.get("home"))
    return {
        "scope": root.get("scope"),
        "relative_path": root.get("rel"),
        "absolute_path": root.get("path"),
        "home_path": root.get("home"),
        "path_known": known,
        "recursive": bool(root.get("recursive") or root.get("nested")),
        "nested": bool(root.get("nested")),
    }


def catalog() -> list[dict]:
    """Return adapter records derived from the primary-source inventory."""
    records: list[dict] = []
    for adapter_id, spec in effective.CONSUMERS.items():
        roots: list[dict] = []
        tiers: list[dict] = []
        for tier in spec.get("tiers", ()):
            tier_roots = [_root_record(root) for root in tier.get("roots", ())]
            roots.extend(tier_roots)
            tiers.append({
                "id": tier.get("id"),
                "label": tier.get("label"),
                "roots": tier_roots,
                "note": tier.get("note", ""),
            })
        policy = spec.get("policy", "undocumented")
        records.append({
            "id": adapter_id,
            "label": spec.get("label", adapter_id),
            "tier": "verified" if policy == "ordered" else "experimental",
            "status": "verified" if policy == "ordered" else "unknown-precedence",
            "candidate_roots": roots,
            "tiers": tiers,
            "precedence": {
                "policy": policy,
                "status": "documented" if policy == "ordered" else "unknown",
                "evidence": spec.get("source"),
                "notes": spec.get("notes", ""),
            },
            "reload": agents.reload_note(adapter_id),
            "platform_support": "portable path rules; availability is observed at runtime",
            "last_verified": VERIFIED_ON,
        })
    return records


def project_observation(project: str | Path | None, allowed_roots: list[Path] | None = None) -> dict:
    if project is None or not str(project).strip():
        return {"status": "not-requested", "path": None, "skills_roots": []}
    try:
        candidate = Path(str(project)).expanduser()
        resolved = candidate.resolve()
    except (RuntimeError, ValueError):
        raise StoreError("invalid project path") from None
    except OSError:
        return {"status": "inaccessible", "path": effective.REDACTED_ROOT, "skills_roots": []}
    roots = [Path(root).resolve() for root in (allowed_roots or [])]
    if roots and not effective.under_any(roots, resolved):
        return {
            "status": "outside-managed-roots",
            "path": effective.REDACTED_ROOT,
            "skills_roots": [],
            "paths_redacted": True,
        }
    if not resolved.is_dir():
        return {"status": "missing", "path": str(resolved), "skills_roots": []}
    candidates = []
    for spec in project_scope_specs():
        if spec.consumer is not None:
            root = resolved / spec.rel
            candidates.append({"path": str(root), "exists": root.is_dir(), "relative": spec.rel})
    return {"status": "accepted", "path": str(resolved), "skills_roots": candidates, "paths_redacted": False}


def workspaces_payload(project: str | None = None, allowed_roots: list[Path] | None = None) -> dict:
    return {
        "adapters": catalog(),
        "project": project_observation(project, allowed_roots),
        "managed_roots": list(dict.fromkeys(str(Path(root).resolve()) for root in allowed_roots or ())),
        "model": "read-only adapter evidence; effective_state remains unresolved",
    }


def archive_readiness(scope_ids, usage_coverage, *, project_paths=None, observed_roots=None):
    """Report documented consumer hints and the outstanding archive prerequisites."""
    documented = {scope: [] for scope in scope_ids}
    project_paths = project_paths or {}
    observed_roots = observed_roots or {}
    peers = {}
    for scope, root in observed_roots.items():
        peers.setdefault(root, set()).add(scope)
    for adapter in sorted(catalog(), key=lambda adapter: adapter["id"]):
        consumer = adapter["id"]
        observed = usage_coverage.get(consumer)
        status = observed.get("status") if isinstance(observed, dict) else None
        direct = {root["scope"] for root in adapter["candidate_roots"]}
        relative = {root["relative_path"] for root in adapter["candidate_roots"] if root["relative_path"]}
        for scope, readers in documented.items():
            aliases = peers.get(observed_roots.get(scope), (scope,))
            if any(alias in direct or project_paths.get(alias) in relative for alias in aliases):
                readers.append({"consumer": consumer, "transcript_scan": status or "no-reader"})
    return {
        "consumer_mapping": "partial",
        "usage_continuity": "unverified",
        "edit_install_continuity": "unverified",
        "documented_scope_consumers": documented,
    }
