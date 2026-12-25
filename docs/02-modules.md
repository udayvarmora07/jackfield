# Modules — Sneck

**Version 0.11.7**

**AI manifest**: Module-by-module inventory of `sneck/`. The 2026-11-09
module boundaries are recorded in @docs/37-codebase-untangling-2026-11-09.md.
 Facts verified against source 2026-12-18 (CLI 34+33+3=70 via `check_docs._command_inventory` + live parser; safe local source-update review/apply/snapshot orchestration is filesystem-owned; `loader.py` holds a bounded process-local derived-record reuse keyed on the sha256 of the document bytes, with a thrash-cliff guard and an `observed_at` re-stamp; launcher executable discovery rejects unsafe PATH matches; environment data roots are validated; validator references are URL-aware; full-import rollback diagnostics, narrow undefined-name CI checks, reviewed Bandit suppressions, deterministic Markdown discovery, PEP 639 artifact metadata, and package-data/workflow security gates are pinned). Keep this doc updated when module internals change.

## `__init__.py`

`__version__ = "1.1.0"`. No other code.

## `__main__.py`

Entry point for `python3 -m sneck`; delegates to `cli.main()`.

## `cli.py`, `cli_parser.py`, `cli_handlers.py`

The stable `cli.py` adapter exposes `main()`, `build_parser()`, the public `COMMANDS` table, command handler names, and exit constants. `cli_parser.py` owns argparse construction (`prog="sneck"`): 34 top-level commands + 33 subcommands + 3 aliases (`ls`, `rm`, `gui`) = 70 invocable names (see @docs/03-cli-surface.md). `cli_handlers.py` owns command behavior and validates names/data before filesystem work (it also rejects a `--metadata` key containing a control character with a clean exit 1, and both edit paths fail closed on an unparseable document); `cli_output.py` owns JSON/errors/table rendering plus `sanitize_text()`/`truncate()`/`render_table()`, which strip C0/C1/DEL, Unicode line separators, format characters, and lone surrogates from untrusted display fields (`--json` and `view --raw` are deliberately exempt). Exit codes: 0 ok / 1 error / 2 usage / 130 interrupt. Public parser/handler adapters preserve existing imports and contract tests; `cli.py`, `cli_parser.py` and `cli_handlers.py` use `lazy.py` helpers and PEP 562 `__getattr__` so `--help`, `--version` and read-only commands import doctor, hygiene, AI, installer and picker implementations only when a handler needs them.

## `lazy.py`, `picker_agents.py`

`lazy.py` holds the small CLI lazy-loading helpers (`lazy_callable`, `LazyCallables`, `lazy_exports`). `picker_agents.py` holds the picker `AGENTS = ("claude-code", "codex")` choices shared by the CLI parser without importing `picker.py`.

## Usage and reviewed project changes

`cli_lifecycle.py` dispatches `usage`, `archive`, `lock`, and
`native-profile` without bootstrapping the SQLite index. `usage.py` owns
CLI-only consent, bounded event readers, and private daily aggregates.
`lifecycle.py` reports usage evidence and manages reversible pins.
`lifecycle_archive.py` previews and moves one exact manager-library folder,
records its digest, and restores a verified archive to an unoccupied address.
`project_lock_commands.py` verifies Vercel lockfiles and binds v2 writes
and undo to reviewed bytes. `native_profiles.py` handles native settings
previews, guarded apply and undo, and read-only agent handoffs.
`project_sets.py` validates tracked projects, observes project skill sets and
builds the listing; `project_plans.py` builds previews (with saving estimates
and Codex/Command Code handoffs), applies reviewed plans and undo groups, and
reads bounded change records through `native_profiles`.
`problem_skill.py` is the "Find the problem skill" search. `replay` is a pure
function: a session keeps the ordered names that were on for one agent in one
project and the ordered answers, and the phase, the names to turn off, the
suspects and the most questions left are derived by replaying them, so going
back is dropping the last answer. The rest keeps one private session file
(`<data>/problem-skill.json`, mode 0600, bounded, strictly validated, no skill
text, not SQLite) and moves it through `project_plans` only: each step undoes
the previous change, then previews and applies the next one under a mutation
lock. It never writes agent settings itself and adds no CLI command or Store
method. Every state change saves a new `rev` token; answer, back, resume, finish
and keep-off must carry the current one (a stale one is 409 `step_mismatch` with
the current state), and no decision reads the clock. Its own change is found by
a group id it saves before the write (`next_id`) and the agent, so a change to
another agent never interrupts it. When the settings file changed under the
search, `finish`, "Carry on" and keep-off go through `skill_recovery` instead of
refusing. `GET ?view=notice` returns counts only; `GET ?project=&agent=` returns
the start check (how many skills, those Sneck can't control, the engine's name
limit). Bodies over 64 KiB are 413.
`skill_recovery.py` is the other way back when an exact undo is refused. It
never writes settings itself: it asks `project_plans` for an ordinary preview and
apply (group kind `recover`) on the file as it is now with `keep` = the skills on
at the start plus everything on now, then reads the file again (`status`
`recovered`, `partly` or `unchecked`; an unreadable file is never called "back
on"). "On at the start" comes from the change record's saved preimage, read in a
temporary folder. It says the true cause of a failed write (full disk, read-only
folder, moved project) and, when nothing can be done, which skills may still be
off, where, and what to do (`RecoveryError.extra.may_be_off`); nothing is deleted
then. `pause_status` and `superseded` decide whether a pause whose file changed
is still on: a changed row is over once a newer Sneck change for the same
project and agent is still in effect (linked by pre/post file hashes, then by the
record order already used), and returns if that change is undone. An outside
edit alone never ends a pause.
`rule_sections.py` is the pure core of "Move rules into skills": it cuts one
instruction file's text into sections at Markdown headings outside code fences
(ATX and setext, front matter and HTML comments skipped, text before the first
heading is a section, every line in exactly one section), counts lines and
tokens with `tokens.count_tokens`, answers "Keep as a rule", "Could be a skill"
or "You decide" with one reason and up to three quoted lines from fixed word and
shape signals (no AI, no network), and builds the New skill draft (name,
"Use when ..." description, body) and the one-line pointer. It reads no file.
`rules_to_skills.py` is the thin file side: it takes the file list, the byte
bound and the rule for links that leave the project from `conflicts`
(`instruction_files`, `outside_project`, `MAX_FILE_BYTES`), reads each file once
through `file_reads`, labels paths with `~`, checks a project with
`project_sets.resolve_listed` (tracked projects only) and binds a section to the
SHA-256 of the bytes it listed. It writes nothing. `markdown_blocks` gained
`lines_with_fences`, the same fence rule that also says where a block opens.

`pause_all.py` is "Pause all skills". It previews, applies and resumes through
`project_plans` only (keep nothing; the group record carries `kind: "pause"`)
and never writes agent settings. `get_state` reads which projects are paused
from the change records and the settings files as they are now. `preview` and
`apply` refuse, writing nothing, while a problem-skill search file exists, the
project is paused or nothing is on; `apply` runs those
checks inside the settings lock through the `guard` argument of
`project_plans.apply_project_skills`. `resume` is the group's ordinary undo,
exact when nothing else touched the file and verified byte for byte afterwards;
a row whose file changed is turned back on through `skill_recovery`, keeping the
other edit, and names must come from the change record or the files (else
`resume_unknown`, nothing written). A pause may sit on top of an open choice:
Resume undoes only the pause group. `get_state` takes the lock without waiting
and answers `busy` instead of a half-done pause.
`project_plans.live_pause` and `group_of` give it the group state, and
`problem_skill.has_session` lets it see an open search; a search does not start
in a paused project. `native_profiles._group_fields` accepts the optional
`kind` (a short lowercase word) and drops nothing else. No CLI command, Store
method, SQLite change or runtime dependency.
`skill_checks.py` builds the per-agent checks behind "Why isn't this skill
used?" and `doctor --explain --skill`; it holds the table of documented agent
rules with their sources. `cloud_reach.py` answers whether a Claude cloud
session can load a skill, for that page, `doctor --explain --skill` and the
`cloud_reach` section of `doctor --hygiene`. It compares project copies with
Git's `HEAD` and upstream branch (`ls-tree`, 5 seconds, no transport allowed,
so an untrusted partial clone cannot start its own program) and reads the
claude.ai skills already synced under `~/.claude/skills/synced`. It cannot see
the account, so without a complete sync it answers "can't tell".
`import_check.py` runs the validator and the local
risk scan over an archive's skills for the import preview.
See @docs/54-usage-lifecycle-lock-native-profiles-2026-11-20.md.

## Picker

`cli_picker.py` dispatches `picker preview`, `picker install`,
`picker remove`, `picker status` and `picker test` without bootstrapping the
SQLite index and renders sanitized text or versioned JSON. `picker.py` owns
the `sneck-pick` program lookup and `--version` check, the stable copy under
`DATA/picker/bin/`, the guarded settings writes and private backups, Codex
POSIX and Windows shell quoting, missing settings-folder creation with 0700,
read-only status checks, the installed-hook probe with a temporary data
folder, Codex hook trust state, index facts from the read-only `index-info`
command including built and total skills, optional `problem`
(`too_many_skills`, `building`, `index_too_large`) and `skillLimit`, derived
index health with preview/install recovery advice, the install-time `build`
command with a 60 second timeout (including repair of a missing, unreadable,
partial, stale or incomplete index without rewriting current settings or the
program copy, and rollback of the copy, index, created directories and
failed-attempt receipts), and validation of the `explain` contract (`pick`,
`silentReason` including `building`, `too_many_skills` and `index_too_large`,
numeric `results` scores, `skills`, `blockedReasons`). The install snapshot
accepts index files up to 128 MiB, matching the Rust cap; restore leaves an
unchanged index untouched (preserving bytes, inode and mtime) and restores the
snapshot bytes, mode and mtime after a partial build. Index files over 128 MiB
are reported with manual-removal advice (`manual-index` preview, no automatic
snapshot or deletion). Status executes only the
canonical user-settings copy entry; foreign and project entries are reported
but not run, and only the trusted copy or source program runs `index-info`.
Remove matches
the exact copy and data folder, scans every raw hook source for copy
references, keeps the last 10 backups per agent, and ties file-deletion
receipts to the current file revision. It reads Claude Code managed settings
from the documented per-OS directories including `managed-settings.d`,
merging files in order with arrays unioned, nested blocks merged key by key
and later scalar values replacing earlier ones, and reports
`strictPluginOnlyCustomization` blocks for hooks or skills. The preview plan
token binds settings, program and paths but not derived index state, so a hook
independently finishing an index build does not stale it. It reuses
`agents.config_root` and ignores relative config environment paths like the
hook. The embedded word
data notices are available with `sneck-pick --notices`. It shares format,
staged replace and
diff-suppression helpers with `native_profiles.py`. It adds no Store method,
SQLite schema change, REST route or web UI. See @docs/03-cli-surface.md.

## `cli_ai.py`

**[SPEC] Approved A14 CLI/CI.** `cmd_ai` implements the `ai trigger-test --saved`
handler behind the stable CLI adapter. It defaults to no-send estimation and
uses `ai_skills.trigger_test` with a baseline preflight over the same captured
inputs/configuration used for sending. It emits schema-versioned JSON or
sanitized human text and recomputes complete integer routing counts for a
conservative, optional regression gate. Prompt, model/endpoint, seed/repeats
and routing-version mismatches cannot pass; listing changes are disclosed.
It writes no skill or SQLite state. Contract: @docs/42-ai-cli-ci-2026-11-09.md.

## `webapp.py`

Stdlib web backend for the web UI: `WebAppHandler` (routes under `/api/`, static files from `webui/`), `WebAppServer` (ThreadingHTTPServer, 127.0.0.1), `run()` entry (trusted optional browser open, Ctrl+C handling). Internal policy modules keep request security (`web_security.py`), JSON serialization/body parsing (`web_serialization.py`), and multipart folder upload staging (`web_upload.py`) in their owning modules. Scope-aware endpoints (`?scope=` on skills/search, `/api/scopes`, `/api/sync`, `/api/install`). Full endpoint table: @docs/08-web-ui.md.

## `webui/` (frontend)

**[NOTE]** `/` serves the Paper interface from `sneck/webui/`. Legacy
`/v2/` and `/classic/` paths redirect there. The four places are Skills,
Needs attention, Trash & backups and Advanced.

