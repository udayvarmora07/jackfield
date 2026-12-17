# Store API — Sneck

**Version 0.2.1**

**AI manifest**: The `Store` class is the single gateway between the CLI/web UI and global skill data (filesystem + SQLite index). Facts verified against `store.py` on September 11, 2026 (source citations are symbol names, not line numbers — the line numbers here had drifted onto unrelated code). The UI MUST use public Store/scopes behavior — never hand-edit files or the DB. Run `python3 smoke_store.py` after any change to `store.py`.

## Invariants

**[SPEC]**

- The filesystem is the source of truth. SQLite is a rebuildable index only (`SCHEMA_VERSION = "1"`, the module constant in `store.py`). Never trust the DB over the FS.
- Never hand-edit the DB; use `db rebuild`/`db resync` to repair drift.
- All errors are raised as exceptions — callers surface them as clean dialogs/messages, never tracebacks.
- Every filesystem operation derived from a skill name first uses the canonical
  `validate_skill_name()` rule and the resolved `contained_path()` guard. A name
  that is invalid, absolute, parent-traversing, or reaches outside a managed
  root raises `StoreError` before the filesystem is mutated.

## Exceptions

**[SPEC]** The exception classes are defined in the leaf module
`skillsmgr.errors` and re-exported from `skillsmgr.store`, so
`from skillsmgr.store import StoreError` and
`from skillsmgr.errors import StoreError` name the same class (R15).

- `StoreError` (defined in `skillsmgr/errors.py`) — generic store failure (duplicate, invalid state, I/O).
- `SkillNotFound` (subclasses `StoreError`) — skill absent or unavailable (e.g. disabled).
- `LockTimeoutError` (subclasses `StoreError`, `status = 409`) — another
  process held a mutation lock past `atomic_io.MUTATION_LOCK_TIMEOUT`; retry
  (R5).
- `StoreLayoutError` (subclasses `StoreError`, `status = 404`) — the managed
  layout exists but cannot be used: a component of `<data>` is a regular file,
  or the index is a directory. Distinct from "nothing is installed", because
  nothing can be read **and** nothing the reader may create. The message names
  the path, what it is instead of, and the exact `mv <path> <path>.broken`
  repair (docs/24 §D3-4).
- `FrontmatterError` — malformed SKILL.md frontmatter (from `frontmatter.py`).

## Constructor

`Store(data_dir: Path | None = None)` — resolves `<data>/sneck`, or a pre-rename `<data>/skills-manager` kept in place (see @docs/01-architecture.md) and assigns the layout paths.  **It does not create the layout or initialise the DB** (STORE-14).  Call `init_db()` explicitly when an empty data directory must exist before the first call.

**[SPEC] Reads create nothing (docs/24 §D3-4).** The **write** entry points
(`create`, `edit`, `remove`, `add`, `import_`, `resync`, `db_rebuild`,
`init_db`, `export`) bootstrap the layout, the database file and the schema, so
the first use of any of them brings a fresh data directory into existence.  The
**read** entry points (`list`, `get`, `search`, `stats`, `history`, `doctor`)
deliberately do not: they open the index without creating the data layout, the
database file, or the schema, and a store with no index reads exactly like a
store with no skills.  `doctor()` is where a missing index is *reported*
(`db_integrity: "unindexed"`, `ok: false`, and a `repair` line naming
`sneck db rebuild`) rather than quietly repaired when skill/trash data
survives or an existing index is unusable. An empty tree with no index is a
healthy first run (`db_integrity: "unindexed"`, `ok: true`, `repair: []`);
other filesystem problems still make the report unhealthy. A damaged layout raises `StoreLayoutError` from both read and
write paths, so the condition has one name wherever a user meets it.

## Public methods

**[SPEC]** Signatures and semantics verified from source.

- `create(self, name, description, *, license=None, category=None, compatibility=None, version=None, allowed_tools=None, metadata_extra=None, body=None) -> dict` — name must match `NAME_RE`, ≤ `MAX_NAME` (64); description required, non-empty, ≤ `MAX_DESCRIPTION` (1024); compatibility ≤ `MAX_COMPATIBILITY` (500). Duplicate name or existing dir → `StoreError`. Returns `{"name", "path"}` — **not** the full skill record (STORE-14).
- `edit(self, name, description=None, license=None, category=None, compatibility=None, version=None, allowed_tools=None, metadata_extra=None, body=None) -> dict` — partial update; unknown frontmatter keys are preserved. `SkillNotFound` if not installed or no SKILL.md; `StoreError` if disabled, or if the document's frontmatter is unparseable (CLI-2/SCOPE-12). Returns `{"name", "changed"}` — **not** the full skill record (STORE-14).
- `list(self) -> list[dict]` — returns active rows, including disabled ones, annotated with `disabled`; there is **no** `include_disabled` parameter (STORE-14).
- `get(self, name) -> dict` — raises `SkillNotFound` if absent. Returned records
  include derived, non-persisted observations: portable/extension frontmatter
  partitions, content and metadata hashes, observed timestamp, and provenance.
