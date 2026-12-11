#!/usr/bin/env python3
"""A frozen golden set of past fixes, for checking agents before rules change.

Each case is a real fix commit from this repository's history: its parent is
the broken tree, the fix's test files are the hidden tests, ``fail_to_pass``
are the tests that fail on the parent and pass with the fix, and
``pass_to_pass`` are tests in the same modules that pass on both. This is the
SWE-bench shape at this repository's scale.

    python3 tools/factory/golden.py list [--split dev|held-out]
    python3 tools/factory/golden.py verify [--case ID ...]
    python3 tools/factory/golden.py prepare --case ID --out DIR
    python3 tools/factory/golden.py score --case ID --tree DIR
    python3 tools/factory/golden.py mine COMMIT ... [--out FILE]

``prepare`` makes a worktree of the parent with ``ISSUE.md`` and without the
hidden tests; give it to the agent under test. ``score`` copies the hidden
tests into that tree and runs them: ``GOLDEN: case=ID status=RESOLVED`` only
when every fail-to-pass and pass-to-pass test passes. ``verify`` re-proves
every case (fails on the parent, passes on the fix). ``mine`` proposes cases
from commits; a person reviews them before they join the set.

Every fifth case (index 4, 9, ...) is held out. Run the dev split while
changing models, prompts or factory rules; run the held-out split only to
confirm a change, and never adjust anything because of a held-out result.

Stdlib only. Your own working tree is never touched.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
CASES = Path(__file__).resolve().parent / "golden" / "cases.json"
HELD_OUT_EVERY = 5
RUN_TIMEOUT = 900
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_TEST_PATH_RE = re.compile(r"^tests/test_[A-Za-z0-9_]+\.py$")
_CASE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")

# Loads the named test modules, runs them, and prints {test id: outcome} as
# JSON on the last line. A test with any failing subtest counts as failed.
_RUNNER = r"""
import json, sys, unittest
class Result(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.outcomes = {}
    def _set(self, test, outcome):
        key = test.id()
        if self.outcomes.get(key) not in ("fail", "error"):
            self.outcomes[key] = outcome
    def addSuccess(self, test): self._set(test, "pass")
    def addFailure(self, test, err): self.outcomes[test.id()] = "fail"
    def addError(self, test, err): self.outcomes[getattr(test, "id", lambda: str(test))()] = "error"
    def addSkip(self, test, reason): self._set(test, "skip")
    def addExpectedFailure(self, test, err): self._set(test, "pass")
    def addUnexpectedSuccess(self, test): self.outcomes[test.id()] = "fail"
    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.outcomes[test.id()] = "fail"
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
result = Result()
suite.run(result)
print("\n" + json.dumps(result.outcomes, sort_keys=True))
"""


class GoldenError(ValueError):
    """The golden set or a request cannot be used as given."""


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        raise GoldenError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def _module(path: str) -> str:
    return PurePosixPath(path).with_suffix("").as_posix().replace("/", ".")


def run_tests(tree: Path, modules: list[str]) -> dict[str, str]:
    """Run *modules* in *tree*; every test id maps to pass, fail, error or skip."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(tree)}
    try:
        done = subprocess.run([sys.executable, "-c", _RUNNER, *modules], cwd=tree, env=env,
                              capture_output=True, text=True, timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise GoldenError(f"tests did not finish within {RUN_TIMEOUT}s: {' '.join(modules)}") from exc
    lines = done.stdout.strip().splitlines()
    try:
        outcomes = json.loads(lines[-1]) if lines else None
    except json.JSONDecodeError:
        outcomes = None
    if not isinstance(outcomes, dict):
        raise GoldenError(f"the test run printed no result (exit {done.returncode}): {done.stderr[-400:]}")
    return outcomes


class _Worktree:
    """A detached throwaway worktree of *repo* at *commit*."""

    def __init__(self, repo: Path, commit: str):
        self.repo, self.commit = repo, commit
        self._tmp = tempfile.TemporaryDirectory(prefix="jf-golden-")
        self.path = Path(self._tmp.name) / "tree"

    def __enter__(self) -> Path:
        _git(self.repo, "worktree", "add", "--detach", "--quiet", str(self.path), self.commit)
        return self.path

    def __exit__(self, *exc) -> None:
        subprocess.run(["git", "worktree", "remove", "--force", str(self.path)], cwd=self.repo,
                       capture_output=True)
        self._tmp.cleanup()
        subprocess.run(["git", "worktree", "prune"], cwd=self.repo, capture_output=True)


def _overlay_tests(repo: Path, tree: Path, commit: str, tests: list[str]) -> None:
    for path in tests:
        target = tree / path
        target.parent.mkdir(parents=True, exist_ok=True)
        data = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=repo,
                              capture_output=True, check=True).stdout
        target.write_bytes(data)


def load_cases(path: Path = CASES) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GoldenError(f"{path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("cases"), list):
        raise GoldenError(f"{path}: expected {{schema_version: 1, cases: [...]}}")
    seen = set()
    for index, case in enumerate(data["cases"]):
        _check_case(case, index)
        if case["id"] in seen:
            raise GoldenError(f"duplicate case id {case['id']!r}")
        seen.add(case["id"])
    return data["cases"]


def _check_case(case: object, index: int) -> None:
    where = f"case {index}"
    if not isinstance(case, dict):
        raise GoldenError(f"{where}: not an object")
    if not isinstance(case.get("id"), str) or not _CASE_ID_RE.match(case["id"]):
        raise GoldenError(f"{where}: id must be lowercase letters, digits and dashes")
    for key in ("fix", "parent"):
        if not isinstance(case.get(key), str) or not _SHA_RE.match(case[key]):
            raise GoldenError(f"{where}: {key} must be a full commit SHA")
    tests = case.get("tests")
    if not isinstance(tests, list) or not tests or not all(
            isinstance(t, str) and _TEST_PATH_RE.match(t) for t in tests):
        raise GoldenError(f"{where}: tests must be a non-empty list of tests/test_*.py paths")
    for key in ("fail_to_pass", "pass_to_pass"):
        ids = case.get(key)
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise GoldenError(f"{where}: {key} must be a list of test ids")
    if not case["fail_to_pass"]:
        raise GoldenError(f"{where}: fail_to_pass is empty, so the case cannot fail")
    modules = {_module(t) for t in tests}
    for test_id in case["fail_to_pass"] + case["pass_to_pass"]:
        if not any(test_id.startswith(module + ".") for module in modules):
            raise GoldenError(f"{where}: {test_id} is not in the case's test files")
    if not isinstance(case.get("issue"), str) or not case["issue"].strip():
        raise GoldenError(f"{where}: issue text is required")


def split(cases: list[dict], name: str) -> list[dict]:
    held = [case for index, case in enumerate(cases) if index % HELD_OUT_EVERY == HELD_OUT_EVERY - 1]
    if name == "held-out":
        return held
    if name == "dev":
        return [case for case in cases if case not in held]
    raise GoldenError(f"unknown split {name!r}")


def _select(cases: list[dict], ids: list[str] | None) -> list[dict]:
    if not ids:
        return cases
    by_id = {case["id"]: case for case in cases}
    missing = [case_id for case_id in ids if case_id not in by_id]
    if missing:
        raise GoldenError(f"unknown case: {', '.join(missing)}")
    return [by_id[case_id] for case_id in ids]


def _passed(outcomes: dict[str, str], ids: list[str]) -> int:
    return sum(outcomes.get(test_id) == "pass" for test_id in ids)


def score_tree(repo: Path, case: dict, tree: Path) -> dict:
    """Copy the hidden tests into *tree* (in a scratch copy) and run them."""
    with tempfile.TemporaryDirectory(prefix="jf-golden-score-") as scratch:
        work = Path(scratch) / "tree"
        shutil.copytree(tree, work, symlinks=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        _overlay_tests(repo, work, case["fix"], case["tests"])
        outcomes = run_tests(work, sorted({_module(t) for t in case["tests"]}))
    f2p, p2p = _passed(outcomes, case["fail_to_pass"]), _passed(outcomes, case["pass_to_pass"])
    resolved = f2p == len(case["fail_to_pass"]) and p2p == len(case["pass_to_pass"])
    return {"case": case["id"], "status": "RESOLVED" if resolved else "UNRESOLVED",
            "f2p": f"{f2p}/{len(case['fail_to_pass'])}", "p2p": f"{p2p}/{len(case['pass_to_pass'])}"}


def verify_case(repo: Path, case: dict) -> list[str]:
    """Problems with *case*: each fail-to-pass test must fail on the parent and pass on the fix."""
    problems = []
    if _git(repo, "rev-parse", f"{case['fix']}^").strip() != case["parent"]:
        problems.append("parent is not the fix's first parent")
    modules = sorted({_module(t) for t in case["tests"]})
    with _Worktree(repo, case["parent"]) as tree:
        _overlay_tests(repo, tree, case["fix"], case["tests"])
        before = run_tests(tree, modules)
    with _Worktree(repo, case["fix"]) as tree:
        after = run_tests(tree, modules)
    for test_id in case["fail_to_pass"]:
        if before.get(test_id) == "pass":
            problems.append(f"{test_id} passes without the fix")
        if after.get(test_id) != "pass":
            problems.append(f"{test_id} does not pass with the fix ({after.get(test_id, 'missing')})")
    for test_id in case["pass_to_pass"]:
        if before.get(test_id) != "pass" or after.get(test_id) != "pass":
            problems.append(f"{test_id} is not passing on both sides")
    return problems


def mine(repo: Path, commit: str, *, pass_to_pass_limit: int = 20) -> dict:
    """Propose a case from *commit*; raises GoldenError when it cannot be one."""
    fix = _git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}").strip()
    parents = _git(repo, "rev-list", "--parents", "-n", "1", fix).split()[1:]
    if len(parents) != 1:
        raise GoldenError(f"{commit}: merge or root commit")
    changed = [p for p in _git(repo, "diff", "--name-only", "--no-renames", parents[0], fix).splitlines() if p]
    tests = sorted(p for p in changed if _TEST_PATH_RE.match(p))
    if not tests:
        raise GoldenError(f"{commit}: changes no tests/test_*.py file")
    if not any(p.startswith("skillsmgr/") for p in changed):
        raise GoldenError(f"{commit}: changes nothing under skillsmgr/")
    modules = sorted({_module(t) for t in tests})
    with _Worktree(repo, parents[0]) as tree:
        _overlay_tests(repo, tree, fix, tests)
        before = run_tests(tree, modules)
    with _Worktree(repo, fix) as tree:
        after = run_tests(tree, modules)
    fail_to_pass = sorted(t for t, outcome in after.items() if outcome == "pass" and before.get(t) in ("fail", "error"))
    if not fail_to_pass:
        raise GoldenError(f"{commit}: no test fails without the fix")
    pass_to_pass = sorted(t for t, outcome in after.items() if outcome == "pass" and before.get(t) == "pass")
    subject, _, body = _git(repo, "log", "-1", "--format=%s%n%b", fix).partition("\n")
    body = "\n".join(line for line in body.splitlines()
                     if not line.lower().startswith(("co-authored-by:", "signed-off-by:"))).strip()
    return {
        "id": re.sub(r"[^a-z0-9]+", "-", subject.split(":", 1)[-1].lower()).strip("-")[:48].strip("-"),
        "fix": fix, "parent": parents[0], "tests": tests,
        "fail_to_pass": fail_to_pass, "pass_to_pass": pass_to_pass[:pass_to_pass_limit],
        "issue": (subject + "\n\n" + body).strip(),
    }


def prepare(repo: Path, case: dict, out: Path) -> None:
    if out.exists():
        raise GoldenError(f"{out} already exists")
    _git(repo, "worktree", "add", "--detach", "--quiet", str(out), case["parent"])
    (out / "ISSUE.md").write_text(case["issue"].rstrip() + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=Path, default=CASES)
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list")
    listing.add_argument("--split", choices=("dev", "held-out"))
    check = sub.add_parser("verify")
    check.add_argument("--case", action="append")
    prep = sub.add_parser("prepare")
    prep.add_argument("--case", required=True)
    prep.add_argument("--out", type=Path, required=True)
    scoring = sub.add_parser("score")
    scoring.add_argument("--case", required=True)
    scoring.add_argument("--tree", type=Path, required=True)
    mining = sub.add_parser("mine")
    mining.add_argument("commits", nargs="+")
    mining.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "mine":
            found = []
            for commit in args.commits:
                try:
                    found.append(mine(ROOT, commit))
                    print(f"mined {commit}: {len(found[-1]['fail_to_pass'])} fail-to-pass", file=sys.stderr)
                except GoldenError as exc:
                    print(f"skip {exc}", file=sys.stderr)
            text = json.dumps({"schema_version": 1, "cases": found}, indent=2) + "\n"
            if args.out:
                args.out.write_text(text, encoding="utf-8")
            else:
                print(text, end="")
            return 0
        cases = load_cases(args.cases)
        if args.command == "list":
            chosen = split(cases, args.split) if args.split else cases
            held = {c["id"] for c in split(cases, "held-out")}
            for case in chosen:
                print(f"{case['id']}\t{'held-out' if case['id'] in held else 'dev'}\t{case['fix'][:12]}"
                      f"\t{len(case['fail_to_pass'])} f2p")
            return 0
        if args.command == "verify":
            failed = 0
            for case in _select(cases, args.case):
                problems = verify_case(ROOT, case)
                failed += bool(problems)
                print(f"GOLDEN-VERIFY: case={case['id']} status={'BROKEN' if problems else 'OK'}"
                      + "".join(f"\n  - {p}" for p in problems), flush=True)
            return 1 if failed else 0
        case = _select(cases, [args.case])[0]
        if args.command == "prepare":
            prepare(ROOT, case, args.out)
            print(f"prepared {args.out} at {case['parent'][:12]}; the task is in ISSUE.md")
            return 0
        report = score_tree(ROOT, case, args.tree)
        print(f"GOLDEN: case={report['case']} status={report['status']} f2p={report['f2p']} p2p={report['p2p']}")
        return 0 if report["status"] == "RESOLVED" else 1
    except GoldenError as exc:
        print(f"golden: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
