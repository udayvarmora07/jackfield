# Jackfield Feature Audit

**Version 1.0.0**

**AI manifest**: Records the test setup, confirmed defects, verification and
remaining acceptance work for the 2026-12-11 audit from `1483f2f`. The live
queue is @task.md.

## Method

**[NOTE]** Start with the repository's test matrix and add focused checks at
the boundary where a failure can be isolated. Exercise cross-layer user
journeys against a fresh filesystem and real HTTP server. Inject failures at
publication and commit boundaries and assert the resulting file bytes,
index and history. Check UI behavior in Chromium and Firefox and measure
accessibility separately from responsive layout. Use temporary homes,
projects, data stores and browser profiles. The localhost binding was the
only security boundary for the temporary unauthenticated servers.

The test layers follow Google's test-size guidance. The rollback checks
apply its SRE reliability guidance to local files and SQLite. Browser checks
use user-facing controls and wait for observable state. Automated axe scans
and browser zoom complement the manual and device checks still in the
acceptance queue.
[Google testing overview](https://abseil.io/resources/swe-book/html/ch11.html) ·
[Google SRE testing for reliability](https://sre.google/sre-book/testing-reliability/) ·
[Playwright testing practices](https://playwright.dev/docs/best-practices) ·
[W3C accessibility evaluation](https://www.w3.org/WAI/test-evaluate/).

Retain the stdlib test suite and the pinned browser and package tools. Hurl
checks the real HTTP contract and Playwright checks navigation, focus, reload
and multi-request workflows. Coverage.py identifies statements and branches
the in-process Python suite misses. The generated checks use a seeded fixture
and a small independent search oracle so they can be repeated without adding
a test dependency.
[Hurl source](https://github.com/Orange-OpenSource/hurl) ·
[Coverage.py branch measurement](https://coverage.readthedocs.io/en/latest/branch.html).

Use ordinary discovery for the full Python run. A narrow discovery pattern
can exclude `test_00_portable_environment.py` and admit this checkout's agent
skills as project fixtures. For isolated scope tests, load that bootstrap or
start from a temporary project directory.

## Confirmed findings

| Area | What failed | Result |
|---|---|---|
| CLI Trash | Both restore commands ignored the requested agent scope for a trash restore. A Library copy with the same name could be restored by mistake. | Both commands now use the requested concrete scope. Tests cover a same-name collision and an invalid scope. |
| Library enable and disable | An index or history failure after the document rename left the disk state changed despite the reported failure. | The Store attempts to restore the previous filename and reports both errors if that fails. Tests cover enable, disable and a blocked rollback. |
| Add from folder | A history write could fail after the skill had already been copied and indexed. | Stage the copy and prepare the two database writes in one transaction before publication. If publication fails, roll back the database. If the final commit fails after publication, preserve the new files and report their path and index repair. |
| AI listing budget | Saving the shorter description could overwrite an edit made after running the simulation. | The save carries the observed path and file hash into the existing edit guard. An ambiguous or unverified copy cannot be saved from a proposal. The browser regression puts an edit between simulation and save and reads the result from disk. |
| AI listing budget input | A zero or boolean `max_skills` was replaced with the default of five. A run could make model calls even though the requested limit was invalid. | Validate the supplied limit before reading inventory or contacting a provider. Edit evidence stays in the live response, outside saved simulation records. |
| Browser runner | Firefox reported a minimum-size toolbar control using Playwright's translated bounding box. The failed phone test left a phone viewport selected for a later desktop scenario. A tracking check also relied on Tab wrapping after the last control. | Measure the toolbar using the DOM rectangle in CSS pixels, restore the previous viewport in a `finally` block, and use the correct traversal direction for the desktop and phone layouts. Focused Firefox checks passed with the 44px requirement. |
| Developer package build | A reused setuptools `build/` directory put retired files in a local wheel. | The existing artifact gate rejected the wheel. Both artifacts built from clean source passed package-data and installation verification. |
| Static analysis | Bandit B311 flagged seeded bootstrap sampling. | The draw feeds a reproducible statistical interval. The module's existing interval tests anchor the local disposition in @docs/STATIC-ANALYSIS.md. |

## Feature coverage

| Surface | Checks used |
|---|---|
| Authoring and reading | First launch, empty and populated views, create from a form, folder, template and AI draft, exact file selection, Markdown and frontmatter, edit conflict, save, Undo and history. |
| Inventory, discovery and search | Library and agent discovery, project roots, linked and unreadable folders, status and diagnosis, tags, categories, command palette, wildcard oracle, empty and one-row inventories, paging and large responses. |
| Copies and management | Copy comparison, enable and disable, scope-specific restore, tracked-agent revision conflicts, sync and Undo, exact-target changes, batch selection, profiles, project metadata and stale reads. |
| Recovery and migration | Trash, restore collisions, delayed replies, backup download and preview, full and partial import, index and history failure, recovery snapshots, replay and clean artifact installs. |
| Advisory tools | Validation, Doctor, hygiene, risk and listing evidence, no-send AI previews, fake provider and CLI evidence, stale proposal save, offline comparison with installed agents. |
| Format and rendering | 82,522 wildcard oracle comparisons and 10,000 frontmatter round trips with seed `12112026`, including quoted text, Unicode, control whitespace and nested collections. |
| Quality and accessibility | Static and syntax checks, token and contrast gate, six-viewport smoke, keyboard focus, forced colors, and axe-core scans of empty Skills, the skill reader and Trash & backups. Axe reported zero violations in those three states. |

**[NOTE]** The initial Linux discovery run found 2,507 tests with 14 skips
on CPython 3.12.3. A separate Coverage.py 7.18.0 run during the audit measured
88.6% statement and 78.6% branch coverage for in-process Python code. It
observed a complexity baseline between edits. Subprocess-only execution,
frontend coverage and OS-specific branches fall outside those numbers.

On the final Python source, `python -m unittest discover -s tests` passed on
every supported minor version on Linux.

| CPython | Collected | Passed | Skipped |
|---|---:|---:|---:|
| 3.11.15 | 2,518 | 2,504 | 14 |
| 3.12.16 | 2,518 | 2,504 | 14 |
| 3.13.13 | 2,518 | 2,504 | 14 |
| 3.14.3 | 2,518 | 2,505 | 13 |

The fast gate passed all eight steps, including the CI-pinned Ruff check,
complexity, docs, design tokens, AI evidence and both smoke commands. The
96-test AI runner passed with its fake provider and saved evidence. A clean
source snapshot with the working changes produced the wheel and source
archive. Both passed package-data and isolated-install checks. The installed
wheel also passed the offline AI probe.

Concurrent browser runs each recorded 190 passes and one timeout. Chromium
timed out waiting for the app to mount during the phone sweep. Firefox timed
out waiting for the AI-draft discard confirmation. The phone sweep passed
in isolation. The Firefox draft scenario passed in three fresh fixtures.
The final runs used the same source and ran one engine at a time. Chromium
159.0.8154.58 and Firefox 151.0 each passed all 191 scenarios with zero
uncaught page errors.

The Hurl checks passed all 16 requests across Library, project discovery,
toggle and recovery. The independent browser walkthrough confirmed create,
edit, Undo, move to trash and restore, then checked the restored file on
disk. Headed Chrome passed the checks at actual 200% and 400% zoom.
Offline discovery agreed with the installed Claude Code, Codex,
Command Code and OpenCode within the previously documented exclusions.
The live public registry returned 50 bounded search results and issued a
review receipt for one public skill in a temporary Store. The protected
leaderboard and curated feeds require a skills.sh project token.
[skills.sh API documentation](https://www.skills.sh/docs/api).

The all-scope list benchmark returned the correct counts for 0, 1 and
10,000 synthetic records. The 10,000-record unpaginated response was
16,561,001 bytes. With the other suites stopped, the two three-request medians
were 2.57s and 2.69s on the baseline and 2.68s and 2.72s on the audited source.
The runs alternated order on the same fixture. Every response contained the
same count and byte length. This measures the local endpoint, separate from
the browser's paginated view.

The final diff review checked the target selection and recovery paths again.
Repeated mutations use the existing Store locks. Failed publication closes
the SQLite transaction and removes the unpublished copy. A blocked rollback
reports the failure and preserves the files that remain. A budget proposal
requires the existing scoped editor's path and hash check, and generated
results for ambiguous or read-only copies cannot apply through the UI. Browser
scenarios cover repeated confirmation, delayed responses, navigation during
save and stale Undo.

## Remaining acceptance

**[NOTE]** No open GitHub issues or pull requests appeared during the audit.
@task.md is the live backlog. `TODO.md` retains the earlier milestones.
The public project lookups returned HTTP 404 for `jackfield` on PyPI and
TestPyPI, and HTTP 200 for `skill-control-plane` on PyPI. A pending publisher
leaves the name available until the first publication.
[PyPI trusted publisher documentation](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).

| Work | Remaining dependency |
|---|---|
| AI in-context design and Phase 8 | Maintainer acceptance, physical iOS and Android input, text scaling and screen-reader checks, and the planned participant walkthrough. |
| Advanced S9 widths | Maintainer review of the approved widths. |
| Design questions Q6, Q7, Q9 and Q11 | Brand approval, deferred design-system rename, approved v13 export/runtime and a handoff decision, and evidence from real use before reconsidering a bulk fix. |
| PyPI rename and business pilot | Trademark and trusted-publisher decisions, migration choice, release authorization and prospective participant or customer evidence. |
| Native trigger fidelity | Attended, same-model runs with an approved provider and native traces. Offline discovery and scripted replays cover their own contracts. |
| Proposed AI features and contradiction judge | Approval for commands, scopes and transcript consent. Independently reviewed labels are needed to estimate the judge's predictive value. |

Native Windows and macOS execution, Safari, physical phone keyboards,
VoiceOver, TalkBack and live provider fidelity remain separate evidence.
