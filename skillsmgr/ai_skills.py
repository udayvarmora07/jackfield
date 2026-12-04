"""AI features over a user's skill library (docs/39).

Feature A1 — **trigger test**: rebuild the skill listing one agent sees (names
plus capped descriptions, the whole library as distractors) and ask a model,
playing that agent, which skill it would load for each test prompt.  The
report shows which skills never win their own prompts, which skills steal
others' prompts, and which near-miss prompts trigger something anyway.

Feature A2 — **verified description rewrite**: propose new descriptions for
one skill from its failures, then re-run the trigger test with each candidate
substituted.  A candidate is recommended only when it beats the current
description on prompts it was *not* written from (a held-out half), so a
rewrite that merely memorised its training prompts is never offered.

Both features are read-only.  Applying a rewrite goes through the existing
reviewed edit path (snapshot + Undo); nothing here writes a skill.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import scopes
from .ai import AiRun, untrusted_block
from .ai_errors import AiError
from .ai_listing import build_listing, egress
from .ai_parse import bounded_int, estimate_flag, items
from .ai_routing import (MAX_PROMPTS, NONE, clean_text, generate_prompts,
                         normalize_prompts, route, summarize)
from .ai_runs import KEEP_RUNS, list_runs, read_ai_json, read_run, save_run
from .atomic_io import atomic_write_text, mutation_lock
from .names import validate_skill_name
from .path_safety import mkdir_private

MAX_REPEATS = 5
MAX_BODY_CHARS = 4_000
MAX_CANDIDATES = 3
MAX_DESCRIPTION = 1024
TRIGGER_ROUTER = "trigger-test-v1"
TRIGGER_EVIDENCE_VERSION = 1


def _repeats(value) -> int:
    if value in (None, ""):
        return 1
    return bounded_int(value, 1, MAX_REPEATS, f"repeats must be 1 to {MAX_REPEATS}")


def _fingerprint(value) -> str:
    """Hash ordered JSON data independently of dictionary insertion order."""
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _trigger_seed(value) -> int:
    if value is None:
        return 0
    return bounded_int(value, 0, 4_294_967_295, "seed must be an integer from 0 to 4294967295")


def _trigger_provenance(listing: dict, prompts: list, run: AiRun) -> dict:
    return {"version": TRIGGER_EVIDENCE_VERSION, "router": TRIGGER_ROUTER,
            "prompt_sha256": _fingerprint([[p["text"], p["expected"]] for p in prompts]),
            "listing_sha256": _fingerprint(listing["entries"]),
            "endpoint_sha256": _fingerprint(run.config["base_url"])}


def _compare_saved_result(payload: dict, source: str) -> bool:
    return source == "saved" and bool(payload.get("compare_previous", True))


def _trigger_routes(run, listing, prompts, repeats, seed):
    return [route(run, listing, prompts, {}, seed + offset) for offset in range(repeats)]


def trigger_test(data_dir: Path, payload: dict, *, preflight=None) -> dict:
    """Run one input/configuration snapshot; saved-prompt preflight sends nothing."""
    payload = payload if isinstance(payload, dict) else {}
    listing = build_listing(payload.get("scope"))
    listing["entries"] = sorted(listing["entries"], key=lambda entry: entry["name"])
    names = {e["name"] for e in listing["entries"]}
    estimate = estimate_flag(payload)
    run = AiRun(data_dir, "trigger-test", estimate_only=estimate)
    repeats = _repeats(payload.get("repeats"))
    seed = _trigger_seed(payload.get("seed"))
    raw, source = _trigger_prompts(data_dir, run, listing, payload)
    prompts = normalize_prompts(raw, names)
    result = {
        "kind": "trigger-test", "scope": listing["scope"],
        "listed": len(listing["entries"]), "hidden": listing["hidden"],
        "over_cap": listing["over_cap"], "repeats": repeats,
        "seed": seed, "listing_snapshot": listing["entries"],
        "provenance": _trigger_provenance(listing, prompts, run),
        "generated_prompts": source == "generated", "prompt_source": source,
        "egress": egress(listing, len(prompts), [], run),
        "run": run.label(),
    }
    if preflight is not None:
        preflight(result)
        run.check_day_budget(lambda: _trigger_routes(run, listing, prompts, repeats, seed))
    passes = _trigger_routes(run, listing, prompts, repeats, seed)
    result["run"] = run.label()
    if estimate:
        result["prompt_count"] = len(prompts)
        return result
    return _finish_trigger_run(data_dir, payload, result, listing, prompts, passes, source)


def _finish_trigger_run(data_dir, payload, result, listing, prompts, passes, source):
    result.update(summarize(listing, prompts, passes))
    if _compare_saved_result(payload, source):
        result["compared_with"], result["changes"] = _compare_with_previous(data_dir, result)
    result["run_id"] = save_run(data_dir, result)
    return result


def _trigger_prompts(data_dir: Path, run: AiRun, listing: dict, payload: dict) -> tuple[list, str]:
    """Prompts for one trigger test: given, saved regression set, or generated."""
    if payload.get("saved"):
        return _saved_trigger_prompts(data_dir, listing, payload.get("strict_saved")), "saved"
    if payload.get("prompts"):
        return payload["prompts"], "given"
    targets = payload.get("generate_for") or []
    if not isinstance(targets, list) or not all(isinstance(t, str) for t in targets):
        raise AiError("generate_for must be a list of skill names", "ai-input")
    if not targets:
        raise AiError("give test prompts, or choose skills to generate prompts for", "ai-input")
    return generate_prompts(run, listing, targets, per_skill=payload.get("per_skill") or 3,
                            near_misses=payload.get("near_misses") or 0), "generated"


def _saved_trigger_prompts(data_dir: Path, listing: dict, strict: bool) -> list:
    names = {e["name"] for e in listing["entries"]}
    saved = read_prompt_set(data_dir, listing["scope"])["prompts"]
    if not strict:
        saved = [p for p in saved if p["expected"] is None or p["expected"] in names]
    if not saved:
        raise AiError("no saved regression prompts for this agent yet", "ai-input")
    return saved


# -- regression prompt sets (A7) ---------------------------------------------

MAX_SAVED_PER_SKILL = 20
MAX_SAVED = 500


def _prompt_set_path(data_dir: Path, scope_id: str) -> Path:
    if not isinstance(scope_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9:._-]{0,127}", scope_id):
        raise AiError("invalid scope id", "ai-input")
    return Path(data_dir) / "ai" / "prompt-sets" / f"{scope_id.replace(':', '_')}.json"


def read_prompt_set(data_dir: Path, scope_id: str) -> dict:
    """The saved regression prompts for one scope (empty when none)."""
    path = _prompt_set_path(data_dir, scope_id)
    try:
        data = read_ai_json(path)
    except FileNotFoundError:
        return {"scope": scope_id, "prompts": []}
    except (OSError, ValueError, RecursionError):
        raise AiError("the saved prompt set cannot be read; delete it and save again", "ai-input") from None
    return _decoded_prompt_set(data, scope_id)


def _decoded_prompt_set(data, scope_id: str) -> dict:
    if not isinstance(data, dict) or not isinstance(data.get("prompts"), list):
        raise AiError("the saved prompt set must contain a prompts list", "ai-input")
    prompts = data["prompts"]
    if len(prompts) > MAX_SAVED or any(not isinstance(p, dict) or not isinstance(p.get("text"), str)
                                     or not (p.get("expected") is None or isinstance(p.get("expected"), str))
                                     for p in prompts):
        raise AiError("the saved prompt set contains invalid prompts", "ai-input")
    return {"scope": scope_id, "prompts": [{"text": p["text"], "expected": p.get("expected")} for p in prompts]}


def _merge_prompts(current: list, incoming: list, limit: int) -> list:
    seen = {(p["text"], p["expected"]) for p in current}
    per_skill: dict = {}
    for p in current:
        per_skill[p["expected"]] = per_skill.get(p["expected"], 0) + 1
    for item in incoming[:limit]:
        if not isinstance(item, dict):
            continue
        text = clean_text(item.get("text"), "a prompt")
        expected = item.get("expected") if isinstance(item.get("expected"), str) else None
        if expected is not None:
            validate_skill_name(expected)
        if (text, expected) in seen or per_skill.get(expected, 0) >= MAX_SAVED_PER_SKILL:
            continue
        seen.add((text, expected))
        per_skill[expected] = per_skill.get(expected, 0) + 1
        current.append({"text": text, "expected": expected})
    return current[:MAX_SAVED]


def save_prompt_set(data_dir: Path, payload: dict) -> dict:
    """Merge prompts or replace a scope's regression set with an optional precondition."""
    payload = payload if isinstance(payload, dict) else {}
    scope_id = payload.get("scope")
    path = _prompt_set_path(data_dir, scope_id)
    incoming = payload.get("prompts")
    if not isinstance(incoming, list):
        raise AiError("prompts must be a list", "ai-input")
    with mutation_lock(path):
        current = read_prompt_set(data_dir, scope_id)["prompts"]
        if "expected_prompts" in payload and payload["expected_prompts"] != current:
            raise AiError("the saved prompts changed; reload and try again", "ai-conflict", 409)
        replacing = bool(payload.get("replace"))
        current = _merge_prompts([] if replacing else current, incoming,
                                 MAX_SAVED if replacing else MAX_PROMPTS)
        mkdir_private(path.parent)
        atomic_write_text(path, json.dumps({"scope": scope_id, "prompts": current}, indent=1))
    return {"scope": scope_id, "prompts": current}


