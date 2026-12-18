# Session Context — Sneck

**Version 1.18.0**

**AI manifest**: On-demand routing and dated checkpoints. Start with the section relevant to the request. Verify current behavior in source and tests, and use `task.md` and the owning spec for intended work.

**Refactor anchor — 2026-12-04.** The storage, AI and frontend continuation
records module ownership, compatibility decisions and open items in
@docs/63-codebase-untangling-2026-12-04.md. See @task.md for verification status.

**Continuation anchor — 2026-11-07.** Python >=3.11 is required; Codex native
skill declarations use stdlib `tomllib`. Open-decision dispositions live in
@docs/35-open-decisions-resolved-2026-11-07.md. Agent trash restore is implemented
through the existing scope-aware API and v2 Recovery. Agent directory links
into another known agent root are readable and read-only; mutations through
aliases remain refused. `review_artifacts.py` shares review mechanics while
preserving caller policies. Use the newest progress entry for verification;
historical test counts below describe only their dated checkpoints.

**Refactor anchor — 2026-11-09.** CLI and HTTP call `install`, `doctor`,
`batch` and `evals` workflows. `documents` owns the file layout, `context`
the active Store binding, `clock` timestamps, `read_flights` concurrent reads
and `file_reads` bounded descriptor reads. Production callers use these owners;
the documented `insights` API and public CLI handler exports remain compatible.
V2 tool navigation/index/commands share `model.js` metadata. Decisions and
current-tree verification: @docs/37-codebase-untangling-2026-11-09.md.

**AI anchor — 2026-11-09.** A14 is approved: `cli_ai.py` implements
`ai trigger-test --saved`, no-send by default, with versioned JSON and an
optional complete-evidence CI regression gate. Snapshot inputs/configuration
once; seed controls listing permutations only. Contract and verification:
@docs/42-ai-cli-ci-2026-11-09.md. A guarded native CLI smoke study observed
2/2 conclusive agreements on obvious synthetic prompts; general native
fidelity remains unvalidated. Method and sanitized evidence:
@docs/41-ai-fidelity-study-2026-11-09.md. The 2026-11-17 GOAT/DeepSeek follow-up
uses the real HTTP path with four synthetic skills, 12 prompts and three
repeats: 36 authored-label matches, no native comparison rate. It also fixes
thinking headroom/admission and thought-only usage accounting; the two exact
DeepSeek/Muse model IDs are handled under the `openai` transport provider.
See @docs/48-ai-http-study-2026-11-17.md for inputs, evidence and limits.

**Automation anchor — 2026-11-10.** `python3 tools/verify_ai.py` repeats the
free AI contracts and saved-study/no-send checks. `--artifact WHEEL` creates an
isolated installed-package probe. Existing CI jobs share the runner and keep
paid native measurements manual. Contract: @docs/43-ai-verification-automation-2026-11-10.md.

**Current UI anchor — 2026-11-29.** Paper is served at `/` from
`skillsmgr/webui/`. Legacy `/v2/` and `/classic/` links redirect there.
The desktop header and phone tab bar open Skills, Needs attention,
Trash & backups and Advanced. `DESIGN.md` describes the design and
`check_design_tokens.py` verifies the generated values from
`design/tokens.json`. See @docs/08-web-ui.md and @task.md for current
implementation and acceptance evidence. The version blocks below are dated
historical checkpoints.

**Version 1.16.0** (2026-10-08: the Warm Instrument redesign landed.
**1,232 tests, 689 complexity-tracked functions**, both measured on `8017cb5`.
**The design contract is now `DESIGN.md` at the repository root**, and
`check_design_tokens.py` re-derives every contrast ratio in `styles.css` on
every run; the superseded `.ui-craft/` system was removed (git history). Verified on **3.11, 3.12,
3.13 and 3.14**, plus both smokes, `check_docs`, Bandit (0 issues), Ruff
(clean), and a six-viewport browser harness with zero console errors and no
overflow. Three things a session must not undo, each learned the hard way:
(1) the typeface is **vendored**, and a vendored face that covers no basic
Latin renders the fallback *silently* — assert glyph coverage and that every
`src` resolves; (2) the observed state **`linked`** ("Linked outside root") is
distinct from `malformed`, because a symlink the tool refuses to follow is not
a corrupt document; (3) three checks in this repo once pinned copy rather than
behaviour — assert identity, not sentence. The 1.15.0 block below records its
own dated measurement and is left as history.)

**Version 1.15.0** (2026-10-06: record-closure pass after the G8 merge.
**1,207 tests, 688 complexity-tracked functions**, measured on `8669742`. This
block exists because a whole feature was missing from five records at once: §G8's
structural UI landed in `6f72f0d`/`f11549a` **inside the tagged `v1.0.2`**, yet
`task.md`, this file, `CHANGELOG.md`, `docs/08-web-ui.md` and this log's own
2026-10-04 entry all still described it as not done — and `CHANGELOG.md`, the
release-facing one, would have shipped an artifact whose changelog never
mentions its largest user-visible change. Two further stale `task.md` lines were
corrected in the same pass: **C4 #4** (shipped in `cf40958`) and a **D1
(lazy observations)** line asking for a decision the maintainer had already made
and recorded elsewhere in the same section. **1.0.2 is tagged at `ef9bfd6` and
blocked only on an external TestPyPI outage**, re-probed this session
(`/api/v1/` 503, `/simple/` 200); `CI` is green on that commit. What remains open
for G8 is the **human** perceptual review — no non-Chromium engine, no
forced-colors, no 200%/400% zoom, no screen reader — which the harness cannot
perform and which is deliberately left unclaimed. The 1.14.0 block below records
its own dated measurement and is left as history.)

