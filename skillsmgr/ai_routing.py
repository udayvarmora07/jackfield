"""Route test prompts through a skill listing and tally what the model chose.

Owns prompt validation and generation, the router request, and the per-prompt
and per-skill summary that the trigger test, fit-budget, drafts and description
rewrites all read.
"""
from __future__ import annotations

import json
import re

from .ai import AiRun, untrusted_block
from .ai_errors import AiError
from .ai_listing import render_listing
from .ai_parse import items

MAX_TARGETS = 40
MAX_PROMPTS = 120
MAX_PROMPT_CHARS = 600
BATCH = 10
NONE = "(none)"


def clean_text(value, what: str, limit: int = MAX_PROMPT_CHARS) -> str:
    if not isinstance(value, str):
        raise AiError(f"{what} must be text", "ai-input")
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", value).strip()
    if not text:
        raise AiError(f"{what} must not be empty", "ai-input")
    return text[:limit]


def _listed_name(value, names: set[str]) -> bool:
    return isinstance(value, str) and value in names


def normalize_prompts(raw, names: set[str]) -> list[dict]:
    """``[{text, expected}]`` → validated prompts with stable ids."""
    if not isinstance(raw, list) or not raw:
        raise AiError("give at least one test prompt", "ai-input")
    if len(raw) > MAX_PROMPTS:
        raise AiError(f"at most {MAX_PROMPTS} test prompts per run", "ai-input")
    prompts = []
    for index, item in enumerate(raw):
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            raise AiError("each prompt must be text or {text, expected}", "ai-input")
        expected = item.get("expected")
        if expected in ("", NONE):
            expected = None
        if expected is not None and not _listed_name(expected, names):
            raise AiError(f"prompt {index + 1} expects {expected!r}, which this scope does "
                          "not list", "ai-input")
        prompts.append({"id": f"p{index + 1}", "text": clean_text(item.get("text"), "a prompt"),
                        "expected": expected, "split": item.get("split") if item.get("split")
                        in ("train", "holdout") else None})
    return prompts


# -- prompt generation ------------------------------------------------------

GEN_SYSTEM = (
    "You write realistic test requests for an AI coding agent's skill router. "
    "Developers type short, concrete requests in their own words; they rarely name "
    "the skill. Return only JSON."
)


def generation_request(listing: dict, targets: list[str], per_skill: int, near_misses: int) -> str:
    by_name = {e["name"]: e for e in listing["entries"]}
    others = [e["name"] for e in listing["entries"] if e["name"] not in targets][:300]
    described = "\n".join(f"- {t}: {by_name[t]['description']}" for t in targets)
    near = (f"Also write {near_misses} near-miss requests: they look related to these "
            "skills but should NOT load any of them (they belong to another skill or to "
            "none). For each, name the better skill from the other-skills list or null.\n"
            if near_misses else "")
    rest = ("\n\nOther skills the agent has:\n" + untrusted_block("skill-names", ", ".join(others))
            if others else "")
    return (f"Write {per_skill} different requests per skill below that a developer would "
            "type when this skill is the right one to load. Vary wording and difficulty; "
            "include at least one indirect request.\n" + near
            + "\nSkills to test:\n" + untrusted_block("skill-listing", described) + rest
            + '\n\nAnswer as JSON: {"prompts":[{"skill":"<name>","text":"<request>"}],'
              '"near_misses":[{"text":"<request>","better":"<name or null>"}]}')


def _parse_generated(answer, targets: list[str], names: set[str]) -> list[dict]:
    prompts = [{"text": item["text"][:MAX_PROMPT_CHARS], "expected": item["skill"]}
               for item in items(answer, "prompts")
               if item.get("skill") in targets and isinstance(item.get("text"), str)]
    for item in items(answer, "near_misses"):
        if isinstance(item.get("text"), str):
            better = item.get("better")
            prompts.append({"text": item["text"][:MAX_PROMPT_CHARS],
                            "expected": better if _listed_name(better, names) and better not in targets else None})
    if not prompts:
        raise AiError("the model produced no usable prompts; try again", "ai-bad-output", 502)
    return prompts[:MAX_PROMPTS]


def generate_prompts(run: AiRun, listing: dict, targets: list[str], *, per_skill: int = 3,
                     near_misses: int = 0) -> list[dict]:
    """Ask the model for prompts that should (and should not) select each target."""
    names = {e["name"] for e in listing["entries"]}
    targets = [t for t in targets if t in names][:MAX_TARGETS]
    if not targets:
        raise AiError("choose at least one listed skill to generate prompts for", "ai-input")
    per_skill = max(1, min(int(per_skill), 6))
    near_misses = max(0, min(int(near_misses), 10))
    if run.estimate_only:
        filler = "x" * 120
        out = [{"text": filler, "expected": t} for t in targets for _ in range(per_skill)]
        return out + [{"text": filler, "expected": None} for _ in range(near_misses)]
    answer = run.ask_json(GEN_SYSTEM, generation_request(listing, targets, per_skill, near_misses),
                          max_output=min(4000, 120 * (per_skill * len(targets) + near_misses) + 200))
    return _parse_generated(answer, targets, names)


# -- the trigger test -------------------------------------------------------

_ROUTER_SYSTEM = (
    "You are an AI coding agent deciding which skill to load before answering a user "
    "request. You can see only the skill listing below: names and descriptions. For each "
    "request, pick the single skill you would load first, or null if none clearly fits. "
    "Also give your second choice or null. Judge only by the descriptions. Return only JSON."
)


