"""AI eval runner (docs/39 A8): does this skill actually help?

Runs a global skill's own ``evals/evals.json`` cases through the user's model
twice: once with the skill's instructions as the system prompt
(``with_skill``) and once without (``without_skill``).  Outputs go through
the existing file-based harness (``evals.record_runs``), which grades them
with the case's deterministic assertions and writes the usual iteration
workspace and ``benchmark.json``.  Nothing here grades with a model, so the
pass rates are exactly as reliable as the assertions the author wrote.

When the model passes the cases just as well without the skill, the result
says so: the skill may no longer be needed for this model (Anthropic's
"capability uplift" check).  Advisory only; scores never gate anything.

With ``trials`` above one, every case runs repeatedly in a random order and
``statistics`` (``trial_stats``) reports the paired lift with an interval, so
a single lucky or unlucky output cannot decide the verdict.
"""
from __future__ import annotations

from pathlib import Path

from . import evals, trial_stats
from .ai import AiError, AiRun, untrusted_block
from .ai_runs import save_run
from .ai_trials import run_trials, system_for, trial_count
from .ai_parse import bounded_int, estimate_flag
from .errors import StoreError
from .path_safety import contained_path
from .names import validate_skill_name

MAX_CASES_PER_RUN = 20
MAX_INPUT_FILE_CHARS = 8_000


def eval_skill_dir(store, name: str) -> Path:
    validate_skill_name(name if isinstance(name, str) else "")
    directory = contained_path(store.skills_dir, name)
    if not directory.is_dir():
        raise AiError(f"{name!r} is not in your library; evals run on library skills", "ai-input")
    return directory


def eval_cases(skill_dir: Path, limit) -> list[dict]:
    report = evals.load_cases(skill_dir)
    if not report["present"]:
        raise AiError("this skill has no evals/evals.json; add cases first", "ai-input")
    errors = [i["message"] for i in report["issues"] if i["level"] == "error"]
    if errors:
        raise AiError(f"evals.json has problems: {errors[0]}", "ai-input")
    bounded_int(limit, 1, MAX_CASES_PER_RUN, f"max_cases must be 1 to {MAX_CASES_PER_RUN}")
    cases = report["cases"][:limit]
    _require_text_cases(cases)
    return cases


def _require_text_cases(cases: list[dict]) -> None:
    if any(assertion["type"] in evals.ACTION_ASSERTION_TYPES
           for case in cases for assertion in case["assertions"]):
        raise AiError("these cases need a tool trace. Import observed runs with validate --evals-run",
                      "ai-input")


def case_prompt(skill_dir: Path, case: dict) -> str:
    parts = [case["prompt"]]
    for entry in case["files"]:
        try:
            text = contained_path(skill_dir, entry).read_text(encoding="utf-8")[:MAX_INPUT_FILE_CHARS]
        except (OSError, UnicodeDecodeError, ValueError, StoreError):
            continue
        parts.append(f"\n\nInput file {entry}:\n" + untrusted_block(f"input {entry}", text))
    return "".join(parts)


def _next_iteration(workspace: Path) -> int:
    numbers = []
    try:
        for child in workspace.iterdir():
            if child.name.startswith("iteration-") and child.name[10:].isdigit():
                numbers.append(int(child.name[10:]))
    except OSError:
        pass
    return max(numbers, default=0) + 1


def _verdict(bench: dict) -> str:
    variants = bench.get("variants") or {}
    with_rate = (variants.get("with_skill") or {}).get("pass_rate")
    without = (variants.get("without_skill") or {}).get("pass_rate")
    if with_rate is None or without is None:
        return "ungraded"
    if without >= 1.0 and with_rate >= 1.0:
        return "not-needed"
    if with_rate > without:
        return "helps"
    return "no-gain" if with_rate == without else "hurts"


def _observations(recordings: list) -> list:
    return [trial_stats.observation(run.get("case"), run.get("variant"), trial, run, run.get("tokens"))
            for trial, recording in recordings for run in recording["runs"]]


def _by_trial(cases: list, answers: list, trials: int) -> list:
    runs = [[] for _ in range(trials)]
    for answer in answers:
        runs[answer.trial - 1].append({
            "case": cases[answer.index]["id"], "variant": answer.variant, "output": answer.output,
            "duration_ms": answer.duration_ms, "tokens": answer.tokens})
    return runs


def _record_trials(store, name: str, cases: list, runs: list) -> dict:
    workspace = evals.ensure_workspace_outside(evals.workspace_for(store.data_dir, name), store.data_dir)
    numbered = [(trial, evals.record_runs(workspace, _next_iteration(workspace), cases, trial_runs))
                 for trial, trial_runs in enumerate(runs, start=1) if trial_runs]
    if not numbered:
        raise AiError("the model returned no eval outputs", "ai-bad-output", 502)
    recordings = [recording for _, recording in numbered]
    first = recordings[0]
    return {"iteration": first["iteration"], "benchmark": first["benchmark"],
            "iterations": [recording["iteration"] for recording in recordings],
            "results": [{k: r.get(k) for k in ("case", "variant", "graded", "passed", "total",
                                               "duration_ms", "tokens")} for r in first["runs"]],
            "verdict": _verdict(first["benchmark"]),
            "statistics": trial_stats.summarize(_observations(numbered), "with_skill", "without_skill")}


def _egress(run: AiRun, name: str, count: int, trials: int) -> str:
    where = run.destination()
    times = "twice" if trials == 1 else f"{trials * 2} times"
    return (f"{name}'s SKILL.md and {count} eval prompts (with their input files) go to {where}, "
            f"each case {times} (with and without the skill).")


def run_evals(store, payload: dict) -> dict:
    """Run a library skill's eval cases with and without it and record the results.

    ``trials`` (1-5, default 1) repeats every case. Each trial is recorded as
    its own iteration, calls run in a random order, and ``statistics`` reports
    the paired lift with an interval across all trials.
    """
    payload = payload if isinstance(payload, dict) else {}
    name = payload.get("name")
    trials = trial_count(payload.get("trials"))
    skill_dir = eval_skill_dir(store, name)
    cases = eval_cases(skill_dir, payload.get("max_cases") or 10)
    body = (skill_dir / "SKILL.md").read_text(encoding="utf-8", errors="replace") \
        if (skill_dir / "SKILL.md").is_file() else ""
    if not body:
        raise AiError("this skill's SKILL.md cannot be read (it may be turned off)", "ai-input")
    run = AiRun(store.data_dir, "eval-run", estimate_only=estimate_flag(payload))
    systems = {"with_skill": system_for(body), "without_skill": system_for("")}
    prompts = [case_prompt(skill_dir, case) for case in cases]
    runs = _by_trial(cases, run_trials(run, prompts, systems, trials), trials)
    result = {"kind": "eval-run", "scope": "global", "name": name, "cases": len(cases), "trials": trials,
              "calls_planned": len(cases) * 2 * trials, "egress": [_egress(run, name, len(cases), trials)]}
    if not run.estimate_only:
        result.update(_record_trials(store, name, cases, runs))
    result["run"] = run.label()
    if not run.estimate_only:
        result["run_id"] = save_run(store.data_dir, result)
    return result
