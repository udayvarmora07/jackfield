# sneck-pick index format, version 4

[NOTE] This document is the byte contract of the single-file index
(`picker/index/AGENT.bin`) the program writes for itself and reads back
on the next prompt. It follows the approved design (research §6) with
three recorded adaptations: a 64-bit word-mix hash instead of BLAKE3,
an auxiliary `openai.yaml` stamp per entry, and a directory-name field
per entry. Version 2 added entry kind 3 (mirror copy, below). Version 3
replaced repeated per-entry term strings with a shared dictionary and
fixed-width term-ID rows. Version 4 makes that dictionary append-only
for incremental saves: stable term IDs, a stored byte-sorted ID
permutation for query lookup, and clean-row copies on partial rebuilds.
Compatible version 2 files (`SNCKIDX2`, format 2) remain readable, and
the writer emits a version 2 fallback when a valid v2-fitting
catalogue's compact form would exceed the 128 MiB cap. Version 1, 3 and
other files are rejected whole and rebuilt. The file is a derived cache
only; deleting it costs one rebuild.

All integers are little-endian. There is no padding or alignment
requirement.

## Hash

`hash64` is a word-at-a-time FNV-1a-style mix with a splitmix64
finalizer (public descriptions: Fowler–Noll–Vo hash; Steele, Lea &
Flood, "Fast Hashing"). Start `h = 0xCBF29CE484222325`. For each
successive 8-byte little-endian word (the final partial word
zero-padded): `h = (h XOR word) * 0x00000100000001B3` (wrapping
`u64`). Finish: `h ^= h >> 30; h *= 0xBF58476D1CE4E5B9; h ^= h >> 27;
h *= 0x94D049BB133111EB; h ^= h >> 31` (all wrapping). Test vectors:
`hash64("") = 0xF52A15E9A9B5E89B`, `hash64("a") =
0x02C0BDBF481420F8`, `hash64("sneck-pick") = 0x7CB0196C42D68CC7`.

The hash guards against accidental damage only. A same-user process
that can rewrite the file can recompute it; that is accepted (such a
process can already edit agent settings).

## Header: 64 bytes

| Off | Size | Field |
|---:|---:|---|
| 0 | 8 | Magic `SNCKIDX4` (or `SNCKIDX2` for the compatible v2 fallback) |
| 8 | 4 | `format_version` u32 = 4 (or 2 with `SNCKIDX2`) |
| 12 | 4 | `header_len` u32 = 64 |
| 16 | 4 | `flags` u32: bit 0 = COMPLETE; all other bits must be 0 |
| 20 | 4 | `platform` u32: 1 = unix, 2 = windows (stamp semantics switch) |
| 24 | 8 | `model_version` u64 (hash of the embedded blob's 288-byte header — which carries the per-section checksums — plus the folding tables' Unicode version and a build-script hash of the preprocessing/scoring sources (`semantic.rs`, `semantic/tables.rs`, `frontmatter.rs`, `build.rs`); derived at compile time, mismatch discards the file) |
| 32 | 8 | `built_at_unix_ns` i64 (informational only) |
| 40 | 4 | `entry_count` u32 (≤ 100,000) |
| 44 | 4 | Reserved, must be 0 |
| 48 | 8 | `body_len` u64 (bytes between header and trailer) |
| 56 | 8 | v4: `appended_term_bytes` u64 (cumulative dictionary term-record bytes appended since the last compaction), must be ≤ the dictionary term-record bytes actually present (0 for an empty dictionary); must be 0 in v2 |

Trailer: 8-byte `hash64(header ‖ body)`. Total file length must equal
`64 + body_len + 8` exactly. The checksum is verified before any body
count is trusted; any mismatch discards the whole file.

## Dictionary

The body starts with the shared term dictionary, before the entries:

| Size | Field |
|---:|---|
| 4 | `dict_count` u32: number of distinct terms across all saves since compaction |
| 4 | `term_id_width` u32: 2 when `dict_count <= 65,536`, else 4 (must be canonical) |
| ... | `dict_count` terms in stable ID order (0..`dict_count`-1), each: `term_len` u32 (non-empty) + `term` UTF-8 bytes |
| ... | permutation: `dict_count` fixed-width term IDs (same `term_id_width` bytes LE), giving the IDs of all terms in strictly byte-ascending order |

