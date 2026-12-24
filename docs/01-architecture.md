# Architecture — Sneck

**Version 0.7.3**

**AI manifest**: Current architecture and data-flow facts verified against source on September 23, 2026, repo map completed against `sneck/` on December 6, 2026 (repo-map refresh: split CLI/web policy modules, launcher executable trust checks, validated data-root selection, URL-aware validator references, registry network/cache/provenance boundary, bounded source-lock and backup/sync review/apply boundaries, offline HMAC manifest evidence, pinned first-party workflow actions, CODEOWNERS/dependabot governance, sensitive-file ignore rules). The filesystem is the source of truth; SQLite is a rebuildable index; the local web UI is a second front-end over the same Store/scopes layers the CLI uses.

## Repo map

```text
sneck/
  sneck/
    __init__.py      # __version__ = "1.1.0"
    __main__.py      # entry: python3 -m sneck -> cli.main()
    cli.py           # stable adapter: main/build_parser + public handler exports
    cli_parser.py    # argparse construction; command inventory in docs/03
    cli_handlers.py  # command behavior + name/data validation
    cli_output.py    # JSON/errors/table rendering
    cli_ai.py        # AI CLI: trigger evidence, ablate and retire, contradiction checks
    cli_lifecycle.py # CLI entry points for opt-in usage and exact project previews
    cli_picker.py    # CLI output and dispatch for picker preview, install, remove, status, test
    picker.py        # stable picker program copy, agent hook settings and read-only health checks
    cli_render.py    # human-readable text for the report modules
    store.py         # Store: FS + SQLite index (re-exports the errors below)
    errors.py        # leaf exception hierarchy; no package imports
    scopes.py        # agent-scope model + per-agent filesystem ops
    adapters.py      # read-only consumer adapter catalog and contained project observations
    agents.py        # per-agent fact tables checked against effective.CONSUMERS
    catalog.py       # filesystem-owned tags, profiles and batch-plan helpers
    inventory.py     # scope-wide summaries shared by the CLI and the web UI
    tracking.py      # tracked agents, project folders and tool groups
    editor_copy.py   # publish Editor copies to other scopes; guarded undo
    skill_create.py  # canonical text for skill creation and editing
    skill_reader.py  # current document and supporting-file facts of one skill
    loader.py        # shared SKILL.md loader + dir scanner (Store + scopes)
    document_cache.py # bounded reuse of derived document records
    documents.py     # document names, reads, conflicts and toggles
    names.py         # canonical skill-name validation
    limits.py        # history paging bounds shared by Store, CLI and web UI
    snapshots.py     # versioned text snapshots and restore checks
    install.py       # ecosystem execution and reviewed registry installation
    risk.py          # advisory risk evidence
    content_memo.py  # bounded memo for results computed from text alone
    hygiene.py       # skill hygiene report composition (read-only evidence)
    hygiene_base.py  # hygiene identity, finding ids and path redaction
    hygiene_claude.py # Claude Code listing budget and agents bridge
    hygiene_codex.py # Codex config and listing budget
    hygiene_opencode.py # OpenCode size and auto-invoke conflict
    hygiene_plugins.py # plugin-owned and grouped personal skills
    hygiene_locks.py # lockfile and source-lock hygiene evidence
    report_text.py   # bounded text for untrusted report strings
    markdown_blocks.py # which Markdown lines are fenced code
    conflicts.py     # deterministic contradiction candidates
    stale_lines.py   # instruction lines the project contradicts
    project_lines.py # that check over every tracked project
    authoring.py     # bounded informational authoring hints
    discovery_diagnostics.py # bounded personal skill-folder observations
    project_config.py # one project's Codex skill declarations
    doctor.py        # shared report composition
    batch.py         # reviewed exact-instance batch operations
    context.py       # active Store binding per context
    clock.py         # UTC record and artifact timestamps
    read_flights.py  # concurrent read sharing without a completed-result cache
    file_reads.py    # bounded regular-file descriptor reads
    insights.py      # documented advisory compatibility API
    tokens.py        # token/context estimation
    archive.py       # archive preflight, extraction, staged commit policy
    archive_plan.py  # reviewed import plans and destination evidence
    atomic_io.py     # atomic text writes, mutation locks and directory fsync
    tree_hash.py     # reviewed and compatibility tree hashes
    tree_walk.py     # one ordered skill-folder walk for registry/source-lock manifests
    observations.py  # non-persisted hashes, provenance, frontmatter partitions
    root_discovery.py# physical-root and observed-scope policy
    effective.py     # read-only effective-resolution diagnostic (doctor --explain)
    paths.py         # validated data_dir(), db_path(), subdirs (containment adapter)
    path_safety.py   # trusted roots, resolved containment, canonical skill paths
    diagnostics.py   # stderr-only recovery/optional-enrichment diagnostics
    launcher_security.py # trusted PATH executable discovery for dev launchers
    frontmatter.py   # parse/dump SKILL.md YAML-ish frontmatter
    validator.py     # canonical name/field rules, Issue dataclass
    search.py        # wildcard search + scoring
    templates.py     # default template + template list/new
    colors.py        # TTY-aware color helpers
    webapp.py        # stdlib backend: routing + server (policy in web_*.py)
    web_security.py  # loopback mutation validation policy
    web_serialization.py # JSON body/response helpers
    web_upload.py    # multipart folder-upload staging policy
    install.py       # ecosystem runner + reviewed registry install (both front-ends)
    risk.py          # advisory risk_scan + its bounded file listing
    context.py       # ContextVar: the Store `global` means for this thread
    source_lock.py   # bounded source identity and whole-tree update previews
    source_update.py # review and recovery envelope for local source updates
    review_artifacts.py # private, expiring, single-use review artifacts
    sidecar_binding.py # private binding records for provenance/source-lock sidecars
    lifecycle.py     # lifecycle observations and previewed reversible pins
    lifecycle_archive.py # reviewed reversible move of one library skill
    lifecycle_inventory.py # scope-root inventory for archive candidates
    project_lock_commands.py # bounded Vercel project lockfile operations
    native_profiles.py # reviewable native project settings writes
    native_state.py  # read-only native agent settings observations
    usage.py         # opt-in local skill-use counts from transcripts
    usage_parsers.py # per-agent transcript record parsers
    backup_sync.py   # bounded backup/sync manifests and dry-run plans
    bundles.py       # offline HMAC manifest evidence; no archive integration
    registry.py      # bounded skills.sh API, cache and snapshots
    registry_provenance.py # sidecar validation and reconciliation
    external_scan.py # optional advisory SkillSpector hook (external program)
    ai.py            # BYOK request orchestration, caps and review
    ai_features.py   # shared AI route dispatch
    ai_settings.py   # provider configuration
    ai_transport.py  # bounded provider requests
    ai_ledger.py     # usage and in-flight reservations
    ai_errors.py     # AiError, importable without the transport
    ai_limits.py     # shared AI defaults and bounds
    ai_parse.py      # defensive parsing of AI request flags and answers
    ai_listing.py    # the skill listing a scope offers a model
    ai_routing.py    # route test prompts through a listing and tally
    ai_trials.py     # shared eval trial runner
    ai_trigger_evidence.py # saved trigger-test results as evidence
    ai_hunks.py      # line-hunk diff, accept and merge for AI edits
    ai_study.py      # route policy for paired OpenRouter study paths
    ai_study_call.py # holds a run to the study route and budget
    skill_tree.py    # captured skill folder an AI proposal works on
    ai_edit.py       # reviewable bounded rewrite of one skill copy
    ai_concise.py    # shorter-skill proposal staged for review
    ai_ablate.py     # ablate and retire: does a skill earn its place
    ai_conflicts.py  # contradiction check with an optional AI judge
    ai_draft.py      # draft and simulate routing for an unsaved skill
    ai_explain.py    # AI risk-finding explainer
    ai_profiles.py   # catalog profile suggestions from project signals
    trial_stats.py   # paired statistics for repeated eval trials
    evals.py         # file-based advisory eval harness
    ai_runs.py       # saved AI runs
    ai_skills.py     # AI trigger test + verified description rewrite
    ai_overlap.py    # AI overlap judge over bounded candidate pairs
    ai_budget.py     # AI listing-budget fitter, verified by re-testing
    ai_review.py     # AI briefing for update and registry reviews
    ai_evals.py      # AI eval runner: with/without skill, graded by assertions
    ai_ask.py        # AI ask-your-library over names and descriptions
    ai_port.py       # AI porting notes over deterministic portability facts
    lockfiles.py     # read-only skills-CLI lockfile evidence (project/global)
    key_support.py   # documented per-consumer frontmatter keys (pure table)
    webui/           # index.html, app.js bootstrap, feature scripts, styles and vendored libraries
    examples/       # the agent-facing management skill, shipped as package data
  install.sh         # one-command installer, Linux/macOS (uv > pipx > venv; not packaged)
  install.ps1        # one-command installer, Windows PowerShell
  smoke_store.py     # smoke test driving the Store API (hermetic fixture)
  smoke_web.py       # smoke test driving the REST API (hermetic fixture)
  smoke_fixtures.py  # shared tmp-store + loopback-server lifecycle helpers
  browser_harness.py # dev-only system-Chrome CDP viewport probe (no runtime dep)
  desktop_launcher.py # optional, unbundled loopback-only app-window launcher (issue #9; no runtime dep, not packaged)
  tests/             # stdlib unittest regression suite (`python3 -m unittest discover -s tests`)
  check_docs.py      # machine-checkable docs/source gate: HADS headers, links/anchors,
                     # table integrity, CLI/REST/Store surface parity, file inventory
  check_complexity.py# AST complexity ratchet (+ complexity-baseline.json)
  check_package_data.py # pure/platform wheel and sdist package-data verification + vendored-bundle hash
  tools/build_platform_wheels.py # packs sneck-pick into platform wheels (stdlib)
  requirements-build.txt # pinned, hash-verified build toolchain (SEC-8)
  MANIFEST.in        # sdist contents: prunes tests/ (SEC-13), grafts native, prunes target/ and crate tests/
  .gitattributes     # keeps the vendored Vue bundle byte-stable (SEC-9)
  AGENTS.md          # hot cache (this repo's operating manual)
  docs/              # HADS docs (this tree)
  task.md            # live checklist
```

