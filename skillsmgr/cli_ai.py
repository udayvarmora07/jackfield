"""AI CLI: trigger evidence (A14), ablate and retire, and contradiction checks."""
from __future__ import annotations

from pathlib import Path

from . import ai_ablate, ai_conflicts, ai_runs, ai_skills, ai_trigger_evidence
from .ai_errors import AiError
from .cli_output import err, print_json, sanitize_text


def validate_args(parser, args):
    if getattr(args, "fail_on_regression", False) and not getattr(args, "run", False):
        parser.error("--fail-on-regression requires --run")
    if getattr(args, "ai_command", None) == "conflicts" and args.run and not args.judge:
        parser.error("--run requires --judge")


def _baseline(data_dir, scope, run_id):
    if run_id:
        return run_id, ai_runs.read_run(data_dir, run_id)
    for candidate in ai_runs.recent_ids(data_dir, "trigger-test"):
        previous = ai_runs.read_run(data_dir, candidate)
        if previous.get("scope") == scope and previous.get("prompt_source") == "saved":
            return candidate, previous
    return None, None


def _execute(args, data_dir):
    payload = {"scope": args.scope, "saved": True, "strict_saved": True,
               "compare_previous": False, "repeats": args.repeats, "seed": args.seed,
               "estimate": not args.run}
    baseline_id, previous = _baseline(data_dir, args.scope, args.baseline)
    def preflight(result):
        if args.fail_on_regression:
            if previous is None:
                raise AiError("no saved baseline; run once without --fail-on-regression first", "ai-baseline-missing")
            ai_trigger_evidence.validate_baseline(previous, result)
    result = ai_skills.trigger_test(data_dir, payload, preflight=preflight)
    if args.run:
        try:
            ai_trigger_evidence.hit_counts(result)
        except (KeyError, TypeError, ValueError, AiError):
            return {"status": "incomplete", "result": result,
                    "comparison": {"status": "incomparable", "baseline_run_id": baseline_id}}, 1
    comparison = ai_trigger_evidence.compare(previous, result, baseline_id)
    failed = args.fail_on_regression and (comparison["status"] != "compared" or comparison.get("regressed"))
    status = "regression" if comparison.get("regressed") else "completed" if args.run else "estimate"
    if failed and comparison["status"] != "compared":
        status = "incomparable"
    return {"status": status, "result": result, "comparison": comparison}, int(bool(failed))


def _human_report(report):
    print("AI trigger test: " + sanitize_text(report["status"]))
    if "error" in report:
        err(sanitize_text(report["error"]["message"]))
        return
    result = report["result"]
    for line in result["egress"]:
        print(sanitize_text(line))
    print(sanitize_text(result["run"]["advisory"]))
    print(f"Model: {sanitize_text(result['run']['model'])}; seed: {result['seed']}; repeats: {result['repeats']}")
    print("Comparison: " + sanitize_text(report["comparison"]["status"]))
    if result.get("run_id"):
        print("Saved run: " + sanitize_text(result["run_id"]))


def _execute_ablate(args, store):
    payload = {"name": args.name, "section": args.section, "trials": args.trials, "max_cases": args.max_cases,
               "placebo": args.placebo}
    estimate = ai_ablate.ablate(store, {**payload, "estimate": True})
    if not args.run:
        return {"status": "estimate", "result": estimate}, 0
    result = ai_ablate.ablate(store, {**payload, "plan": estimate["plan"]})
    return {"status": result["status"], "result": result}, 0


def _human_ablate_decision(result):
    stats = result["statistics"]
    print(f"Decision: {result['decision']} -- {sanitize_text(result['reason'])}")
    print(f"Lift with it: {stats['lift']} (interval {stats['interval']}, {stats['paired_cases']} requests, "
          f"{stats['trials']} trials)")
    previous = result.get("previous")
    if previous:
        note = "" if previous["same_model"] else " (different model)"
        note += "" if previous["same_revision"] else " (earlier skill version)"
        print(f"Last time: {sanitize_text(str(previous['decision']))} with "
              f"{sanitize_text(str(previous['model']))}{note}")
    placebo = result.get("placebo_statistics")
    if placebo:
        print(f"Against same-length filler: lift {placebo['lift']} (interval {placebo['interval']}), "
              f"{placebo['verdict']}")
    if stats.get("min_detectable") is not None:
        print(f"Smallest difference this run could reliably show: ~{round(stats['min_detectable'] * 100)} points")
    if result.get("coverage_warning"):
        err(sanitize_text(result["coverage_warning"]))


