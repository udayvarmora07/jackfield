# sneck-pick command contract

This is the fixed contract between `sneck-pick` and the `sneck picker`
command (and its tests). The design document
(`docs/68-skill-picker-design-2026-12-18.md`) is the authority for hook
behavior; this file fixes the machine-readable `explain` and
`index-info` outputs exactly.

## `sneck-pick hook --agent A --data DIR`

Unchanged from the design: reads at most 4 MiB of stdin up to the closing
brace of the top-level JSON object (it does not wait for EOF), uses
`prompt`, `session_id` and `agent_id` and nothing else, prints nothing or
exactly one JSON object plus a newline, always exits 0, nothing on stderr
except with `SNECK_PICK_DEBUG=1`, gives up silently after one second, and
does nothing at all when `SNECK_PICK_OFF=1` is set or `DIR/picker/off`
exists. The captured prompt may use the whole 4 MiB: the reference
ranker truncates to 1,000,000 characters only inside request
extraction, while its shape cue scans the entire prompt for action
verbs (only the first-word test reads the first 4,000 characters),
so capturing less would change scores and picks.

Catalogue cap: at most 5,000 candidate personal skill folders per
agent are ever ranked or published, counted before policy or
deduplication (distinct folders with a recognized document,
enabled or disabled; empty folders do not count). At the 5,001st
candidate the hook exits 0 silently — a saved complete index also
stays silent when the catalogue grows over the limit — and no
truncated catalogue is built or saved. The hook keeps its one-second
deadline; the explicit `build` subcommand has no hook deadline (only
the caller's command timeout) and refuses over-limit catalogues,
leaving any previous index intact. Over the limit `index-info`
reports a bounded count of at least 5,001 (enumeration stops there;
it is not an exact catalogue size).

## `sneck-pick explain --agent A --data DIR`

Reads a plain prompt on stdin (at most 4 MiB; unreadable or non-UTF-8
input is treated as an empty prompt) and prints exactly one JSON object
and a newline:

```json
{"pick": NAME_OR_NULL, "silentReason": CODE_OR_NULL,
 "results": [{"skill": NAME, "score": INT}, ...],
 "skills": INT, "blockedReasons": [STRING, ...]}
```

- `results` holds at most 5 entries, highest score first (ties by skill
  name ascending byte order, as the reference orders them). Scores are the rankB rank scores as JSON numbers
  with 4 decimal places, not integers.
- `pick` is what `hook` would name for this prompt: every hook rule
  applies (off switch, silence rules, settings exclusions via the index,
  still-exists check, score threshold) **except** the per-session repeat
  window. `explain` writes no session file.
- `silentReason` is `null` exactly when `pick` is non-null. Otherwise it
  is one short code, by precedence:
  - `off`: `SNECK_PICK_OFF=1` or `DIR/picker/off` exists. No index is
    consulted: `results` is empty and `skills` is 0. (Settings files
    are still read fresh, so `blockedReasons` reflects them.)
  - `too_many_skills`: the catalogue exceeds the 5,000-skill limit.
    Nothing is ranked or published (a saved snapshot included);
    checked right after `off`, before the prompt-shape reasons.
  - `index_too_large`: the assembled index would exceed the
    128 MiB byte cap (determined exactly before writing anything);
    checked right after `too_many_skills`. Nothing is ranked or
    saved in that case.
  - `empty`: the prompt is empty or all whitespace.
  - `slash`: the prompt starts (after leading whitespace) with `/`,
    `$` or `!`.
  - `no_skills_request`: the prompt instructs the agent not to use
    skills (see the phrase list in `main.rs`).
  - `approval`: the whole prompt is only an approval/acknowledgement.
  - `host_message`: the prompt starts with a host tag such as
    `<task-notification>`.
  - `named_skill`: the prompt already names an installed skill as
    `/name` or `$name`.
  - `building`: the index is still being built entry by entry (see
    `buildSkills` in `index-info`); the hook stays silent until a
    later prompt completes it.
  - `no_skills`: the index holds no enabled entries.
  - `below_threshold`: skills exist but none scores above the pick
    threshold, or every scoring skill fails the still-exists check.
- `skills` is the number of enabled entries in the index (before
  per-prompt policy filtering), or 0 when no index was consulted
  (off, or an unavailable index).
- `blockedReasons` is always present (possibly empty): why some
  skills are blocked by agent settings. Settings are re-read fresh
  on every prompt and are never stored in the index, so reasons
  always reflect the files as they are now.
- `explain` may build or refresh the index exactly like `hook` (subject
  to the same locks by atomic rename), except that it builds to
  completion with no entry deadline. While an index is still being
  built entry by entry (see `build` below), `pick` is `null` with
  `silentReason` `building` and `results` is empty.

Managed sources (Claude): only the file-based managed settings are
read — `managed-settings.json`, then `managed-settings.d/*.json` in
alphabetical order, at the platform system-directory location from
Claude Code's managed-settings documentation. Windows MDM and
registry policy sources are NOT read. `strictPluginOnlyCustomization`
in a managed file: `true` or an array containing `"skills"` blocks
all skills (the hook stays silent; the reason appears in
`blockedReasons`); an array containing `"hooks"` is reported in
`blockedReasons` without blocking skills here (in a live Claude Code
session the hook itself would not run); an unreadable or unexpected
value fails closed for Claude. Across the managed file then its
drop-ins, array values union (later arrays add to earlier ones)
while a later scalar boolean replaces the earlier value wholesale;
only a finally-unreadable value fails closed. Unrecognised array
entries also fail closed here, which is stricter than Claude Code
(it ignores them; the recognised surface names are `skills`,
`agents`, `hooks` and `mcp`). The key has no effect in user or project
settings files.

Usage errors (missing `--data`, unknown `--agent`) print usage to stderr
and exit 2; they are outside the JSON contract.

## `sneck-pick index-info --agent A --data DIR`

Read-only: never builds, creates, or modifies anything (the picker and
index directories are not created). Prints exactly one JSON object:

```json
{"exists": BOOL, "formatVersion": INT_OR_NULL, "skills": INT_OR_NULL,
 "builtSkills": INT_OR_NULL, "totalSkills": INT_OR_NULL,
 "builtAt": EPOCH_OR_NULL, "fresh": BOOL_OR_NULL,
 "problem": STRING_OR_NULL, "skillLimit": 5000}
```

- `exists`: the index file is present.
- `formatVersion`: the container version from the file header/magic, or
  `null` when the file is missing or its magic is not recognized.
- `skills`, `builtAt`: from a successful load; `null` when the file is
  missing or cannot be loaded. `builtAt` is the build time recorded in
  the index file header (epoch seconds), `null` when unknown.
- `problem`, `skillLimit`: `skillLimit` is always the integer
  `5000`. `problem` is `null` when healthy, else one of
  `too_many_skills` (catalogue over the cap; `totalSkills` then
  reports a bounded count of at least 5,001), `index_too_large`
  (here it denotes a saved file that exceeds the reader's byte
  cap; `index-info` is read-only and does not rebuild or predict
  serialized bytes), or `building` (the index is incomplete,
  corrupt or absent while candidate skills exist — disabled
  candidates count. `building` is a status only: not a completion
  guarantee, not an ETA, and no claim is made about disk speed or
  how many prompts completion will take).
- `builtSkills`, `totalSkills`: `builtSkills` is how many enabled
  entries with payloads the stored index holds; `totalSkills` is
  the current catalogue count — folders with a `SKILL.md` in this
  enumeration — not the stored entry count. Both are `null` when
  the file is missing or cannot be loaded (when enumeration is
  unavailable, `totalSkills` falls back to the stored enabled
  count). `builtSkills` below `totalSkills` means some present
  skill has no built entry in this file: a previous prompt was
  still building entry by entry (the hook stays silent until a
  later prompt completes it), the skill is unbuildable, or its
  name is duplicate-excluded.
- `fresh`: whether every present skill verifies against this index now
  (the same stamp/hash check `hook` runs on every prompt). An
  incomplete file can still be fresh when all currently-present
  skills verify against it; `null` when unavailable.

This exists so `sneck picker status` never parses the binary format.

## `sneck-pick --self-check --agent A --data DIR`

Full validation of the saved index (the single file is loaded once:
whole-file checksum verified before parsing, then every enabled
entry's payload must parse). Read-only.
Prints one JSON object
`{"ok": BOOL, "exists": BOOL, "formatVersion": INT_OR_NULL, "skills":
INT_OR_NULL, "builtSkills": INT_OR_NULL, "totalSkills": INT_OR_NULL}`
and exits 0 only when `ok` is true (file present and complete,
checksum verifies, every enabled entry parses);
exits 1 otherwise, 2 on usage errors.

## `sneck-pick build --agent A --data DIR`

Builds the index up front with no deadline (called by
`sneck picker install`), reusing per-skill cache entries from any
previous partial index. Prints exactly one JSON object:
`{"builtSkills": INT, "totalSkills": INT, "complete": BOOL}` and exits
0 when an index (complete, barring internal failure) was produced;
exits 1 with a stderr reason when the index could not be built or
could not be saved (including a catalogue over the 5,000-skill limit,
which leaves any previous index intact; a pre-existing verified
complete index needs no write and succeeds even on a read-only index
directory), and 2 on usage errors. Entries are reused when their stored file stamp (device/inode/size/
mtime/ctime on Unix) still matches and, for racy stamps, the content
hash still matches; only changed skills are rebuilt.

## Embedded-data notices (packaging)

`sneck-pick --notices` prints the full `data/NOTICE.md` texts (MIT,
ODC-BY and PSF); `sneck-pick --version --verbose` announces them. For
those texts to reach every user, packaging must, exactly:

- ship `native/sneck-pick/data/rankb.bin` and `data/NOTICE.md` in the
  sdist (the binary embeds the blob with `include_bytes!`, so a build
  from the sdist fails without `data/rankb.bin`), and include the
  crate with its `Cargo.toml`/`Cargo.lock` so the binary can be built
  from the sdist;
- ship the NOTICE texts (MIT and PSF license texts plus the C4
  attribution) as package data and/or licence files in every platform
  wheel, alongside the `sneck-pick` binary the picker installs;
- assert both in `check_package_data.py` (presence of the notice
  texts in wheel and sdist, and the blob SHA-256 recorded in
  `data/NOTICE.md` §4).

Shipping the binary alone, without the notice texts, is not enough.