## Data model

**[SPEC]** The filesystem is the source of truth.

- Skill: `<data>/skills/<name>/SKILL.md`. Disabled: `<data>/skills/<name>/SKILL.md.disabled`.
- SQLite at `<data>/sneck.db` is a rebuildable index maintained by
  `db rebuild` and `db resync`. Its `SCHEMA_VERSION` is `"1"`. Use those
  commands to repair the index from the filesystem.
- AI assist (optional, docs/39): `<data>/ai/settings.json` (0600; may hold a user-typed key), `<data>/ai/usage.jsonl` (counts and hashes only), `<data>/ai/reservations.json` (in-flight day-cap reservations, expiring) and `<data>/ai/runs/*.json`. Never exported, never SQLite.
- Trash: `<data>/trash/` (removed skills move here). Backups: `<data>/backups/` (timestamped tarballs). Templates: `<data>/templates/*.md`.
- Registry cache: `<data>/registry-cache/` (private, auth-scope-isolated JSON
  optimization; never a trust store). Fetched registry skills carry a
  credential-free `.sneck-provenance.json` sidecar inside their skill
  directory; loader reconciliation exposes drift instead of trusting stale
  metadata. Registry snapshots are validated and committed through the
  existing Store API, so SQLite remains a rebuildable index only.