**Version 1.14.0** (2026-10-06: agent-scope reuse, the action-pin gate blind
spot, rebuilt 1.0.2 artifacts. **1,141 tests, 686 complexity-tracked
functions**, both measured on `b50ca1e`. `main` is green on all 15 CI jobs;
the five Dependabot action PRs are all still open and all still **request
changes**, though three of the five reasons changed. The `loader.py` derived-record
reuse is keyed on the sha256 of the document bytes — *not* `(mtime_ns, size)`,
which measurement rejected as blind to a same-size edit inside the filesystem's
mtime granularity — and switches itself off above its bound. Both action-pin gates
were blind to 9 of 29 `actions/*` sites, including the release attestation; fixed
in `b50ca1e`, test-only. The 1.0.2 artifacts were rebuilt from `522b81f` and
independently verified; **publishing remains human-gated**. The 1.13.0 block
below records its own dated measurement and is left as history.)

**Version 1.13.0** (2026-10-05: context-budget pass. **1,102 tests,
683 complexity-tracked functions**, both measured on that tree.
`docs/06-progress-log.md` is now a digest plus the entries dated **2026-09-23
and later** — 64,666 bytes / 9,478 words, down from 313,968 / 40,906. The
older append-only history moved verbatim to @docs/archive/README.md, which
indexes the two slices and states the cut-off rule. `check_docs.py` needed no
change: its HADS loop globs `docs/*.md` non-recursively, so archive files are
outside the header contract, while `_all_markdown()` walks `docs/` recursively
and still holds them to link, anchor, table and trailing-newline integrity.
The 1.12.0 block below records its own dated measurement and is left as
history.)

**Version 1.12.0** (2026-10-04: docs/24 audit remediation, days 1-7;
**902 tests, 631 complexity-tracked functions** — the ladder at that date, not
today's; see 1.13.0. `main` is green for the
first time since 2026-09-16 and all four previously-skipped CI gates run.
The registry client works again against the public skills.sh routes; the
complexity ratchet covers 16 modules and fails on orphaned baseline keys;
the agent-scope toggle and the update commit hold cross-process locks; the
Markdown renderer has a committed hostile-payload regression. See
@docs/06-progress-log.md for the current digest; older history is in
@docs/archive/README.md.)

**Version 1.11.0** (2026-09-22: P0 trust-gate and release-metadata
hardening; 878 tests, 261 complexity-tracked functions. The final tree has a
full-import rollback diagnostic, a pinned narrow Ruff gate, a dated Bandit
decision record, deterministic first-party Markdown discovery, trusted
optional browser opening, and PEP 639 artifact checks. The default interpreter
still reports the optional build tool as unavailable; a disposable venv using
the hash-locked build requirements produced and verified both artifacts.)

**Version 1.10.0** (2026-09-22: deterministic, read-only Skill Hygiene Report
behind Doctor and Quality; 866 tests, 260 complexity-tracked functions. The
current tree has a
filesystem-owned source-lock sidecar, private expiring exact-target reviews,
snapshot-backed local update/rollback, bounded backup/sync Git review/apply,
offline HMAC manifest-evidence seams, and the hygiene report's bounded
candidate analysis; team distribution and participant evidence remain gated as
documented below. The optional package build is unavailable because the
`build` module is not installed.)

**Version 1.9.0** (2026-09-22: safe local source update and rollback vertical
slice; 856 tests, 254 complexity-tracked functions.)

**Version 1.4.0** (2026-09-16: worktree comparison and frontend report
close-out; 728 tests, 222 complexity-tracked functions.)

**Version 1.3.0** (2026-09-16: FM-9 dumper-key fidelity close-out; 722 tests,
221 complexity-tracked functions.)

**Version 1.2.0** (2026-09-16: final audit-tail remediation; 721 tests, 219
complexity-tracked functions.)

**Version 1.1.0** (2026-09-15: SEC-19/FM-19 remediation; 712 tests, 218
complexity-tracked functions.)

**Version 1.0.0** (2026-09-15: SEC-14…SEC-18 remediation; 699 tests, 218
complexity-tracked functions.)

**Version 0.9.0** (2026-09-15: follow-up close-out for CLI-9…CLI-11, EVAL-2,
and FM-11; 685 tests, 217 functions.)

