# Phase 7 handoff prompt · Jackfield redesign (for a Codex session)

Paste everything below the line into a new **Codex** session started in
`/home/uday-varmora/jackfield`. `/project-manager` wrote it on 2026-11-29
from the files on disk at `3a1e3db` and five read-only research passes. The
file is committed; delete it once Phase 7 lands.

---

You are running **Phase 7 · Removal and docs** of the Jackfield web UI
redesign (build plan step 8). Phases 0–6 are on `main` and passed hosted CI.
Phase 7 removes the code, styles and token aliases left by the old interface.
It also tightens the gates so they cannot come back and rewrites the web UI
docs for the four places (Skills, Needs attention, Trash & backups, Advanced).

**The web UI must look and behave the same after every commit.** You will
prove this with a computed-style diff (§4). Any visible change is a
regression, and you fix it before you commit.

`AGENTS.md` loads automatically and is binding. The repository's `CLAUDE.md`
only imports it, so ignore that file.

## 0 · Preconditions: check these first, stop if any fails

1. **Check for another writer.** The Phase 6 follow-up that was in flight at
   12:05 IST on 2026-11-29 landed in `509613b`, `148f661` and `b250c41`, and
   hosted CI passed on `b250c41` (17 jobs). Run `git status`, `git log -5`
   and `stat` on the files you will edit. If any are modified, or changed in
   the last 15 minutes, **stop and tell the maintainer.** Do not edit, stage,
   stash, commit or revert someone else's batch (`AGENTS.md` → Concurrent
   writers).
2. `main` must be at or after `b250c41`, and the hosted CI of its tip must be
   green (17 jobs).
3. Other worktrees exist. These are
   `.claude/worktrees/inspiring-lamarr-be9a5d` (inside the repo),
   `~/.codex/worktrees/phase-three-diagnostics/jackfield`,
   `~/overnight-ui/worktree` (branch `redesign/ui-v2`; never merge it) and
   prunable ones under `/tmp`. Do not touch or prune them. Always run tests
   with `-s tests` from the repo root, so the nested worktree's copy of the
   suite is never collected.
4. Read, in this order:
   - `docs/SESSION-CONTEXT.md`
   - `docs/redesign-build/07-build-plan.md` (Working rules, Phase 7)
   - `docs/redesign-build/02-design-system.md` (alias table, Gates)
   - `docs/redesign-build/04-frontend-architecture.md` (Files, Routes)
   - `docs/redesign-build/08-testing-and-acceptance.md`
   - `docs/redesign-build/09-open-questions-and-risks.md`
   - `docs/08-web-ui.md`
   - `build-progress.md`
   - the Phase 7 line in `task.md`

## 1 · Scope (decided, record it as Q14)

The spec conflicts with itself. BD-6 and the 04 target layout say
`styles.css` and `tools.css` "shrink to zero" in Phase 7 and that
`index.html` holds only the shell. Build plan task 7.1, though, lists only
deletion. The maintainer asked the project manager to research and choose.
**The choice is strict removal.** The extraction is out of this phase:

- **In scope:** delete code that cannot render or run, rewrite every alias
  to its canonical token, delete the alias lines, delete CSS rules that
  nothing uses, tighten the gates and write the docs. Rules that are still
  live **stay in the file they are in now**. Moving rules between
  stylesheets changes cascade order (`styles.css` and `tools.css` load after
  `layout.css`) for no user benefit.
- **Out of scope:** extracting `screen-skill.js`, `screen-tracking.js` or
  `ui-forms.js`, or moving the `tableMixin`, `attentionMixin` or
  `trackingMixin` out of `app.js`. Renaming the internal page ids `inbox`,
  `recovery` and `tools`. Removing REST endpoints from `webapp.py`. The
  legacy hash redirects in `router.js` **stay**, because old bookmarks must
  keep working.

Why (from the research, so you can check it):