- **[SPEC] Sidecars never cross external intake (R2).** Both manager sidecars
  are unauthenticated, so `Store.add`, archive import, the multipart upload
  (which delegates to `Store.add`) and registry snapshot validation drop or
  refuse them; only this tool writes them, after a reviewed commit. A registry
  commit writes provenance into the *installed* copy and purges the install if
  that write fails. **[?]** Sidecars inside agent-scope directories are still
  read as written by whatever tool put them there; binding them to an install
  (per-install HMAC or recorded physical path) is an open maintainer decision.

## Data-dir resolution

**[SPEC]** `data_dir()` = `$SNECK_DATA` -> `$XDG_DATA_HOME` -> `~/.local/share`, then appends `sneck`. A data folder, index file or sidecar from release 1.0.2 is moved to the current name once, on first use, and a link stays at the old folder path (module `earlier_names.py`; README, *Upgrading from 1.0.2*). The selected base and appended manager root are canonicalized and must be trusted writable directories; unsafe roots fail closed. Newly created manager components use owner-only permissions. Subdirs: `skills/`, `trash/`, `templates/`, `backups/`, `snapshots/`, and `evals/` (created lazily only when eval run results are recorded); `db_path()` = `data_dir()/sneck.db`.

**[NOTE]** Eval run workspaces live at `evals/<name>-workspace/iteration-N/…`, deliberately outside `skills/`, so the skill scan, `doctor` orphan detection, archive export, and the SQLite index never treat run data as skill data. See @docs/ADR-003-registry-bridge-and-eval-harness.md.

## Data flow

```text
CLI (cli.py/cli_parser.py/cli_handlers.py/cli_output.py) ──┐
               ├──> Store/scopes ──> filesystem (source of truth)
Web UI         ─┘          │
(webapp.py + web_security/serialization/upload) │
                           └──> SQLite index (rebuildable cache)
```