def _batch_request(batch: list[dict]) -> str:
    requests = "\n".join(json.dumps({"id": p["id"], "request": p["text"]}) for p in batch)
    return ("User requests (one JSON object per line):\n"
            + untrusted_block("user-requests", requests)
            + '\n\nAnswer as JSON: {"answers":[{"id":"<id>","skill":"<name or null>",'
              '"runner_up":"<name or null>"}]} with one entry per request id.')


def record_answers(answer, batch: list[dict], names: set, answers: dict) -> None:
    ids = {p["id"] for p in batch}
    for row in items(answer, "answers"):
        ident = row.get("id")
        if not _listed_name(ident, ids):
            continue
        choice = row.get("skill")
        runner = row.get("runner_up")
        answers[ident] = (
            choice if _listed_name(choice, names) else (None if choice in (None, "", "null") else "?invalid"),
            runner if _listed_name(runner, names) else None,
        )


def route(run: AiRun, listing: dict, prompts: list[dict], overrides: dict, seed: int) -> dict:
    """One pass over every prompt; returns ``{prompt_id: (choice, runner_up)}``."""
    names = {e["name"] for e in listing["entries"]}
    rendered = render_listing(listing["entries"], overrides, seed)
    answers: dict[str, tuple] = {}
    listing_text = "Skill listing:\n" + untrusted_block("skill-listing", rendered) + "\n\n"
    # The listing is identical in every batch of this pass: send it as a cacheable
    # prefix, but only when a later batch will read the cache it writes.
    prefix = listing_text if len(prompts) > BATCH else ""
    for start in range(0, len(prompts), BATCH):
        batch = prompts[start:start + BATCH]
        user = _batch_request(batch)
        answer = run.ask_json(_ROUTER_SYSTEM, user if prefix else listing_text + user,
                              max_output=60 + 45 * len(batch), prefix=prefix)
        if answer is not None:
            record_answers(answer, batch, names, answers)
    return answers


def _tally(prompt: dict, passes: list[dict], tally: dict) -> tuple[dict, int]:
    """Count one prompt's choices across passes: the per-prompt row and how many answers hit."""
    counts: dict[str, int] = {}
    for answers in passes:
        if prompt["id"] not in answers:
            tally["missing"] += 1
            continue
        choice = answers[prompt["id"]][0]
        tally["invalid"] += choice == "?invalid"
        key = NONE if choice in (None, "?invalid") else choice
        counts[key] = counts.get(key, 0) + 1
    answered = sum(counts.values())
    target = prompt["expected"] or NONE
    hits = counts.get(target, 0)
    return {"id": prompt["id"], "text": prompt["text"], "expected": prompt["expected"],
            "split": prompt.get("split"), "choices": counts,
            "top": max(counts, key=lambda k: (counts[k], k == target)) if counts else None,
            "hit_rate": hits / answered if answered else None, "answered": answered}, hits


def _accumulate(row: dict, hits: int, tally: dict, per_skill: dict, focus: str | None) -> None:
    expected, answered = row["expected"], row["answered"]
    positive = expected == focus if focus is not None else bool(expected)
    if positive:
        tally["positives"] += answered
        tally["correct"] += hits
    else:
        tally["negatives"] += answered
        # Single-skill check: only "did the focus skill load" counts as a false trigger.
        tally["false"] += (row["choices"].get(focus, 0) if focus is not None
                           else answered - row["choices"].get(NONE, 0))
    if focus is None and expected:
        stats = per_skill.setdefault(expected, {"prompts": 0, "hits": 0, "answered": 0, "lost_to": {}})
        stats["prompts"] += 1
        stats["hits"] += hits
        stats["answered"] += answered
        for name, n in row["choices"].items():
            if name != expected:
                stats["lost_to"][name] = stats["lost_to"].get(name, 0) + n


def _verdict(rate) -> str:
    if rate is None:
        return "unknown"
    return "never-fires" if rate == 0 else "unreliable" if rate < 0.67 else "fires"


def _skill_rows(per_skill: dict) -> list[dict]:
    rows = []
    for name, stats in sorted(per_skill.items()):
        rate = stats["hits"] / stats["answered"] if stats["answered"] else None
        lost = sorted(stats["lost_to"].items(), key=lambda kv: -kv[1])
        rows.append({"name": name, "prompts": stats["prompts"], "hit_rate": rate,
                     "lost_to": [{"name": k, "count": v} for k, v in lost[:5]],
                     "verdict": _verdict(rate)})
    return rows


def summarize(listing: dict, prompts: list[dict], passes: list[dict], focus: str | None = None) -> dict:
    """Aggregate repeated passes into per-prompt and per-skill evidence."""
    tally = dict.fromkeys(("positives", "correct", "negatives", "false", "invalid", "missing"), 0)
    per_skill: dict = {}
    rows = []
    for prompt in prompts:
        row, hits = _tally(prompt, passes, tally)
        _accumulate(row, hits, tally, per_skill, focus)
        rows.append(row)
    chosen = {name for row in rows for name in row["choices"] if name != NONE}
    return {
        "prompts": rows,
        "skills": _skill_rows(per_skill),
        "recall": tally["correct"] / tally["positives"] if tally["positives"] else None,
        "false_trigger_rate": tally["false"] / tally["negatives"] if tally["negatives"] else None,
        "never_chosen": sorted(e["name"] for e in listing["entries"]
                               if e["name"] not in chosen and e["name"] in per_skill),
        "invalid_answers": tally["invalid"],
        "missing_answers": tally["missing"],
    }
