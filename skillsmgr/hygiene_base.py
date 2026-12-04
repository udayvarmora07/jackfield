"""Shared foundation of the hygiene report: identity, record preparation, finding ids and
path redaction. The per-agent analyses and the composer import from here."""

from __future__ import annotations

import os
import contextvars
import hashlib
import json
from pathlib import Path

from . import paths
from .lockfiles import MAX_STRING, bounded_text as _bounded


MAX_GROUP_INSTANCES = 100


MAX_LISTING_CANDIDATES = 25
MAX_LISTING_OVER_CAP = 50
#: docs/29 H2: at most this many agents-only names are listed in the bridge
#: section; the rest are counted as ``omitted``.
MAX_BRIDGE_NAMES = 50


# The validator's "very short description" bound; a listed entry below it gives
# the model almost nothing to route on (SkillReducer, arXiv 2603.29919: 26.4% of
# 55,315 skills had missing or thin descriptions).
THIN_DESCRIPTION_CHARS = 20


def json_default(value: object) -> str:
    return _bounded(value)


# Per-report memo of resolved instance paths.  ``_identity`` is the sort key
# of most orderings in this module, so one report resolved the same ~1,760
# paths about 16,000 times (one ``realpath`` walk each, ~1.9 s of a 7 s
# report).  The memo lives only for one ``hygiene_report`` call -- it is never
# a cache across requests, so a symlink changed between two reports is seen by
# the second one.  Outside a report (``None``) every call resolves afresh.
RESOLVED_IDENTITIES: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "hygiene_resolved_identities", default=None
)


def _resolve_identity(value) -> str:
    try:
        return str(Path(str(value)).expanduser().resolve())
    except (OSError, RuntimeError, ValueError):
        return _bounded(value)


def memoized_identity(value) -> str:
    memo = RESOLVED_IDENTITIES.get()
    if memo is None:
        return _resolve_identity(value)
    key = str(value)
    if key not in memo:
        memo[key] = _resolve_identity(value)
    return memo[key]


def record_identity(record: dict) -> str:
    value = record.get("physical_path") or record.get("path")
    if not value and isinstance(record.get("provenance"), dict):
        value = record["provenance"].get("path")
    if value:
        return memoized_identity(value)
    scope = _bounded(record.get("scope", ""), 128)
    name = _bounded(record.get("name", ""), 128)
    return f"<missing-path>/{scope}/{name}"


def record_sort_key(record: dict) -> tuple[str, str, str, str]:
    return (
        str(record.get("name", "")).casefold(),
        str(record.get("scope", "")).casefold(),
        record_identity(record),
        str(record.get("path", "")),
    )


def public_instance(record: dict) -> dict:
    result = {
        "name": _bounded(record.get("name", ""), 128),
        "scope": _bounded(record.get("scope", ""), 128),
        "scope_label": _bounded(record.get("scope_label", record.get("scope", "")), 128),
        "consumer": _bounded(record.get("consumer", ""), 128),
        "disabled": bool(record.get("disabled")),
        "addressable": record.get("addressable") is not False,
        "malformed": bool(record.get("malformed")),
        "content_hash": _bounded(record.get("content_hash", ""), 128),
        "metadata_hash": _bounded(record.get("metadata_hash", ""), 128),
        "tokens": int(record.get("tokens", 0) or 0),
        "tokens_method": _bounded(record.get("tokens_method", "unavailable"), 64),
    }
    path = record.get("physical_path") or record.get("path")
    if path:
        result["physical_path"] = _bounded(path, MAX_STRING)
    else:
        result["path"] = "path unavailable"
    result.update(_public_aliases(record))
    return result


def _public_aliases(record: dict) -> dict:
    aliases = record.get("_aliases", [])
    if len(aliases) <= 1:
        return {}
    result = {"observations": aliases[:MAX_GROUP_INSTANCES]}
    if len(aliases) > MAX_GROUP_INSTANCES:
        result["observations_total"] = len(aliases)
        result["observations_truncated"] = True
    return result


def stable_finding_id(category: str, records: list[dict]) -> str:
    identities = sorted(record_identity(record) for record in records)
    payload = json.dumps(
        {"category": category, "instances": identities},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=json_default,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def make_finding(
    category: str,
    severity: str,
    confidence: str,
    title: str,
    explanation: str,
    records: list[dict],
    evidence: dict,
    recommendation: str,
) -> dict:
    ordered = sorted(records, key=record_sort_key)
    shown = ordered[:MAX_GROUP_INSTANCES]
    safe_evidence = json.loads(json.dumps(evidence, ensure_ascii=False, default=json_default))
    if len(ordered) > MAX_GROUP_INSTANCES:
        safe_evidence["instances_truncated"] = True
        safe_evidence["instances_total"] = len(ordered)
    return {
        "id": stable_finding_id(category, ordered),
        "category": category,
        "severity": severity,
        "confidence": confidence,
        "title": _bounded(title),
        "explanation": _bounded(explanation),
        "evidence": safe_evidence,
        "instances": [public_instance(record) for record in shown],
        "recommendation": _bounded(recommendation),
        "automatic_action": False,
    }


def current_home_prefix(home) -> str:
    """The resolved home directory, for displaying paths as ``~/…``."""
    base = home
    if base is None:
        try:
            base = paths.home_dir()
        except (OSError, RuntimeError):
            return ""
    try:
        return str(Path(str(base)).expanduser().resolve())
    except (OSError, RuntimeError, ValueError):
        return ""


def redacted_path(value, home_prefix: str) -> str:
    """A bounded path with the home directory shown as ``~``, in native separators."""
    if not value:
        return "path unavailable"
    text = _bounded(value, MAX_STRING)
    if home_prefix and (text == home_prefix or text.startswith(home_prefix + os.sep)):
        return "~" + text[len(home_prefix):]
    return text


def record_scopes(record: dict) -> set[str]:
    scopes = {str(record.get("scope") or "")}
    for alias in record.get("_aliases", []):
        if isinstance(alias, dict):
            scopes.add(str(alias.get("scope") or ""))
    return scopes


def frontmatter_value(record: dict, key: str):
    for partition in ("portable_frontmatter", "frontmatter_extensions"):
        mapping = record.get(partition)
        if isinstance(mapping, dict) and key in mapping:
            return mapping[key]
    return None