- `Store.list/search/stats` may read the index; mutations (`add/remove/enable/...`) always write the filesystem and update the index in the same operation.
- `resync`/`db_rebuild` re-scan the filesystem and rebuild the index from scratch.

**[SPEC] Review-first source updates.** `source_lock.py` compares a bounded
candidate tree with an explicit physical target, excludes manager sidecars from
content hashes, rejects symlinks/traversal and resource-limit violations,
reports added/removed/changed files, and explains CRLF/LF-only changes.
Validation errors block readiness; risk findings are advisory. The preview and
review are non-mutating. A separate explicit commit requires a matching review
id, `approve=True`, and an explicit rollback snapshot root; it rechecks the
candidate under the cross-process mutation lock, snapshots the complete current
tree, atomically swaps the candidate, and persists
`.sneck-source-lock.json` beside the skill. SQLite is unchanged. See
@docs/ADR-008-source-lock-and-update-preview.md.

**[SPEC] Review-first backup/sync integration.** `backup_sync.py` normalizes
bounded skill manifests and reports exact local/remote deltas, conflicts,
explicit three-way choices, and retryable interruption state. Its optional Git
seam reads safe remote metadata and fetches through the user's configured
credential helper/SSH agent without accepting or persisting credentials. A
private expiring review artifact records the candidate digest and plan; apply
requires a fresh candidate, explicit contained target, `approve=True`, and a
complete-tree snapshot, then delegates atomic replacement and source-lock
evidence to `source_lock.py`. No CLI command, Store method, or SQLite state is
added. See @docs/ADR-009-backup-sync-dry-run-planner.md.

**[SPEC]** Any skill name entering a filesystem operation is validated by the
canonical name rule before path construction. Resolved paths are checked to
remain inside their managed root, including existing symlink targets. This
applies to global Store operations, agent-scope operations, URL-decoded REST
path parameters, and CLI names.

## Symlink policy

**[SPEC]** Symlinks are followed only as far as containment allows, and the
*named* entry is what a name-addressed operation acts on.

- Name-addressed skill paths resolve through `path_safety.contained_entry()`,
  which returns the **named** entry while still requiring its resolved target to
  stay under the managed root (`contained_path()` resolves and therefore throws
  the final component away). An in-root alias `alias -> real` used to make
  `get_skill('alias')` report `real`, `remove('alias')` delete `real` and leave a
  dangling link, and double-list the physical skill (SCOPE-3).
- In the Library, a change addressed to a linked entry is refused
  (`path_safety.writable_skill_entry`) and the message names the real skill.
- A `SKILL.md` or `SKILL.md.disabled` that is a link is read only when its
  target stays inside the skill folder (`documents.document_link_escapes`);
  otherwise the row is degraded with `link_escape`. Eval files follow the same
  rule.
- `scopes.sync_skill` copies a skill tree with `symlinks=True` and refuses a tree
  that holds a link whose target escapes it (`scopes._escaping_links`). Copying
  links as *content* read bytes from outside every managed root into another
  agent scope (SCOPE-1); copying an escaping link *as a link* would install a
  dangling or out-of-scope reference in the destination.
- `Store.export()` and `tree_hash.tree_content_hash()` do not follow symlinks, so
  an archive's manifest covers only bytes inside the managed root and an archive
  that previously could not be re-imported now round-trips (STORE-9).