Terms must be valid UTF-8 and non-empty. The permutation must be a valid
bijection of 0..`dict_count` and the terms at its IDs must be strictly
ascending by raw bytes; that proves uniqueness while allowing stable
IDs to be in append order rather than byte order. Width 2 covers IDs
0..=65,535; dictionaries above 65,536 terms use the 4-byte fallback with
no dictionary-size cap beyond the file cap. Query lookup binary-searches
the permutation; rank merges query IDs against row IDs ascending by
numeric ID. The entries begin immediately after the permutation; any
mismatch rejects the whole file.

## Entries

Repeated `entry_count` times, strictly ascending by `name` bytes:

| Size | Field |
|---:|---|
| 2 | `name_len` u16 (1..=255) |
| n | `name`: skill identity name the agent loads it by (UTF-8; no `/`, no NUL, not `.`/`..`) |
| 2 | `dir_name_len` u16 (1..=255) |
| n | `dir_name`: folder name (UTF-8; no `/`, no NUL, not `.`/`..`; no `\` on Windows) |
| 1 | `kind` u8: 0 = enabled (`SKILL.md`), 1 = disabled (`SKILL.md.disabled`), 2 = skipped-unbuildable, 3 = mirror copy of an enabled identity (payload empty; stored name carries the `\u{1}mirror:{identity}` marker, but classification is by this kind alone) |
| 48 | `stamp`: six u64 LE (`dev_or_volume`, `ino_or_fileidx`, `size`, `mtime_raw`, `ctime_raw_or_creation`, `extra`) |
| 48 | `aux_stamp`: same layout for the skill's `agents/openai.yaml`; all-zero when absent or not applicable |
| 8 | `content_hash` u64: `hash64` of the exact bytes read when the entry was built (0 for disabled entries never read; for skipped entries, of the bytes read) |
| 4 | `payload_len` u32 (≤ 1 MiB and ≤ remaining body) |
| p | `payload`: compact per-skill row for enabled entries (empty for non-enabled kinds 1, 2 and 3): `dim` u32, `term_count` u32, then `term_count` records of fixed-width `term_id` (2 or 4 bytes LE), `wn` i16, `wd` i16, `wb` i16, then `scale` f32 LE, then `dim` vector bytes. Term IDs must be strictly ascending numerically and `< dict_count`; `dim` must be 1..=4096; `scale` must be finite; the row length must equal `12 + dim + term_count * (term_id_width + 6)` exactly. |

Caps enforced by the reader before allocation: file ≤ 128 MiB (checked
from metadata before reading), entries ≤ 100,000, stored payload ≤ 1 MiB,
names ≤ 255 bytes, dictionary records bounded by the remaining body
before any offset table allocation. Every offset is checked; the body
must be consumed exactly. Kinds greater than 2, duplicate or unsorted
names, and non-UTF-8 names reject the whole file. Non-enabled entries
must carry an empty payload; enabled rows are validated structurally
(all or nothing), including dictionary order/uniqueness, ID range and
order, dimensions and finite scale.

The expanded canonical v2 payload of a compact row is
`12 + dim + sum(10 + dictionary_term_len(id))` bytes; reconstruction
sorts the row's terms by bytes (row ID order is stable-ID order, not
byte order) to match canonical v2 bytes. Before accepting an enabled row
the reader computes this length with checked arithmetic, requires it to
be ≤ 1 MiB, and sums the exact canonical v2 file size (header + trailer
+ metadata + expanded payloads) against the 128 MiB file cap. A
checksum-valid compact file whose repeated dictionary terms would expand
past either bound is rejected whole, like a damaged v2 file; canonical
payload reconstruction also recomputes and reserves that bound before
allocating.

Compact is not always smaller: for a term occurring once, v2 stores
`10 + len` bytes while v4 stores `4 + len` in the dictionary, plus
`term_id_width` in the permutation, plus `term_id_width + 6` in the row,
an overhead of `2 * term_id_width` bytes per single-occurrence term
(`4` or `8`) plus the 8-byte dictionary prefix. A heavily unique
catalogue whose term area is near the cap can therefore fit in v2 while
v4 exceeds it (for 4-byte IDs, up to ~72% extra term area for
minimum-length unique terms). The writer computes both exact sizes and
writes the v2 fallback whenever v4 would exceed the cap; the 128 MiB
canonical-v2 budget is required in both formats, so supported inputs
are unchanged.

## Incremental saves and compaction

On a partial rebuild (dirty hook pass) the writer copies every clean
compact row byte-for-byte, copies the existing dictionary term records
as a prefix, appends only genuinely new terms (sorted by bytes, with new
stable IDs), merges the new IDs into the permutation in one linear
O(old + new) merge, and encodes only changed rows. Cost is O(changed
rows + dictionary appends + output copy), with no per-term work over
clean rows. Dead terms accumulate in the dictionary until a full or
explicit rebuild compacts them to sorted unique IDs. A 2→4 byte ID
width switch re-encodes all rows (rare). On a deadline-bounded hook the
caller gives the writer a sub-deadline before the overall save deadline
for the estimated write/fsync reserve. The writer checks its deadline
during dictionary work, permutation merging and row encoding; on expiry
it finalizes the already-encoded entry prefix as an incomplete file
(dropping the suffix, never returning the old base or an empty index
when entries were built). If expiry happens before any entry row is
encoded, a bounded prefix through the first changed entry is encoded so
forward progress is still banked. Dropped entries are not reported as
verified and are rebuilt on a later prompt. Optional waste compaction is
deferred to the uncompacted incremental save or an explicit/unbounded
rebuild.
For non-deadline steady-state complete builds the writer compacts when
`appended_term_bytes` (updated in the header; reset to 0 on compaction)
exceeds the implementation's waste threshold (4 MiB in this prototype).
Rankings are independent of dictionary ID order: full and incremental
builds produce bitwise-identical scores and ordering.

## Stamps

Captured with `std::fs::metadata` (follows symlinks, like the reads
that follow; a broken symlink reads as missing). Compared for
equality only, except the racy test on `mtime_raw`: an entry whose
stored mtime is at or after the index file's own mtime (from the
opened file's metadata, same platform units) is racy and must be
content-hash-checked even when its stamp matches.

- Unix: `dev`, `ino`, `size`, `mtime_raw = mtime*10^9 + mtime_nsec`,
  `ctime_raw` likewise from `ctime()/ctime_nsec()`, `extra = 0`. The
  ctime component catches same-size edits with restored mtimes, which
  user tools cannot set back.
- Windows (stable std only): `size`, `mtime_raw =
  last_write_time()` (100 ns units), `ctime_raw_or_creation =
  creation_time()`, `dev_or_volume` and `ino_or_fileidx` are 0 (the
  stable trait does not expose volume serial or file index). Residual
  risk, accepted: an in-place same-size edit with the write time
  restored via `SetFileTime` is invisible to stable stat on Windows;
  the racy hash-check still covers the realistic same-tick edit.

## Completeness

The header COMPLETE flag means every dirty skill was built and no
build was discarded (re-stat mismatch) during that pass. A partial
file (COMPLETE unset) is saved whenever a prompt runs out of its soft
build budget mid-rebuild, banking progress; the next prompt resumes
from its entries. Incomplete files are never ranked from unless every
currently-present skill verifies stamp-clean against them (the
all-current-covered rule in the design's §6.4 step 6). Agent policy
(settings files, skill overrides, permissions, `openai.yaml`
allow-implicit) is never stored in the index: it is read fresh on
every prompt and applied at rank time, with `openai.yaml` additionally
stamped per entry above so a change there forces that skill's entry
to be reconsidered.

## Limits

| Limit | Value |
|---|---|
| File size | at most 134,217,728 bytes (128 MiB), checked before reading |
| Format version | 4 preferred, 2 read/written as compatible fallback; other versions rejected and rebuilt |
| Entries | at most 100,000 |
| Payload per entry | at most 1 MiB |
| Skill file read for building | at most 1 MiB (larger files become kind-2 skipped entries) |
| Skill file streamed for hashing | at most 16 MiB |
| Catalogue (writer) | at most 5,000 candidate skill folders per agent; over-limit catalogues are never built or published (see CONTRACT.md `too_many_skills`) |
| Index file over the byte cap | reported as `index_too_large` by `index-info`; never ranked |

## Session files

`sessions/HASH`, where HASH is 32 lowercase hex characters: a 128-bit
non-cryptographic hash (two FNV-1a 64-bit passes with different seeds
over the length-prefixed agent, session id and agent id, each finished
with a splitmix64 finalizer; the second pass runs over the reversed
material). Any id is accepted and none becomes a path; a collision
only merges two logs and can at worst suppress a suggestion for two
hours. One line per suggestion, `epoch<TAB>skill\n`, epoch in seconds.
The repeat rule is time-based: the same skill is not suggested to the
same session and subagent again within two hours. Creating a new
session file removes session files older than 30 days, examining at
most 32 directory entries. Appending refuses past 4 MiB. `picker/` and
`sessions/` are created 0700 and session files 0600 where the platform
supports modes (Unix; on Windows the modes are not applicable).
Symlinked directories and session files are not followed (read and
append both open with `O_NOFOLLOW` on Unix where available).
