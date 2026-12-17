"""File-based, advisory-only eval harness following the Agent Skills eval contract.

Cases live in ``evals/evals.json`` in a skill directory; results are files in an
``iteration-N/`` workspace. A score never gates an install or an edit.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from .atomic_io import atomic_write_text, mutation_lock
from .documents import ACTIVE_DOCUMENT, DISABLED_DOCUMENT
from .file_reads import FileTooLarge, read_regular_file, read_regular_file_with_stat
from .path_safety import contained_path
from .names import validate_skill_name
from .clock import iso, now_iso

ITERATION_PREFIX = "iteration-"
EVALS_DIRNAME = "evals"
EVALS_FILENAME = "evals.json"
WORKSPACE_SUFFIX = "-workspace"
OUTPUTS_DIRNAME = "outputs"
OUTPUT_FILENAME = "output.txt"
GRADING_FILENAME = "grading.json"
TIMING_FILENAME = "timing.json"
BENCHMARK_FILENAME = "benchmark.json"
SKILL_FILES_FILENAME = "skill-files.json"

VARIANTS = ("with_skill", "without_skill", "previous_version")
DEFAULT_VARIANT = "with_skill"
BASELINE_VARIANT = "without_skill"

ACTION_ASSERTION_TYPES = ("first_tool_call", "tool_called", "tool_not_called")
ASSERTION_TYPES = ("equals", "contains", "not_contains", "regex", "is_json") + ACTION_ASSERTION_TYPES
MAX_TOOL_CALLS = 128
_TOOL_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.:-]*)*",
                           re.ASCII)

MAX_CASES = 100
MAX_CASE_TEXT = 20000
MAX_OUTPUT_TEXT = 200000
MAX_RUNS = 400
MAX_EVALS_FILE_BYTES = 1_000_000
MAX_BENCHMARK_BYTES = 1_000_000
MAX_CHANGE_SCAN_FILES = 5000
MAX_PATTERN_LENGTH = 200
MAX_REGEX_INPUT = 50_000
MAX_SLUG_LENGTH = 48
#: CLI-1: ``re`` cannot be interrupted and holds the GIL, so a hostile pattern
#: would freeze the process. Evaluation runs under a wall-clock alarm.
REGEX_TIMEOUT_SECONDS = 2.0
#: Only the main thread of the main interpreter can take a signal.
REGEX_UNSAFE_THREAD_REASON = (
    "regex assertions are only evaluated on the main thread: this process "
    "cannot time out a backtracking pattern safely"
)

#: Windows has no ``SIGALRM``/``setitimer``, and ``re`` holds the GIL for a whole
#: search, so a watchdog thread could not interrupt it either.
REGEX_NO_TIMER_REASON = (
    "regex assertions are not evaluated on this platform: it has no signal "
    "timer, so a backtracking pattern could not be timed out safely"
)

EVAL_POLICY = (
    "advisory-only: results are files in the run workspace, never SQLite rows, "
    "and never gate installs or edits"
)

_WHITESPACE_RE = re.compile(r"\s+")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def evals_file(skill_dir: Path) -> Path:
    return Path(skill_dir) / EVALS_DIRNAME / EVALS_FILENAME


def is_contained_regular_file(skill_dir: Path, path: Path) -> bool:
    """True when *path* is a regular file under *skill_dir* without leaving it through a link.

    Every component below the skill folder is ``lstat``-ed; a link component
    is resolved (only then) and must stay inside the skill folder's real path.
    """
    try:
        relative = path.relative_to(skill_dir)
        root = Path(skill_dir).resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    current = Path(skill_dir)
    mode = 0
    for part in relative.parts:
        current = current / part
        try:
            mode = current.lstat().st_mode
        except OSError:
            return False
        if stat.S_ISLNK(mode) and not Path(os.path.realpath(current)).is_relative_to(root):
            return False
    try:
        return stat.S_ISREG(current.stat().st_mode)
    except OSError:
        return False


def workspace_for(data_dir: Path, name: str) -> Path:
    """Beside ``skills/``, never inside, so scans, ``doctor`` and export never see run data."""
    workspace = Path(data_dir) / EVALS_DIRNAME / f"{validate_skill_name(name)}{WORKSPACE_SUFFIX}"
    return ensure_workspace_outside(workspace, data_dir)


def workspace_beside(skill_dir: Path) -> Path:
    skill_dir = Path(skill_dir)
    return skill_dir.parent / f"{skill_dir.name}{WORKSPACE_SUFFIX}"


def _is_within(path: Path, root: Path) -> bool:
    lexical = Path(os.path.abspath(os.fspath(path)))
    lexical_root = Path(os.path.abspath(os.fspath(root)))
    resolved = Path(path).resolve()
    resolved_root = Path(root).resolve()
    return lexical.is_relative_to(lexical_root) or resolved.is_relative_to(resolved_root)


def workspace_for_dir(skill_dir: Path, data_dir: Path, name: str) -> Path:
    """The workspace for a skill addressed by directory.

    Never beside a managed skill, where it would be read as skill data.
    """
    skill_dir = Path(skill_dir)
    if _is_within(skill_dir, Path(data_dir) / "skills"):
        return workspace_for(data_dir, name)
    return ensure_workspace_outside(workspace_beside(skill_dir), data_dir)


def ensure_workspace_outside(workspace: Path, data_dir: Path) -> Path:
    if _is_within(Path(workspace), Path(data_dir) / "skills"):
        raise ValueError("eval workspace must not be inside the managed skills tree")
    return Path(workspace)


def iteration_dir(workspace: Path, iteration: int = 1) -> Path:
    if isinstance(iteration, bool) or not isinstance(iteration, int) or iteration < 1:
        raise ValueError("iteration must be a positive integer")
    return Path(workspace) / f"{ITERATION_PREFIX}{iteration}"


def next_iteration(workspace: Path) -> int:
    numbers = []
    try:
        for child in workspace.iterdir():
            if child.name.startswith(ITERATION_PREFIX) and child.name[len(ITERATION_PREFIX):].isdigit():
                numbers.append(int(child.name[len(ITERATION_PREFIX):]))
    except OSError:
        pass
    return max(numbers, default=0) + 1


def _case_text(value: object, label: str, limit: int = MAX_CASE_TEXT) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"eval case {label} must be a non-empty string")
    if len(value) > limit:
        raise ValueError(f"eval case {label} exceeds {limit} characters")
    return value


def _case_files(value: object, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"eval case {label} must be a list of relative paths")
    files: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"eval case {label} entries must be non-empty strings")
        text = item.strip()
        # pathlib treats ``C:/...`` as relative on POSIX.
        if (
            text.startswith(("/", "\\"))
            or ".." in Path(text).parts
            or "\\" in text
            or (len(text) >= 2 and text[0].isalpha() and text[1] == ":")
        ):
            raise ValueError(f"eval case {label} entry must stay inside the skill directory: {item!r}")
        files.append(text)
    return files


def _assertions(value: object) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("eval case assertions must be a list")
    normalized: list[dict] = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("each eval assertion must be a dict")
        kind = item.get("type")
        if kind not in ASSERTION_TYPES:
            raise ValueError(f"unsupported assertion type {kind!r} (use one of {', '.join(ASSERTION_TYPES)})")
        entry: dict = {"type": kind}
        if kind in ACTION_ASSERTION_TYPES:
            entry["value"] = _tool_name(item.get("value"))
        elif kind == "regex":
            entry["value"] = _case_regex(item.get("value"))
        elif kind != "is_json":
            entry["value"] = _case_text(item.get("value"), "assertion value", MAX_CASE_TEXT)
        if item.get("value") is not None and kind == "is_json":
            entry["value"] = item["value"]
        if item.get("case_sensitive") is True:
            entry["case_sensitive"] = True
        normalized.append(entry)
    return normalized


def _case_regex(pattern: object) -> str:
    if not isinstance(pattern, str) or not pattern:
        raise ValueError("a regex assertion needs a non-empty 'value' pattern")
    if len(pattern) > MAX_PATTERN_LENGTH:
        raise ValueError(f"regex assertion pattern exceeds {MAX_PATTERN_LENGTH} characters")
    try:
        re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"invalid regex assertion pattern: {exc}") from exc
    return pattern


def _tool_name(value: object) -> str:
    if not isinstance(value, str) or len(value) > 128 or not _TOOL_NAME_RE.fullmatch(value):
        raise ValueError("tool identifier must contain at most 128 ASCII characters in named segments")
    return value


def _action_trace(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {"complete", "tool_calls"}:
        raise ValueError("action_trace must contain exactly complete and tool_calls")
    if type(value["complete"]) is not bool:
        raise ValueError("action_trace complete must be a boolean")
    calls = value["tool_calls"]
    if not isinstance(calls, list) or len(calls) > MAX_TOOL_CALLS:
        raise ValueError(f"action_trace tool_calls must be a list of at most {MAX_TOOL_CALLS} identifiers")
    return {"complete": value["complete"], "tool_calls": [_tool_name(call) for call in calls]}


def normalize_case(case: object, index: int) -> dict:
    if not isinstance(case, dict):
        raise ValueError("each eval case must be an object")
    raw_id = case.get("id", index + 1)
    if isinstance(raw_id, bool) or not isinstance(raw_id, (int, str)):
        raise ValueError("eval case id must be an integer or string")
    if isinstance(raw_id, str) and not raw_id.strip():
        raise ValueError("eval case id must not be blank")
    slug = case.get("slug")
    return {
        "id": raw_id if not isinstance(raw_id, str) else raw_id.strip(),
        "prompt": _case_text(case.get("prompt"), "prompt"),
        "expected_output": _case_text(case.get("expected_output"), "expected_output"),
        "files": _case_files(case.get("files"), "files"),
        "assertions": _assertions(case.get("assertions")),
        "slug": slug.strip().lower() if isinstance(slug, str) and slug.strip() else None,
    }


def load_cases(skill_dir: Path) -> dict:
    path = evals_file(skill_dir)
    report: dict = {
        "present": False,
        "path": str(path),
        "skill_name": None,
        "cases": [],
        "issues": [],
        "policy": EVAL_POLICY,
    }
    if not is_contained_regular_file(skill_dir, path):
        return report
    report["present"] = True
    try:
        try:
            raw = read_regular_file(path, MAX_EVALS_FILE_BYTES)
        except FileTooLarge:
            raise ValueError(f"evals.json exceeds {MAX_EVALS_FILE_BYTES} bytes") from None
        document = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError, RecursionError) as exc:
        report["issues"].append({"level": "error", "message": f"evals.json is unreadable: {exc}"})
        return report
    if not isinstance(document, dict):
        report["issues"].append({"level": "error", "message": "evals.json must contain a JSON object"})
        return report
    skill_name = document.get("skill_name")
    if skill_name is not None and not isinstance(skill_name, str):
        report["issues"].append({"level": "error", "message": "skill_name must be a string"})
    else:
        report["skill_name"] = skill_name
    raw_cases = document.get("evals")
    if not isinstance(raw_cases, list) or not raw_cases:
        report["issues"].append({"level": "error", "message": "evals must be a non-empty list of cases"})
        return report
    if len(raw_cases) > MAX_CASES:
        report["issues"].append({"level": "error", "message": f"evals has more than {MAX_CASES} cases"})
        return report
    seen: set[object] = set()
    for index, case in enumerate(raw_cases):
        try:
            normalized = normalize_case(case, index)
        except ValueError as exc:
            report["issues"].append({"level": "error", "message": f"case {index + 1}: {exc}"})
            continue
        if normalized["id"] in seen:
            report["issues"].append({"level": "error", "message": f"case {index + 1}: duplicate id {normalized['id']!r}"})
            continue
        seen.add(normalized["id"])
        missing = [entry for entry in normalized["files"]
                   if not is_contained_regular_file(skill_dir, Path(skill_dir) / entry)]
        if missing:
            report["issues"].append({
                "level": "warning",
                "message": f"case {normalized['id']}: input file(s) not found: {', '.join(missing)}",
            })
        report["cases"].append(normalized)
    return report


def case_slugs(cases: list[dict]) -> list[str]:
    slugs: list[str] = []
    for index, case in enumerate(cases):
        base = case.get("slug")
        if not base:
            prompt = str(case.get("prompt", ""))
            base = "-".join(_SLUG_RE.sub(" ", prompt.lower()).split()[:6])
        base = _SLUG_RE.sub("-", str(base).lower()).strip("-")[:MAX_SLUG_LENGTH].strip("-")
        if not base:
            base = f"case-{case.get('id', index + 1)}"
        candidate = f"eval-{base}"
        if candidate in slugs:
            candidate = f"{candidate}-{case.get('id', index + 1)}"
        slugs.append(candidate)
    return slugs


def case_dir(workspace: Path, iteration: int, slug: str) -> Path:
    if not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        raise ValueError(f"invalid eval case slug {slug!r}")
    return contained_path(iteration_dir(workspace, iteration), slug)


def variant_dir(workspace: Path, iteration: int, slug: str, variant: str) -> Path:
    if variant not in VARIANTS:
        raise ValueError(f"unsupported eval variant {variant!r} (use one of {', '.join(VARIANTS)})")
    return contained_path(case_dir(workspace, iteration, slug), variant)


def _normalize_output(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text).strip()


class RegexTimeout(Exception):
    """Raised internally when a regex assertion exceeds its wall-clock budget."""


def _require_regex_timer() -> None:
    if threading.current_thread() is not threading.main_thread():
        raise RegexUnavailable(REGEX_UNSAFE_THREAD_REASON)
    if not hasattr(signal, "SIGALRM") or not hasattr(signal, "setitimer"):
        raise RegexUnavailable(REGEX_NO_TIMER_REASON)


@contextmanager
def _regex_deadline(seconds: float = REGEX_TIMEOUT_SECONDS):
    """SIGALRM is the only way to stop CPython's regex engine mid-search (CLI-1)."""
    _require_regex_timer()

    def _expired(signum, frame):
        raise RegexTimeout(f"regex assertion exceeded {seconds:g}s")

    previous = signal.signal(signal.SIGALRM, _expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


class RegexUnavailable(Exception):
    """Raised when a regex cannot be evaluated safely in this process."""


def _regex_search(pattern: str, output: str) -> tuple[bool, str | None]:
    """``(matched, failure_reason)``; ``re.error`` propagates."""
    haystack = output[:MAX_REGEX_INPUT]
    compiled = re.compile(pattern)
    try:
        with _regex_deadline():
            return compiled.search(haystack) is not None, None
    except RegexTimeout as exc:
        return False, str(exc)
    except RegexUnavailable as exc:
        return False, str(exc)


def _action_result(assertion: dict, trace: dict | None) -> dict:
    kind = assertion["type"]
    if trace is None or not trace["complete"]:
        return {"type": kind, "passed": None, "detail": "complete action trace unavailable"}
    calls, expected = trace["tool_calls"], assertion["value"]
    if kind == "first_tool_call":
        passed = bool(calls) and calls[0] == expected
    elif kind == "tool_called":
        passed = expected in calls
    else:
        passed = expected not in calls
    return {"type": kind, "passed": passed,
            "detail": "action assertion passed" if passed else "action assertion failed"}


def _assertion_result(assertion: dict, output: str) -> dict:
    kind = assertion["type"]
    case_sensitive = assertion.get("case_sensitive") is True
    haystack = output if case_sensitive else output.lower()
    if kind == "is_json":
        try:
            parsed = json.loads(output)
        except (ValueError, RecursionError) as exc:
            return {"type": kind, "passed": False, "detail": f"output is not JSON: {exc}"}
        if "value" in assertion:
            expected = assertion["value"]
            passed = parsed == expected
            return {"type": kind, "passed": passed, "detail": "parsed JSON matches expected value" if passed else "parsed JSON differs from expected value"}
        return {"type": kind, "passed": True, "detail": "output parses as JSON"}
    needle = str(assertion.get("value", ""))
    if kind == "regex":
        if len(needle) > MAX_PATTERN_LENGTH:
            return {"type": kind, "passed": False,
                    "detail": f"pattern exceeds {MAX_PATTERN_LENGTH} characters"}
        matched, failure = _regex_search(needle, output)
        if failure is not None:
            return {"type": kind, "passed": False, "detail": failure}
        return {"type": kind, "passed": matched,
                "detail": "pattern matched" if matched else "pattern not found"}
    if not case_sensitive:
        needle = needle.lower()
    if kind == "equals":
        passed = _normalize_output(haystack) == _normalize_output(needle)
        return {"type": kind, "passed": passed,
                "detail": "normalized text matches" if passed else "normalized text differs"}
    if kind == "contains":
        passed = needle in haystack
        return {"type": kind, "passed": passed,
                "detail": "substring present" if passed else "substring missing"}
    passed = needle not in haystack
    return {"type": kind, "passed": passed,
            "detail": "substring absent" if passed else "forbidden substring present"}


def _grade_assertions(case: dict, output: str, action_trace) -> list[dict]:
    trace = _action_trace(action_trace) if action_trace is not None else None
    return [_action_result(assertion, trace) if assertion["type"] in ACTION_ASSERTION_TYPES
            else _assertion_result(assertion, output) for assertion in case.get("assertions") or []]


def grade_output(case: dict, output: str, *, action_trace=None) -> dict:
    if not isinstance(output, str):
        raise ValueError("eval output must be a string")
    if len(output) > MAX_OUTPUT_TEXT:
        raise ValueError(f"eval output exceeds {MAX_OUTPUT_TEXT} characters")
    results = _grade_assertions(case, output, action_trace)
    outcomes = [result["passed"] for result in results]
    graded = bool(outcomes) and None not in outcomes
    return {
        "case": case.get("id"),
        "graded": graded,
        "passed": outcomes.count(True) if graded else None,
        "total": len(results),
        "assertions": results,
    }


def _run_details(run: dict, index: int) -> dict:
    details = {
        "duration_ms": _optional_number(run.get("duration_ms"), f"run {index + 1} duration_ms"),
        "tokens": _optional_number(run.get("tokens"), f"run {index + 1} tokens"),
    }
    if "action_trace" in run:
        details["action_trace"] = _action_trace(run["action_trace"])
    return details


def _known_case_id(value: object, known: dict, index: int):
    if type(value) not in (str, int) or value not in known:
        raise ValueError(f"run {index + 1} references unknown eval case {value!r}")
    return value


def normalize_runs(cases: list[dict], runs: object) -> list[dict]:
    if not isinstance(runs, list) or not runs:
        raise ValueError("runs must be a non-empty list of run objects")
    if len(runs) > MAX_RUNS:
        raise ValueError(f"runs exceeds {MAX_RUNS} entries")
    known = {case.get("id"): case for case in cases}
    normalized: list[dict] = []
    seen_pairs: set[tuple[object, str]] = set()
    for index, run in enumerate(runs):
        if not isinstance(run, dict):
            raise ValueError(f"run {index + 1} must be an object")
        case_id = _known_case_id(run.get("case"), known, index)
        variant = run.get("variant", DEFAULT_VARIANT)
        if variant not in VARIANTS:
            raise ValueError(f"run {index + 1} has unsupported variant {variant!r} (use one of {', '.join(VARIANTS)})")
        pair = (case_id, variant)
        if pair in seen_pairs:
            raise ValueError(f"run {index + 1} has duplicate (case, variant) pair {pair!r}")
        seen_pairs.add(pair)
        output = run.get("output")
        if not isinstance(output, str):
            raise ValueError(f"run {index + 1} output must be a string")
        if len(output) > MAX_OUTPUT_TEXT:
            raise ValueError(f"run {index + 1} output exceeds {MAX_OUTPUT_TEXT} characters")
        normalized.append({
            "case": case_id,
            "variant": variant,
            "output": output,
            **_run_details(run, index),
        })
    return normalized


def _optional_number(value: object, label: str):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError(f"{label} must be a non-negative number")
    return value


def all_assertions_passed(grade: dict) -> bool:
    return grade["passed"] == grade["total"]


def _pass_rate(graded: int, passed: int) -> float | None:
    if not graded:
        return None
    return round(passed / graded, 4)


def _benchmark_grades(cases: list[dict], grades: list[dict]) -> dict:
    variants: dict[str, dict] = {}
    for graded in grades:
        bucket = variants.setdefault(graded["variant"], {
            "cases": 0, "graded": 0, "cases_passed": 0,
            "assertions_passed": 0, "assertions_total": 0,
        })
        bucket["cases"] += 1
        if graded["graded"]:
            bucket["graded"] += 1
            bucket["assertions_passed"] += graded["passed"] or 0
            bucket["assertions_total"] += graded["total"]
            if all_assertions_passed(graded):
                bucket["cases_passed"] += 1
    for bucket in variants.values():
        bucket["pass_rate"] = _pass_rate(bucket["graded"], bucket["cases_passed"])
    default_rate = (variants.get(DEFAULT_VARIANT) or {}).get("pass_rate")
    baseline_rate = (variants.get(BASELINE_VARIANT) or {}).get("pass_rate")
    delta = None
    if default_rate is not None and baseline_rate is not None:
        delta = round(default_rate - baseline_rate, 4)
    return {
        "variants": variants,
        "delta": delta,
        "delta_meaning": f"{DEFAULT_VARIANT} case pass rate minus {BASELINE_VARIANT} case pass rate",
        "pass_rate_meaning": "cases whose every assertion passed / graded cases",  # nosec B105 - explanatory prose, never a secret.
        "ungraded_cases": sum(1 for case in cases if not (case.get("assertions") or [])),
        "policy": EVAL_POLICY,
        "advisory": True,
    }


def score_runs(cases: list[dict], runs: object) -> dict:
    return _score_normalized(cases, normalize_runs(cases, runs))


def _score_normalized(cases: list[dict], runs: list[dict]) -> dict:
    by_id = {case.get("id"): case for case in cases}
    results = []
    for run in runs:
        graded = grade_output(by_id[run["case"]], run["output"], action_trace=run.get("action_trace"))
        details = {key: value for key, value in run.items() if key not in ("case", "output")}
        results.append({**graded, **details})
    return {"runs": results, "benchmark": _benchmark_grades(cases, results),
            "policy": EVAL_POLICY}


def _write_json(path: Path, payload: dict) -> None:
    atomic_write_text(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _write_grading(path: Path, result: dict) -> None:
    grading = {key: value for key, value in result.items() if key not in ("duration_ms", "tokens")}
    _write_json(path, {**grading, "policy": EVAL_POLICY})


def _entry_exists(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def _restore_backup_if_needed(backup_iteration: Path | None, final_iteration: Path) -> bool:
    if backup_iteration is None or not _entry_exists(backup_iteration):
        return False
    if _entry_exists(final_iteration):
        return True
    try:
        os.replace(backup_iteration, final_iteration)
    except BaseException:
        return True
    return False


def _write_summary(folder: Path, final: Path, benchmark: dict, skill_files: list[str] | None) -> list[str]:
    """Write the iteration's own files into ``folder``; returns where they will be once it is ``final``."""
    summary = {BENCHMARK_FILENAME: benchmark}
    if skill_files is not None:
        summary[SKILL_FILES_FILENAME] = {"files": skill_files}
    for name, payload in summary.items():
        _write_json(folder / name, payload)
    return [str(final / name) for name in summary]


def record_runs(workspace: Path, iteration: int, cases: list[dict], runs: object,
                skill_files: list[str] | None = None) -> dict:
    """Write one complete iteration, replacing previous contents atomically.

    ``skill_files`` (from :func:`skill_file_names`) is what a later removal or rename is compared with.
    """
    normalized = normalize_runs(cases, runs)
    slugs = case_slugs(cases)
    slug_by_id = {case.get("id"): slugs[index] for index, case in enumerate(cases)}
    scored = _score_normalized(cases, normalized)
    workspace = Path(workspace)
    final_iteration = iteration_dir(workspace, iteration)
    written: list[str] = []
    with mutation_lock(workspace):
        workspace.mkdir(parents=True, exist_ok=True)
        stage_root = Path(tempfile.mkdtemp(
            prefix=f".{final_iteration.name}-",
            suffix=".skillsmgr-staging",
            dir=workspace,
        ))
        backup_root = None
        backup_iteration = None
        preserve_backup = False
        try:
            for result, run in zip(scored["runs"], normalized):
                slug = slug_by_id[run["case"]]
                target = variant_dir(stage_root, iteration, slug, run["variant"])
                output_path = target / OUTPUTS_DIRNAME / OUTPUT_FILENAME
                atomic_write_text(output_path, run["output"])
                # Stay lexical: resolving through an iteration symlink would
                # report its external target.
                final_target = final_iteration / slug / run["variant"]
                written.append(str(final_target / OUTPUTS_DIRNAME / OUTPUT_FILENAME))
                _write_grading(target / GRADING_FILENAME, result)
                written.append(str(final_target / GRADING_FILENAME))
                _write_json(target / TIMING_FILENAME, {
                    "duration_ms": run["duration_ms"], "tokens": run["tokens"],
                    "recorded_at": now_iso(),
                })
                written.append(str(final_target / TIMING_FILENAME))
            stage_iteration = iteration_dir(stage_root, iteration)
            written.extend(_write_summary(stage_iteration, final_iteration, scored["benchmark"], skill_files))

            try:
                if final_iteration.exists() or final_iteration.is_symlink():
                    backup_root = Path(tempfile.mkdtemp(
                        prefix=f".{final_iteration.name}-",
                        suffix=".skillsmgr-backup",
                        dir=workspace,
                    ))
                    backup_iteration = backup_root / final_iteration.name
                    os.replace(final_iteration, backup_iteration)
                    os.replace(stage_iteration, final_iteration)
                else:
                    os.replace(stage_iteration, final_iteration)
            except BaseException:
                if _restore_backup_if_needed(backup_iteration, final_iteration):
                    preserve_backup = True
                    raise OSError(
                        f"could not replace eval iteration; previous iteration is staged at {backup_iteration}"
                    )
                raise
        finally:
            shutil.rmtree(stage_root, ignore_errors=True)
            if backup_root is not None and not preserve_backup:
                shutil.rmtree(backup_root, ignore_errors=True)
    return {
        "iteration": iteration,
        "workspace": str(final_iteration),
        "written": written,
        "benchmark": scored["benchmark"],
        "runs": scored["runs"],
        "policy": EVAL_POLICY,
    }


def verdict(bench: dict) -> str:
    """What one benchmark says about the skill compared with no skill."""
    variants = bench.get("variants") or {}
    with_rate = (variants.get(DEFAULT_VARIANT) or {}).get("pass_rate")
    without = (variants.get(BASELINE_VARIANT) or {}).get("pass_rate")
    if with_rate is None or without is None:
        return "ungraded"
    if without >= 1.0 and with_rate >= 1.0:
        return "not-needed"
    if with_rate > without:
        return "helps"
    return "no-gain" if with_rate == without else "hurts"


def _scan_skill(skill_dir: Path) -> tuple[float, list[str] | None]:
    """The latest change to the skill's own files, and their names; hidden and cache entries do not count.

    A turned-off ``SKILL.md`` is listed under its usual name, so off and on is no change.  The names
    are ``None`` when the whole skill could not be listed.
    """
    newest = 0.0
    names: set = set()
    unread: list = []
    for folder, directories, files in os.walk(skill_dir, onerror=unread.append):
        directories[:] = [d for d in directories if not d.startswith(".") and d != "__pycache__"]
        for name in (n for n in files if not n.startswith(".")):
            path = os.path.join(folder, name)
            try:
                newest = max(newest, os.lstat(path).st_mtime)
            except OSError:
                continue
            relative = Path(os.path.relpath(path, skill_dir)).as_posix()
            names.add(ACTIVE_DOCUMENT if relative == DISABLED_DOCUMENT else relative)
            if len(names) >= MAX_CHANGE_SCAN_FILES:
                return newest, None
    return newest, None if unread else sorted(names)


def skill_file_names(skill_dir: Path) -> list[str] | None:
    return _scan_skill(skill_dir)[1]


def _files_differ(iteration: Path, names: list[str] | None) -> bool:
    """Was a file added, removed or renamed since the run?  False when either list is unknown."""
    try:
        raw = read_regular_file(iteration / SKILL_FILES_FILENAME, MAX_BENCHMARK_BYTES, follow_symlinks=False)
        recorded = json.loads(raw)["files"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return False
    return names is not None and isinstance(recorded, list) and recorded != names


def _score(variants: dict, variant: str) -> tuple[float | None, int]:
    """One variant's pass rate and graded case count."""
    bucket = variants.get(variant) or {}
    rate = bucket.get("pass_rate")
    return rate if isinstance(rate, (int, float)) else None, int(bucket.get("graded") or 0)


def latest_result(workspace: Path, skill_dir: Path) -> dict | None:
    """The newest recorded iteration, or None when there is none that can be read."""
    number = next_iteration(workspace) - 1
    if number < 1:
        return None
    try:
        raw, info = read_regular_file_with_stat(
            iteration_dir(workspace, number) / BENCHMARK_FILENAME, MAX_BENCHMARK_BYTES, follow_symlinks=False)
        bench = json.loads(raw)
        variants = bench["variants"]
        rate, graded = _score(variants, DEFAULT_VARIANT)
        baseline, baseline_graded = _score(variants, BASELINE_VARIANT)
        said = verdict(bench)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    changed, names = _scan_skill(skill_dir)
    newer = changed > info.st_mtime
    stale = newer or _files_differ(iteration_dir(workspace, number), names)
    return {"iteration": number, "finished": iso(info.st_mtime), "cases": graded,
            "with_skill_pass_rate": rate, "without_skill_pass_rate": baseline,
            "without_skill_cases": baseline_graded, "verdict": said,
            "changed_since": stale, "changed_at": iso(changed) if newer else None}


def eval_report(skill_dir: Path, workspace: Path, name: str, *, runs=None, iteration: int = 1) -> dict:
    """Writes only inside ``workspace``, and only when ``runs`` is given."""
    report = load_cases(skill_dir)
    report["workspace"] = str(workspace)
    if runs is None:
        return report
    blocking = [issue for issue in report["issues"] if issue["level"] == "error"]
    if blocking:
        raise ValueError(f"cannot record eval runs for '{name}': {blocking[0]['message']}")
    if not report["cases"]:
        raise ValueError(f"cannot record eval runs for '{name}': no eval cases found")
    report["recording"] = record_runs(workspace, iteration, report["cases"], runs, skill_file_names(skill_dir))
    return report
