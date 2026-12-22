#!/usr/bin/env python3
"""Paired wall and process-CPU timing for the speed work (docs/52 method).

Every sample runs in a fresh process against one disposable fixture root with
its own HOME and data directory. ``compare`` alternates the frozen old tree and
the working tree each round and reports medians, spreads and paired changes.

Usage::

    python3 benchmarks/speed_bench.py sample --tree TREE --root ROOT \
        --cases list-cold,list-warm,scopes-cold,scopes-warm,stats-cold,stats-warm
    python3 benchmarks/speed_bench.py compare --old OLD --new NEW --root ROOT \
        --rounds 7 --cases list-warm,scopes-warm
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import statistics
import subprocess  # nosec B404 - benchmark driver runs this script with fixed argv.
import sys
import threading
import time
from pathlib import Path

LIST_PATH = "/api/skills?scope=all&body=0&slim=1"
CASES = (
    "list-cold", "list-warm",
    "scopes-cold", "scopes-warm",
    "stats-cold", "stats-warm",
    "archive-preview",
)
_STAMP = re.compile(rb'"observed_at":\s*"[^"]*"')


def _environ(root: Path, tree: Path) -> None:
    os.environ["HOME"] = str(root / "home")
    os.environ["SNECK_DATA"] = os.environ["JACKFIELD_DATA"] = os.environ["SKILLS_MANAGER_DATA"] = str(root / "data")
    os.environ["XDG_DATA_HOME"] = str(root / "xdg")
    os.environ["XDG_CONFIG_HOME"] = str(root / "xdg-config")
    os.environ["CODEX_HOME"] = str(root / "home" / ".codex")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.chdir(root / "cwd")
    sys.path.insert(0, str(tree))


def _server(root: Path):
    from skillsmgr.store import Store
    from skillsmgr.webapp import WebAppServer

    store = Store(data_dir=str(root / "data"))
    store.init_db()
    store.resync()
    server = WebAppServer(store, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return store, server


def _get(server, path: str) -> bytes:
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=180)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        body = response.read()
        if response.status != 200:
            raise RuntimeError(f"GET {path}: {response.status} {body[:200]!r}")
        return body
    finally:
        conn.close()


def _put(server, path: str, body: bytes) -> bytes:
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=180)
    try:
        conn.request("PUT", path, body=body, headers={
            "Content-Type": "application/octet-stream", "Content-Length": str(len(body)),
        })
        response = conn.getresponse()
        data = response.read()
        if response.status != 200:
            raise RuntimeError(f"PUT {path}: {response.status} {data[:200]!r}")
        return data
    finally:
        conn.close()


def _digest(body: bytes) -> str:
    return hashlib.sha256(_STAMP.sub(b'"observed_at":"<now>"', body)).hexdigest()[:16]


def _timed(call):
    wall = time.perf_counter_ns()
    cpu = time.process_time_ns()
    try:
        body = call()
        return (time.perf_counter_ns() - wall) / 1e6, (time.process_time_ns() - cpu) / 1e6, body
    except Exception:
        raise


def sample(tree: Path, root: Path, cases: list[str], archive: Path | None) -> dict:
    _environ(root, tree)
    from skillsmgr import document_cache

    started = time.perf_counter_ns()
    _store, server = _server(root)
    init_ms = (time.perf_counter_ns() - started) / 1e6
    archive_body = archive.read_bytes() if archive else None
    results = {}
    warmed: set[str] = set()
    try:
        for case in cases:
            endpoint, _, kind = case.partition("-")
            if endpoint == "archive":
                if archive_body is None:
                    raise RuntimeError("archive-preview needs --archive")
                document_cache.clear_document_cache()
                path = "/api/import?filename=archive.tar.gz&preview=1"
                wall, cpu, body = _timed(lambda: _put(server, path, archive_body))
                results[case] = {
                    "wall_ms": round(wall, 2), "cpu_ms": round(cpu, 2),
                    "bytes": len(body), "digest": _digest(body),
                }
                continue
            path = {"list": LIST_PATH, "scopes": "/api/scopes", "stats": "/api/stats"}.get(endpoint)
            if path is None or kind not in ("cold", "warm"):
                raise RuntimeError(f"unknown case {case}")
            if kind == "cold":
                document_cache.clear_document_cache()
            elif endpoint not in warmed:
                document_cache.clear_document_cache()
                _get(server, path)
            warmed.add(endpoint)
            wall, cpu, body = _timed(lambda: _get(server, path))
            results[case] = {
                "wall_ms": round(wall, 2), "cpu_ms": round(cpu, 2),
                "bytes": len(body), "digest": _digest(body),
            }
    finally:
        server.shutdown()
    try:
        import skillsmgr
        source = str(Path(skillsmgr.__file__).resolve().relative_to(tree.resolve()))
    except (ImportError, ValueError):
        source = "unknown"
    return {
        "tree": str(tree.resolve()), "source": source, "root": str(root.resolve()),
        "init_ms": round(init_ms, 2), "load": [round(x, 2) for x in os.getloadavg()],
        "cases": results,
    }


def run_child(tree: Path, root: Path, cases: list[str], archive: Path | None) -> dict:
    command = [
        sys.executable, str(Path(__file__).resolve()), "sample",
        "--tree", str(tree), "--root", str(root), "--cases", ",".join(cases),
    ]
    if archive is not None:
        command.extend(["--archive", str(archive)])
    result = subprocess.run(command, capture_output=True, text=True, check=False)  # nosec B603 - fixed argv, no shell.
    if result.returncode:
        raise RuntimeError(f"sample failed ({tree}):\n{result.stderr}\n{result.stdout}")
    return json.loads(result.stdout)


def _summary(values: list[float]) -> dict:
    ordered = sorted(values)
    return {
        "median": round(statistics.median(ordered), 2),
        "min": round(ordered[0], 2),
        "max": round(ordered[-1], 2),
    }


def compare(args) -> None:
    old = Path(args.old).resolve()
    new = Path(args.new).resolve()
    root = Path(args.root).resolve()
    cases = [case.strip() for case in args.cases.split(",") if case.strip()]
    archive = Path(args.archive).resolve() if args.archive else None
    rounds = []
    for index in range(args.rounds):
        order = [("old", old), ("new", new)] if index % 2 == 0 else [("new", new), ("old", old)]
        pair = {}
        for name, tree in order:
            pair[name] = run_child(tree, root, cases, archive)
        rounds.append(pair)
    summary = {}
    for case in cases:
        old_wall = [r["old"]["cases"][case]["wall_ms"] for r in rounds]
        new_wall = [r["new"]["cases"][case]["wall_ms"] for r in rounds]
        old_cpu = [r["old"]["cases"][case]["cpu_ms"] for r in rounds]
        new_cpu = [r["new"]["cases"][case]["cpu_ms"] for r in rounds]
        paired_wall = [(n - o) / o * 100 if o else 0 for o, n in zip(old_wall, new_wall)]
        paired_cpu = [(n - o) / o * 100 if o else 0 for o, n in zip(old_cpu, new_cpu)]
        old_digests = {r["old"]["cases"][case]["digest"] for r in rounds}
        new_digests = {r["new"]["cases"][case]["digest"] for r in rounds}
        summary[case] = {
            "old_wall": _summary(old_wall), "new_wall": _summary(new_wall),
            "old_cpu": _summary(old_cpu), "new_cpu": _summary(new_cpu),
            "paired_wall_change_pct": round(statistics.median(paired_wall), 1),
            "paired_cpu_change_pct": round(statistics.median(paired_cpu), 1),
            "wall_changes_pct": [round(x, 1) for x in paired_wall],
            "cpu_changes_pct": [round(x, 1) for x in paired_cpu],
            "digest_match": old_digests == new_digests,
            "old_digests": sorted(old_digests), "new_digests": sorted(new_digests),
        }
    loads = [r[side]["load"][0] for r in rounds for side in ("old", "new")]
    output = {
        "old": str(old), "new": str(new), "root": str(root), "rounds": args.rounds,
        "load_start_median": round(statistics.median(loads), 2),
        "load_min": round(min(loads), 2), "load_max": round(max(loads), 2),
        "per_round": rounds, "summary": summary,
    }
    print(json.dumps(output, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("sample", "compare"):
        p = sub.add_parser(name)
        p.add_argument("--tree", type=Path) if name == "sample" else None
        p.add_argument("--old", type=Path) if name == "compare" else None
        p.add_argument("--new", type=Path) if name == "compare" else None
        p.add_argument("--root", type=Path, required=True)
        p.add_argument("--cases", default="list-cold,list-warm")
        p.add_argument("--archive", type=Path)
        if name == "compare":
            p.add_argument("--rounds", type=int, default=7)
    args = parser.parse_args()
    if args.cmd == "sample":
        print(json.dumps(sample(args.tree.resolve(), args.root.resolve(),
                               [c.strip() for c in args.cases.split(",")], args.archive), indent=2))
    else:
        compare(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
