#!/usr/bin/env python3
"""Compare the frozen rankB Python ranker with the Rust port.

Usage:
    python3 compare.py SKILLS.json PROMPTS.json [--rankb DIR]

SKILLS.json is a list of {"name", "description", "body"} objects (or an
object wrapping one under "skills").  PROMPTS.json is a list of prompt
strings, of {"prompt": ..., ...} objects, a JSON-lines file, or a .py
file defining PROMPTS in the labels.py style (see the frozen
``score.py`` loaders).

The Python side runs the frozen ``ranker.py`` (mode="strict") building
its index from the same skills with the shipped vectors and reference
table, then saving and reloading it — the save/load round trip
PORT.md section 6 defines for the golden cases, and the production
path (the Rust sections are likewise persisted in the index file and
read back).  Postings weights are i16 x256 on disk; the in-memory
float build used by ``score.py`` for evaluation differs from the
disk values by up to ~0.012 in BM25 sums, so it is not the comparison
target.  The Rust side runs `cargo test --test semantic_harness` with a
generated binary input (skills are built into per-skill entries in
the single-file index and ranked lazily in place, like production).
A pick agrees when both name the same skill (or both stay silent);
scores agree when every skill's rank score matches within 1e-4 (and
the ranked order is identical).

Output is counts only — never prompt text:

    total=N pick_agree=X score_agree=Y both=Z
    pick_mismatch=[indices] score_mismatch=[indices] max_abs_score_diff=D

Exit status 0 iff every pick and score agrees.  Run with a Python
that has numpy (the frozen ranker quantises skill vectors with numpy
at build time; the maintainer's scratch venv works).

--rankb defaults to $SNECK_RANKB_DIR, else the durable verified
reference at ~/.local/share/sneck-picker-work/frozen/rankB.
--manifest-dir defaults to the crate containing this tool;
--workdir defaults to the durable port-work/harness directory when
the default reference is used, else a temp directory.
"""

import argparse
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile

MAGIC = 0x314B4852


