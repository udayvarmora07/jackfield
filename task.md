# Task Checklist — Sneck

- [/] Faster large libraries (2026-12-23); numbers in the progress log
  - [x] Needs attention, health report, switching a skill, counts and tokens
  - [x] Shared skills Claude Code cannot see are listed again
  - [x] Similar-skill check runs by itself up to 1,000 skills
  - [x] The full health report reads each agent folder once
  - [x] Doctor's leftover-file check and linked-skill scans cost less
  - [ ] Owner decision: may a scan skip reading files whose size and time did
        not change? It would be faster still, but could miss a change that
        keeps both
  - [ ] macOS and Windows runs (need a push)

- [/] Launch features (2026-12-21), approved by the owner; see
  @docs/69-launch-research-and-roadmap-2026-12-21.md and the progress log.
  - [x] README commands work with the published 1.0.2
  - [x] One-command install (Linux run; macOS and Windows not run yet)
  - [x] Check before import
  - [x] Warning before an update replaces local edits
  - [x] Speed: History off the table's path, cheaper scans
  - [x] Project skill sets (engine, screen, undo)
  - [x] Fuller "Why isn't this skill used?" page, including agent settings
  - [x] Owner approved the launch screens (2026-12-22)
  - [x] Faster first view and a compiled page (2026-12-22), stack stays
        Python + Vue; numbers in the progress log
  - [x] Find the problem skill, screen approved by the owner (2026-12-22)
  - [x] Pause all skills, screen approved by the owner (2026-12-22)
  - [x] Move rules into skills, screen approved by the owner (2026-12-22)
  - [x] Skills come back when another program changed the settings file
  - [x] Release name settled as `sneck` (2026-12-22); package, folder, web
        page code, installers, links and current docs renamed
  - [ ] Committed locally, not pushed or published; the GitHub repository
        rename and the PyPI publishers are the owner's steps
  - [ ] Before release: remove the README's "from the next release" marks

- [/] Automatic skill selection (2026-12-17): see the research in
  @docs/67-automatic-skill-selection-research-2026-12-17.md and the design in
  @docs/68-skill-picker-design-2026-12-18.md. The integrated Rust hook, CLI
  and Linux wheels passed local verification. Live-project benchmarks and
  runtime wheel checks on other platforms remain open before release.
  The index checksum now processes full words directly, reducing measured
  warm-hook latency while preserving the index format and suggestion output.
  Single-buffer serialization also reduces rebuild time after a skill edit.
  Cold explicit builds can prepare skill entries on up to four workers.
  The current local pass reduces tokenization, prompt guards, and long-request
  extraction work, and avoids assembling mirror groups for indexes with no
  mirrors. Paired performance and fresh blind-label evaluation are recorded
  in the progress log. The strict Ranker B operating point remains the
  release baseline.
  Prioritize 50–200 candidates in local latency measurements and keep 5,000
  as an edge stress case. The public evidence does not establish a typical
  installed library size. The index now uses the compact format 4 (shared
  term dictionary); picks are unchanged and warm prompts are 15–44% faster
  at 74–5,000 skills (progress log, 2026-12-20). Threaded folder checks
  from 256 skills and an early exit add 5–8% at 50–200 skills and 11–14%
  at 1,000–5,000.
  The local scoring path uses checked slices to reduce term-scan work while
  retaining malformed-entry handling and exact scores. Final-tree local gates
  passed; live agent runs and macOS/Windows runtime wheels still need approval.
  Offline launch preflight runs its checks in parallel and rejects stale task
  labels and dirty fixtures. The launch runner excludes incomplete follow-ups.
- [x] Skill reader checks for similar skills on request above 200 skills
  (2026-12-20): opening a reader at 5,000 skills no longer starts a 5.5 s,
  3.3 MB doctor call; smaller libraries still check on arrival. Count
  wording uses the singular for one. See the progress log.
- [x] Scope summaries and global search stop re-reading every skill
  (2026-12-20): at 5,000 skills `/api/scopes` 2.0→1.3 s, `/api/stats`
  2.4→1.5 s and global search 0.98→0.26 s, with output pinned by
  characterization tests; bad paging is rejected before any scan.
- [x] CLI commands start 2.5–5× faster (2026-12-20): handlers import their
  modules on use, so `--help` takes 38 ms instead of 200 ms and `list` 79 ms
  instead of 174 ms at 50 skills, with unchanged output. The web server's
  start-up imports are still eager.
- [x] The web UI skills table loads about 3× faster when warm (2026-12-20):
  at 2,000 realistic skills 746→259 ms warm and 905→504 ms cold, with the
  same JSON. The document cache no longer switches itself off after the
  first request. Files are still read and hashed on every request.
- [x] Typing in the Skills filter no longer stutters (2026-12-20): about
  3.5 ms per keystroke at 200–2,000 skills instead of 10–14 ms, with the same
  rows in the same order.
- [x] Gates, review fixes and four improvements (2026-12-20, second pass):
  CI's Ruff (78 errors), mypy ratchet (32) and bandit (6) failures in the
  unpushed and uncommitted work are fixed. A hostile review confirmed six
  defects; the containment memo no longer spans a whole request (a symlink
  swapped mid-request could leave the root), and the filter, lazy proxies,
  search reuse, huge paging numbers and Rust `..` folder names are fixed.
  Static assets revalidate with ETags (reload 1.4 MB→30 KB); the Quality page
  gets grouped signals (−1.1 MB at 5,000 skills, search 11× faster); `db
  rebuild` 1.31→0.96 s at 5,000; Grok Build and Antigravity keys are no
  longer flagged, and doctor estimates Antigravity's 20,000-token budget.
  See the progress log.
- [x] Lighter Skills page, read memory and config diagnostics (2026-12-20,
  third pass): the Skills table no longer downloads the eight Advanced/AI
  scripts (decoded JS −33%); a synthetic concurrent read benchmark uses a
  third less peak memory when callers release serialized results; the AI
  opener initializes on demand; doctor explains Codex `[skills.bundled]`
  and OpenCode `skills` config entries read-only.
- [x] Reduce work before painting the Skills table (2026-12-20): the UI
  opts into compact list rows and builds cell details for visible rows.
  Warm default list requests at 5,000 synthetic skills fell from 655 to
  484 ms in a paired run, with unchanged payloads after normalizing
  timestamps. Deferred page retries restore keyboard focus, and the
  narrow AI panel can be dismissed while its script loads or fails.
- [x] Review and bound the caches and agent diagnostics (2026-12-20):
  the document cache has a retained-byte budget and batches size checks
  to limit cold overhead (about 6% at 5,000 skills); static revalidation
  honours encoding preferences and uses a validator for each variant.
  Doctor distinguishes observed Codex config from an active setting and
  estimates Antigravity's direct user skills with name precedence.
- [x] Remove redundant frontmatter checks on the first Skills read
  (2026-12-20): measured about 1% less cold CPU at 5,000 skills, with
  identical responses apart from timestamps and no clear warm change.
- [x] Align Doctor's CLI documentation with the existing project lockfile
  v1 and v2 support (2026-12-21).
- [ ] Maintainer decision: let unchanged file stamps skip the read and hash
  in the web UI (about 20–25% more off the warm wait), at the cost of
  missing a same-size edit within the clock's resolution.
- [x] Make the shell completion generator independent of local project skill folders (2026-12-18).
  The checked-in scripts stayed unchanged; the generator now checks cleanly in a project with skills.
- [x] Browser e2e waits for observed conditions instead of fixed sleeps (2026-12-18):
  the AI panel waits for settings loading before state checks, fixed sleeps poll
  the file or UI condition, and the full Chromium suite passed 193/193 twice,
  once under one-core CPU pressure. See the progress log.
- [x] Accept YAML plain multi-line values in skill frontmatter (2026-12-18), such as a
  description that starts on the next indented line (Prettier writes this, and
  `vercel-react-native-skills` uses it). Sneck had marked such skills malformed. Independent
  review passed; of 1,460 real `SKILL.md` files only that skill changes. See the progress log.
- [x] Doctor reports every observable Claude and Codex skill listing source (2026-12-18):
  Claude personal, enabled and synced plugin, synced skill and project sources with bundled
  skills stated as not counted and the under-budget status incomplete; Codex root order,
  canonical path de-duplication, enabled plugins and names-only description default; review
  fixes for project ancestors, managed settings, override immunity and CLI validation text.
  See the progress log.
- [x] Design artifacts follow Sneck (2026-12-13, on `main` since 2026-12-13): boards,
  design system, wireframe (republished, private), "Start here" board, brand kit and Name and Logo pages are
  prepared in `designs/publish/` and `designs/final`; the four public artifacts are **not** updated (see
  `designs/publish/SEND.md`). `tools/check_design_match.py` + `tests/test_design_match.py` keep them in step.
  The app now matches them (official agent icons, Lucide, no tile, `lucide-LICENSE.txt` shipped, the check ends with
  no known gaps), and the Help page is built (`#/help`). Wording differences on seven tool pages are listed in
  `designs/SYNC-2026-12-13.md` §5. Waiting on the owner:
  the trademark check and the makers' permission before anything public is sent.
- [x] Boards, design system, wireframe and brand kit show Grok Build (formerly Cursor), Gemini CLI and the Antigravity
  column (2026-12-13, on `main`); `designs/SYNC-2026-12-13.md` §3a lists
  the boards. Public artifacts still unsent.
- [x] Record where Grok Build (formerly Cursor) and Antigravity load skills
  now, with sources and unknowns (2026-12-13):
  @docs/66-grok-build-and-antigravity-2026-12-13.md.
- [x] Show Cursor as Grok Build and Gemini as Gemini CLI, and give Antigravity
  its own column (2026-12-13, maintainer: "Yes, do all three"). Scope ids
  `cursor` and `gemini` are unchanged. On `main`.
- [x] Antigravity shows its official icon like the other agents (2026-12-13, when the agents branch was
  combined with the design branch).
