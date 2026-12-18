# sneck-pick index format, version 2

[NOTE] This document is the byte contract of the single-file index
(`picker/index/AGENT.bin`) the program writes for itself and reads back
on the next prompt. It follows the approved design (research §6) with
three recorded adaptations: a 64-bit word-mix hash instead of BLAKE3,
an auxiliary `openai.yaml` stamp per entry, and a directory-name field
per entry. Version 2 adds entry kind 3 (mirror copy, below); version 1
files are rejected whole and rebuilt. The file is a derived cache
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
| 0 | 8 | Magic `SNCKIDX2` |
| 8 | 4 | `format_version` u32 = 2 |
| 12 | 4 | `header_len` u32 = 64 |
| 16 | 4 | `flags` u32: bit 0 = COMPLETE; all other bits must be 0 |
| 20 | 4 | `platform` u32: 1 = unix, 2 = windows (stamp semantics switch) |
| 24 | 8 | `model_version` u64 (hash of the embedded blob's 288-byte header — which carries the per-section checksums — plus the folding tables' Unicode version and a build-script hash of the preprocessing/scoring sources (`semantic.rs`, `semantic/tables.rs`, `frontmatter.rs`, `build.rs`); derived at compile time, mismatch discards the file) |
| 32 | 8 | `built_at_unix_ns` i64 (informational only) |
| 40 | 4 | `entry_count` u32 (≤ 100,000) |
| 44 | 4 | Reserved, must be 0 |
| 48 | 8 | `body_len` u64 (bytes between header and trailer) |
| 56 | 8 | Reserved, must be 0 |

Trailer: 8-byte `hash64(header ‖ body)`. Total file length must equal
`64 + body_len + 8` exactly. The checksum is verified before any body
count is trusted; any mismatch discards the whole file.

## Entries

Repeated `entry_count` times, strictly ascending by `name` bytes:

| Size | Field |
|---:|---|
| 2 | `name_len` u16 (1..=255) |
| n | `name`: skill identity name the agent loads it by (UTF-8; no `/`, no NUL, not `.`/`..`) |
| 2 | `dir_name_len` u16 (1..=255) |
| n | `dir_name`: folder name (UTF-8; no `/`, no NUL) |
| 1 | `kind` u8: 0 = enabled (`SKILL.md`), 1 = disabled (`SKILL.md.disabled`), 2 = skipped-unbuildable, 3 = mirror copy of an enabled identity (payload empty; stored name carries the `\u{1}mirror:{identity}` marker, but classification is by this kind alone) |
| 48 | `stamp`: six u64 LE (`dev_or_volume`, `ino_or_fileidx`, `size`, `mtime_raw`, `ctime_raw_or_creation`, `extra`) |
| 48 | `aux_stamp`: same layout for the skill's `agents/openai.yaml`; all-zero when absent or not applicable |
| 8 | `content_hash` u64: `hash64` of the exact bytes read when the entry was built (0 for disabled entries never read; for skipped entries, of the bytes read) |
| 4 | `payload_len` u32 (≤ 1 MiB and ≤ remaining body) |
| p | `payload`: the per-skill `SkillEntry` bytes from `semantic.rs` (dimension, sorted terms with field weights as i16×256, vector scale and int8 row); empty for kinds 1 and 2 |

Caps enforced by the reader before allocation: file ≤ 128 MiB (checked
from metadata before reading), entries ≤ 100,000, payload ≤ 1 MiB,
names ≤ 255 bytes. Every offset is checked; the body must be consumed
exactly. Kinds greater than 2, duplicate or unsorted names, and
non-UTF-8 names reject the whole file.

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
| Format version | exactly 2 |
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