def _human_ablate_proposal(result):
    proposal = result.get("proposal") or {}
    if proposal.get("kind") == "remove-section":
        review_id = sanitize_text(proposal["review"]["review_id"])
        print(f"Staged removal for review: {review_id}")
        print(f"  review the diff in the web UI, or apply: jackfield update apply "
              f"{sanitize_text(result['name'])} {review_id} --yes")
    for step in proposal.get("ladder", []):
        print(f"  {step['step']}: {sanitize_text(step['action'])}")
    if result.get("proposal_error"):
        err(sanitize_text(result["proposal_error"]))


def _human_ablate(report):
    print("AI ablate: " + sanitize_text(report["status"]))
    if "error" in report:
        err(sanitize_text(report["error"]["message"]))
        return
    result = report["result"]
    for row in result["sections"]:
        print(f"  [{row['index']}] {'#' * row['level']} {sanitize_text(row['heading'])} (~{row['tokens']} tokens)")
    target = "whole skill" if result["section"] is None else "section " + sanitize_text(result["section"]["heading"])
    print(f"Testing: {target}; {result['calls_planned']} model calls; would save ~{result['saves_tokens']} tokens")
    for line in result["egress"]:
        print(sanitize_text(line))
    if "decision" in result:
        _human_ablate_decision(result)
    _human_ablate_proposal(result)
    if result.get("run_id"):
        print("Saved run: " + sanitize_text(result["run_id"]))


def _execute_conflicts(args, store):
    payload = {"scope": args.scope, "project": str(Path(args.project).expanduser()) if args.project else None}
    if not args.judge:
        return {"status": "candidates", "result": ai_conflicts.check(store.data_dir, payload)}, 0
    payload.update({"judge": True, "max_pairs": args.max_pairs, "votes": args.votes})
    estimate = ai_conflicts.check(store.data_dir, {**payload, "estimate": True})
    if not args.run or "plan" not in estimate:
        return {"status": estimate.get("status", "estimate"), "result": estimate}, 0
    result = ai_conflicts.check(store.data_dir, {**payload, "plan": estimate["plan"]})
    return {"status": result["status"], "result": result}, 0


def _human_side(side):
    return f"{sanitize_text(side['source'])}:{side['line']}: {sanitize_text(side['quote'])}"


def _human_conflicts(report):
    print("AI conflicts: " + sanitize_text(report["status"]))
    if "error" in report:
        err(sanitize_text(report["error"]["message"]))
        return
    result = report["result"]
    print(f"Read {len(result['sources'])} sources; {len(result['candidates'])} candidate pairs (heuristic)")
    for line in result.get("inputs_limited", []):
        err(sanitize_text(line))
    for line in result.get("egress", []):
        print(sanitize_text(line))
    shown = result["conflicts"] if "conflicts" in result else result["candidates"][:20]
    for pair in shown:
        judge = pair.get("judge")
        label = f"AI: {judge['verdict']} -- {sanitize_text(judge['why'])}" if judge else sanitize_text(pair["detail"])
        print(f"- {pair['kind']}: {label}")
        print("    " + _human_side(pair["a"]))
        print("    " + _human_side(pair["b"]))
    for row in result.get("density", []):
        flag = " (dense)" if row["dense"] else ""
        print(f"  {sanitize_text(row['source'])}: {row['directives']}{'+' if row['capped'] else ''} directive lines, "
              f"{row.get('with_reason', 0)} with a reason, {row.get('conditional', 0)} conditional, "
              f"{row.get('prohibitive', 0)} prohibitive{flag}")
    for row in result.get("stale_references", []):
        print(f"- stale: {sanitize_text(row['reference'])}: {sanitize_text(row['reason'])} "
              f"({sanitize_text(row['source'])}:{row['line']})")
    print(sanitize_text(result["limits"]))


_COMMANDS = {"trigger-test": (lambda args, store: _execute(args, store.data_dir), _human_report),
             "ablate": (_execute_ablate, _human_ablate),
             "conflicts": (_execute_conflicts, _human_conflicts)}


def cmd_ai(args, store) -> int:
    command = getattr(args, "ai_command", None) or "trigger-test"
    execute, human = _COMMANDS[command]
    try:
        report, code = execute(args, store)
    except AiError as exc:
        report, code = {"status": "error", "error": {"code": exc.code, "message": str(exc)}}, 1
    except (OSError, ValueError, TypeError, RecursionError):
        report, code = {"status": "error", "error": {"code": "ai-input", "message": "cannot read AI input or run evidence; check saved files"}}, 1
    report = {"schema_version": 1, "command": "ai " + command, **report}
    if args.json:
        print_json(report)
    else:
        human(report)
    return code