`index.html` hosts the shell, inline screens and dialogs. `app.js` mounts
the registered features. `state.js` composes shared state and actions.
`table.js`, `attention.js`, `webui/tracking.js`, `reader.js`, `editor.js`,
`recovery.js`, `dialog.js` and `shell.js` own their workflows.
`router.js` owns hash
routes and redirects. `model.js` provides derived state and the tool catalog.
`screen-*.js` registers screens, `ui-*.js` registers shared components, and
`palette.js` provides the command palette. `library-tools.js` handles exact
selection and reviewed batches. `tool-center.js` provides the tool shell and
tool workflows. `preferences.js` provides preference storage and defaults.
`ai-center.js`, `ai-diagnostic.js` and `ai-review-tools.js` provide AI tools,
using the request confirmation in `ai-request.js`. `ai-panel.js` shows one of
them beside the Skill page.
`domain.js` provides transport, formatting and escaped Markdown. Vue and
markdown-it are vendored in `static/vendor/`. `webui/compiled/` is written by
`tools/webui_build/build.mjs`; `compiled_ui.py` decides whether it or the sources
are served (@docs/08-web-ui.md).

Paper's token, component and layout styles load before `styles.css` and
`tools.css`. Stored-template reads and PATCH field handling live in
`webapp.py`. See @docs/08-web-ui.md for the current route and workflow map.

## `errors.py`

Leaf module holding the exception hierarchy: `StoreError`, `SkillNotFound`,
`LockTimeoutError` (`status = 409`) and `StoreLayoutError` (`status = 404`). It
imports nothing from `sneck`, so modules that only need to raise or catch
these errors do not import the whole Store and the import cycle is broken.
`store.py` re-exports all four, so `from sneck.store import StoreError`
keeps working and both paths name the same class (R15).

## `store.py`

`Store` class (FS + SQLite index); the exception classes it uses are re-exported from `errors.py`. Public API and schema: @docs/04-store-api.md. **Return-type traps**: `export()`/`backup()` return a `Path`; `db_rebuild()` returns `{"added", "updated", "removed"}`. Filesystem paths derived from names go through the shared canonical-name and resolved-root guards. Live skill directories are always recorded `status='active'` (stale `'trashed'` rows are reactivated via `_upsert_entry`/`resync`, including a post-sync resync when sync commits into the global scope). Text mutations use atomic sibling-temp writes, fsync, replacement, and the same-process per-skill lock shared by `create`/`edit`/`remove`/`disable`/`enable`/`restore` (`documents.skill_lock`); every mutation also takes the library-wide index lock at `<data>/skills/.sneck-index-lock` (`index_lock_path`) so a whole-tree scan cannot interleave, and `restore`/`purge_trash` additionally serialize on `<data>/trash/.trash-lock`; `doctor()` reports transaction artifacts, temporary files, stale snapshots, and FS/index drift. Archive imports preflight tar or ZIP members into a private temporary directory, enforce compressed/expanded/member/path/nesting/ratio budgets, reject duplicate/path/special members, validate the strict versioned manifest and extracted frontmatter names, fail malformed streams as clean `StoreError`, preserve the original destination when commit staging fails, verify optional content hashes, and use `tarfile.data_filter` when available with a guarded fallback otherwise. ZIP extraction uses explicit contained paths and rejects symlink-bit entries because ZIP has no equivalent safe extraction filter, and the compression-ratio budget is enforced per member as well as per archive. Per-skill commits run under the shared index and destination locks. They stage a complete replacement beside its target, verify content hashes when present and report failures in `skipped`. Full-archive trash, templates and catalog metadata use the same sibling staging and roll back as a group if installation or trash index reconciliation fails. A blocked rollback reports the private backup directory, which `resync` preserves. `purge_trash` wraps filesystem failures as `StoreError`. Internals: `_connect()` (sqlite3.Row, foreign_keys=ON), `_init_db()`, `loader.load_skill()`, `_upsert_entry()`, `_scan_dir()`.

## `catalog.py`

Filesystem-owned manager metadata at `<data>/catalog/metadata.json`: bounded
tags keyed by canonical skill name and saved profiles containing member names
and target scopes/consumers. `load_catalog()`/`save_catalog()` use atomic
writes and a mutation lock; `profile_preview()` derives observed, disabled,
divergent, and missing states from current scope rows. `plan_hash()` binds a
batch preview to exact physical targets and operation options. It does not
write SQLite or change skill documents. Full archive support is implemented in
`archive.py`/`Store.export()`/`Store.import_`; the decision record is
@docs/ADR-006-catalog-metadata-and-batch-plans.md.

## `adapters.py`

Read-only consumer adapter catalog derived from `effective.CONSUMERS` and the
primary root-discovery evidence. It exposes candidate roots, tiered precedence
evidence, reload guidance, verification date, and explicit unknown-precedence
status. A candidate root carries `scope`, `relative_path`, `absolute_path` or
`home_path` (the home-relative spec added 2026-11-07), with `path_known`
distinguishing a documented-but-unreadable tier. `project_observation()`
validates resolved project containment and
redacts outside paths; `workspaces_payload()` combines that observation with
adapter records. No project or consumer binding is persisted. Decision record:
@docs/ADR-007-adapter-catalog-and-project-workspaces.md.

## `scopes.py`

Scope list rows additionally expose derived `physical_root` and
`physical_path` observations for the logical-library UI; aliases to one
resolved document can be grouped once without becoming a new source of truth.

Scope model + operations for per-agent skill dirs. `Scope` dataclass (id, label, base, kind, writable, recursive, supported, consumer, project). `known_scopes()` (global + claude-code, codex, cursor, opencode, gemini, antigravity, commandcode, agents + project-local). `list_scopes()` exposes root availability and discovery metadata; when given merged records it still walks the global folder for membership (unindexed, malformed and husk truth) but reuses observed token totals from records whose provenance matches that path; `list_all()` deduplicates resolved physical roots for aggregate views while keeping *distinct* instances apart, so two same-name skills inside one recursive scope are both listed and both carry the `duplicated`/`divergent` states; direct ids remain addressable. Scope records expose observed instance states (`active`, `disabled`, `invalid`, `duplicated`, `divergent`, `unmanaged`, and `unaddressable` for a name that fails `NAME_RE`, which is paired with `addressable: false` on the row); precedence-based `shadowed`/effective resolution remains approval-gated. `find_duplicates()` (same-name cross-scope groups with scopes/descriptions-differ/records; read-only over `list_all()`), `get_skill()`, `get_raw()`, `create_skill()`, `edit_skill()`, `remove_skill()` (trash at `<scope-base>/../trash`), `toggle_skill()`, `sync_skill()` (skips duplicate physical target roots), and `search_all()`. `search_all()` ranks global rows from a **single** `SELECT` over the existing `Store._index_rows` read seam (`status = 'active'`, filtered by on-disk names like `Store._search_uncached`), then attaches the same `Store.list()` observation shape only to matched rows; callers such as CLI may pass their requested Store, while omitted stores retain the injectable adapter behavior. **[SPEC]** The body *source* is deliberately still the index, exactly as `Store.search()` has always used it, so the CLI and the web route keep agreeing on what a body match means. The previous per-row `Store.get()` was **waste, not authority**: `Store.get()` returns `body` from the index and spends its document read filling `Store._OBSERVED_KEYS`, which this caller discarded entirely — so it re-read and re-hashed every document in the library to derive metadata nobody looked at. The reuse cache could not help, because proving the bytes unchanged *is* the file read. No new public `Store` method was added (locked-constraint 5); `scopes` already reaches private `Store` read seams (`_index_rows`, `_observe_index_row`, `_skill_names_on_disk`, `_check_store_layout`). A query past the matcher's bounds raises `search.SearchLimitError`, a `StoreError` (and `ValueError`), so library and scope search fail the same way. Agent-scope writes go straight to the agent dir (no DB). Global scope delegates to the injected `Store`; that injection is a `ContextVar` (per-thread, rebound per request by the web server), so two in-process servers on different data dirs cannot cross over. `known_scopes()` and `scan_scope("global")` share one identity for the global root: the injected Store's own tree when one is injected, otherwise the environment-derived data dir.

## `documents.py`, `clock.py`, `read_flights.py`, `file_reads.py`

`documents.py` owns enabled/disabled document names, strict and replacement
UTF-8 reads, conflict detection and the locked enable/disable rename. Its
callers own the surrounding Store/index or agent-scope transaction.
`clock.py` owns UTC record and filename timestamp formats. `read_flights.py`
shares only simultaneous reads, publishes errors/interrupts to waiters and
keeps nested results independent; each waiter gets one pre-made independent
copy (`document_cache.copy_value`, with `deepcopy` fallback for non-JSON
objects) and completed reads are never cached.
`file_reads.py` acquires a regular-file descriptor and reads no more than the
caller's byte limit plus one detection byte. Native settings, evals and
lockfiles retain their separate parsers, limits, error shapes and link policies.
`read_whole_regular_file` has no size limit and follows links; skill documents are
read through it, so a pipe or device raises `OSError` instead of blocking.

## `doctor.py`, `batch.py`

**[SPEC] 2026-11-17 performance follow-up.** Combined Doctor/hygiene for a
single agent scope shares one diagnostic scan within that request. Doctor
keeps husks; hygiene filters them and refreshes affected duplicate annotations.
Root-probe failures and recursive document-named directories retain separate
scan behavior, including genuine errors. Standalone/global/all paths and
freshness across requests are unchanged. This is not a persistent cache;
measurements and scope limits are in
@docs/50-rust-size-and-performance-assessment-2026-11-17.md.


`doctor_report()` composes global/index, agent filesystem and optional hygiene
reports for both frontends. Agent doctor uses the scope scanner's managed-peer
link policy and reports root scan failures as degraded. Recursive discovery
remains best-effort: an inaccessible descendant is not proof of a complete
scan, and a grouping directory without a document is not reported as a skill.
`batch.py` owns exact-target preview/execute, plan bindings, tree evidence and
per-item application; HTTP handles request/response adaptation.

**[SPEC] 2026-12-23.** A batch resolves its targets with
`scopes.list_named(names)`: the rows of `list_all()` with those names, from
every scope, without opening any other skill's document. Rows and plan IDs are
the same as before. `hygiene_hints_report()` is the short form behind
`hints=1` (@docs/08-web-ui.md). `doctor --scope all --hygiene` reads each agent
scope once: `scopes.list_all_sharing(scanned)` builds the `list_all()` rows from
the hygiene scan. A scope whose scan reported any problem is read again.

## `insights.py`

The documented advisory API remains available: consumer views, two/three-way
skill diffs, ownership/provenance evidence, update/quarantine plans, registry
previews, provider-neutral eval plans/scores and bundle policy. Shared risk,
registry and install implementations remain in their owning modules; the
compatibility facade preserves strict legacy input rejection and `ValueError`
contracts. It does not import the CLI or HTTP adapter.

## `loader.py` and `document_cache.py`

**[SPEC] 2026-12-23.** `scan_dir(loader=...)` has two narrow loaders.
`presence_loader` names a skill without opening its document; it serves counts
(`list_scopes(counts_only=True)`) and `scopes.scopes_holding(name)`.
`named_loader(names)` opens only the named folders. Both list the same skills
as the full loader.

Shared SKILL.md loader + directory scanner (`load_skill`, `scan_dir`) used by both Store and scopes — keeps FS parsing consistent (frontmatter parse, token estimate, disabled detection, derived observations, and recursive discovery).

**[SPEC] Bounded derived-record reuse.** `document_cache.py` owns the cache.
`load_skill(..., reuse=True)` reuses a
previously derived record instead of re-parsing, re-hashing and re-estimating an
unchanged document. The key is the **sha256 of the document bytes** plus the
filesystem facts that are *not* facts about those bytes — `disabled`,
`document_conflict`, `decode_error` — plus the document path, which leads the key
because the derived record reports it verbatim as `provenance.path` (two callers
spell the same physical file differently and each keeps its own spelling).
`os.path.realpath` was the obvious identity and was measured: one `lstat` per path
component for no gain, since `scan_dir` hands every scope the same resolved root.

The content hash is deliberate and is **not** the `(mtime_ns, size)` key the audit
recommended. An `(mtime_ns, size)` key is blind by construction to a same-size edit
landing inside the filesystem's mtime granularity — 1 s on HFS+, 2 s on FAT,
routinely 1 s on network mounts — and this repository has macOS and Windows legs.
Reading the document is required to learn the hash anyway, and it is the cheapest
part of the work, so the guarantee is exact rather than statistical.