- `search(self, term) -> list[dict]` — searches name, description, body, and category through the bounded wildcard scorer described in @docs/02-modules.md; invalid query complexity raises `ValueError`. Scope adapters use `list()` plus **one** `SELECT name, body` over the `_index_rows` read seam when they need body-aware ranking, so ranking costs no per-row document read; see the `search_all()` entry in @docs/02-modules.md. CLI global and merged searches pass their requested Store through that adapter, so `--data-dir` remains authoritative.
- `add(self, src, name=None) -> dict` — install an existing skill directory (or SKILL.md file) from `src`; `name` overrides the destination name. Manager sidecars (`.skillsmgr-provenance.json`, `.skillsmgr-source-lock.json`) are dropped at any depth: an added folder is external intake, and that evidence describes a different install (R2). The caller's folder is not modified.
  The index and history writes are prepared in one transaction before the copy
  is published. If publication fails, both writes roll back. If the commit
  fails after publication, the installed copy stays on disk and the error
  identifies its path. `sneck db resync` can rebuild the index entry.
- `remove(self, name, purge=False) -> dict` — trash by default; `purge=True` deletes permanently. Like every other change, refused when the entry is a link to another Library skill.
- `restore(self, name, snapshot=None, *, trash_path=None) -> dict` — restore the
  matching `trash_list()` entry, or, with no path, the copy trashed last (by trash stamp and serial; mtime only breaks ties).
  `trash_path` may be the listed path or the physical path `remove()` returned
  through a linked trash folder; it is only compared against listed children.
  The index and history commit together. If either write fails, the Store
  attempts to move the tree back to its original trash path. Transfers across
  volumes (`EXDEV`) stage the complete copy, verify regular-file names and bytes (links are copied as links), publish
  it, then retire the original; if the original cannot be retired, the copy is
  withdrawn so only the original remains. If rollback fails,
  the Store reports the problem and keeps the restored tree for review.
  A snapshot ID rolls back the document using `<data>/snapshots/global/<name>/`
  after saving the current content.
- `disable(self, name) -> dict` / `enable(self, name) -> dict` — rename
  `SKILL.md` and `SKILL.md.disabled` as appropriate. If the index or history
  write fails, the Store attempts to restore the previous filename. If that
  rollback also fails, the error identifies both failures.
- `trash_list(self) -> list[dict]` / `purge_trash(self) -> dict` — only exact
  canonical skill names with valid timestamp suffixes are recognized in trash.
  New removal paths use a numeric serial after the UTC stamp so old Restore
  actions fail after the selected entry moves. Legacy paths remain readable.
  Malformed, symlinked, and prefix-collision directories are ignored. `purged`
  lists each purged skill once even when several timestamped copies existed.
- `stats(self) -> dict` — counts and summary.
- `export(self, dest=None, full=False) -> Path` / `backup(self, dest=None, full=False) -> Path` — slim skills-only archive by default. `full=True` adds validated trash, templates and catalog metadata.
  An explicit destination is an atomically replaced file path. Default
  destinations are chosen under the backup-directory lock at publication,
  so same-second runs keep separate files. The staged archive must pass the
  importer's member and resource checks before publication. Export also checks
  that every active skill has one importable primary document in the archive
  and every listed trash folder contributes files. A failed check preserves
  the previous backup. Explicit destinations within the data directory must
  be under `backups/` or use a legacy root-level `.tar.gz` filename. Export
  checks both the requested path and its resolved parent, including managed
  skill and recovery directories linked to another volume. Staging and
  publication use the checked parent. If a link is redirected during the
  export, the result reports the path where the archive was written.
- Export checks selected root membership, the archived paths in each skill
  tree, and captured file revisions before publishing. An observed concurrent
  change or a supporting directory read failure stops the export and preserves
  the previous archive. These are filesystem checks during capture, with no
  persistent state added for a web download.
- Export hashes the paths and bytes it actually writes for each skill. It
  stores hardlinked files as independent regular files and omits symlinks and
  both manager sidecars. Imports verify SHA-256 hashes in staging and after
  commit when present. Hashes are verification metadata.
- `import_(self, archive, force=False, full=False) -> dict` — imports `.tar.gz`/`.tgz`/`.tar`
  and ZIP content (sniffed by content, not only filename). Resource-budget
  violations, unsafe traversal/Windows/special members, unsupported manifest
  versions/names/paths, and invalid extracted documents raise `StoreError`.
  TAR permits 12,000 members and up to 12,000 explicit or implicit
  directories. ZIP permits 200 members. Both cap the archive at 25 MiB
  compressed, 16 MiB of total member payload and 8 MiB per file. TAR also
  bounds the decompressed stream, including headers and padding, at 40 MiB.
  ZIP members are manually extracted to contained paths and symlink-bit entries
  are rejected. Both formats reject paths that collide with implied
  directories. On Windows, members also reject reserved filename components
  and case aliases. Each skill is staged independently before replacement.
  Preflight failures, including invalid archive metadata and malformed primary
  documents in older backups, abort before any skill is installed. At
  the per-skill commit stage, successful names appear in `imported`,
  commit failures/already-present names in
  `skipped`, and failed replacements restore the previous destination. The
  skill's index row and import history commit in the same SQLite transaction.
  A failed staging copy leaves the existing skill directory untouched. A blocked
  rollback reports the retained files in `skipped`. Forced replacement
  refuses linked or non-directory skill destinations.
  [Windows filename rules](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)
