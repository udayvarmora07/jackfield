"""Reading a saved trigger-test result as evidence: is it complete, is it comparable, did it regress.

This owns what a saved ``trigger-test`` result must look like (written by
``ai_skills.trigger_test``); the CLI only prints and sets exit codes.
"""
from __future__ import annotations

import hashlib
import json

from . import ai_listing, ai_routing
from .ai_errors import AiError
from .ai_parse import bounded_int
from .ai_limits import MAX_REPEATS, MAX_SEED

TRIGGER_ROUTER = "trigger-test-v1"
TRIGGER_EVIDENCE_VERSION = 1


def fingerprint(value) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def repeat_count(value) -> int:
    if value in (None, ""):
        return 1
    return bounded_int(value, 1, MAX_REPEATS, f"repeats must be 1 to {MAX_REPEATS}")


def trigger_seed(value) -> int:
    if value is None:
        return 0
    return bounded_int(value, 0, MAX_SEED, f"seed must be an integer from 0 to {MAX_SEED}")


def prompt_fingerprint(prompts: list) -> str:
    return fingerprint([[p["text"], p["expected"]] for p in prompts])


def trigger_provenance(listing: dict, prompts: list, endpoint: str, study_route) -> dict:
    result = {"version": TRIGGER_EVIDENCE_VERSION, "router": TRIGGER_ROUTER,
              "prompt_sha256": prompt_fingerprint(prompts),
              "listing_sha256": fingerprint(listing["entries"]),
              "endpoint_sha256": fingerprint(endpoint)}
    if study_route is not None:
        result["openrouter_route"] = study_route.provenance()
    return result


def _signature(result):
    provenance, run = result["provenance"], result["run"]
    return (result["scope"], result["seed"], result["repeats"], provenance["version"],
            provenance["router"], provenance["prompt_sha256"], provenance["endpoint_sha256"],
            run["provider"], run["model"])


def _listing_names(result):
    listing = result["listing_snapshot"]
    if not isinstance(listing, list) or not listing or len(listing) > ai_listing.MAX_LISTED:
        raise ValueError("invalid listing snapshot")
    names = set()
    for entry in listing:
        name, description = entry["name"], entry["description"]
        if not isinstance(name, str) or not isinstance(description, str) or name in names:
            raise ValueError("invalid listing entry")
        names.add(name)
    if fingerprint(listing) != result["provenance"]["listing_sha256"]:
        raise ValueError("listing fingerprint does not match evidence")
    return names


def _prompt_counts(row, names, repeats):
    expected, choices = row["expected"], row["choices"]
    if expected is not None and expected not in names:
        raise ValueError("expected skill absent from listing")
    if not isinstance(row["text"], str) or not row["text"]:
        raise ValueError("invalid prompt text")
    if not isinstance(choices, dict) or not choices:
        raise ValueError("missing choices")
    if type(row["answered"]) is not int or row["answered"] != repeats:
        raise ValueError("incomplete prompt")
    for choice, count in choices.items():
        if choice not in names | {ai_routing.NONE} or type(count) is not int or count < 1:
            raise ValueError("invalid choice count")
    if sum(choices.values()) != repeats:
        raise ValueError("inconsistent answer counts")
    return expected, choices.get(expected or ai_routing.NONE, 0)


def hit_counts(result):
    if result["kind"] != "trigger-test" or result.get("status") not in (None, "complete"):
        raise ValueError("not a completed trigger test")
    if result["run"]["estimate_only"] is not False or result.get("prompt_source") != "saved":
        raise ValueError("not a saved-prompt measurement")
    for field in ("invalid_answers", "missing_answers"):
        if type(result[field]) is not int or result[field] != 0:
            raise ValueError("incomplete routing evidence")
    repeats = repeat_count(result["repeats"])
    trigger_seed(result["seed"])
    names = _listing_names(result)
    rows = result["prompts"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= ai_routing.MAX_PROMPTS:
        raise ValueError("missing prompt observations")
    metrics = {}
    for row in rows:
        expected, hits = _prompt_counts(row, names, repeats)
        metric = metrics.setdefault(expected, {"hits": 0, "answers": 0})
        metric["hits"] += hits
        metric["answers"] += repeats
    prompt_hash = prompt_fingerprint(rows)
    if prompt_hash != result["provenance"]["prompt_sha256"]:
        raise ValueError("prompt fingerprint does not match evidence")
    return metrics


def validate_baseline(previous, current):
    try:
        if _signature(previous) != _signature(current):
            raise ValueError("prompts, scope, model, endpoint, seed or repeats differ")
        if previous["provenance"]["version"] != TRIGGER_EVIDENCE_VERSION \
                or previous["provenance"]["router"] != TRIGGER_ROUTER:
            raise ValueError("unsupported routing evidence version")
        return hit_counts(previous)
    except (KeyError, TypeError, ValueError, AiError) as exc:
        raise AiError(f"baseline is not comparable: {exc}", "ai-baseline-incomparable") from None


def compare(previous, result, run_id):
    if previous is None:
        return {"status": "missing", "baseline_run_id": None}
    try:
        before = validate_baseline(previous, result)
    except AiError as exc:
        return {"status": "incomparable", "baseline_run_id": run_id, "reason": str(exc)}
    if result["run"]["estimate_only"]:
        return {"status": "not-run", "baseline_run_id": run_id}
    after = hit_counts(result)
    metrics = [{"expected": name, "before": before[name], "after": counts,
                "regressed": counts["hits"] < before[name]["hits"]}
               for name, counts in sorted(after.items(), key=lambda item: item[0] or "~")]
    return {"status": "compared", "baseline_run_id": run_id, "metrics": metrics,
            "regressed": any(m["regressed"] for m in metrics),
            "listing_changed": previous["provenance"]["listing_sha256"] != result["provenance"]["listing_sha256"],
            "advisory": "An observed sample decrease; provider output varies. This is not a statistical significance test."}
