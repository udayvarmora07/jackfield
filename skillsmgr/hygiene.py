"""Deterministic, read-only evidence for a skill hygiene report.

The filesystem remains the source of truth.  This module deliberately owns the
report policy so the CLI, REST endpoint, and Quality view consume one bounded
shape instead of implementing duplicate/similarity rules independently.
"""

from __future__ import annotations

import hashlib
import os
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from . import authoring, discovery_diagnostics, document_cache, key_support, loader, lockfiles, paths, project_config, source_lock, validator
from .lockfiles import MAX_STRING, bounded_text as _bounded
from .tokens import DEFAULT_WINDOW, estimate, window_name
from .hygiene_base import MAX_BRIDGE_NAMES, MAX_GROUP_INSTANCES, MAX_LISTING_CANDIDATES, MAX_LISTING_OVER_CAP, RESOLVED_IDENTITIES, make_finding, current_home_prefix, record_identity, public_instance, record_sort_key, redacted_path
from .hygiene_base import THIN_DESCRIPTION_CHARS, json_default  # noqa: F401  re-exported for callers and tools
from .hygiene_claude import claude_skill_listing  # noqa: F401  public re-export
from .hygiene_claude import agents_bridge_section, claude_listing_section, note_listing_scope
from .hygiene_codex import codex_config_section, codex_listing_section
from .hygiene_opencode import autoinvoke_conflict_findings, opencode_size_findings
from .hygiene_plugins import MAX_SKILLS_DIR_PLUGINS, plugin_member_findings, skills_dir_plugins_section


MAX_PAIRS = 100_000
MAX_NEAR_RESULTS = 500
MAX_FINDINGS = 2_000


MAX_FEATURE_POSTING = 64
MAX_HEADING_CHARS = 16_384
MAX_SHARED_FEATURES = 20


_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
_CATEGORY_ORDER = (
    "missing-document",
    "unreadable-document",
    "document-conflict",
    "unaddressable",
    "validation",
    "broken-reference",
    "activation-description",
    "ignored-frontmatter",
    "context-over-limit",
    "opencode-output-truncation",
    "opencode-autoinvoke-conflict",
    "plugin-member-skill",
    "plugin-invocation-policy",
    "claude-grouped-personal-folders",
    "codex-project-skill-config",
    "claude-listing-budget",
    "codex-listing-budget",
    "codex-explicit-only-skill",
    "agents-bridge-gap",
    "same-name-identical",
    "divergent-name",
    "exact-document-duplicate",
    "exact-instruction-duplicate",
    "near-duplicate",
    "source-lock-drift",
    "source-lock-inaccessible",
    "source-lock-unbound",
    "source-lock-evidence",
    "lockfile-name-collision",
    "lockfile-source-path",
    "authoring-smell",
)
_CATEGORY_RANK = {value: index for index, value in enumerate(_CATEGORY_ORDER)}
_SEVERITY_RANK = {"error": 0, "warning": 1, "info": 2, "unavailable": 3}


class HygieneError(ValueError):
    """Raised when a hygiene report cannot be formed from its input."""


def normalize_instruction_body(body: str) -> str:
    """Normalize only line endings, horizontal tails, and outer blank lines."""
    if not isinstance(body, str):
        raise HygieneError("instruction body must be text")
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [line.rstrip(" \t") for line in lines]
    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + ("\n" if lines else "")