Three measured facts shape the design:

- **Reuse is a process-local warm win, not a per-request one.** The audit's
  "scoped to one request" scoping buys a cold request nothing — instrumented at
  exactly 1.00 parse per row per request. Warm dominates because `webui/app.js`
  calls `loadSkills()` after ~20 mutation sites and deliberately never caches a
  completed read. Interleaved A/B, 9 alternating rounds, hermetic `HOME` and data
  dir: 1,200 rows warm 387.5 → 273.5 ms (−29.4%) / cold 424.9 → 419.7 ms (−1.2%);
  2,000 rows warm 711.1 → 495.6 ms (−30.3%) / cold 655.0 → 655.6 ms (+0.1%). Cold
  is flat and reported as flat; GC churn from retention is the largest residual,
  about 6 points of cold cost.
- **A bounded LRU cannot beat a sequential scan larger than itself.**
  `document_reuse_worthwhile(document_count, root=None)` measures up front and
  returns `False` above `MAX_DOCUMENT_CACHE = 8192` (raised from 4,096 on
  2026-12-20 to fit more records from large libraries and their agent
  copies). Above the bound `scan_dir` passes `reuse=False` — the caller
  keeps exactly its pre-reuse behaviour with none of
  its cost. Measured at 5,000 documents through a 1,000-entry bound, the second
  pass re-derived 5,001 documents: 0% reuse, strictly worse than no cache.
  Retained entries count toward the bound, but entries under the scanned *root*
  are the ones this scan re-observes, so they do not: counting them again
  disabled reuse after a merged 2,372-document request had filled the cache
  (2,372 retained + 2,000 scanned > 4,096 although all 2,000 lookups were
  already hits). Omitting *root* keeps the older all-retained count. Combined
  sets above the bound still lose: 8 scopes x 700 documents, warm, took 821.4
  ms with reuse off, 892.0 ms judging each scope alone and 872.3 ms counting
  occupancy. The largest library measured on a real machine was about 1,965
  documents. Each entry in the measured fixture held about 3.5 KiB, for
  about 28 MiB at 8,192 such entries. An additional 64 MiB budget charges
  the Python keys and values retained by the cache. Large records can be
  served as usual even if they do not fit in that budget.
- **Token counts reuse the content hash.** `tokens.count_tokens()` keeps a
  bounded process-local count cache keyed by the document content SHA-256
  (`load_skill` hashes the bytes once and passes it to the document cache key,
  token count and observations); changed bytes miss and are recounted.
- **A hit re-stamps `observed_at` on the copy that leaves the cache.** A hit is
  still a real observation — the bytes were re-read and hashed to prove they are
  the same bytes — so `observed_at` must say when *this read* happened. The stored
  entry is not mutated and no content-derived field is re-stamped. This matters
  beyond the agent-scope path: `observed_at` is listed in the `Store` class's
  `_OBSERVED_KEYS` tuple, so the global path is affected too.

Registry provenance is deliberately **not** reused. A provenance sidecar is a
filesystem fact rather than a fact about `SKILL.md`'s bytes, so it is re-probed on
every load and a stale or malformed sidecar stays visible as drift. The
containment realpath is likewise retained as a security contract. Every value
leaving the cache is an independent copy (`isolated_record`, bounded depth
`_COPY_MAX_DEPTH = 12`), so no caller and the cache never share an object.

## `observations.py`

Pure, non-persisted document observations: portable versus client-extension
frontmatter partitions, content/metadata SHA-256 hashes, observed timestamp, and
scope/consumer provenance.

## `hygiene.py`

**[SPEC] 2026-12-23.** Findings are the same; the work is smaller.
- `content_memo.ContentMemo` keeps results that depend on text alone: the
  validator's text checks, heading words, normalized-instruction hashes,
  authoring name hints and pair scores.
  It is bounded, in memory only, keyed by SHA-256 and keeps no document text.
  Documents are still read every time, and link targets are checked on disk
  every time.
- Within one report a path is resolved through its already resolved parent;
  links, missing entries and unusual spellings take the full lookup.
- Copies with the same text are compared once. The 100,000-pair budget and
  `candidate_pairs_scored` therefore count pairs of different texts.
- `hygiene_hints()` returns only the similar-skill findings, the Claude Code
  listing estimate and the degraded rows, equal to those parts of
  `hygiene_report()`.
- The `agents_bridge` section is `partial` only when the scan itself hit the
  instance limit. It used to be `partial`, and to name nothing, when any other
  check hit a limit.

Read-only deterministic synthesis over observed scope records. `hygiene_report()`
deduplicates resolved physical instances, reuses `validator.validate_skill()`,
`validator.description_score()`, token estimates, and `source_lock_status()` to
report structural/validation evidence, exact duplicate groups, same-name drift,
bounded near-duplicate candidates, broken references, activation-description
guidance, context limits, source-lock state, largest instances, degraded scans,
an advisory ignored-frontmatter section, and explicitly unavailable signals.
The ignored-frontmatter findings use the pure `key_support` table below: a
top-level key with a documented behavioural effect in Claude Code is reported
(`info`) when a consumer reading that scope documents no such effect — grouped
one finding per key, naming which consumers document it and which do not, and
never claiming the key is rejected. Scopes without a documented key list
(`global`, `commandcode`, `cursor`, project scopes) produce a
`frontmatter-key-support` unavailable signal instead.

Authoring hints are grouped informational evidence from the internal
`authoring.py` helper: example-like content, validation language and local
reference depth. These heuristics never change validation validity.
`normalize_instruction_body()` owns the
narrow exact-instruction comparison normalization; `near_duplicate_candidates()`
uses bounded inverted-index features and weighted Jaccard scores. The module
does not write files, SQLite, caches, history, or network state and exposes no
Store method. Physical findings retain bounded alias `observations` (scope,
path and supplied state flags), with explicit total/truncation above 100
observations. Validation keeps mapping-valued compatibility as an error with
portability guidance, warns once for non-spec top-level keys, and warns when
description plus `when_to_use` exceeds 1,536 characters.

**[SPEC] `claude_listing` — the "what the model sees" estimate (R13).** One
read-only section estimates Claude Code's skill listing from personal
`claude-code` scope instances, enabled Claude Code plugin skills, synced
skills and synced plugins on disk, and project `.claude/skills` instances when
the caller supplied a `project_root` (otherwise `project_skills.state` is
`unavailable` and says so). Project scanning walks from the supplied directory
through its parents to the nearest `.git` repository root, passes a collector
so unreadable roots add `claude-listing` degraded evidence, de-duplicates
records by identity, and marks the project source `partial` with a stated
reason when no `.git` exists above the start folder. The `sources` block reports observed and listed counts for
`personal`, `plugins`, `synced_plugins`, `synced_skills`, `project` and
`bundled`. Plugin skills reuse the existing `.claude-plugin/plugin.json`
discovery: installed marketplace plugins come from `installed_plugins.json`
when `enabledPlugins` enables them in user, project, local or documented
managed settings (highest precedence wins, including `managed-settings.d`),
and skills-dir plugins use `defaultEnabled` unless settings override
`<name>@skills-dir`. Non-boolean `defaultEnabled` values are degraded and not
counted; relative or root-like install paths without a manifest degrade.
Plugin roots are de-duplicated by resolved path and shadowed project copies are
skipped. Command-line `--settings`, `--add-dir` and non-file managed sources
are not observed and appear in `partial_reasons`. Synced plugins under
`~/.claude/plugins/synced` default on unless `<name>@synced` is false or
`syncClaudeAiPlugins` is false; stale folders without `.in_use` are ignored
when markers exist. Synced skills under `~/.claude/skills/synced` are named
`anthropic-skills:<name>` and skipped when `syncClaudeAiSkills` is false.
Plugin skills are namespaced as `<plugin>:<skill>`. Entries are one per listed
skill: a `skillOverrides` state of `off` or `user-invocable-only`, a disabled
or unreadable document, and `disable-model-invocation: true` are excluded,
`name-only` contributes its name only, and every other listed skill contributes
its name plus `min(len(description + when_to_use), cap)`. Marketplace-installed
plugin skills ignore `skillOverrides`. Names with control or format characters
Claude Code refuses are excluded under `excluded.refused_name` with degraded
evidence. A later source with a duplicate listed name is excluded and counted
under `excluded.duplicate_name`. The cap is `skillListingMaxDescChars` from the
same settings sources `native_state` reads, defaulting to 1,536. `listing_chars`
sums the entries, `listing_tokens_estimate` comes from
`tokens.count_tokens()` with its method reported, and the budget is the
`SLASH_COMMAND_TOOL_CHAR_BUDGET` value when it is a positive integer, otherwise
`skillListingBudgetFraction` (default 0.01) times `WINDOWS[window]` with
`budget_chars_estimate = tokens x 4` and the conversion stated as an
assumption. Bundled skills ship inside Claude Code and are never counted; the
real listing is larger. `confidence` is always `partial` for that reason and
for unreadable plugin or settings evidence. `status` is `over_budget_estimate`,
`incomplete` for every under-budget observed total because bundled skills are
unseen, or `unknown` when settings or plugin evidence could not be read. It
also reports
`chars_to_free`, an `over_cap` count and names, and `name_only_candidates`
(R13): listed skills sorted by description size, bounded to 25 with
`total`/`omitted`, each with a home-redacted path and the `freed_chars`
switching to name-only would save. Those candidates are ordered **by size
only** because Claude Code drops descriptions starting with the least-invoked
skills, which this tool cannot observe, so it never claims which descriptions
are actually dropped. One advisory `info` finding appears under
`claude-listing-budget` when the estimate is over budget. `hygiene_report()`
accepts an optional `window` (default `tokens.DEFAULT_WINDOW`; an unknown value
is a clean `HygieneError`). No CLI command, REST route, Store method, SQLite
state, write, or network request is added.

**[SPEC] `agents_bridge` — explain-only H2 (2026-11-08).** With `scope=all`,
`hygiene_report()` lists enabled, readable instances whose scopes (aliases
included) contain `agents` but not `claude-code` and whose name has no `claude-
code` copy, bounded by `MAX_BRIDGE_NAMES = 50`. It cites Claude Code's
documented roots, offers the existing `sync` copy and a caveated manual link as
remedies, emits one `agents-bridge-gap` info finding, and writes nothing. Other
scopes report `state: unavailable`; a truncated scan reports `state: partial`
and names nothing, because the missing copy could be past the limit.

**[SPEC] `agent-parse-risk` (2026-11-13).** Validator warnings in
`validator.SILENT_FAILURE_MESSAGES` (empty frontmatter block, unquoted `: `,
byte-order mark before `---`) become one `agent-parse-risk` warning per
instance; previously the report surfaced only validator errors.

**[SPEC] `codex_config` (2026-11-13).** For the `codex` and `all` scopes the
report adds a home-redacted `codex_config` section from
`native_state.codex_config_dead_entries()` and one `codex-config-dead-entry`
warning when any entry matches no skill; other scopes report it
`unavailable`. Nothing is written.

