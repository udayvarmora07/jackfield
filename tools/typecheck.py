#!/usr/bin/env python3
"""Gradual type checking for ``skillsmgr`` with a per-file ratchet.

    python3 tools/typecheck.py            # check against typecheck-baseline.json
    python3 tools/typecheck.py --update   # record files that now have fewer errors

mypy (hash-locked in ``requirements-typecheck.txt``) checks the whole package
at the supported floor, Python 3.11. The baseline records how many errors each
file had when the ratchet started. A file may never gain errors, a file that
is not in the baseline must have none, and ``--update`` only lowers counts, so
new code is typed from the start and old code gets cleaner one file at a time.
The baseline also pins the mypy version, because another version reports
different errors.

Exit 0 when nothing got worse, 1 when a file gained errors or the versions
differ, 2 when mypy itself failed. Stdlib only apart from mypy.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "typecheck-baseline.json"
TARGET = "skillsmgr"
PYTHON_FLOOR = "3.11"
_ERROR_RE = re.compile(r"^(?P<path>[^:\n]+\.py):\d+(?::\d+)?: error: ")


class TypecheckError(RuntimeError):
    """mypy could not produce a usable report."""


def mypy_command() -> list[str]:
    return [sys.executable, "-m", "mypy"]


def mypy_version() -> str:
    done = subprocess.run([*mypy_command(), "--version"], capture_output=True, text=True, cwd=ROOT)
    match = re.search(r"mypy (\d+(?:\.\d+)+)", done.stdout)
    if done.returncode != 0 or match is None:
        raise TypecheckError(f"mypy is not installed for {sys.executable}: {done.stderr.strip()}")
    return match.group(1)


def run_mypy() -> str:
    done = subprocess.run(
        [*mypy_command(), TARGET, "--python-version", PYTHON_FLOOR, "--no-error-summary",
         "--no-color-output", "--no-pretty", "--show-error-codes"],
        capture_output=True, text=True, cwd=ROOT)
    # mypy exits 1 when it found errors and 2 when it could not check at all.
    if done.returncode not in (0, 1):
        raise TypecheckError(f"mypy exited {done.returncode}: {(done.stderr or done.stdout)[-2000:]}")
    return done.stdout


def count_errors(output: str) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for line in output.splitlines():
        match = _ERROR_RE.match(line)
        if match:
            counts[match.group("path").replace("\\", "/")] += 1
    return dict(sorted(counts.items()))


def compare(baseline: dict[str, int], current: dict[str, int]) -> tuple[list[str], list[str]]:
    """Return (regressions, improvements) as readable lines."""
    regressions, improvements = [], []
    for path in sorted(set(baseline) | set(current)):
        before, now = baseline.get(path, 0), current.get(path, 0)
        if now > before:
            regressions.append(f"{path}: {now} errors, baseline {before}")
        elif now < before:
            improvements.append(f"{path}: {now} errors, baseline {before}")
    return regressions, improvements


def load_baseline(path: Path | None = None) -> dict:
    path = BASELINE if path is None else path
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != 1 or not isinstance(data.get("files"), dict):
        raise TypecheckError(f"{path}: expected {{version: 1, mypy: ..., files: {{...}}}}")
    if not all(isinstance(v, int) and v > 0 for v in data["files"].values()):
        raise TypecheckError(f"{path}: every recorded count must be a positive integer")
    return data


def lowered(baseline: dict[str, int], current: dict[str, int]) -> dict[str, int]:
    """The baseline with every count that went down lowered; nothing is raised."""
    files = {path: min(count, current.get(path, 0)) for path, count in baseline.items()}
    return {path: count for path, count in sorted(files.items()) if count > 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--update", action="store_true", help="lower the baseline where files improved")
    args = parser.parse_args(argv)
    try:
        data = load_baseline()
        version = mypy_version()
        if version != data.get("mypy"):
            print(f"typecheck: mypy {version} is installed but the baseline was recorded with "
                  f"mypy {data.get('mypy')}; install requirements-typecheck.txt", file=sys.stderr)
            return 1
        current = count_errors(run_mypy())
    except (TypecheckError, OSError, json.JSONDecodeError) as exc:
        print(f"typecheck: {exc}", file=sys.stderr)
        return 2
    regressions, improvements = compare(data["files"], current)
    for line in regressions:
        print(f"REGRESSION {line}")
    for line in improvements:
        print(f"improved   {line}")
    if args.update and improvements:
        data["files"] = lowered(data["files"], current)
        BASELINE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"typecheck: lowered {len(improvements)} baseline counts")
    total = sum(current.values())
    print(f"TYPECHECK: status={'RED' if regressions else 'GREEN'} errors={total} "
          f"baseline={sum(data['files'].values())} files_with_errors={len(current)}")
    if improvements and not args.update:
        print("typecheck: run with --update to lock in the improvement")
    return 1 if regressions else 0


if __name__ == "__main__":
    raise SystemExit(main())