- [/] Name and logo (2026-12-12): the maintainer chose **Sneck** and rejected the first Sneck logo (block S) and its colours. Of three fresh directions the maintainer picked **1, the door**. Three versions are on the canvas (1A the n is the face, 1B the door in the doorway, 1C the door that opens), files in `branding/rung/marks/sneck-doors/`, drawings in `branding/rung/fresh/door3.py`. The maintainer picked **1A**. After an AI-slop audit, three colours taken from real British doors are on the canvas (cottage blue `#7BA7C9`, duck egg `#99C2C5`, mews pink `#FFBFED`; `branding/rung/fresh/boards_colour.py`), shown in captures of the real app with made-up skills; proposed app tokens are in `branding/rung/fresh/ui_tokens.py`, and cottage blue is recommended. The maintainer picked **cottage blue**. The logo kit is built in `branding/sneck/` (`build.py`, `check.py`, `kit/GUIDELINES.md`). The code rename is on `main` (2026-12-13); see the progress log.
- [/] Sneck rename (2026-12-13): code, installers, docs, logo and cottage-blue tokens are on `main`. Waiting on the owner: a legal trademark check, the PyPI and npm names, whether and when to rename the package and the GitHub repository, and a phone check.
- [x] Sneck rename follow-ups (2026-12-13): README screenshots retaken from the renamed app; `favicon.ico` and `apple-touch-icon.png` added and checked by the package checks; the last coloured side lines (`.ai-conflict`, `.ai-conflicts blockquote`, `.ai-warn`, `.note`) replaced with plain tinted boxes.
- [x] Review and merge the setup pack's Tier-0 CI drafts (2026-12-11):
  [#26](https://github.com/udayvarmora07/jackfield/pull/26) security-fast
  job and optional pre-commit hooks,
  [#27](https://github.com/udayvarmora07/jackfield/pull/27) coverage gate at
  88%, [#28](https://github.com/udayvarmora07/jackfield/pull/28) job timeouts,
  Dependabot pip and npm, and the PR template. They merge in any order.
- [x] Review and merge the setup pack's Tier 1 pull requests (2026-12-11,
  started on the maintainer's request; all six merged 2026-12-12):
  [#33](https://github.com/udayvarmora07/jackfield/pull/33) CodeQL and OpenSSF
  Scorecard, [#34](https://github.com/udayvarmora07/jackfield/pull/34)
  CycloneDX SBOM attested and attached in releases,
  [#35](https://github.com/udayvarmora07/jackfield/pull/35) axe-core on every
  page in the browser suite plus the label-in-name fixes,
  [#36](https://github.com/udayvarmora07/jackfield/pull/36) Hypothesis property
  tests (PR and nightly) and pip-audit of every lock,
  [#37](https://github.com/udayvarmora07/jackfield/pull/37) a frozen golden set
  of 16 past fixes with a held-out split,
  [#38](https://github.com/udayvarmora07/jackfield/pull/38) weekly mutmut on
  four modules. Item 12's new-project golden gate does not apply: Jackfield
  does not generate projects; its held-out split is in #37.
- [x] First pass on surviving mutants, all four modules (2026-12-12):
  `path_safety` [#42](https://github.com/udayvarmora07/jackfield/pull/42),
  `web_security` [#43](https://github.com/udayvarmora07/jackfield/pull/43),
  `scopes` [#46](https://github.com/udayvarmora07/jackfield/pull/46) and
  `store` [#47](https://github.com/udayvarmora07/jackfield/pull/47) add
  tests that kill the survivors with behavioural effect (a symlink escape
  through a multi-part name, a world-writable ancestor, a link read becoming
  editable, a symlinked recovery origin, enable leaving the index flag set,
  a failed create leaving a row). [#45](https://github.com/udayvarmora07/jackfield/pull/45)
  let the `scopes` and `store` jobs start at all.
- [x] Second pass on surviving mutants (2026-12-17), from the 2026-12-13 run:
  tests for the reviewed-import guard, snapshot-restore rollback, the leftover
  sweep, trash order, full export, companion comparison, recovery origins and
  root ownership, each checked against the mutants it targets.
- [x] Third pass on surviving mutants (2026-12-17): `get_skill`,
  `find_duplicates`, the reader functions, list annotation, search, the doctor
  report, stats and resync. 346 of 482 are now caught; the rest are message text,
  SQL case or equivalent code.
- [ ] Triage new survivors from the weekly `mutation.yml` run, and the
  functions of the 2026-12-13 run that none of the three passes names.
- [x] Triage the 131 open code scanning alerts (2026-12-17):
  @docs/67-code-scanning-triage-2026-12-17.md. Fixed: changes through a Library
  link, documents and eval files that link outside, and keys repeated in errors.
- [ ] Maintainer decision: dismiss the code scanning alerts that docs/67 calls
  false, guarded or by design, and whether to turn on branch protection.
- [x] Lower `typecheck-baseline.json` from 227 to 60 (2026-12-17). Reading the
  errors found two bugs, both fixed (see the progress log).
- [x] Clear the last 60 errors in `typecheck-baseline.json` (2026-12-17). It is
  empty now, so any new mypy error fails CI.
- [x] Fix the weekly Firefox run, the release SBOM and multi-target sync
  (2026-12-17); see the progress log.
- [x] Move the browser suite to Playwright 1.66.0 (2026-12-17). The Firefox crash
  that held back 1.65.2 ([#32](https://github.com/udayvarmora07/jackfield/pull/32)) is gone.
- [x] Start the pack's Tier 2 items (2026-12-12, on the maintainer's
  request): [#39](https://github.com/udayvarmora07/jackfield/pull/39)
  gradual mypy with a per-file ratchet (253 errors in 60 of 122 files at
  the start), [#40](https://github.com/udayvarmora07/jackfield/pull/40) a
  list-request perf gate against the pull request's base with an A/A
  control, [#41](https://github.com/udayvarmora07/jackfield/pull/41) the
  browser suite in Firefox weekly and on e2e tooling changes (192/192
  locally). ZAP stays out of scope while the server binds loopback only.
- [ ] Maintainer decision: adopt `ruff format --check` or not. It would
  rewrite most lines and blur `git blame`, so it is decided once.
- [ ] Maintainer decision on setup-pack patterns that change the product
  (2026-12-11): a vendored guidance pack with stdlib BM25 search; license,
  runtime and last-verified metadata plus curation criteria for templates; an
  external link checker; JSONL run records for factory runs; a blind rubric
  review command; a read-only plan mode in the web UI. Each needs approval
  under the locked constraints before work starts. See
  @docs/06-progress-log.md (2026-12-11 adoption map).
- [x] Add a "Common rationalizations" table to the shipped
  `jackfield-management` skill (2026-12-11).
- [x] Add the `/gate-fast`, `/verify`, `/ship-check` and `/office-hours`
  commands, and point `PLAN.md` and `TODO.md` at this file as the only live
  queue (2026-12-11).
- [x] Restore a trashed skill in the CLI's selected agent scope for both restore
  commands. Preserve any same-named Library copy.
- [x] Roll back a failed Library enable or disable. Stage Add from folder and
  prepare index and history together before publishing. Preserve the new files
  if the final database commit fails, and identify the recovery action.
- [x] Apply an AI listing-budget suggestion only to the file version used to
  produce it. Verify that a newer edit survives in Chromium and Firefox.
  Reject invalid proposal limits before provider calls and keep edit receipts
  out of saved simulation runs.
- [x] Make the browser toolbar size check compare CSS-pixel rectangles and
  restore the viewport on failure. Verify headed 200% and 400% Chromium zoom.
- [x] Run the four-version Linux unit matrix and the full Chromium and Firefox
  suites separately. See @docs/65-feature-audit-2026-12-11.md for results and
  the remaining acceptance work.

- [x] Sync reports inaccessible home and project agent folders (2026-12-11).
  Reviewed after the final compatibility fixes and verified in
  [CI](https://github.com/udayvarmora07/jackfield/actions/runs/48721768403).
- [x] Skill copies compares two selected copies of one skill (2026-12-10).
- [x] Quality findings for a long skill and a weak description offer their AI step (2026-12-10).
- [x] A removed or renamed skill file puts its saved test result out of date (2026-12-10).
- [x] Very deeply nested JSON is refused with a reason wherever it is read (2026-12-10).
- [x] Recheck (2026-12-10): wrong-typed input from requests, saved files and model answers is refused with a reason; the flaky browser test is fixed; the install and update reviews are checked with AI off.
- [x] "Improve with AI" on a skill's page and "Test this description" in the editor (2026-12-10).
- [x] The skill page lists similar skills, and the "AI maintenance" box is gone (2026-12-10).
- [x] New skill offers an AI draft beside writing it yourself; the draft fills the page's form (2026-12-10).
- [x] A library skill's page shows its last test result and when it is out of date (2026-12-10).
- [x] `webui --host ::1` starts on IPv6 loopback (2026-12-10). The default stays `127.0.0.1`.
- [x] Deferred AI items (2026-12-10): a zero `max_cases` is refused everywhere, and a blank generated prompt no longer fails a trigger test.
- [x] Deferred inconsistencies (2026-12-10): a tool list is trimmed the same way by create and edit in every scope, and library search fails with `StoreError` like scope search.
- [x] Windows (2026-12-10): the Skill page reader and the scope raw read ride out a document replace, and a waiting lock polls every 10 ms instead of every second. Checked with a faked platform and CI.
- [x] A refused web request reads off its unread body before closing, so the client gets the refusal (2026-12-10; the cause of a Windows CI failure).
- [x] Screens matched to the design boards (2026-12-11). Elements that need data the app lacks are listed in
  `docs/06-progress-log.md`.
- [x] Build backend pin (2026-12-11): `setuptools` 84.0.0 to 84.1.0 for GHSA-xmj3-9gf7-h52w.
- [x] Delete race and loose API flags (2026-12-11): `remove_skill` locks; only JSON `true` runs, forces, trusts, replaces or clears.
- [x] Software factory tooling (2026-12-11): `tools/factory/` with the loop, verifier brief, gate runner and test proof. See `docs/06-progress-log.md`.
- [x] Readable reviews (2026-12-10): update diffs show as lines and install risk findings are listed on the page. See `docs/06-progress-log.md`.
- [x] Dependency pins (2026-12-10): setup-node 7.2.0 and action-gh-release 3.0.5, in place of Dependabot pull requests 24 and 25. See `docs/06-progress-log.md`.
- [x] UX review round 3, findings 22–31 (2026-12-09): an unreadable skill says why it cannot be edited and what its first lines should be; Shorten with AI opens with its folder chosen and says an unusable AI answer in plain words, in view; the tool sidebar, Advanced's Settings card, the Different version cards, the phone header and the Undo bar's dismiss button are consistent. Browser check and a person's phone check pending.
- [x] Propagate system light/dark changes to the open wireframe board without reloading its state. Boards with a dark-theme prop follow it; static boards A03 and ATA-02 have no dark-theme prop.
- [x] UX review round 2, findings 20 and 21: the Skills table fits more columns beside the side panel and keeps the chosen square and skill names in view; Needs attention version cards name the agents that hold each version (2026-12-09).
- [x] UX review round 2, findings 16–19: the AI-off message names Advanced → Settings → AI service and the AI dialogs link to it; a save with no answer says so and keeps the draft; the Edit with AI dialog wraps long paths; the first-launch card pluralises (2026-12-09). Findings 20 and 21 stay open in `ux-review.md`.
- [x] UX review finding 1: What to track shows each agent's skills and "only here" counts and a Skills table preview up front (2026-12-09). Settings S11 follows TA-39: the AI service section stays visible with a Show AI actions switch and a Hidden state while AI assist is off (decided 2026-12-09).
- [x] UX review finding 12: the first-scan wait names the agents it reads and says it only reads; no per-folder progress is claimed (2026-12-09).
- [x] UX review finding 11: a Skills square says whether its panel is open (expanded) instead of pressed; its name keeps the On or Off status (2026-12-09). Orca re-check passed (2026-12-10).
- [x] UX review finding 9: a switched-off tool page names the tool and what turning its group on restores (2026-12-09).
- [x] UX review finding 10: Needs attention version cards start at the first differing line and say when the instruction text is identical (2026-12-09).
- [x] New skill retry releases a removed failed destination after a successful inventory refresh, warns about its old folder, and rechecks it if the agent returns; read-only places remain blocked. Verified with 2,404 unittest tests (13 skipped) and 13 New skill Chromium scenarios on 2026-12-06.

**Version 0.13.2**

**AI manifest**: Live work and the remaining gated/deferred queue. `[ ]` means
pending, `[/]` in progress, `[x]` completed. Historical milestones, including
older duplicates of this queue, are archived at
@docs/archive/task-history-through-2026-11-17.md. Archive checkboxes are dated
records, not additional live work.

## Business model (2026-12-07)

- [x] Record customer, positioning and revenue-model analysis in
  @docs/64-business-model-and-customer-2026-12-07.md. Proposals only.
- [ ] Maintainer decision: run the 30-day plan in docs/64 §7 (PyPI rename,
  Health Report, 50 conversations, first audits).

## Codebase untangling (2026-12-04)

- [x] Recover the paused Claude session and review all 26 saved subagent
  transcripts. Record decisions in @docs/63-codebase-untangling-2026-12-04.md.
- [x] Reconcile the storage merge with `main`, preserve the public edit
  contracts and apply the reviewed AI and frontend fixes.
- [x] Replace brittle reader source checks and verify that the original
  reactivity regression fails the replacement test. Require async UI tests
  to finish and verify that the review writer persists its record.
- [x] Replay 238 CLI cases, 189 HTTP cases and the fixture path inventory
  against `main`. Restore the original lock order for a missing Trash copy
  and recheck the matching results.
- [x] Verify the combined branch locally. Final Python discovery ran 2,403
  tests with 13 skips on Python 3.11, 3.12, 3.13 and 3.14 (the audit and
  other test files were pruned from 2,683). All 164 headless Chromium
  scenarios passed. See @docs/06-progress-log.md for the matrix, packaging
  and smoke results.
- [x] Re-audit with fresh reviewers (two rounds) and fix what they found:
  a snapshot ordering bug, the dead batch link guard, list
  benchmark `profile`, the unbounded failed-write cleanup walk, a restore
  race, the emoji description counter, `--color` on errors and AI integer
  bounds. See @docs/63-codebase-untangling-2026-12-04.md.
- [x] Put the build and UX review records alongside the redesign plan,
  update their Markdown and HTML links, and document the handoff's tracked
  status. See @docs/redesign-build/README.md.
- [x] Restore the original loop-engineering findings in `docs/archive/` and
  index them in @docs/archive/README.md.
- [x] Audit tracked duplicates and remove the three verified local cache
  directories. Record the retention decisions in @docs/06-progress-log.md.
- [x] Run hosted Windows and macOS checks on the integration candidate: all four cross-platform jobs passed on `bf24162` ([CI run](https://github.com/udayvarmora07/jackfield/actions/runs/47658784021)).
- [x] Retain the tracked handoff, design evidence and branding working files:
  the maintainer delegated the decision on 2026-12-06 and the audit found no
  sufficient reason to delete these project records.

## Wildcard search backtracking (2026-12-03)

- [x] Make wildcard matching linear in text length (`skillsmgr/search.py`),
  with a time-bound regression test. Record:
  `docs/06-progress-log.md` → 2026-12-03.

## Redesign build (2026-11-27)

- [/] Implement the AI-in-context design from @designs/ai-in-context.md.
  The Skill page has an Edit with AI entry that opens the existing editor
  review, plus Shorten with AI, a Testing section and Second opinion on risk
  that open the existing tool in a new AI side panel with the skill chosen, all
  when AI assist is tracked. Skills (Ask AI which skill fits), Quality (Fit
  with AI) and Where agents look (Check for contradictions) open the same
  panel as a dock. Add to agent shows what changes in each agent and opens
  the AI step as a drawer in the same dialog (Round 11), as does Why didn't it
  run ("Test this description"); Profiles and Add project open the dock. The
  editor Improve with AI fills the Description field (saved with the editor's Save).
  Needs attention lists overlap pairs and an over-budget Claude Code listing under
  "Worth a look", with Ask AI to judge and Fit with AI. The panel's inline Connect form is built. The Advanced AI group is gone:
  the AI service settings sit in Settings, and Advanced shows a "Looking for the
  AI tools?" map. The old `#/advanced/ai-*` pages still open. Checked against
  the design's five rules and placement table (2026-12-10) and the gaps fixed.
  A smoke run exercised the AI web API with synthetic skills and a local
  Ollama model on 2026-12-11. Results and rejected answers are in
  @docs/06-progress-log.md. The maintainer's review remains open.
- [x] Design every remaining page on the canvas (Round 7, 2026-11-30, canvas
  v62): the 23 Advanced tool pages, the full directory, Help, Backups and
  Empty trash, light and dark. Record: `ui-progress.md` → Round 7. Not yet
  built in the web UI.
- [x] Draw the skill-level dialogs (Round 8, 2026-11-30, canvas v63): add to
  another agent, move to trash, delete permanently, restore, make these
  match, Edit with AI, why didn’t this skill run, broken copy help. Empty
  trash corrected to the library trash only. Record: `ui-progress.md` →
  Round 8. Not yet built in the web UI.
- [x] Move AI into context (Round 9, 2026-11-30, canvas v65): every AI
  feature drawn next to the feature it helps, in one side panel, and the
  Advanced AI group removed. Plan: `designs/ai-in-context.md`. Record:
  `ui-progress.md` → Round 9. Not yet built in the web UI.
- [x] Fix the canvas review findings (2026-11-30, canvas v66): four
  Claude reviews checked every board against the code; all confirmed
  findings fixed in the main screens and Rounds 7–9 (backup scope, budget
  figures, invented flows and Undo, dark links, the AI panel's layout,
  focus and steps). Three free facts in Round 9 need a read route the
  maintainer must approve (`designs/ai-in-context.md`). Record:
  `ui-progress.md` → Review fixes. Not yet built in the web UI.
- [x] Decide where Round 9's free facts come from (2026-11-30, canvas v68):
  similar skills, the overlap item and the budget item use the hygiene
  report Quality already reads; the last test result needs one read-only
  `latest` block in the existing `POST /api/validate` eval answer, with an
  out-of-date flag. Record: `ui-progress.md` → Data sources for Round 9.
- [x] Clickable wireframe of the whole design (2026-11-30):
  `designs/wireframe/jackfield-wireframe.html`, published at
  https://claude.ai/artifact/JSG6pgecRf7i2NmJvLzH2z. Every page, dialog
  and AI step, with notes per screen, an AI on/off switch, phone width and
  six guided demo tours. Record: `ui-progress.md` → Wireframe.
- [x] Rebuild the wireframe from the finalized boards (2026-11-30): each
  screen now runs its own canvas board (`designs/wireframe/build.mjs`), so it
  looks exactly as on the canvas, with an optional Lo-fi switch; 208 desktop
  states match their boards in every box, colour and font (`compare.cjs`),
  and `check.cjs` clicks through every view, state and tour.
  Record: `ui-progress.md` → Wireframe; method in `designs/wireframe/README.md`.

Spec: @docs/61-redesign-build-spec-2026-11-27.md (detail in
`docs/redesign-build/`). Phases land on `main` green, one at a time.

- [x] Write the build spec from design system v13, canvas v58
  (`designs/final/`) and the briefs, checked against the current code.
- [x] Blocking questions Q1, Q3, Q4 and Q8 decided (recommended answers,
  2026-11-27); design sources committed.
- [x] Refresh `project-status.md` and `project-status.html` against the approved
  design sources and build spec (2026-11-27). The latest board points to
  Phase 3, starting with the Skill page.
- [x] Apply the fix-now changes in @docs/62-redesign-review-2026-11-28.md:
  disclosure chevrons, first launch, classic-view redirects, Doctor and Why
  findings, and feedback scoped to the current visit.
- [x] Apply the before-launch review fixes to the shipped screens and record
  what could be reproduced in @docs/62-redesign-review-2026-11-28.md.
- [x] Restore the browser smoke checks on the Paper Skills table.
- [x] Restore the selected-copy tools under Advanced and verify linked-copy
  guards, tag and profile changes, and reviewed removal with Undo.
- [x] Keep confirmations through navigation triggered by their own actions.
- [x] Fix the remaining Paper recovery, copy and layout findings. Record the
  follow-up decisions and coverage in @docs/62-redesign-review-2026-11-28.md.
- [x] Polish Advanced Skill copies wording, duplicate-profile feedback and phone targets, including the review dialog. Five focused comparison runs under CPU load passed; the earlier full-suite attempt was interrupted after a unittest process encountered malformed inherited Git configuration.
- [x] Fix the intermittent "Copy comparison … recovers after a read failure"
  e2e failure: Retry joined an earlier in-flight failing read. Retry now reads
  afresh in `ensureBodies` and `Domain.api` (2026-11-28).
- [x] Name each project folder in Advanced. Skill copies and the other
  Advanced tools list project folders one by one, so each keeps its folder
  name ("This project · .claude"); the Paper screens keep one "This project".
- [ ] Maintainer review of S9. Confirm any future change to the approved page
  widths during design acceptance.
- [x] Q12 closed (2026-12-11): the centred confirmation matches board TA-05, and Skill copies now offers Undo.
- [ ] Remaining open questions Q6, Q9 and Q11 in
  @docs/redesign-build/09-open-questions-and-risks.md. The maintainer
  deferred Q7, the public design-system artifact rename, on 2026-12-11.
  Q9 source preparation verified the tracked v58 boards, briefs and Phase 0
  design-system imports. A separate private preview mounted all 50 v58
  boards using the archived canvas runtime and bundled fonts. Some
  interactions still need verification with the runtime from the approved
  export. The full v13 export and final handoff remain open.
- [x] Phase 0 implementation and local checks · Foundations: tokens pipeline, `system.css`, fonts + OFL, logo,
  agent marks, rewritten token gate, `var()` reference test, `DESIGN.md`; the
  whole app changes look in one commit.
- [x] Integrate Phase 0 and verify CI before Phase 1. Commit `c3087ec` passed
  all 17 GitHub CI jobs. See @docs/redesign-build/build-progress.md.
- [x] Phase 1 implementation · Shell: router + legacy redirects, `state.js`, header and tab
  bar, Undo bar, notices, search and palette (S12), Not found (S13).
- [x] Verify Phase 1 locally on Python 3.11–3.14 and Chromium. See @docs/redesign-build/build-progress.md.
- [x] Integrate Phase 1 and verify CI before starting Phase 2. Commit
  `72401c7` passed all 17 jobs. See @docs/redesign-build/build-progress.md.
- [x] Phase 2 · Hero: Skills table S1 + side panel S2 with square states,
  first launch, tracking doorways and guarded Undo. Local review against the
  Claude canvas and design-system exports is recorded in @docs/redesign-build/build-progress.md.
- [x] Apply the four-artifact review corrections to shipped behavior, including
  status evidence, tracking revisions and recovery, copy previews, tablet
  focus, Undo timing, the small favicon and acceptance coverage.
- [x] Phase 3 · Everyday jobs. The Skill page, Editor, New skill and diagnosis
  screens are implemented. The Skill page now reads the selected
  folder’s live document and shows file and listing estimates. The Editor
  now saves to empty writable places with guarded Undo. The maintainer
  approved the Editor, and commit `614bc4b` passed all 17 GitHub CI jobs.
  See @docs/redesign-build/build-progress.md.
- [x] Phase 4 · Upkeep: S7 Needs attention and S8 Trash & backups approved.
  Trash & backups uses a merged Trash list, library archives and checked
  archive previews. Commit `382364b` passed all 17 GitHub CI jobs.
- [x] Phase 5 · Advanced, Settings and What to track shipped. The
  remaining S9 maintainer review is tracked above.
- [x] Phase 6 · Phone layouts. Q10 sets the 600px cut-over. Skills row
  sheets, sticky draft actions and phone confirmations are covered by the
  browser scenarios. See @docs/62-redesign-review-2026-11-28.md.
- [x] Large-text phone check. One e2e scenario audits twelve routes at
  320px with large text in both themes.
- [x] Faster local test runs. `tools/parallel_tests.py` shards the unit
  suite (about 3x sooner); the e2e script stays sequential.
- [x] Phase 6 review follow-ups. Breakpoint contract test now scans every
  width query; e2e gaps from the review are covered; records corrected.
- [x] Expand @AGENTS.md guidance on research, reasoning from several
  perspectives and using local and open-source tools.
- [x] Phase 7 · Remove the old UI code and aliases; rewrite web UI docs.
  All 17 [GitHub CI jobs](https://github.com/udayvarmora07/jackfield/actions/runs/46288249862)
  passed on `140e988`.
  The end-to-end runner can collect CSS rule usage and computed styles. The
  canonical-token pass removes 52 aliases, and the CSS gate rejects their return.
  The retired Sync map is removed. Saved links still open the Skills table.
  The retired Skills shelf is removed. Saved searches still carry their query.
  The retired Home screen and its helpers are removed. Root and Home bookmarks open Skills.
  The stylesheet pass removes 289 unused selector blocks and records the retained rules.
  Doctor's guidance names the Skills table in the CLI and the web UI Quality screen.
  The What to track form no longer mentions the Sync map (Phase 7 review, 2026-11-30).
  Review follow-ups: stronger alias gate, 80 more unreachable CSS blocks removed, shard timeout, Firefox coverage refusal.
  The docs describe the four shipped places, with three synthetic Skills table screenshots.
- [/] Phase 8 · Acceptance: ladder, accessibility, visual check against the
  boards, maintainer's 20-minute test, `/ux-review`.
  [Review and walkthrough](docs/redesign-build/ux-review.md) records the keyboard Undo fix,
  the New skill retry fix, design differences and open acceptance checks.
  New skill also rechecks a failed destination if its configured folder moves.
  The browser runner allows fifteen minutes for the complete suite.
  The follow-up adds keyboard focus fixes for tracking, comparison and the
  first-launch welcome, plus the phone Undo bar width correction.
  The editor retains keyboard focus during Save and restores the reader
  heading after Save and Undo. The palette ranks direct skill matches first
  and keeps the full matching count.
  F5 now has headed Ctrl+R evidence for Cancel, reload and unchanged file
  bytes. An automated native-dialog regression passed in Chromium and Firefox.
  What to track distinguishes a stale revision, an unconfirmed write and
  a confirmed save with a failed table refresh. Reload reads the current
  tracking settings before another change can be sent.
  Add agent and Add project explain why Add is unavailable. A failed folder
  check can be rerun with the same path.
  The backup preview explains what Replace does before Load and keeps an
  archive selected if its preview could not be read.
  The Round 7 review paired the directory, Install, Skill copies, Quality,
  Connection, Shorten, shortcuts and backup states with the running app.
  The remaining tool routes were opened at desktop and phone widths, and
  the Empty trash confirmation was cancelled against a disposable entry.
  The Open Connection link uses the filled button's text color. Changing
  the registry source or Install tab discards the earlier review and trust.
  The combined patch passed all 160 Chromium scenarios in CSS coverage mode,
  Python 3.12 discovery and both smokes against `24d3e8c`. Clean package
  installs passed during Round 7. The tracking recovery checkpoint also
  passed Python 3.11–3.14 against that base. Headed zoom passed in the earlier
  acceptance run.
  Matched visual samples now include the four A15/D15 panel states, the
  Different item, the unsaved TDD draft and a switched-off AI tool.
  Six What to track states, five add-form states, four Skills states, the
  `code` palette and a structural tool comparison were paired with their
  boards at the four widths in both themes. The review records the
  remaining design differences and the limits of the tool comparison.
  The populated Skill reader was paired with A04/D04 at all four widths
  in both themes. The Read copy label now stays beside a long selector.
  Replacement review follows the exact pair chosen in the reader and
  returns focus to its opener.
  F8 Refresh was also exercised by keyboard at 1440 and 390 px in both
  themes, with the updated row, focus return and file bytes checked.
  The configured Connection form was paired with TA-09/TD-09 at all four
  widths in both themes. Saved configuration now has its own status, and
  connection success follows an explicit successful test.
  Shorten a skill was paired with TA-18/TD-18 using a scripted model
  response. Send now requires a fresh preview of the selected copy and
  model destination.
  Orca completed the F2 and T1 Linux speech spot checks with a dummy
  output module. Q13 and the maintainer's acceptance walkthrough remain open.

## Test workflow follow-up (2026-11-29)

- [x] Verify exact test IDs for local shards under each selected interpreter
  and add a manual Windows timing comparison that keeps full discovery.
- [x] Shorten idle shutdown in shared HTTP test fixtures and verify the same
  113 tests before and after.
- [x] Make computed-style runs reproducible across fresh browser fixtures.
  Two Chromium runs passed all 146 scenarios and matched all 872 snapshots.

## Jackfield name and brand mark (2026-11-26)

- [x] Naming research and scoring; owner shortlist; Jackfield recommended.
- [x] Logo kit for the chosen mark (B7 Quiet soft J) in `branding/jackfield/kit/`.
- [x] New mark wired into `skillsmgr/webui/logo.svg` (favicon, README) and the
  header mark in `index.html` / `styles.css`.
- [x] Rename user-facing names to Jackfield: `jackfield` CLI (alias
  `skills-mgr`), web UI, docs, management skill, `JACKFIELD_*` variables with
  legacy fallback, new installs in `~/.local/share/jackfield` (an existing
  `skills-manager` library used in place).
- [x] GitHub repository renamed to `udayvarmora07/jackfield` (old URLs redirect);
  checkout moved to `~/jackfield` with `~/skills-manager` left as a symlink and
  all worktrees repaired (2026-11-27).
- [ ] At the next release: publish as `sneck` on PyPI (superseded the
  `jackfield` plan of 2026-11-30 on 2026-12-22). The installers, verifiers and
  upgrade check already handle the old and new distribution names; the owner
  adds the trusted publishers, and a final `skill-control-plane` release that
  only depends on `sneck` follows. See `branding/sneck/RELEASE-STEPS.md`.
  The Linux rehearsal with the published 1.0.2 wheel and private 1.1.0
  replacement and pointer wheels confirmed that ordinary upgrades through
  pip and pipx can leave broken commands behind a successful exit. An
  unpinned `uv tool upgrade` removed the old tool and returned an error.
  Installing Jackfield after explicitly uninstalling the old distribution
  worked in the tested environments. Decide how existing users will migrate
  before publishing the pointer. [Rehearsal results](docs/06-progress-log.md#2026-11-30--real-wheel-distribution-rename-rehearsal)
- [x] Seven-day session audit, cleanup of merged worktrees/branches (tips kept
  in `refs/wip/branches/*`) and suite isolation from the checkout's own
  project skills (2026-11-27; see the progress log).
- [x] Brand working files in `branding/jackfield/` and `project-status.md`
  committed (2026-11-27). The later Phase 5 commit `3c67c42` added `handoff/`
  following the maintainer's 2026-11-28 push request. Its refresh remains Q9.
- [x] Preliminary trademark (USPTO/EUIPO) and domain check for "Jackfield".
  [Release brand check](branding/jackfield/release-brand-check.md) records
  **IP JACKFIELD** in software-related classes in both registers. A legal
  assessment of the name remains a release decision.

## Agent tracking (2026-11-26)

Approved design: `design-brief.md` / `ux-brief.md` "Feature: Agent tracking"
(flows T1–T9, screens S14–S19, signed-off backend contract), canvas rows
`ATA-01`…`ATA-09` / `ATD-01`…`ATD-09` (version 52).

- [x] Backend per the contract: `skillsmgr/tracking.py` owns
  `<data>/tracking.json` (atomic, 0600, revision-checked, broken file copied
  aside); `GET`/`PUT /api/tracking` (409 when stale) and
  `POST /api/tracking/check-folder`. Web-only scope overlay
  (`context.SCOPE_OVERLAY`) so every existing route filters or refuses on the
  server; CLI and `--scope` unchanged. `tests/test_tracking.py`.
- [x] Web UI, mapped onto the shipped UI (option A, chosen by the
  maintainer: "A: fit shipped UI"): What to track (`#/settings/tracking`), Add
  other agent / Edit, Add project folder; Sync map column ▾ menus with the
  confirm in its side panel; Skills project picker, Manage agents, Found-agent,
  broken-file and missing-project notices, "No agents are tracked." empty
  state; Tools hides switched-off groups (Settings stays), a switched-off tool
  page offers Turn it on, Tools → Settings gets a "What to track" row; command
  palette entries. Every change saves at once with Undo; stop-tracking confirms
  show the mini table preview and "Nothing on disk changes".
- [x] Browser e2e (`tools/e2e_v2`): stop tracking with Undo (Sync map menu and
  panel confirm), add a custom agent with live folder checks, then Remove it
  with its folder unchanged; What to track pages join the width/theme overflow
  sweep.

## Project-local AI Tooltip skills (2026-11-24)

- [x] Install `uxui-workflow` and the 12 skills from `ai-tooltip-skill-set` in
  `.agents/skills/` for Codex and compatible agents, and `.claude/skills/` for
  Claude Code. Retain upstream supporting files and MIT notices.

## One interface, desktop-first UI pass (2026-11-23)

- [x] Repeat the audit on 2026-11-24. Keep Sync map actions within their side
  panel and dismiss idle dialogs from the previous page on browser navigation.
- [x] Clarify first-run and filtered states, keep reader
  comparisons available at laptop and narrow widths, make the editor toolbar
  and save controls easier to use, and expose the command palette in the header.
- [x] Fix stale reader history and global search filters, shortcut handling on
  focused controls, and AI estimate callbacks that outlive their input values.
  Align Trigger test choices with simulation eligibility.
- [x] Remove the classic interface (`webui/index.html`, `app.js`, `styles.css`,
  `tools/e2e_classic`, 131 classic-only tests); move the interface out of
  `webui/v2/` so it is served at `/`; `/v2/` and `/classic/` redirect (307).
- [x] Replace the cream, serif and terracotta look with the documented
  `DESIGN.md` system (cool bone ground, IBM Plex Sans + Plex Mono identifiers,
  one teal signal ink, cool dark palette); rewrite `DESIGN.md` and port
  `check_design_tokens.py` to the current tokens.
- [x] Desktop-first layout fixes from two audits and seven five-pass screenshot
  reports (182 captures at 1366/1440/1920, dark, 390): Home agent cards, Skills header above
  the 768px fold, reader title and description fold, Sync map at 1280px,
  Recovery grid, Tools frame and sidebar, Quality paging, filterable copy
  pickers, command palette, header search results, disabled buttons, focus and
  current-tab states, AI-off pages, copy fixes.
- [x] Port the browser harness and E2E contracts to the root interface. Recover
  the interrupted dark and laptop reviews and verify the missing Help, diagnosis
  and add-to-agent states.
- [x] Fix dark-mode selections, multiline creation fields, concealed copy
  paths, narrow-window Tools navigation and Quality disclosures. Restore install
  preview evidence and guard against duplicate workspace inspection requests.
- [x] Run Porting notes and Explain risk findings without a connected model.
  Bind explicit model sends to the previewed prompt and destination.

## Skill Markdown reader (2026-11-23)

- [x] Use one offline Markdown renderer for both skill readers and editor
  previews. Display structured tables and nested content, and give wide tables
  a keyboard accessible scroll region.
- [x] Preserve each reader's link policy, keep HTML and images inert, and cover
  formatting, comparison highlights, and the vendored files with regressions.

## AI authoring and skill lifecycle research (2026-11-22)

- [x] Review public user reports, comparable products, evaluation research, and
  current AI code. Record the recommended authoring and testing sequence and
  later maintenance options in @docs/58-ai-authoring-and-skill-lifecycle-research-2026-11-22.md.
- [x] Integrate AI drafting and text editing into the v2 create and edit entry
  points. Bind confirmed requests to the previewed inputs and model destination,
  and use exact-copy source review and snapshots for edits.
- [x] Compare reviewed versions and optionally a second model. Connect a failed
  request to discovery checks, simulation, saved regression cases and edit review.
- [x] Surface AI maintenance from the reader, compare upstream candidates and
  explain Sync map and Inbox excerpts. Let users download comparison evidence.
- [ ] Extend attended native-agent validation beyond the existing evidence and
  verify support before adding more native trace formats. See the gated fidelity
  study below. The research report also tracks capture automation, executable
  bundles, and managed publishing as separate follow-ons.
  Discovery (not triggering) is now checked offline for four installed agents:
  `tools/native_discovery.py`, results in @docs/41-ai-fidelity-study-2026-11-09.md.

## AI across every feature: second research pass (2026-11-22)

- [x] Research user demand, competitors, literature and AI UX patterns beyond
  the shipped authoring flow. Map every product surface to current and proposed
  AI support in @docs/59-ai-everywhere-research-2026-11-22.md.
- [x] Slice 1: repeated trials with paired lift, a 95% bootstrap interval and
  an inconclusive verdict for AI evals and current-vs-proposed comparisons;
  token-regression and non-discriminating-assertion flags; per-hunk accept for
  AI edits (`/api/ai/edit-select`); AI provenance on Recovery snapshots. AI
  evals had no CLI command, so no CLI flag was needed.
- [x] Run a three-round research loop across Reddit, X, YouTube, GitHub, HN,
  Bilibili, V2EX, Quora, Instagram, products and literature, fact-check 30
  claims, and consolidate proposals G1–G15 in
  @docs/60-ai-features-research-loop-2026-11-22.md.
- [x] Slice 2, approved 2026-11-22: `ai ablate` (G1: remove a skill or
  section, replay saved cases, propose removal when not worse, staged review or
  demotion ladder), `ai conflicts` (G2: heuristic contradiction candidates
  between instruction files and skills, optional AI judge with file quotes),
  and per-skill description cuts for Claude Code and Codex in the listing
  report (G3). v2 tool pages "Does it earn its place?" and "Contradiction check".
- [ ] Remaining approval items: `ai health` and `ai recheck`, new agent scopes,
  team-export scope, and per-excerpt consent for sending transcript content to a
  model.
- [x] Round 4 research through the user's own browser (Reddit, X, Instagram,
  Quora), reports 15–17 in @docs/research/2026-11-22-ai-loop/.
- [x] Literature deep dive (report 18). Applied: cases-only bootstrap,
  minimum detectable effect, `untested` ablation decision, two-order judge.
- [x] Literature batch 2: thin-description flags in the listing report,
  `ai ablate --placebo`, directive density and stale project references in
  `ai conflicts`.
- [x] Literature batch 3: held-out gap and selection note for description
  rewrites, `--votes 3` for the contradiction judge, reason counts per
  instruction file, conditional and prohibitive wording counts, and
  planted-instruction tests for the judge.
- [x] Resume batch 3 QA and cover the confirmed regressions in ablation
  statistics and history, Markdown section and directive parsing, Windows
  source labels, model response validation, and held-out rewrite evidence.
- [x] Add action assertions to offline eval imports. Grade the first tool
  call, tool presence and absence against a supplied complete observation.
  Keep missing traces out of pass rates. See @docs/03-cli-surface.md.
- [ ] Remaining literature proposals in @docs/60-ai-features-research-loop-2026-11-22.md
  "Round 4": real-runtime trigger checks and a predictive-value estimate for
  the contradiction judge.
  The contradiction-judge harness prepares a blind review packet and scores
  independent labels. The estimate still needs independently reviewed evidence.

## V2 Tools, Quality and Recovery usability (2026-11-21)

- [x] Audit the existing layouts with agent-browser and agent-desktop. Consult
  Awwwards, Godly/Recent Design and Inspo MCP references.
- [x] Add a searchable tool directory and a visible All tools link at narrow
  widths. Keep the grouped desktop sidebar.
- [x] Add keyboard-accessible section shortcuts in Quality and Recovery,
  clarify backup modes, and cover tool search and shortcut focus in browser tests.
- [x] Complete the deeper product and gallery reference study with rationale,
  live walkthroughs, current v2 measurements and proposed usability tasks.
  See @docs/55-v2-ui-reference-study-2026-11-21.md.
- [x] Build and verify an editable reference board in a tool that opens local
  files without account authentication.
- [x] Reopen the reference selection after feedback. Screen new live products
  and reference libraries, walk through shortlisted tasks, verify frontend
  source on GitHub, and deliver a revised editable board.
  See @docs/56-v2-reference-selection-loop-2026-11-21.md.
- [x] Inspect anonymous Mobbin collections and free resources, test two
  open-source diff demos at phone widths, and update the shortlist for
  exact-copy comparison and recovery evidence. Verify the editable Draw.io
  board opens without an account.
  See @docs/57-v2-mobbin-and-comparison-references-2026-11-21.md.
- [x] Apply the reference research to v2. Carry a name search into Sync map,
  compare exact document copies at desktop and phone widths, and review the
  saved folder before restoring an agent trash entry. See @docs/08-web-ui.md.

## Claude Code recovery hardening handoff (2026-11-20)

- [x] Complete forced-Sync companion preservation and show affected v2 Inbox
  targets before overwrite. Report exact Recovery and retained backup paths.
- [x] Add CLI-only transcript consent, cached aggregate reports and manual
  refresh for supported structured agent events.
- [x] Validate cached usage summaries and day buckets before using them as
  archive evidence. Keep valid counts visible when only a scan summary is damaged.
- [x] Read project locks v1/v2, verify installed trees offline, and support
  reviewed v2 writes and guarded undo.
- [x] Add native project CLI preview/apply/undo for supported JSON settings,
  and read-only Codex launch and Command Code patch handoffs.
- [x] Add lifecycle evidence and reversible pins.
- [x] Keep pin undo recoverable after interrupted replacement, and refuse
  stale receipts and damaged preimages.
- [x] Recover interrupted native settings and project lock replacements
  through existing undo commands with exact file checks.
- [x] Honor project lockfile write protection during apply and undo.
- [x] Report primary document modification evidence in `archive candidates`
  using one UTC date window for modifications and cached usage events.
- [x] Add reviewed, explicit archive apply and restore for one manager-library
  copy. Staleness-based selection remains unavailable pending independent
  evidence of continuous coverage, consumers, edits and installs.
- [x] Show pins from every equivalent scope when the archive preview coalesces
  copies under a shared root.
- [x] Make opted-in usage reflect persisted OpenCode 2.3.2 activations, report
  the requested UTC date window, and recover from interrupted bounded scans.
- [x] Read OpenCode's configured database and explicit activations, keep cached
  evidence tied to its consented root, and show documented reader gaps in
  archive previews.
- [x] Report incomplete inventory, shared roots and project reader hints in
  archive previews. Distinguish name-matched usage from document activity.
- [x] Include project Gemini and Command Code folders in scoped inventory,
  Workspaces and archive previews, with grouped Command Code discovery.
- [x] Observe standalone Gemini documents in read-only discovery and surface
  their presence in archive inventory diagnostics.
- [x] Preserve grouped and recursive archive inventory across shared roots,
  including project aliases. Report relative folders, partial observations of
  unaddressable skill names, and reader hints from selected root aliases.
- [x] Add developer HTTP regression contracts and a shared JUnit failure
  summary for Hurl and exported Keploy reports.
- [x] Run hash-pinned Hurl contracts in CI, verify scoped Recovery preserves
  unrelated trash, and retain actionable JUnit failure reports.
- [x] Pin the Hurl job to an Ubuntu image that provides its libxml2 runtime
  and check binary startup before running the HTTP contracts.
- [x] Compare portable backup timestamps on Windows and close legacy
  installer metadata before PowerShell uninstalls the environment.
- [x] Verify the native open-source Keploy export against a synthetic saved
  run, including the cgroup startup warning before JUnit XML.
- [x] Rehearse the upgrade from published 1.0.2 and restore its full backup
  into the 1.1.0 candidate using synthetic active, disabled and trashed skills.
- [x] Automate the pinned-wheel upgrade, full restore and downgrade rehearsal
  on the release artifacts. Add a manual cross-platform build and verification
  run, with publishing gated by a matching version tag.
- [x] Use the resolved Python interpreter to bootstrap clean installs in both
  release verifiers when Python is invoked through a launcher symlink.
- [x] Guard POSIX installer upgrade and uninstall with virtual environment
  ownership checks. Preserve foreign launchers and existing environments.
- [x] Guard Windows installer upgrade and uninstall with ownership checks.
  Preserve linked prefixes and unmarked custom environments, and exercise
  those checks under Windows PowerShell 5.1 in the hosted workflow.
- [x] Make the README quickstart start with a read-only inventory and use a
  temporary manager library for recovery practice. Resolve repository links
  and images from PyPI and check them in the documentation gate.
- [x] Protect managed consent and recovery receipts from backup destinations.
  Use the checked output directory if its symlink changes during export.
- [x] Refuse to publish a backup when a concurrent Trash or Restore action
  changes the inventory or a supporting file changes during capture.
- [x] Surface a retryable backup conflict in v2 and classic Recovery and
  verify a retry downloads the full archive.
- [x] Verify recorded skill checksums before a full restore can replace
  library, trash, templates or catalog data.
- [x] Refuse to publish slim or full backups when a supporting folder cannot
  be read during capture or verification. Preserve the previous archive.
- [x] Record the 1.1.0 candidate's hosted macOS and Windows rehearsal results.
  Both runners installed the exact wheel and source distribution, upgraded
  from 1.0.2, restored its full backup, and reopened the original library
  after reinstalling 1.0.2.
  [Hosted rehearsal](https://github.com/udayvarmora07/skills-manager/actions/runs/44903486924)
- [x] Resume budgeted JSONL refreshes across an unfinished append and retain
  partial coverage when a record was skipped.
- [x] Count the complete records that fit each bounded JSONL refresh. Keep
  evidence from interrupted OpenCode reads and scan newly inserted rows first.
- [x] Read JSONL session files larger than one refresh can handle, keeping
  oversized records skipped when their tails fall in later refreshes and
  applying the same budget when an agent selection is repeated.
- [x] Resume capped text-transcript walks across projects and retain files
  already counted when discovery reaches its deadline.
- [x] Rotate the starting agent after a refresh exhausts the shared budget
  and preserve the saved position of agents deferred to the next refresh.
- [x] Close AI provider and registry HTTP error responses before returning
  an error or retrying.
- [x] Validate links to repository Markdown when the documentation checker
  cannot use Git, with coverage for links through external symlinks.
- [x] Connect native settings previews to optional off lists in manager-saved
  profiles while keeping the browser enable-only action separate.

See @docs/54-usage-lifecycle-lock-native-profiles-2026-11-20.md.

## Sync map and Recovery continuation (2026-11-20)

- [x] Add a Sync map review filter that combines with name search and covers
  differing, unreadable, duplicate and uninspected copies in displayed scopes.
- [x] Clear repair selections when opening another copy, including in the
  same scope. Count only currently eligible selections in the sync action.
- [x] Restore exact global trash entries from both interfaces and Undo.
  Separate scoped restore of a skill named `purge` from emptying global trash.
- [x] Discard superseded v2 history, trash and catalog responses.
- [x] Finish the current-tree verification ladder and record the results in
  @docs/06-progress-log.md.
- [x] Correct the Windows lockfile mode, binary-read and Codex usage failures
  seen in GitHub CI, and cover the Chrome profile cleanup race. Both Windows
  runners passed on `80f1dd8`.
- [x] Replay the full v2 suite in Firefox and enable repeatable Firefox runs
  for the classic suite. Verify classic in both browser engines.
- [x] Capture and label seven screenshots from the current v2 build with
  synthetic skills. Package them for review before external use.
- [x] Verify fresh Recovery addresses for same-second removals in global and
  agent trash, including restores from older builds' timestamped directories.
- [x] Verify that global Recovery rolls back the selected trash tree when
  its index/history transaction fails.
- [x] Accept trash paths returned through a linked global trash folder, and
  make restore and rollback work across volumes (EXDEV: copy, verify, retire
  the original; withdraw the copy and keep the original if retiring fails).
- [x] Agent-scope Recovery restores across volumes with the same staged,
  verified copy; the global default restore follows trash stamp and serial
  rather than directory mtime; a trash entry that vanishes mid-selection is
  skipped instead of escaping as a raw error.
- [x] `POST /api/trash/purge` empties the trash only as a bare request; a JSON
  body or `scope`/`snapshot` parameter makes it a restore of `purge`.
- [x] Roll back full-backup trash, templates and catalog metadata when a file
  fails to install, a rename is interrupted, or trash index reconciliation
  fails. Keep blocked rollback copies across retries.
- [x] Restore the catalog metadata file without replacing companion files.
- [x] Keep original skill folders through a blocked import rollback, index
  resync and retry. Refuse forced imports through a linked alias.
- [x] Restore larger TAR backups, validate their import budgets before
  publication, and restore large template sets with a fixed lock count.
- [x] Export hardlinked companion bytes and omit install evidence. Read
  legacy archives whose valid full-tree hashes included that evidence.
- [x] Prevent concurrent default backups from overwriting each other. Detect
  file and directory collisions and Windows filename aliases before extraction.
- [x] Preserve the previous backup when a skill disappears or its primary
  document cannot be restored. Refuse output paths in managed data and
  report metadata decoding errors before installing archive contents.
- [x] Preflight incompatible full-import destinations before replacing skills.
  Roll back a skill and its index row when import history cannot be written.
- [x] Show full archive import results and skip reasons in both interfaces.
- [x] Preserve active skills when full archive metadata restoration fails.
  Reject duplicate trash and template entries in an archive manifest.
- [x] Remove three timing races from the suite (fidelity descendant state,
  simulator timeout, skill CI recipe signal before trap) and make the
  corrupt-artifact package test check its reason on both archive readers.

## All-scope list request speed (2026-11-19)

- [x] Profile `GET /api/skills?scope=all&body=0` on 1,000 and 10,000-record
  synthetic fixtures; land only measured, behavior-preserving changes with a
  pinned equivalence test; reject gzip with evidence
  (@docs/52-list-request-performance-2026-11-19.md).

## Size, performance and Rust assessment (2026-11-17)

- [x] Research current primary sources and inspect this app using agent-reach,
  OpenCLI, OpenCLI Browser and Vercel agent-browser, as requested.
- [x] Measure package/runtime size and representative startup, scan and hygiene
  workloads; separate application bytes from shared interpreter/browser costs.
- [x] Keep only verified size/performance improvements with unchanged behavior:
  deduplicate identical font resources and test one-request Doctor scan reuse.
- [x] Record a source-backed Rust/native/hybrid/full-rewrite decision, including
  portability, security, maintenance, rollout and measured limitations.

The maintainer permits a stack/language migration if research justifies it.
Research does not itself select or ship a replacement. No skill data or native
consumer configuration may be sacrificed for a timing or package-size claim.

Verified outcome: the clean wheel is 14.32% smaller (1,069,942 → 916,682
bytes). Three paired synthetic warm-cache CLI samples show median reductions
of 18.7% at 1,000 skills and 25.6% at 10,000 for single-agent Doctor/hygiene.
All 2,172 tests pass on each supported Python version, both smokes and artifact
install probes pass. Rust/full migration remains an evidence-gated future
option; the assessment recommends the optimized Python/Vue shipping reference.
No language/framework/schema/runtime dependency changed. Full evidence:
@docs/50-rust-size-and-performance-assessment-2026-11-17.md.

## Second five-task continuation (2026-11-17)

- [x] Observe grouped personal Claude skill folders without asserting native discovery.
- [x] Observe supplied-project Codex skill declarations without applying native state.
- [x] Separate plugin manual-only intent from historical invocation compatibility reports.
- [x] Report lock-name collisions and unverified source-path declarations.
- [x] Archive completed tracker/progress history losslessly and preserve the open queue.

Verification, commit and normal push to `main` are authorized. No new CLI
command, Store method, schema or runtime dependency is planned. Native sessions,
human sign-offs, owner decisions and publication retain their separate gates.

Verification: 2,164 tests pass on each Python 3.11–3.14, with optional skips
of 5/5/5/4 respectively; both smokes, repository gates and exact package/install
probes pass. All 235 original task/progress sections survive byte-for-byte in
either their original file or indexed archives. Normal main integration is
authorized. The original 15 gated/deferred entries remain open.

## Additional maintainer request (2026-11-17)

- [x] Record research-first tool/setup authorization and Terra/Luna subagent
  preferences in `AGENTS.md`, preserving specific product and release gates.

## Continuation (2026-11-18)

- [x] Recheck the public release status and the cancelled macOS CI leg.
- [x] Exercise v2 in Firefox and retain a repeatable browser runner.
- [x] Report the presence of regular APM project manifests and locks in v2 Quality.
- [x] Verify OpenCode skill-load evidence with a synthetic local provider.
- [x] Capture dated local screenshots for the design-partner pilot review.
- [x] Stabilize the subprocess cleanup and browser sync/Undo assertions.
- [x] Recover and publish the original attested `v1.0.2` wheel and sdist.
- [x] Verify both public artifacts and a clean PyPI install, then remove the
  one-time recovery workflow.

Evidence and remaining decisions are recorded in @docs/06-progress-log.md.

## Agent context hygiene (2026-11-18)

- [x] Verify the research behind the video and record its limits.
- [x] Share task-scoping and context rules between Codex and Claude Code.
- [x] Add an evidence-only context sweep with explicit invocation.
- [x] Verify and correct stale guidance in the current session entry points.

## Autonomous review and improvement loops (2026-11-19)

The maintainer asked for an in-depth review, then repeated improve/evaluate
loops while away. Locked constraints and ASK gates still apply; items that
need a decision are listed under "Open for the maintainer" instead of being
done.

- [x] Loop 1 — review: backend, web security boundary, v2 UI (live), lint.
- [x] v2 nav: fade the tab strip only while tabs are actually clipped.
- [x] v2 skill page: library-only skills say "only in your library", not "in 0 places".
- [x] v2 Markdown: a link address with parentheses is shown whole.
- [x] Static gate: Ruff selects all of pyflakes (`F`); 40 dead imports/variables removed.
- [x] Remove unreferenced prototype/design-concept folders and generated build output.
- [x] Loop 2 — evaluate as a user with Lighthouse and axe-core (agent-browser `a11y`).
- [x] v2: turned-off cards keep AA contrast (dashed edge, muted tokens; no opacity).
- [x] v2: Claude/Gemini badge fills darkened to clear 4.5:1 under white initials; test added.
- [x] Every v2 page passes axe WCAG 2.2 AA in light and dark; Lighthouse a11y 100.
- [x] Brand: hand-drawn SVG mark (a skill page carrying a switch), v2 favicon,
  theme-token header mark and README logo; flat palette, no gradients or glyph tropes.
- [x] Loop 3 — phone width (375 px): no horizontal overflow on any v2 route.
- [x] Loop 3 — read-only REST fuzz: 3,528 malformed GET requests, zero 5xx.
- [x] Classic: the first-scan root list is a focusable, named scroll region (axe clean).
- [x] v2: text fields show the same 2 px focus outline as every other control.
- [x] Logo restart (owner rejected the page-and-switch mark): researched studio
  process and 2024–26 clichés, installed the vetted MIT `logo-designer` skill,
  drew five concepts in parallel, chose "the switchboard" by scale, 1-bit and
  distinctiveness tests; applied to favicon, header and README.
- [x] Real agent marks (Claude Code, Codex, Cursor, Gemini, OpenCode) replace
  initials badges across v2, vendored from Simple Icons (CC0) and theSVG (MIT);
  Command Code and the shared folder keep badges (no open mark exists).
- [x] Scope label "Opencode" corrected to the project's own "OpenCode".
- [x] Missing marks filled: Command Code's official ⌘ symbol and the Agent Skills
  hexagon (both from the Apache-2.0 agentskills/agentskills repo), and the
  Skills Manager mark for "Your library"; README shows the agent row.
- [x] v2: keyboard-shortcut help ("?") is reachable at tablet widths (601–900 px).
- [x] CLI: typo hints for commands (all supported Pythons) and library skill names.
- [x] Security review (subagent, each finding reproduced, then fixed):
  environment API keys follow only the provider's default endpoint (operator
  opt-in `SKILLS_MANAGER_AI_ENV_KEY_ENDPOINT`); `untrusted_block` labels and
  case-variant tags cannot end the data region; source manifests and tree
  hashes are size-bounded and skip FIFOs; `validate --path` output sanitized;
  `git_fetch` pins `--upload-pack` and the pager.
- [x] `git_fetch` refuses a credential helper set by the repository's own config
  (`git config --show-scope`: local/worktree, includes too); global and system
  helpers keep working (2026-11-20).
- [x] v2 bug review (subagent, each finding verified): Ctrl+S save guard,
  dialog Escape/Tab trap after a click, stale-response guards for refresh and
  skill history, history reload after changes, Test connection keeps unsaved
  AI settings, visible plurals.
- [x] v2 follow-ups: "Compare with" shows the copy being compared; a failed
  re-read is announced on every page; a new import clears the old result; the
  command palette does nothing while busy.
- [x] Merged PR #22: full suite on ubuntu/macOS/Windows plus a headless-Chrome
  e2e job; fixes macOS temp-dir symlinks, Windows fchmod/replace/ordering/
  directory identity.
- [x] v2 interface pass (2026-11-20): type-scale tokens (Large text now scales
  everything), spacing rhythm, axe 0 violations, Home layout, copy (docs/06).
- [x] Resolved design-study proposals. Retain existing type sizes and solid
  palette tokens. The 13 px/500 trial saved no toolbar height or wrapping at
  the measured widths. Corrected skill-reader label contrast and recorded
  the comparison in @docs/53-apm-and-interface-decisions-2026-11-20.md.
- [x] Resolved Microsoft APM scope. Quality reports file presence and links
  to the upstream audit. APM owns YAML validation, resolution and package
  import/export. See @docs/53-apm-and-interface-decisions-2026-11-20.md.
- [x] UI follow-ups from the reference study (`~/design-refs/`): searchable
  skills × agent scopes matrix with a copy and repair panel, plus a remembered
  Comfortable/Compact Skills shelf preference (2026-11-20).
- [x] Scope scan: non-canonical names (`Upper-Case`, `.hidden`) were blanked
  as bogus link escapes with blank descriptions; document-less dot-folders
  are now honest husks ("Not a skill" kept). Toggle-toast punctuation and the
  unconfigured "Shorten a skill" heading fixed (2026-11-20, docs/06).
- [x] Leaked 2026-10-09 test fixtures `agent-only`/`demo` moved to agent trash
  (`~/.agents/trash`, `~/.codex/trash`, `~/.commandcode/trash`; restorable from
  Recovery); the two dangling `~/.claude/skills` links to them
  (`agent-only -> ~/.agents/skills/agent-only`, `demo -> ~/.codex/skills/demo`)
  were removed (2026-11-20).
- [x] Windows residual: concurrent HTTP reads saw a transient 404 during a
  replace. Readers now retry delete-pending documents (≤100 ms); the stress test
  runs on Windows again and passed on py3.11/3.14 (2026-11-20).
- [x] Compatibility: archives a Windows build exported before the `/`-separator
  change verify again (`atomic_io.tree_hash_matches` accepts the legacy `\`
  digest only on an exact match; 2026-11-20).
- [x] AI Center: buttons stay disabled until every overlapping request ends
  (an in-flight counter; the old boolean re-enabled paid calls early).
- [x] Merged PR #23 (list request 29–49% faster, response unchanged) after
  reviewing the path-safety shortcuts against `realpath` semantics.
- [x] Docs audit (subagent, each finding re-verified): README data-root fix,
  localhost guidance, doctor drift recipe; CLI surface signatures for `create`,
  `trash restore`, `templates new`; `--scope` help lists `commandcode`.
- [x] CI: the full unit suite runs on ubuntu, macOS and Windows (3.11, 3.14);
  product fixes for macOS temp symlinks and Windows `fchmod`, inode-0 risk scan,
  provenance/tree-hash ordering and separators; precise skips for POSIX-only tests.
- [x] CI: new `e2e` job runs `tools/e2e_v2` and `tools/e2e_classic` headless on
  Ubuntu with Playwright from the hash-verified `tools/e2e_deps` lockfile.
- [x] Windows: readers racing a document replace now retry too (decided and
  implemented 2026-11-20; see docs/06).
- [x] Parallel sessions: all-scope list performance and CI portability merged
  as PRs #23 and #22.

Open for the maintainer:

- [x] Issue #14 F-2: `localhost:<port>` is accepted as a Host alias for a loopback bind (maintainer approved 2026-11-19).
- [x] ADR-001 revisit (2026-11-20): on Linux a connection owned by another OS
  user is refused (kernel socket owner via `/proc/net/tcp`, no token, no client
  change). macOS/Windows unchanged — per-user token file still the option there.
- [x] Keep the tracked `.specs/` evidence and its Git history. Existing docs
  link to it and the package manifest excludes it from distribution.
- [x] `body=0` list rows also omit `portable_frontmatter`/`frontmatter_extensions`
  (896 KB of 4.8 MB on the maintainer's library; detail route unchanged; 2026-11-20).
- [x] Shelf cards: accessible name is the visible text, skill name first (no
  aria-label; CSS order keeps the layout); axe 4.7 clean. Library-only cards say
  "Only in your library" instead of "In 0 tools" (2026-11-20).

## Remaining gated and deferred entries

The delegated release review decisions are recorded below and in the parity
section. Participant research remains in the pilot protocol.

- [x] Select 1.1.0 as the next release and set the working candidate to that
  version. Keep the existing distribution and the tag-triggered publication
  gate. Record product decisions Q1–Q4 in docs/45 §7.
- [x] Check the pinned build toolchain's repeatability and document the
  distinction between identical packaged content and identical archive bytes.
- [x] Verify recovery from clean installs of both exact release artifacts.
  Compare the published PyPI downloads before creating the GitHub release.

- [/] Broader fidelity study with distractors, near misses, repeats and the
  product's configured HTTP transport; the two-case result does not validate it.
  HTTP portion completed 2026-11-17: DeepSeek V4.1 Flash via GOAT matched
  36/36 authored labels, using four skills, 12 prompts and three repeats.
  An offline OpenCode probe confirmed how to observe a successful skill load.
  The retained HTTP artifacts passed an offline checksum recheck, and the
  native harness dry run matched all 12 prompt records to the simulation.
  The repeatable OpenCode probe verifies the model-facing listing, completed
  skill call and follow-up request using a loopback-only fake provider.
  Its saved-corpus replay verifies all 12 prompts, all four listing entries,
  eight scripted skill calls and four scripted no-call cases in OpenCode.
  A fresh OpenCode-scoped simulator preflight matched the replay's fixture and
  budgeted three passes without calling a provider. The attended same-model
  comparison still needs a working provider for one of the permitted models.
  On 2026-11-30 all ten retained hashes matched, a no-send dry run joined all
  12 cases, and 17 harness tests passed. A private, SHA-256 verified OpenCode
  2.3.2 replay covered all 12 prompts with eight scripted calls and four
  scripted no-call cases in 32 loopback requests.
  The offline OpenCode verifier now checks evidence coverage, successful
  tool outcomes, listing and model provenance, and recorded token limits.
  The guarded replay now checks request limits before sending and validates
  streamed model and usage evidence. The paired OpenRouter path locks the
  simulation and capture to one backend, verified with mocked transports.
  The writer timeout test now checks a partial send and timeout without
  depending on the host's socket buffer size.
  The isolated relay passed all 12 archived cases with pinned OpenCode 2.3.2
  and scripted responses. A separate paired run exercised the saved simulator
  and the same relay against a mocked OpenRouter backend. Route-specific
  admission now shares one run budget across the simulator and the native
  capture. DeepSeek's offline recipe counted every request in one paired
  scripted pass. A conservative estimator for the selected backend,
  provider-day usage and attended same-model agreement remain open.
  See @docs/48-ai-http-study-2026-11-17.md.

- [x] Review Orca's emitted speech and accept the release evidence for the
  spoken walkthrough. Human listening remains a research activity.
  See @docs/32-continuation-verification-2026-11-06.md.
- [x] Rehearse the v2 walkthrough with keyboard input and Chromium's
  accessibility tree. Fix Inbox names and keep the page skip link outside
  the accessibility tree while a v2 dialog is open.

- [x] Review v2 visually and with keyboard, accessibility-tree and Orca evidence.
  Keep the earlier forced-colors and actual 200%/400% browser-zoom evidence.

- [x] Resolve docs/27 MON-Q1…MON-Q5. Start with a services pilot for multi-agent
  operators. Keep the skills scope and English UI, defer the public catalog
  report, and keep Pro and Team as hypotheses. See docs/27.

- [x] Accept the redesign through the maintainer-delegated review and retain
  the classic interface. Review decisions, scope and limitations are in
  @docs/32-continuation-verification-2026-11-06.md.

- [x] Check the dated pilot screenshot package locally. All seven image
  checksums and viewport labels match the manifest. Review notes are in
  @docs/06-progress-log.md.

- [x] Refresh the pilot package from `d2257c8` and rehearse Sync and Recovery
  with a synthetic divergent copy containing a supporting file.

- [x] Approve the nine synthetic screenshots from `d2257c8` for use as
  dated product illustrations with their commit and viewport labels.

- [x] Provide a fresh synthetic pilot launcher, rehearse Sync and full-folder
  Recovery, and keep the Inbox Sync control clear of fixed navigation.

- [x] Rehearse all six pilot workflows on five fresh synthetic fixtures and
  accept this evidence for the current release review. Future participant
  sessions retain the consent and research protocol in @docs/25-design-partner-pilot-kit.md.

## Earlier completed batch (2026-11-17)

Commit `5ada04a` completed static completion/typo suggestions, per-consumer
discovery evidence, scan degradation, AI simulation wording and unknown Codex
metadata. Its receipt is in @docs/06-progress-log.md. Earlier completed tasks
remain in the archive, rather than being counted again here.

## Historical sections retained for relative links

**[NOTE]** The following sections retain their relative Markdown links.
The tool-page review records the current decision. Earlier delivery steps
remain historical.

## V2 feature parity and default interface (2026-11-06)

- [x] Audit classic and v2; create the [source-backed design and inventory](docs/superpowers/specs/2026-11-06-v2-feature-parity-design.md).
- [x] Use UI/UX Craft, Design Taste Frontend, Better Accessibility and Frontend
  UI Engineering; inspect three archived Inspo captures. Preserve v2's existing
  warm-paper/serif design. Luna/Terra provided scoped implementation and review.
- [x] Build the approved [demo-only mockups](https://github.com/udayvarmora07/skills-manager/blob/515f5be/prototype-v2-parity/README.md), then
  follow the user's expanded instruction to integrate production workflows.
- [x] Integrate Install, Profiles, Templates, Quality, Workspaces, Settings,
  source updates/snapshots, scoped history, full-archive modes, exact-instance
  batch actions, logical tags and rich create/edit into v2.
- [x] Add contained stored-template reads and explicit PATCH field clearing;
  preserve unknown/omitted metadata on ordinary edits. No schema, public Store
  API, application CLI or runtime dependency change.
- [x] Promote `/` and `/index.html` to `/v2/`; retain `/classic/` and query/hash
  behavior. Update classic browser harnesses for the explicit compatibility URL.
- [x] Fix review-discovered stale folder approval, mixed-copy description,
  omitted-metadata overwrite and independent read-state races; add regressions.
- [x] Verify real API/filesystem flows in private HOME/data fixtures, both
  themes, phone/tablet/desktop, keyboard dialogs and retry/error states.
- [x] Finish the final current-tree ladder: 1,386 unittest cases on Python 3.12,
  34 v2 browser scenarios, 38 classic scenarios / 318 assertions, both smokes,
  viewport harness, static/security/design/docs gates and pinned packaging.
  Evidence is in the [implementation plan](docs/superpowers/plans/2026-11-06-v2-feature-parity.md).
- [x] Design pass on the tool pages: Tools becomes a primary tab, duplicate
  header search removed, every tool page rebuilt on v2 components with worded
  status and humanized values; 34/34 v2 browser scenarios and 1,386 tests pass.
- [x] Commit and integrate the combined parity + design work: `61355a2` is on
  `origin/main` (verified 2026-11-06).
- [x] Review the redesigned tool pages at desktop and phone widths. Keep the
  active mobile tool tab visible and accept the layouts through the delegated
  review in @docs/32-continuation-verification-2026-11-06.md.

Agent-scope in-app trash restore now uses the existing scope-aware trash API
and the v2 Recovery card (2026-11-07; see docs/35).
Live registry fetch/commit and actual external runner execution are not exercised
by this task's browser checks. Human screen-reader and spoken usability sign-off
remain unclaimed. The work landed on `main` as `61355a2`.

## External skill scanner — SkillSpector (planned 2026-11-06)

Plan: [external skill scanner](docs/superpowers/plans/2026-11-06-external-skill-scanner.md).
The maintainer chose both phases, hook first.

- [x] Decide D-A and D-B: show SkillSpector's score labelled as its own claim;
  accept OSV egress with a stated warning (maintainer, 2026-11-06). D-C
  (Quality integration) stays deferred.
- [x] Phase A: `skillsmgr/external_scan.py`, wired into registry fetch and
  source-update reviews; `--external-scan`/`--external-scan-llm`, REST
  `external_scan`, v2 Settings + review panels. LLM mode is bring-your-own-key
  from the server/CLI environment only. 19 tests incl. an optional real-tool
  test; real v2.12.0 output verified through the hook.
- [x] Installed SkillSpector under `~/.local/share/uv/tools` was group-writable
  (umask 002). Group write removed from `~/.local/share/uv`, `.../tools` and the
  `skillspector` tree (2026-11-07); `trusted_executable` now accepts it and the
  optional real-tool test runs instead of skipping. Policy unchanged.
- [x] CI `unit (py3.10)` red on `main` at `61355a2`: `/` answered 308, which
  3.10's urllib does not follow. Default-interface redirect is now 307; slash
  canonicalization stays 308; regression test added (2026-11-07).
- [x] Pre-existing test leak (2026-11-07): `WebAppServer` left its Store bound
  in the `scopes` ContextVar, so a later in-process `cli.main` resolved `global`
  through a stale Store. `cli.main` now binds its own Store per command and
  restores the prior binding. `tests/test_cli_store_binding.py`.
- [x] AI features (BYOK): D-AI-1…D-AI-7 answered and A0–A10 shipped on
  2026-11-09; see the top section and @docs/39-ai-features-research-and-catalogue-2026-11-09.md.
- [x] Phase B: stdlib rewrites of SC2/SC3/PE3/AR/RA2/SC8/P9/TR/AST checks in
  `insights.risk_scan()` — nine checks, `tests/test_risk_scan_phase_b.py`,
  2026-11-07.
- [x] Phase B noise measured on the maintainer's real library (1,764
  instances): high `credential-path` findings fell 192 → 18 after the
  mention-vs-access fix; numbers in the external-scanner plan. Independent
  review fixes (severity-downgrade bypass, hostile-AST crashes) and the
  production wiring of files/description into `risk_scan` landed 2026-11-07.

Current implementation evidence is recorded in @docs/06-progress-log.md.