- An out-of-root link *target* mentioned inside a document stays a warning and
  never fails `validate` (issue #7 verdict); the enforcement signal is
  `risk.risk_scan()`'s medium finding.

## Locking model

**[SPEC]** Locking is two-level: an in-process reentrant lock for thread
exclusion, plus an OS-level **advisory cross-process** lock over a file, so a
CLI process and a web UI process on one data directory exclude one another.

- `atomic_io.mutation_lock(path)` returns a `_CrossProcessLock` keyed by the
  resolved path, held in a bounded registry (`MAX_MUTATION_LOCKS = 512`; only
  provably free locks are evicted, so a reentrant holder cannot lose its lock).
- The primitive is a `threading.RLock` for reentrancy and thread exclusion
  (tracked by an explicit depth counter) **combined with** an advisory file
  lock: `fcntl.flock(fd, LOCK_EX)` on POSIX, and a one-byte
  `msvcrt.locking` region on Windows. On a platform providing neither, the
  lock degrades to thread-only exclusion — that fallback is the one documented
  limit.
- Lock files live in `<data>/locks/<sha256-of-key>.lock` — under the validated
  data root, a sibling of `skills/`, and deliberately **outside** every managed
  skill tree, so acquiring a lock for a path that does not exist yet cannot
  materialize a fake skill directory (R5/S3). `Store` construction registers
  its data root (`atomic_io.register_lock_root`); a key inside a registered root
  uses that root, any other key (an agent-scope skill) uses the most recently
  registered root, and with none registered `paths.data_dir()` is used. None of
  this depends on `TMPDIR`: the previous `tempfile.gettempdir()/sneck-locks`
  let two processes with different `TMPDIR` values skip exclusion entirely.
- `<data>/locks` is created owner-only on first acquisition (a read creates
  nothing), refused if it is a symlink or owned by another user, and each lock
  file is opened with `O_NOFOLLOW` and mode `0600`, so a planted symlink cannot
  redirect the create.
- A blocking acquisition waits at most `atomic_io.MUTATION_LOCK_TIMEOUT`
  (60 s) for **another process**, then raises `errors.LockTimeoutError` — a
  `StoreError` with `status = 409` — instead of blocking forever. In-process (thread) contention is
  not bounded, because those holders are this process's own code. **[?]** Two
  processes pointed at *different* data roots that edit the same agent-scope
  skill use different lock roots and do not exclude each other.
- A mutation takes a **per-skill lock** on `<skill>/SKILL.md` and/or the
  **library-wide index lock** at `<data>/skills/.sneck-index-lock`
  (`store.index_lock_path`). `store.skill_and_index_locks()` holds both, always
  index-first, so a whole-tree scan (`resync`/`db rebuild`) and a per-skill write
  cannot interleave (STORE-2, STORE-12).
- Whole-trash operations (`restore`, `purge_trash`) serialize on a single
  `<data>/trash/.trash-lock` key, because per-skill keys cannot make them exclude
  each other (STORE-5).
- A lost cross-process race surfaces as a clean `StoreError` rather than a raw
  `OSError`; toggle renames in both `store.py` and `scopes.py` translate the
  racing `FileNotFoundError` into an actionable "changed concurrently, retry"
  message.

`STORE-11`/`SEC-12` are **FIXED** — see
@docs/13-audit-remediation-status-2026-09-11.md. Cross-process exclusion is
advisory: it coordinates cooperating writers, and a caller that ignores the
returned lock is not constrained by it.

## Root and consumer model

**[NOTE]** The current `Scope` facade is a compatibility layer over physical
roots. Root identity is `Path.resolve()`: aggregate listings and sync planning
collapse aliases by resolved physical path, keeping the first stable descriptor
for display while direct lookups by an existing scope id stay compatible
(`sneck/root_discovery.py`). `ADR-002-root-consumer-effective-state.md` defines the approval-gated
future vocabulary (`SkillRoot`, `Consumer`, `ConsumerRootBinding`,
`SkillInstance`, and `EffectiveSkill`). Until that model is approved, aggregate
scope listings and sync planning deduplicate resolved physical paths without
adding new public entities or SQLite state. Discovery research is recorded in
@docs/12-agent-root-discovery-2026-09-08.md.

## GUI relationship

**[NOTE]** The GUI is the local web UI (`sneck/webapp.py` + vendored Vue; see @docs/08-web-ui.md). It uses Store/scopes public behavior and surfaces `StoreError`/`SkillNotFound` as clean JSON/UI errors, never raw tracebacks. The GTK proposal remains historical in @docs/05-gui-plan.md.

## Constraints

**[SPEC]** Locked constraints — do not deviate without asking:

1. Filesystem stays the source of truth.
2. SQLite schema/`SCHEMA_VERSION` unchanged.
3. CLI stdlib-only.
4. Web UI: stdlib backend, vendored Vue, no build step for users, loopback bind by default.
5. No new CLI commands or Store methods without approval (see AGENTS.md judgment boundaries).

## Scoped mutation continuation (2026-11-06)

**[SPEC]** Scoped create/edit/toggle/restore and sync destination replacement
use the physical skill directory's canonical `SKILL.md` lock identity. Edit
and restore test existence and read/write under that lock. Mutating a document
symlink is refused before key selection and again inside the lock, because a
rename otherwise changes its identity. Contained directory aliases still share
the physical key. Force sync snapshots exact prior document bytes before
replacement. A successful install is not rolled back when backup cleanup fails;
the backup is retained for manual review and later sync refuses to discard it.
Policy refusal on one target does not abort other destinations.

**[NOTE]** Advisory locking does not constrain external non-cooperating
writers. Different data roots still do not coordinate on one agent folder;
source-update directory locks differ from document locks, and recursive
name-based lookup remains ambiguous during a directory replacement. A broader
identity/locking design remains open; these fixes do not claim to solve it.
