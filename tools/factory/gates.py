#!/usr/bin/env python3
"""Run the repository's gates and print one verdict line.

    python3 tools/factory/gates.py fast|full|deep [--out DIR]

fast: static checks and smoke tests (about a minute).
full: fast, the unit tests on this interpreter, the browser harness and the browser suite.
deep: full, and the unit tests on every other supported interpreter.

CI also builds the package (check_package_data.py), runs the Hurl HTTP contracts and
the security checks, and uses three operating systems; no level here does.

The last line is ``FACTORY_GATES: level=... status=GREEN|RED|MISCONFIGURED ...``.
Exit status is 0 for GREEN, 1 for RED and 2 for MISCONFIGURED: a required gate
that cannot run is never reported as passing.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[2]
SUPPORTED = ("3.11", "3.12", "3.13", "3.14")
SCRIPTS = (
    ("docs", ("check_docs.py",)),
    ("complexity", ("check_complexity.py",)),
    ("tokens", ("check_design_tokens.py",)),
    ("ai-evidence", ("tools/verify_ai.py", "--evidence")),
    ("smoke-store", ("smoke_store.py",)),
    ("smoke-web", ("smoke_web.py",)),
)
SYNTAX = (
    "import ast, subprocess, pathlib\n"
    "for name in subprocess.check_output(['git', 'ls-files', '*.py'], text=True).split():\n"
    "    ast.parse(pathlib.Path(name).read_bytes(), name)\n"
)


def _python_for(version: str) -> str | None:
    """Return an interpreter for ``version``, or None when none is installed."""
    found = shutil.which(f"python{version}")
    if found or not shutil.which("uv"):
        return found
    result = subprocess.run(["uv", "python", "find", version], capture_output=True, text=True)
    return result.stdout.strip() or None if result.returncode == 0 else None


def _lint_gate(repo: Path) -> tuple[list[str] | None, dict[str, str], str]:
    """Ruff at the version CI pins, so the two cannot disagree."""
    pinned = re.search(r'ruff-action.*?version: "([0-9.]+)"', (repo / ".github/workflows/ci.yml").read_text(encoding="utf-8"), re.S)
    if not pinned or not shutil.which("uvx"):
        return None, {}, "uvx or CI's Ruff version is missing"
    return ["uvx", f"ruff@{pinned.group(1)}", "check", "--no-cache"], {}, ""


def _browser_gate(out: Path, repo: Path) -> tuple[list[str] | None, dict[str, str], str]:
    modules = os.environ.get("NODE_PATH") or str(repo / "tools" / "e2e_deps" / "node_modules")
    if not shutil.which("node") or not Path(modules, "playwright").is_dir():
        return None, {}, "node or Playwright is missing (set NODE_PATH)"
    evidence = out / "browser"
    evidence.mkdir(mode=0o700, exist_ok=True)
    command = [sys.executable, "tools/e2e_v2/run.py", "--output-dir", str(evidence.resolve())]
    return command, {"NODE_PATH": modules}, ""


def plan(level: str, out: Path, repo: Path = REPO) -> list[tuple[str, list[str] | None, dict[str, str], str]]:
    """List ``(name, command, extra environment, why it cannot run)``."""
    steps = [(name, [sys.executable, *args], {}, "") for name, args in SCRIPTS]
    steps.insert(0, ("syntax", [sys.executable, "-c", SYNTAX], {}, ""))
    steps.insert(1, ("lint", *_lint_gate(repo)))
    if level == "fast":
        return steps
    unit = ["-m", "unittest", "discover", "-s", "tests"]
    current = "%d.%d" % sys.version_info[:2]
    steps.append((f"unit-{current}", [sys.executable, *unit], {}, ""))
    steps.append(("harness", [sys.executable, "browser_harness.py"], {}, ""))
    steps.append(("browser", *_browser_gate(out, repo)))
    if level == "deep":
        for version in (item for item in SUPPORTED if item != current):
            python = _python_for(version)
            missing = "" if python else f"no Python {version} interpreter"
            steps.append((f"unit-{version}", [python, *unit] if python else None, {}, missing))
    return steps


def run_step(name: str, command: list[str], extra: dict[str, str], out: Path, repo: Path) -> bool:
    env = {**os.environ, **extra, "PYTHONDONTWRITEBYTECODE": "1"}
    start = time.monotonic()
    log = out / f"{name}.log"
    with log.open("w", encoding="utf-8") as handle:
        code = subprocess.run(command, cwd=repo, env=env, stdout=handle, stderr=subprocess.STDOUT).returncode
    verdict = "pass" if code == 0 else f"FAIL (exit {code}, see {log})"
    print(f"{name}: {verdict} in {time.monotonic() - start:.0f}s", flush=True)
    return code == 0


def verdict_line(level: str, passed: int, failing: list[str], blocked: list[str]) -> tuple[str, int]:
    status, code = ("MISCONFIGURED", 2) if blocked else ("GREEN", 0)
    if failing:
        status, code = "RED", 1
    line = (f"FACTORY_GATES: level={level} status={status} passed={passed} failed={len(failing)} "
            f"failing={','.join(failing) or 'none'} misconfigured={','.join(blocked) or 'none'}")
    return line, code


def run(level: str, out: Path, repo: Path = REPO) -> int:
    passed, failing, blocked = 0, [], []
    for name, command, extra, why in plan(level, out, repo):
        if command is None:
            print(f"{name}: cannot run, {why}", flush=True)
            blocked.append(name)
        elif run_step(name, command, extra, out, repo):
            passed += 1
        else:
            failing.append(name)
    line, code = verdict_line(level, passed, failing, blocked)
    print(line, flush=True)
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("level", choices=("fast", "full", "deep"))
    parser.add_argument("--out", type=Path, help="directory for logs (default: a new private one)")
    args = parser.parse_args(argv)
    out = args.out or Path(tempfile.mkdtemp(prefix="jackfield-gates-"))
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    print(f"logs: {out}", flush=True)
    return run(args.level, out)


if __name__ == "__main__":
    sys.exit(main())