- Archive imports strip both manager sidecars from the whole extracted tree
  before installation. An exact legacy manifest hash can include those
  sidecars. When it verifies, the importer verifies the remaining files
  separately through staging and commit. Provenance and source-lock evidence
  stay with the original installation (R2).
- `full=True` requires a boolean `full` flag and unique plain-name
  `trash`/`templates` entries. Preflight requires a valid
  `catalog/metadata.json` when the manifest declares a catalog. Forced full
  imports also check whether the
  existing trash, template and catalog destinations can be replaced before
  importing any skills. Full restore checks every recorded skill checksum
  before writing any archive payload. Older archives can omit checksums.
  Trash, templates and catalog metadata form one
  rollback group that completes before independent skill imports. Failure to
  install a payload or reconcile trash into the index rolls back that group.
  A blocked rollback reports the retained transaction directory in diagnostics. Existing
  entries are skipped unless `force=True`, which requires unlinked destinations
  of the expected type. Catalog restore replaces only `metadata.json`.
- `history(self, name=None, limit=50) -> list[dict]`; snapshot IDs are exposed
  through the module-level `list_snapshots(data_dir, scope, name)` helper and
  the CLI/REST history surfaces.
- Snapshot helpers `write_snapshot`, `list_snapshots`, and `read_snapshot` are
  module-level guarded helpers; snapshots are not SQLite data and are retained
  newest-five per scope/name.
- `doctor(self) -> dict` — health check; lists FS/DB inconsistencies, content drift, incomplete transaction artifacts, temporary files, stale snapshots, and repair guidance via `db resync`.
- `resync(self) -> dict` — re-index from the skills tree **without** dropping the database: it adds new directories, refreshes changed rows, and removes active rows whose directory or document is gone, returning `{"added", "updated", "removed"}`. No history entries are written (this is an indexing operation), and it takes the library-wide index lock (STORE-12). Note the method is `resync()`, **not** `db_resync()` — the latter does not exist; `db resync` is the *CLI* spelling of this method (STORE-14 follow-up).
- `db_rebuild(self) -> dict` — delete the index file (plus `-journal`/`-wal`/`-shm`) and rebuild it entirely from the tree, returning `{"added", "updated", "removed"}`. Also runs under the library-wide index lock.
- `init_db(self) -> None` — create the data directories, tables and metadata if missing. Every public entry point calls it itself, so it is only needed when an empty data directory must exist before the first call.

**[SPEC]** Eval harness results are **not** Store data: `skillsmgr/evals.py`
reads `evals/evals.json` from a skill directory and writes run results under
`<data>/evals/<name>-workspace/iteration-N/…` as files. No `Store` method,
SQLite table, or `SCHEMA_VERSION` change was added for it, and a score never
gates an install or an edit. See @docs/ADR-003-registry-bridge-and-eval-harness.md.

## SQLite schema (index only)

**[SPEC]** `_SCHEMA` (store.py ~28-53):

```sql
CREATE TABLE IF NOT EXISTS skills (
  name TEXT PRIMARY KEY,
  status TEXT NOT NULL DEFAULT 'active',
  description TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT 'uncategorized',
  license TEXT,
  version TEXT,
  disabled INTEGER NOT NULL DEFAULT 0,
  added_at TEXT,
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  action TEXT NOT NULL,
  at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE INDEX IF NOT EXISTS idx_skills_status ON skills(status);
```

**[NOTE]** Timestamps are UTC `YYYY-MM-DDTHH:MM:SSZ` (`now_iso()`). Trash-named files match `clock.TRASH_SUFFIX_RE` = `-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(?:-\d+)?Z?(?:-\d+)?$` (suffix on trashed skill names), so a collision counter may follow the `Z` (STORE-14). `_connect()` uses `sqlite3.Row` + `PRAGMA foreign_keys = ON`.

## Internal helpers (private)

**[NOTE]** `_init_db()`, `_history(action)`, `_load_skill(path)`, `_upsert_entry(name, ...)`, `_scan_dir()`, and the private path-guard adapter are used by public methods; they are not part of the API contract. Approximate line references should be regenerated when source moves.

## Open questions

- `[?]` None currently.

**[SPEC] Byte-preserving sync snapshots (2026-11-06).** Force sync saves the
exact prior document bytes at `<data>/snapshots/SCOPE/NAME/ID.md` before
replacement. Undecodable snapshots are retained for manual byte recovery;
`read_snapshot` and ordinary text restore refuse a lossy rewrite. Retention
still keeps the newest five document snapshots, not a whole-tree archive.
A failed snapshot leaves the destination unchanged.
