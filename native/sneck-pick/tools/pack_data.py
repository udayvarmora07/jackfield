#!/usr/bin/env python3
"""Pack the frozen rankB tables into data/rankb.bin (stdlib only).

Usage:
    python3 pack_data.py INDEX_DATA_DIR OUT.bin

INDEX_DATA_DIR is the verified ``frozen/rankB/index_data`` directory
(``vocab.txt``, ``vec.bin``, ``vec_scales.bin``, ``ref_terms.txt``,
``ref_idf.bin``, ``ref_meta.json``, and ``meta.json`` for the vector
dimensions).

Blob v2 layout: a 288-byte header, then nine sections with no
padding.  The design goal is zero-parse startup: the Rust reader
validates the header only (its FNV-1a checksum is the last field)
and searches the vocabulary and reference terms in place by binary
search over offset tables, so no section is parsed or allocated at
process start.  Per-section FNV-1a checksums are stored in the
header for opt-in full validation (tests / a `--self-check` mode).

Header layout (all little-endian):
    0   8   magic b"SNECKRB1"
    8   u32 version = 2
    12  u32 header_len = 288
    16  u32 vocab_count        (token ids 0..vocab_count)
    20  u32 n_vec_rows         (15,000)
    24  u32 dim                (256)
    28  u32 ref_count
    32  u64 vocab_off,          40 u64 vocab_len
    48  u64 vocab_offsets_off,  56 u64 vocab_offsets_len   (u32[n+1])
    64  u64 vocab_ids_off,      72 u64 vocab_ids_len       (u32[n])
    80  u64 vocab_byid_off,     88 u64 vocab_byid_len      (u32[n])
    96  u64 ref_off,           104 u64 ref_len
    112 u64 ref_offsets_off,   120 u64 ref_offsets_len     (u32[n+1])
    128 u64 idf_off,           136 u64 idf_len
    144 u64 scale_off,         152 u64 scale_len
    160 u64 vec_off,           168 u64 vec_len
    176 u64 total_len
    184 u64 vocab_fnv   (fnv over strings+offsets+ids+byid, in order)
    192 u64 vec_fnv
    200 u64 scale_fnv
    208 u64 ref_fnv     (fnv over strings+offsets, in order)
    216 u64 idf_fnv
    224 f64 avg_name,   232 f64 avg_desc
    240 f64 avg_body,   248 f64 absent     (from ref_meta.json)
    256 u32 n_ref,      260 u32 reserved = 0
    264 16 reserved zero bytes
    280 u64 header_fnv  (fnv over header bytes [0..280])

Vocab strings are stored sorted ascending (byte order) back to back
with no separators; the offsets table (with a sentinel equal to the
section length) delimits them.  ``vocab_ids`` gives the original
token id per sorted position; ``vocab_byid`` gives, per original id,
the byte offset of its string in the strings section.  Ref strings
are likewise sorted with an offsets table.  Idf/scale sections are
float32 LE; the vec section is the raw int8 table copied byte for
byte.

Deterministic: the blob is a pure function of the (hashed) inputs,
so re-running on the same inputs reproduces it byte for byte.  The
script prints the SHA-256 of every input and of the blob; record
them with the blob (see data/NOTICE.md).
"""

import hashlib
import json
import pathlib
import struct
import sys

HEADER_LEN = 288
MAGIC = b"SNECKRB1"
REQUIRED = [
    "vocab.txt",
    "vec.bin",
    "vec_scales.bin",
    "ref_terms.txt",
    "ref_idf.bin",
    "ref_meta.json",
]


def fnv1a64(data, h=0xCBF29CE484222325):
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def split_lines(raw, name):
    text = raw.decode("utf-8")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    for line in lines:
        if "\r" in line:
            raise SystemExit("pack_data: %s contains CR" % name)
    return lines


def pack_sorted(strings):
    """(byte-concatenated strings, u32 offsets with sentinel)."""
    area = bytearray()
    offsets = []
    for s in strings:
        offsets.append(len(area))
        area += s.encode("utf-8")
    offsets.append(len(area))
    return bytes(area), struct.pack("<%dI" % len(offsets), *offsets)