1. The 04 target layout was not followed in Phases 2–5 for *any* screen.
   The table, attention and tracking state all live as mixins inside
   `app.js` (3,055 lines; mixins at about 89–515, 516–851 and 852–1056), and
   `state.js` is 325 lines. Reaching that layout means re-architecting about
   2,000 lines of a single-owner file. The plan sized that work as L tasks in
   Phases 3 and 5, not as cleanup.
2. `docs/08-web-ui.md` (≈ line 385) records that the Node contract
   harnesses bind **only the root app's own members**. Extraction would
   break that test seam and force contract tests to be rewritten in the same
   commits as the deletions. Bisecting would then stop working.
3. `tools.css` is about 96% live (128 of 133 classes are referenced by live
   code). Zeroing it would only move its rules.
4. Phase 8 checks the screens against the approved boards. A Phase 7 that
   proves "no visible change" leaves Phase 8 with a stable baseline.
   Extraction cannot offer that guarantee as cheaply.

Add a row to `docs/redesign-build/09-open-questions-and-risks.md`, in your
first commit after the other session's edits to that file have landed:

> Q14 · BD-6 / 04 target layout vs build plan 7.1 · Phase 7 is strict removal; live rules stay in `styles.css`/`tools.css` on canonical tokens; extracting S3/S4/S14–S19 and the mixins into `screen-*.js` is a separate post-acceptance task · **Decided 2026-11-29** (maintainer delegated the choice) · Developer · —

Then mark BD-6 and the 04 file table to match.

## 2 · Facts from the research (re-verify each before acting)

The line numbers are approximate. Re-find each identifier with a whole-word
grep (`grep -nw`) across `skillsmgr/webui/*.js`, `index.html`, `tests/`,
`tools/e2e_v2/`, `smoke_web.py` and `browser_harness.py`.

**Unreachable `index.html` blocks.** `router.js` `match()` never returns
`page: "home"` or `"map"`, and the `jf-skills-screen` at line 42 plus
`jf-new-skill` at line 290 catch every `skills` route first. The dead blocks
are:

- **Home:** lines 94–148.
- **Classic Skills shelf:** lines 292–364.
- **Sync map:** lines 572–684 (line 685 is the closing `</template>`).

These lines stay live: `missing`, `tools`, `skills`, `inbox`, `recovery`,
`tracking` (149–289), `skill` (365–571), every dialog kind (689–834; each
`openDialog` caller is live) and the three `<template id="jf-…">` blocks.

**Dead `app.js` members** (about 58 members across about 300 lines, plus
about 10 data and watcher lines):

- **Map chain:** `selectMap`, `backToMap`, `mapDefaults`, `mapSyncable`,
  `syncPicked`, `mapSelected`, `mapSel`, `mapDetail`, `mapRows`, `mapEnd`,
  `mapStart`, `mapPageIndex`, `mapSkills`, `mapStates`, `mapCell`,
  `mapComparePair`, `mapComparisonEvidence`, `mapComparison`,
  `needsMapReview`, `moveMapPage`, `resetMapPage`, `findInMap`, `tagFor`,
  `togglePeek`, `togglePick`, `brokenShort`.
- **Map data and menus:** `mapSelId`, `mapPicked`, `peek`, `mapQuery`,
  `mapPage`, `mapSkillName`, `mapOrigin`, `mapReviewOnly`, `mapMenu`,
  `mapMenuPos`, `mapConfirm`, `projectMenu`, and the "Sync map column menu"
  section (`toggleMapMenu`, `mapMenuKeys`, `mapAskStop`, `trackMenuBlur`,
  `toggleProjectMenu`, `mapCancelStop`).
- **Watchers:** `density`, `"route.page"` (check what else it does before
  deleting it), `mapQuery`, `mapReviewOnly`.
- **Classic shelf:** `groups`, `visible`, `grouping`, `sortBy`, `careCount`,
  `filterChoices`, `sharedSkills`, `catalogTags`, `skillTags`, `capReset`,
  `showMore`, `searchInput`, `clearFilters`, `treeAll`, `treeList`,
  `treeHidden`, `treeQuery`. The same names exist as *component-local*
  members in `screen-*.js`. Leave those alone.
