#!/usr/bin/env python3
"""Performance regression gate for the skill list request, with an A/A control.

    python3 benchmarks/perf_gate.py --base REF [--skills 1000] [--rounds 5]
        [--repeat 5] [--threshold 0.25] [--noise-factor 3]

Absolute timings do not carry from one machine or CI runner to another, so
this gate compares the current tree with ``REF`` on the same machine, in the
same job, on identical fixtures (``benchmarks/list_perf.py``). It times three
variants each round, in a rotating order: the current tree twice (A and A')
and the base tree once (B). The A/A difference is the noise this machine shows
for *no* change. A slowdown fails the gate only when it is larger than both
``--threshold`` (25% by default) and ``--noise-factor`` times the A/A noise, so
a noisy runner widens the gate instead of failing at random.

Prints ``PERF_GATE: status=PASS|FAIL|NOISY ...`` and exits 0 for PASS and
NOISY, 1 for FAIL, 2 when it could not measure. NOISY means the A/A noise
alone exceeded the threshold, so the run cannot judge a regression. Stdlib
only; the base tree is a ``git archive`` export and your checkout is never
touched.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent.parent
LIST_PERF = ROOT / "benchmarks" / "list_perf.py"
RUN_TIMEOUT = 600


class GateError(RuntimeError):
    """The gate could not produce a measurement."""


def export_tree(ref: str, target: Path) -> None:
    archive = target.with_suffix(".tar")
    with open(archive, "wb") as handle:
        done = subprocess.run(["git", "archive", "--format=tar", ref], cwd=ROOT, stdout=handle,
                              stderr=subprocess.PIPE)
    if done.returncode != 0:
        raise GateError(f"git archive {ref}: {done.stderr.decode(errors='replace').strip()}")
    target.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(target, filter="data")
    archive.unlink()


def _list_perf(tree: Path, *args: str) -> str:
    env = {**os.environ, "PYTHONPATH": str(tree), "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        done = subprocess.run([sys.executable, str(LIST_PERF), *args], env=env, cwd=ROOT,
                              capture_output=True, text=True, timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise GateError(f"list_perf {args[0]} took longer than {RUN_TIMEOUT}s") from exc
    if done.returncode != 0:
        raise GateError(f"list_perf {args[0]} failed: {done.stderr[-1500:]}")
    return done.stdout


def time_once(tree: Path, fixture: Path, repeat: int) -> float:
    lines = _list_perf(tree, "time", str(fixture), "--repeat", str(repeat)).strip().splitlines()
    try:
        return float(json.loads(lines[-1])["median_ms"])
    except (IndexError, KeyError, ValueError, json.JSONDecodeError) as exc:
        raise GateError(f"list_perf printed no timing: {lines[-3:]}") from exc


def decide(a: list[float], a2: list[float], b: list[float], *, threshold: float,
           noise_factor: float) -> dict:
    """Compare per-round medians: A and A' are the current tree, B the base."""
    head, head_again, base = statistics.median(a), statistics.median(a2), statistics.median(b)
    head_both = statistics.median(a + a2)
    noise = abs(head - head_again) / max(1e-9, min(head, head_again))
    delta = (head_both - base) / max(1e-9, base)
    allowed = max(threshold, noise_factor * noise)
    if noise > threshold:
        status = "NOISY"
    elif delta > allowed:
        status = "FAIL"
    else:
        status = "PASS"
    return {"status": status, "head_ms": round(head_both, 1), "base_ms": round(base, 1),
            "delta": round(delta, 4), "aa_noise": round(noise, 4), "allowed": round(allowed, 4)}


def run(base_ref: str, *, skills: int, rounds: int, repeat: int, threshold: float,
        noise_factor: float) -> dict:
    with tempfile.TemporaryDirectory(prefix="jf-perf-gate-") as scratch:
        work = Path(scratch)
        base_tree = work / "base"
        export_tree(base_ref, base_tree)
        fixtures = {}
        for variant in ("a", "a2", "b"):
            fixtures[variant] = work / f"fixture-{variant}"
            # The same deterministic bytes for every variant, each in its own
            # directory so no variant reads an index another one wrote.
            _list_perf(ROOT, "build", str(fixtures[variant]), "--skills", str(skills))
        trees = {"a": ROOT, "a2": ROOT, "b": base_tree}
        samples: dict[str, list[float]] = {"a": [], "a2": [], "b": []}
        order = ["a", "b", "a2"]
        for round_index in range(rounds):
            rotation = order[round_index % 3:] + order[:round_index % 3]
            for variant in rotation:
                samples[variant].append(time_once(trees[variant], fixtures[variant], repeat))
    result = decide(samples["a"], samples["a2"], samples["b"], threshold=threshold,
                    noise_factor=noise_factor)
    result["samples_ms"] = samples
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="git ref of the tree to compare against")
    parser.add_argument("--skills", type=int, default=1000)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--threshold", type=float, default=0.25)
    parser.add_argument("--noise-factor", type=float, default=3.0)
    parser.add_argument("--json", type=Path, help="also write the full result here")
    args = parser.parse_args(argv)
    if not (1 <= args.rounds <= 50 and 1 <= args.repeat <= 50 and 10 <= args.skills <= 20000):
        parser.error("rounds and repeat must be 1-50 and skills 10-20000")
    try:
        result = run(args.base, skills=args.skills, rounds=args.rounds, repeat=args.repeat,
                     threshold=args.threshold, noise_factor=args.noise_factor)
    except (GateError, OSError) as exc:
        print(f"PERF_GATE: status=ERROR {exc}")
        return 2
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"PERF_GATE: status={result['status']} head_ms={result['head_ms']} base_ms={result['base_ms']} "
          f"delta={result['delta']:+.1%} aa_noise={result['aa_noise']:.1%} allowed={result['allowed']:.1%}")
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
