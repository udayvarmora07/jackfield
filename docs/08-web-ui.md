# Web UI — Sneck

**Version 0.12.3**

**AI manifest**: The GUI of Sneck is a **local web UI** (browser frontend + Python stdlib backend). It replaces the former GTK4 GUI. This doc is the single source of truth for the web UI: how it runs, what endpoints exist, and how the frontend is structured. Do not re-read source to answer questions this doc already answers.

## 2026-11-17 compatibility follow-ups

**[SPEC]** The existing hygiene response includes additive
`codex_project_config` and `claude_grouped_folders` observations, and lockfile
entries include unverified `source_path` evidence plus `name_collisions` at
the lock level. Quality uses its existing generic finding renderer for
`codex-project-skill-config`, `claude-grouped-personal-folders`,
`plugin-invocation-policy`, `lockfile-name-collision` and
`lockfile-source-path`. No extra endpoint, action or client-side scan is added.
Project declarations do not alter listing totals or native-state observations;
grouped personal folders do not become inventory instances. Unsafe or truncated
attempted observations remain partial. Scope, platform and source boundaries:
@docs/49-read-only-compatibility-followups-2026-11-17.md.

## 2026-11-17 discovery evidence and simulation labels

**[SPEC]** Workspaces includes Skill discovery evidence for a typed inventoried
skill name. The browser matches the existing adapter catalog's scope, user,
absolute and project root rules to currently observed scope paths and copies;
it does not scan extra directories or change consumer rules. Physical aliases represented in the inventory count once per consumer.
A documented scope missing from the inventory leaves the root match unverified,
because the scope may be absent or suppressed as a physical alias. The table separates observed copies, disabled or
unreadable documents, consumer-specific native declarations, source links and
recorded ordering. No matching observation is not a claim that a skill is
invisible; unobserved roots/settings, plugins, managed locations and effective
runtime loading remain unknown. Selecting a project for the separate diagnostic
does not add that project's skills to the current inventory table.

The view bounds processing to 10,000 inventory rows, 128 scope rows,
32 consumers and 64 root rules per consumer; reaching a limit labels it partial.
Name suggestions are capped at 200. Vendor facts remain those in the existing
catalog and @docs/12-agent-root-discovery-2026-09-08.md; the table is a derived
view, not a new verification of vendor behavior.

**[SPEC]** Trigger and listing-budget AI pages label routing as a configured
model simulation before sending and beside results. Selection rates, shorter
versions and verdict labels do not assert native skill activation or safety.
The HTTP routing study and native-fidelity boundary remain as documented in
@docs/48-ai-http-study-2026-11-17.md. These wording changes send no request.

**[SPEC]** Hygiene's filesystem acquisition passes a bounded error collector
through existing loader/scope reads. Unreadable roots, failed enumeration,
recursive walk errors and observed candidates that fail loading add fixed-text
`scope-scan` degradation with scope attribution. Events are capped at 100 plus
one truncation marker per scope. Missing roots and ordinary non-skill folders
are not errors. Diagnostic recursion does not follow directory links; existing
contained managed peer-link behavior remains. Known failures mark fingerprints
and summary partial, blocking browser baseline updates. Reads remain non-atomic;
a document gone before observation can still be indistinguishable from absence.

**[SPEC]** Codex listing metadata that cannot be safely interpreted is reported
under `unknown_metadata` (bounded names, omitted count and reason counts),
not as definitely listed or explicit-only. It produces `status: unknown` and
null `tokens_to_free`, while the known-only token subtotal and independently
observed budget remain available. Missing metadata keeps the documented default
listed behavior. The CLI identifies the subtotal and unknown inclusion.

## 2026-12-18 Doctor listing evidence

**[SPEC]** The Claude Code listing estimate reports `sources` counts for
personal, enabled plugin, synced plugin, synced skill and project skills, and
marks bundled skills as not counted because they live inside the Claude Code
program. Synced skills are named `anthropic-skills:<name>`. Project roots walk
up to the `.git` repository root, de-duplicate by identity and report
unreadable roots as degraded; a project with no `.git` above it is marked
partial with a stated reason. Managed `enabledPlugins` settings are read from
the documented location and command-line or non-file managed sources are
disclosed as unobserved. The Quality card shows those counts and uses
`Incomplete: bundled skills are not counted` for every under-budget Claude
listing (including legacy `within_budget` payloads), so it never shows a
confident fits verdict while bundled skills are unseen. `duplicate_name` and
`refused_name` excluded entries are labelled Duplicate name and Refused name.
The Codex card and CLI report ordered root counts for the project config-layer
`.codex/skills`, `$CODEX_HOME/skills`, `~/.agents/skills`,
`$CODEX_HOME/skills/.system`, enabled plugins and each repository
`.agents/skills` from the repository root down to the supplied folder, with the
first canonical `SKILL.md` winning when roots overlap. Terminal hygiene output
groups validation findings by severity and explanation, one summary line per
group with its count; JSON keeps every finding. The `description_listing` mode reports names-only as the default
since 0.176.0 when `[features] omit_skill_descriptions = false` is not
observed, states that only the user config layer is read, and marks that rule
version dependent rather than running Codex.

## 2026-11-17 document change baseline

**[SPEC]** Quality compares currently observed primary skill documents with
an explicitly saved browser baseline. It does not automatically save a scan.
The existing hygiene response adds `document_fingerprints`: format `version: 1`,
`status` (`observed` or `partial`), a coverage statement, `omitted`, and bounded
`instances` containing SHA-256 physical-directory `id`, primary-document
`content_hash`, display `name` and `scope`. Aliases share a physical ID; distinct
same-name folders remain distinct. Missing, conflicting, refused-link,
undecodable or unhashable documents are omitted and marked partial. The Doctor
adapter adds a SHA-256 `context_id` derived from canonical Store path, scope and
optional selected project. Acquisition failures also mark the fingerprints and
summary partial. No server file is created or changed by this read.

**[SPEC]** Save browser baseline stores one versioned blob per browser origin,
under `sneck-document-baseline-v1`. It contains only the opaque context ID,
an ISO timestamp and pairs of opaque instance IDs and document hashes. It
stores no skill names, paths, descriptions, bodies, scripts or credentials.
The project path control is still not persisted; its derived context digest
partitions the comparison. The browser profile and server address/port must
match to reuse a saved baseline. Explicit replacement is required for another
context, and forgetting removes only this browser value.

Only exact IDs present in both observations are compared. The interface shows
up to 100 changed rows and the total matching change count, with no deletion,
new-skill, safety or exhaustive-unchanged verdict. Scripts, references,
activation/settings changes and selected-project-only listing entries are
outside this inventory comparison. Saving updates current hashes and retains
unobserved prior IDs. Known degraded/partial/omitted evidence blocks saving;
invalid, oversized or unavailable storage does not overwrite the old value.
A stale tab must reload a changed browser value before saving. Saves and
forget actions take the same exclusive browser Web Lock, then recheck the
expected stored value. Report changes or navigation while waiting cancel a
save. Storage events refresh other tabs. If Web Locks are unavailable, reads
and comparisons remain available while saving and forgetting are disabled.
Other same-origin code can still edit storage outside this locking protocol.

**[NOTE]** Fingerprints describe observed text, not trusted history. Local
storage can be edited or cleared. Existing filesystem scanners can omit files,
and the reads are not an atomic snapshot against concurrent filesystem writes.
Retaining unobserved entries avoids interpreting an omitted file as a deletion.
The saved and merged baseline is capped at 10,000 entries and 2 MiB of JSON;
malformed versions, hashes, duplicate IDs and dates are refused cleanly.

## 2026-11-17 project context

**[SPEC]** Quality and Workspaces share an optional Project path picker.
`GET /api/workspaces` returns `managed_roots`, the deduplicated folders already
configured on this server; it does not enumerate projects. The default is the
Store data directory. Embedders can use the existing
`WebAppServer(..., extra_allowed_roots=[...])` constructor option to allow
additional folders before serving. The web picker cannot widen that list;
no CLI flag or persistent project binding is added. The project choice remains
in the current Tools component only and is not saved in browser storage.

**[SPEC]** `GET /api/doctor?scope=all&hygiene=1&project=DIR` adds a `project`
observation and passes the selected folder to the existing lockfile and
Claude listing checks. Project context includes `skills-lock.json`,
`.agents/skills`, `.claude/skills`, and Claude's project/local settings.
An explicit project replaces the server working project's Claude listing
entries; ordinary inventory/Doctor scope summaries still describe their
original scopes. Missing, outside, or uncheckable project paths return a
clean 400 before Doctor scanning. Relevant project paths that resolve outside
the selected folder are refused before hygiene reads. These are read-time
checks, not an atomic snapshot against unrelated filesystem writers.

**[SPEC]** `&signals_grouped=1` is an opt-in web-only shape for the hygiene
report: the top-level per-instance `unavailable_signals` rows are replaced by
`unavailable_signal_groups` (`{signal, explanation, count}`), grouped by the
same signal+explanation key and in the same first-seen order that Quality used
to group them client-side. Large libraries can report thousands of
`source-lock` rows that all carry the same explanation; grouping keeps the
displayed rows and counts identical while shrinking the response by about
1 MB at 5,000 skills. The `unavailable_signals` list inside the report's
`lockfiles` section stays as it is (it drives the APM link), and every other
hygiene field is unchanged.

**[SPEC]** `GET /api/doctor?scope=SCOPE&hygiene=1&code=1` (2026-12-24) returns
only the hidden-code check of installed skills (`installed_code` and its
findings), equal to that part of the full report. It reads bundled files, so it
is a separate request from `hints=1`; asking for both, or adding `project`, is
an error.

**[SPEC]** `GET /api/doctor?scope=all&hygiene=1&lines=1` (2026-12-24) returns
`{hygiene: {version, scope, view: "lines", projects, degraded}}`: one row per
tracked project with `folder`, `name`, `status`, `lines` (the `stale_references`
rows of `ai conflicts`, without a model) and `not_checked`, a sentence or null.
Only project instruction files are read, never one linked from outside the
project. All projects in a request share a limit of 200,000 entries. Another
scope, a `project`, or a second part is an error.

**[SPEC]** Needs attention, "Worth a look" (2026-12-24). *Not seen* lists skills
that are on in `~/.agents/skills` and have no copy in Claude Code's own folder,
only while Claude Code is tracked. Copy and Copy all use the ordinary reviewed
sync and its Undo; the shared folder is never changed. *Out of date* lists the
rows above per project. If that request fails or a project could not be fully
read, the page shows *Not checked*. Neither changes the "to go" count.

**[SPEC]** `GET /api/doctor?scope=SCOPE&hygiene=1&hints=1` (2026-12-23) returns
only `{hygiene: {version, scope, view: "hints", findings, claude_listing,
degraded}}`, where `findings` holds the similar-skill findings. Each part equals
the same part of the full report. It runs no health check and validates no
document. Without `hygiene=1`, or with `project`, it is a clean 400. Needs
attention and the skill page use it. The skill page asks on arrival for up to
1,000 skills (200 before) and leaves larger libraries to its button.
Without the parameter the web response keeps the original per-row list. The
CLI's `doctor --json` output always keeps the per-row list; the web reshaping
never touches the shared report or the CLI serializer.

**[SPEC]** `&slim=1` is an opt-in web-only shape for `GET /api/skills`: each
row drops only fields no web-UI list consumer reads — `provenance`,
`physical_root`, `metadata_hash`, `observed_at`, `root_availability`,
`discovery_recursive`, `tokens_method`, `tokens_pct`, `effective_state`,
`encoding_error`, `document_conflict`, `missing_required`, `added_at` and
`updated_at`, plus `effective_state`/`partial` inside `native_state`
(`reason`, `sources` and `observed_setting` stay: the reader's native
settings panel and the model read them). The startup refresh in `state.js`
requests `?scope=all&body=0&slim=1`; at 2,000 rows that is about a third
fewer bytes. Absent or `slim=0` keeps the documented public shape from the
client integration contract below byte for byte, and blank, invalid or
repeated flags are a clean 400 before scanning, like `body=`.

Changing the path clears old reports and invalidates in-flight reads. Clearing
it restores the original no-project report. Human visual and spoken
screen-reader sign-offs remain separate.

## 2026-11-07 continuation

**[SPEC]** Agent trash uses the existing `GET /api/trash?scope=<agent>` and
`POST /api/trash/<name>?scope=<agent>` endpoints. Restore can select
`trash_path` for an exact removed copy, refuses an occupied destination, and
Trash & backups lists agent trash separately from global trash. Agent removals
can offer the same scope-aware Undo. Purge remains global-only.

**[SPEC]** Batch approval includes affected-tree digests covering companion
files and directories as well as skill document content and enabled state.
Tree inspection refuses symlinks/special files and is bounded to 256 entries,
16 path components, 4 MiB per file and 16 MiB total per skill. A changed source
or overwritten destination requires another preview. These checks provide
staleness detection; unrelated processes can still write outside the tool's
advisory locking protocol.

**[SPEC]** A skill directory linked into another known managed agent root is
readable through list/detail/raw views with `link_followed`, `read_only`,
`linked_to` and `link_target_root` metadata. The reader shows its document
and the linked folder, disables editing/file toggles through that alias, and
keeps both alias scope views and the writable owner. Physical documents
are deduplicated for reference voting; alias views retain their per-agent
filters and counts. Links outside managed agent roots retain the previous refusal. This
changes inspection only; the filesystem remains authoritative.

## Why web and not GTK

- GTK4 + PyGObject made cross-version GUI work slow and fragile (progress log has the receipts: `set_data` unsupported, Popover API differences between GTK4/GTK3).
- The Store layer is UI-agnostic, so it became the backend unchanged.
- Web tech gives a far better polish-to-effort ratio for a local tool (same approach as Jan / LM Studio / AnythingLLM / Open WebUI).
- "Website" here means **localhost only** — nothing is hosted or exposed.

## Architecture

**[SPEC] 2026-11-23 one interface.** `/` serves the interface directly from
`sneck/webui/`. The classic interface was removed; `/v2`, `/v2/`,
`/v2/index.html`, `/classic`, `/classic/` and `/index.html` answer a `307` to
`/` (query kept, fixed local `Location`), and `/v2/<asset>` still serves the
asset for old links. Its look is specified in `DESIGN.md`. Skill detail exposes
partial native-settings declarations from existing `native_state` records.
These are read-only evidence, not effective loading or filesystem toggle state.
File switches rename documents and do not edit native settings. Unreadable-byte
Needs attention items keep manual guidance because text Undo cannot restore binary
snapshots. The backend can preserve such bytes during explicit force sync;
manual snapshot recovery is documented in
@docs/30-backend-continuation-2026-11-06.md. Current combined verification and
remaining coverage limits are in @docs/31-combined-e2e-verification-2026-11-06.md.
The optional developer runner is `tools/e2e_v2/run.py` (external Playwright,
no runtime dependency). It isolates fixtures and server lifetime and supports
measured browser zoom on isolated X11.
**[SPEC]** CI runs `tools/e2e_v2/run.py` headless on every push and pull
request (the `e2e` job in
`.github/workflows/ci.yml`). Playwright is installed from the hash-verified
lockfile in `tools/e2e_deps` with `npm ci --ignore-scripts` and drives the
runner's own Chrome; locally use
`NODE_PATH=tools/e2e_deps/node_modules python3 tools/e2e_v2/run.py --output-dir <private dir>`.
The runner also accepts `--browser firefox` with the Playwright-managed
Firefox build. `firefox-e2e.yml` runs the full suite that way weekly and on
pull requests that change `tools/e2e_v2` or `tools/e2e_deps` (192/192 passed
locally on 2026-12-12). Setup is in
@docs/32-continuation-verification-2026-11-06.md. The runner reports the
engine and version with its results.