def _is_saved_run(result: dict) -> bool:
    return result.get("status") != "disconnected" and result.get("prompt_source") == "saved"


def _compare_with_previous(data_dir: Path, result: dict) -> tuple[str | None, list[dict]]:
    """Per-skill hit-rate change against the last saved-prompt run for this scope."""
    for row in list_runs(data_dir, limit=KEEP_RUNS):
        if row.get("kind") != "trigger-test" or row.get("scope") != result["scope"]:
            continue
        previous = read_run(data_dir, row["run_id"])
        if not _is_saved_run(previous):
            continue
        before = {s["name"]: s["hit_rate"] for s in previous.get("skills", [])}
        changes = []
        for skill in result["skills"]:
            old, new = before.get(skill["name"]), skill["hit_rate"]
            if old is not None and new is not None and old != new:
                changes.append({"name": skill["name"], "before": old, "after": new,
                                "regressed": new < old})
        return row["run_id"], sorted(changes, key=lambda c: (not c["regressed"], c["name"]))
    return None, []


# -- verified description rewrite -------------------------------------------

_REWRITE_SYSTEM = (
    "You improve the description of an AI coding-agent skill. The description is the "
    "only thing the agent reads when deciding whether to load the skill, so it must say "
    "what the skill does and when to use it, using words developers actually type, and "
    "say when NOT to use it if it is being confused with a neighbour. Never invent "
    "capabilities the skill body does not support. Return only JSON."
)