**Version 0.8.0** (2026-09-12: audit-remediation batch 5 — `form-action 'none'`,
clean upload name-conflict errors, no PyPI execution inside a `contents: write`
job, a pinned + hash-verified build toolchain, a sha256 assertion on the vendored
Vue bundle, and an sdist that no longer ships `tests/`. Gate counts here come from
a run in this session: **627 tests**, **216 functions**.
*History:* 0.7.0 was the 2026-09-11 documentation truth pass (this cache no longer
claims reads are unvalidated — `SEC-1` closed that, the request policy guards
`GET` and `HEAD` too) and the extended docs gate. Earlier: all open issues
resolved (#6/#7/#8/#9/#11, with the probes' two new findings filed as issue #14);
the read-only `doctor --explain` diagnostic plus the non-UTF8 `SKILL.md` fix; and
the 2026-09-10 offline registry bridge (`install --preview`) with the file-based
advisory eval harness, both shipped by extending existing surfaces only — see
@docs/ADR-003-registry-bridge-and-eval-harness.md.)
## What exists today (2026-10-04)

- **CLI**: `python3 -m skillsmgr` — 34 top-level commands + 33 subcommands + 3 aliases (`ls`, `rm`, `gui`) = 70 invocable names (`prog="sneck"`); exit codes 0/1/2/130. Parser/handlers/output split behind the stable `skillsmgr.cli` adapter (`cli_parser.py`, `cli_handlers.py`, `cli_output.py`). Works. See @docs/03-cli-surface.md.
- **Scopes**: `skillsmgr/scopes.py` — global store + per-agent filesystem roots. `--scope agents` = `~/.agents/skills` (Command Code's live skills dir), read/written directly on disk, no DB. Other agent scopes: claude-code, codex, cursor, opencode, gemini, antigravity, commandcode. `--scope all` merges everything. `sync`/`scopes`/`tokens`/`install` commands are scope-aware. Discovery research: @docs/12-agent-root-discovery-2026-09-08.md v1.3.0 (all three `[?]`s closed 2026-09-09; consumer rows extended 2026-11-07; facade ids are compat-only). The read-only `doctor --explain` diagnostic shipped 2026-09-11 (`skillsmgr/effective.py`; per-consumer rules cited from that doc, `unknown-consumer`/`undocumented-precedence` instead of a guess, nothing persisted). See @docs/03-cli-surface.md.
- **Effective-resolution diagnostic (2026-09-11, #12; consumers extended 2026-11-07)**: `python3 -m skillsmgr doctor --explain commandcode --project DIR [--skill NAME] [--json]` (also `GET /api/doctor?explain=…&project=…&skill=…`). Policies: `commandcode` six-way order, `codex` no-merge (no winner elected), `claude-code` personal > project with nested copies in `also_loads`, `gemini` built-in < extension < user < workspace (`.agents/skills` above `.gemini/skills` at the same level), `opencode` built-in < `.claude/skills` < `.agents/skills` < `~/.config/opencode/skills` < project `.opencode/skills` < explicit `skills` config (config tier unobservable ⇒ lower win provisional; await 2026-11-07 correction, the row was previously `undocumented-precedence`), `cline` global > project (project roots tie), `kiro` workspace > global, `amp` first documented search order, `roo` project > global / `.roo` > `.agents` / mode-specific > generic (four unobservable mode tiers), `zed` project > user; `cursor`/`copilot`/`devin` `undocumented-precedence`. Root specs are `scope`, `rel`, absolute `path`, or `home` (resolved via `paths.home_dir()`; redacted over HTTP exactly like `path`). `unknown-consumer`/`missing-project` → exit 1, everything else → exit 0. `skillsmgr/effective.py`; the documented-key table behind the hygiene finding is `skillsmgr/key_support.py`. Over HTTP the report is **confined to the manager's data directory** (plus only those extra roots the operator configured at server construction): paths outside it are replaced by `<redacted>` (with `paths_redacted: true`), and an out-of-boundary `project` returns `project-outside-managed-roots` **without walking it** (SEC-2/SEC-3); the CLI passes no boundary and stays fully transparent.
- **Store**: `skillsmgr/store.py` — FS source of truth + SQLite index. Public API in @docs/04-store-api.md. **Signatures that surprise people** (docs used to lie about these, fixed on 2026-08-14):
  - `export()` / `backup()` return a **Path**, not a dict.
  - `db_rebuild()` returns `{"added", "updated", "removed"}` (no `"skills"` key).
  - `doctor()` returns `ok`/`db_integrity` etc. (no `trash_mismatch`/`db_rebuilt` keys).
- **GUI**: **local web UI** (see @docs/08-web-ui.md). Replaced GTK4 (`gui.py` deleted 2026-08-14; @docs/05-gui-plan.md kept as a labelled historical record). `webui` is the command, `gui` is its alias.
  - Backend: `skillsmgr/webapp.py` (stdlib `ThreadingHTTPServer`, 127.0.0.1, port 8765 default) + private policy modules `web_security.py` / `web_serialization.py` / `web_upload.py`.
  - Frontend: `skillsmgr/webui/`. `preferences.js` applies theme and text size
    before the stylesheets load. `domain.js` loads before `app.js`. Vue 3.5.13
    is vendored. The Skills table provides agent and project controls.
    Settings stores the regional format in `skillsmgr-locale`.
- **Tests**: stdlib `unittest` regression/contract suite — **1,141 tests green 2026-10-06** (`python3 -m unittest discover -s tests`, 120.0 s on `b50ca1e`), plus `python3 smoke_store.py` (Store API), `python3 smoke_web.py` (REST API, shared `smoke_fixtures.py` lifecycle helpers), and repository gates `python3 check_docs.py`, `python3 check_complexity.py` (**2,193 functions across 124 files** at 2026-12-06, budget ≤ 15, and a hard failure on any baseline key that no longer resolves), and `python3 check_package_data.py` (vendored Vue sha256 passes; the optional `python3 -m build` tool is unavailable in this environment). Dev-only `browser_harness.py` (system-Chrome CDP with sandbox enabled, explicit loopback binding, trusted PATH discovery, 320/400/640/900/1280/1440px) is green; the current Lighthouse snapshot reports zero failed audits.
- **Agent-scope read cost (2026-10-06, §D1 second half)**: `loader.py` holds a
  bounded, process-local reuse of the derived document record, keyed on the
  **sha256 of the document bytes** plus the filesystem facts that are not facts
  about those bytes (`disabled`, `document_conflict`, `decode_error`) and the
  document path. The audit's `(mtime_ns, size)` recommendation was **rejected by
  measurement**: it is blind by construction to a same-size edit inside the
  filesystem's mtime granularity (1 s HFS+, 2 s FAT, ~1 s on network mounts) and
  this repo has macOS and Windows legs. Interleaved A/B over 9 alternating rounds:
  1,200 rows warm −29.4% / cold −1.2%; 2,000 rows warm −30.3% / cold +0.1% —
  **cold is flat and reported as flat**. `document_reuse_worthwhile()` switches
  reuse off above `MAX_DOCUMENT_CACHE`, because a bounded LRU cannot beat a
  sequential scan larger than itself. A hit re-stamps `observed_at` on the copy
  leaving the cache (a hit is still a real observation); the stored entry is never
  mutated. Registry provenance is deliberately **not** reused. See the `loader.py`
  entry in @docs/02-modules.md.
- **Action-pin gate blind spot (`b50ca1e`, 2026-10-06)**: both pin gates required
  a leading `- ` before `uses:`, so the two-line `- name:` / `uses:` form was
  invisible to both — **9 of 29** `actions/*` sites, including
  `actions/attest-build-provenance` (the release attestation) and
  `softprops/action-gh-release` (the GitHub Release upload step). Proven
  red-first: repinning the attestation to a floating `@v2` or to 40 zeros left the
  suite green. Fixed test-only; the real tree passes with the fix, so **the gate
  was blind, not the workflows wrong**.
- **Client contract (2026-09-11, #8)**: the REST API is the surface for local non-browser
  clients (editor extensions, scripts). Address it at `127.0.0.1` or `localhost` (the alias is
  accepted since 2026-11-19, issue #14 F-2; other hosts and ports stay rejected) —
  and call from the host process, not a webview origin: no CORS headers are served on purpose. Pinned by
  `tests/test_web_client_contracts.py`; documented in @docs/08-web-ui.md.
- **Optional desktop window (2026-09-11, #9)**: `python3 desktop_launcher.py` (repo root,
  **not** packaged, no new dependency) serves the stdlib UI on loopback and opens it in a
  Chromium `--app=` window, falling back to the default browser. `sneck webui`/`gui`
  remains canonical; `pywebview` stays rejected (```tests/test_desktop_launcher_contracts.py```).
  Chromium discovery uses `skillsmgr.launcher_security.trusted_executable()` and skips
  unsafe PATH matches rather than executing them.
- **Data-root trust (SEC-19)**: `SNECK_DATA` (earlier names `JACKFIELD_DATA`, `SKILLS_MANAGER_DATA`) and `XDG_DATA_HOME` are
  canonicalized and fail closed when the selected base or manager root is a
  filesystem root, regular file, non-writable, owned by another user, or
  writable by group/other users outside a sticky parent. Missing manager-owned
  components are created with owner-only permissions; explicit `Store(data_dir=…)`
  injection remains an internal/test seam.
- **Team sharing (policy resolved 2026-09-20, #11)**: @docs/ADR-004-team-sharing-signed-bundles.md
  selects HMAC shared-secret integrity, file-only offline distribution, and
  content-only signed metadata; `skillsmgr/bundles.py` provides detached
  canonical-manifest evidence. Archive, key transport, distribution,
  approval-state, CLI, and Store integration remain unimplemented, but ADR-004
  §6 is resolved.
- **Install and risk (2026-11-09)**: `skillsmgr/install.py` owns the runner allowlist, value guard, argv renderer, offline bridge plan and the two-step registry fetch/commit for both front-ends. `skillsmgr/risk.py` owns advisory `risk_scan` and its bounded file listing. `skillsmgr/insights.py` serves the compatibility API.
- **Source/update evidence (2026-09-20)**: `skillsmgr/source_lock.py` compares bounded complete candidate trees against an explicit physical target with validation and advisory risk evidence, persists bounded `.skillsmgr-source-lock.json` evidence, and provides explicit review-id/apply/rollback operations with complete-tree snapshots. `skillsmgr/backup_sync.py` adds safe Git remote metadata/fetch delegation, private expiring sync reviews, candidate revalidation, and snapshot-backed apply through that source-lock seam. Neither module adds a CLI command, Store method, SQLite schema, runtime dependency, or credential persistence path.
- **Safe local source updates (2026-09-22)**: `skillsmgr/source_update.py` now binds the existing source-lock seam to one observed physical instance, private expiring review artifacts, activation-preserving staged candidates, exact-target apply, global-only resync, five-snapshot retention, and previewed rollback. The `update` CLI/REST/UI surfaces expose evidence and require explicit approval; browser uploads use a non-path source identity. No network update, Store method, SQLite schema, or background job was added.
- **Skill Hygiene Report (2026-09-22)**: `skillsmgr/hygiene.py` provides deterministic read-only evidence for malformed/unreadable documents, validator references and descriptions, exact duplicates, same-name drift, bounded heuristic near duplicates, context limits/hotspots, and source-lock state. `doctor --hygiene` and `GET /api/doctor?scope=SCOPE&hygiene=1` reuse the same report, while Quality loads it on entry/scope changes and keeps retry, filters, exact-instance navigation, degraded evidence, and unavailable signals separate from Library observations. No new command, Store method, schema, cache, network, or mutation was added.
- **Registry bridge (network/provenance, 2026-09-19)**: `skillsmgr/registry.py` backs the existing `install`/`POST /api/install` surfaces with bounded skills.sh browse/search/fetch, explicit trust confirmation, auth-isolated cache, stale-cache opt-in, response/path/resource limits, upstream-compatible hash comparison, atomic materialization, credential-free provenance sidecars, and pre-Store validation plus advisory risk evidence. See @docs/ADR-005-registry-network-and-provenance.md.
- **Eval harness (file-based, advisory, 2026-09-10)**: `skillsmgr/evals.py` reads `evals/evals.json` from a skill dir and records `iteration-N/eval-<slug>/{with_skill,without_skill}/{outputs/output.txt,grading.json,timing.json}` plus a per-iteration `benchmark.json` (per-variant case pass rate and the `with_skill` − `without_skill` delta). Surfaces: `validate --evals`, `validate --evals-run FILE [--workspace DIR]`, `POST /api/validate {evals|runs}`. Workspaces default to `<data>/evals/<name>-workspace` (outside `skills/`; `--path` uses beside-the-skill only outside the store's `skills/` tree). Scores never change `valid`, never gate installs/edits, never enter SQLite (#4).
- **Release and remaining work**: `v1.0.2` was published and verified on
  2026-11-18. Refer to @docs/06-progress-log.md for the release receipt and
  `task.md` for open work, including external screenshots and consented
  participant sessions.
- **CLI bugs fixed 2026-08-14** (were crashing): `export`, `backup`, `db rebuild` (all treated Path/dict wrong), `doctor` (printed "integrity check failed" when ok).

## Common tasks (router)

| Want | Do |
|---|---|
| Run the UI | `python3 -m skillsmgr webui` |
| Run UI without browser | `--no-browser` |
| Track Command Code's skills (CLI) | `python3 -m skillsmgr list --scope agents` (also create/edit/remove/toggle) |
| Track Command Code's skills (UI) | Skills → **Manage agents** |
| Copy a skill between scopes | `python3 -m skillsmgr sync NAME --from global --to agents` (or UI Sync modal) |
| Change an API endpoint | `skillsmgr/webapp.py` route methods + `smoke_web.py` + re-run both smokes |
| Change a screen or behavior | `skillsmgr/webui/` (`index.html`, the feature file that owns it: `table.js`, `webui/tracking.js`, `attention.js`, `reader.js`, `editor.js`, `recovery.js`, `dialog.js` or `shell.js`; `state.js`, `model.js`, `styles.css`, `tools.css` and the tool modules listed in @docs/08-web-ui.md). `app.js` is only the bootstrap |
| Add a field to a skill form | Trace the create or edit handler in the selected front end to the field policy in `skillsmgr/webapp.py` |
| Anything touching store.py | @docs/04-store-api.md + `python3 smoke_store.py` |
| Open the UI as a desktop window | `python3 desktop_launcher.py` (`--plain` for the browser, `--print-only` to preview) |
| Integrate a local client (editor/extension) | @docs/08-web-ui.md → "Local client integration contract" + `tests/test_web_client_contracts.py` |
| Explain which skill copy an agent actually loads | `python3 -m skillsmgr doctor --explain <consumer> --project DIR [--skill NAME]` (`skillsmgr/effective.py`) |
| Inspect bounded read-only hygiene evidence | `python3 -m skillsmgr doctor --hygiene --scope all --json` or Quality → Skill Hygiene Report (`@docs/20-skill-hygiene-report-implementation-plan.md`) |
| CLI surface question | @docs/03-cli-surface.md |

## Design system (short form)

- See `DESIGN.md` for Paper's status, typography and interaction guidance.
  `design/tokens.json` is the source for `skillsmgr/webui/tokens.css`. The document root
  carries `data-theme` and `data-text-size`.
- The Skills table opens details in a side panel or a phone sheet. Page
  and tool styles use canonical tokens. Keep loading, empty, error, disabled,
  focus and Undo states usable, and respect `prefers-reduced-motion`.

## Gotchas learned (do not re-discover)

1. **agent-browser fill with `\n`** inserts literal backslash-n into textareas. Use `eval` + native setter for real newlines in tests. (Humans typing are unaffected.)
2. **agent-browser eval** wraps code in the same scope — redeclaring `const x` twice fails. Use fresh names each call.
3. **element refs go stale** after any DOM change; re-snapshot before every click sequence.
4. **Multipart parsing** in webapp.py is hand-rolled (`_parse_multipart`) — browsers send `\r\n\r\n` separators; keep the `sep` truthiness check (the `_`-shadow bug was caught in smoke).
5. **webapp.py static route** must join all `parts[1:]` for nested paths (e.g. `/static/vendor/vue.global.prod.js`).
6. **Trash routes**: `/api/trash/<name>` restore (POST, 3 parts), `/api/trash/purge` purge (POST, also 3 parts — check `parts[2] == "purge"` first).
7. **Mobile topbar** overflowed at 400px before the `max-width: 640px` rules; keep brand text/stat-pill hidden there.
8. Vue is **vendored** — bump it by replacing `skillsmgr/webui/static/vendor/vue.global.prod.js`, not by adding a CDN script.
9. **Agent-scope writes go straight to the agent dir** (no DB): disable/enable renames `SKILL.md` <-> `SKILL.md.disabled` in place; remove trashes to `<scope-base>/../trash` (e.g. `~/.agents/trash`), NOT the global store trash. Export is global-only.
10. **A non-UTF8 `SKILL.md` must never raise a raw `UnicodeDecodeError`** (#13). Read/report paths go through `documents.read_skill_text()` (U+FFFD text + a message) and mark the row `malformed` with `decode_error`; `doctor` reports it under `undecodable_documents` and `ok` is False. Any path that rewrites a document must call `documents.read_skill_text_strict()` so lossy replacement characters can never be written back — never use a bare `read_text(encoding="utf-8")` on a skill document.
11. **Out-of-root links warn, they never fail `validate`** (#7 verdict, pinned by `tests/test_link_severity_contracts.py`). Promoting them to errors would break legitimate sibling/monorepo references; the enforcement signal is `risk_scan()`'s medium finding. Changing this needs a new maintainer decision plus an allowlist key.
12. **Never rely on `tarfile.data_filter`** (#6 verdict). Keep capability detection plus the independent pre-validator; a permissive (bypassed) filter must not weaken `import`.
13. **`doctor --explain` never elects a winner it cannot cite** (#12). Add a consumer only with a primary-source row in @docs/12-agent-root-discovery-2026-09-08.md; an unrecorded order must stay `undocumented-precedence`, and `skill_count`/`effective_state` contracts (`unresolved`) must not be bent into a runtime resolver — the `EffectiveSkill` model is still approval-gated (ADR-002).
14. **Every request runs the request policy — `GET` included** (SEC-1, closing the F-1 half of issue #14). `web_security.validate_request()` guards all routed verbs, so a hostile `Host`, `Sec-Fetch-Site: cross-site`, or a mismatched `Origin`/`Referer` now gets a `403` on reads too, not only on mutations. `HEAD` mirrors `GET` (identical headers, no body, with `Content-Length` still describing the entity a `GET` would return); `OPTIONS`/`TRACE` return a JSON `405` carrying `Allow: GET, HEAD, POST, PATCH, PUT, DELETE` and the full security-header set (they used to be a header-less HTML `501`). Pinned by `tests/test_web_client_contracts.py` and the `BUG-9` contracts.
15. **`script-src 'unsafe-eval'` is load-bearing, not an oversight, and `form-action` needs stating** (SEC-4 `ACCEPTED` / SEC-5). The vendored bundle is the runtime+compiler build and `app.js` passes no `template:`/`render:`, so Vue compiles `index.html`'s in-DOM markup with `Function(code)()`; dropping the directive needs precompiled render functions, i.e. a build step, which locked constraint 4 forbids. Never add `'unsafe-inline'` to `script-src`. `form-action` does **not** fall back to `default-src`, so `form-action 'none'` is written out explicitly. Both are pinned by `tests/test_audit_batch5_contracts.py`; the trade-off is reasoned in @docs/08-web-ui.md.
16. **Multipart upload name conflicts are decided before any write** (SEC-6). `web_upload._plan_staging()` plans every path and rejects a name that is both a file and a directory (`400 a file and a directory share the name 'a'`) and a NUL-byte filename; never call `write_bytes` on a path derived straight from a client-supplied filename. Raw Python exception text must not become the client's error message.
17. **Build with the lock, never with a floating toolchain** (SEC-8). `python3 -m pip install --require-hashes -r requirements-build.txt` then `python3 -m build --no-isolation --wheel --sdist --outdir dist`. `[build-system] requires` is exact-pinned in `pyproject.toml` and must stay equal to the `setuptools==` line in the lock; PEP 518 cannot carry hashes, which is why the build runs `--no-isolation` against the hash-verified venv. `check_package_data.py` reads **every** sdist member now, so a build that ships `tests/`/`docs/`/`.env` fails loudly (`MANIFEST.in` prunes `tests`, `native/sneck-pick/target` and `native/sneck-pick/tests`, and grafts `native`). Release adds the exact eight platform wheels with `tools/build_platform_wheels.py`; a partial, extra or duplicate set fails the gates. Platform wheels carry the crate data notice in `.dist-info/licenses/NOTICE.md` with `License-File: NOTICE.md`, and the full set requires the sdist `rankb.bin` SHA-256 to match `NOTICE.md`.
18. **The vendored Vue file is pinned by sha256** (SEC-9): `check_package_data.py` holds `VUE_VERSION`/`VUE_UPSTREAM_URL`/`VUE_SHA256`/`VUE_SIZE` and verifies the checked-in file plus the payload inside every artifact (pure wheel, each platform wheel and sdist), before the optional build step. A Vue bump updates all four values in one commit, and `.gitattributes` keeps the file `-text` so EOL translation cannot break the hash.
19. **Developer launchers do not trust the first PATH match** (SEC-15/SEC-16). `browser_harness.py` keeps Chrome's sandbox enabled, binds its ephemeral CDP listener to `127.0.0.1`, and uses `launcher_security.trusted_executable()` for Chrome and Node. `desktop_launcher.py` uses the same resolver; POSIX checks ownership and write permissions and allows a safe later PATH match when an earlier one is unsafe.
20. **Environment-selected data roots are validated** (SEC-19). `paths.data_dir()` canonicalizes the selected base and appended manager directory, rejects unsafe ownership/permissions and broad roots, fails closed rather than falling back, and creates missing components privately. Validator local references are URL-decoded and ignore fragments, queries, and prose punctuation when checking existing targets (FM-19).
21. **Hygiene is evidence, not a score or cleanup action** (HY-13). `doctor --hygiene` and Quality share `skillsmgr/hygiene.py`; missing source-lock, usage, freshness, trust, usefulness, arbitrary effective-load, and runtime-readiness signals remain explicitly unavailable. Near-duplicate results are bounded heuristics, and any degraded/truncated evidence must stay visible.
22. **Trust gates stay narrow and artifact-facing** (P0). Ruff CI selects the pyflakes `F` rules (`pyproject.toml`); Bandit decisions and named suppressions live in @docs/STATIC-ANALYSIS.md. `check_docs.py` checks tracked Markdown plus `docs/` and explicit first-party top-level files, and `check_package_data.py` verifies SPDX license metadata and exact `LICENSE` bytes in wheels and sdists.

23. **The frontend's observed state has exactly one source.** Five hand-copied
    predicates used to decide active/disabled/malformed/unaddressable/divergent,
    and `invalid` was missing from the label table — so a state added to
    the domain seam silently never appeared in Quality. Call
    `domain.observeRecord()`; do not re-derive. Transport goes through
    `api()` and the helpers in `domain.js`; no raw `fetch()`. Identical in-flight GETs
    may share one request, but a **completed** read is never cached and a mutation
    is never shared (docs/24 §C2/§G6).
24. **Two unreadable versions of a skill share one `content_hash`.**
    `observations.document_observations()` hashes the document *text*, and an
    unreadable row is built with `text=""` — so every unreadable version of the
    same skill hashes to `sha256("")`. Once a skill is already malformed, a
    *different* unreadable version therefore compares equal and its body is not
    re-fetched. That is harmless **only** because the differing `decode_error` is
    carried across. If a reuse decision ever keys on `content_hash` alone, a stale
    repair instruction will be shown. Pinned by
    `tests/test_frontend_seam_contracts.py`.

25. **The progress log is a digest plus a window, not the history.**
    `docs/06-progress-log.md` carries current receipts and a bounded window;
    older entries and completed task milestones are indexed in
    @docs/archive/README.md, verbatim. The 2026-11-17 rule replaces the original
    date cutoff; sections with relative links remain at their original location.
    Append new work at the **top** of the resident file, and keep the digest's
    "Current state" numbers true — or the file regrows into the problem
    @docs/24 §C1 diagnosed. Two properties of the gate are worth knowing:
    `check_house_style` enforces HADS headers with `(root / "docs").glob("*.md")`,
    which is **non-recursive**, so `docs/archive/*.md` is outside the header
    contract; but `_all_markdown()` walks `docs/` recursively, so archive files
    ARE held to trailing-newline, table-integrity, `@docs/` pointer and
    markdown-anchor rules. Nothing in `docs/archive/` is a current claim.

26. **Ask a PR's head commit, not its rollup and not its branch tip.**
    `gh pr statusCheckRollup` mixes in base-branch results and can report a state
    the head never had — on 2026-10-06 it showed PR #18's
    `browser smoke and frontend syntax` green while the head commit's
    `/check-runs` showed it failing. And `gh pr view N --json commits -q
    '.commits[-1].oid'` returns Dependabot's **branch tip**, including its own
    "update branch" merge commits, which is not the commit that made the change;
    comparing it against documented review SHAs wrongly suggested all five had
    gone stale. Use `/commits/<head-sha>/check-runs` and
    `gh pr diff N | grep -E '^\+.*uses:'`.
27. **`check_docs.py` indexes a class's methods, not its attributes.** A
    documented reference to a real class-level constant (e.g. `Store`'s
    `_OBSERVED_KEYS`) is reported as a nonexistent source symbol. Reword the
    prose rather than weakening the claim; the extractor lives in `check_docs.py`,
    which another session owns.

## Verification loop (run all, all must pass)

**[SPEC] Run the suite on every interpreter CI runs, not just the default
one.** This repository supports 3.11-3.14 (3.10 was dropped on 2026-11-07,
after its 2026-10-01 end of life; see @docs/35-open-decisions-resolved-2026-11-07.md). A green run on the default
interpreter says nothing about the others — two CI failures on 2026-10-05
(passing 3.12/3.13, failing 3.10/3.11/3.14) were invisible locally for exactly
that reason, and one of them was a real product bug. `uv python list` shows
what is available:

```bash
for v in 3.11 3.12 3.13 3.14; do py="$(uv python find $v)"
  PYTHONDONTWRITEBYTECODE=1 "$py" -m unittest discover -s tests 2>&1 | grep -E '^(OK|FAILED|Ran )'
done
```

A third trap is platform, not version: a test that `os.chdir`s into a
`TemporaryDirectory` and restores the cwd with `addCleanup` runs its cleanup
*after* the directory is deleted. Linux allows removing the cwd; Windows raises
`WinError 32`, so such a test passes locally and fails on every Windows leg.
Restore the cwd in a `finally` **inside** the `with`.

Two interpreter-dependent traps this has already caught: `Path.is_relative_to()`
delegated to `relative_to()` before 3.14, so patching one to count the other
counts stdlib internals; and `Path.is_file()` raised `PermissionError` for an
unreadable directory before 3.14 but returns `False`, which turned a reported
drift row into a raised error. Probe with `os.stat`, and frame-scope any
monkeypatch of a stdlib method to your own call sites.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m py_compile skillsmgr/*.py smoke_*.py tests/*.py check_*.py
PYTHONDONTWRITEBYTECODE=1 python3 check_complexity.py
PYTHONDONTWRITEBYTECODE=1 python3 check_docs.py
PYTHONDONTWRITEBYTECODE=1 python3 check_package_data.py  # UNAVAILABLE if optional build tooling is absent
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
PYTHONDONTWRITEBYTECODE=1 python3 smoke_store.py          # "ALL STORE SMOKE TESTS PASSED"
PYTHONDONTWRITEBYTECODE=1 python3 smoke_web.py            # "ALL WEB SMOKE TESTS PASSED"
PYTHONDONTWRITEBYTECODE=1 python3 -m skillsmgr --help   # webui (gui) listed, no tracebacks
```

Optional differential oracle (R17): install the reference validator into a
throwaway Python >= 3.11 venv and point the test at it. It is never a project
dependency:

```bash
python3 -m venv /tmp/skillsref && /tmp/skillsref/bin/pip install skills-ref==0.1.1
SKILLS_REF_PYTHON=/tmp/skillsref/bin/python python3 -m unittest tests.test_skills_ref_oracle
```

Pinned static-analysis checks (run in a disposable environment) are:

```bash
ruff check
bandit -r skillsmgr -q
```

The exact versions and the full-SHA Ruff action are recorded in
@docs/STATIC-ANALYSIS.md. The artifact path uses the pinned build procedure
from @docs/21-p0-trust-gate-and-release-metadata-hardening-plan.md.

`check_docs.py` is not just a link checker any more (extended 2026-09-11): it discovers
the stable union of Git-tracked Markdown, all regular Markdown under `docs/`,
and explicit first-party top-level files before enforcing
the HADS header facts (H1, version line within 20 lines, AI manifest) for **every**
`docs/*.md`, validates local markdown links **and their anchors**, rejects a table
row whose cell count disagrees with its table (an unescaped `|` silently adds a
column), requires a single trailing newline, and checks surface parity in both
directions — every implemented `/api/*` route documented in @docs/08-web-ui.md,
every public `Store` method documented in @docs/04-store-api.md, every CLI command
and alias with a `###` heading in @docs/03-cli-surface.md, and every file named in
this doc's inventory existing on disk. Each check has a regression test in
`tests/test_docs_consistency.py`.

Browser click-through (when UI changed): `PYTHONDONTWRITEBYTECODE=1 python3 browser_harness.py` starts a hermetic server and system Chrome CDP probe, captures console/runtime/network failures, and checks 320/400/640/900/1280px viewports. For interactive debugging use `python3 -m skillsmgr webui --no-browser` + Chrome DevTools: exercise create/edit/disable/remove+undo/restore/trash-purge/validate/doctor/stats/history/templates/import/export/theme-toggle. The harness is dev-only and adds no runtime dependency.

## File inventory (build-relevant)

```text
skillsmgr/
  webapp.py + web_security.py  # backend: routing + server + loopback mutation policy
      web_serialization.py     # JSON body/response helpers
      web_upload.py            # multipart folder-upload staging policy
  scopes.py            # agent-scope reads/writes (list/create/edit/remove/toggle/sync/search)
  loader.py            # shared SKILL.md loader + dir scanner (Store + scopes)
  observations.py      # non-persisted hashes, provenance, frontmatter partitions
  root_discovery.py    # physical-root + observed-scope policy
  atomic_io.py         # atomic text writes, mutation locks, tree hashes
  archive.py           # archive preflight, extraction, staged commit policy
  tokens.py            # token/context estimation (tiktoken or chars/4)
  diagnostics.py       # stderr-only recovery diagnostics (no schema change)
  launcher_security.py  # trusted PATH executable discovery for dev launchers
  webui/
    index.html         # shell, inline screens and dialogs
    preferences.js     # CSP-safe first-paint local preference bootstrap
    ./tokens.css       # generated Paper tokens and local font declarations
    system.css         # approved Paper component bundle
    layout.css         # shell and page layout
    styles.css         # screen rules
    tools.css          # tool rules
    domain.js          # no-build transport/formatting/Markdown seam
    model.js           # derived state and tool catalog
    router.js          # hash parsing, redirects, page titles
    state.js           # shared state, reads and Undo
    screen-*.js        # shipped Paper screen components
    app.js             # 20-line bootstrap: Sneck.compose(), install(), mount
    table.js           # Skills table: columns, selection, panel, batch changes
    ./tracking.js      # tracked agents, project folders, tool groups
    attention.js       # Needs attention: review and fix differing copies
    reader.js          # skill reader, document cache, history, snapshots, sync
    editor.js          # editing a skill, AI edit and diagnosis hand-offs
    recovery.js        # trash, permanent delete, backup download and import
    dialog.js          # dialog machinery and create-skill dialog
    shell.js           # page chrome: routes, theme/regional format, palette, shortcuts
    ai-request.js      # shared AI preview/egress block and send flow
    ai-review-tools.js # AI helpers inside review, recovery and compare screens
    palette.js         # command palette
    library-tools.js   # exact-copy selection and reviewed batch work
    tool-center.js     # Tools pages (install, profiles, quality, settings...)
    ai-center.js       # AI assist pages
    ai-diagnostic.js   # AI diagnostic panel
    ai-panel.js        # AI side panel on the skill page
    logo.svg           # brand mark and favicon
    static/vendor/vue.global.prod.js   # Vue 3.5.13 (vendored)
  cli.py               # stable adapter: main/build_parser + compatibility names
  cli_parser.py        # argparse construction
  cli_handlers.py      # command behavior
  cli_output.py        # JSON/errors/table rendering
  store.py             # FS/index/recovery/archive policy
  errors.py            # leaf exception hierarchy; re-exported by store.py
  install.py           # ecosystem runner + reviewed registry install
  risk.py              # advisory risk_scan + bounded file listing
  context.py           # ContextVar for the active global Store
  source_lock.py       # bounded source identity and whole-tree update previews
  source_update.py     # exact-target local review/apply/rollback orchestration
  backup_sync.py       # bounded backup/sync manifests and dry-run plans
  bundles.py           # offline HMAC manifest evidence; no archive integration
  registry.py          # bounded registry API, snapshots, cache, provenance
  external_scan.py     # optional advisory SkillSpector hook, BYOK LLM via env
  lockfiles.py         # read-only skills-CLI lockfile evidence (project/global)
  project_config.py    # bounded supplied-project Codex declarations
  discovery_diagnostics.py  # grouped personal Claude folders; runtime unknown
  key_support.py       # documented per-consumer frontmatter keys (pure table)
tests/test_effective_new_consumers.py  # docs/34 consumer rows + home-root redaction
tests/test_key_support.py              # ignored-frontmatter finding (docs/29 H1)
tests/test_audit_d1_read_path.py  # §D1 read-path cost regressions
tests/test_audit_d1_review_regressions.py  # six defects self-review found in §D1/§D3-4
tests/test_audit_d3_read_purity.py      # reads create nothing; one repairable 404
tests/test_audit_d3_upload_safety.py    # an unsafe upload part aborts the upload
tests/test_audit_d3_export.py          # a download leaves no archive behind
tests/test_audit_d3_parameter_coercion.py  # bad params are 400s, not defaults
tests/test_audit_d3_pagination.py      # limit/offset + X-Total-Count
tests/test_audit_d3_error_contract.py  # one error shape; no stale bodies
tests/test_audit_d1_scope_reads.py     # agent-scope read cost
tests/test_audit_route_table.py        # 16 route characterisations
tests/test_frontend_seam_contracts.py # one state predicate, one transport
tests/test_risk_scan_contracts.py  # advisory risk-scan contracts
tests/test_audit_batch5_contracts.py  # SEC-4..SEC-9 + SEC-13 regressions
tests/test_audit_batch8_contracts.py  # SEC-14..SEC-18 regressions
tests/test_ci_release_contracts.py    # action-pin gates; both YAML step forms
tests/test_docs_consistency.py       # the HADS/link/parity gate's own contracts
tests/test_skills_ref_oracle.py      # R17: optional skills-ref oracle (SKILLS_REF_PYTHON)
tests/test_audit_sec19_contracts.py   # SEC-19 trust-root regressions
tests/test_eval_harness_contracts.py  # eval case/path/atomicity contracts
tests/test_validator_fm11.py  # FM-11 directory-name validation
tests/test_platform_wheels.py  # platform wheel builder, multi-wheel gates, set SBOM and published verification
tests/test_release_platform_contracts.py  # native picker wheel release matrix and gather contracts
tools/build_platform_wheels.py  # pack sneck-pick into platform wheels (stdlib)
requirements-build.txt  # hash-verified build toolchain (SEC-8)
MANIFEST.in            # sdist contents: prune tests (SEC-13), graft native, prune target/ and crate tests/
.gitattributes         # keeps the vendored Vue bundle byte-stable (SEC-9)
install.sh             # one-command installer, Linux/macOS (tests/test_install_script.py)
install.ps1            # one-command installer, Windows (run by CI xplat)
smoke_store.py         # store smoke (green)
smoke_web.py           # REST smoke (green)
smoke_fixtures.py      # shared tmp-store + loopback-server lifecycle helpers
browser_harness.py     # dev-only Chrome CDP viewport probe (green, 6 viewports)
docs/08-web-ui.md      # authoritative web UI doc
docs/STATIC-ANALYSIS.md  # Ruff/Bandit scope and dated decisions
docs/12-agent-root-discovery-2026-09-08.md  # discovery inventory v1.2.0 ([?]s closed)
docs/06-progress-log.md# current receipts + bounded window (newest top)
docs/archive/README.md  # archive index + lossless resident-window rule
docs/archive/06-progress-log-2026-09.md  # verbatim entries 2026-09-04..09-22
docs/archive/06-progress-log-2026-08.md  # verbatim entries 2026-08-13..08-16
```

## Open questions / next steps

- `[?]` None for the web UI itself. Native window wrapper remains deferred; high-zoom/contrast/touch manual browser coverage remains follow-up. Effective consumer shadowing remains approval-gated.