def main(argv):
    if len(argv) != 3:
        raise SystemExit("usage: pack_data.py INDEX_DATA_DIR OUT.bin")
    src = pathlib.Path(argv[1])
    out_path = pathlib.Path(argv[2])
    raw = {}
    for name in REQUIRED:
        p = src / name
        if not p.is_file():
            raise SystemExit("pack_data: missing %s" % p)
        raw[name] = p.read_bytes()
        print("input %s %d bytes sha256 %s" % (name, len(raw[name]), sha256(raw[name])))

    meta_path = src / "meta.json"
    dim, n_vec_rows = 256, 15000
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        dim = int(meta.get("vec_dim", dim))
        n_vec_rows = int(meta.get("n_vec_rows", n_vec_rows))
        print("input meta.json sha256 %s" % sha256(meta_path.read_bytes()))

    vocab = split_lines(raw["vocab.txt"], "vocab.txt")
    if len(set(vocab)) != len(vocab):
        raise SystemExit("pack_data: vocab.txt has duplicates")
    ref_terms = split_lines(raw["ref_terms.txt"], "ref_terms.txt")
    if ref_terms != sorted(ref_terms, key=lambda s: s.encode("utf-8")):
        raise SystemExit("pack_data: ref_terms.txt is not sorted ascending")
    if len(set(ref_terms)) != len(ref_terms):
        raise SystemExit("pack_data: ref_terms.txt has duplicates")

    vec = raw["vec.bin"]
    scales = raw["vec_scales.bin"]
    idf = raw["ref_idf.bin"]
    if len(vec) != n_vec_rows * dim:
        raise SystemExit(
            "pack_data: vec.bin %d != %d rows x %d" % (len(vec), n_vec_rows, dim)
        )
    if len(scales) != n_vec_rows * 4:
        raise SystemExit("pack_data: vec_scales.bin size mismatch")
    if len(idf) != len(ref_terms) * 4:
        raise SystemExit("pack_data: ref_idf.bin size mismatch")

    ref_meta = json.loads(raw["ref_meta.json"].decode("utf-8"))
    avg = ref_meta["avg"]
    absent = float(ref_meta.get("absent", 0.0))
    n_ref = int(ref_meta.get("n_ref", 0))

    # Vocabulary in sorted order with original ids and by-id offsets.
    sorted_positions = sorted(range(len(vocab)), key=lambda i: vocab[i].encode("utf-8"))
    sorted_tokens = [vocab[i] for i in sorted_positions]
    vocab_area, vocab_offsets = pack_sorted(sorted_tokens)
    vocab_ids = struct.pack("<%dI" % len(vocab), *sorted_positions)
    offset_of_id = [0] * len(vocab)
    offsets_list = struct.unpack("<%dI" % (len(vocab) + 1), vocab_offsets)
    for pos, orig_id in enumerate(sorted_positions):
        offset_of_id[orig_id] = offsets_list[pos]
    vocab_byid = struct.pack("<%dI" % len(vocab), *offset_of_id)
    ref_area, ref_offsets = pack_sorted(ref_terms)

    sections = [
        ("vocab", vocab_area),
        ("vocab_offsets", vocab_offsets),
        ("vocab_ids", vocab_ids),
        ("vocab_byid", vocab_byid),
        ("ref", ref_area),
        ("ref_offsets", ref_offsets),
        ("idf", idf),
        ("scales", scales),
        ("vec", vec),
    ]
    offsets = {}
    cursor = HEADER_LEN
    for name, blob in sections:
        offsets[name] = (cursor, len(blob))
        cursor += len(blob)
    total = cursor

    vocab_fnv = fnv1a64(vocab_area)
    vocab_fnv = fnv1a64(vocab_offsets, vocab_fnv)
    vocab_fnv = fnv1a64(vocab_ids, vocab_fnv)
    vocab_fnv = fnv1a64(vocab_byid, vocab_fnv)
    ref_fnv = fnv1a64(ref_offsets, fnv1a64(ref_area))

    header = bytearray(HEADER_LEN)
    header[0:8] = MAGIC
    struct.pack_into("<II", header, 8, 2, HEADER_LEN)
    struct.pack_into(
        "<IIII", header, 16, len(vocab), n_vec_rows, dim, len(ref_terms)
    )
    struct.pack_into("<QQ", header, 32, *offsets["vocab"])
    struct.pack_into("<QQ", header, 48, *offsets["vocab_offsets"])
    struct.pack_into("<QQ", header, 64, *offsets["vocab_ids"])
    struct.pack_into("<QQ", header, 80, *offsets["vocab_byid"])
    struct.pack_into("<QQ", header, 96, *offsets["ref"])
    struct.pack_into("<QQ", header, 112, *offsets["ref_offsets"])
    struct.pack_into("<QQ", header, 128, *offsets["idf"])
    struct.pack_into("<QQ", header, 144, *offsets["scales"])
    struct.pack_into("<QQ", header, 160, *offsets["vec"])
    struct.pack_into("<Q", header, 176, total)
    struct.pack_into(
        "<QQQQQ",
        header,
        184,
        vocab_fnv,
        fnv1a64(vec),
        fnv1a64(scales),
        ref_fnv,
        fnv1a64(idf),
    )
    struct.pack_into(
        "<dddd",
        header,
        224,
        float(avg["name"]),
        float(avg["desc"]),
        float(avg["body"]),
        absent,
    )
    struct.pack_into("<II", header, 256, n_ref, 0)
    struct.pack_into("<Q", header, 280, fnv1a64(bytes(header[:280])))

    blob = bytes(header) + b"".join(b for _n, b in sections)
    assert len(blob) == total
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    print(
        "wrote %s (%d bytes, sha256 %s)" % (out_path, len(blob), sha256(blob))
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
