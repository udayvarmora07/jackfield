# Codebase Untangling — Decision Log, 2026-12-04

**Version 0.2.0**

**AI manifest**: Problems found, the fixes that solve them, and what was
deliberately kept. Continues @docs/37-codebase-untangling-2026-11-09.md, whose
"Required distinctions" still hold. Read before changing the module boundaries below.

## Scope

**[SPEC]** Structure only: CLI output and exit codes, HTTP routes and JSON, files on
disk, the SQLite schema, public Store methods and documented Python APIs stay the
same, apart from the bug fixes listed under "Behaviour fixes". The maintainer chose
the Comments and Tests additions, and asked for unwanted files to be removed.

**[NOTE]** Method: an import graph, co-change counts from Git, and eight read-only
audits (core storage, web + CLI, AI, diagnostics + provenance, frontend app, frontend
tools + CSS, tooling, repository files). Each finding was checked in the code before it
was acted on.

## Fixes and the problems they solve

- **One public home for each shared primitive.** (`names.py`, `file_reads.py`,
  `tree_hash.py`, `atomic_io.fsync_directory`)
  - The skill-name rule sat in the validator, so path code imported the most volatile rule module.
  - Four copies each of "open a directory without following links" and "reject duplicate JSON keys"; three directory fsyncs.
  - `store`, `batch` and `scopes` formed an import cycle through a private tree-hash helper.
- **The complexity ratchet guards every module.**
  - A hand-written file list left 34 modules unchecked, and the baseline stored line numbers, so every refactor rewrote it.
- **One implementation of each skill edit.** (`skill_create.edited_skill_text`, `documents.require_enabled_document`, `snapshots.py`)
  - The library and the agent folders each had their own frontmatter edit, "is it disabled?" check and first half of a snapshot restore; a fix to one left the other wrong.
  - Snapshots lived in `store.py` although every scope writes them.
- **Names and stamps are defined once.** (`clock`, `atomic_io`, `path_safety`)
  - The trash suffix, snapshot id, staging marker and data-folder names were spelled by the code that wrote them and again by the code that recognised them.
- **Hygiene is split per agent.** (`hygiene_base`, `hygiene_claude`, `hygiene_codex`, `hygiene_opencode`, `hygiene_plugins`)
  - A change to how one agent lists skills meant editing a 1,900-line module shared with the others.
- **Usage transcript parsers are one function per agent.** (`usage_parsers.py`)
- **AI saved runs, errors, answer parsing and eval trials have owners.** (`ai_runs`, `ai_errors`, `ai_parse`, `ai_trials`, `ai_trigger_evidence`)
  - `ai` and `ai_skills` imported each other; eleven modules imported a private save function.
  - Eval run, compare edit and ablate each had their own trial loop and bounds.
- **The web UI is one file per feature.** (`table.js`, `tracking.js`, `attention.js`, `reader.js`, `editor.js`, `recovery.js`, `dialog.js`, `shell.js`)
  - `app.js` held every screen's state and methods; it now only starts the app. A name defined by two features fails at start-up.
  - The script list was repeated in the package check, the tests and the test loader; they now read `index.html`.
- **Browser preferences have one owner.** (`preferences.js`)
  - Storage keys and allowed values were repeated in four files.
- **Shared names have explicit owners.** Store internals used by scope and editor
  workflows keep their existing access boundary.
- **Archive review and derived reads have separate owners.** `archive_plan.py`
  preflights and fingerprints archive contents and destinations before Store
  applies them. `document_cache.py` owns bounded derived-record reuse.
  `registry_provenance.py` reconciles registry sidecars without loading the
  network client.

## Behaviour fixes

**[SPEC]** Found by the restructuring and kept small:

- Reading a library skill's raw text falls back to the Store in use, not the default data folder.
- Any true value of the AI `estimate` flag is a free estimate. A value such as `1` was read as a paid request by some features.
- Numbers and dates on every screen follow the regional format chosen in Settings.
- An invalid stored theme, text size or regional format shows the default in Settings.
- An upload error raised by the caller is no longer reported as a problem with the uploaded file.
- AI saved runs omit transient review plans and destinations. Review briefings
  read folded and literal descriptions from valid frontmatter.
- Confirmations display all AI disclosure lines before sending. Settings
  reflects preference changes in the header and across browser tabs.
- Global scope counts come from the filesystem. Unreadable token estimates
  report their unavailable state consistently.
- Several saves of one skill within the same second no longer drop the wrong
  undo snapshot. Snapshot ids now order by second and then by the `-N`
  collision number, and a freed number is never reused, so pruning keeps the
  five newest. A test pins the stamp and makes twelve edits.
- Reading a non-UTF-8 library skill with `view` fails with a clean error that
  says to re-save `SKILL.md` as UTF-8, instead of a traceback.
- A batch target that is a followed or escaping link is refused up front. The
  old guard tested `instance_state` for values it never holds, so only the
  later symlink walk caught it.

## Continuation