def load_skills(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        for key in ("skills", "items", "data", "records"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    skills = []
    for item in data:
        if isinstance(item, dict):
            skills.append(
                {
                    "name": str(item.get("name") or ""),
                    "description": str(item.get("description") or ""),
                    "body": str(item.get("body") or ""),
                }
            )
        elif isinstance(item, (list, tuple)):
            vals = list(item) + ["", "", ""]
            skills.append(
                {"name": str(vals[0]), "description": str(vals[1]), "body": str(vals[2])}
            )
    return skills


def load_prompts(path):
    if path.endswith(".py"):
        spec = importlib.util.spec_from_file_location("prompts_mod", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        raw = getattr(mod, "PROMPTS")
        return [str(item[0]) if isinstance(item, (list, tuple)) else str(item) for item in raw]
    with open(path, encoding="utf-8") as f:
        text = f.read()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    if isinstance(data, dict):
        for key in ("prompts", "items", "data", "examples", "records"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    prompts = []
    for item in data:
        if isinstance(item, str):
            prompts.append(item)
        elif isinstance(item, dict):
            prompt = ""
            for key in ("prompt", "text", "query", "input", "question", "instruction"):
                if item.get(key):
                    prompt = str(item[key])
                    break
            prompts.append(prompt)
        elif isinstance(item, (list, tuple)) and item:
            prompts.append(str(item[0]))
        else:
            prompts.append(str(item))
    return prompts


def write_harness_input(path, skills, prompts):
    out = bytearray()
    out += struct.pack("<III", MAGIC, len(skills), len(prompts))
    for skill in skills:
        for key in ("name", "description", "body"):
            encoded = skill[key].encode("utf-8")
            out += struct.pack("<I", len(encoded))
            out += encoded
    for prompt in prompts:
        encoded = prompt.encode("utf-8")
        out += struct.pack("<I", len(encoded))
        out += encoded
    with open(path, "wb") as f:
        f.write(bytes(out))


def read_harness_output(path, n_skills):
    with open(path, "rb") as f:
        data = f.read()
    pos = 0

    def take(count):
        nonlocal pos
        chunk = data[pos : pos + count]
        if len(chunk) != count:
            raise ValueError("truncated harness output")
        pos += count
        return chunk

    def u32():
        return struct.unpack("<I", take(4))[0]

    def i64():
        return struct.unpack("<q", take(8))[0]

    def f64():
        return struct.unpack("<d", take(8))[0]

    prompt_count = u32()
    results = []
    for _ in range(prompt_count):
        pick_id = i64()
        shape = f64()
        ranked_count = u32()
        ranked = []
        for _ in range(ranked_count):
            ranked.append((u32(), f64(), f64(), f64(), f64(), f64()))
        results.append(
            {"pick_id": pick_id, "shape": shape, "ranked": ranked, "n_skills": n_skills}
        )
    return results


def run_rust(manifest_dir, workdir, skills, prompts):
    in_path = os.path.join(workdir, "harness_in.bin")
    out_path = os.path.join(workdir, "harness_out.bin")
    write_harness_input(in_path, skills, prompts)
    env = dict(os.environ)
    env["SNECK_RANKB_HARNESS_INPUT"] = in_path
    env["SNECK_RANKB_HARNESS_OUTPUT"] = out_path
    proc = subprocess.run(
        [
            "cargo",
            "test",
            "--test",
            "semantic_harness",
            "harness_main",
            "--",
            "--exact",
            "--nocapture",
        ],
        cwd=manifest_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if proc.returncode != 0:
        tail = "\n".join(proc.stdout.splitlines()[-30:])
        raise SystemExit("cargo harness failed:\n" + tail)
    return read_harness_output(out_path, len(skills))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("skills")
    parser.add_argument("prompts")
    parser.add_argument("--rankb", default=None)
    parser.add_argument("--manifest-dir", default=None)
    parser.add_argument("--workdir", default=None)
    args = parser.parse_args(argv[1:])

    rankb = args.rankb or os.environ.get("SNECK_RANKB_DIR") or os.path.expanduser(
        "~/.local/share/sneck-picker-work/frozen/rankB"
    )
    manifest_dir = args.manifest_dir or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    )
    if args.workdir:
        workdir = args.workdir
        os.makedirs(workdir, exist_ok=True)
        tmp = None
    elif os.path.isdir(os.path.join(rankb, "..", "..", "port-work")):
        workdir = os.path.join(rankb, "..", "..", "port-work", "harness")
        workdir = os.path.normpath(workdir)
        os.makedirs(workdir, exist_ok=True)
        tmp = None
    else:
        tmp = tempfile.TemporaryDirectory(prefix="rankb-compare-")
        workdir = tmp.name
    try:
        return compare(rankb, manifest_dir, workdir, args.skills, args.prompts)
    finally:
        if tmp is not None:
            tmp.cleanup()


def compare(rankb, manifest_dir, workdir, skills_path, prompts_path):
    sys.path.insert(0, rankb)
    try:
        import ranker
    except ImportError as exc:
        raise SystemExit("cannot import frozen ranker from %s: %s" % (rankb, exc))
    skills = load_skills(skills_path)
    prompts = load_prompts(prompts_path)
    index_data = os.path.join(rankb, "index_data")
    shipped = ranker.load_index(index_data)
    vectors = ranker.load_vectors(index_data)
    try:
        built = ranker.build(skills, vectors=vectors, ref_stats=shipped.get("ref_stats"))
    except ImportError as exc:
        raise SystemExit(
            "frozen ranker build needs numpy (skill-vector quantisation): %s" % exc
        )
    pyindex_dir = os.path.join(workdir, "pyindex")
    ranker.save_index(built, pyindex_dir)
    index = ranker.load_index(pyindex_dir)
    names = [s["name"] for s in skills]

    rust = run_rust(manifest_dir, workdir, skills, prompts)

    pick_agree = 0
    score_agree = 0
    pick_mismatch = []
    score_mismatch = []
    max_diff = 0.0
    for idx, prompt in enumerate(prompts):
        py_ranked, ex = ranker._evaluate(index, prompt)
        py_pick, _conf, _det = ranker.pick(index, prompt, mode="strict")
        rs = rust[idx]
        rs_pick = names[rs["pick_id"]] if rs["pick_id"] >= 0 else None
        pick_ok = py_pick == rs_pick
        if pick_ok:
            pick_agree += 1
        else:
            pick_mismatch.append(idx)
        score_ok = True
        if len(py_ranked) != len(rs["ranked"]):
            score_ok = False
        else:
            for (py_name, py_score), entry in zip(py_ranked, rs["ranked"]):
                rs_name = names[entry[0]]
                diff = abs(py_score - entry[1])
                if diff > max_diff:
                    max_diff = diff
                if py_name != rs_name or diff > 1e-4:
                    score_ok = False
        if score_ok:
            score_agree += 1
        else:
            score_mismatch.append(idx)
    both = sum(
        1
        for i in range(len(prompts))
        if i not in pick_mismatch and i not in score_mismatch
    )
    print(
        "total=%d pick_agree=%d score_agree=%d both=%d"
        % (len(prompts), pick_agree, score_agree, both)
    )
    print("pick_mismatch=%s" % pick_mismatch[:20])
    print("score_mismatch=%s" % score_mismatch[:20])
    print("max_abs_score_diff=%.3g" % max_diff)
    return 0 if not pick_mismatch and not score_mismatch else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
