#!/usr/bin/env python3
"""Run mutmut on one security-relevant module and report what survived.

    python3 tools/mutation.py MODULE --out DIR [--time-limit SECONDS]

MODULE is one of the modules in ``MODULES``. mutmut comes from the
hash-locked ``requirements-mutation.txt`` and must be importable by the
Python running this script. The run happens in a scratch copy of the tracked
files, with a private temporary directory, so the checkout is never touched
and no ``setup.cfg`` or ``mutants/`` appears in it.

The report is ``DIR/MODULE.json`` (mutmut's counts, the surviving mutant
names and whether the run finished) plus a Markdown summary on stdout. A
surviving mutant is a change to the code that no test noticed: read it with
``mutmut show NAME`` in a local run and either add a test or record why the
change is harmless. Exit 0 when mutmut ran, even with survivors; 1 when it
could not run (for example, the unmutated tests failed).

Weekly CI runs it; it never gates a pull request. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
#: The modules the setup pack scoped first: filesystem containment, the web
#: boundary, agent scopes and the store.
MODULES = ("path_safety", "web_security", "scopes", "store")
#: Tests that inspect the package's source text rather than its behaviour.
#: mutmut rewrites the mutated module with trampolines and renamed copies of
#: every function, so these cannot pass inside a mutation run; they still run
#: in every ordinary test run.
SOURCE_SHAPE_TESTS = (
    "tests/test_wrong_typed_input.py::EveryJsonReadTests::test_too_deep_nesting_is_handled_wherever_json_is_read",
    "tests/test_docs_consistency.py::DocumentationConsistencyTests::test_repository_docs_match_current_source_contracts",
)
STAT_KEYS = ("killed", "survived", "total", "no_tests", "skipped", "suspicious", "timeout", "segfault")


class MutationError(RuntimeError):
    """mutmut could not produce a result."""


def mutmut_command() -> list[str]:
    return [sys.executable, "-m", "mutmut"]


def tracked_files(repo: Path) -> list[str]:
    raw = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True, check=True).stdout
    return [name for name in raw.decode("utf-8", "surrogateescape").split("\0") if name]


def mutmut_config(module: str, top_level: list[str]) -> str:
    if module not in MODULES:
        raise MutationError(f"unknown module {module!r}; choose one of {', '.join(MODULES)}")
    # Tests read docs, workflows and root scripts, so the copy mutmut runs in
    # carries every tracked top-level entry, not only the package and tests.
    extra = sorted(set(top_level) - {"skillsmgr", "tests"})
    lines = [
        "[mutmut]",
        "source_paths=skillsmgr/",
        f"only_mutate=skillsmgr/{module}.py",
        "pytest_add_cli_args_test_selection=tests/",
        "pytest_add_cli_args=-q",
        "  -p no:cacheprovider",
        *(f"  --deselect={test}" for test in SOURCE_SHAPE_TESTS),
        "also_copy=",
        *(f"  {entry}" for entry in extra),
    ]
    return "\n".join(lines) + "\n"


def _copy_tree(repo: Path, work: Path) -> list[str]:
    files = tracked_files(repo)
    for name in files:
        source = repo / name
        if not source.is_file():
            continue  # deleted in the working tree, or a submodule
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target, follow_symlinks=False)
    return sorted({name.split("/", 1)[0] for name in files})


def _run(command: list[str], cwd: Path, env: dict, timeout: float | None) -> tuple[int | None, str]:
    """Run *command* in its own process group; ``None`` as the code means it timed out."""
    kwargs = {"start_new_session": True} if os.name == "posix" else {}
    process = subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, errors="replace", **kwargs)
    try:
        output, _ = process.communicate(timeout=timeout)
        return process.returncode, output
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        output, _ = process.communicate()
        return None, output


def run_module(repo: Path, module: str, *, time_limit: float | None) -> dict:
    with tempfile.TemporaryDirectory(prefix="jf-mutation-") as scratch:
        base = Path(scratch)
        work, private_tmp = base / "work", base / "tmp"
        work.mkdir()
        private_tmp.mkdir(mode=0o700)
        top_level = _copy_tree(repo, work)
        (work / "setup.cfg").write_text(mutmut_config(module, top_level), encoding="utf-8")
        env = {**os.environ, "TMPDIR": str(private_tmp), "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("SNECK_DATA", None)
        env.pop("JACKFIELD_DATA", None)
        code, output = _run([*mutmut_command(), "run"], work, env, time_limit)
        finished = code == 0
        if code not in (0, None):
            raise MutationError(f"mutmut run exited {code}:\n{output[-2000:]}")
        _run([*mutmut_command(), "export-cicd-stats"], work, env, 600)
        stats_path = work / "mutants" / "mutmut-cicd-stats.json"
        try:
            raw = json.loads(stats_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MutationError(f"mutmut wrote no statistics: {exc}\n{output[-2000:]}") from exc
        _code, listing = _run([*mutmut_command(), "results"], work, env, 600)
    stats = {key: int(raw.get(key, 0)) for key in STAT_KEYS}
    survivors = sorted({line.split(":", 1)[0].strip() for line in listing.splitlines()
                        if line.rstrip().endswith(": survived")})
    return {"module": module, "finished": finished, "stats": stats, "survivors": survivors}


def summary(report: dict) -> str:
    stats = report["stats"]
    tested = stats["killed"] + stats["survived"]
    score = f"{100 * stats['killed'] / tested:.1f}%" if tested else "n/a"
    lines = [
        f"### Mutation testing: `skillsmgr/{report['module']}.py`",
        "",
        f"Killed {stats['killed']} of {tested} tested mutants ({score}); "
        f"{stats['survived']} survived, {stats['no_tests']} reached by no test, "
        f"{stats['timeout']} timed out, of {stats['total']} generated.",
    ]
    if not report["finished"]:
        lines.append("")
        lines.append("**The run hit its time limit; the counts cover only the mutants it reached.**")
    if report["survivors"]:
        lines += ["", "Survivors (read each with `mutmut show NAME` in a local run):", ""]
        lines += [f"- `{name}`" for name in report["survivors"][:200]]
        if len(report["survivors"]) > 200:
            lines.append(f"- ... and {len(report['survivors']) - 200} more in the JSON report")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("module", choices=MODULES)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--time-limit", type=float, default=None,
                        help="stop mutmut after this many seconds and report what it reached")
    args = parser.parse_args(argv)
    try:
        report = run_module(ROOT, args.module, time_limit=args.time_limit)
    except (MutationError, OSError, subprocess.CalledProcessError) as exc:
        print(f"mutation: {exc}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{args.module}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    text = summary(report)
    print(text, end="")
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as handle:
            handle.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
