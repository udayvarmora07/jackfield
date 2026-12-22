"""The skill listing one agent scope offers a model, and what may be sent of it.

A skill hidden from the model (disabled, unreadable, ``disable-model-invocation``)
is not in the listing; descriptions are capped as the agents cap them.
"""
from __future__ import annotations

import random
import re

from . import scopes
from .ai import AiRun
from .ai_errors import AiError
from .names import validate_skill_name

DESCRIPTION_CAP = 1536          # Claude Code's per-entry listing cap (docs/34)
MAX_LISTED = 600


def unreadable(record: dict) -> bool:
    return any(record.get(flag) for flag in ("decode_error", "document_missing", "malformed"))


def hidden(record: dict) -> bool:
    if record.get("disabled") or unreadable(record) or record.get("addressable") is False:
        return True
    for part in ("portable_frontmatter", "frontmatter_extensions"):
        mapping = record.get(part)
        if isinstance(mapping, dict) and mapping.get("disable-model-invocation") is True:
            return True
    return False


def listing_text(record: dict) -> str:
    description = record.get("description")
    description = description if isinstance(description, str) else ""
    extensions = record.get("frontmatter_extensions")
    when = extensions.get("when_to_use") if isinstance(extensions, dict) else None
    combined = description + ((" " + when) if isinstance(when, str) and when else "")
    return re.sub(r"\s+", " ", combined).strip()


def listing_from_records(records: list[dict]) -> tuple[list[dict], int, list[str]]:
    """Return visible entries, hidden-record count and names above the description cap."""
    entries, seen, skipped, over_cap = [], set(), 0, []
    for record in records:
        name = record.get("name")
        if not isinstance(name, str) or name in seen:
            continue
        if hidden(record):
            skipped += 1
            continue
        seen.add(name)
        text = listing_text(record)
        if len(text) > DESCRIPTION_CAP:
            over_cap.append(name)
        entries.append({"name": name, "description": text[:DESCRIPTION_CAP]})
    return entries, skipped, over_cap


def _edit_evidence(records: list[dict], entries: list[dict]) -> dict:
    """Bind edits only to a unique writable document represented in the listing."""
    grouped: dict[object, list[dict]] = {}
    for record in records:
        grouped.setdefault(record.get("name"), []).append(record)
    evidence = {}
    for entry in entries:
        matches = grouped.get(entry["name"], [])
        if len(matches) != 1:
            continue
        record = matches[0]
        metadata = record.get("portable_frontmatter") or {}
        path, digest = record.get("path"), record.get("content_hash")
        if (record.get("read_only") or not isinstance(path, str) or not path
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or metadata.get("description") != record.get("description")):
            continue
        evidence[entry["name"]] = {"path": path, "content_hash": digest}
    return evidence


def _listing_result(scope_id, records, entries, skipped, over_cap, include_edit_evidence):
    result = {"scope": scope_id, "entries": entries, "hidden": skipped, "over_cap": over_cap,
              "chars": sum(len(e["name"]) + len(e["description"]) + 4 for e in entries)}
    if include_edit_evidence:
        # The global index can hold a stale description despite a fresh hash.
        result["edit_evidence"] = _edit_evidence(records, entries)
    return result


def build_listing(scope_id: object, *, include_edit_evidence: bool = False) -> dict:
    if not isinstance(scope_id, str) or not scope_id or scope_id == "all":
        raise AiError("choose one agent scope to test", "ai-input")
    try:
        records = scopes.scan_scope(scope_id)
    except Exception as exc:  # noqa: BLE001 - surfaced as a clean input error
        raise AiError(f"cannot read scope {scope_id!r}: {exc}", "ai-input") from None
    entries, skipped, over_cap = listing_from_records(records)
    if not entries:
        raise AiError("this scope has no enabled, readable skills to test", "ai-input")
    if len(entries) > MAX_LISTED:
        raise AiError(f"this scope lists {len(entries)} skills; the trigger test supports "
                      f"at most {MAX_LISTED}", "ai-input")
    return _listing_result(scope_id, records, entries, skipped, over_cap, include_edit_evidence)


def render_listing(entries: list[dict], overrides: dict, order_seed: int) -> str:
    ordered = list(entries)
    # Reproduce listing permutations for a routing experiment, not a security decision.
    random.Random(order_seed).shuffle(ordered)  # nosec B311 - experimental order control (docs/39 section 5).
    lines = []
    for entry in ordered:
        description = overrides.get(entry["name"], entry["description"])
        lines.append(f"- {entry['name']}: {description[:DESCRIPTION_CAP]}")
    return "\n".join(lines)


def skill_record(scope_id, name) -> dict:
    """One skill record, or ``AiError``: an unknown scope or skill is user input."""
    try:
        validate_skill_name(name if isinstance(name, str) else "")
        return scopes.get_skill(scope_id, name)
    except Exception as exc:  # noqa: BLE001 - unknown scope or missing skill is user input
        raise AiError(f"cannot read {name!r} in {scope_id!r}: {exc}", "ai-input") from None


def egress(listing: dict, prompts: int, extra: list[str], run: AiRun) -> list[str]:
    where = run.destination()
    return [f"Names and descriptions of {len(listing['entries'])} skills in "
            f"{listing['scope']} go to {where}.",
            f"{prompts} test prompts go with them."] + extra