**[SPEC] Automated accessibility rules (2026-12-11).** The suite runs
axe-core 4.14.1 (exact pin in the same `tools/e2e_deps` lockfile) on 22 pages:
every navigation place, a skill's reader, why and edit views, New skill,
recovery and the not-found page. Each page is checked at 1280 px and 390 px
wide, in light and dark, against the WCAG 2.0, 2.1 and 2.2 A and AA rule tags.
Any violation fails the test. axe-core is evaluated through the debugging
protocol, so the app's CSP is unchanged. Its first run found one rule, WCAG
2.5.3 (label in name). The Needs attention link read as "Needs attention6"
and the New skill layout buttons were named by title only. The link text now
has a space before its count, and each layout button is named by its visible
title and hint. With more than 99 items the badge shows `99+` and the name
keeps the exact count; the fixture does not reach that case. Automated rules
cover part of WCAG only. The screen-reader and perceptual review still require
a person and remain unclaimed.

The runner stops a browser suite that has not finished in fifteen minutes,
including the full phone layout sweep. Within that window a scenario with no
result after four minutes is reported as failed by name and ends the run, since
the shared page is no longer trustworthy. After each navigation the suite waits
for the new page's API reads only (`tools/e2e_v2/settle.cjs`): Firefox never
reports an outcome for some requests that a navigation cut off, so waiting for
the previous page's reads could hang.

**[NOTE]** For a computed-style comparison, collect a fresh baseline and
candidate with the same snapshot harness revision, operating system, browser
version and installed fonts. Each run creates its own private synthetic library. Point
`JF_STYLE_SNAPSHOT` at a fresh directory for each capture, then compare the
full files. Capture mode gives rendered dates a synthetic clock and sets
locale and timezone defaults. The ordinary end-to-end run exercises native
elapsed time.

```bash
export NODE_PATH=tools/e2e_deps/node_modules
jf_evidence=$(mktemp -d)
# Run this from the baseline checkout.
JF_STYLE_SNAPSHOT="$jf_evidence/baseline" python3 tools/e2e_v2/run.py --output-dir "$jf_evidence/baseline-fixture"
# Run this from the candidate checkout.
JF_STYLE_SNAPSHOT="$jf_evidence/candidate" python3 tools/e2e_v2/run.py --output-dir "$jf_evidence/candidate-fixture"
git diff --no-index --exit-code --stat -- "$jf_evidence/baseline" "$jf_evidence/candidate"
```

**[NOTE]** For stylesheet rule usage, point `JF_CSS_COVERAGE` at a fresh
directory. The complete Chromium run then writes `unused-rules.json`, which
lists each selector block that no page matched, by stylesheet and line. The
runner refuses the variable with `--browser firefox`, `--pilot` or a
`BROWSER_TEST_FILTER`, because those runs would collect incomplete or no rule
usage. Pair the report with `python3 tools/css_unused.py`, the static scan
for class names that no template or script references. A rule that neither
check uses can still style a state the fixture never reaches, so read it
before deleting it.

**[SPEC] Startup and list projection (2026-11-06).** Overlapping scopes,
all-skills and stats reads can share an in-flight merged scan for agent rows.
Scope summaries separately scan the global filesystem root, so unindexed
documents are still counted and a missing or corrupt index is not repaired
or required by `/api/scopes`. Completed reads are never cached. An uncontended scan avoids copying its
result. When there are waiters, a private snapshot is published outside the
shared lock and every waiter receives an independent copy. Hygiene path
resolution is memoized only within one report, including cleanup on failure.

`body=0` omits document bodies from response rows, after body-aware
search and pagination; `body=1` or an absent flag preserves the existing
response fields. This does not add bodies to metadata-only global rows.
Blank, invalid or repeated flags are a clean 400 before scanning. Detail and
raw-document routes still return full content. Opening an editor fetches the
detail when necessary and refuses a missing or superseded selection.

