#!/usr/bin/env python3
"""Run the unittest suite as concurrent shards, for a faster local result.

``python3 -m unittest discover -s tests`` stays the gate (CI and the release
checks run it). This is an opt-in shortcut: the suite is mostly waiting, not
computing, so several processes finish it about three times sooner.

Each shard gets its own temporary root and runs ``test_00_portable_environment``
first, as discovery does. The sum of the shards' counts must equal the
discovered count, so a shard can never silently drop tests.

    python3 tools/parallel_tests.py                  # 4 shards, this interpreter
    python3 tools/parallel_tests.py --python python3.11 --python python3.14
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
SETUP_MODULE = "test_00_portable_environment"
RAN = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)


def partition(modules, shards):
    """Split modules into balanced groups, largest first, by file size."""
    groups = [[0, []] for _ in range(max(1, shards))]
    for path in sorted(modules, key=lambda path: (-path.stat().st_size, path.name)):
        group = min(groups, key=lambda group: group[0])
        group[0] += path.stat().st_size
        group[1].append(path.stem)
    return [names for _, names in groups if names]


def discovered_count(setup_only=False):
    """Count the tests discovery would run, in this interpreter."""
    # `python -m unittest` runs with the repository root importable; a script does not.
    for path in (str(TESTS), str(ROOT)):
        if path not in sys.path:
            sys.path.insert(0, path)
    loader = unittest.TestLoader()
    if setup_only:
        return loader.loadTestsFromName(SETUP_MODULE).countTestCases()
    suite = loader.discover(str(TESTS), top_level_dir=str(TESTS))
    if loader.errors:
        raise SystemExit("test modules failed to import, so the count would be wrong:\n" + "\n".join(loader.errors[:3]))
    return suite.countTestCases()


def start_shard(python, names, base):
    temp = tempfile.mkdtemp(prefix="shard-", dir=base)
    env = dict(os.environ, TMPDIR=temp, TMP=temp, TEMP=temp,
               PYTHONPATH=str(TESTS), PYTHONDONTWRITEBYTECODE="1")
    command = [python, "-m", "unittest", SETUP_MODULE, *names]
    return subprocess.Popen(command, cwd=ROOT, env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def run_interpreter(python, shards, base):
    """Return (ok, tests_run, seconds) for one interpreter."""
    modules = [path for path in TESTS.glob("test_*.py") if path.stem != SETUP_MODULE]
    groups = partition(modules, shards)
    started = time.monotonic()
    processes = [start_shard(python, names, base) for names in groups]
    ok, ran = True, 0
    for number, process in enumerate(processes):
        output = process.communicate()[0]
        counts = RAN.findall(output)
        ran += int(counts[-1]) if counts else 0
        if process.returncode or not counts:
            ok = False
            print(f"--- shard {number} failed (exit {process.returncode}) ---")
            print("\n".join(output.splitlines()[-40:]))
    return ok, ran - discovered_count(setup_only=True) * (len(groups) - 1), time.monotonic() - started


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--python", action="append", help="interpreter to test (repeatable)")
    parser.add_argument("--shards", type=int, default=min(4, max(1, (os.cpu_count() or 2) // 2)),
                        help="concurrent shards per interpreter (default: up to 4)")
    args = parser.parse_args(argv)
    expected = discovered_count()
    failed = False
    with tempfile.TemporaryDirectory(prefix="jackfield-shards-") as base:
        for python in args.python or [sys.executable]:
            ok, ran, seconds = run_interpreter(python, args.shards, base)
            complete = ran == expected
            failed = failed or not ok or not complete
            note = "" if complete else f"  INCOMPLETE: ran {ran} of {expected}"
            print(f"{'OK  ' if ok and complete else 'FAIL'} {python}: {ran} tests, {args.shards} shards, {seconds:.0f}s{note}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