- **Home:** `queue`, `trackNoAgents`, `trackShowingLabel`,
  `trackingTrackable`.
- **Unreferenced:** `lengthPct`, `turnOffIn`. `matchLabel` also appears in
  `ai-center.js`, so check whether that is a separate local name.
- **Test-only:** `toggleCopy`, `allOn`, `tokenClause`, `reviewProblemHref`.
- **Live code with dead branches** (edit, don't delete): `primeBodies`
  (`page === "map"` branch), `applyRouteOptions` (map branch that sets
  `mapQuery`), `watchTrackMenus` and `trackDetails` (they clear the dead
  map/project menus).
- **Icons:** in the `PATHS` table, `terminal`, `home` and `map` look unused.
  `inbox` is unsure: check the icon map in `screen-advanced.js` ≈ line 37.
- **`router.js` titles:** the `home` and `map` entries can never be shown.
  Remove the titles but keep the redirects.

**CSS:**

- `styles.css` has 337 classes. About 207 are used by live code, 60 appear
  only in the dead blocks and 70 are referenced nowhere. That gives about
  334 plausibly dead rule blocks and 481 live ones.
- `tools.css`: 133 classes, 5 referenced nowhere (`tp-directory-field`,
  `tp-directory-search`, `tp-index`, `tp-index-ai`, `v2-tool-links`).
- `system.css` is the approved DS bundle (BD-6). **Do not edit it.**

**Aliases:**

- The 52 `/* alias: remove in phase 7 */` lines all sit in the single
  `:root` block at the top of `styles.css` (≈ lines 3–54). Each is a plain
  `--old: var(--canonical)`. None uses calc, color-mix, a fallback chain or
  a literal, none collides with a declared name, and none is theme-scoped.
- There are about 510 uses in total, in `styles.css`, `tools.css` and 5 in
  `index.html` (≈ lines 141, 357, 748, 750). `layout.css` and the JS files
  use none.
- Names that share prefixes, where an unanchored sed corrupts them: `mark` /
  `mark-faint`, `hover` / `hover-2`, `doc` / `doc-2`, `ok` / `ok-bg` /
  `ok-line`, `off` / `off-bg`, `line-2` / `line-3` / `line-subtle`, `ui`,
  `r-*`. Re-count `--brand` before the rewrite (one count was unclear).

**Tests and checks Phase 7 breaks** (update them in the same commit as the
code they read, per build plan rule 3):

- `tests/test_v2_interface_contracts.py`:
  - ≈ 977–985: the contrast test builds its pairs through the alias map
    parsed from `styles.css`. Rewrite the pairs to canonical token names.
  - ≈ 819–849: shelf card, density and sticky letter header tests. They
    test the retired shelf.
  - ≈ 800–808: calls `toggleCopy`, `allOn`, `tokenClause`.
  - ≈ 834–841: asserts `density` exists.
  - ≈ 945–954 and 1092 read and serve `styles.css` and `tools.css`. These
    keep passing because the files stay.
- `smoke_web.py` ≈ 42–43: expects `--brand` in `/styles.css`. Retarget it to
  a canonical token that remains.
- `tests/test_css_token_references.py`: the `SHEETS` link order, the
  `PAPER_SHEETS` read and the `phone_rules` all stay valid while the files
  exist. Keep the rules it needs, such as `html { scroll-padding-bottom:
  calc(68px…` in `styles.css` and `.v2-tools.page .v2-tool-nav-home` in
  `tools.css`.
- `tests/test_disclosure_css_contract.py` and `tests/test_redesign_contracts.py`
  (cubic-bezier, font CDN) read rules in `styles.css` and `tools.css`. Keep
  those rules.
- `tests/test_first_run_guidance.py` ≈ 170: the CLI recommendation text says
  "Sync map", a page that no longer exists. Fix the CLI copy to name the
  Skills table and update the test. It is a small correctness fix to
  existing text, not a new command. Mention it in the CHANGELOG.
- `tests/test_routes_contract.py` ≈ 51 and `tools/e2e_v2/browser.cjs`
  ≈ 254 and 264 navigate to `#/home` and `#/map` and expect the Skills
  table. Keep them: they prove the redirects.
- No byte or line budget exists for these files.
  `check_package_data.py`, `test_package_data.py`, `pyproject.toml` and
  `MANIFEST.in` use globs. They stay fine while the file set is unchanged.

A test that only exercised a retired feature (the shelf density, the
shelf's letter headers, the test-only helpers) is retired with it. Each
retirement gets one line in the commit message and in
`docs/06-progress-log.md` saying why it no longer applies and which Paper
test covers the equivalent behaviour. Never delete or weaken a test that
guards live behaviour.

## 3 · Work plan: eight commits, each green on its own

Each step starts with "Prove dead": a whole-word grep over the files listed
in §2 before you delete anything.

| # | Commit | What | Proof that nothing changed |
|---|---|---|---|
| 1 | `test(e2e): add CSS rule usage and computed-style snapshots` | Opt-in `JF_CSS_COVERAGE=<dir>` and `JF_STYLE_SNAPSHOT=<dir>` in `tools/e2e_v2/browser.cjs`, plus a stdlib `tools/css_unused.py`. Details below | Default e2e run unchanged and green |
| 2 | `refactor(webui): use canonical tokens and drop the phase-0 aliases` | Generate the old→new map from the alias lines themselves (never type it). Apply an anchored rewrite `var(--OLD)` / `var(--OLD,` → `var(--NEW…` across `styles.css`, `tools.css`, `index.html` and `*.js`. Confirm zero exact-name uses remain, then delete the 52 lines. In the same commit, write the gate test first and watch it fail: `test_css_token_references.py` fails on any `alias:` text in `skillsmgr/webui/*.css`. Rewrite the contrast test pairs and the `smoke_web.py` check. Add Q14 (§1) | Snapshot diff **empty** in light, dark and large text. Every `var()` still resolves |
| 3 | `refactor(webui): remove the retired Sync map` | `index.html` 572–684, the map chain and menus, and the dead branches in `primeBodies`, `applyRouteOptions`, `watchTrackMenus` and `trackDetails`. Keep the `map` redirect | Snapshot diff empty. `#/map` and `?view=map` still land on Skills with their filters |
| 4 | `refactor(webui): remove the classic Skills shelf` | `index.html` 292–364, the shelf members and the `density` watcher and data. Retire the shelf tests as described in §2 | Same, plus `?view=…&q=…` bookmarks keep `q` |
| 5 | `refactor(webui): remove Home and unused helpers and icons` | `index.html` 94–148, the Home members, `lengthPct` / `turnOffIn` / `matchLabel` (if dead), the test-only helpers and their tests, the unused `PATHS` icons, the `router.js` titles | Same, plus `#/` and `#/home` land on Skills |
| 6 | `refactor(webui): delete CSS rules nothing uses` | A rule is deleted only if (a) the coverage union never used it, (b) the static scan finds no class or prefix hit, and (c) you read it and it is not a state that the fixture cannot reach. Such states: `:hover`, `:focus-visible`, `:disabled`, error and empty states, `@media print`, `prefers-reduced-motion`, 601–899px, 900px, large text. Keep a rule if you are unsure, and list it in `docs/62-redesign-review-2026-11-28.md` | Snapshot diff empty across every scenario |
| 7 | `fix(cli): name the Skills table in first-run guidance` | The CLI copy fix and its test. Drop `complexity-baseline.json` entries only for Python functions you removed. `check_complexity.py` measures Python only, so JS deletions never touch it. **Never raise a budget or the threshold** | Unit ladder |
| 8 | `docs: rewrite the web UI docs for the four places` | §5 | `check_docs.py` |

Keep each commit's `task.md` and `docs/06-progress-log.md` update in that
commit. Use measured numbers only: lines and rules removed, test counts,
scenario counts.

### Commit 1 detail (verification tooling, no product change)

- **Rule usage.** When `JF_CSS_COVERAGE` is set and the engine is Chromium,
  wrap `browser.newContext` and `context.newPage` *before* the main context
  and page are created (≈ lines 19–27). Every page then starts
  `page.coverage.startCSSCoverage({ resetOnNavigation: false })`. The default
  `true` discards data on every navigation, and the harness navigates
  constantly.
  - Harvest each page before its context closes. There are side contexts at
    ≈ 161, 226, 431 and 3171, and data is lost if a context closes first.
  - For the report, prefer CDP `CSS.startRuleUsageTracking` /
    `CSS.stopRuleUsageTracking` through `context.newCDPSession(page)` (the
    harness already does this at ≈ 3829). It lists every rule with a
    `used` flag, so the unused rules need no subtraction.
  - Union the results across pages. Write `unused-rules.json` per
    stylesheet with selector and line.
  - Playwright is 1.61.0 in `tools/e2e_deps` and Chrome is 158. Add no
    dependency.
- **Static scan.** `tools/css_unused.py` (stdlib) lists each class selector
  in `styles.css`, `tools.css` and `layout.css` with no whole-token hit in
  `index.html` and `skillsmgr/webui/*.js`. String-built classes need a
  prefix allow-list: grep for `'… -' +` and template literals.
- **Computed styles.** When `JF_STYLE_SNAPSHOT` is set, the route helper
  (≈ line 41, after the settled-render wait) writes, for every element in
  `main`, the header, open sheets and dialogs, a stable path plus
  `getComputedStyle` for a fixed property list (colours, borders, radius,
  shadow, font, spacing, display, position, size). Capture light, dark and
  `data-text-size="large"`.
  - Record the commit-1 tree as the baseline. Each later commit's snapshot
    must diff empty.
  - A difference caused by deleted *unreachable* DOM is expected. Everything
    else blocks the commit.

## 4 · Verification ladder (each commit, then again on the final tree)

```bash
for py in python3.11 python3 "$(uv python find 3.13)" "$(uv python find 3.14)"; do
  PYTHONDONTWRITEBYTECODE=1 "$py" -m unittest discover -s tests 2>&1 | grep -E '^(OK|FAILED|Ran )'
done
```

```bash
python3 smoke_store.py && python3 smoke_web.py
```

```bash
python3 check_docs.py && python3 check_design_tokens.py && python3 check_complexity.py
```

```bash
python3 -m build --no-isolation --wheel --sdist --outdir dist && python3 check_package_data.py --dist-dir dist --install --require-build
```

```bash
NODE_PATH=tools/e2e_deps/node_modules python3 tools/e2e_v2/run.py --output-dir "$(mktemp -d)"
```

Also run the lint and `node --check` steps in `.github/workflows/ci.yml`.
Run the full e2e on the final tree with `JF_STYLE_SNAPSHOT` and compare it
with the commit-1 baseline.

**Codex sandbox notes.** This machine runs `workspace-write` with network
off and `approval_policy = "on-request"`.

- `uv`, Node 24 and Chrome 158 are local.
- `pip install --require-hashes -r requirements-build.txt` needs network.
  Use the already-installed build toolchain. If it is missing, request
  escalation for that one command.
- Headless Chrome launch was not tested under the sandbox. If it is
  blocked, request escalation for the e2e command; never weaken the
  harness.
- `git push` needs escalation (HTTPS remote).

Then run the hostile self-review in `AGENTS.md` **against the diff**. Ask in
particular:

- Did a deleted rule style a live screen only in dark mode, at 600/601px,
  `width < 900px` or large text?
- Did a deleted method back a keyboard shortcut, the palette (S12), a
  watcher or a dialog?
- Does every legacy hash, with and without `?view=` and `q`, still land
  correctly?
- Does the alias gate fail when one alias line is re-added? Try it, then
  revert.

## 5 · Docs (commit 8)

- **`docs/08-web-ui.md`:** rewrite "The interface" for the four places, the
  phone tab bar, the S9 directory and S10 tool shell, the routes and legacy
  redirects, and the file map **as it now is**. Remove the Sync map side
  panel and column ▾ menu descriptions (≈ line 390 onwards), and say where
  stop-tracking confirms now. Note the Q14 extraction that remains.
- **`DESIGN.md`:** final version. Remove the alias paragraph (≈ line 28).
  Keep it free of colour values (Q3).
- **`docs/redesign-build/02-design-system.md` and `04-frontend-architecture.md`:**
  say what Phase 7 settled, and that BD-6's "zero" is deferred by Q14.
- **`README.md`:** replace `docs/images/v2-tools-2026-11-06.png` (the old
  Tools page) with current screenshots of the Skills table in light and
  dark and one 390px phone view.
  - Take them from the e2e fixture (synthetic data only). Check that no real
    home path, name or email appears.
  - Images are linked via `raw.githubusercontent.com/…/main/…`, so they
    render after the push.
- **`CHANGELOG.md`:** one entry covering the cleanup and the CLI copy fix.
- **`docs/SESSION-CONTEXT.md`, `docs/02-modules.md`:** remove the names of
  deleted functions and views.
- **Format:** HADS markers `[SPEC]`, `[NOTE]`, `[?]`. Never state a number
  you did not measure.

## 6 · Subagents (Codex)

Per `AGENTS.md`, use **GPT 6.1 Terra** or **GPT 6 Luna**. This machine's
default subagent is `gpt-6-luna` and allows **at most 3 at once**. Delegate
reading and checking; keep every edit to `app.js`, `index.html`, the CSS
files and the tests in the main thread. Those files have one owner.

| When | Subagent (model) | Task | Writes? |
|---|---|---|---|
| Start, in parallel | A · Luna | Re-verify the §2 dead-member list with whole-word greps; return DEAD / LIVE / UNSURE with lines | No |
| Start, in parallel | B · Luna | Re-verify the §2 test-coupling list against the current tree (the other session changed tests) | No |
| Start, in parallel | C · Terra | Read the docs listed in §5 and draft the 08 / DESIGN / README / CHANGELOG changes as a patch in its own git worktree off `main`. It must not touch code files | Docs only, own worktree |
| After commit 1 | A · Luna | Run the coverage pass and `tools/css_unused.py`; return the candidate list (rules flagged by both) | No |
| Before each commit | D · Terra | Hostile review of the staged diff against §4's questions and `AGENTS.md`; report defects only | No |

Treat every subagent result as a lead, not proof. Re-run the grep or test
yourself before you act on it. Merge C's docs patch only at commit 8,
after re-reading it against the final code.

## 7 · Landing

- Commit on `main` with the messages in §3. Push to `origin/main` only when
  the full ladder is green on the **current** tree. Pushing to the
  project's own remote is pre-authorised, but needs sandbox escalation
  here. PyPI, release tags and anything else beyond the remote are not
  authorised.
- Wait for all 17 hosted CI jobs. Then tick Phase 7 in `build-progress.md`
  and `task.md` and link the run.
- **Done means:**
  - No `alias:` line remains, and the gate fails if one comes back.
  - No `var()` is undeclared.
  - The Home, Sync map and classic shelf code is gone, and every legacy
    hash still redirects.
  - The unused CSS rules are deleted, and the rules you kept are recorded.
  - The final snapshot diff is empty against the baseline.
  - The docs gate is green, every ladder step is green on 3.11–3.14, and
    hosted CI is green.
- Report what you verified, what you assumed, and what you could not check.

**Not in this phase:**
- Phase 8 acceptance: the accessibility pass, the Q13 phone and screen
  reader checks, the visual check against boards, the maintainer's
  20-minute test, `/ux-review` and `/launch`.
- The S9 maintainer review.
- The stale `handoff/` package (Q9).
- The Q14 extraction.
- Any new feature, CLI command, Store method or schema change.