**[SPEC] The interface requests `body=0` and reads documents lazily (2026-11-07).**
The startup refresh in `state.js` requests `GET /api/skills?scope=all&body=0`. Identity, size and
state fields (`content_hash`, `tokens`, `description`, `physical_path`, scope
and observed state) keep the list usable, and `model.js` marks each copy with
`bodyLoaded` so an empty document is distinguishable from one that has not
been read. `ensureBodies(copies)` fetches `GET /api/skills/<name>?scope=<scope>`
only for copies without a body, coalesces concurrent requests for one key, and
caches by `scope + name + content_hash` so a changed document refetches. An
explicit Retry (`retryBodies`: Retry comparison, Try reading again, Retry
document) never joins a read already in flight, in either `ensureBodies` or
`Domain.api`: it issues a fresh read that later identical callers join, and the
replaced read's outcome is ignored, so a failure fixed before Retry is not
reported again (2026-11-28). The
cache is emptied on every list reload, because that reload produces fresh
copies. Bodies are ensured before opening the reader, computing the reader's
missing-line marks, Needs attention comparisons,
and the editor; the editor waits for the body and does nothing if the reader
navigated away while it was fetched, and the reader shows "Loading document…"
instead of rendering an unloaded body. The reader waits only for a copy it can
actually read: a linked entry the tool refuses to follow and a folder whose name
it cannot address are never requested, so the reader states why (the shared
`BROKEN_WHY` wording) instead of waiting, and Edit stays disabled with the same
explanation. When one `(scope, name)` pair occurs twice in the model — a
recursive scope holding two instances of one name — `ensureBodies` reads
`GET /api/skills?scope=<scope>&q=<name>` once for that pair and matches each
copy by `physical_path`, recording "This copy could not be matched to a single
document." rather than guessing, while every unique copy keeps the
name-addressed read; the editor's post-fetch identity check compares the skill
name and route, so a periodic re-read that replaces the object for the same
skill does not silently discard the editor. Grouping, "copies differ" and
reference selection stay keyed on `content_hash`, never on a body. Turning a
copy off or on appends the observed token effect to the toast ("frees about N
tokens of that agent's budget" / "uses about N tokens"), summing the copies for
"turned on everywhere", and omits the clause when the count is zero or unknown;
the same estimate sits beside each copy switch on the skill page.

Bounded locale formatter caches and Vue-derived row metadata avoid repeated
work during unrelated renders. Checkbox membership uses a Set. Quality findings render 50 at a time and
the copy pickers (Validate a copy, Update from folder) filter by name and render
at most 200 options, so a 2,000-copy library stays usable.
Regression coverage: `tests/test_performance_backend.py`,
`tests/test_performance_http.py`, `tests/test_performance_frontend.py` and the
browser runner.

```text
Browser (Vue 3, compiled ahead of time)
   │  JSON REST + static files
   ▼
webapp.py (http.server ThreadingHTTPServer, 127.0.0.1)
   │  Store public API only (scopes layer for agent dirs)
   ▼
store.py ──> filesystem (source of truth) + SQLite index
```

- **Backend**: `sneck/webapp.py`. Stdlib only. Serves the static frontend from `sneck/webui/` and a REST API under `/api/`. Request security, JSON serialization/body parsing, and multipart folder-upload staging live in private `web_security.py`, `web_serialization.py`, and `web_upload.py` modules; `webapp.py` keeps the route and compatibility interfaces. Safe local source updates delegate to the filesystem-owned `source_update.py` review/snapshot service; scope-aware endpoints delegate to the `scopes` layer (`sneck/scopes.py`), which reads/writes agent skill dirs directly (no DB).
- **Frontend**: `sneck/webui/` contains the pages, styles and scripts. The interface loads the vendored Vue and Markdown parser from local static files. `domain.js` owns transport, formatting, frontmatter and Markdown rendering. `app.js` mounts the composed Vue features. Plain script loading keeps the UI offline and requires no build step.
- **Compiled page**: users install nothing extra and no CDN is contacted. The
  sources are plain HTML, CSS and JS; `tools/webui_build/build.mjs` (developer
  only, npm packages locked by hash) writes `webui/compiled/`, which holds the
  same scripts with every Vue template already compiled. After editing anything
  in `webui/`, run `npm ci --ignore-scripts --prefix tools/webui_build` once and
  then `node tools/webui_build/build.mjs`. `tests/test_compiled_ui.py` and CI fail
  when the folder is out of date. `compiled_ui.py` serves the sources whenever
  the manifest does not match them, so an edit shows up on reload before a rebuild.

### Architecture choice after the 2026-09-20 desktop comparison

The canonical experience remains the filesystem-authoritative Python service on
loopback with vendored Vue and no frontend build. The existing
`desktop_launcher.py` Chromium app-mode window is the preferred zero-dependency
desktop presentation of that same UI, with the browser remaining the fallback.
Tauri is not a reason to rewrite the frontend in React or Rust; it is only a
future DEC-09 experiment if installer, tray, keychain, or signed-updater demand
is evidenced and the packaging prerequisites are approved. See
docs/14 (kept outside this repository) and
@docs/15-product-ux-delivery-plan-2026-09-15.md for the comparison and gates.

The Install modal also exposes the skills.sh registry through the existing
`POST /api/install` route. Browse/search/curated and the first fetch request are
read-only and cache-aware; fetch returns a bounded review id. A separate POST
with that `review_id` and `trust_confirmed: true` revalidates and commits the
single-use, expiring snapshot into the global Store without another network
request. The backend delegates to `registry.py`, which validates the HTTPS
endpoint, optional bearer token, response/snapshot bounds, cache state, private
review artifact, and provenance sidecar before calling the existing Store
`add()` path. Trust confirmation does not imply malware scanning or a signature.

## How to run

A `--host` that passes the loopback policy is bound as the **normalised** value,
and a socket-level bind failure becomes a clean `StoreError` naming the host
rather than the interpreter's `gaierror` (docs/24 §D3-12).

```bash
python3 -m sneck webui            # serves on http://127.0.0.1:8765, opens browser
python3 -m sneck gui              # alias (same thing)
python3 -m sneck webui --no-browser
python3 -m sneck webui --port 9000
```

`gui` remains as an alias of `webui` so old muscle memory and scripts keep working.

**Optional desktop window (issue #9):** the recorded verdict rejects bundling a
third-party webview (`pywebview`) — it would add an install plus OS webview
runtimes and native failure modes to a deliberately dependency-free UI. The most
that may exist is an *unbundled, loopback-only launcher*, and that is
`desktop_launcher.py` (repo root, **not** in the wheel, no new dependency): it
starts the same stdlib server and opens the page in a Chromium-family
`--app=` window, falling back to the default browser when none is installed.

```bash
python3 desktop_launcher.py                 # chromeless app window on 127.0.0.1:8765
python3 desktop_launcher.py --plain         # force the default browser
python3 desktop_launcher.py --print-only    # show what would happen, exit
```

It refuses any non-loopback `--host`, and `sneck webui` stays the supported
entry point; the launcher never replaces it. Both it and the harness resolve
Chromium through `launcher_security.trusted_executable()`, so an unsafe PATH
match is skipped rather than executed. The harness leaves Chrome's renderer
sandbox enabled and passes `--remote-debugging-address=127.0.0.1` with an OS-
selected ephemeral port; its CDP endpoint is intentionally a local developer
seam, not a network service.

## Scopes (tracking other agents' skills)

The aggregate list adds `physical_root` and `physical_path` as derived
observations. The Skills table groups same-name copies and presents observed
states by agent. Physical aliases are deduplicated for logical selection.
Detail and copy actions preserve exact, scope-qualified targeting. Effective
agent loading and precedence remain unknown.

**[SPEC]** The web UI tracks skills across agent scopes — the same scopes the CLI exposes (`--scope`). Scope ids: `global` (the manager's own store), `claude-code`, `codex`, `cursor`, `opencode`, `gemini`, `antigravity`, `commandcode`, `agents`, plus project-local scopes. `cursor` maps to `~/.cursor/skills` and is shown as Grok Build (its former name is in `formerly`); `antigravity` maps to `~/.gemini/config/skills`; `agents` maps to `~/.agents/skills`. Aggregate scope views deduplicate aliases by resolved physical path (first stable descriptor wins), while direct scope ids remain compatible. Rows whose on-disk directory name fails the canonical `NAME_RE` rule are still listed — the filesystem is the source of truth — but carry `addressable: false` and an `unaddressable` instance state, so the UI does not offer a row that would error the moment it is clicked (SCOPE-14). See @docs/ADR-002-root-consumer-effective-state.md and @docs/12-agent-root-discovery-2026-09-08.md.

- **Scope switcher** in the topbar (`activeScope` persisted to `localStorage` as `sneck-scope`; default `all`).
- Agent scopes are read/written directly on disk (no DB index). Disable/enable renames `SKILL.md` <-> `SKILL.md.disabled` in place; remove trashes to `<scope-base>/../trash` (e.g. `~/.agents/trash`).
- Global scope is the manager's Store + SQLite index; export is global-only.

### Agent tracking (2026-11-26) [SPEC]

`<data>/tracking.json` says which agents, project folders and tool groups the
**web UI** shows; it never changes a skill on disk, and the CLI never reads it
(`--scope` is unchanged). Antigravity became a built-in agent after this file
format: when a custom agent already uses its folder, the custom agent keeps the
column, Trash and snapshots, and the built-in one is left out until it is removed. `sneck/tracking.py` owns the document; the web
server binds a per-server `tracking.Overlay` in each request thread
(`context.SCOPE_OVERLAY`, like the bound Store), and `scopes.known_scopes()`
then returns the tracked view: untracked built-in agents are absent, custom
agents (`custom-<name>`, flat folder) are added, the Shared folder (`agents`)
appears only while a tracked agent reads it, and project scopes come from
`projects.showing` (filtered by each agent's `count_projects`) instead of the
start-up folder. So `/api/scopes`, `/api/stats`, `/api/skills`, `/api/search`,
`/api/tokens`, batch, sync and the per-skill read/write/toggle/trash routes all
filter or refuse on the server; an untracked agent is refused in plain words
("Grok Build isn't tracked. Track it in What to track…"). `/api/workspaces` drops
the adapter records of untracked built-in agents. A missing file means "track
everything found" (with the start-up folder as the one project when it holds a
project skill folder that isn't a built-in root), which is exactly the
pre-tracking behaviour. A broken file also tracks everything found, drops
custom agents, and is copied aside before the first save. Links inside a
tracked agent's folder into an untracked agent's folder still read as the
tracked agent's skill (peer roots are every built-in root). The `check-folder`
route and the report count skill folders by checking that `SKILL.md` /
`SKILL.md.disabled` exist; they never open a file. Like every route, these are
protected only by the 127.0.0.1 binding.

**Frontend.** Tracking is available from the Skills table and Settings:

- `#/settings/tracking` is What to track (S14), with Add other agent / Edit
  (`#/settings/tracking/add-agent`, `#/settings/tracking/agent/<id>`, S16) and
  Add project folder (`#/settings/tracking/add-project`, S18). Markup is in
  `index.html`. `webui/tracking.js` registers the state and actions on the root app.
- Every change is one whole-document `PUT /api/tracking`; Undo puts the
  previous document back with the current revision. A failed save (including
  409) is shown beside the row that caused it; the row keeps its saved state.
- Stop tracking / Remove on What to track opens a confirmation dialog.
  In Skills, the agent column's options open the confirmation in the side
  panel or phone sheet. Both show the affected columns and skills, state
  that nothing on disk changes, and offer Undo after saving.
- The Skills toolbar includes the project picker, Manage agents, notices for
  newly found agents, broken tracking data and missing projects, and an empty
  state when no agents are tracked.
- In Advanced, switched-off groups (`add` → add-skills, `inspect` → check-setup,
  `ai` → ai-assist) are hidden from the directory, tool navigation and command
  palette. Settings and What to track remain available. A direct link to a
  switched-off tool offers Turn it on. Update from folder follows Add skills.

## REST API

Scoped skill list/search/detail records additionally include `native_state`.
It is fresh read-only evidence from selected native JSON settings — Claude
Code, OpenCode, and the Gemini CLI — with ordered per-file declarations,
explicit missing/invalid/unavailable sources, and `partial: true` /
`effective_state: unknown`. Existing enabled, disabled,
status and instance-state fields do not change meaning. The observation context
is the server process's current directory. Exact sources and bounds:
@docs/12-agent-root-discovery-2026-09-08.md. These observations establish no
runtime loading claim and do not write native settings.

All endpoints return JSON unless noted. Errors are **one shape**:
`{"error": "message", "code": "<stable string>"}` — `error` is always the human
message, `code` is always a machine-readable slug (the exception's own code
when it has one, such as `review-not-found`, otherwise `bad_request`,
`forbidden`, `not_found`, `skill_not_found`, `unknown_endpoint`, `conflict`,
`too_large`, `unsupported_media_type` or `internal_error`). This unified two
families the audit found disagreeing: 39 routes emitted `{"error": ...}` while
the source-update family emitted `{"code", "error"}`, so a client could not
branch on one key (docs/24 §D3-7).

JSON bodies are bounded to 64 nested containers; invalid/deep JSON and project
paths whose user expansion or resolution fails return a clean `400`. This
also applies to the source-update JSON routes and doctor/explain.

Statuses: 400 (StoreError/invalid bounded input), 403 (host or cross-origin rejection), 404 (SkillNotFound / unknown / a broken data layout — an unrecognised `/api/…` path is answered as JSON `404 {"error": "unknown endpoint"}` and never falls through to the static handler), 405 (an unrouted verb, see below), 415 (non-JSON body on a JSON mutation endpoint), and 500 (internal). Reads share the mutation status codes: `GET` with a bad `Host` is a `403`, not a silent success.

**[SPEC] Reads never write; routes depending on the Store layout share one 404.**
`GET /api/skills`, `/api/stats`, `/api/doctor` and `/api/search` used to run the
write path's bootstrap, so one request against a data directory that did not
exist created four directories and a 32 KB SQLite file. They no longer do: a
read opens the index without creating the layout, the file, or the schema. When
a component of `<data>` is a regular file (or the index is a directory), routes that inspect that component answer the **same** `404` with the same body naming the path and its
`mv <path> <path>.broken` repair — previously four routes answered `400` with
the interpreter's own `mkdir_private` text while `/api/scopes` and `/api/trash`
still answered `200`, leaving the UI half-broken and half-looking-healthy
(docs/24 §D3-4). `StoreLayoutError` carries `status = 404`, so the existing
`StoreError` branch routes it with no special case. Independent template
listing can still succeed when the skills component is broken.

**[SPEC]** Requests are accepted only on a loopback-bound server with the
configured loopback `Host` and port. This policy applies to **every** request,
`GET` included — not only to state-changing methods (SEC-1). Before this was
fixed, an attacker-controlled `Host` plus cross-site Fetch Metadata still
returned `GET /api/skills` and the full `GET /api/export` archive, and the
response was readable because a browser enforces CORS only on non-simple reads.
`web_security.validate_request()` is therefore run by `do_GET`, `do_HEAD`,
`do_POST`, `do_PATCH`, `do_PUT`, and `do_DELETE`.

- `Sec-Fetch-Site: cross-site` is rejected (`403`), as are a mismatched `Origin`
  and a mismatched `Referer` (only the scheme+authority of a `Referer` is
  compared).
- Local CLI/test clients may omit browser-only headers; a header-absent request
  is valid by design. If `Origin`, `Referer`, or `Sec-Fetch-Site` is supplied it
  must pass the same-origin policy.
- JSON mutation endpoints require `Content-Type: application/json`; raw archive
  and multipart import keep their explicitly documented content types.
- **Every `POST` declares `application/json`, bodyless ones included** (R9/S4):
  `/api/trash/purge`, `/api/rebuild`, `/api/resync`, enable/disable and trash
  restore answer `415` otherwise, so a `text/plain` "simple request" can no
  longer empty the trash. The multipart `POST /api/source-updates/reviews`
  upload is the one exception and enforces `multipart/form-data` itself.

**[SPEC] A parameter that cannot be used is a `400`, never a silent default**
(docs/24 §D3-8). `?limit=abc`, `?limit=`, `?limit=1.5`, `?limit=١٢٣` and
`?window=bogus` were all answered `200` with the documented default substituted,
so a client could not tell its request had been ignored. Numeric parameters are
matched against `^[0-9]+$` rather than `int()`, because `int(" 5 ")`,
`int("1_0")` and `int("١٢٣")` all succeed and silently accepting them is the
same defect in smaller clothes. Query strings are parsed with
`keep_blank_values=True`, so `?limit=` is distinguishable from an absent `limit`
at all — without it `parse_qs` drops the pair and the two look identical.
History requires `limit >= 1`; an explicitly blank `window` is invalid.
An over-limit declared Content-Length receives `413` immediately and the
connection is closed without draining its body. Every other body that no handler
read (an unknown endpoint, a refused media type or `Host`) is read and discarded
after the reply, for at most `DRAIN_SECONDS`: closing a socket with unread input
resets the connection, and the client can lose the refusal.

`to_scopes` is validated the same way on every route that takes it.
`/api/sync` validated nothing: `to_scopes: [123]` answered `200` and reflected
the integer back as an `"unknown scope"`, and `to_scopes: "global"` — a string
where a list was expected — answered `200` by iterating the string's
**characters**, returning one "unknown scope" entry per letter. A *well-formed*
scope id that simply does not exist is still reported in `skipped`, because that
is an answer rather than a malformed request.

**Other verbs.** `HEAD` mirrors the equivalent `GET`: identical status, headers
and `Content-Length`, with the body suppressed (a `HEAD /api/skills` is how a
client checks reachability without transferring data). `OPTIONS` and `TRACE` are
**not** routed: they return `405` with a JSON body `{"error": "method not
allowed"}`, an `Allow: GET, HEAD, POST, PATCH, PUT, DELETE` header, and the full
security-header set. They previously fell through to the stdlib default handler,
which answered with an HTML `501` carrying **no** security headers at all
(`BUG-9`).

Responses, including archive downloads, include `Content-Security-Policy` with `frame-ancestors 'none'`,
`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, and `Cross-Origin-Resource-Policy: same-origin`.

**[SPEC] Caching and compression (2026-12-20).** HTML and every API response
keep `Cache-Control: no-store`. Static assets (scripts, styles, vendored Vue,
fonts, icons) send `Cache-Control: no-cache` with a strong SHA-256 `ETag`
for the selected representation. A matching validator answers `304` with
no body or `Content-Length`. Text assets of 1 KB or more can use gzip
(level 6), negotiated with `Accept-Encoding` and `Vary: Accept-Encoding`.
Images and fonts are served without gzip. The 128-entry cache keeps body
and validator pairs keyed by path, file identity, change time, modification
time and size. The static reader accepts regular assets up to 8 MiB.
Edits that preserve every observed stat value can still
require a restart. JSON is never compressed (docs/52, "Rejected": on
loopback it costs more CPU than it saves). List pages use compact separators.
The listen backlog is 64. A connection is reused only after a complete static-file
answer to a GET or HEAD that announced no body, and is let go after 10 idle
seconds. Every other answer sends `Connection: close`, because an upload, a
refusal or a download can stop part-way and leave bytes that would be taken for
the next request. Tests: `tests/test_web_static_cache.py`,
`tests/test_web_connection_reuse.py`.

**[SPEC] First view (2026-12-22).** `index.html` preloads the two reads the
first refresh makes, so they overlap with loading the scripts; each answer is
used once and a later refresh asks again. `webapp.run()` opens the browser as
soon as the socket accepts connections and reads the inventory once in the
background; a page request that arrives during that read joins it, and a later
one still reads every file. The AI modules are imported by the routes that use
them. Tests: `tests/test_first_view_speed.py`.

**CSP details (SEC-4, SEC-5).** The full policy is
`default-src 'self'; script-src 'self'; style-src 'self'
'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none';
frame-ancestors 'none'; form-action 'none'`.

- `form-action 'none'` is stated explicitly because `form-action` does **not**
  fall back to `default-src`; without it a future injected `<form
  action="https://…">` could submit. There is no `<form>` in the UI, so this is
  free defence-in-depth (`SEC-5`).
- `script-src` allows neither `'unsafe-eval'` nor `'unsafe-inline'` (`SEC-4`,
  closed 2026-12-22). The compiled page carries ready render functions and the
  runtime-only Vue build. `'unsafe-eval'` is sent only with the uncompiled
  `index.html`, which a developer sees after editing a source, because that Vue
  build compiles templates with `Function(code)()`. The Markdown renderer still
  processes untrusted `SKILL.md` bodies and must keep raw HTML inert (locked
  rule 4). Pinned by `tests/test_audit_batch5_contracts.py` and
  `tests/test_compiled_ui.py`.

Skill path parameters are URL-decoded by segment and then validated by the
canonical skill-name/root-containment guards before any Store or scope path is
constructed. Encoded traversal attempts therefore receive HTTP 400 and do not
mutate an outside directory.

### Skills

The list response includes derived `physical_root` and `physical_path` values
when the filesystem can resolve them; these are presentation observations, not
new persistence or authority.

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/skills[?scope=SCOPE][&q=TERM][&limit=N][&offset=N][&body=FLAG][&slim=FLAG]` | — | list of skills (scope-aware; default global), including root availability, consumer, discovery recursion, `addressable`, observed instance state, and unresolved effective-state metadata. `body=0` (the list view) omits bodies and the parsed `portable_frontmatter` / `frontmatter_extensions` maps, which no list reads (the detail route still returns them; 2026-11-20); absent or `body=1` preserves existing fields. Invalid, blank or repeated body flags are 400s before scanning. `slim=1` (opt-in, web-only; see the SPEC note above) additionally drops list fields no web-UI list consumer reads; absent or `slim=0` preserves every field, and invalid, blank or repeated slim flags are likewise 400s before scanning. Search remains body-aware. **Opt-in paging:** `limit`/`offset` bound the page and every response carries `X-Total-Count` (the unpaged total). An unpaged request still returns every row, because the web UI depends on it. List pages are serialized with compact separators (`,` `:`); the parsed value is unchanged. Paging parameters this API does not implement (`page`, `per_page`, `cursor`, `before`, `after`, `start`, `skip`, `first`) are a `400` naming `limit`/`offset`, not silently ignored; `limit` is capped at 500 (docs/24 §D3-9) |
| GET | `/api/skills/<name>[?scope=SCOPE]` | — | full record incl. body + path. A row whose directory is gone answers `404 skill_not_found` rather than `200` with the stored body — `list()` already omits it and `doctor()` still reports it as a stale row, so serving it here was the one route returning content the filesystem does not have (docs/24 §D3-6) |
| GET | `/api/skills/<name>?scope=SCOPE&view=reader&target_path=PATH` | — | Skill page view for one selected folder. Returns physical `path`, `filename`, `content_hash`, exact UTF-8 `raw`, parsed `body`, main-document `lines`, bounded `files` with relative paths and nullable line counts, `files_incomplete`, and nullable `claude_listing` for personal Claude Code skills. |
| GET | `/api/skills/<name>?scope=SCOPE&view=create-place` | — | `{path, occupied}` for a failed creation. `path` identifies the scope root and `occupied` reports whether the exact flat entry exists. The check reads no document and creates no files. The create call rechecks the destination. |
| GET | `/api/skills/<name>/raw[?scope=SCOPE]` | — | raw SKILL.md text (text/plain) |
| POST | `/api/skills[?scope=SCOPE]` | `{name, description, category?, version?, license?, compatibility?, allowed_tools?, body?}` | Created record (201). `preview=1` returns `{name, content}` (200) with the exact serialized text and writes no files. The create call still checks the destination. |
| PATCH | `/api/skills/<name>[?scope=SCOPE]` | Partial fields from POST and optional `expected: {path, content_hash}` | `{name, changed}`. Guarded changes verify the folder and hash under the write lock and return the exact `snapshot` ID and resulting `content_hash`. |
| POST | `/api/skills/<name>/disable[?scope=SCOPE]` | — | `{name, disable: true}` |
| POST | `/api/skills/<name>/enable[?scope=SCOPE]` | — | `{name, enable: true}` |
| DELETE | `/api/skills/<name>?purge=0\|1[&scope=SCOPE]` | — | Store.remove / scopes.remove_skill result |

### Safe local source updates

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/api/source-updates/reviews` | bounded `multipart/form-data` with `name`, `scope`, optional `target_path`, optional `external_scan` (`static`/`llm`), and exactly one uploaded skill tree | `201` pending review, or `200` blocked/no-change evidence |
| POST | `/api/source-updates/reviews/from-snapshot` | JSON `{name, scope, target_path?, snapshot_id, external_scan?}` | rollback review using the same validation/diff pipeline |
| GET | `/api/source-updates/reviews/<review_id>` | — | public review evidence; no staged private path |
| POST | `/api/source-updates/reviews/<review_id>/commit` | JSON `{name, scope, target_path?, approve: true}` | atomic apply result, source-lock evidence, and opaque snapshot id |
| DELETE | `/api/source-updates/reviews/<review_id>` | — | cancellation of a pending review |
| GET | `/api/source-updates/snapshots?name=NAME&scope=SCOPE[&target_path=PATH]` | — | newest five exact-target recovery snapshots. A snapshot taken when an AI proposal was applied carries `provenance` (`feature`, `model`, `provider`, `local`, `request` summary, `section`, and `accepted_hunks`/`total_hunks` after a partial selection); restoring it undoes that change |

Update review responses include target/source identity, hashes, bounded
added/removed/changed/line-ending-only/binary diff evidence, local-edit
evidence (`local_edits` with `state`, up to 50 changed `files` and
`files_total`, `replaced`/`replaced_total`, `kept`, a plain `sentence`, and
`snapshot` with `will_be_saved`, `where` and `how_to_restore`), validation,
advisory risk policy/findings, activation preservation, expiry, and snapshot
policy. A review is private and expires after 24 hours. Applying requires the
exact reviewed name/scope/path and explicit `approve: true`; a second apply
cannot mutate the target. `409` indicates a target or staged candidate changed
after review, `404` an unavailable review/snapshot/target, `413` a bounded
upload/artifact limit, and `415` the wrong JSON/multipart type. All responses
retain `Cache-Control: no-store` and the existing loopback security headers.
Global index reconciliation happens only after filesystem success; post-commit
warnings identify the committed filesystem state and recovery snapshot rather
than reporting a false rollback.

**[SPEC] Optional SkillSpector evidence (2026-11-06).** The registry fetch
review and both source-update review routes accept an opt-in `external_scan`
value: `true` or `"static"`, `"llm"`, or `{"llm": bool}`. Anything else is a
`400`. When present, the response carries `external_scan` (registry:
`inspection.external_scan`), produced by `external_scan.skillspector_evidence()`
on a private copy of the staged candidate. It is advisory only: it never changes
validation, readiness, `commit_allowed` or the commit/apply path, and commit and
apply never re-run it. The LLM mode uses the server process's environment
(`SKILLSPECTOR_PROVIDER` and that provider's key); no key is accepted over HTTP,
stored, or returned. The Settings page stores the choice in
`sneck-external-scan` (browser-local), and both review panels render the
evidence as escaped text with bidi-isolated matched snippets. Data egress is
stated beside the setting and in every result.

### Search / maintenance

| Method | Path | Notes |
|---|---|---|
| GET | `/api/search?q=term[&scope=SCOPE]` | search over name/description/body (scope-aware); bounded wildcard failures return the standard JSON `StoreError` 400 |
| GET | `/api/stats` | Store.stats plus scope/token enrichment: `scopes`, `all_total`, `all_tokens`, `all_avg_tokens`, `window`, `window_tokens`, `all_pct_window`, `largest`, `has_tiktoken`, and `about` (`version`, and `data_dir` with the home folder shown as `~`; the Help page reads it). When an enrichment step fails, the documented keys are still filled with safe fallbacks and the step is named in a `degraded` array (e.g. `"largest"`, `"scopes"`) |
| GET | `/api/doctor[?scope=all]` | Store.doctor (global), including filesystem/index drift and transaction-artifact diagnostics; `?scope=all` adds `scopes` + `duplicates` (`scopes.find_duplicates()`), and on an enrichment failure both are returned as `[]` with an entry appended to `degraded` (`[{"section", "reason"}]`), so a client can tell "no duplicates" from "the scan crashed" |
| GET | `/api/doctor?scope=SCOPE&hygiene=1` | Adds the bounded, deterministic, read-only Skill Hygiene Report under `hygiene`; uses only configured observed scope records, preserves ordinary Doctor output, rejects unknown scopes and `explain`, and returns degraded/unavailable evidence without a new endpoint or mutation. The report includes an advisory `ignored-frontmatter` finding for a documented behavioural key (`disable-model-invocation`, `allowed-tools`, …) that the reading consumer does not document; scopes without a documented key list (`global`, `commandcode`, `cursor`, project scopes) add a `frontmatter-key-support` unavailable signal instead. The report's `lockfiles` section reads the `skills` CLI's global `.skill-lock.json` and (when a project root is supplied) `skills-lock.json`, comparing declared copies read-only; without the optional contained `project` query, that lock is reported unavailable. The report's `claude_listing` section estimates the Claude Code skill listing from `sources`: personal `claude-code` scope skills, enabled Claude Code plugin skills (installed marketplace plugins filtered by `enabledPlugins` in user, project, local and documented managed settings, plus skills-dir plugins from the existing `.claude-plugin/plugin.json` discovery), synced plugins under `~/.claude/plugins/synced` and synced skills under `~/.claude/skills/synced` named `anthropic-skills:<name>`, and the project's `.claude/skills` roots from the supplied directory up to its `.git` repository root. Unreadable project roots add `claude-listing` degraded evidence; command-line `--settings`, `--add-dir` and non-file managed sources are disclosed as unobserved in `partial_reasons`. Synced plugins and skills honour `enabledPlugins` `<name>@synced`, `syncClaudeAiPlugins` and `syncClaudeAiSkills`; stale synced plugin folders without `.in_use` are ignored when markers exist. Plugin roots are de-duplicated by resolved path and shadowed project skills-dir copies are skipped. Plugin skills are namespaced as `<plugin>:<skill>`; disabled skills, unreadable documents, `disable-model-invocation: true`, `skillOverrides` `off` and `user-invocable-only` entries are excluded, marketplace-installed plugin skills ignore `skillOverrides`, and a later source with a duplicate listed name is counted under `excluded.duplicate_name`. Names with control or format characters Claude Code refuses are excluded under `excluded.refused_name` with degraded evidence. Entries honour `skillOverrides` (`name-only` counted as its name), the per-entry cap is `skillListingMaxDescChars` (default 1,536) over `description` plus `when_to_use`, and the character budget is `SLASH_COMMAND_TOOL_CHAR_BUDGET` or `skillListingBudgetFraction` times the token window with the character figure marked as an estimate. Bundled skills are not counted and `sources.bundled` says the real listing is larger; confidence is `partial`. `status` is `over_budget_estimate`, `incomplete` for every under-budget observed total because bundled skills are unseen, or `unknown` when a settings or plugin evidence file could not be read, and `name_only_candidates` are ordered by description size only because Claude Code's invocation-count order is not observable. Without the optional contained `project` query, project `.claude/skills` instances are reported unavailable. An `agent-parse-risk` warning names instances whose frontmatter a stricter agent parser drops (empty block, unquoted `: `, byte-order mark before `---`). With `scope=codex` or `scope=all`, the read-only `codex_config` section and a `codex-config-dead-entry` warning list Codex `[[skills.config]]` path entries that name a folder, a missing file or a non-`SKILL.md` file and so never apply; Quality lists each with the `SKILL.md` path to use. The read-only `codex_listing` section estimates Codex's listing from project config-layer `<project>/.codex/skills` when its config exists, `$CODEX_HOME/skills`, `~/.agents/skills`, `$CODEX_HOME/skills/.system`, enabled plugin skill roots under `$CODEX_HOME/plugins/cache`, and repository `.agents/skills` from the repository root down to the supplied folder, in that order, counting a shared resolved `SKILL.md` once and keeping same names in different folders; `sources` reports each root. It measures tokens against 2% of the context window, or a positive user `skills.max_context_tokens` capped at 10,000 from the bounded `$CODEX_HOME/config.toml` (default `~/.codex/config.toml`). Its `description_listing` block reports names-only as the default since Codex 0.176.0 (version dependent because Doctor does not run Codex or read its installed version) and counts descriptions when `[features] omit_skill_descriptions = false` is observed; `descriptions_listed` mirrors the mode, and an invalid or unreadable feature setting leaves the mode and status unknown. Invalid/unreadable settings give `status: unknown` with null `budget.budget_tokens` and `tokens_to_free`; CLI/profile/managed/project overrides and bundled contents remain unobserved. A `codex-listing-budget` info finding appears only when a known budget is exceeded; skills marked explicit-only in `agents/openai.yaml` are excluded, listed under `explicit_only`, and named by a `codex-explicit-only-skill` info finding (openai/codex#23454), while a `file:` or absolute home-path link target is a `machine-local` broken reference; an `opencode-output-truncation` warning names enabled skills in OpenCode-read scopes whose `SKILL.md` exceeds 2,000 lines or 50 KiB. A `plugin-member-skill` info finding names a skill inside a Claude Code skills-dir plugin folder (`.claude-plugin/plugin.json`), which `sync` would copy without its plugin; with `scope=claude-code` or `scope=all` the read-only `skills_dir_plugins` section lists those `~/.claude/skills` plugin folders. An `opencode-autoinvoke-conflict` warning names a skill whose `disable-model-invocation` and `metadata.opencode/autoinvoke` disagree (OpenCode follows the latter). Quality shows both findings through its generic finding layout. With `scope=all`, the read-only `agents_bridge` section and an `agents-bridge-gap` info finding name enabled `~/.agents/skills` skills that Claude Code cannot see, with the existing `sync` copy as the remedy (other scopes report it unavailable). |
| GET | `/api/doctor?explain=CONSUMER[&project=DIR][&skill=NAME][&listing=0\|1]` | adds the read-only effective-resolution report (issue #12, `effective.explain`) under `explain`; derived at read time, writes nothing, and reports `unknown-consumer`/`missing-project` as explicit results. **The report is confined to the manager's data directory** plus any extra root the operator passed at server construction; a request cannot widen that boundary (SEC-2/SEC-3): every path outside it is replaced by `<redacted>` with `paths_redacted: true`, and a `project` outside it returns resolution `project-outside-managed-roots` **without being walked** (no nested-root search, no instance read). One exception applies to this route: when `project` is an exact entry of `<data>/tracking.json` whose `project_status` is `ok` (or another spelling that resolves to the same tracked folder), that project's real path is added to the allowed roots for that one explain call, with the tracking document read on each request; ancestors, subfolders, untracked folders, the home folder, agent user-settings folders, Sneck's data folder and a missing or damaged tracking document stay refused as before, and links leaving the project stay unread. A local program running as the same user can therefore ask this route about tracked projects. Consumers include `commandcode`, `codex`, `claude-code`, `gemini`, the corrected `opencode`, `cline`, `kiro`, `amp`, `roo`, `zed`, plus `cursor`, `copilot` and `devin` with `undocumented-precedence`; a documented `home`-relative root is redacted exactly like an absolute `path` root. With `skill=NAME` the report also carries `checks` — `[{"id": "winner\|settings\|name\|header\|paths\|description\|listing", "state": "ok\|fail\|warn\|info\|unknown", "word", "text", "fix", "evidence": {"path", "line", "source_url", "place"}\|null}]` — derived from the existing resolution, validator, `key_support.py`, `setting_checks.py` (structured native settings for Claude Code, Gemini CLI, OpenCode, Codex and Command Code) and the hygiene listing sections; evidence paths redact exactly like the rest of the report. `settings` says what the observed settings declare (off, Claude Code `user-invocable-only`, nothing seen, or Unknown with the reason), names the settings level and public file, and applies the honest limits for each agent (Gemini CLI untrusted-folder project settings, OpenCode agent rules, unread Claude Code managed settings, and user settings only when no project is given); agents whose per-skill settings Sneck cannot read have no `settings` check. `listing=0` omits the slower listing-budget check so the page can load it as a second step; `listing=1` or absent includes it, and an invalid value is a clean 400. When the project is outside the managed roots, every check is `unknown` with the reason that the project was not read. The CLI passes no boundary and stays fully transparent |
| GET | `/api/tokens?window=&name=&scope=&text=` | token/context estimate: with `text=` it estimates that text, with `name=` it estimates one skill's document (scope-qualified when `scope=` is a scope id, otherwise the first match across scopes), and with neither it aggregates over `scope` (default `all`). Aggregate responses add `window`, `window_tokens` and `pct_window`; `window` selects the context window (claude, claude-haiku, gpt-5.6, gpt-5, gpt-4o, gemini, gemini-2m) |
| GET | `/api/history?name=&limit=` | Store.history (name optional) |
| GET | `/api/history?name=NAME&scope=SCOPE&snapshots=1` | retained snapshot IDs for a skill |
| POST | `/api/validate` | body `{name}` → `{valid, issues: [{level, key, message}]}`; `{evals: true}` adds the advisory eval report for `evals/evals.json` (read-only), and for a library skill a `latest` block (`{iteration, finished, cases, with_skill_pass_rate, without_skill_pass_rate, without_skill_cases, verdict, changed_since, changed_at}` or `null`) from the newest recorded iteration (`changed_since` is true when a skill file is newer than the result or the file names differ from those saved with it; `changed_at` is `null` for a removal or rename alone); `{runs: [...], iteration?}` scores and records results inside the store's `evals/` workspace |
| POST | `/api/rebuild` | Store.db_rebuild |
| POST | `/api/resync` | Store.resync |
| GET | `/api/scopes` | `list_scopes()`: id/label/path/physical_root/kind/writable/availability/recursive/supported/consumer/exists/count/tokens |
| POST | `/api/sync` | body `{name, from_scope, to_scopes[], force}` → `{synced[], skipped[]}` and optional scope-to-path maps `replaced_to_trash` and `retained_backup` |
| POST | `/api/sync` | Editor variant adds `edit` with PATCH fields, `expected: {path, content_hash}` for the source, and `destinations` mapping each selected scope to its observed root. Publishes into empty destinations only. Returns `synced`, `skipped` and `installed` receipts by scope, with `path` and `tree_hash` |
| DELETE | `/api/skills/<name>?scope=` | Editor Undo sends `{expected: {path, tree_hash}}` to move a matching installed tree to Trash. Returns its `trash_path`. A library index error after the move returns a warning with that path |
| GET | `/api/catalog` | manager-owned tags and saved profiles from the filesystem sidecar |
| POST | `/api/catalog/tags` | body `{names[], operation: add\|remove\|replace, tags[]}` → normalized catalog |
| POST | `/api/catalog/profiles` | body `{name, description?, skills[], targets[], native?: {off[]}}` → normalized catalog. The off list is metadata for CLI previews. Browser profile application still uses the enable-only batch plan |
| GET | `/api/catalog/profiles/<name>/preview` | read-only profile membership states: observed, disabled, divergent, or missing, with observed `{name, scope, path}` instances |
| DELETE | `/api/catalog/profiles/<name>` | removes only the saved profile metadata |
| POST | `/api/batch/preview` | body `{operation, targets[], options?}` → backend re-resolves exact physical targets and returns target count, plan hash, before-state evidence, and recovery/partial-failure policy |
| POST | `/api/batch/execute` | body `{operation, targets[], options?, plan_id}` → per-target results; stale or widened plans are rejected. The plan id binds each target's `content_hash` and `disabled` state and, for `sync`, the observed destination copies, so a document rewritten, toggled or overwritten after the preview is a clean `stale` 400 (2026-11-07) |
| GET | `/api/workspaces?project=DIR` | read-only adapter catalog, configured `managed_roots` choices and contained project-root observation using the same agent project-root conventions as `/api/scopes`; outside paths are redacted |
| GET | `/api/tracking` | agent tracking (web only): saved `<data>/tracking.json` or defaults plus a live report — `file` (`ok`/`default`/`broken` + reason, broken copies), `settings`, `revision`, `tracked`, per agent (name, known/custom, tracked, found, folder status, skill count, skills only here: count + first 50 names, folders read, also reads), `shared` (Shared folder shown + read by), per project folder (status, skill folders found, count), `showing`, `tool_groups`, `newly_found`, `summary`. Never writes |
| PUT | `/api/tracking` | replace the whole tracking document; body carries the `revision` it read, stale → 409 `conflict` ("These settings changed in another window."). Every rule is re-checked (custom agent: 1–40 character name unique in any case, an existing readable folder inside home that is no other agent's; project folders inside home or the start-up folder; at least one tracked agent; known ids only). A broken file is copied aside as `<data>/tracking.broken-<stamp>.json` first. Undo = PUT the previous document. Written atomically, mode 0600. Returns the GET payload |
| POST | `/api/tracking/check-folder` | body `{path, purpose: agent\|project, ignore_id?}` → `{ok, display, problems[{code, message}], preview}`; read-only: checks inside home (links resolving outside count as outside), exists, a folder, readable, already tracked by X / already listed, and counts skill folders without opening any file |
| GET | `/api/project-skills[?project=P]` | project skill sets: without `project`, only `projects` rows (`path`, `name`, `showing`, `status`, `reason`); with a listed project path, `writable`, `write_reason`, tracked `agents` (mode, found, selected, file, shared_file, status, reason, `visible`, `off`, `off_elsewhere`, notes), `skills` (name, description, finding agents, `on`, sources), `not_controllable` (one row per skill and reason, naming only the agents it applies to), and `last_change` (newest change group with per-agent state, `complete`, `can_undo`). Unlisted projects are `400 project_not_listed`. Read-only |
| POST | `/api/project-skills/preview` | body `{project, keep[], agents[]}` → `{project, keep, plan_id, changes, agents[{id, name, mode, status, reason, file, creates_file, creates_folder, turn_off, turn_on, stay_on, still_off, diff, diff_note, command, snippet, saving, notes}], missing}`; computes native plans without writing; `manual`/`launch` agents return `snippet`/`command`; unsupported or unsafe settings are `blocked` with a plain recipe |
| POST | `/api/project-skills/apply` | body `{project, keep[], agents[], plan_id}` → `{status: applied\|no-change, change_id, agents[{id, name, state}]}`. Recomputes under the native lock; any difference is `409 stale_plan` and writes nothing. A half-way failure restores written agents first and answers `409 apply_failed` with `change_id` only if something remains changed. Only project settings files listed in tracking are touched |
| POST | `/api/project-skills/undo` | body `{project, change_id}` → `{status: undone\|partly-undone\|nothing-to-undo, agents[{id, name, state, reason}]}`; restores applied group records, leaves `changed-since` files alone and is harmless when repeated |
| GET | `/api/problem-skill` (`?view=notice` for counts only; `?project=&agent=` for the start check `{start: {count, limit, over_limit, message, uncontrolled}}`) | the open "Find the problem skill" search: `{session: null \| {id, project, agent{id, name}, step, phase, result, off[], suspects, total, questions_left_at_most, culprit, started_at, pending, interrupted, interrupted_reason, hint}}`. `step` is the number of recorded answers. `project` is the home-redacted listed path. `interrupted` is worked out from the files on every read: someone else changed the settings, or the project can no longer be reached. A damaged session file answers `{session: null, damaged}` with how to discard it. Read-only |
| POST | `/api/problem-skill` | body `{action, ...}` under one mutation lock: `start {project, agent}` (a tracked, writable project; only agents Sneck writes for: Claude Code, Gemini CLI, OpenCode; Codex and Command Code answer `400 agent_unsupported` "Sneck can’t do this for Codex yet."), `answer {session_id, step, answer: gone\|still\|unsure}`, `back {session_id, step}`, `resume {session_id, step}` (finishes a step a crash left `pending`), `finish {session_id, keep_off?}` and `discard {session_id?}` (only for a damaged file or a project that can no longer be reached; changes no settings). A `step` or id that does not match is `409 step_mismatch` or `409 session_mismatch` with the current `session`, and writes nothing. `keep_off: true` is valid only on a found skill whose change is still intact and leaves that ordinary Project skills change in place (`status: kept`); otherwise finish undoes the open change, checks that it is closed and only then deletes the session (`status: restored`), or, when someone else changed the settings, writes nothing, deletes the session and names what may still be off (`status: left-as-is`). Every step is one preview and one apply of `/api/project-skills`, after the previous change was undone; a step whose preview is not `will-change`, or that needs a skill that is gone, fails with `409 step_blocked` or `409 skill_missing` before anything is written |
| GET | `/api/rules-to-skills` | the instruction files Sneck already reads for the contradiction check, each with its sections and a plain answer per section. Without `project` it lists your own (user-level) files; `?project=PATH` lists one project's own files and takes only a folder in the Project skills list (same check as `/api/project-skills`: not listed answers `project_not_listed`, a missing or unreadable folder `project_unavailable`). A file is `{label, layer, state, message, bytes, lines, tokens, token_method, hash, imports, sections[]}`; `state` is `ok`, `empty`, `too-large` (over 256 KiB), `not-text`, `unreadable`, `outside-project` (a link that leaves the project), `too-many-sections` (over 150) or `too-many-in-total` (over 400 listed). A section has `index, heading, level, kind, start, end, lines, tokens, answer (keep\|skill\|decide), answer_label, reason, evidence[{line, text}], name, pointer`, never its text. With `file` (a listed label), `section` (1 to 150) and `hash` (the file's listed SHA-256) together it returns that one section's `text`, a `draft {name, description, body}` and an `after {sentence, pointer, start, end}`; a file that changed answers 409 `file_changed`, an unlisted label 404 `file_not_listed`, a section over 64 KiB `section_too_large`. Unknown or repeated parameters are 400. Paths are home-shortened; nothing is written. |
| GET | `/api/pause` | `{paused: [{project, name, change_id, since, agents[{id, name, state: applied\|changed-since\|not-applied, off: number\|null}], can_resume, reason}]}` for every listed project whose newest pause change group still has a row applied. Read from the change records and the settings files as they are now, never from a flag, so a pause undone by hand or through Project skills is simply not listed. `off` is the number of skills the project turns off for that agent, or `null` (Unknown) when Sneck can’t read it. `can_resume` is false, with a `reason`, when a settings file changed after Sneck wrote it. A group whose every row changed since is not listed. Read-only; `Cache-Control: no-store` |
| POST | `/api/pause/preview` | body `{project, agents[]}` → the ordinary Project skills preview with nothing kept, restricted to the agents Sneck writes for (Claude Code, Gemini CLI, OpenCode), plus `pause: {ready, code, message, count, agents[{id, name}], not_paused[{id, name, reason}]}`. `message` is "Turns off N skills in PROJECT for AGENTS until you resume. Plugin skills are not affected." when `ready`, otherwise the plain reason for `code`: `no_agent`, `search_open`, `already_paused`, `change_open`, `nothing_on` or `cannot_pause`. `count` is the number of distinct skills. Chosen agents that need a manual step are named under `not_paused`. Writes nothing |
| POST | `/api/pause/apply` | body `{project, agents[], plan_id}` → `{status: paused, change_id, agents[{id, name, state}], message}`. One ordinary change group through `project_plans.apply_project_skills`, its record tagged `group.kind: "pause"`. Under the problem-skill session lock and the settings lock it refuses with `409` and writes nothing when a problem-skill search file exists (`search_open`), the project is already paused (`already_paused`), another change is open (`change_open`), nothing is on (`nothing_on`), no chosen agent can be written (`no_agent`) or the plan is stale (`stale_plan`) |
| POST | `/api/pause/resume` | body `{project, change_id}` → `{status: resumed, agents[{id, name}], message}`. The ordinary undo of that pause group. `409 not_paused` for a group that is not a live pause, `409 changed_since` (writes nothing, names the agents) when a settings file changed after Sneck wrote it, `409 resume_unconfirmed` when the files are not byte for byte what they were afterwards |
| POST | `/api/install` | Legacy body `{source, runner?, scope?, agents[], skills[], copy?, list_only?, run?}` builds/runs `skills add`; `{preview: true, trust_confirmed?, registry_hash?, description?}` returns the offline bridge plan with no request/execution. Registry body uses one of `{browse: true, page?, per_page?, view?, allow_stale?}`, `{search: QUERY, limit?, owner?, allow_stale?}`, `{curated: true, allow_stale?}`, `{fetch: true, source: ID, registry_hash?, allow_stale?, external_scan?}` for a read-only review, or `{fetch: true, review_id: ID, trust_confirmed: true}` for a no-network commit. Browse/search/curated return bounded catalog data. Fetch is global-store-only, writes a private expiring review artifact after full validation/risk evidence, and only the separate reviewed commit writes credential-free `.sneck-provenance.json` and calls `Store.add`. Cache state is returned under `_registry`; stale fallback is opt-in. |

When forced Sync replaces a copy whose supporting files differ, the previous
folder enters that scope's trash and the result includes its path in
`replaced_to_trash`. If the move fails, `retained_backup` names the preserved
folder. Resync preserves both retained backups and trashed folders.
New agent-scope trash entries record their original relative location.
Restore refuses unsafe or missing destination parents so nested skills
return to the folder they came from. Needs attention shows the affected
scopes and paths before Sync. Its Undo restores the skill document and its
on/off state. For the full earlier folder, move the current copy to trash
first and restore the exact earlier entry from Trash & backups.
The skill reader and Needs attention describe the difference between text
Undo and folder restore before Sync. The Agent trash card identifies copies
saved by Sync alongside explicitly removed folders. Same-name copies in a
scope are numbered in newest-first order. Each Restore button names the
skill, target scope and copy number when needed.

### Trash

| Method | Path | Notes |
|---|---|---|
| GET | `/api/trash` | Global Store trash by default; `?scope=<agent>` lists that agent's bounded trash |
| POST | `/api/trash/<name>` | Restore the newest copy in the requested scope, or pass the listed `trash_path` in JSON to select an entry. Both UIs pass the scope and selected path. Use `?scope=global` when restoring a global skill named `purge`. Use `?snapshot=ID&scope=SCOPE` to roll back a snapshot. |
| POST | `/api/trash/purge` | Purge global trash. Only a bare request purges: any `scope` or `snapshot` parameter, or any JSON body (such as `trash_path`), makes it a restore of a skill named `purge`. |

Treat `trash_path` as an opaque value from the current listing or removal
response. A later removal in the same second gets a fresh path, so a Restore
button for the earlier copy fails after that copy has been restored.
If the global index or history write fails, the server attempts to move the
selected tree back to its original trash path. If rollback fails, the server
keeps the restored tree and asks the user to check the library and trash.

### AI assist (bring your own key)

**[SPEC]** Off until a provider and model are saved. See @docs/39-ai-features-research-and-catalogue-2026-11-09.md for rules and decisions. The key is never returned by any route; the loopback binding is the only boundary, so any local process can spend it up to the configured token caps.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/ai/settings` | provider, model, endpoint, `key_source` (`env:NAME`, `settings` or `none`), a four-character `key_hint`, caps, today's usage and the provider list. Never the key |
| POST | `/api/ai/settings` | `{provider, model, base_url?, api_key?, clear_key?, max_run_tokens?, max_day_tokens?}`; `provider: null` turns AI off and deletes the stored key. Changing the provider or the endpoint forgets the stored key. Plain `http` only to loopback |
| POST | `/api/ai/test-connection` | one tiny JSON call; `{ok, run}` |
| POST | `/api/ai/trigger-test` | `{scope, prompts[] \| generate_for[] \| saved: true, per_skill?, near_misses?, repeats?, seed?, estimate?}`. `estimate: true` sends nothing and returns `egress` plus a token estimate. Seed controls listing order; results include fingerprints and a listing snapshot |
| POST | `/api/ai/improve-description` | `{scope, name, candidates?, repeats?, prompts?, estimate?}`; read-only proposals with held-out verification. Each candidate carries `gap` (score on the prompts the rewriter saw minus held-out score) and `overfit` (gap of 0.2 or more, shown only when each split has at least four prompts with answers); with more than one candidate, `selection_note` explains why a separate test set is useful. A recommendation requires usable held-out scores for both the baseline and the candidate. Applying one uses `PATCH /api/skills/<name>` |
| POST | `/api/ai/overlap-judge` | `{scope, max_pairs?, pairs?: [[name, name]], estimate?}`. Candidate pairs come from the near-duplicate heuristic, a description-word prefilter and explicit pairs; each is judged in both orders (order-dependent verdicts are `uncertain`) and quoted conflicts not found verbatim in the files are dropped and counted |
| POST | `/api/ai/fit-budget` | `{scope, budget_chars?, max_skills?, estimate?}`. Claude Code's budget is measured from its settings when `budget_chars` is omitted. Other agents need it. Within budget returns `within-budget` without a model call. Proposals carry `recall_before`/`recall_after` and `safe` (still wins as often). A uniquely identified, writable copy has `expected` with its observed `path` and `content_hash`. The result only previews the change. The UI requires that evidence to save, and the skill edit rejects a changed copy |
| POST | `/api/ai/review-briefing` | `{kind: "update" \| "registry", review_id, estimate?}`. Briefs a pending source-update or registry review: summary (unchecked, labelled), claims, capabilities and description mismatches that each quote the file they name (unquoted ones are dropped and counted), and a demote-only opinion per risk finding that never changes its severity. The review, candidate and target are not modified |
| GET | `/api/ai/prompt-sets/<scope>` | the scope's saved regression prompts (`<data>/ai/prompt-sets/<scope>.json`) |
| POST | `/api/ai/prompt-sets` | `{scope, prompts: [{text, expected}], replace?, expected_prompts?}`; merges without duplicates, at most 20 per skill and 500 per scope. Replacement accepts all 500; `expected_prompts` compares the previous list under the mutation lock and returns 409 on conflict. The trigger page displays saved prompts and removes individual entries with this precondition. `POST /api/ai/trigger-test` with `saved: true` re-runs them and adds `compared_with` plus per-skill `changes` (`regressed`) against the previous complete saved-prompt run for that scope |
| POST | `/api/ai/evals` | `{name, max_cases?, trials?, estimate?}` for a library (global) skill with `evals/evals.json`: each case runs with the skill as system prompt and without it, outputs are graded only by the case's own assertions through `evals.record_runs`, and a new `iteration-N` is written in `<data>/evals/<name>-workspace/`. `verdict` is `helps`, `no-gain`, `hurts`, `not-needed` (passes without the skill) or `ungraded` and describes the first repeat only. `trials` (1–5, default 1; defaults to 3) repeats every case in a random call order and records each repeat as its own iteration (`iterations`). `statistics` reports the paired lift over all repeats with a 95% bootstrap interval over the supplied requests and a `verdict` of `helps`, `hurts`, `inconclusive` (interval includes zero, fewer than three graded requests, or fewer than four graded paired observations) or `ungraded`, plus token regressions and non-discriminating assertions. The interval resamples cases only, and `min_detectable` is the smallest lift the run could detect with 80% power (per-case spread with a 0.5 floor) |
| POST | `/api/ai/ask` | `{question, scope?, estimate?, reviewed?, plan?}` (`scope` defaults to `all`). The interface uses `reviewed: true` and displays the names on the shortlist before confirmation. Sends the question with names, holding scopes and the first 300 description characters of at most 300 skills (word-overlap prefiltered). `matches` contains only known skills; invented names are dropped and counted in `dropped_unknown`. The interface opens a specific reported copy |
| POST | `/api/ai/explain-findings` | `{scope, name, local_only?, estimate?, reviewed?, plan?}`. Runs `risk_scan` over one installed skill and its bounded file listing. `local_only: true` returns findings without a model or saved run. An optional second opinion leaves findings unchanged. A false-positive opinion requires a matching file quote or becomes `unclear` (`uncited_demoted`). Opinions about unknown or repeated indexes are dropped (`dropped_opinions`). An empty scan returns `clean: true` |
| POST | `/api/ai/porting-notes` | `{scope, name, target, local_only?, estimate?, reviewed?, plan?}`. The target is one of the `consumers` in `GET /api/ai/settings`. The route reports keys the target does not document (`key_support`) and agent-specific references in the body. `local_only: true` returns these facts without a model. An empty report returns `portable: true`. Model notes must cite a listed fact |
| POST | `/api/ai/draft-skill` | `{scope, brief, name?, estimate?, verify?, context?, plan?}`. The default keeps the existing routing verification and returns coverage and baseline-confirmed stolen prompts. With `verify: false`, New skill uses one call for an editable draft, optional source excerpts, unresolved assumptions and positive and negative trigger cases. The user chooses whether to save proposed trigger cases. Empty scopes are supported. Estimate mode sends nothing and drafting writes no skill |
| POST | `/api/ai/edit-skill` | `{name, scope, target_path, document_hash, body, selection?, instruction, example?, estimate?, tree_hash?, plan?}`. Selection offsets count Unicode code points after newline normalization and are bound to the preview plan. The target is one exact writable copy. Preflight returns its tree hash and the plan. Generation prepares an ordinary source-update review for a body-only change, preserving installed provenance on reviewed commit. The edit uses the same POSIX descriptor checks as Shorten a skill. The response lists line `hunks` (`id`, `line`, `removed`, `added`) and the review carries AI `provenance` |
| POST | `/api/ai/edit-select` | `{review_id, body, accepted: [hunk id]}`. Keeps only the accepted hunks of a pending AI edit review: `body` is the editor text the proposal came from, ids must match the current proposal, and at least one hunk must be kept and one left out. Stages a new review from the selection with no model call, records `accepted_hunks`/`total_hunks` in its provenance, and cancels the old review only after the new one is pending; if that cancel fails (for example a concurrent selection already replaced it) the new review is cancelled and the call answers 409. A changed skill tree or an unreviewable selection answers 409 and leaves the old review pending. A changed region above 90,000 line comparisons is reported as one hunk |
| POST | `/api/ai/ablate` | `{name, section?, trials?, max_cases?, placebo?, estimate?, plan?}` (docs/60 G1) for a turned-on library skill with `evals/evals.json`. Every response lists `sections` (index, heading, level, line, chars, tokens); `section` omitted tests the whole skill. Runs each case with the whole skill (`full`) and without it or the section (`ablated`), `trials` (1–5, default 1; defaults to 3) times in a random order. The plan binds the name, tree hash, section offsets, case prompts and trials. `statistics` is `trial_stats` of full against ablated; `decision` is `untested` (every answer passes, or every answer fails, in both variants), `keep` (whole interval above zero), `remove` (interval upper end at most `margin` 0.10, ties go to removal), `uncertain` or `not-enough-evidence`; a `partial` run (missing, cut-off or ungraded answers) is never `remove`, and `coverage_warning` appears when no check's pass rate differed between the variants. Leaving the page cancels a staged review that was not opened. A section `remove` stages a pending local-edit review (`proposal.kind` `remove-section`, with `review`, `current`, `proposed`, `hunks`, provenance feature `ablate`) shown in the AI edit dialog; if the skill changed meanwhile, `proposal_error` explains and nothing is staged. A whole-skill `remove` returns `proposal.kind` `retire` with the demotion `ladder` and writes nothing. `placebo: true` (bound to the plan) adds a `placebo` variant with the removed text replaced by same-length neutral filler and `placebo_statistics` (full against placebo); `variants` lists the variants run. `previous` points to the newest saved ablation of the same target (`run_id`, `decision`, `model`, `same_model`, `same_revision`). For a section, the prior run must match the section and the skill revision. Saved evidence keeps pass counts only |
| POST | `/api/ai/conflicts` | `{scope?, project?, judge?, max_pairs?, votes?, estimate?, plan?}` (docs/60 G2). Without `judge` no model is used: heuristic `candidates` (`choice` or `polarity`, each with `a`/`b` sides holding source, layer, line and the verbatim `quote`, `detail`, `precedence: "unknown"`), the `sources` read, `unreadable` files, `inputs_limited` (inputs dropped by size bounds), `density` (directive lines per instruction file, `with_reason` lines that state a reason, `conditional` and `prohibitive` wording counts, `dense` above `dense_threshold` 150) and, with `project`, deterministic `stale_references` (paths, package scripts, make targets and Python files named in the project's instruction files that do not exist; only spans resolving inside the project are checked). Lines over 400 characters are skipped, linked skill documents are not read, and line numbers match the file. Instruction files: user `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, and the project's `CLAUDE.md`, `CLAUDE.local.md`, `.claude/CLAUDE.md`, `AGENTS.md`, `GEMINI.md`; `project` must be inside the server's allowed folders and links leaving it are not read. Every pair involves an instruction file. With `judge`, the top `max_pairs` (1–40, default 20) pairs' two quoted lines go to the model in both orders (`votes` 2, default) or in both orders plus a repeat (`votes` 3), bound to the plan; a verdict that is not unanimous becomes `unclear`; `judge` verdicts (`conflict`, `compatible`, `unclear`) are attached by candidate id, `conflicts` lists the judged conflicts, and quotes never come from the model. These files' lines are returned to any local process that can reach the port; the loopback binding is the only boundary |
| POST | `/api/ai/compare-edit` | `{review_id, cases: [{prompt, contains?, not_contains?}], without_skill?, comparison_model?, trials?, estimate?, plan?}`. `trials` (1–5, default 1; defaults to 3) repeats every call in a random order and is bound to the plan. Each variant shows the first output plus per-trial results, and `statistics` (`alternate_statistics` for the second model) compares proposed with current, and with no skill when included, as in `/api/ai/evals`. Compare actual current and staged instructions in paired model outputs, with up to six user-confirmed cases and an optional second model on the same endpoint. If the second model fails, the first model's results are kept, `alternate_error` explains the failure and `status` is `partial`. Exact tree hashes and valid pending review are checked. The browser receives outputs, and saved and downloadable evidence retains grades and revision hashes without prompts or output text |
| POST | `/api/ai/copy-diff` | `{before, after, estimate?, plan?}`. Uses bounded excerpts from a copy comparison. Returns advisory statements with quotes checked against the supplied side. The endpoint reads no skill path and writes no review |
| POST | `/api/ai/concise` | `{scope, name, target_path?, estimate?, plan?}`; previews or proposes a shorter SKILL.md plus new reference files. The estimate sends nothing and returns the destination, exact system and user text under `request_preview`, output allowance and a `plan` for this physical copy and tree revision. Generation requires that plan and returns 409 before sending if the inputs or model destination changed. The proposal includes computed token counts and an ordinary source-update review. A source change during generation invalidates the proposal. Applying uses the existing reviewed commit and snapshot |
| POST | `/api/ai/suggest-profile` | `{project, scope, estimate?}`; uses server-owned diagnostics roots and `adapters.project_observation`, refusing outside projects with a redacted error before project enumeration/provider calls. Sends bounded extension counts, known manifest names, top-level directory names and path-redacted skill metadata; no project file contents or project path. Returns signals/truncation, a named profile of real skills (including disabled copies) and dropped-name count. Estimate sends nothing; generation saves no catalog metadata. The interface requires confirmation before the existing profile POST, including an explicit same-name overwrite warning |
| GET | `/api/ai/runs` | newest 20 saved runs (files under `<data>/ai/runs/`); `status: disconnected` identifies partial runs. Shown on AI pages in Past runs |
| GET | `/api/ai/runs/<run_id>` | one saved run, rendered as text in Past runs; no model output is interpreted as HTML |

AI errors use the standard error shape with codes `ai-not-configured` (409), `ai-budget` (409), `ai-conflict` (409), `ai-input` (400, or 403 for project confinement), `ai-settings` (400), `ai-provider` / `ai-bad-output` / `ai-refused` (502) and `ai-not-found` (404).

AI eval and ablate calls answer `ai-input` before sending when selected
cases require a tool trace. Use the existing offline `validate --evals-run`
import for those cases. See @docs/03-cli-surface.md.

Connection shows whether the saved settings are configured. A separate
result reports an explicit test. Save changes to the service, model,
endpoint or credential before testing. A new test clears the previous result.

Authoring, comparison and the reviewed library question use a no-send
preview that identifies the destination and binds the model and request inputs
to the next call (for Ask your library, only when the client sends `reviewed: true`). After a relevant change, preview the request again. The
localhost binding is the only security boundary for these unauthenticated routes.

**Why didn’t it run?** on a selected skill uses the confined Doctor discovery
report and the existing trigger simulation for that scope. Confirmed cases can
be saved to the scope’s prompt set or used as the example in Edit with AI. The
optional OpenCode 2.3.2 JSONL import reads bounded files in the browser and
reports completed tool events by skill name. Output comparisons measure behavior
with supplied instructions. Native invocation and supporting file coverage are
separate evidence.

The approved A14 CLI also uses the existing trigger engine; it adds no HTTP
route or UI control. Its stricter CI baseline gate, no-send default and JSON
contract are documented in @docs/42-ai-cli-ci-2026-11-09.md. Saved AI artifacts
are bounded to 16 MiB (including full Unicode listings) and refuse linked
files/private AI subdirectories.

The developer fidelity harness consumes the existing saved prompt-set and run
files. A maintainer must attend and explicitly enable its agent execution;
the web trigger reports remain model estimates. See
@docs/39-ai-features-research-and-catalogue-2026-11-09.md and
@tools/ai_fidelity/README.md for its comparison limits and invocation contract.

### Templates

| Method | Path | Notes |
|---|---|---|
| GET | `/api/templates` | `{templates: [names]}` |
| GET | `/api/templates/<name>` | `{name, body}` for a canonical stored template; read-only, UTF-8, confined to the manager data root, regular files only. Missing is 404; unsafe names, linked templates, unreadable or corrupt text are clean errors. |
| POST | `/api/templates` | body `{name, body?}` → created path (201) |

### Import / export

| Method | Path | Notes |
|---|---|---|
| GET | `/api/export[?full=1]` | downloads slim or full gzip archive (attachment; global scope only) |
| PUT | `/api/import?filename=&force=&full=` | raw TAR or ZIP bytes → `Store.import_`. `full=1` restores trash, templates and catalog metadata. |
| PUT | `/api/import?filename=&force=&full=&preview=1` | Validates raw TAR or ZIP bytes and returns `plan_id` and the planned additions, replacements and skips. The preview leaves managed skill data unchanged. |
| PUT | `/api/import?filename=&force=&full=&plan_id=` | Applies a reviewed archive after rechecking the archive bytes, options and destination state under the write locks. A stale plan is refused. Each reviewed addition requires an empty destination at publication. |
| PUT | `/api/import` (multipart/form-data) | webkitdirectory folder upload → Store.add per SKILL.md |

If the backup source changes during export, the server returns `409` with
`backup_source_changed` and no attachment. Trash & backups shows when the
backup is being prepared and disables the download controls during export.
The retry message stays beside the download action until the next attempt.
For `PUT /api/import?full=1`, an invalid or mismatched recorded skill checksum
returns `400` before any skill, trash entry, template or catalog file is
restored.

Archive uploads and downloads use the Store resource limits in
@docs/04-store-api.md. Downloads pass the TAR member and byte checks before
the server sends an attachment.

The interface keeps the import result visible with counts for restored
trash and templates, catalog restoration, and the server's reasons for
skipping entries. Failed requests stay visible beside the archive controls.

A multipart upload stages every part into a private temporary tree before any
skill is added, and it reports a name conflict as a plain `400` instead of
failing mid-request (SEC-6): one upload that contains both `a` (a file) and
`a/b/SKILL.md` (needing directory `a`) answers `{"error": "a file and a
directory share the name 'a'"}` in either part order, and a filename containing
a NUL byte answers an explicit message rather than the interpreter's own
`embedded null byte` text.

**[SPEC] An unsafe part rejects the whole upload** (docs/24 §D3-5). Every part's
path is planned *before* anything is written, so an absolute path, a `..`
segment, or a backslash separator answers `400` naming the part the client sent
(`{"error": "uploaded file '../evil/SKILL.md' is unsafe: parent-directory
segment"}`), installs nothing, and leaves no staging tree. This was not
cosmetic: the part used to be skipped with `continue` and the response was still
`200`, so a folder containing one safe and one unsafe path answered
`{"imported": ["good"], "skipped": []}` — a payload that actively claims nothing
was skipped — and an upload of *only* unsafe paths answered `200 {"imported":
[], "skipped": []}` while installing nothing at all. `PUT /api/import`
multipart and the review-first source-update upload now share one predicate
(`web_upload._unsafe_part_reason`); they had drifted into disagreeing about the
same input. A part with **no** filename is still ignored: it is a form field,
not a file, so there is no path to judge.

### Local client integration contract (non-browser clients — issue #8)

The REST API is the product surface for local integrations (an editor/VS Code
extension, a script, another tool). Everything such a client needs already
exists — reads, CRUD, toggle, trash/snapshots, search, scopes, sync, install,
validate, doctor, stats, tokens, templates, export/import — so an extension is a
separate repository with **no backend change here** (`tests/test_web_client_contracts.py`
pins the contract). What a client must know:

- **Address it at `127.0.0.1` or `localhost`.** The server binds loopback only and rejects a
  non-loopback bind host. Its `Host` allowlist holds the bound literal (e.g.
  `127.0.0.1:<port>`) plus the `localhost:<port>` alias (issue #14 F-2, resolved
  2026-11-19); any other host, subdomain or port gets **403 on every request,
  `GET` included**.
- **Call from the extension host (Node), not a webview origin.** No CORS headers
  are served on purpose: the server has no authentication, so a cross-origin
  browser request must stay rejectable. Requests carrying `Origin`/`Referer`
  outside the loopback origin set, or `Sec-Fetch-Site: cross-site`, get 403 on
  **every** method; header-absent local clients are allowed by design, which is
  exactly the extension-host path.
- **Errors are JSON and machine-readable** (`{"error": "..."}` with 400/403/404/409/415),
  and mutations require `Content-Type: application/json`.
- **There is no health endpoint** (adding one would be a new surface). A client
  confirms it reached this tool by reading `/api/stats` (counts, sizes,
  categories) at the loopback URL it started or discovered.
- **Reads are validated too.** `GET` and `HEAD` run the same
  Host/Fetch-Metadata/Origin/Referer policy as the mutations, so a DNS-rebound
  page whose origin *is* the rebound host can no longer read `/api/skills` or
  download `/api/export` (SEC-1; this closed the F-1 half of issue #14, and
  `tests/test_web_client_contracts.py` now pins the closed behaviour).
- **`OPTIONS` and `TRACE` are refused** with a JSON `405` plus `Allow` and the
  security headers — do not use them as a reachability probe; use `HEAD` (which
  mirrors `GET`, headers only) or `/api/stats`.

## The interface (`/`)

**[SPEC]** `/` serves the interface with a `200`. Retired entry points
(`/index.html`, `/v2`, `/v2/`, `/v2/index.html`, `/classic`, `/classic/`,
`/classic/index.html`) answer a `307` to `/`, keeping the query string;
browsers carry the `#fragment` route across it. `307`, because Python 3.10's
`urllib` follows `307` but not `308` (a `308` broke CI `unit (py3.10)` on
`61355a2`). Locations are fixed strings, never built from the request path.
The server binds to loopback by default; the localhost binding is the only
security boundary for this unauthenticated service. Never forward, tunnel or
publish its port.

The Paper design system is specified in `DESIGN.md`. The desktop header and
phone tab bar link to four places:

- **Skills** presents a table of skills and observed copies by agent. Search,
  filters and the project picker narrow the table. Selecting a cell opens its
  details and actions in a side panel or phone sheet. Skill pages read and
  edit exact copies, and New skill previews the file before creating it.
- **Needs attention** collects differences and unreadable copies for review.
  A comparison identifies the copies and any proposed change before a repair.
- **Trash & backups** contains trash, restore, archive and history workflows.
- **Advanced** provides the searchable tool directory and access to Settings.

**[SPEC] Hash routes.** `#/skills`, `#/attention`, `#/trash` and `#/advanced`
open the four places. Skill pages use `#/skills/<name>`, with `edit` and `why`
subroutes; `#/new`, `#/settings`, `#/settings/tracking` and
`#/advanced/<tool>` open their respective screens. Legacy empty, Home and Sync
map hashes redirect to Skills; Inbox, Recovery and Tools redirect to Needs
attention, Trash & backups and Advanced. `#/tools/settings` and
`#/advanced/settings` redirect to `#/settings`. Old skill and tool links redirect to
their current paths. Retired `view` parameters are removed while other Skills
filters such as `q` are retained. Redirects replace the history entry. Unknown
paths and missing skills display a Not found page that can link to a close
skill name. See @docs/redesign-build/04-frontend-architecture.md.

**[SPEC] Search and command palette.** The header search, `/` and Ctrl/Cmd+K
open the same palette. Typing filters skills, actions and pages in place. Skill
name prefixes come first, followed by other matches in names and descriptions.
Category and agent matches remain in the results and in the **Show all** count.
A result can open a skill, navigate to a page, run an action or show matching
skills in the table. Tools in switched-off groups are omitted. Arrow keys move
the highlight while focus stays in the field. Enter opens the selected result
and Escape closes search.

**[SPEC] Document comparison and exact-copy recovery.** Needs attention lets
the user choose an exact target to inspect while listing every copy Sync will
overwrite. Changing the inspected target has no effect on the write set. The
comparison labels scopes and folder paths, shows Markdown source with line
numbers and addition and removal markers, and bounds the preview. It reports
failed reads and documents that exceed the preview budget. The preview covers
the skill document text, not supporting files. The skill reader shows its
selected path and reports when an explicitly selected copy disappears. Its
replacement review uses the exact reading and comparison copies when the
square can address both. Other pairs remain available to read and compare,
with a link to Needs attention for supported replacement reviews. On Skill
copies, selecting two copies of one skill offers **Compare**, the same view with
its AI explanation; changing the selection closes it, and writing still goes
through the page's reviewed actions.

In Trash & backups, **Review restore** shows the selected agent trash entry's scope,
saved time, copy number where needed, and the saved folder path before sending
a restore request. That path addresses the existing move operation. The review
explains that restore brings the folder back and requires a vacant original
location. A conflict keeps the exact entry visible for retry or cancellation.
An unreadable agent trash listing identifies the affected agent and offers a
retry while successful listings stay available.

**[SPEC] Advanced directory (S9).** Advanced groups tools under Add skills, Check my
setup and Settings. The AI tools have no group there: each sits next to what it
helps (see the AI side panel). While AI assist is tracked, a full-width "Looking
for the AI tools?" map under the groups names where each one lives (`aiHomes` in
`model.js`), with links to the pages that open it; the search filters it too. The
AI service settings (provider, model, key, caps, what leaves this computer, past
runs) are a section of Settings (`<ai-center page="ai-settings" :section="true">`).
The old `#/advanced/ai-*` routes and the command palette still open the full tool
pages. The directory filters by names, descriptions, groups and command labels. It
retains the search when returning from a tool in the same visit.

**[SPEC] Tool shell (S10).** Tool pages share a navigation and content layout
in `tool-center.js`. The All tools link leads back to the directory. Above
860px, the sidebar also shows grouped tool links. Switchable tools wait for
the tracking settings, even if the Skills inventory failed to load. Doctor
runs the existing `GET /api/doctor?scope=all&hygiene=1` check on request and
shows the reported evidence and any incomplete reads.
Page and section titles use IBM Plex Sans. Settings-like forms are label-left /
control-right rows; Profiles and Templates are list + detail panes; Quality is a
severity filter that doubles as the count summary over one findings list, with
Doctor, validation and context use as three diagnostic cards; Update from folder
is a numbered three-step flow. Status is always a worded pill, API slugs pass
through a humanizer (`outside-managed-roots` -> "Outside managed roots"), dates
use the regional-format preference, and raw JSON lives only behind a disclosure.
Styles are in `webui/tools.css` and use only declared tokens.

**[SPEC] Project skills (2026-12-21).** `#/advanced/project-skills`
(`screen-project-skills.js`, loaded lazily with the page shell) chooses the
skills a project keeps. It lists every tracked project folder, keeping an
unusable one listed with its reason, the tracked agents with their change mode
or blocked reason, and the skills an agent finds here with the ones on now
ticked. A search filters all skills while the list renders in 100-row chunks;
Keep all, Keep none and a saved profile update the selection. The sticky form
bar counts the unticked skills that at least one chosen agent reads, says when
there is nothing to change, and opens the preview through
`POST /api/project-skills/preview`. The preview groups agents under "Sneck will
change", "Needs you" and "Not changed", names still-off and missing skills,
shows the token estimate when reported, puts launch commands and manual
snippets in copyable code boxes, and expands to the exact names and file diff.
A stale plan keeps the selection, reloads and shows a new preview. Applying
writes only the agents marked "Sneck will change"; the result groups them under
"Changed", "Still needs you" and "Not changed" with Undo, and an unconfirmed or
failed apply re-reads the files and reports what it found. Entry points are the
first Add skills tool on Advanced, the command palette ("Choose skills for a
project") and the Skills table link "Choose skills for <project>" while a
project is shown. The screen follows the tool group switch and keeps the
project select usable while project skills load.

**[SPEC] Find the problem skill (2026-12-22).** `#/advanced/problem-skill`
(`screen-problem-skill.js`, loaded lazily like Project skills, listed first
under Check my setup and in the command palette) is for "my agent got worse and
I think a skill did it". One page walks three views. Choose one project and one
agent (only agents Sneck writes for can start; Codex and Command Code show
"Sneck can’t do this for Codex yet."). Each step reads "Step 3 · at most 5
more", "12 skills are off in PROJECT for AGENT.", "Start a new session in AGENT,
try the same request, then answer.", asks "Did the problem go away?" with Yes,
No and Not sure, and offers "Go back one step", "Stop and put everything back"
and a list of the skills that are off. Two Not sure answers in a row on one step
add a hint to write down one exact request. The result says "The problem went
away when X was off" with a link to the skill and "Keep it off in this project"
or "Put everything back"; it never calls a skill bad or says the agent loaded
anything. All choices are made on the server (`problem_skill.py`), so a reload
returns to the same step and focus moves to the new heading after each step.
While a search is open the Skills page and the Project skills page show "A search
for a problem skill is open. N skills are off in PROJECT." with a link, mounted
after the table's or project's own first requests; Project skills also links
"Something is making my agent worse". Plugin skills are not affected and the
result for "not the skills" says so.

**[SPEC] Find the problem skill when the settings file changes (2026-12-22).**
Whatever happens, the skills that were on when the search began can be turned
back on from the page. If another program edits the project's settings file
(Claude Code adds a permission), exact undo is still the first choice and
restores the bytes when nothing else touched the file. Otherwise "Put everything
back", "Carry on" and "Keep it off" use an ordinary change on the file as it is
now, keep the other edit, verify it and say "The skills are back on. Something
else changed the settings file, so Sneck kept that change." A file that cannot
be read back is never called "back on": the page says Sneck saved the change but
could not check it and leaves the search open. If nothing can be written (full
disk, read-only folder, moved project, unreadable file) nothing is deleted and
the page says which skills may be off, in which project, and what to do. A skill
added during the search stays on ("1 skill was added since the search began. It
stays on and is not part of the search."). Skills Sneck can't control (folder
and name differ, no description) are counted and up to five named at the start
and on the "not the skills" result, which then says the skills may still be the
cause. An agent with more skills than its engine accepts (OpenCode 256, Gemini
1,000) is refused before the start button. While a step is being written the page
shows "Check again" instead of "N skills are off". The notice asks `GET
/api/problem-skill?view=notice` and gets counts only. After a failed action,
focus moves to the error, which is announced once. Tests:
`tests/test_recovery.py`, `tests/test_problem_skill_screen.py` and the browser
scenario "Another program editing the settings file".

**[SPEC] Move rules into skills (2026-12-22).** `#/advanced/rules-to-skills`
(`screen-rules-to-skills.js`, loaded lazily like the problem-skill page, in the
Add skills group and the command palette as "Move rules into skills") is for
`CLAUDE.md` and `AGENTS.md` files that have grown long. "Look at" chooses "My
own rules" (the user-level files) or one tracked project (its own files). Each
file shows its name with `~`, its lines and "about N tokens (an estimate)", and
its sections in file order, indented by heading level. A section shows one of
three answers, "Keep as a rule", "Could be a skill" or "You decide", one plain
reason, its line range and tokens, and "Lines behind this answer" with up to
three quoted lines. A "Show" filter narrows by answer; there is no action on
all sections at once. The page says once that moving a rule that should apply
every time weakens it. "Draft a skill" asks the server for that one section and
puts the draft in memory (`newSkillHandoff` in the shell); the address is
`#/new` and carries none of the text. The New skill form fills its name, a
description that starts "Use when ..." and asks the person to finish it, and
the section as the body, as the AI draft does, and nothing is saved until the
person saves there. A changed file is refused with "Reload the list". Back on
the page, "After you save the skill" says "Lines 40-92 of ~/project/CLAUDE.md
can go once the skill works." with a "Copy this line" button for a one-line
pointer; Sneck never edits an instruction file in this version. The server
rules live in `rule_sections.py` and `rules_to_skills.py`.

**[SPEC] Pause all skills (2026-12-22).** For "is it my skills or the agent?".
It lives on Project skills (`screen-project-skills.js`); there is no new page.
A secondary "Pause all skills" button for the chosen project and chosen agents
opens the existing preview step with nothing kept and the sentence "Turns off N
skills in PROJECT for AGENTS until you resume. Plugin skills are not affected."
Chosen agents that need a manual step (Codex, Command Code, agents with no
project setting) are named under "Not paused". Applying goes through
`project_plans` as one ordinary change group whose record carries the optional
`kind: "pause"`; older records have no kind and still read. While a project is
paused, a banner (`jf-pause-banner`, in `screen-skills.js`) says "Paused since
14:05. 12 skills are off in PROJECT for Claude Code." with Resume. It sits on the
Skills page, the Project skills page (its own project only) and the problem-skill
start form, and it mounts after the page's own first requests like the problem
notice. The label is read from the change records and the settings files every
time, never from a stored flag, so it goes away when the group is undone by any
route. Resume is the existing undo of that group: it refuses and writes nothing
when a settings file changed since ("Sneck won’t resume them blindly") and checks
afterwards that every file is byte for byte what it was, including files the
pause created. A pause with nothing on, a second pause, a pause during an open
problem-skill search or with another change open answers in plain words and
writes nothing; a problem-skill search does not start while the project is
paused. After a crash between agents the agents already written form one
ordinary undo and the banner names only them. A group with only some rows
changed since keeps its banner without Resume; the Undo on Project skills still
restores what it can. A pause may be started on top of an ordinary choice;
Resume then undoes only the pause and the choice's own Undo still works. When a
program edits the settings file under a pause, the banner stays while skills are
still off ("Something else changed the settings file. Resume turns your skills
back on and keeps that change.") and Resume keeps the edit; it ends when the
skills are on some other way, or when a newer Sneck change for that agent
(a choice, a search or a recovery) is in effect, and returns if that change is
undone. If Sneck can't tell which skills it turned off it says so, writes
nothing and links to Project skills. Tests: `tests/test_pause_all.py`,
`tests/test_recovery.py`, `tests/test_pause_all_screen.py` and two browser
scenarios.

**[SPEC] Section shortcuts.** Quality offers jumps to available findings,
document comparison, Claude Code listing evidence and diagnostics. Trash & backups
offers jumps to both trash lists, backup download, backup loading and history.
Activating a shortcut scrolls to and focuses its heading while keeping the
current route. Trash & backups presents library and full-archive downloads as distinct
actions and states which data each includes.

**[SPEC] Local checks and model review.** Porting notes and Explain risk
findings run the local check with AI off. Optional model requests use
`reviewed: true`. The `estimate: true` response shows the destination and
returns a plan bound to the exact prompt and configured destination. A send
requires that plan. Changes to the prompt or destination require a fresh preview.
Package-command preview shows the exact runner command and the separate offline
registry bridge evidence. Registry eligibility remains unverified offline.
Changing the registry source, cache preference or Install tab clears the
artifact review and its trust confirmation. An unfinished registry request
belongs to the previous selection and cannot reopen its review or error.

| Area | Integrated workflows |
|---|---|
| Skills | Skills table, agent/state/tag filters, logical tags and profiles, bounded exact-copy selection, reviewed batch enable/disable/sync/trash, rich create/edit metadata and stored-template creation |
| Install | Registry inventory, browse/search/curated/fetch, stale-cache choice, reviewed artifact and explicit trust; package-runner preview/copy/run; local folder filename/text review and explicit destination approval |
| Profiles | Metadata CRUD, observed/missing/divergent membership, enable-only exact-target plan; absent members are not installed and contents are not reconciled |
| Templates | List/read/create/preview/use stored templates, built-in fallback, create with structured metadata |
| AI assist | AI settings (provider, model, key, caps, connection test, what leaves the computer), Trigger test (generated, written or saved regression prompts, estimate-then-send, per-skill verdicts, changes since the last saved run), Improve a description (held-out-verified proposals applied through the ordinary edit), Porting notes (deterministic facts, model explains only those), Explain risk findings (scanner findings first, then demote-only opinions shown beside each one, false-positive claims cited from the file), Ask your library (plain-language question, answers link only to real skills), Does it help? (with/without-skill eval runs graded by the skill's own assertions), *Explain with AI* panels inside the registry install review and the update-from-folder review, Fit the listing budget (measured overflow, shortened largest descriptions with before/after trigger rates), Overlap check (pairs, both-order verdicts, verbatim-checked conflicts, boundary sentences linking to Improve) |
| Quality | Hygiene search/severity/evidence, the “What Claude Code sees” listing-budget card (verdict including incomplete when bundled skills are not counted, partial confidence, per-source counts, meter, name-only candidates with a display-only settings snippet, over-cap and excluded counts), exact-instance links, manual name/scope validation, Doctor and token statistics with unavailable/degraded states |
| Workspaces | Project containment observations and consumer adapter explanations; effective loading remains unresolved |
| Settings | Shared theme, text-size and regional-format preferences, the optional SkillSpector scan preference (off / static / static + your LLM key), OS preference observations, explicit index rebuild/resync |
| Source update | Exact-instance candidate review, per-file comparison, validation/risk evidence, apply/cancel, retained whole-tree snapshots and reviewed rollback |
| Trash & backups | Global trash restore/empty, reviewed agent trash restore, explicit permanent per-copy removal, skill/full archive modes, import outcomes, persistent scoped history and older text-snapshot rollback |

**[SPEC] Operation identity.** Batch previews freeze target identities, options,
content hashes, enabled state and (for sync) destination copies; per-target
failures remain visible. Exact-instance editing
starts from that copy's description/body/metadata and selects its scope. PATCH
omission preserves a field; an explicit empty optional field/body clears it.
Empty descriptions are rejected. Folder import approval is bound to the selected
File objects; changing selection invalidates pending/completed review. Text
previews are bounded to 20 skill documents of at most 512 KiB each, with
unpreviewed companion files disclosed. Source reviews are cancelled on target
changes or route departure. Registry fetch/commit installs into the global
store only. Eligible copies in agent trash can be reviewed and restored in
Trash & backups. Full archives cover manager data.

**[NOTE] Frontend file map.** `index.html` hosts the shell, remaining
in-document screens and dialogs. `app.js` is a 20-line bootstrap: it checks
the scripts loaded, then mounts the root app that `Sneck.compose()` builds
and `Sneck.install()` completes. `state.js` provides shared state and
actions, and the feature registry (`Sneck.feature`, `compose`,
`register`). The root app is the union of the features' data, computed,
watch and methods, and a name defined by two features throws at start-up.
Eight feature files own the behaviour, one per area: `table.js` (the Skills
table: columns, selection, panel, batch changes), `webui/tracking.js` (tracked
agents, project folders and tool groups), `attention.js` (Needs attention:
review and fix differing or unreadable copies), `reader.js` (the skill reader,
document cache, history, snapshots and sync of differing copies), `editor.js`
(editing, including the AI edit and diagnosis hand-offs), `recovery.js`
(trash, permanent delete, backup download and import), `dialog.js` (dialog
machinery and the create-skill dialog) and `shell.js` (page chrome: routes,
theme and regional format, the command palette, global shortcuts).
`router.js` owns routes and redirects and `model.js`
derives the UI model.
`domain.js` owns transport and document formatting. `screen-skills.js`,
`screen-new.js`, `screen-why.js`, `screen-attention.js`, `screen-trash.js`,
`screen-advanced.js`, `screen-help.js` and `screen-not-found.js` register screens. `ui-core.js`,
`ui-table.js`, `ui-doc.js` and `palette.js` provide shared interface pieces.
`tool-center.js` provides the shared tool shell, Settings and tool workflows.
`preferences.js` handles stored appearance and regional preferences.
`library-tools.js`, `ai-center.js`, `ai-diagnostic.js` and
`ai-review-tools.js` provide supporting workflows. `ai-request.js` owns the
shared AI preview and confirmation component. `ai-panel.js` hosts one AI
tool beside the Skill page, in the reader's side column (a bottom sheet with a
scrim at tablet width and below); `ai-center.js` hides its own page heading
there. `webui/lazy.js` keeps those Advanced/AI scripts out of the Skills table
first paint: it registers a small stable shell for each deferred component and
loads the same-origin file (in dependency order, once) the first time Vue
renders it; the real component renders inside that shell, so a parent
re-render never remounts it. A failed download shows the standard error
notice with a retry button; a script that loads without registering its
component offers a page reload. The AI panel stays keyboard-dismissible
while its script loads or has failed. Scripts use vendored Vue without a
build step.
The contained `GET /api/templates/<name>` read supports stored-template previews.

Q14 defers extracting the remaining in-document screens into
`screen-*.js` modules until after acceptance. Phase 7 removes unused rules
and migration aliases. Live rules remain in `styles.css` and `tools.css`.

- Header search covers the whole observed library. Opening its matching Skills
  view clears earlier agent, state and tag filters.
- The reader places comparison controls next to the document at every width.
  Its history follows the current skill and discards reads from an earlier route.
- The Paper reader and Editor retain an explicit copy in the URL. The reader
  checks the exact UTF-8 text against the observed hash and identifies library
  history and saved file snapshots separately. The Editor compares guarded
  changes and Undo against the current path and content hash. Snapshot restore
  accepts the same optional `expected` object in the request body.
- New skill previews the serialized `SKILL.md` before creating it in the chosen
  folders. A partial result lists each confirmed write, keeps those files and
  requires checking uncertain destinations before another attempt.
- “Why isn’t it running?” shows what the app observed on disk and in settings.
  “In Claude’s cloud sessions” says whether the skill reaches the cloud. It uses
  the project’s answer when the page may read that project (an added one). Otherwise
  the personal copy’s answer stands, or “Can’t tell” if the project has its own copy.
  Its project settings row uses the explain `settings` check (what the native
  settings declare, or Unknown with the reason) instead of a separate guess;
  the route reads a tracked project folder only while `<data>/tracking.json` lists it.
  A local program running as the same user can ask that route about tracked
  projects.
  The first failed step still decides the headline; conditions and hints never
  outrank a failure. One answer line per place comes first, then the grid with
  evidence for the copy that wins, the name rule, the header, `paths` rules,
  description quality and the listing budget (Claude Code, Codex and Antigravity
  reuse the hygiene listing sections). Rows that say nothing for any place are
  left out. Fixes Sneck can make link to the skill page, editor or Project
  skills; agent settings stay the user’s to edit. The listing budget loads as a second step
  after the rest is on screen (`listing=0`, then `listing=1`) and shows
  “Checking…” while it runs. A project outside the managed roots shows Unknown
  with the reason; the HTTP boundary is not widened. Agent runtime loading stays
  Unknown. While AI assist is tracked, the reader
  shows Shorten with AI under Size and a Testing section (trigger test, Does it
  help?, Does it still earn its place?, Second opinion on risk, Test a prompt or
  trace, Check agent compatibility); the middle two are offered for library
  copies only, show the last saved result and need usable cases. Similar skills
  lists local text matches and, with AI assist, offers to judge them.
  Each opens the existing tool in the AI side panel beside the skill, with the
  skill chosen. The panel keeps the page address, takes focus, closes on Escape
  or when the page changes, and returns focus to the button; the tools keep
  their connection check, preview and review. With AI assist off, no page,
  dialog or review offers an AI action; Settings keeps the switch. On other pages
  the same panel is a dock (the page moves aside above 900px; below it a modal
  sheet): Skills offers "Ask AI which skill fits" when a filter finds nothing
  or reads like a question, Quality offers "Fit with AI" when over the listing
  budget, and Where agents look offers "Check for contradictions". A dialog
  takes the AI step as a drawer inside itself instead: Add to another agent
  lists what changes in each ticked agent (`POST /api/ai/porting-notes` with
  `local_only`, no AI), and "Explain with AI" opens `jf-ai-panel` with
  `embedded` beside it. Make these match lists the same facts for its one
  target agent (first 20 skills). Escape closes the drawer, then the dialog. The Why
  didn't it run dialog opens the trigger test the same way ("Test this
  description"). Profiles ("Suggest from a project") and Add project (two
  optional steps once the folder checks out) open the dock with the folder
  already filled in; none of these send anything until the person confirms. The
  editor's "Improve with AI" (under Description) opens `ai-improve` in the dock
  with `fill-description`: choosing a proposal fills the field and saves nothing
  until the editor saves. Needs attention reads the hygiene report once per check
  and lists near-duplicate pairs and an over-budget Claude Code listing under
  "Worth a look" (free evidence, not counted in "to go"). Skills flagged by the
  hidden-code check come first there: the page says "N to review" instead of "All
  clear", and a check that fails is listed as "Not checked". With AI on, "Ask AI to
  judge" opens `ai-overlap` with the pair chosen and "Fit with AI" opens
  `ai-budget`. An AI tool with no service connected shows an inline "Connect an AI
  service" form (the Settings fields, via `POST /api/ai/settings`) and carries on
  to its "what will be sent" step once saved.
- **Honesty rules** (`model.js`): there is no version order, so a skill whose
  copies differ is "Copies differ" and the reference copy is the content most
  copies hold. Needs attention asks which copy to use when there is a tie.
  A refused symlink is "Linked elsewhere", never "Can't be read" (the agent
  reads it; this tool will not follow it). A dot-prefixed or file-like entry
  (`.system`, `README.md`) is "Not a skill". Only a damaged document with a
  readable copy elsewhere offers an automatic fix; the other kinds explain the
  manual step.
- **Undo** for sync, edit and on/off uses the backend's own snapshots
  (`write_snapshot` on forced sync and edit) and the snapshot rollback route.
  Agent-scope trash offers Undo and the reviewed restore in Trash & backups.
- Keyboard shortcuts (`/`, `?`, and Needs attention's `J`, `K` and `F`) never
  fire from a link, button, field or summary. Undo
  stays available on the current page until it is used, dismissed or replaced
  by a newer Undo. "Skip to content"
  focuses the page heading without changing the route. See
  @docs/32-continuation-verification-2026-11-06.md.
- The page re-reads the filesystem when the tab becomes visible again (at most
  every 15 s, never during an edit).
- Pinned by `tests/test_v2_interface_contracts.py`: model behaviour under Node
  with the real `domain.js`, hostile-Markdown escaping, the closed set of
  `v-html` sites and API routes, declared CSS variables, light **and** dark
  contrast (text ≥ 4.5:1, control boundary ≥ 3:1), assets present, and served
  routes including traversal refusal.

**[SPEC]** In Quality, a contained project context can show whether regular
`apm.yml` and `apm.lock.yaml` files are present. The API reports them
separately under `unavailable_signals` in the hygiene report's `lockfiles`
section. Quality displays them under its unavailable-evidence disclosure.
The check reads file metadata only. When either signal appears, Quality
links to Microsoft's APM audit reference.

## Design system

**[SPEC]** `design/tokens.json` holds the approved Paper values. Run
`python3 tools/gen_tokens.py` to regenerate `sneck/webui/tokens.css`.
The page loads the generated sheet, `system.css` (v13 components), `layout.css`,
`styles.css` and `tools.css` in order. Page styles use canonical tokens.
The IBM Plex faces and their OFL licence are shipped locally.
`DESIGN.md` explains voice, statuses and component usage.

`check_design_tokens.py` verifies that the generated sheet matches the
source and measures contrast in both themes.
`tests/test_css_token_references.py` checks the loaded stylesheets for
undeclared custom properties and stray hex colours.

- Undo stays with the changed page or the page shown after the operation
  finishes. A newer undoable change replaces the previous Undo.

## Icons

**[SPEC]** (2026-12-13) Each agent shows its maker's own icon, whole and in its own colours, with no tile around it;
`system.css` carries the rules built from `branding/sneck/icons/agent-marks.css` (OpenCode and Grok Build have a light
and a dark file). The shared folder, a project and a custom agent keep the small tile with a Lucide icon (the `<logo>`
component, `.logo`). Every other icon is Lucide 1.91.0 (ISC), copied exactly: `PATHS` in `ui-core.js` comes from
`branding/sneck/icons/app-icons.json`, drawn with the app's 1.5px line; the masks in `system.css` and `styles.css`
use the same files. Nobody draws, traces or recolours an icon. To add one: put its name in `icons.json`, take the file
unchanged from `lucide-static` 1.91.0, run `python3 branding/sneck/icons/build.py --seal`, then copy its markup into
`PATHS`. `tools/check_design_match.py` fails on an icon that is not one of those files, and the licence notice
`static/vendor/lucide-LICENSE.txt` is package data counted by `check_package_data.py`. The shortcuts dialog and the
README say: "Agent names and logos belong to their owners. Sneck is not made or endorsed by them." The Help page (`#/help`, `screen-help.js`, board TA-23) repeats it, and the `?` dialog links to it with "All help".

## Tests

- `python3 smoke_web.py` — starts the server on an ephemeral port and hits every endpoint above (static, CRUD, search, validate, toggle, stats/doctor/history, templates, export→import round-trip, trash/restore/purge, rebuild/resync, multipart folder upload, error paths). Must pass after any change to `webapp.py`.

## Locked rules

1. Backend uses the **Store public API only** — no direct sqlite3 access. Reading `SKILL.md`/`SKILL.md.disabled` files for the `raw` endpoint and token enrichment is allowed (filesystem is the source of truth); never hand-edit the DB. (Agent scopes go through the `scopes` layer, which is the same rule for those dirs.)
2. `127.0.0.1` bind by default. Never expose publicly.
   Non-loopback bind hosts are rejected by the server.
3. No build step for users, no new runtime dependencies (stdlib backend; Vue is vendored).
4. Frontend never renders raw HTML from skill bodies (XSS).
5. CLI surface: `webui` (primary) + `gui` (alias) — both documented in @docs/03-cli-surface.md.