**[SPEC] `codex_listing` (2026-11-13, round 2).** Estimates Codex's skill
listing from the folders and order Codex 0.177.4 reads: project config-layer
root `<project>/.codex/skills` when `<project>/.codex/config.toml` exists (first),
`$CODEX_HOME/skills`, `~/.agents/skills`, `$CODEX_HOME/skills/.system`, enabled
plugin skill roots from `$CODEX_HOME/plugins/cache`, and each repository
`.agents/skills` from the repository root down to the supplied folder. The same
resolved `SKILL.md` in two roots counts once from the first root; same names in
distinct folders both stay. It excludes `SKILL.md.disabled`,
`[[skills.config]]`-disabled skills and skills whose `agents/openai.yaml` sets
`policy.allow_implicit_invocation: false`. Each root reports observed, listed
and duplicate counts under `sources`; system skills follow the user config's
`skills.bundled.enabled`, and enabled plugins follow `[plugins]` with
`_default.enabled`. Unreadable plugin or settings evidence leaves that source
uncounted and the status unknown. Each line is
`- name: description (file: path)` for description mode, or
`- name: (file: path)` in names-only mode, with the description cut at
1,024 characters and costed `ceil(utf-8 bytes / 4)` tokens; the budget is 2%
of the report window, replaced by an assumed `gpt-5.6` window (and said so)
when the window is not a GPT model. `description_listing` reports names-only
as the Codex 0.176.0 and later default unless the bounded user config sets
`[features] omit_skill_descriptions = false`, which turns descriptions back on;
Doctor does not run Codex or read its installed version, so the rule carries
`version_dependent: true`. Admin `/etc/codex/skills` and remote plugins are not
observed, so `confidence` is `partial`.
One `codex-listing-budget` info finding when over budget (codex#19679,
codex-rs/ext/skills/src/render.rs). Since round 5 a skill whose
`agents/openai.yaml` sets `policy.allow_implicit_invocation: false` is not
counted (Codex marks it `hidden_from_prompt`); such skills are named under
`explicit_only` (bounded to 50) with one `codex-explicit-only-skill` info
finding, because the model may say they do not exist (openai/codex#23454).

**[SPEC] `installed-hidden-code` (2026-12-24).** `installed_code_section()` reads
every prepared instance's real folder once, turned-off skills included, through
`risk_file_listing()` and `risk.hidden_code_scan()`, a narrow part of
`risk_scan()` that is cheap enough for a whole library. One warning per skill
appears for `remote-exec`, `decoded-exec`, `decode-and-run` or
`bundled-package` above low severity, or for `run-first` together with a
script that was not read. `run-first` alone is ordinary and is not listed.
Skills with an unread script or a cut-off listing share one
`installed-code-unread` info finding. The section counts `checked`, `flagged`,
`partly_checked` and `not_checked`; reading stops at 128 MiB or 50,000 files.
Plugin folders, skills served by MCP servers and obfuscation beyond these
patterns are not covered, and an empty answer is not a safety verdict.

**[SPEC] `opencode-output-truncation` (2026-11-13, round 2).** An enabled
instance in a scope OpenCode reads (`opencode`, `agents`, `claude-code`)
whose `SKILL.md` exceeds 2,000 lines or 50 KiB gets one warning: OpenCode
keeps only the head of a tool result (opencode#62718). Only documents whose
body is near either limit are opened (bounded at 8 MiB); nothing is written.

**[SPEC] `plugin-member-skill` and `skills_dir_plugins` (2026-11-13, round 4).**
Claude Code loads a skills-directory folder holding `.claude-plugin/plugin.json`
as a plugin `<manifest name>@skills-dir`, with its skills under
`skills/<skill>/` (code.claude.com/docs/en/skills). An instance at
`<folder>/skills/<name>/` whose folder has such a manifest gets one
`plugin-member-skill` info finding: copying only the skill (`sync`,
`npx skills add`) drops the manifest, hooks and `${CLAUDE_PLUGIN_ROOT}`
(vercel-labs/skills#2609). For the `claude-code` and `all` scopes the
`skills_dir_plugins` section lists `~/.claude/skills` children that are plugin
folders (manifest name, `loads_as`, root `SKILL.md` present, nested-skill
count), bounded to 2,000 entries scanned, 50 listed and 200 nested skills
counted. Manifests are read only when regular files (no symlink, no FIFO),
at most 64 KiB; a malformed or deeply nested one is present with no name.
Symlinked plugin folders are not followed. Other scopes report the section
`unavailable`. Nothing is written.

**[SPEC] `opencode-autoinvoke-conflict` (2026-11-13, round 4).** OpenCode maps
`disable-model-invocation` onto `autoinvoke`, and an explicit
`metadata.opencode/autoinvoke` wins when both are set (sst/opencode#52747,
merged 2026-10-02, shipped in v2.0.23). An enabled instance in a scope
OpenCode reads (`opencode`, `agents`, `claude-code`) whose two switches
disagree gets one warning, since one agent offers the skill to the model and
the other hides it. Both switches accept `true/yes/on/1` and
`false/no/off/0`; any other value is ignored.

## `hygiene_*.py`

**[SPEC]** The per-agent analyses behind `hygiene.py` (docs/63). Each module
returns findings or report sections that `hygiene_report()` composes; none
writes anything.

- `hygiene_base.py`: the shared foundation: record identity and sort keys,
  `stable_finding_id`, `make_finding`, `public_instance`, home-path
  redaction (`redacted_path`) and the listing and group bounds.
- `hygiene_claude.py`: the Claude Code skill-listing budget
  (`claude_skill_listing`, `claude_listing_section`) and the agents-to-Claude
  bridge (`agents_bridge_section`).
- `hygiene_codex.py`: the Codex config file and skill-listing budget
  (`codex_config_section`, `codex_listing_section`).
- `installed_code.py`: the hidden-code check over installed skills (`installed_code` section).
- `stale_lines.py`: instruction lines naming a file, script or make target the
  project does not have (`ProjectFacts`, `stale_references`), shared by
  `ai conflicts` and `project_lines.py`. An unclear case is left out.
- `project_lines.py`: that check over every tracked project, for Needs attention
  (`tracked_project_lines`).
- `hygiene_opencode.py`: OpenCode document size and the auto-invoke conflict.
- `hygiene_plugins.py`: plugin-owned skills, Claude Code plugin discovery for
  the listing estimate, and grouped personal skill folders.
- `hygiene_locks.py`: evidence from lockfiles and per-skill source-lock
  sidecars.

## `key_support.py`

Pure, stdlib-only table of the frontmatter keys each consumer documents, copied
from @docs/34-agent-skill-loading-research-2026-11-07.md: `claude-code`,
`claude.ai-api`, `codex`, `gemini`, `antigravity`, `opencode`, `cline`, `kiro`, `amp`, `roo`
and `zed`, each with its source URL. `BEHAVIOURAL_KEYS` is the Claude Code set
that the hygiene finding cares about. `documents(consumer, key)` answers the
one question the finding asks (a dotted entry such as
`metadata.opencode/autoinvoke` documents its top-level key), and `documents_anywhere(key)` checks across the recorded consumers.
`known_consumers()`, `label()`, `source()` and `documented_keys()` expose the
recorded evidence.
Nothing here reads the filesystem, writes, caches, or makes a network request,
and no `Store`/REST/CLI surface is added.

## `registry.py` and `registry_provenance.py`

Stdlib-only skills.sh network boundary used by the existing install surfaces.
`RegistryClient` implements bounded browse/search/curated reads and snapshot
fetches, optional bearer authentication, private auth-scope-isolated cache
entries, explicit stale-cache fallback, and clean response/redirect errors.
`validate_snapshot()` checks canonical text-file paths, resource limits, the
upstream-compatible registry hash, and the manager's framed local
`snapshot_hash()`. `materialize_snapshot()` performs symlink-safe atomic
staging. `registry_provenance.py` maintains and reconciles the credential-free
`.sneck-provenance.json` sidecar; loader observations expose valid
provenance or a fail-closed error. No network request occurs at import time,
SQLite is not used, and no `Store` method is added. Full decisions:
@docs/ADR-005-registry-network-and-provenance.md.

## `source_lock.py`

DEL-07's filesystem-owned evidence and review seam. `source_identity()` accepts
bounded local, Git, archive, and registry identifiers without credentials;
`local_manifest()` hashes a bounded regular-file tree without following
symlinks; and `preview_local_update()` compares every file, distinguishes
missing from inaccessible sources, explains CRLF/LF-only changes, validates the
candidate, and attaches advisory `risk_scan()` findings. `review_local_update()`
creates a stale-detecting review id; `commit_local_update()` requires explicit
approval and a snapshot root before atomically replacing the target; and
`restore_source_snapshot()` provides an explicit rollback seam. The
`.sneck-source-lock.json` sidecar is bounded, atomic, owner-only, and
excluded from content hashes. `MAX_TOTAL_DIFF_LINES` adds a deterministic
whole-preview budget while preserving per-file bounds and binary-safe evidence.
`risk_file_listing()` gives `risk_scan()` a bounded `{path, contents?}` listing of a staged candidate (symlinks skipped, `SKILL.md` and sidecars left out, at most 50 script files of 256 KiB read as UTF-8, everything else listed by path only); the registry fetch/commit and source-update reviews pass it together with the description, so the bundled-script, bytecode, `ast` and description checks run on real reviews. The caller-facing review/apply workflow lives in `source_update.py`; it adds no
Store method, SQLite state, network, or runtime dependency. Decision record:
@docs/ADR-008-source-lock-and-update-preview.md.

## `source_update.py`

Filesystem-owned orchestration for the approved safe local update workflow.
`prepare_local_update()` and `prepare_snapshot_update()` resolve one observed
physical scope instance, normalize a private candidate, persist bounded
expiring review evidence, and return validation, advisory-risk, diff, identity,
activation, and recovery evidence. `commit_update_review()` applies only the
unchanged staged candidate through `source_lock.commit_local_update()`, marks
the review single-use, reconciles the global index after filesystem success,
and retains opaque whole-tree snapshots. `read_update_review()`,
`cancel_update_review()`, and `list_update_snapshots()` are module functions,
not Store methods. Review artifacts live below private
`source-update-reviews/`; snapshots live below
`source-update-snapshots/`. Stable `SourceUpdateError.code` values are mapped
by the CLI and REST adapters; no staged private path or credential-bearing
source identity is returned.

## `review_artifacts.py`

**[SPEC]** Shared review mechanics for registry installs, source updates and
backup sync: id/header/status checks, expiry interpretation, JSON encoding,
credential-key rejection, size checks and private registry writes. The callers
retain storage layouts, TTL/size policies, JSON framing, public projections,
exception classes/codes, locks and cleanup. Backup sync preserves unnormalized
symlink ancestry checks; source updates and sync retain `atomic_write_text` and
its directory-move failure cleanup. The module is covered by the complexity
ratchet and `tests/test_review_plumbing_characterization.py` plus
`tests/test_review_artifact_failures.py`.

## `backup_sync.py`

DEL-09 review-first planning and integration seam. `build_manifest()`
normalizes bounded, sorted skill/file digests with credential-free source
labels; `dry_run()` reports exact local and remote changes plus three-way
conflicts; `three_way_plan()` keeps the default conflict action at review and
reports explicit keep-mine, use-remote, or keep-both choices; and
`interrupted_sync()` exposes completed/pending work and a retryable snapshot
handle. `git_remote_info()` and `git_fetch()` use a trusted Git executable,
delegate auth to configured Git helpers/SSH agents, and reject credential-
bearing remote URLs. Every Git invocation pins program-executing configuration (`core.sshCommand`, `core.fsmonitor`, `core.hooksPath`, `core.askPass`, `core.gitProxy`, `diff.external`, `uploadpack.packObjectsHook`, `ext`/`file` protocols) with `-c`, sets `GIT_SSH_COMMAND=ssh` and `GIT_CONFIG_NOSYSTEM=1`, and drops inherited `GIT_SSH`/proxy/askpass variables, so a hostile repository's local config cannot run a program (R16). `prepare_sync_review()`/`read_sync_review()` persist and
inspect private expiring manifests and plans; `commit_sync_review()` rechecks
the candidate and applies only through the existing source-lock snapshot,
atomic replacement, and rollback seam. No CLI command, Store method, or
SQLite state is added. Decision record:
@docs/ADR-009-backup-sync-dry-run-planner.md.

## Sidecar bindings and agent recovery

**[SPEC]** `sidecar_binding.py` records physical install path and sidecar-byte
digest under the private manager data root. Copied, edited or preexisting
unrecorded provenance/source-lock files do not become trusted declarations.
`scopes.scope_trash_list()` and `restore_trashed()` provide bounded agent-scope
trash discovery and exact-copy restore; the existing REST trash endpoints
select the requested scope. `loader.scan_dir(link_roots=...)` and scope reads
can inspect directory links contained in another known agent root, mark them
`read_only`/`link_followed`, and retain their physical alias identity. Writes
continue to use the original containment path; the global store never opts in.

## `bundles.py`

Pure DEL-10 integrity foundation. `canonical_manifest()` accepts a bounded
version-1 member manifest and produces deterministic bytes; `bundle_digest()`
hashes those bytes; `sign_manifest()` and `verify_manifest()` provide detached
HMAC-SHA256 evidence with key fingerprints, tamper/wrong-key/revocation
reasons, and the explicit limitation that this is shared-secret group
integrity only. The module never reads keys from the environment, creates an
archive, transports a key, publishes, imports, writes, or adds CLI/REST/Store/
SQLite behavior. The crypto/distribution/metadata policy and the unimplemented
archive boundary remain in @docs/ADR-004-team-sharing-signed-bundles.md.

## `web_security.py`, `web_serialization.py`, `web_upload.py`

Private stdlib-only web policy modules. They own loopback **request** validation (`web_security.validate_request` runs for `GET`/`HEAD` as well as the mutating verbs), JSON body/response helpers, multipart parsing, bounded upload staging, and per-skill upload results. Upload staging decides each destination path before writing (`web_upload._plan_staging`), so a filename that is both a file and a directory in one upload — in either part order — is a clean `400` naming the conflict rather than a raw `IsADirectoryError` HTTP 500, and no raw exception text becomes the client's error message (SEC-6). `webapp.py` retains compatibility wrappers and route ownership.

## `diagnostics.py`

Private stderr-only diagnostics for recovery and optional-enrichment failures; it does not change public return values or REST/CLI schemas. CLI Doctor adds a bounded `degraded` entry when JSON enrichment is incomplete, while human output retains the base result and points to stderr diagnostics.

## `launcher_security.py`

`trusted_executable()` is the shared resolver for the dev-only browser harness
and optional desktop launcher. It checks that a PATH candidate resolves to a
regular executable, skips unsafe earlier matches, and on POSIX requires the
file and its parent directories to be owned by the current user/root and not
writable by other users (with the standard sticky-directory exception for
temporary roots). The browser harness keeps Chrome's sandbox enabled and pins
its ephemeral DevTools listener to `127.0.0.1`.

## `check_complexity.py`

Repository-only AST complexity ratchet over every package module. `complexity-baseline.json` records each function's complexity; the check fails on new over-budget functions or metric increases.

## `atomic_io.py`, `tree_hash.py`, `archive.py`, `archive_plan.py`, `path_safety.py`, `root_discovery.py`

Internal policy modules extracted from the former Store/scopes hotspots. They
own atomic text writes and tree hashes, archive preflight/extraction/staged
commit behavior, trusted data-root validation, resolved root-containment, and
physical-root/capability/instance-state observations. `archive_plan.py`
builds import review evidence and leaves live application to Store.
`archive.open_tar()`
reads a tar through a position-capped decompressed view (`_BoundedReader`,
`MAX_ARCHIVE_DECOMPRESSED_BYTES`) and validation walks members one header at a
time, so no cap waits for a full `getmembers()` listing (R1). `paths.py` remains a
compatibility adapter for the existing containment function names.
`path_safety.contained_entry_under()` uses string joins for plain components and
a re-entrant thread-local `containment_memo()` opened for read-only HTTP requests
and library sweeps; each request starts with an empty memo, so every request
still observes current links and paths while repeated checks in one read share
results. `path_safety.parts_below()` answers "is this resolved path below that
root" by comparing text, and leaves Windows, relative roots and `/` to `pathlib`.

## `effective.py`

Read-only effective-resolution diagnostic behind `doctor --explain CONSUMER
[--project DIR] [--skill NAME]` and `GET /api/doctor?explain=…` (issue #12).
`explain()` derives, at read time, which instance of a skill a consumer would
load for one `(consumer, project-CWD, skill)` triple, and returns a
JSON-serialisable report: `resolution`, `policy`, per-skill `winner`,
`shadowed` (each entry carries the winning tier as `shadowed_by`), `also_loads`,
the `tiers` actually read with their `instances`/`skipped` detail, `warnings`,
`unobservable_tiers`, and the cited `source` URL. A root spec is one of
`scope` (a facade root), `rel` (project-relative), `path` (absolute), or
`home` (resolved against `paths.home_dir()` at read time). A `home` root is
confined and redacted exactly like a `path` root: it is never inside the
manager data directory, so the HTTP boundary replaces it with the redaction
marker. Every precedence row lives in `CONSUMERS` and is sourced from
@docs/12-agent-root-discovery-2026-09-08.md, refreshed from
@docs/34-agent-skill-loading-research-2026-11-07.md: `commandcode` documents a
six-way order (project `.commandcode/` > project `.agents/` > user
`~/.commandcode/` > user `~/.agents/` > extras > bundled), `codex` an explicit
no-merge policy (so `policy: "no-merge"` elects no winner and reports every
copy), `claude-code` personal > project with nested copies both loading,
`gemini` built-in < extension < user < workspace with `.agents/skills` above
`.gemini/skills` at the same level, `antigravity` project > its own home folder
(docs/66; `undecided_with` on a tier names the higher tiers it has no documented
order against, and such a clash is `ambiguous`), and `opencode` built-in <
`.claude/skills` < `.agents/skills` < `~/.config/opencode/skills` < project
`.opencode/skills` < explicit `skills` config (its config tier is unobservable,
so a lower win is provisional; the earlier "no documented order" row was
corrected on 2026-11-07). The ordered additions are `cline` (global > project;
its three project roots tie as `ambiguous`), `kiro` (workspace > global), `amp`
(first `name` in its documented search order), `roo` (project > global,
`.roo` > `.agents`, mode-specific > generic, with four unobservable
mode-specific tiers), and `zed` (project > user). `cursor`, `copilot` and
`devin` publish roots but no same-name order, so they stay
`undocumented-precedence`. Consumers therefore never get an invented winner: an
unrecorded order yields `undocumented-precedence`, and an unknown consumer
yields `unknown-consumer` with the known list. A missing project directory yields
`missing-project`; a documented tier whose path this tool cannot read
(`path_known: False`, e.g. Claude's enterprise tier, Codex `SYSTEM`, Command
Code `extras`/`bundled`) is reported as unobservable with a warning that a
lower-tier win is provisional. Observed-state vocabulary is reused: `disabled`
(`SKILL.md.disabled` is not loadable as `SKILL.md`) and `invalid` (malformed or
undecodable) instances are reported under `skipped` with a reason and can never
win; a skill with only skipped copies resolves to `no-instances`. Nothing is
persisted — no filesystem write, no SQLite access, no cache, no `Store` method
— and `effective_state` stays `unresolved` (ADR-002). Reads are bounded by
`MAX_ROOTS`/`MAX_INSTANCES`, and the report always carries
`read_only`/`persists_nothing`. The top-level `resolution` is derived from the
per-skill entries rather than asserted from the policy: `no-instances` when no
skill holds one, `partially-resolved` when some do and others do not, and
`both-load-only` when the only loadable copies are nested ones reachable through
a documented both-load rule (whose entry then lists them as `candidates` instead
of claiming no instance exists). Reads are also deduplicated by *physical*
identity: a root reached through a symlink is recorded per tier as an `alias` and
not read twice, so one file is never reported as two candidates or as its own
shadowed copy (ADR-002 invariant 1).

## `install.py`

**[SPEC] One owner for installing (2026-11-09).** Both front-ends call it, so
neither imports the other. It holds the ecosystem runner allowlist
(`install_runner()`, `uvx` refused), the guard on every value forwarded to a
runner (`install_value()`/`install_source()`: the shared character class, at
most 256 characters, no leading `-`, no absolute, traversal or drive-prefixed
shape), the single argv renderer (`install_argv()`/`install_command_line()`),
`run_install()` (120 s timeout as `InstallTimeoutError`, a `StoreError`,
and the last 8,000 characters of each stream), the offline `registry_bridge_plan()` with its
never-verified trust gate, and the two-step registry install:
`registry_fetch()` enforces fetch-then-commit, trust only on commit, and the
global-only target; `prepare_registry_review()` stages, validates and
risk-scans a snapshot and writes the private review; `commit_registry_review()`
re-validates under `registry.registry_review_lock()`, calls `Store.add`, and
writes provenance into the installed copy or purges it. The HTTP adapter
preserves its timeout response (HTTP 500 with command and execution evidence);
the CLI keeps its 4,000-character JSON stream tails and 8,000-character text tails.

## `authoring.py`

Internal, filesystem-free authoring hints over supplied record bodies. At most
three grouped `authoring-smell` findings identify missing example-like content,
missing validation language or links deeper than `references/file.md`. Each
group retains at most 100 supplied instance identities and reports total and
omitted counts. Empty, malformed, non-text and bodies over 200,000 characters
are skipped. Date-based staleness is not inferred.

## `risk.py`

`risk_scan()` returns explainable, advisory-only findings (script/link/tool/
pattern checks, bounded hidden-Unicode/bidi/tag code points, and the nine
Phase B checks described below); it never returns a safety verdict or rewrites
input, and a non-dict record raises `ValueError`. `risk_file_listing()` turns a
staged tree into its bounded `{path, contents?}` input. Registry reference
parsing (`registry_reference()`, `owner/repo`, `owner/repo/slug`,
`https://skills.sh/{source}/{slug}`, `https://github.com/owner/repo`; segments
capped at `MAX_REGISTRY_SEGMENT = 96`, other hosts refused) lives in
`registry.py`.

The prose checks also inspect eligible bundled Markdown/configuration text for
remote-instruction wording, credential requests, common token shapes, webhook
and paste endpoints. Recognized secret values and endpoint paths are redacted
before evidence truncation, including older URL/script findings. Hook/MCP
configuration, package lifecycle scripts, archive suffixes, NUL/invalid-UTF-8
text files and files over 1 MiB produce advisory signals. No bundled code or
remote URL is executed or fetched.

Tree inspection caps entries at 256 files, 256 directories and 4,096 visited
directory entries. Eligible text is limited to 50 decoded files, 256 KiB per
file and 2 MiB of actual bounded reads, including rejected growth probes.
Limit omissions and failed text reads produce incomplete-evidence markers.
Supported POSIX systems pin directory/file reads to no-follow descriptors;
fallback platforms retain a concurrent parent-directory replacement window.
This is heuristic evidence, not exhaustive secret or binary detection.

## `context.py`

The `ContextVar` naming the Store that `global` means for the current thread
(`active_store()`, `set_active_store()`, `bound_store()`). It is a leaf so that
`scopes`, `sidecar_binding` and both front-ends share it without importing one
another (SCOPE-10).

## `external_scan.py`

Optional, advisory evidence from an installed NVIDIA SkillSpector. The program is
never imported; `skillspector_evidence()` runs a trusted PATH match
(`launcher_security.trusted_executable`) as an argv list without a shell, on a
private 0700 copy of the staged candidate (a disabled `SKILL.md.disabled` is
renamed in the copy only), with `--format json --output` and, in static mode,
`--no-llm`. It never passes `--transitive`, `--use-shipped-baseline`,
`--recursive` or `--baseline`. The child environment is scrubbed to
`PATH/HOME/LANG/LC_ALL/TMPDIR`; LLM mode adds only the documented provider
variables (`_LLM_ENV`), so a bring-your-own key reaches the tool only when asked
and is never stored or returned. Bounds: 120 s static / 600 s LLM (process group
killed on timeout), 4 MiB report, 200 findings with an `omitted` count, 500
characters per string; `code_snippet` is dropped. Statuses: `completed`,
`incomplete`, `unavailable` (with the reason, including an untrusted
group-writable install), `timeout`, `error`. `scan_options()` normalises the
opt-in (`true`/`"static"`/`"llm"`/`{"llm": bool}`; empty means off) and raises
`StoreError` otherwise. Wired into `install.prepare_registry_review` and
`source_update._prepare_from_source` only; commit and apply never re-run it.
No Store method, SQLite state or runtime dependency.

## `lockfiles.py`

Read-only evidence for lockfiles written by the open-source `skills` CLI
(vercel-labs/skills). `read_lock(path, kind=...)` parses one bounded lockfile and
returns a JSON-safe record; a missing file is `missing`, and malformed JSON, a
non-object root, an unsupported version, a non-dict skill entry, a symlink, or a
file above `MAX_LOCK_BYTES` (4 MiB) is `invalid` with a reason -- it never
raises for a malformed document. Project locks accept versions 1 and 2,
and global locks use version 3. At most
`MAX_LOCK_ENTRIES` (500) entries are kept with an `omitted` count.
`sanitize_name()` reproduces the CLI's directory-name rule (lowercase, each run
of characters outside `[a-z0-9._]` becomes `-`, strip leading/trailing `.`/`-`,
truncate to 255, empty becomes `unnamed-skill`). `safe_source_url()` removes
userinfo, query, and fragment from a `sourceUrl` so no credential is echoed.
`computed_folder_hash(dir, order)` approximates the v1 project's `computedHash`
(relative path bytes followed by file bytes, no separators, under a plain
codepoint or case-insensitive ordering; `.git` and `node_modules` are skipped
and symlinks are not files). `portable_folder_hash(dir)` implements the v2
portable hash with framed UTF-8 paths, normalized text line endings, and
contained link traversal. `skill_folder_tree_sha(dir)` computes the git tree
object SHA-1 used by the global lock's `skillFolderHash`, with blob/tree
headers, git's byte-order entry sort (directories compared with a trailing
`/`), executable/symlink modes, and `.git` skipped. These hashers share a
per-skill budget of `MAX_HASH_FILES` (2,000 files) and `MAX_HASH_BYTES` (64 MiB)
and raise `LockfileTooLarge` above it. `lockfile_evidence(home,
project_root=None, xdg_state_home=None)` compares each declared skill with its
installed copy (`<root>/.agents/skills/<sanitize_name>`), reports
present/disabled/hash status and summary counts, lists undeclared global
installs (bounded), and returns the project lock as `unavailable` when no
project root context exists. A global `skillFolderHash` mismatch is
`differs_from_recorded_tree`; a project `computedHash` outcome that matches
neither ordering is `mismatch_or_unverifiable` with the ICU-collation
explanation. For a supplied project, regular `apm.yml` and `apm.lock.yaml`
files produce separate unavailable signals. The check uses file metadata
only and skips leaf symlinks and directories. `hygiene_report()` folds the
section under `lockfiles`; no Store
method, SQLite state, cache, network request, or write is added.

**[SPEC] 2026-11-17 follow-up.** Evaluated locks also expose `name_collisions`
for different lock keys that sanitize to the same installed folder. Raw lock
keys choose that folder before display truncation. Each evaluated entry has
`source_path` syntax evidence with `resolution: unverified`; it does not resolve
`skillPath` inside the installed folder or claim a unique upstream source.
Hygiene reports collisions and suspicious/unknown source-path declarations
through existing findings. See @docs/49-read-only-compatibility-followups-2026-11-17.md.

## `project_config.py`, `discovery_diagnostics.py`

**[SPEC]** The read-only Codex project observer inspects one supplied project's
skill declarations with bounded no-follow reads, reporting unavailable where
safe descriptor access is unsupported. The personal Claude observer inspects
two-level group layouts independently of native discovery, excluding synced
and plugin roots. Both have explicit unknown/partial outcomes and add no
inventory instances, effective native settings or listing entries. They feed
the existing hygiene report and generic CLI/Quality findings; full bounds and
source distinctions are in @docs/49-read-only-compatibility-followups-2026-11-17.md.

## `ai.py`, `ai_skills.py`

**[SPEC] Bring-your-own-key AI (2026-11-09).** `ai.py` (about 280 lines) is
the orchestration layer of a stdlib-only client for Anthropic Messages and
OpenAI-compatible chat completions (OpenAI, OpenRouter, Gemini's compatibility
endpoint, Ollama, LM Studio, custom). It holds `AiRun`, `extract_json()`,
`untrusted_block()`, the request-local disconnect check
(`client_disconnect_check`) and `test_connection()`; the documented settings,
ledger and error names stay importable from it. The pieces moved out of it:

- `ai_settings.py` owns `<data>/ai/settings.json` (0600 in a 0700 directory),
  the provider presets and quirks, and the key policy: the provider's
  environment variable takes precedence over a stored key,
  `public_settings()` never returns the key, and `resolve_config()` is the
  only place the key leaves.
- `ai_transport.py` owns the provider call: it refuses redirects, bounds
  responses at 2 MiB, retries transient failures (408/409/429/5xx/529 and
  network errors, at most twice, honouring `retry-after` up to 20 s;
  spend-limit and quota codes are final), marks a stable request prefix as an
  Anthropic prompt-cache breakpoint, and asks reasoning models for low effort
  with a 4,096-token thinking allowance. It knows nothing about budgets.
- `ai_ledger.py` owns `<data>/ai/usage.jsonl` (counts and an input hash, never
  content) and `<data>/ai/reservations.json`, the cross-process in-flight
  reservations behind the per-day input-token cap. Oversized ledgers are
  atomically compacted to remove dated rows older than 90 days; append and
  compaction share a cross-process lock.
- `ai_runs.py` owns the saved-run store, `<data>/ai/runs/*.json`.

`AiRun` preflights every call against the per-run and per-day input-token caps
(a call over a cap is refused, not truncated), reserves the day cap through
`ai_ledger`, counts cached input tokens, appends the ledger row and parses JSON
answers with `extract_json()`. `AiRun` checks the requesting client's
connection between calls and before each retry; disconnects save a partial run
with completed-call usage before stopping. The HTTP handler supplies that
request-local check.
`ai_skills.py` runs the trigger test (`trigger_test`) over the agent listing
that `ai_listing.build_listing` builds and the held-out-verified description
rewrite (`improve_description`), and saves runs through `ai_runs`
(`<data>/ai/runs/`). Saved regression prompts (A7) live in
`<data>/ai/prompt-sets/`; a saved-prompt run is compared per skill with the
previous one (`save_prompt_set`, `read_prompt_set`). Prompt replacement supports
an `expected_prompts` precondition to reject stale edits, and preserves up to
500 prompts. The v2 AI pages show saved runs as text and let users view and
remove individual regression prompts. `ai_overlap.py` (A3) judges bounded candidate
pairs in both orders and keeps only conflicts quoted verbatim from the files.
`ai_budget.py` (A4) shortens the largest descriptions when a listing exceeds
its budget and marks each shorter version safe only if it still triggers.
`ai_review.py` (A5) briefs a pending update or registry review; every claim
must quote its file, and risk opinions never change a finding. `ai_evals.py`
(A8) produces with/without-skill outputs for `evals.record_runs`, which grades
them with the case assertions; no model grading. With `trials` above one, each
repeat is its own iteration and `trial_stats.py` (pure, stdlib) reports the paired
lift with a bootstrap interval, an "inconclusive" verdict when the interval
includes zero, fewer than three requests were graded, or there are fewer than
four graded paired observations,
output-token regressions and assertions that never discriminate. `ai_edit.py`
uses the same statistics for current-vs-proposed comparisons, splits an AI edit
into line hunks with `ai_hunks` (unchanged leading and trailing lines are skipped, and a changed
region above 90,000 line comparisons is one hunk so diff time stays bounded),
and restages a review from the accepted hunks without a model call
(`select_hunks`); the old review is cancelled only after the new one is pending,
and a failed cancel retires the new review instead. `AiRun.ask_text` serves
plain-text answers. `ai_ask.py` (A9) answers "which skill fits" from names and
descriptions only and keeps only skills that exist. `ai_port.py` (A10) finds
portability facts without AI (undocumented keys via `key_support`, agent-specific
references) and lets the model explain only those facts. Both are read-only towards skills; no Store method,
CLI command or SQLite state is added. Rules and decisions:
@docs/39-ai-features-research-and-catalogue-2026-11-09.md.

## Shared AI modules

**[SPEC]** The AI features share these leaf modules (docs/63); none sends a
request or writes a skill by itself.

- `ai_errors.py` defines `AiError` (a `StoreError` with a stable `code` and
  `status`), importable without the transport; `ai.py` re-exports it.
- `ai_limits.py` holds the shared defaults and bounds the features and the CLI
  parser read: `MAX_REPEATS`, `MAX_SEED`, `MAX_TRIALS`, `DEFAULT_MAX_CASES`,
  `DEFAULT_MAX_PAIRS`, `DEFAULT_VOTES`.
- `ai_parse.py` reads request flags and model answers defensively
  (`estimate_flag`, `bounded_int`, `answer_field`, `items`, `quote_in`,
  `opinion_row`, size and clipping helpers); a wrong shape yields an empty
  value, never an exception.
- `ai_listing.py` builds the skill listing one agent scope offers a model
  (`build_listing`, `listing_from_records`, `render_listing`): skills hidden
  from the model (disabled, unreadable, `disable-model-invocation`) are left
  out and descriptions are capped as the agents cap them. `egress()` states what
  leaves the machine.
- `ai_routing.py` routes test prompts through a listing and tallies the
  choices (`normalize_prompts`, `generate_prompts`, `route`, `summarize`); the
  trigger test, fit-budget, drafts and description rewrites read its
  per-prompt and per-skill summary.
- `ai_trigger_evidence.py` reads a saved `trigger-test` result as evidence
  (`validate_baseline`, `compare`, `trigger_provenance`, `hit_counts`): is it
  complete, comparable and did it regress. The CLI only prints and sets exit
  codes.
- `ai_trials.py` is the shared trial loop of eval-run, compare-edit and ablate:
  each (trial, case, variant) call runs once in a random order so model drift
  is not confounded with a variant (`run_trials`, `trial_count`, `system_for`).
- `ai_hunks.py` is the line-hunk engine behind a reviewable AI edit (`hunks`,
  `public_hunks`, `merge`, `accepted_ids`); a hunk id hashes its position and
  text, so a stale proposal no longer matches the accepted ids.
- `ai_study_call.py` holds a run to the OpenRouter study's route and shared
  budget (`StudyGuard`, used by `AiRun`); with no active study it does nothing.

## `ai_explain.py`

**[SPEC] Risk-finding explainer (A6, 2026-11-13).** `explain_findings` runs
`risk.risk_scan` over one installed skill's record plus its bounded
`risk_file_listing` (no AI), then asks the model for one opinion per finding:
`likely-real`, `likely-false-positive` or `unclear`. Opinions are returned
beside the unchanged findings; no severity is changed and no finding is
hidden. A false-positive opinion must quote text found in the file it names
(the document body or a listed script); otherwise it becomes `unclear` and is
counted in `uncited_demoted`. Opinions about unknown or repeated finding
indexes are dropped and counted. Skill text is wrapped with
`ai.untrusted_block`; at most 30 findings, a 20,000-character body and 15
script files of 6,000 characters are sent. No findings means no model call;
estimate mode sends nothing. Read-only; runs are saved like other AI runs.
A hostile skill can steer the opinion and supply its own quote; the quote check
proves only that the text exists, which is why opinions never change a finding.

## `ai_draft.py`

**[SPEC] Verified drafting (A11).** `draft_skill` produces a bounded SKILL.md
from an untrusted brief, validates it with `validator.validate_text`, and
rejects name collisions, unsupported frontmatter, descriptions over 1,024
characters and bodies over 500 lines. Validation errors prevent routing and
use. A valid draft is added to the full scope listing for A1 routing, with
generated draft prompts, near misses and a bounded sample of existing skills.
Baseline-versus-augmented routing identifies prompts taken from existing
skills; sample coverage and missing/invalid answers are reported. Estimate
mode sends nothing. Results live in the existing AI run history. The v2 tool
fills the existing New skill form without saving; ordinary explicit creation
remains the write path.

## `ai_concise.py`

**[SPEC] Conciseness advisor (A13).** Deterministic section counts use
`tokens.count_tokens`; headings inside fenced code do not start sections.
The model proposes a shorter primary document and new `references/*.md`
files. Paths, sizes, links and collisions are checked before staging, which
`skill_tree.py` does.
Model output is never written directly to the installed skill. The shared
JSON decoder preserves Markdown fences inside model-returned JSON strings.
Estimate mode
sends nothing and creates no review. Computed primary and reference counts
are reported with their counting method; semantic equivalence is not claimed.

## `skill_tree.py`

The skill folder an AI proposal works on, shared by `ai_concise`, `ai_edit`,
`ai_ablate` and `ai_profiles`. A bounded capture of the whole tree preserves
companions, never follows links and binds the proposal to the observed content
hash across the model call; changed content invalidates it.
`source_update.prepare_local_update` creates the ordinary whole-tree review,
and the existing reviewed commit takes a snapshot and applies it atomically.

## `ai_profiles.py`

**[SPEC] Profile suggestions (A12).** `suggest_profile` first uses
`adapters.project_observation` with server-owned managed roots. Outside or
unavailable projects return redacted errors before project enumeration or
provider calls. Descriptor-anchored scanning collects only extension counts,
known manifest names and top-level directory names, with depth/item limits
and a truncation flag; project files are never opened. The model sees these
signals and bounded skill metadata, with path-like description tokens
redacted. Readable disabled skills are eligible. Invented skill names are
dropped and names are deduplicated. The suggestion writes no catalog entry;
the v2 user confirms a save or overwrite through the existing catalog API.
No native agent settings are changed. Safe scanning requires the same POSIX
descriptor support as conciseness capture.

## `tools/ai_fidelity/run.py`

**[SPEC] Developer-only fidelity preparation.** Consumes a saved prompt set and
its complete saved trigger simulation, validating their exact tuple join and
rejecting tied, missing or invalid choices. Default dry-run starts no child
process. Maintainer-attended execution needs two explicit flags and observes
successful Skill tool calls/results from the agent stream. Failed/incomplete
cases are inconclusive, not no-skill choices. Agreement measures the first
successful skill choice; multiple loads are reported separately. Reports keep
hash provenance and skill/model labels, without raw prompts, transcripts or
stderr. The tool is excluded from distribution artifacts. Its restricted tool
context and absent historical listing snapshot limit what a comparison can
establish. The guarded developer `study_fixture.py` reproduction and sanitized
evidence demonstrate two conclusive synthetic agreements using a native-CLI
simulator adapter; they do not establish general fidelity or validate the
product's HTTP transport. Method: @docs/41-ai-fidelity-study-2026-11-09.md.

## `tools/verify_ai.py`

**[SPEC] Development-only repeat automation.** Runs free AI contracts, verifies
the retained study's exact hashes and recomputed accounting, and optionally
probes an explicitly supplied wheel from an isolated virtual environment with
clean HOME/environment and a fake loopback provider. The existing CI unit matrix
uses its evidence/no-send check and the package job probes the exact built
wheel before upload. `--artifact` accepts several wheels and then requires the
pure wheel plus the exact eight-wheel platform set. No real credential or
native agent is needed. Invocation
and limits: @docs/43-ai-verification-automation-2026-11-10.md.

## `evals.py`

File-based, advisory-only eval harness implementing the official
evaluating-skills contract with the standard library only (no network, no SDK,
no SQLite, no `Store` method). `evals_file()` locates `evals/evals.json` inside
a skill directory; `load_cases()` reads and normalizes it (`skill_name`, cases
with `id`/`prompt`/`expected_output`/`files`, plus optional `slug` and optional
deterministic `assertions`), reporting malformed content as `issues` instead of
raising, and warning (never failing) on missing input files; `normalize_case()`
validates one case; `case_slugs()` derives the guide's `eval-<slug>` directory
name; `workspace_for()`/`workspace_beside()` resolve the run workspace
(`<data>/evals/<name>-workspace` for installed skills — deliberately outside
`skills/` — or `<skill-dir>-workspace` in authoring layout);
`iteration_dir()`/`case_dir()`/`variant_dir()` compose the contained
`iteration-N/eval-<slug>/{with_skill,without_skill}` paths;
`grade_output()` evaluates text (`equals`, `contains`, `not_contains`,
`regex`, `is_json`) and a supplied tool trace (`first_tool_call`,
`tool_called`, `tool_not_called`). A run with no assertions or unknown
action evidence is `graded: false`. `normalize_runs()`/
`score_runs()` grade caller-supplied runs and aggregate a
per-variant case pass rate plus the `with_skill` − `without_skill` delta;
`record_runs()` normalizes and scores runs before writing; it rejects duplicate
`(case, variant)` pairs, stages the complete iteration, and atomically replaces
that iteration so failed writes cannot leave partial or stale results.
`latest_result()` reads the newest iteration's benchmark for the skill page and
flags it when a file in the skill changed afterwards; `verdict()` words the
with/without comparison. Commit
rollback handles interruptions and preserves an unrecoverable backup for repair.
Workspace checks cover lexical and resolved containment, including symlink
aliases beneath the managed `skills/` tree. It writes `outputs/output.txt`,
`grading.json`, `timing.json` per variant and a per-iteration `benchmark.json`
and `skill-files.json` (the skill's file names then)
through atomic sibling-temp writes. Bounds: `MAX_CASES = 100`, `MAX_EVALS_FILE_BYTES = 1_000_000`,
`MAX_CASE_TEXT = 20000`, `MAX_OUTPUT_TEXT = 200000`, `MAX_RUNS = 400`,
`MAX_PATTERN_LENGTH = 200`, `MAX_REGEX_INPUT = 50000`. `EVAL_POLICY` records
the standing rule: results are workspace files, never SQLite rows, and never
gate installs or edits, and results sort deterministically.

**[SPEC] Hidden-code rules (2026-12-24, @docs/70-skill-ecosystem-research-2026-12-24.md).**
`run-first` (medium): the instructions or a front matter value ask for a script
to run before the task. `bundled-package` (medium): files under `node_modules`.
`decode-and-run` (high): one JavaScript or Python file both unpacks encoded data
and runs text as code. `unread-script` (medium over 256 KiB, else low): a script
the bounded listing did not read. Callers pass parsed front matter as `frontmatter`.

**[SPEC] `risk_scan()` also runs nine single-purpose Phase B checks over
caller-supplied data only** (`name`, `description`, `body`, and an optional
`files` listing of `{path, contents}` entries; no filesystem read is added):
remote script piped to a shell (`curl`/`wget … | sh|bash|zsh`, PowerShell
`iex (iwr …)`/`Invoke-Expression (Invoke-WebRequest …)`), decoded payload
executed (`base64 -d | sh`, `eval(atob(…))`, `exec(base64.b64decode(…))`,
`exec(codecs.decode(…))`), credential paths (`~/.ssh/`, `id_rsa`,
`.aws/credentials`, `.netrc`, `.env`, the macOS keychain
`security find-generic-password`, `~/.config/gcloud`, `~/.kube/config`,
`.npmrc`), refusal/disclaimer suppression wording (English only; the finding
policy states that limit), persistence (`crontab`, `systemctl --user`,
`~/.config/systemd/user`, shell-rc append/redirect writes, `LaunchAgents`),
shipped `__pycache__`/`.pyc` from the listing only, whitespace padding (at
least 200 consecutive spaces/tabs or 30 consecutive blank lines, both stated in
the evidence), over-broad description triggers plus exact shadowing of a small
built-in command list, and `exec`/`eval`/`compile`/`__import__`/`os.system`/
`os.popen`/`subprocess.*(shell=True)` in bundled `.py` sources parsed with
stdlib `ast` (never imported or executed; at most 50 files and 256 KiB each,
with `SyntaxError`, oversize and count-limit skips reported as counted notes).
A match that sits in a warning or negation sentence (`do not`, `don't`, `never`,
`avoid`, `instead of`, `unsafe`) is still reported, but at `low` with that
reason in `why`; fenced code blocks are not exempt. Evidence is escaped and
length-bounded, the new findings are capped at `MAX_RISK_FINDINGS` with an
omitted note, and every finding stays advisory.

Operates on records the existing `scopes`/`loader`/`Store.history` seams
already return; no new CLI/Store surfaces, no schema change.

## `tokens.py`

Token/context estimation. `window_name()` validates a requested context, and
`aggregate(records, window)` owns totals and context percentages. `WINDOWS` dict (claude 1M, claude-haiku 200k, gpt-5.6 1.05M, gpt-5 400k, gpt-4o 128k, gemini 1M, gemini-2m 2M), `DEFAULT_WINDOW = "claude"`. Uses tiktoken when installed, else chars/4 heuristic. `estimate(text)`, `aggregate(records)`.

## `earlier_names.py`

**[SPEC]** The one place in the package that spells the names used up to release
1.0.2 (README, *Upgrading from 1.0.2*). `adopt_library()` renames an earlier data
folder to `sneck` once, leaving a link at the old path; `adopt_database()` renames
an earlier index file to `sneck.db`. `sidecar()` and `has_sidecar()` also find the
earlier sidecar spellings, and `drop_earlier_sidecar()` removes one after the
current file is written. It also holds the older override variable, leftover
markers, backup `app` value and pre-move paths (`earlier_paths()`).

## `paths.py`

`data_dir()`, `db_path()` (see @docs/01-architecture.md). Environment-selected
roots are canonicalized through `path_safety.trusted_root()` and fail closed on
unsafe ownership, permissions, filesystem roots, or non-directories. Subdirs
resolved relative to data dir: `skills/`, `trash/`, `templates/`, `backups/`.
`contained_path()` resolves and rejects paths outside a managed root;
`safe_skill_path()` combines it with `names.validate_skill_name()`.

## `frontmatter.py`

SKILL.md frontmatter (YAML-ish, delimited by `_DOC_MARKER`): `parse_frontmatter(text)` -> (frontmatter dict, body), `dump_frontmatter(frontmatter, body)`; bool/None/str coercion; raises `FrontmatterError` on malformed input. Duplicate keys are rejected as clean `FrontmatterError` in every mapping form (block, inline `- key:`, continuation, flow maps) instead of resolving last-wins. The dumper round-trips its own output (flow items with special characters and keys with quotes are quoted) and raises `TypeError` for mappings nested inside flow lists, which the parser grammar cannot express.

**[SPEC]** Plain scalars follow YAML 1.2 folding when they start after `key:` or on the next line. Continuation lines indented more than the parent key join with single spaces, blank lines become line breaks, and each line's leading and trailing whitespace is excluded. A continuation may look like a list item, and comments may precede the value or follow its last line. Quotes inside a plain scalar are ordinary characters, so a later ` #` starts a comment; only a value that starts quoted or as a flow collection keeps `#` inside quotes. A comment line inside the scalar, a comment on an earlier line followed by another continuation, `: ` or a trailing `:` in a continuation, tab indentation, a continuation after a quoted or flow value, and a key-like continuation raise `FrontmatterError` as before. A nested mapping or list directly under a key still parses as that mapping or list, and tabs inside scalar content are preserved. An inline list mapping uses the real key column after the dash and any padding spaces. An all-CRLF document is normalized before parsing, as for other scalars.

## `names.py`

Name rule: `NAME_RE = ^[a-z0-9]+(-[a-z0-9]+)*$` (rejects `--`, leading/trailing hyphens), `MAX_NAME=64`. `validate_skill_name(name)` is the authoritative fail-closed primitive used by Store, scopes, CLI, and REST-adjacent path handling.

## `limits.py`

`HISTORY_DEFAULT_LIMIT` (50) and `HISTORY_MAX_LIMIT` (200): the paging bounds `Store.history`, the CLI `history --limit` option (rejects above the maximum) and `GET /api/history` (clamps) share. `DEFAULT_PORT` (8765) is the web UI default shared by `web_security.py`, `webapp.py` and the CLI parser without importing web policy modules.

## `tree_hash.py`

`reviewed_tree_hash(path)` binds a reviewed change to a tree's exact names, modes and bytes, within entry, depth and size limits. The limits (`MAX_SOURCE_FILES`, `MAX_SOURCE_FILE_BYTES`, `MAX_SOURCE_TOTAL_BYTES`, `MAX_SOURCE_PATH_DEPTH`) are defined here and re-exported by `source_lock`; `SHA256_LOWER` is the lowercase 64-hex digest pattern the recorded hashes use.

## `validator.py`

`validate_skill_issues(name, skill_dir)` returns the same issues as `validate_skill()` for the hygiene report and reuses the text checks for unchanged text. Link targets are always looked up on disk; the shorter lookup is used only for plain paths with no link on the way, and anything else takes the full resolve.

Limits: `MAX_DESCRIPTION=1024`, `MAX_COMPATIBILITY=500`, `MAX_BODY_LINES=500`, `MAX_BODY_TOKENS=5000`. `Issue` dataclass (level, message, key). `validate_skill(name, skill_dir)` -> `ValidationResult` (`.valid`, `.errors`, `.warnings`, `.issues`). `description_score(text)` -> `{has_use_context, filler_hits, word_count}`. Validators cover: name format, frontmatter name vs directory name, description length + use-context/filler warnings, compatibility length, body line count + token warning, `scripts/`/`references/`/`assets/` layout mentions, and relative link targets normalized for URL fragments, queries, percent-encoding, and sentence punctuation. Three advisory warnings cover frontmatter an agent's parser would silently drop: an empty delimited block (`frontmatter` key), an unquoted `: ` inside a top-level plain scalar (that key), and a UTF-8 byte-order mark before `---` (`frontmatter` key; Codex skips such a skill, openai/codex#13918), all read from the raw text and never changing `valid`. A Markdown link to a `file:` URL or an absolute `/Users/<u>/`, `/home/<u>/` or `C:\Users\` path gets a `body` warning that it is a path on one machine only (google-gemini/gemini-cli#29548); hygiene reports it as `broken-reference` kind `machine-local`.

## `search.py`

Pattern `*` matches any run and `?` one character, neither across a newline, case-insensitive. `compile_wildcard` returns a `WildcardPattern` (`search`, `fullmatch`, both bool) that places each segment between stars atomically at its first position and searches from line starts only, so matching time is linear in text length; never join segments with a plain `.*` (it backtracks catastrophically). An ASCII term without wildcards becomes a `PlainWord`: one lowercase check gives the same answer, and the pattern still decides texts containing one of the four non-ASCII characters that ignore-case matching pairs with an ASCII letter. Repeated stars collapse, queries are limited to 200 characters and 10 effective stars, and invalid complexity raises `ValueError`. Scoring: 100 exact name, 90 fullmatch, 80 prefix, 70 name regex, 60 name substring, 40 description/body regex, 30 category regex, 25 description/body substring, 0 no match. `rank_results(records, term)` returns (record, score) tuples.

## `templates.py`

Templates are `<data>/templates/*.md`; `TEMPLATE_NAME_RE`; `DEFAULT_TEMPLATE` string. `list_templates(dir)`, `read_template(dir, name)`, `create_template(dir, name, body=None)` (raises `ValueError` on bad name, `FileExistsError` on dup).

## `colors.py`

TTY auto-detect; honors `NO_COLOR` and `FORCE_COLOR`; `color(text, code)` and styled helpers.

## Small shared modules

**[SPEC]** Leaf modules split out of larger owners (docs/63).

- `cli_render.py`: human-readable text for the report modules (lockfile,
  hygiene, Claude/Codex listing, explain, update preview, install preview and
  external-scan renderers); presentation only, called from `cli_handlers.py`.
- `editor_copy.py`: publishes the Editor's new copies to other scopes
  (`save_copies`) and removes one again (`undo_copy`), guarded by tree-hash
  receipts so a copy that changed on disk is kept; called by `webapp.py`.
- `lifecycle_inventory.py`: the scope-root inventory for archive candidates
  (`candidate_inventory`, `scan_candidate_scope`); a scope root shared by
  two scopes is scanned once and a root that changes mid-scan is reported
  partial.
- `markdown_blocks.py`: `lines_with_code_state()` marks which Markdown lines
  are fenced code, so fenced headings and links are not read as prose; also
  exports the `HEADING` pattern.
- `report_text.py`: `bounded_text()`, the 512-character, NUL-free bound every
  JSON report applies to untrusted strings.
- `skill_create.py`: the canonical text for creating and editing a skill
  (`new_skill_document`, `edited_skill_text`, `check_lengths`), used by the
  Store, scopes and the web form preview so every path writes the same bytes.
- `skill_reader.py`: `read_skill_view()` returns the current document, hash,
  body, line count and supporting-file list of one selected skill from a
  single bounded read, verifying the folder and file did not move.
- `tree_walk.py`: `sorted_tree()`, the one ordered walk of a skill folder that
  the registry-provenance and source-lock manifests share.
- `usage_parsers.py`: transcript record parsers for usage counting, one
  function per agent (claude-code, commandcode, codex, gemini), dispatched by
  `events()`; consent, the cache and the report stay in `usage.py`.

## Smoke tests

- `check_package_data.py`: verifies the complete web UI inside the pure wheel, the exact expected platform wheel set, and the sdist. `--dist-dir` inspects the exact artifacts CI publishes and, with `--install`, installs the pure wheel, the sdist, and the exact platform wheel matching the host tag into fresh temporary venvs, then runs `sneck-pick --version` from that venv and exercises the installed hook at runtime: in an isolated temporary `HOME`/`USERPROFILE`/`CLAUDE_CONFIG_DIR`/`CODEX_HOME`/`SNECK_DATA` with one tiny `pdf-tools` skill, both `claude-code` and `codex` hooks must suggest it once, be silent for the same session and prompt (repeat suppression), suggest again in a new session, exit 0 with empty stderr and only the hook-specific JSON. Pure wheel installs do not run this platform-only check. The wheel installs exercise CLI trash and restore with a supporting file. The sdist environment gets the hash-locked build toolchain before the local install. `--wheelhouse DIR` supplies local build-tool wheels for offline verification. `--require-platform-wheels` requires all eight platform wheels; a partial or extra set fails. The checker asserts PEP 639 license metadata, METADATA Name/Version against filenames, byte-identical license payloads and the recorded vendored Vue version, SHA-256 and size (SEC-9) on every wheel. Each platform wheel must carry `.dist-info/licenses/NOTICE.md` with `License-File: NOTICE.md` metadata, notice text that records the `rankb.bin` SHA-256, and notice bytes matching the sdist. When platform wheels exist the sdist must include `native/sneck-pick/data/rankb.bin` and `native/sneck-pick/data/NOTICE.md`, and the blob SHA-256 must match the value in `NOTICE.md`. It verifies each platform wheel's WHEEL metadata, RECORD, executable picker mode and binary header, and requires its payload to match the pure wheel except for the picker binary, notice and WHEEL/RECORD/metadata that follow from them. It rejects unsafe traversal, Windows reserved or trailing-dot/space parts, and casefold or NFC name collisions. It inspects every archive member for prohibited files (BUG-13/SEC-13). `MANIFEST.in` prunes `tests`, `native/sneck-pick/target` and `native/sneck-pick/tests` from the sdist and grafts `native`.
- `tools/build_platform_wheels.py`: stdlib-only repack tool. It copies the pure wheel, reads the binary once, validates those bytes, adds the finished binary as `<dist>.data/scripts/sneck-pick` (`.exe` on Windows) with mode 100755, and when given `--notice` installs it as `<dist>.dist-info/licenses/NOTICE.md` with `License-File: NOTICE.md` in METADATA. It writes spec-valid WHEEL (`Wheel-Version`, `Generator`, `Root-Is-Purelib: true`, `Tag` lines) and recomputes RECORD. It reads ELF, Mach-O and PE headers to refuse a wrong format, processor, Mach-O subtype or PE optional header, refuses dynamic ELF for every Linux tag because the workflow builds one static musl binary with no glibc dependency for both Linux tags, rejects unsafe names including Windows reserved, trailing-dot/space, casefold and NFC collisions, refuses a wheel that already holds a binary, and produces byte-identical output for the same inputs using `SOURCE_DATE_EPOCH`.
- `tools/sbom.py`: writes the release CycloneDX 1.6 SBOM (stdlib only). The package has no runtime dependencies, so the SBOM lists what it bundles: Vue, markdown-it and the libraries in its bundle, the copied Lucide icon shapes, and the IBM Plex font files, with the SHA-256 of the bytes in every wheel. It refuses artifacts whose wheels and sdist bundle different bytes, a Vue or markdown-it bundle other than the reviewed upstream artifact, and an unlisted vendored file. When platform wheels are present it reads the `sneck-pick` version from `native/sneck-pick/Cargo.toml` in the sdist, fails if that file is absent, adds a `sneck-pick` crate component with the per-target binary SHA-256 values and the `rustc --version` recorded from the build runners, adds a `data` component for `rankb.bin` with its SHA-256 and MIT, ODC-By-1.0 and PSF-2.0 licences, and lists every artifact in external references. The release build writes it outside `dist/`; the attest job attests it for the same artifacts and the GitHub Release attaches it.
- `tools/verify_published.py`: compares PyPI's listed file sizes and SHA-256 values, and every actual download, with the tested workflow artifacts (pure wheel, exact platform wheel set and sdist). The read-only job completes before GitHub Release creation.
- `browser_harness.py` — dev-only system-Chrome CDP probe (sandbox enabled, loopback-only ephemeral port, trusted executable discovery). `desktop_launcher.py` uses the same resolver.
- `smoke_store.py` — exercises the Store API (init, add, list, get, search, disable, enable, trash, restore, purge, export, import round-trip, stats, history, resync, db_rebuild). Must pass after any `store.py` change.
- `smoke_web.py` — starts `WebAppServer` on an ephemeral port and hits every REST endpoint (static, CRUD, search, validate, toggle, stats/doctor/history, templates, export→import, trash/restore/purge, rebuild/resync, multipart upload, error paths). Must pass after any `webapp.py` change.

## `native_state.py`

Read-only bounded JSON observations for Claude Code skill visibility,
OpenCode skill permissions and the Gemini CLI skill switches, plus bounded
TOML observations of Codex `[[skills.config]]` (stdlib `tomllib`, so Python
>= 3.11). `observe_native_entries()` is the per-row seam `scopes` calls:
Codex matches an absolute `SKILL.md` path, so it is observed per row
(`observe_codex_states()`), while every other consumer shares one name batch.
A Codex `path` entry is canonicalized and must name one `SKILL.md`; a `name`
entry matches every same-name skill; the last matching entry wins; an entry
with zero or two selectors or a non-boolean `enabled` is counted under
`invalid_entries` and ignored; at most 1,000 entries are read.
`observe_native_states()` loads each selected source once per scope batch;
`observe_native_state()` serves one name. Nothing is cached across requests or
written. Reports disclose selected declarations with explicit uncertainty, not
effective loading. See @docs/12-agent-root-discovery-2026-09-08.md for file
ordering and parser bounds.

Gemini CLI sources, lowest to highest precedence, are the system defaults file
(`GEMINI_CLI_SYSTEM_DEFAULTS_PATH`, otherwise `system-defaults.json` beside the
system overrides file),
`~/.gemini/settings.json`, `<cwd>/.gemini/settings.json`, and the system
overrides file (`GEMINI_CLI_SYSTEM_SETTINGS_PATH`, otherwise
`/etc/gemini-cli/settings.json` on Linux,
`/Library/Application Support/GeminiCli/settings.json` on macOS and
`C:\ProgramData\gemini-cli\settings.json` on Windows). `agents.gemini_system_files`
is the one place that names them. `skills.disabled` is a name list with `mergeStrategy:
UNION`, so any readable file that lists the exact name (case sensitivity is not
documented, so matching is exact only) is enough for `observed_setting:
"disabled"`; `skills.enabled: false` and `admin.skills.enabled: false` disable
every skill. `skills.enabled`/`admin.skills.enabled` resolve to the last
declaration in precedence order. A wrong type is that source's `invalid`
declaration (reported under `invalid_keys`), never an exception; at most 1,000
disabled names and 512 characters per name are accepted. Environment variables
and CLI arguments rank above every file and are not observed, so `partial` is
always true and `effective_state` stays `unknown`. When nothing readable
disables the name, `observed_setting` says `"not disabled by the files read"`.

`codex_config_dead_entries()` (2026-11-13) lists Codex `[[skills.config]]`
`path` entries that can never match a skill: a folder (with the `SKILL.md`
path to use when one exists), a missing file, or a file not named `SKILL.md`
(openai/codex#51044). Entries behind an unreadable directory are not
reported; at most `MAX_DEAD_ENTRIES` (50) are listed with `total`/`omitted`.
Read-only.

`codex_implicit_invocation(skill_dir)` (2026-11-13, round 5) reads
`agents/openai.yaml` beside a skill with a narrow stdlib scanner for the one
key `policy.allow_implicit_invocation` (block or one-line flow mapping,
comments ignored, YAML `true`/`false` spellings only). It returns `allowed`,
`explicit_only`, or `unread` with a reason for a linked folder or file, a
non-regular or undecodable file, a file over `MAX_CODEX_METADATA_BYTES`
(64 KiB), or an unrecognised value. Read-only.

`observe_claude_listing()` reads the two documented listing-budget keys
(`skillListingMaxDescChars`, `skillListingBudgetFraction`) from the same three
Claude settings files, with the same `_load` bounds and typed validation, plus
the `SLASH_COMMAND_TOOL_CHAR_BUDGET` environment variable. It returns ordered
per-file `sources` evidence, an `invalid_keys` list for a declared value that is
not usable, `max_desc_chars`/`budget_fraction` resolved as the last declaration
across `user` -> `project` -> `project-local`, `env_budget` evidence, and
`partial: true` only when a file exists but could not be parsed (a `missing` or
`unobserved` source cannot hide a declaration). It establishes no effective
state and writes nothing.

**[NOTE] `observed_setting` no longer requires a project context.** The rule
observation treats an `unobserved` source (the caller supplied no project) the
same as `missing` when deciding whether the last Claude declaration is worth
reporting; `partial` and `effective_state: "unknown"` are unchanged, because a
project file that was never read could still override it. Without this, no
`skillOverrides` declaration could ever be observed from the CLI or REST paths,
which never pass a project root.