def _deduplicate_physical_instances(records: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for original in records:
        if not isinstance(original, dict):
            continue
        grouped[record_identity(original)].append(dict(original))
    result = []
    for physical in sorted(grouped):
        aliases = sorted(grouped[physical], key=record_sort_key)
        # Prefer the observation with the richest body/hash/validation data,
        # using scope/path only as deterministic tie breakers.
        chosen = max(
            aliases,
            key=lambda item: (
                int(bool(item.get("body"))),
                int(bool(item.get("content_hash"))),
                int(bool(item.get("metadata_hash"))),
                int(bool(item.get("description"))),
                tuple(reversed(record_sort_key(item))),
            ),
        )
        chosen["_aliases"] = [_alias_observation(alias) for alias in aliases]
        result.append(chosen)
    return sorted(result, key=record_sort_key)


def _alias_observation(alias: dict) -> dict:
    result = {key: _bounded(alias.get(key) or "") for key in ("scope", "scope_label", "consumer")}
    result["path"] = _bounded(alias.get("path", alias.get("physical_path")) or "")
    for key in ("disabled", "addressable", "malformed"):
        if key in alias:
            result[key] = bool(alias[key])
    if "instance_state" in alias:
        result["instance_state"] = _bounded(alias["instance_state"])
    return result


def _path(record: dict) -> Path | None:
    value = record.get("physical_path") or record.get("path")
    if not value:
        return None
    try:
        return Path(str(value)).expanduser()
    except (TypeError, ValueError):
        return None


def _read_observation(record: dict, degraded: list[dict], *, reuse: bool = True) -> None:
    """Fill missing live fields from one already-observed skill directory.

    ``reuse`` is forwarded to :func:`loader.load_skill`'s bounded derived-record
    reuse.  The caller measures it once for the whole batch, because a scan
    holding more documents than the cache can retain evicts every entry before
    the next pass reaches it -- see :func:`document_cache.document_reuse_worthwhile`.
    """
    path = _path(record)
    if path is None or ("body" in record and "content_hash" in record):
        return
    try:
        if not path.exists():
            degraded.append({
                "instance": _bounded(record_identity(record)),
                "section": "filesystem-observation",
                "reason": "observed skill path disappeared before hygiene analysis",
                "truncated": False,
            })
            record["document_missing"] = True
            record["_filesystem_unavailable"] = True
            return
    except OSError as exc:
        degraded.append({
            "instance": _bounded(record_identity(record)),
            "section": "filesystem-observation",
            "reason": _bounded(str(exc)),
        })
        record["_filesystem_unavailable"] = True
        return
    try:
        observed = loader.load_skill(path, include_husks=True, reuse=reuse)
    except Exception as exc:  # a single disappearing/readable entry is bounded
        degraded.append({
            "instance": _bounded(record_identity(record)),
            "section": "filesystem-observation",
            "reason": _bounded(str(exc)),
        })
        record.setdefault("malformed", True)
        record.setdefault("decode_error", _bounded(str(exc)))
        record["_filesystem_unavailable"] = True
        return
    for key in (
        "body", "description", "content_hash", "metadata_hash", "tokens",
        "tokens_method", "tokens_pct", "chars", "malformed", "document_missing",
        "document_conflict", "decode_error", "addressable", "disabled", "version",
        "portable_frontmatter", "frontmatter_extensions",
    ):
        if key in observed and key not in record:
            record[key] = observed[key]


def _document_fingerprints(prepared: list[dict], degraded: list[dict]) -> dict:
    """Expose hashes only for representable, resolved primary documents."""
    instances = []
    omitted = sum(item.get("omitted", 0) for item in degraded if item.get("section") == "physical-instances")
    for record in prepared:
        digest = record.get("content_hash")
        value = record.get("physical_path") or record.get("path")
        if not value and isinstance(record.get("provenance"), dict):
            value = record["provenance"].get("path")
        if (not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                or not value or any(record.get(key) for key in (
                    "link_escape", "document_missing", "document_conflict", "decode_error",
                    "encoding_error", "_filesystem_unavailable"))):
            omitted += 1
            continue
        try:
            identity = str(Path(str(value)).expanduser().resolve(strict=True))
            instance_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
            name = _bounded(record.get("name", ""), 128)
            scope = _bounded(record.get("scope", ""), 128)
            name.encode("utf-8")
            scope.encode("utf-8")
        except (OSError, RuntimeError, ValueError, TypeError, UnicodeError):
            omitted += 1
            continue
        instances.append({"id": instance_id, "content_hash": digest, "name": name, "scope": scope})
    instances.sort(key=lambda item: item["id"])
    return {
        "version": 1,
        "status": "partial" if degraded or omitted else "observed",
        "coverage": "Observed primary skill documents only; acquisition is not atomic or guaranteed complete.",
        "instances": instances,
        "omitted": omitted,
    }


def _issue_dict(issue: object) -> dict:
    if isinstance(issue, dict):
        return {
            "level": _bounded(issue.get("level", "warning"), 32),
            "key": _bounded(issue.get("key", ""), 128),
            "message": _bounded(issue.get("message", "")),
        }
    return {
        "level": _bounded(getattr(issue, "level", "warning"), 32),
        "key": _bounded(getattr(issue, "key", ""), 128),
        "message": _bounded(getattr(issue, "message", str(issue))),
    }


def _validate_record(record: dict, degraded: list[dict]) -> list[dict]:
    supplied = record.get("validation")
    if supplied is not None:
        raw = supplied.get("issues", []) if isinstance(supplied, dict) else getattr(supplied, "issues", [])
        return [_issue_dict(issue) for issue in raw]
    path = _path(record)
    if path is None or record.get("addressable") is False or record.get("document_missing") or record.get("link_escape"):
        return []
    try:
        result = validator.validate_skill(str(record.get("name", path.name)), path)
        return [_issue_dict(issue) for issue in result.issues]
    except Exception as exc:
        degraded.append({
            "instance": _bounded(record_identity(record)),
            "section": "validation",
            "reason": _bounded(str(exc)),
        })
        return []


def _prepare_records(records: list[dict], max_instances: int) -> tuple[list[dict], list[dict]]:
    if not isinstance(records, list):
        raise HygieneError("records must be a list")
    if isinstance(max_instances, bool) or not isinstance(max_instances, int) or max_instances < 1:
        raise HygieneError("max_instances must be a positive integer")
    degraded: list[dict] = []
    prepared = _deduplicate_physical_instances(records)
    if len(prepared) > max_instances:
        omitted = prepared[max_instances:]
        prepared = prepared[:max_instances]
        degraded.append({
            "section": "physical-instances",
            "reason": f"physical-instance limit reached at {max_instances}; omitted {len(omitted)} instances",
            "truncated": True,
            "omitted": len(omitted),
        })
    # Measured AFTER the truncation above: this is the number of documents
    # actually loaded, not ``len(records)``.  ``hygiene_report`` defaults
    # ``max_instances`` to 10,000 and the reuse cache holds 4,096, so a scan
    # above the bound would evict every entry before the next pass reached it
    # and pay the bookkeeping for zero reuse -- a regression strictly worse
    # than having no cache at all.  Measured at 5,000 documents through a
    # 1,000-entry bound the second pass re-derived 5,001.
    reuse = document_cache.document_reuse_worthwhile(len(prepared))
    for record in prepared:
        _read_observation(record, degraded, reuse=reuse)
        record["_issues"] = _validate_record(record, degraded)
        body = record.get("body")
        if not isinstance(body, str):
            record["body"] = ""
        record["_instruction_body"] = normalize_instruction_body(record["body"])
    return prepared, degraded


def _public_observation(record: dict) -> dict:
    result = public_instance(record)
    for key in ("chars", "lines"):
        if key in record:
            result[key] = int(record.get(key, 0) or 0)
    if "chars" not in result and isinstance(record.get("body"), str):
        result["chars"] = len(record["body"])
    return result


def _validation_findings(records: list[dict]) -> list[dict]:
    findings = []
    for record in records:
        issues = record.get("_issues", [])
        structural = []
        if record.get("document_missing"):
            findings.append(make_finding(
                "missing-document", "error", "observed",
                f"{record.get('name', '')} has no skill document",
                "The observed skill directory has neither SKILL.md nor SKILL.md.disabled.",
                [record], {"document_missing": True},
                "Inspect the exact physical directory and restore one primary document deliberately.",
            ))
        if record.get("decode_error"):
            findings.append(make_finding(
                "unreadable-document", "error", "observed",
                f"{record.get('name', '')} cannot be read as a clean document",
                "The primary document is unreadable, non-UTF-8, or otherwise carries a loader read error.",
                [record], {"message": _bounded(record["decode_error"])},
                "Inspect the exact physical document and re-save it as valid UTF-8 if appropriate.",
            ))
        if record.get("document_conflict"):
            findings.append(make_finding(
                "document-conflict", "error", "observed",
                f"{record.get('name', '')} has conflicting documents",
                "Both SKILL.md and SKILL.md.disabled are present, so the active document is ambiguous.",
                [record], {"document_conflict": True},
                "Inspect both documents and remove the ambiguity manually before toggling the skill.",
            ))
        if record.get("link_escape"):
            structural.append({"level": "error", "key": "path", "message": _bounded(record.get("decode_error", "skill path escapes its scope"))})
        if record.get("addressable") is False:
            findings.append(make_finding(
                "unaddressable", "warning", "observed",
                f"{record.get('name', '')} cannot be addressed by name",
                "The directory is readable but its name does not satisfy the manager's canonical skill-name rule.",
                [record], {"addressable": False},
                "Inspect the physical path and rename it deliberately if it should be managed here.",
            ))
        structural.extend(
            issue for issue in issues
            if issue.get("level") == "error"
            and issue.get("message") != _bounded(record.get("decode_error", ""))
        )
        if record.get("malformed") and not structural and not record.get("document_conflict"):
            structural.append({"level": "error", "key": "document", "message": "loader marked the document malformed"})
        if structural:
            findings.append(make_finding(
                "validation", "error", "observed",
                f"{record.get('name', '')} has validation errors",
                "The existing validator reported one or more error-level issues for this physical instance.",
                [record], {"issues": _unique_issues(structural)},
                "Open Validate for the exact instance and resolve the reported specification or filesystem issues deliberately.",
            ))
    return findings


def _parse_risk_findings(records: list[dict]) -> list[dict]:
    """Validator warnings for frontmatter an agent's parser silently drops."""
    findings = []
    for record in records:
        issues = [issue for issue in record.get("_issues", [])
                  if issue.get("message") in validator.SILENT_FAILURE_MESSAGES]
        if issues:
            findings.append(make_finding(
                "agent-parse-risk", "warning", "observed",
                f"{record.get('name', '')} may be skipped by an agent's frontmatter parser",
                "This tool reads the document, but a stricter agent parser drops frontmatter like this, "
                "so the skill can load with no name or description or not at all.",
                [record], {"issues": _unique_issues(issues)},
                "Fix the frontmatter as each message says, then validate the exact instance again.",
            ))
    return findings


def _unique_issues(issues: list[dict]) -> list[dict]:
    unique = {(item.get("level"), item.get("key"), item.get("message")): item for item in issues}
    return [unique[key] for key in sorted(unique)]


def _groups(records: list[dict], key_name: str) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        key = record.get(key_name)
        if key:
            groups[str(key)].append(record)
    return groups


def _duplicate_findings(records: list[dict]) -> list[dict]:
    findings = []
    by_name: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_name[str(record.get("name", ""))].append(record)
    for name in sorted(by_name, key=str.casefold):
        group = by_name[name]
        hashes = {record.get("content_hash") for record in group if record.get("content_hash")}
        for content_hash in sorted(hashes):
            identical = [item for item in group if item.get("content_hash") == content_hash]
            if len(identical) < 2:
                continue
            findings.append(make_finding(
                "same-name-identical", "info", "observed",
                f"{name} is identical across {len(identical)} physical copies",
                "Distinct physical instances with the same observed name have the same complete primary-document hash.",
                identical, {"content_hash": content_hash},
                "Inspect the exact copies and retain or converge them deliberately; no winner is selected.",
            ))
        if len(hashes) > 1:
            findings.append(make_finding(
                "divergent-name", "warning", "observed",
                f"{name} differs across {len(group)} physical copies",
                "The observed primary-document hashes are not equal; consumer precedence and effective load are not inferred.",
                group, {
                    "content_hashes": sorted(hashes),
                    "disabled_states": sorted({bool(item.get("disabled")) for item in group}),
                    "versions": sorted({_bounded(item.get("version", "")) for item in group}),
                    "descriptions": sorted({_bounded(item.get("description", "")) for item in group}),
                    "metadata_hashes": sorted({item.get("metadata_hash", "") for item in group}),
                    "tokens": sorted({int(item.get("tokens", 0) or 0) for item in group}),
                    "effective_load": "not inferred",
                },
                "Compare the exact copies in the web UI Skills table, or run "
                "`jackfield update preview NAME --scope SCOPE --from DIR` "
                "with one copy as the candidate. Review before applying or syncing.",
            ))
    by_hash = _groups(records, "content_hash")
    for content_hash in sorted(by_hash):
        group = by_hash[content_hash]
        names = {str(item.get("name", "")) for item in group}
        if len(group) > 1 and len(names) > 1:
            findings.append(make_finding(
                "exact-document-duplicate", "info", "observed",
                f"{len(group)} differently named copies share one document",
                "Distinct physical instances with different observed names have the same complete primary-document hash.",
                group, {"content_hash": content_hash, "names": sorted(names)},
                "Inspect every exact instance before deciding whether the names represent intentional aliases.",
            ))
    by_body: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        body = record.get("_instruction_body", "")
        if body:
            by_body[hashlib.sha256(body.encode("utf-8")).hexdigest()].append(record)
    for body_hash in sorted(by_body):
        group = by_body[body_hash]
        names = {str(item.get("name", "")) for item in group}
        documents = {item.get("content_hash") for item in group if item.get("content_hash")}
        if len(group) > 1 and len(names) > 1 and len(documents) > 1:
            findings.append(make_finding(
                "exact-instruction-duplicate", "info", "observed",
                f"{len(group)} differently named copies share one instruction body",
                "Non-empty instruction bodies match after only line-ending, trailing-space, and outer-blank-line normalization.",
                group, {"instruction_hash": body_hash, "names": sorted(names)},
                "Inspect the exact instances and compare their frontmatter before deliberately converging them.",
            ))
    return findings


def _normalized_tokens(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", text or "").casefold()
    return set(token for token in _TOKEN_RE.findall(normalized) if len(token) >= 2)


def _features(record: dict) -> dict[str, set[str]]:
    name = unicodedata.normalize("NFKC", str(record.get("name", ""))).casefold()
    name = name.replace("_", " ").replace(".", " ").replace("-", " ")
    joined = "".join(name.split())
    trigrams = {joined[index:index + 3] for index in range(max(0, len(joined) - 2))}
    description = str(record.get("description", ""))[:validator.MAX_DESCRIPTION]
    body = str(record.get("body", ""))[:MAX_HEADING_CHARS]
    headings = " ".join(_HEADING_RE.findall(body))
    return {
        "name": _normalized_tokens(name) | {f"#{item}" for item in trigrams},
        "description": _normalized_tokens(description),
        "heading": _normalized_tokens(headings),
    }


def _jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def _candidate_pairs(features: list[dict], max_pairs: int) -> tuple[list[tuple[int, int]], bool]:
    indexes = {"name": defaultdict(list), "description": defaultdict(list)}
    for index, feature in enumerate(features):
        for key in indexes:
            for value in sorted(feature[key]):
                indexes[key][value].append(index)
    candidates: set[tuple[int, int]] = set()
    truncated = False
    for key in ("name", "description"):
        for value in sorted(indexes[key]):
            posting = indexes[key][value]
            if len(posting) > MAX_FEATURE_POSTING:
                continue
            for left_offset, left in enumerate(posting):
                for right in posting[left_offset + 1:]:
                    pair = (left, right)
                    if pair in candidates:
                        continue
                    if len(candidates) >= max_pairs:
                        truncated = True
                        return sorted(candidates), truncated
                    candidates.add(pair)
    return sorted(candidates), truncated


def near_duplicate_candidates(
    records: list[dict], *, max_pairs: int = MAX_PAIRS, max_results: int = MAX_NEAR_RESULTS
) -> dict:
    """Return bounded, explainable near-duplicate candidates."""
    if isinstance(max_pairs, bool) or not isinstance(max_pairs, int) or max_pairs < 1:
        raise HygieneError("max_pairs must be a positive integer")
    if isinstance(max_results, bool) or not isinstance(max_results, int) or max_results < 1:
        raise HygieneError("max_results must be a positive integer")
    ordered = sorted((dict(record) for record in records if isinstance(record, dict)), key=record_sort_key)
    features = [_features(record) for record in ordered]
    pairs, candidate_truncated = _candidate_pairs(features, max_pairs)
    results = []
    for left_index, right_index in pairs:
        left = ordered[left_index]
        right = ordered[right_index]
        if str(left.get("name", "")) == str(right.get("name", "")):
            continue
        if left.get("content_hash") and left.get("content_hash") == right.get("content_hash"):
            continue
        left_body = left.get("_instruction_body") or normalize_instruction_body(str(left.get("body", "")))
        right_body = right.get("_instruction_body") or normalize_instruction_body(str(right.get("body", "")))
        if (
            not left_body
            or not right_body
            or left.get("decode_error")
            or right.get("decode_error")
            or left.get("document_missing")
            or right.get("document_missing")
            or left.get("_filesystem_unavailable")
            or right.get("_filesystem_unavailable")
        ):
            continue
        if left_body == right_body:
            continue
        left_features, right_features = features[left_index], features[right_index]
        shared_names = left_features["name"] & right_features["name"]
        shared_descriptions = left_features["description"] & right_features["description"]
        if not shared_names and len(shared_descriptions) < 2:
            continue
        name_score = _jaccard(left_features["name"], right_features["name"])
        description_score = _jaccard(left_features["description"], right_features["description"])
        heading_score = _jaccard(left_features["heading"], right_features["heading"])
        similarity = 0.50 * name_score + 0.35 * description_score + 0.15 * heading_score
        if similarity < 0.78 or (name_score < 0.50 and description_score < 0.80):
            continue
        results.append({
            "records": [left, right],
            "similarity": round(similarity, 4),
            "name_similarity": round(name_score, 4),
            "description_similarity": round(description_score, 4),
            "heading_similarity": round(heading_score, 4),
            "shared_name_features": sorted(shared_names)[:MAX_SHARED_FEATURES],
            "shared_description_tokens": sorted(shared_descriptions)[:MAX_SHARED_FEATURES],
            "reason": "shared normalized name features or description tokens exceed the documented heuristic threshold",
        })
    results.sort(key=lambda item: (-item["similarity"], record_identity(item["records"][0]), record_identity(item["records"][1])))
    result_truncated = len(results) > max_results
    return {
        "candidates": results[:max_results],
        "candidate_pairs_scored": len(pairs),
        "candidate_pairs_truncated": candidate_truncated,
        "results_truncated": result_truncated,
        "degraded": ([{"section": "near-duplicate", "reason": "candidate pair cap reached", "truncated": True}] if candidate_truncated else [])
        + ([{"section": "near-duplicate", "reason": "result cap reached", "truncated": True}] if result_truncated else []),
    }


# First match wins: (substrings that must all occur, kind).
_REFERENCE_KINDS = (
    (("body mentions", "does not exist"), "missing-layout"),
    (("on one machine",), "machine-local"),
    (("escapes the skill directory",), "out-of-root"),
    (("cannot be resolved",), "unresolvable"),
    (("does not exist",), "missing"),
)


def _reference_kind(message: str) -> str | None:
    text = message.lower()
    for needles, kind in _REFERENCE_KINDS:
        if all(needle in text for needle in needles):
            return kind
    return None


def _reference_findings(records: list[dict]) -> list[dict]:
    findings = []
    for record in records:
        issues = []
        seen = set()
        for issue in record.get("_issues", []):
            kind = _reference_kind(issue.get("message", ""))
            if kind is None:
                continue
            key = (kind, issue.get("level"), issue.get("key"), issue.get("message"))
            if key in seen:
                continue
            seen.add(key)
            issues.append({"kind": kind, **issue})
        if not issues:
            continue
        severity = "error" if any(item.get("level") == "error" for item in issues) else "warning"
        findings.append(make_finding(
            "broken-reference", severity, "observed",
            f"{record.get('name', '')} has broken references",
            "The existing validator reported missing, unresolvable, out-of-root, or missing-layout targets.",
            [record], {"issues": sorted(issues, key=lambda item: (item["kind"], item.get("message", "")))},
            "Open Validate for the exact addressable instance and inspect the referenced target deliberately.",
        ))
    return findings


def _description_findings(records: list[dict]) -> list[dict]:
    findings = []
    for record in records:
        description = record.get("description", "")
        if not isinstance(description, str):
            description = ""
        score = validator.description_score(description)
        messages = [
            issue for issue in record.get("_issues", [])
            if issue.get("key") == "description"
        ]
        short = bool(description.strip()) and len(description) < 20
        if description.strip() and score["has_use_context"] and not score["filler_hits"] and not short and not messages:
            continue
        if not description.strip() and not messages:
            messages = [{"level": "error", "key": "description", "message": "description is missing or empty"}]
        severity = "error" if any(item.get("level") == "error" for item in messages) else "warning"
        findings.append(make_finding(
            "activation-description", severity, "observed",
            f"{record.get('name', '')} has activation-description evidence",
            "The existing description guidance reports missing context, vague filler, invalid content, or a short description.",
            [record], {
                "has_use_context": bool(score["has_use_context"]),
                "filler_hits": sorted(score["filler_hits"]),
                "word_count": int(score["word_count"]),
                "validator_messages": messages,
            },
            "Open Validate for the exact instance and make the description concrete about what and when it helps.",
        ))
    return findings


#: Scopes whose reading consumer(s) have a documented frontmatter key list in
#: ``key_support``.  ``agents`` is the shared ``~/.agents/skills`` root read by
#: these six consumers per docs/34.
_KEY_SCOPE_CONSUMERS = {
    "claude-code": ("claude-code",),
    "codex": ("codex",),
    "gemini": ("gemini",),
    "opencode": ("opencode",),
    "agents": ("codex", "gemini", "opencode", "amp", "roo", "zed"),
}
#: Bounds the unavailable-signal scope list like every other report string.
_KEY_SCOPE_LIMIT = 20


def _frontmatter_keys(record: dict) -> set[str]:
    """Top-level frontmatter keys observed on one instance (bounded by input)."""
    keys: set[str] = set()
    for partition in ("portable_frontmatter", "frontmatter_extensions"):
        mapping = record.get(partition)
        if isinstance(mapping, dict):
            keys.update(str(key) for key in mapping)
    return keys


def _record_key_scopes(record: dict) -> tuple[set[str], set[str]]:
    """Consumers and unsupported scopes represented by one physical instance."""
    scopes = {str(record.get("scope") or "")}
    for alias in record.get("_aliases", []):
        if isinstance(alias, dict):
            scopes.add(str(alias.get("scope") or ""))
    consumers: set[str] = set()
    unsupported: set[str] = set()
    for scope in scopes:
        mapped = _KEY_SCOPE_CONSUMERS.get(scope)
        if mapped is None:
            if scope and scope != "all":
                unsupported.add(scope)
            continue
        consumers.update(mapped)
    return consumers, unsupported


def _key_finding(key: str, documenting: list[str], missing: list[str],
                 records: list[dict]) -> dict:
    """One bounded advisory finding for a behavioural key some consumer ignores."""
    documenting_labels = [key_support.label(consumer) for consumer in documenting]
    missing_labels = [key_support.label(consumer) for consumer in missing]
    sources = sorted(
        {url for consumer in missing if (url := key_support.source(consumer))}
    )
    title = f"`{key}` has no documented effect in " + ", ".join(missing_labels)
    explanation = (
        f"`{key}` has a documented behavioural effect in Claude Code, but the "
        "consumer(s) reading this instance do not document it. "
    )
    if documenting_labels:
        explanation += "Documented by: " + ", ".join(documenting_labels) + ". "
    explanation += (
        "This is not a rejection claim: only the claude.ai upload and Skills API "
        "surfaces are documented to reject unknown keys."
    )
    evidence = {
        "key": key,
        "documented_by": documenting_labels,
        "not_documented_by": missing_labels,
        "sources": sources,
    }
    if key == "disable-model-invocation" and "codex" in missing:
        evidence["codex_implicit_invocation"] = (
            "agents/openai.yaml -> policy.allow_implicit_invocation"
        )
        explanation += (
            " Codex sets implicit invocation in agents/openai.yaml "
            "(policy.allow_implicit_invocation)."
        )
    if sources:
        explanation += " Source: " + ", ".join(sources) + "."
    return make_finding(
        "ignored-frontmatter", "info", "documented", title, explanation, records,
        evidence,
        "Review whether this key is needed; it only has effect where documented.",
    )


def _bounded_scope_names(unsupported: set[str]) -> list[str]:
    """Sorted, length-bounded scope names for the unavailable signal."""
    return sorted(_bounded(name, 128) for name in unsupported)


def _key_unavailable_signal(unsupported: set[str]) -> dict:
    """One bounded signal naming scopes with no documented key list."""
    names = _bounded_scope_names(unsupported)
    signal = {
        "signal": "frontmatter-key-support",
        "explanation": "no documented frontmatter key list is recorded for scope(s): "
        + ", ".join(names[:_KEY_SCOPE_LIMIT]),
    }
    if len(names) > _KEY_SCOPE_LIMIT:
        signal["scopes_total"] = len(names)
        signal["scopes_truncated"] = True
    return signal


def _extend_key_support(findings: list[dict], unavailable: list[dict],
                        records: list[dict]) -> None:
    """Append ignored-frontmatter findings and the unavailable scope signal."""
    key_findings, key_unsupported = _key_support_findings(records)
    findings.extend(key_findings)
    if key_unsupported:
        unavailable.append(_key_unavailable_signal(key_unsupported))


def _key_support_findings(records: list[dict]) -> tuple[list[dict], set[str]]:
    """Report behavioural keys the reading consumer(s) do not document.

    A key is only reported when it appears in an instance's top-level
    frontmatter, has a documented behavioural effect in Claude Code, and at
    least one consumer reading that scope does not document it.  Unknown keys
    with no documented effect anywhere are not reported: there is no effect to
    lose.
    """
    grouped: dict[str, dict] = {}
    unsupported: set[str] = set()
    behavioural = set(key_support.BEHAVIOURAL_KEYS)
    for record in records:
        consumers, record_unsupported = _record_key_scopes(record)
        unsupported.update(record_unsupported)
        if not consumers:
            continue
        for key in sorted(_frontmatter_keys(record) & behavioural):
            entry = grouped.setdefault(key, {"records": [], "consumers": set()})
            entry["records"].append(record)
            entry["consumers"].update(consumers)
    findings = []
    for key in sorted(grouped):
        entry = grouped[key]
        documenting = sorted(
            consumer for consumer in entry["consumers"]
            if key_support.documents(consumer, key)
        )
        missing = sorted(
            consumer for consumer in entry["consumers"]
            if not key_support.documents(consumer, key)
        )
        if not missing:
            continue
        findings.append(_key_finding(key, documenting, missing, entry["records"]))
    return findings, unsupported


def _context_findings(records: list[dict]) -> tuple[list[dict], list[dict]]:
    findings = []
    largest = []
    for record in records:
        body = record.get("body", "") if isinstance(record.get("body", ""), str) else ""
        body_estimate = estimate(body)
        body_tokens = int(record.get("body_tokens", body_estimate["tokens"]) or 0)
        body_lines = len(body.splitlines())
        over_tokens = body_tokens > validator.MAX_BODY_TOKENS
        over_lines = body_lines > validator.MAX_BODY_LINES
        validator_issues = [
            issue for issue in record.get("_issues", [])
            if issue.get("key") == "body" and (
                "tokens" in issue.get("message", "") or "lines" in issue.get("message", "")
            )
        ]
        if over_tokens or over_lines or validator_issues:
            findings.append(make_finding(
                "context-over-limit", "warning", "observed",
                f"{record.get('name', '')} exceeds a documented body limit",
                "The validator's existing progressive-disclosure thresholds identify unusually large body context.",
                [record], {
                    "body_tokens": body_tokens,
                    "body_lines": body_lines,
                    "max_body_tokens": validator.MAX_BODY_TOKENS,
                    "max_body_lines": validator.MAX_BODY_LINES,
                    "validator_messages": validator_issues,
                },
                "Open Validate and consider moving reference material into bounded progressive-disclosure files.",
            ))
        item = _public_observation(record)
        item["body_tokens"] = body_tokens
        item["body_lines"] = body_lines
        largest.append(item)
    largest.sort(key=lambda item: (-int(item.get("tokens", 0)), str(item.get("name", "")).casefold(), str(item.get("physical_path", item.get("path", "")))))
    return findings, largest[:20]


def _source_lock_status(record: dict, path: str, degraded: list[dict]) -> dict:
    """Read one instance's source-lock state, degrading instead of raising."""
    try:
        return source_lock.source_lock_status(path)
    except Exception as exc:
        degraded.append({"instance": _bounded(record_identity(record)), "section": "source-lock", "reason": _bounded(str(exc))})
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
            [record], {"state": state, "error": _bounded(status.get("error", "source evidence unavailable"))},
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


def _source_lock_findings(records: list[dict], unavailable: list[dict], degraded: list[dict]) -> list[dict]:
    findings = []
    for record in records:
        path = _path(record)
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
        key: _bounded(source[key])
        for key in ("kind", "value", "revision", "digest")
        if source.get(key) is not None
    }


def _unavailable_signals() -> list[dict]:
    return [
        {"signal": "invocation-usage", "explanation": "Invocation count and last-used time are not recorded by the manager."},
        {"signal": "unused-by-usage", "explanation": "Unused or stale-by-usage status cannot be inferred without invocation evidence."},
        {"signal": "remote-freshness", "explanation": "Remote freshness and available-update evidence are not part of this read-only scan."},
        {"signal": "publisher-trust", "explanation": "Publisher identity, signatures, and trust are not established by this report."},
        {"signal": "semantic-usefulness", "explanation": "Semantic correctness and usefulness are not observable from these filesystem records."},
        {"signal": "effective-load", "explanation": "Precedence-resolved effective load for arbitrary consumers is not inferred."},
        {"signal": "external-readiness", "explanation": "External binaries, credentials, MCPs, and runtime readiness are not checked."},
    ]


def _finding_sort_key(finding: dict) -> tuple[int, int, str, str]:
    return (
        _SEVERITY_RANK.get(finding.get("severity"), 99),
        _CATEGORY_RANK.get(finding.get("category"), 99),
        str(finding.get("title", "")).casefold(),
        str(finding.get("id", "")),
    )


def _summary(findings: list[dict], observed_records: int, physical_count: int, logical_count: int) -> dict:
    counts = defaultdict(int)
    categories = defaultdict(int)
    for finding in findings:
        counts[finding.get("severity", "info")] += 1
        categories[finding.get("category", "unknown")] += 1
    return {
        "observed_records": observed_records,
        "physical_instances": physical_count,
        "logical_names": logical_count,
        "errors": counts["error"],
        "warnings": counts["warning"],
        "informational": counts["info"],
        "unavailable": counts["unavailable"],
        "finding_count": len(findings),
        "findings_returned": min(len(findings), MAX_FINDINGS),
        "findings_truncated": len(findings) > MAX_FINDINGS,
        "partial": False,
        "category_counts": dict(sorted(categories.items())),
    }


def _lockfile_section(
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
        reason = _bounded(str(exc))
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


def _lockfile_path_findings(section):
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


def _report_extras(project_root, home, xdg_state_home) -> dict:
    """Pass optional context through to the report only when supplied."""
    extras = {}
    for key, value in (
        ("project_root", project_root),
        ("home", home),
        ("xdg_state_home", xdg_state_home),
    ):
        if value is not None:
            extras[key] = value
    return extras


def _codex_project_section(scope, project_root, unavailable):
    if scope not in ('all', 'codex', 'agents', 'project-agents'):
        return {'state': 'unavailable', 'reason': 'Codex roots are outside this report scope.'}, []
    section = project_config.observe_project_skill_config(project_root)
    section.update(runtime_state='unknown', source='project/.codex/config.toml')
    if section['state'] == 'unavailable':
        unavailable.append({'signal': 'codex-project-config', 'explanation': section['reason']})
    if project_root is not None and (section['state'] == 'unavailable' or section['schema_unknown'] or section['omitted']):
        unavailable.append({'signal': 'codex-project-config-partial', 'explanation': 'Project declaration evidence is incomplete; document coverage is separate.'})
    if section['state'] != 'observed' or not (section['rules'] or section['include_instructions'] is False):
        return section, []
    finding = make_finding(
        'codex-project-skill-config', 'info', 'partial',
        'Codex project skill declarations need session verification',
        'Skill settings were observed in the supplied project config. Issue #24237 reports '
        'project rules failing to filter user skills and include_instructions=false suppressing '
        'the whole skill-instruction block. This is a reported compatibility limit, not a '
        'verdict about your installed version, trusted project settings or active session.',
        [], {**section, 'issue': 'https://github.com/openai/codex/issues/24237'},
        'Check the trusted configuration and skill listing in the actual Codex session. '
        'This report does not apply project declarations to the listing estimate or native switches.',
    )
    return section, [finding]


def _grouped_personal_section(scope, home, unavailable):
    if scope not in ('all', 'claude-code'):
        return {'state': 'unavailable', 'reason': 'Claude personal roots are outside this report scope.'}, []
    section = discovery_diagnostics.observe_grouped_personal_skills(home)
    if section['partial']:
        unavailable.append({'signal': 'claude-grouped-personal-folders', 'explanation': 'Group inspection was incomplete or unsafe; these folders are outside the flat document inventory.'})
    if not section['groups']:
        return section, []
    finding = make_finding(
        'claude-grouped-personal-folders', 'info', 'partial',
        'Grouped personal skill folders need discovery review',
        'Nested primary-document folders were observed below personal group directories '
        'without their own primary document. They are outside this tool\'s flat personal '
        'inventory. Claude Code documents nested project .claude/skills discovery; that '
        'does not establish recursive discovery within a personal skills directory.',
        [], {**section, 'documentation': 'https://code.claude.com/docs/en/skills#load-skills-in-monorepos-and-subdirectories'},
        'Review the observed group names and check discovery in your Claude Code version. '
        'No move, enable action or native loading verdict is proposed.',
    )
    return section, [finding]


def hygiene_report(
    records: list[dict],
    *,
    scope: str,
    max_instances: int = 10_000,
    project_root=None,
    home=None,
    xdg_state_home=None,
    window: str = DEFAULT_WINDOW,
) -> dict:
    """Build a stable JSON-safe read-only hygiene report."""
    token = RESOLVED_IDENTITIES.set({})
    try:
        return _hygiene_report(
            records,
            scope=scope,
            max_instances=max_instances,
            window=window_name(window),
            **_report_extras(project_root, home, xdg_state_home),
        )
    finally:
        RESOLVED_IDENTITIES.reset(token)


def _hygiene_report(
    records: list[dict],
    *,
    scope: str,
    max_instances: int,
    window: str,
    project_root=None,
    home=None,
    xdg_state_home=None,
) -> dict:
    prepared, degraded = _prepare_records(records, max_instances)
    unavailable = _unavailable_signals()
    findings = _validation_findings(prepared)
    findings.extend(authoring.authoring_hint_findings(prepared))
    findings.extend(_parse_risk_findings(prepared))
    findings.extend(_duplicate_findings(prepared))
    near = near_duplicate_candidates(prepared)
    for item in near["candidates"]:
        pair = item["records"]
        findings.append(make_finding(
            "near-duplicate", "info", "heuristic",
            f"{pair[0].get('name', '')} and {pair[1].get('name', '')} may overlap",
            "Differently named readable instances passed the bounded local text-feature heuristic; this is not a confirmed duplicate.",
            pair, {
                "similarity": item["similarity"],
                "name_similarity": item["name_similarity"],
                "description_similarity": item["description_similarity"],
                "heading_similarity": item["heading_similarity"],
                "shared_name_features": item["shared_name_features"],
                "shared_description_tokens": item["shared_description_tokens"],
                "reason": item["reason"],
            },
            "Inspect both exact instances; similarity is advisory and no cleanup action is proposed.",
        ))
    degraded.extend(near.get("degraded", []))
    findings.extend(_reference_findings(prepared))
    findings.extend(_description_findings(prepared))
    _extend_key_support(findings, unavailable, prepared)
    context_findings, largest = _context_findings(prepared)
    findings.extend(context_findings)
    findings.extend(_source_lock_findings(prepared, unavailable, degraded))
    lockfile_section = _lockfile_section(
        degraded,
        project_root=project_root,
        home=home,
        xdg_state_home=xdg_state_home,
    )
    findings.extend(_lockfile_path_findings(lockfile_section))
    claude_listing, listing_findings = claude_listing_section(
        prepared,
        home=home,
        project_root=project_root,
        window=window,
        degraded=degraded,
    )
    findings.extend(listing_findings)
    note_listing_scope(unavailable, claude_listing)
    agents_bridge, bridge_findings = agents_bridge_section(
        prepared, scope=scope, home=home, degraded=degraded
    )
    findings.extend(bridge_findings)
    codex_config, codex_findings = codex_config_section(scope, home)
    findings.extend(codex_findings)
    codex_listing, codex_listing_findings = codex_listing_section(prepared, home=home, window=window)
    findings.extend(codex_listing_findings)
    findings.extend(opencode_size_findings(prepared))
    findings.extend(autoinvoke_conflict_findings(prepared))
    findings.extend(plugin_member_findings(prepared, home))
    skills_dir_plugins = skills_dir_plugins_section(scope, home, degraded)
    codex_project, project_findings = _codex_project_section(scope, project_root, unavailable)
    findings.extend(project_findings)
    grouped_personal, grouped_findings = _grouped_personal_section(scope, home, unavailable)
    findings.extend(grouped_findings)
    findings.sort(key=_finding_sort_key)
    full_summary = _summary(findings, len(records), len(prepared), len({str(r.get("name", "")) for r in prepared}))
    full_summary["unavailable"] += len(unavailable)
    full_summary["partial"] = bool(degraded)
    category_counts = full_summary.pop("category_counts")
    result = {
        "version": 1,
        "scope": _bounded(scope, 128),
        "policy": "read-only evidence; no combined score or automatic cleanup",
        "summary": full_summary,
        "document_fingerprints": _document_fingerprints(prepared, degraded),
        "category_counts": category_counts,
        "findings": findings[:MAX_FINDINGS],
        "largest_instances": largest,
        "lockfiles": lockfile_section,
        "claude_listing": claude_listing,
        "agents_bridge": agents_bridge,
        "codex_config": codex_config,
        "codex_listing": codex_listing,
        "skills_dir_plugins": skills_dir_plugins,
        "codex_project_config": codex_project,
        "claude_grouped_folders": grouped_personal,
        "unavailable_signals": sorted(unavailable, key=lambda item: (str(item.get("signal", "")), str(item.get("name", "")))),
        "degraded": sorted(degraded, key=lambda item: (str(item.get("section", "")), str(item.get("instance", "")), str(item.get("reason", "")))),
        "limits": {
            "max_instances": max_instances,
            "max_candidate_pairs": MAX_PAIRS,
            "max_near_duplicate_findings": MAX_NEAR_RESULTS,
            "max_findings": MAX_FINDINGS,
            "max_group_instances": MAX_GROUP_INSTANCES,
            "max_feature_posting": MAX_FEATURE_POSTING,
            "max_description_characters": validator.MAX_DESCRIPTION,
            "max_heading_characters": MAX_HEADING_CHARS,
            "max_shared_features": MAX_SHARED_FEATURES,
            "max_string": MAX_STRING,
            "max_listing_candidates": MAX_LISTING_CANDIDATES,
            "max_listing_over_cap": MAX_LISTING_OVER_CAP,
            "max_bridge_names": MAX_BRIDGE_NAMES,
            "max_skills_dir_plugins": MAX_SKILLS_DIR_PLUGINS,
        },
    }
    return result


__all__ = [
    "HygieneError",
    "normalize_instruction_body",
    "near_duplicate_candidates",
    "hygiene_report",
]