def _split(prompts: list[dict]) -> None:
    """Alternate train / held-out within each expected group, deterministically."""
    counters: dict = {}
    for prompt in prompts:
        key = prompt["expected"]
        n = counters.get(key, 0)
        counters[key] = n + 1
        prompt["split"] = prompt.get("split") or ("train" if n % 2 == 0 else "holdout")


def _score(summary: dict, split: str | None = None) -> dict:
    rows = [r for r in summary["prompts"] if split is None or r.get("split") == split]
    pos = [r for r in rows if r.get("_positive")]
    neg = [r for r in rows if not r.get("_positive")]
    def rate(rs, good):
        answered = sum(r["answered"] for r in rs)
        return sum(good(r) for r in rs) / answered if answered else None
    recall = rate(pos, lambda r: r["choices"].get(r["_focus"], 0))
    avoid = rate(neg, lambda r: r["answered"] - r["choices"].get(r["_focus"], 0))
    parts = [v for v in (recall, avoid) if v is not None]
    return {"recall": recall, "near_miss_avoided": avoid,
            "score": sum(parts) / len(parts) if parts else None}


def _mark(summary: dict, focus: str) -> dict:
    for row in summary["prompts"]:
        row["_focus"] = focus
        row["_positive"] = row["expected"] == focus
    return summary


