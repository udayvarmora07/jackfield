#!/usr/bin/env python3
"""Run local unittest shards for faster development feedback.

Each target interpreter performs its own discovery. Shards import the portable
setup first and receive separate temporary roots. Their collected test-ID
multiset must match discovery after repeated setup tests are accounted for.
The audit checks collection. Use ordinary discovery for execution order and
interactions across modules. Class or module setup skips can prevent collected
tests from running. Each interpreter run has a deadline (``--timeout``), so a
hung shard fails the run instead of blocking it.

    python3 tools/parallel_tests.py
    python3 tools/parallel_tests.py --python python3.11 --python python3.14
"""
from __future__ import annotations

import argparse
from collections import Counter, deque
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
SETUP_MODULE = "test_00_portable_environment"


def partition(modules, shards):
    """Split modules into balanced groups, largest first, by file size."""
    groups = [[0, []] for _ in range(max(1, shards))]
    for path in sorted(modules, key=lambda path: (-path.stat().st_size, path.name)):
        group = min(groups, key=lambda group: group[0])
        group[0] += path.stat().st_size
        group[1].append(path.stem)
    return [names for _, names in groups if names]


def test_ids(suite):
    """Flatten a loaded suite without consuming it, retaining duplicates."""
    ids = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            ids.extend(test_ids(item))
        else:
            ids.append(item.id())
    return ids


def audit_ids(expected, setup, shard_ids):
    """Return missing and extra IDs, including incorrect setup repetitions."""
    expected = Counter(expected)
    for _ in range(max(0, len(shard_ids) - 1)):
        expected.update(setup)
    observed = sum((Counter(ids) for ids in shard_ids), Counter())
    return expected - observed, observed - expected


def child(mode, report, names):
    # Match unittest's root import path and import the portability module first.
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(TESTS))
    loader = unittest.TestLoader()
    if mode == "discover":
        suite = loader.discover(str(TESTS), top_level_dir=str(TESTS))
        setup = unittest.TestLoader().loadTestsFromName(SETUP_MODULE)
        result = {"ids": test_ids(suite), "setup": test_ids(setup)}
    else:
        suite = loader.loadTestsFromNames([SETUP_MODULE, *names])
        result = {"ids": test_ids(suite)}
    if loader.errors:
        print("Test collection failed:\n" + "\n".join(loader.errors), file=sys.stderr)
        return 1
    Path(report).write_text(json.dumps(result), encoding="utf-8")
    if mode == "run":
        started = time.monotonic()
        outcome = unittest.TextTestRunner(verbosity=1).run(suite)
        result.update(ran=outcome.testsRun, skipped=len(outcome.skipped), seconds=time.monotonic() - started)
        Path(report).write_text(json.dumps(result), encoding="utf-8")
        return 0 if outcome.wasSuccessful() else 1
    return 0


def start_child(python, mode, names, base):
    temp = Path(tempfile.mkdtemp(prefix=mode + "-", dir=base))
    report = temp / "ids.json"
    env = dict(os.environ, TMPDIR=str(temp), TMP=str(temp), TEMP=str(temp),
               PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8:backslashreplace")
    command = [python, str(Path(__file__).resolve()), "--_child", mode, str(report), *names]
    # Independent log files let every shard keep running while the parent waits
    # for another. A worker can block if its stdout pipe fills before it is read.
    with report.with_suffix(".log").open("wb") as log:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    return process, report


def stop(process):
    """Stop a child that is still running; wait so its files can be removed."""
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def read_child(process, report, label, deadline=None):
    timed_out = False
    try:
        process.wait(timeout=None if deadline is None else max(0.0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        stop(process)
        timed_out = True
    if timed_out or process.returncode:
        reason = "timed out and was stopped" if timed_out else f"exit {process.returncode}"
        print(f"--- {label} failed ({reason}) ---")
        with report.with_suffix(".log").open(encoding="utf-8", errors="replace") as log:
            print("".join(deque(log, maxlen=40)), end="")
    if timed_out:
        return False, None
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
        if not isinstance(data.get("ids"), list) or not all(isinstance(i, str) for i in data["ids"]):
            raise ValueError("invalid ID report")
    except (OSError, ValueError, AttributeError) as exc:
        print(f"--- {label}: cannot read ID report: {exc} ---")
        return False, None
    return process.returncode == 0, data


def run_interpreter(python, shards, base, timeout=None):
    """Return (success, discovered count, elapsed seconds) for one interpreter."""
    started = time.monotonic()
    deadline = None if timeout is None else started + timeout
    process, report = start_child(python, "discover", [], base)
    try:
        ok, discovery = read_child(process, report, "discovery", deadline)
    finally:
        stop(process)  # Ctrl-C while waiting must not leave discovery running.
    if not ok or not discovery or not isinstance(discovery.get("setup"), list):
        return False, 0, time.monotonic() - started
    modules = [path for path in TESTS.glob("test_*.py") if path.stem != SETUP_MODULE]
    groups = partition(modules, shards) or [[]]
    processes = []
    collected = []
    ran = skipped = 0
    try:
        for names in groups:
            processes.append(start_child(python, "run", names, base))
        for number, (process, report) in enumerate(processes):
            shard_ok, data = read_child(process, report, f"shard {number}", deadline)
            ok = ok and shard_ok
            collected.append(data["ids"] if data else [])
            if data and isinstance(data.get("ran"), int) and isinstance(data.get("skipped"), int):
                ran += data["ran"]
                skipped += data["skipped"]
                if isinstance(data.get("seconds"), (int, float)):
                    print(f"Shard {number}: {data['ran']} tests, {data['skipped']} skips, {data['seconds']:.1f}s")
            else:
                ok = False
    finally:
        for process, _ in processes:
            stop(process)
    for number, ids in enumerate(collected):
        absent = Counter(discovery["setup"]) - Counter(ids)
        if absent:
            ok = False
            print(f"shard {number} missing setup test IDs: {dict(absent)}")
    missing, extra = audit_ids(discovery["ids"], discovery["setup"], collected)
    if missing or extra:
        ok = False
        for label, diff in (("missing", missing), ("extra", extra)):
            if diff:
                print(f"{label} test IDs ({sum(diff.values())}):")
                for name, count in sorted(diff.items())[:20]:
                    print(f"  {name} (count {count})")
    print(f"Shard executions: {ran} tests, {skipped} skips (includes repeated setup tests)")
    return ok, len(discovery["ids"]), time.monotonic() - started


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--_child":
        return child(argv[1], argv[2], argv[3:])
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--python", action="append", help="interpreter to test (repeatable)")
    parser.add_argument("--shards", type=int, default=min(4, max(1, (os.cpu_count() or 2) // 2)),
                        help="concurrent shards per interpreter (default: up to 4)")
    parser.add_argument("--timeout", type=float, default=1800,
                        help="seconds allowed per interpreter before its shards are stopped (default: 1800)")
    args = parser.parse_args(argv)
    if args.shards < 1:
        parser.error("--shards must be positive")
    if not args.timeout > 0:
        parser.error("--timeout must be positive")
    failed = False
    with tempfile.TemporaryDirectory(prefix="jackfield-shards-") as base:
        for python in args.python or [sys.executable]:
            try:
                ok, count, seconds = run_interpreter(python, args.shards, base, args.timeout)
            except OSError as exc:
                print(f"FAIL {python}: {exc}")
                failed = True
                continue
            failed = failed or not ok
            print(f"{'OK  ' if ok else 'FAIL'} {python}: {count} discovered tests, {args.shards} shards, {seconds:.0f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
