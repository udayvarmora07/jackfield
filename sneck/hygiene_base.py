"""Shared foundation of the hygiene report: identity, record preparation, finding ids and
path redaction. The per-agent analyses and the composer import from here."""

from __future__ import annotations

import os
import contextvars
import hashlib
import json
import stat
from pathlib import Path

from . import paths
from .report_text import MAX_STRING, bounded_text


MAX_GROUP_INSTANCES = 100


MAX_LISTING_CANDIDATES = 25
MAX_LISTING_OVER_CAP = 50
#: docs/29 H2
MAX_BRIDGE_NAMES = 50


# The validator's "very short description" bound (SkillReducer, arXiv
# 2603.29919: 26.4% of 55,315 skills had missing or thin descriptions).
THIN_DESCRIPTION_CHARS = 20


def json_default(value: object) -> str:
    return bounded_text(value)


# Per-report memo of resolved paths: one report resolved ~1,760 paths about
# 16,000 times (~1.9 s of 7 s). Never cached across reports, so changed symlinks
# are seen.
RESOLVED_IDENTITIES: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "hygiene_resolved_identities", default=None
)


def _resolve_identity(value) -> str:
    try:
        return str(Path(str(value)).expanduser().resolve())
    except (OSError, RuntimeError, ValueError):
        return bounded_text(value)


def memoized_identity(value) -> str:
    memo = RESOLVED_IDENTITIES.get()
    if memo is None:
        return _resolve_identity(value)
    key = str(value)
    if key not in memo:
        memo[key] = _observed_identity(value)
    return memo[key]


_MAX_SHARED_PARENTS = 64


def _observed_identity(value) -> str:
    return _plain_identity(str(value)) or _resolve_identity(value)


def _spelled_out(path: str) -> bool:
    return (os.sep == "/" and path.count("/") <= _MAX_SHARED_PARENTS
            and not path.startswith("//") and os.path.normpath(path) == path)


def _plain_identity(path: str) -> str | None:
    """*path* resolved through its memoized parent, or ``None`` when that is not certain.

    Only a spelled-out POSIX path whose last part exists and is no link qualifies.
    Each parent is one more nested call, so very deep paths take the full lookup.
    """
    head, _, tail = path.rpartition("/")
    if not (head.startswith("/") and _spelled_out(path)):
        return None
    candidate = f"{memoized_identity(head).rstrip('/')}/{tail}"
    try:
        return None if stat.S_ISLNK(os.lstat(candidate).st_mode) else candidate
    except (OSError, ValueError):
        return None


def record_path(record: dict):
    value = record.get("physical_path") or record.get("path")
    if not value and isinstance(record.get("provenance"), dict):
        value = record["provenance"].get("path")
    return value


def record_fs_path(record: dict) -> Path | None:
    value = record.get("physical_path") or record.get("path")
    if not value:
        return None
    try:
        return Path(str(value)).expanduser()
    except (TypeError, ValueError):
        return None


def record_identity(record: dict) -> str:
    value = record_path(record)
    if value:
        return memoized_identity(value)
    scope = bounded_text(record.get("scope", ""), 128)
    name = bounded_text(record.get("name", ""), 128)
    return f"<missing-path>/{scope}/{name}"


def record_sort_key(record: dict) -> tuple[str, str, str, str]:
    return (
        str(record.get("name", "")).casefold(),
        str(record.get("scope", "")).casefold(),
        record_identity(record),
        str(record.get("path", "")),
    )


def public_instance(record: dict, *, full: bool = True) -> dict:
    """``full`` adds hashes, tokens and aliases."""
    result = {
        "name": bounded_text(record.get("name", ""), 128),
        "scope": bounded_text(record.get("scope", ""), 128),
        "scope_label": bounded_text(record.get("scope_label", record.get("scope", "")), 128),
        "consumer": bounded_text(record.get("consumer", ""), 128),
        "disabled": bool(record.get("disabled")),
        "addressable": record.get("addressable") is not False,
        "malformed": bool(record.get("malformed")),
    }
    if full:
        result["content_hash"] = bounded_text(record.get("content_hash", ""), 128)
        result["metadata_hash"] = bounded_text(record.get("metadata_hash", ""), 128)
        result["tokens"] = int(record.get("tokens", 0) or 0)
        result["tokens_method"] = bounded_text(record.get("tokens_method", "unavailable"), 64)
    path = record.get("physical_path") or record.get("path")
    if path:
        result["physical_path"] = bounded_text(path, MAX_STRING)
    else:
        result["path"] = "path unavailable"
    if full:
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
        "title": bounded_text(title),
        "explanation": bounded_text(explanation),
        "evidence": safe_evidence,
        "instances": [public_instance(record) for record in shown],
        "recommendation": bounded_text(recommendation),
        "automatic_action": False,
    }


def current_home_prefix(home) -> str:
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
    if not value:
        return "path unavailable"
    text = bounded_text(value, MAX_STRING)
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
