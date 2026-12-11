#!/usr/bin/env python3
"""Prove that a test fails without the change it is meant to cover.

    python3 tools/factory/prove.py BASE --test PATH [--test PATH ...] -- COMMAND ...

In a throwaway worktree of HEAD, COMMAND must first pass. Then every file
changed since BASE other than the named tests is put back to its BASE version
and COMMAND runs again. Passing again means the test does not test the change. Your own working tree is never
touched. The idea is from addyosmani/factory (MIT).

``PROOF: status=PROVEN`` exits 0, ``status=VACUOUS`` exits 1 and
``status=MISCONFIGURED`` exits 2.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import posixpath
import subprocess
import sys
import tempfile


def _git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], cwd=repo, input=data, capture_output=True, check=True).stdout


def changed_files(repo: Path, base: str) -> list[str]:
    raw = _git(repo, "diff", "--name-only", "--no-renames", "-z", base, "HEAD", "--")
    return [name for name in raw.decode("utf-8", "surrogateescape").split("\0") if name]


def _is_test(name: str, tests: list[str]) -> bool:
    return any(name == test or name.startswith(test.rstrip("/") + "/") for test in tests)


def _unmatched(tests: list[str], changed: list[str]) -> list[str]:
    return [test for test in tests if not any(_is_test(name, [test]) for name in changed)]


def _result(status: str, detail: str) -> int:
    print(f"PROOF: status={status} {detail}", flush=True)
    return {"PROVEN": 0, "VACUOUS": 1}.get(status, 2)


def _run_without_change(repo: Path, tree: Path, base: str, reverted: list[str], command: list[str]) -> int:
    patch = _git(repo, "diff", "--binary", "--no-renames", base, "HEAD", "--", *reverted)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    # A mistyped test name fails with or without the change, so it must pass first.
    if subprocess.run(command, cwd=tree, env=env).returncode != 0:
        return _result("MISCONFIGURED", "reason=command-fails-with-the-change")
    _git(tree, "apply", "--reverse", "--whitespace=nowarn", "-", data=patch)
    code = subprocess.run(command, cwd=tree, env=env).returncode
    if code == 0:
        return _result("VACUOUS", "the command passed with the change removed")
    return _result("PROVEN", f"the command failed (exit {code}) with the change removed")


def prove(repo: Path, base: str, tests: list[str], command: list[str]) -> int:
    try:
        _git(repo, "rev-parse", "--verify", f"{base}^{{commit}}")
        changed = changed_files(repo, base)
    except subprocess.CalledProcessError:
        return _result("MISCONFIGURED", f"reason=cannot-read-base base={base}")
    tests = [posixpath.normpath(test.replace(os.sep, "/")) for test in tests]
    if _unmatched(tests, changed):
        return _result("MISCONFIGURED", f"reason=test-path-not-in-the-change paths={','.join(_unmatched(tests, changed))}")
    reverted = [name for name in changed if not _is_test(name, tests)]
    if not reverted:
        return _result("MISCONFIGURED", "reason=nothing-to-remove")
    with tempfile.TemporaryDirectory(prefix="jackfield-proof-") as temporary:
        tree = Path(temporary) / "tree"
        _git(repo, "worktree", "add", "--quiet", "--detach", str(tree), "HEAD")
        try:
            return _run_without_change(repo, tree, base, reverted, command)
        except subprocess.CalledProcessError:
            return _result("MISCONFIGURED", "reason=could-not-remove-the-change")
        except OSError as exc:
            return _result("MISCONFIGURED", f"reason=command-cannot-start error={exc.strerror}")
        finally:
            _git(repo, "worktree", "remove", "--force", str(tree))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], usage="prove.py BASE --test PATH [--test PATH ...] -- COMMAND ...")
    parser.add_argument("base", help="commit the change started from")
    parser.add_argument("--test", action="append", required=True, help="test file or directory to keep")
    # Split by hand: argparse.REMAINDER after a positional also swallows --test.
    argv = sys.argv[1:] if argv is None else argv
    cut = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:cut])
    command = argv[cut + 1:]
    if not command:
        parser.error("give the test command after --")
    return prove(Path.cwd(), args.base, args.test, command)


if __name__ == "__main__":
    sys.exit(main())