def _strip_marks(summary: dict) -> dict:
    for row in summary["prompts"]:
        row.pop("_focus", None)
        row.pop("_positive", None)
    return summary


def _rewrite_request(listing: dict, name: str, body: str, baseline: dict, count: int) -> str:
    by_name = {e["name"]: e["description"] for e in listing["entries"]}
    train = [r for r in baseline["prompts"] if r.get("split") == "train"]
    own = [r for r in train if r["expected"] == name]
    misses = [r["text"] for r in own if (r["hit_rate"] or 0) < 1]
    hits = [r["text"] for r in own if (r["hit_rate"] or 0) >= 1]
    stolen = [r["text"] for r in train if r["expected"] != name and r["choices"].get(name)]
    rivals = sorted({k for r in train for k in r["choices"] if k not in (name, NONE)})[:8]
    rival_text = "\n".join(f"- {k}: {by_name.get(k, '')}" for k in rivals)
    section = lambda title, label, lines: (  # noqa: E731 - local formatting helper
        f"\n\n{title}:\n" + untrusted_block(label, "\n".join(lines) or "(none)"))
    return (f"Skill name: {name}\nCurrent description:\n"
            + untrusted_block("current-description", by_name.get(name, ""))
            + "\n\nSkill body (first part):\n" + untrusted_block("skill-body", body[:MAX_BODY_CHARS])
            + section("Requests that SHOULD load it but did not", "missed", misses)
            + section("Requests that already load it", "hit", hits)
            + section("Requests that should NOT load it but did", "false-triggers", stolen)
            + section("Neighbouring skills it competes with", "rivals", [rival_text] if rival_text else [])
            + f"\n\nWrite {count} alternative descriptions, each at most {MAX_DESCRIPTION} "
              "characters, one paragraph, no markdown. Generalise from the requests rather "
              "than copying them. Answer as JSON: "
              '{"candidates":[{"description":"...","rationale":"<one sentence>"}]}')


def _parse_candidates(answer, current: str, count: int) -> list[dict]:
    out = []
    for item in items(answer, "candidates"):
        if not isinstance(item.get("description"), str):
            continue
        text = re.sub(r"\s+", " ", item["description"]).strip()
        if 20 <= len(text) <= MAX_DESCRIPTION and text != current:
            out.append({"description": text, "rationale": str(item.get("rationale") or "")[:300]})
    if not out:
        raise AiError("the model proposed no usable description; try again", "ai-bad-output", 502)
    return out[:count]


def _candidate_descriptions(run: AiRun, listing: dict, name: str, body: str,
                            baseline: dict, count: int) -> list[dict]:
    if run.estimate_only:
        return [{"description": "x" * 600, "rationale": ""} for _ in range(count)]
    answer = run.ask_json(_REWRITE_SYSTEM, _rewrite_request(listing, name, body, baseline, count),
                          max_output=400 * count + 200)
    current = next((e["description"] for e in listing["entries"] if e["name"] == name), "")
    return _parse_candidates(answer, current, count)


def _improve_inputs(run: AiRun, listing: dict, name: str, payload: dict) -> tuple[list[dict], str]:
    """The prompt set (split train / held-out) and the skill body for one rewrite."""
    names = {e["name"] for e in listing["entries"]}
    raw = payload.get("prompts") or generate_prompts(run, listing, [name], per_skill=6, near_misses=4)
    prompts = normalize_prompts(raw, names)
    if not any(p["expected"] == name for p in prompts):
        raise AiError("at least one prompt must expect this skill", "ai-input")
    _split(prompts)
    try:
        body = scopes.get_skill(listing["scope"], name).get("body") or ""
    except Exception:  # noqa: BLE001 - the description alone is still enough to try
        body = ""
    return prompts, body


def _improves(overall: dict, holdout: dict, base_all: dict, base_hold: dict) -> bool:
    """Recommend only a candidate that wins overall without losing on held-out prompts."""
    if any(row["score"] is None for row in (overall, holdout, base_all, base_hold)):
        return False
    return (overall["score"] > base_all["score"]
            and holdout["score"] >= base_hold["score"]
            and (overall["recall"] or 0) >= (base_all["recall"] or 0))