**[NOTE]** The named Claude session ran eight initial audits and 18
implementation, follow-up review and comment-cleanup passes. Its final
checkpoint had integrated `main` through `def659c` and had started merging
`ec77da7` (storage and web). The Codex continuation restored all 46 tracked
merge changes in a separate worktree, checked the five conflict resolutions
and reproduced the 2,675-test discovery run and both smoke tests there.

The storage review kept the scope create/edit signatures and preserved the
public Store behavior for replacing existing metadata values with null.
The wildcard search fix and its timed and seeded regression tests come from
the integrated `main`.

Round-three AI work ended before its verification completed. The selected
fixes were replayed with current ownership and tested with temporary
fixtures. Shared review-plan logic still requires a literal true approval.
Incomplete trial observations remain unknown and unreadable saved CLI
baselines still fail closed. The saved listing and prior-run refactors had
different results for some inputs. Those candidates and the older provenance
rewrite remain separate from the current OpenRouter study path.

The selective test pass replaces two reader source checks with one test
using the vendored Vue runtime. Reintroducing the old membership operation
in either accessor makes the test fail. The startup request test now calls
refresh and checks the request it sends. Async UI tests require a completion
signal, and the no-`fchmod` test reads back the written review. Browser
navigation covers the phone links previously checked through template syntax.
The reader test selects the exact agent label independently of its path.

The final pass moved safe skill-tree capture and review staging out of
`ai_concise` into `skill_tree.py`, gave the shared AI limits one owner
(`ai_limits.py`), and removed the unused `evals.benchmark`,
`insights.bundle_policy`, the Python 3.10 `is_relative_to` fallbacks and the
draft listing keys nothing read. The audit-test files were cut from 391 to
245 tests: duplicates, tests that count internal calls or read source text,
and two that could not fail (the purge hold shorter than SQLite's busy
timeout, and a REST layout test that sent no content type) were removed or
rewritten through behaviour.

Two rounds of fresh read-only reviewers then checked the combined tree and
found: a failed atomic write that scanned its grandparent folder, a snapshot
restore that checked the document before taking the lock, the list benchmark
calling a removed helper, an editor counter that disagreed with its limit,
AI integer options that were clamped or raised `TypeError`, a damaged earlier
trigger-test run that discarded a paid result, and `--color` that stopped
applying to error text. All are fixed with regression tests. Still deferred:
`normalize_tools` differing between library and agent-scope create,
`max_cases` defaulting, `ai_draft._generate` against the routing parser,
`Store.search` raising `ValueError` where scope search raises `StoreError`,
IPv6 loopback binding, and the retention questions below.

### Compatibility evidence

The same-path fixture replay matched `def659c` across 238 CLI cases, 189 HTTP
cases and one filesystem path listing after normalization. The initial
replay exposed a persistent per-skill lock created on a restore miss. The
Trash lookup now precedes acquisition of that lock, under the same shared
index and Trash locks. A Store contract checks the lock inventory after
the failed restore.

The transport replay matched 1,596 captured request attempts. A stub
intercepted them before transmission. The CLI and HTTP replay used synthetic
data and restricted processes to loopback. These comparisons cover their
recorded outputs. File contents, simultaneous requests, browser behavior and
provider responses have separate evidence or require separate checks.

### Review trail

| Area | Result | Evidence and limits |
|---|---|---|
| Storage and scopes | Shared name, edit, lock and snapshot code, followed by archive planning, cache ownership and unified scope summaries | Original Store signatures and schema checked against `def659c`. Archive apply and rollback still belong to Store. The Windows read, replace and probe loops retain their distinct outcomes. |
| Web and CLI | Route tables, shared report text, inventory and generated shell completions | The test and package gates check the current parser and web assets. The later wildcard backtracking fix from `main` was preserved. |
| Diagnostics and usage | Per-agent hygiene and transcript parsers, request-local lock budget and shared test-server lifecycle | Windows home-path rendering keeps the native separator. Runtime agent loading still needs separate evidence. |
| AI | Request settings, transport, ledger, saved runs, feature dispatch, shared review checks and trial grading | The provider comparison stubs outbound requests. The older third-round listing and run-selection changes could change results. |
| Frontend and CSS | Composed features, a shared AI confirmation component, common stored preferences and declarations cleanup | The historical computed-style comparison used twelve synthetic configurations. The approved `system.css` is retained. Current Chromium scenarios exercise the actual application. |
| Comments and tests | Two comment-cleanup branches and a behavioral reader test pass | Path, rollback, release and packaging contracts remain in coverage. Review evidence from a track's branch describes that branch's tested tree. |
| Repository files | Removed the duplicate handoff archive and identified obsolete generated files | Tracked handoff material, retained audit evidence and design resources require separate review. |

## Deferred decisions

**[?]** Maintainer decisions still cover the tracked handoff folder, retained
`.specs` evidence and design artifacts. The previous file cleanup removed
the redundant handoff ZIP and identified generated or obsolete assets.
Other findings to consider individually include agent configuration-home
discovery, whole-interface large text, older and current New skill entry
points, and shared tool, batch and review helpers. These findings cross
product behavior or design boundaries and require their own checks.