OVERFIT_GAP = 0.2
MIN_GAP_PROMPTS = 4


def _gap(summary: dict) -> float | None:
    """Score on prompts the rewriter saw minus score on held-out prompts.

    A large gap means the rewrite fits the examples it was shown more than new
    requests (reflective prompt optimizers show this at small validation sizes,
    arXiv 2610.12601).
    """
    sizes = [sum(1 for r in summary["prompts"] if r.get("split") == split and r["answered"] > 0)
             for split in ("train", "holdout")]
    if min(sizes) < MIN_GAP_PROMPTS:
        return None  # one prompt would swing a tiny split by 25 points or more
    train, hold = _score(summary, "train")["score"], _score(summary, "holdout")["score"]
    return None if train is None or hold is None else round(train - hold, 4)


def _candidate_row(candidate: dict, summary: dict, base_all: dict, base_hold: dict) -> dict:
    overall, holdout, gap = _score(summary), _score(summary, "holdout"), _gap(summary)
    return {**candidate, "overall": overall, "holdout": holdout, "gap": gap,
            "overfit": gap is not None and gap >= OVERFIT_GAP,
            "recommended": _improves(overall, holdout, base_all, base_hold),
            "chars": len(candidate["description"]), "prompts": _strip_marks(summary)["prompts"]}


def _selection_note(count: int) -> str:
    if count < 2:
        return ""
    return (f"The best of {count} proposals can score higher here than on new requests. "
            "The held-out prompts also help select proposals, so an independent test set gives a better estimate.")


def _ranked(baseline: dict, scored: list[tuple[dict, dict]]) -> dict:
    base_all, base_hold = _score(baseline), _score(baseline, "holdout")
    ranked = [_candidate_row(candidate, summary, base_all, base_hold) for candidate, summary in scored]
    ranked.sort(key=lambda c: (c["recommended"], c["overall"]["score"] or 0), reverse=True)
    return {"baseline": {"overall": base_all, "holdout": base_hold,
                         "prompts": _strip_marks(baseline)["prompts"]},
            "candidates": ranked,
            "selection_note": _selection_note(len(ranked)),
            "verdict": "improved" if any(c["recommended"] for c in ranked) else "no-better-candidate"}


def improve_description(data_dir: Path, payload: dict) -> dict:
    """Propose descriptions for one skill and keep only those that measurably help."""
    payload = payload if isinstance(payload, dict) else {}
    name = payload.get("name")
    validate_skill_name(name if isinstance(name, str) else "")
    listing = build_listing(payload.get("scope"))
    current = next((e["description"] for e in listing["entries"] if e["name"] == name), None)
    if current is None:
        raise AiError(f"{name!r} is not an enabled, readable skill in this scope", "ai-input")
    estimate = estimate_flag(payload)
    run = AiRun(data_dir, "improve-description", estimate_only=estimate)
    repeats = _repeats(payload.get("repeats"))
    count = max(1, min(int(payload.get("candidates") or 2), MAX_CANDIDATES))
    prompts, body = _improve_inputs(run, listing, name, payload)

    def evaluate(overrides: dict) -> dict:
        passes = [route(run, listing, prompts, overrides, seed) for seed in range(repeats)]
        return {} if estimate else _mark(summarize(listing, prompts, passes, focus=name), name)

    baseline = evaluate({})
    candidates = _candidate_descriptions(run, listing, name, body, baseline or {"prompts": []}, count)
    scored = [(c, evaluate({name: c["description"]})) for c in candidates]
    result = {"kind": "improve-description", "scope": listing["scope"], "name": name,
              "current": current, "prompt_count": len(prompts), "repeats": repeats,
              "egress": egress(listing, len(prompts), [
                  f"The first {min(len(body), MAX_BODY_CHARS):,} characters of {name}'s body go too."], run)}
    if not estimate:
        result.update(_ranked(baseline, scored))
    result["run"] = run.label()
    if not estimate:
        result["run_id"] = save_run(data_dir, result)
    return result
