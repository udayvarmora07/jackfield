# Progress Log — Sneck

**Version 0.8.7**

**AI manifest**: Current delivery receipts and a bounded resident window.
Earlier archived entries are no longer in the tree; git history keeps them. The
live queue is @task.md. Retained historical sections are explicitly labeled below.

## 2026-12-25: A pipe in place of SKILL.md no longer hangs Sneck

**[SPEC]** `documents.read_skill_text` opened a skill document without checking what it was, so a named pipe called
`SKILL.md` or `SKILL.md.disabled` made Sneck wait forever. It now reads through `file_reads.read_whole_regular_file`,
which opens without waiting and refuses pipes, sockets and devices with an ordinary `OSError`. The skill is listed as
malformed with "cannot be read (Not a regular file)" in the library, agent folders, project folders and synced skills.
For such a file, `validate` and the header check of `doctor --explain` say that it cannot be read instead of that it is
missing. Links, encodings, other error texts and files of any size read as before.

**[NOTE]** With a pipe in every skill folder, 71 of 102 tried commands hung before and none do now; the 60 web requests
tried also answer. The other code that reads skill documents already checks for a regular file first, and so does the
Rust picker. On 3,000 skills the scan's CPU time did not measurably change. `tests/test_special_skill_documents.py`
reads pipes only in a child process with a time limit; its pipe tests fail within that limit on the old reader.
Left as it was: the library `doctor` counts every unreadable document as "not valid UTF-8", also for a permission error.

## 2026-12-25: Cloud check for Claude Code skills

**[SPEC]** Sneck now says whether a skill reaches Claude's cloud sessions, on "Why isn't it running?", in
`doctor --explain claude-code --skill NAME` and as one line in `doctor --hygiene`. No new command, no setting, no
network request, and nothing is written. `cloud_reach.py` holds the rules and their source.

**[NOTE]** Found while building: a link pointing to itself made the first version loop forever; Git in an untrusted
partial clone could have started a program the project chose, so every transport is blocked and a test proves the
control case; and the page may not read projects that were not added, so it falls back to the personal answer. On a
copy of the owner's skill files, 15 of 468 skills reach the cloud. The rules come from the documentation; no cloud
session was started to confirm them. Codex and Cursor clouds are not covered.

## 2026-12-24: Two security updates to the check tools

**[NOTE]** The CodeQL action moved from 4.39.6 to 4.39.7 in all three places at once, with its reviewed pin; it fixes
GHSA-r4rr-x8p7-qv2x (tokens exposed to later job steps). urllib3 moved from 2.8.0 to 2.8.1 in
`requirements-security.txt`, which fixes four advisories. Pins and hashes were compared with GitHub and PyPI. Both are
used only by CI, never by an installed Sneck.

## 2026-12-24: Installer tests no longer depend on free process numbers

**[NOTE]** A macOS CI job failed because an installer test named its leftover folder after process 999. The installer
keeps such a folder while that process runs, so the test failed whenever 999 was in use. Four tests had this
assumption; they now use a number no system hands out. The installer did not change.

## 2026-12-24: Business notes moved out of the repository

**[NOTE]** At the owner's request the six business and market notes (docs/14, 27, 29, 64, 69 and 71) are no longer in the
public repository; the owner keeps them locally. Links to them became plain mentions, and @docs/README.md says what a
bare mention means. The few lines elsewhere that summarized those notes went too. Earlier versions remain in Git
history. No product code changed.

## 2026-12-24: Unneeded files removed from the repository

**[NOTE]** Every tracked file was checked for a reader in code, tests, CI, packaging or docs. Eight are not needed
by the product or by contributors: the design skills' working status board (`project-status.md`,
`project-status.html`), one developer's Command Code settings and preferences (`.commandcode/`), a logo concept sheet for
a dropped name, a leftover UI reading list under `.specs/`, and the 5.3 MB built page
`designs/wireframe/sneck-wireframe.html`. The status board, the settings (except a `.commandcode/skills/` folder) and
the built page are now ignored, so local copies can stay. `node designs/wireframe/build.mjs` rebuilt the page byte for
byte before it was removed. No product code changed. Git history keeps all eight.

**[NOTE]** On 2026-12-25 three more items followed: the old design-board scripts (`designs/generator-round-7/`), the
abandoned GTK plan (`docs/05`) and unsent permission-request drafts. Run in a copy, none of the 50 boards the scripts
wrote matched the current ones. `render.js`, which the wireframe comparison uses, moved to `designs/wireframe/`. Ruff
now checks every folder.

## 2026-12-24: Installers use GitHub until sneck is on PyPI

**[SPEC]** `main` was pushed to GitHub before `sneck` existed on PyPI, so the public one-line installers asked PyPI for
a name anyone could register. `install.sh` and `install.ps1` now install from GitHub `main` by default and refuse
`--version` until `ON_PYPI` / `$OnPyPI` is turned on after publishing. Running the private-environment method again now
replaces an older copy of `main`; pip kept it before, because both copies say 1.1.0.

**[NOTE]** Real installs on Linux with uv, pipx and the private environment worked. The PowerShell script was tested with
PowerShell 7.5 on Linux against a fake Python, not on Windows. `pip install sneck` typed by hand is still unsafe until
the name is published.

## 2026-12-24: Two more findings on Needs attention

**[SPEC]** "Worth a look" now lists skills that are only in the shared `.agents/skills` folder, which Claude Code
does not read, with Copy, Copy all and Undo. It also lists lines in tracked projects' CLAUDE.md, AGENTS.md and
GEMINI.md that name a file, script or make target the project does not have. `GET /api/doctor` takes `lines=1`; no
command, Store method or schema changed. These are ideas 2 and 3 of docs/71.

**[NOTE]** The line check was in `ai conflicts` already, but on 39 local projects most of its 149 reports were false
alarms such as `origin/main` and `4.2/5`. It is now stricter, for `ai conflicts` and the AI page too: 5 reports on the
same projects, all naming files that are absent, and none on nine public repositories. With 248 real references
broken on purpose in 12 of these projects it caught 190. One project with an unreadable folder accounts for many of
the misses, because the check stays silent there. A reference into a folder that was removed whole is not reported.

Review before the commit found that a folder nobody may open stopped this check for every tracked project on Python
3.11 to 3.13. It now stays with its own project, which says it was not fully checked. Tests also cover a script
named only in a skill's header, in import, install and update. Known limit: a `.gitignore` with tens of thousands
of rules makes the line check slow (43 seconds with 20,000 rules and 2,000 missing paths).

## 2026-12-24: Skills market, X and future research

**[NOTE]** docs/71 covers the sources docs/70 could not reach, corrects
its SkillPass entry and re-ranks the open ideas. Tested in a temporary home folder: Sneck lists a skill inside a
shared-format plugin folder but does not report the plugin or its hooks, and gives no warning when a plugin and a
folder give Claude Code the same skill. The new first idea is a guided clean-slate trial. No product code changed.

## 2026-12-24: Check installed skills for hidden code

**[SPEC]** The risk scan has four new rules for the skills.sh attack of this week: a script the skill asks to run
first, a package shipped inside the skill, a file that unpacks data and runs it as code, and a script that was not
read. Import, install, folder update and AI explain use them. `doctor --hygiene`, Quality and Needs attention now
also check skills that are already installed; no command, Store method or schema changed. Needs attention says
"N to review" instead of "All clear" while such a skill is listed, and shows "Not checked" if the check fails.

**[NOTE]** The harmless look-alike that had no finding now has four in `update preview` and one warning in the health
report. On the owner's 207 distinct skill folders the check flagged none, listed 7 with unread scripts and took
2.6 to 3.4 seconds; 10,000 small synthetic skills took 4.1 seconds. The real malware was not downloaded, so this is
not a measured detection rate. Plugin folders, MCP-served skills, files without a script extension and
code hidden in other ways are not covered.

## 2026-12-24: Skill ecosystem research

**[NOTE]** @docs/70-skill-ecosystem-research-2026-12-24.md records research on the skills.sh malware campaign,
businesses that sell skills, and launch lessons. A harmless look-alike of the attack gets no risk finding from
`update preview`, while a `curl | sh` control does. No product code changed. X and Reddit could not be read.

## 2026-12-24: Full GitHub run and first complete release rehearsal

**[SPEC]** The code of local `main` at `fac307c8`, with the faster search and the
Gemini settings fix, passed the whole CI workflow on GitHub: Linux, Windows and
Intel macOS with Python 3.11 and 3.14, and the browser suite (run 51380421332).
The test branch `ci/sneck-platform-check` differs from `main` only in sending
the macOS jobs to an Intel machine.

The Release workflow ran by hand for the first time since the rename and the
picker packages (run 51384200147). A manual run cannot sign or publish. The base
package and the picker packages for Linux and Windows, each on x86_64 and
arm64, built.

The Intel macOS package failed, and a real release would have stopped there.
The program compiled, but the step "Check the macOS binary deployment target"
could not read its oldest supported version. That step looks only for `minos`;
programs for macOS before 10.14 store the number as `version`. It now reads
both, and a test runs the workflow's own step on each form. With that, the Intel
package built (run 51392305252).

A test-branch run then built the Apple-chip package on an Intel Mac, so that all
packages existed (run 51400177582). Gathering them failed: Windows checkouts
turned the picker's `NOTICE.md` into CRLF, so the Windows packages carried a
notice that differed from the source archive. `.gitattributes` now fixes the
bytes of both picker data files, and a test repeats a Windows checkout. On Linux
the gathering step and the install, upgrade and AI checks pass locally, with
stand-ins for the programs of other systems.

With that, the ten files gathered and the checks of the finished set ran for the
first time (run 51406316511). They passed on Windows x86_64 and arm64 and failed
on Linux arm64: the picker repeated its suggestion. `session.rs` used the
`x86_64` numbers of `O_NOFOLLOW` and `O_DIRECTORY` on every Linux processor. On
ARM they mean other flags, so the picker could not open its sessions folder, and
did not refuse a link in its place. The numbers now follow the processor. Two
Rust tests check that the open calls work and refuse links. Older picker tests
would have failed on ARM too, but ran nowhere on GitHub; the Release workflow now
runs them on each build machine. Their first run on Windows and macOS failed 11
tests that assumed Linux paths, folder names or clock steps (run 51411745599);
the tests are corrected and the picker's code needed no change for them. No
release has carried the picker yet.

The same run passed on Intel and Apple-chip Macs. On Linux x86_64 one of 4,065
tests failed: ShellCheck 0.9 on Ubuntu 24.04 warns about `-ef` in `install.sh`
(SC3013), a rule that version 0.11 dropped. The test leaves out that one rule. The
two container checks after it pass locally on x86_64.

With all fixes, run 51415418176 passed on Linux, Windows and macOS, each on
x86_64 and arm64: the picker's tests, the ten release files, installing them, the
picker, and the upgrade from 1.0.2 and back. It used the unchanged Release
workflow, and the Apple-chip package came from an Apple-chip Mac. Nothing was
signed or published. Free Macs were scarce, so its two macOS checks needed a second try.

## 2026-12-23: Gemini CLI settings on macOS and Windows

**[SPEC]** Sneck knew the machine-wide Gemini CLI settings files on Linux only
and called them unreadable elsewhere. So Gemini skills were always "Unknown" on
macOS and Windows, and on macOS a paused Gemini project whose file another
program had edited could not always be resumed. `agents.gemini_system_files`
now follows Gemini CLI's own rule on each system, including a defaults file
that moves with `GEMINI_CLI_SYSTEM_SETTINGS_PATH`. Three separate copies of the
paths are gone. The first macOS run found this: five test failures, repeated
here with the old code answering as macOS. With the fix, the suite and the
one-command installer pass on an Intel Mac with Python 3.11 and 3.14.

## 2026-12-23: First run on GitHub's Windows machines

**[SPEC]** Sneck does not change project settings on Windows: Pause all
skills, the problem skill search and project skill sets refuse, say so and
write nothing. The refusal now has a test for each, run on every system.

The first run of the launch work on GitHub failed 213 tests on Windows and one
on Linux. None was a product fault. Tests that change project settings are now
skipped on Windows (`tests/platform_needs.py`); the others no longer expect
Linux paths, permissions, line endings or the page build tools. The Windows
cleanup retry was loaded twice and waited about 40 seconds; it loads once. The
second run passed on Windows with Python 3.11 and 3.14.

**[?]** macOS on Apple chips is not run yet: GitHub had no free machine, so the
macOS runs used Intel ones.

## 2026-12-23: Faster search and shortened descriptions

**[SPEC]** A search for a plain word used to scan each description and body
twice, once with an ignore-case pattern and once lowercased. An ASCII term
without wildcards now needs one lowercase check (`search.PlainWord`). The
pattern still decides texts with a dotted capital I, a dotless i, a long s or
the Kelvin sign, the only characters where the two ways differ; a test checks
every Unicode character. Scores and order are unchanged. Tables clean only the
part of a long description they show.

Medians of nine runs on a copy of the maintainer's agent folders (2,325
skills): `search react --scope all` 1,105 to 918 ms, `search` without a match
1,031 to 845 ms, `list --scope all` 979 to 872 ms. `stats` is unchanged, as
expected. The output is identical apart from scan times.

**[NOTE]** No large single cost is left in these commands. What remains is
reading, hashing and parsing each file, and the link checks that keep linked
skills inside managed folders.

## 2026-12-23: Sneck is the only name

**[SPEC]** At the owner's request the documents and design records now use one
name. Dead records were deleted (git history keeps them): the earlier brand kit,
archived logs, old evidence and prototypes, the design handoff package, finished
plans and reviews, and two screenshots of removed screens. The threat model is
now `sneck-threat-model.md`.

The code, tests, tools and installers follow. The only command is `sneck`; new
data folders, index, sidecar files, variables and backups use it. What 1.0.2
left behind is read in one module, `sneck/earlier_names.py`: an old library is
renamed once on first use with a link at the old path, the index is renamed, old
sidecar files are read and replaced on the next write, and old backups import.
Going back to 1.0.2 needs `skills-mgr db rebuild` once. Earlier names remain
there, in the installers' and the web page's upgrade lists, the upgrade notes,
the guards and tests for them, `.gitleaksignore` and other people's project
names.

The test run and the completions tool could reach a developer's real library.
`tools/gen_completions.py` reads scope names with a throwaway data folder. The
first test fix covered full discovery only: a filtered run
(`discover -s tests -p PATTERN`) imported neither setup module and moved a
library. Every test module now imports `tests/isolate_home.py` first (an empty
temporary home, and the checkout is not a project), so filtered, single-module
and in-folder runs are covered. `tests/test_isolation.py` enforces the import
and runs partial runs against a throwaway old library.

Verified on the applied tree: 4,043 tests on Python 3.11 and 3.14 (3.12 and
3.13 on the tree before the last small edits), the browser suite, smoke tests,
type, complexity, design and docs checks, a package build and a clean install,
and an upgrade from the published 1.0.2. Not run: Windows, macOS, pipx. Nothing
is committed.

## 2026-12-23: Cheaper folder scans and leftover-file check

**[SPEC]** Two checks rebuilt every parent path for each file they looked at.
`path_safety.parts_below` now compares resolved spellings as text and leaves
Windows and unusual roots to `pathlib`. Doctor's leftover-file check walks the
data folder once and skips trashed copies instead of filtering them out later.
No file is read less often than before.

Medians on the maintainer's library (2,482 rows, 565 linked skills, 6,498
entries in the data folder), old and new code in turn, laptop in power-saving
mode:

| What | Before | After |
|---|---|---|
| `doctor --json` | 329 ms | 106 ms |
| `doctor --scope all --json` | 998 ms | 686 ms |
| `scopes --no-tokens` | 347 ms | 277 ms |
| `search react --scope all --json` | 970 ms | 890 ms |
| `/api/doctor?scope=all`, warm | about 620 ms | about 320 ms |
| `/api/stats`, warm | about 370 ms | about 290 ms |

The JSON of seven commands was byte-identical to the old code apart from scan
times. Six tests compare both checks with `pathlib` and count its calls.

**[NOTE]** On this full library the Needs attention request takes about 0.42 s,
down from about 3.9 s before the 2026-12-23 speed work. The 220 ms in the table
further down came from a smaller copy (1,337 documents, three agent folders).

## 2026-12-23: The full health report reads each agent folder once

**[SPEC]** `doctor --scope all --hygiene` scanned every agent folder twice, once
for the scope summary and once for the hygiene report. Both now use the hygiene
scan. A folder whose scan reported a problem is still read again. On the
maintainer's library (2,476 rows) the command went from 3,469 to 3,031 ms
(median of 7 alternating runs). The JSON was byte-identical to the old code on
that library and on a made-up one with links, damaged files and an unreadable
folder. Two tests cover the single scan and the second read.

## 2026-12-23: Large libraries respond faster

**[SPEC]** Measured on a copy of a real library (266 active and 1,071 disabled
documents, 748 names, three agent folders). Old and new code ran in turn on
one laptop in power-saving mode, so compare the ratios, not the exact times.

| What | Before | After |
|---|---|---|
| Needs attention request, warm (median, 3 rounds) | 2,396 ms, 3,476 KB | 220 ms, 32 KB |
| Full hygiene report, warm (median, 3 rounds) | 2,396 ms | 903 ms |
| Switch a skill: change applied (median, 9 switches) | 249 ms | 61 ms |
| Switch a skill: table refreshed (median, 9 switches) | 398 ms | 215 ms |
| `list` with an empty library (median, 7 runs) | 475 ms | 199 ms |
| `scopes --no-tokens` (median, 7 runs) | 475 ms | 198 ms |
| `tokens NAME` (median, 7 runs) | 555 ms | 234 ms |
| `doctor --scope all --hygiene --json` (median, 7 runs) | 3,112 ms | 2,257 ms |

`view NAME` for a skill the library does not have got slower (146 to 198 ms),
because it now looks in the agent folders. `scopes` with tokens, `stats`,
`search` and plain `doctor` are unchanged.

What changed: text-only results are reused for unchanged text, copies of one
skill are compared once, `hints=1` sends only what the page shows, counts no
longer open documents, a batch opens only the skills it names, and a report
resolves each parent folder once. Documents
are still read from disk for every request; no file stamp is trusted.

Two faults were fixed. The list of shared skills Claude Code cannot see was
marked partial, and left empty, when an unrelated check hit its limit; on this
library it hid three skills. The skill page's automatic similar-skill check
stopped at 200 skills because the old request was slow; the new one takes
267 ms at 1,000 synthetic skills (492 ms at 200 before), so the limit is 1,000.

Equality checks against the old code: report output on three libraries (only
the bridge section differs), 3,458 validator cases, 2,192 near-duplicate
results, 720 batch plans plus their 23 refusals, 16,063 path lookups, and
reports on a library made of links, plugins and damaged files. Checks on Linux: 4,031
unit tests on each of Python 3.11 to 3.14, 207 browser checks in headless
Chrome, both smoke scripts, lint, types, complexity, docs, tokens and the
compiled page. macOS and Windows were not run. Not pushed or merged into main.

## 2026-12-22: Installer folders are never group-writable

**[SPEC]** With umask 002 (common on Ubuntu) and no `~/.local/share` yet,
`install.sh`, uv and pipx created `~/.local` and `~/.local/share` with mode 775,
so the install succeeded and the first `sneck list` stopped with "unsafe data
root". The script now starts with `umask g-w,o-w`, which its child programs
inherit; a stricter umask is kept. Folders that already exist are not changed:
Sneck still prints the `chmod` to run. Real installs with the venv and uv
methods in temporary homes failed before and worked after; a later real pipx
run with umask 002 passed too. `install.ps1` has no umask and is unchanged.

## 2026-12-22: Intermittent browser-suite timeout fixed

**[SPEC]** "Trash & backups restores an exact agent folder" sometimes waited
30 s for three reads. A test-helper fault, not a product fault: the old page can
start reads after the new page's response arrives and before the browser
switches documents, and Chrome reports no outcome for them. The new page's own
reads finished and it showed its data. `tools/e2e_v2/settle.cjs` now also
forgets pending reads once at that switch, matched by address so hash changes do
not count. Repeating the steps, the old helper hung twice (rounds 3 and 27);
the fixed one ran 193 rounds. `tests/test_browser_suite_settle.py` fails without
the fix.

## 2026-12-22: The name `sneck` settled

**[SPEC]** The owner settled the release name: `sneck`.

**[NOTE]** Before this code is pushed: rename the GitHub repository to `sneck`
and publish `sneck` on PyPI before `main` carries the new installers
(`branding/sneck/RELEASE-STEPS.md`). Committed locally; nothing pushed or
published.

## 2026-12-22: Recovery when the settings file changed

**[SPEC]** "Find the problem skill" and "Pause all skills" can no longer strand
skills. New `sneck/skill_recovery.py` turns the skills back on in the file as
it is now (ordinary preview and apply, group kind `recover`), keeps other edits,
verifies by reading again and says the true cause when it cannot write. The
search got a `rev` token on every state change, lookup of its own change by
group id and agent (no clock), "Carry on", added-skill and uncontrolled-skill
notes, an engine-limit check, counts-only notices, a busy state and a 64 KiB
body limit (also on `/api/pause`). Pause no longer refuses on top of an open
choice. A pause with a changed file keeps its banner until the skills are on or
a newer Sneck change for the agent is in effect. "Newer" is the change records' own order.
File hashes cannot decide it, because pausing twice can write the same bytes and
an old choice then looks newer. Each review finding is covered by a test in
`tests/test_recovery.py`, `tests/test_problem_skill.py`, `tests/test_pause_all.py`
or the screen tests. No new CLI command, Store method, SQLite change, archive
format change or dependency.

**[NOTE]** Decisions: names to turn on come from the change record's preimage;
skills off at user level stay off; a recovered keep-off with nothing to write
creates no undo group (the skill is turned on in Project skills); a recovery
change is an ordinary group, so undoing it restores the file with the other
person's edit. The owner approved the three new screens (problem skill, pause,
move rules) on 2026-12-22 from screenshots. That approves the design, not a
commit or a release.

**[NOTE]** Checks on the final tree, Linux only: 3,985 unit tests on each of
Python 3.11 to 3.14, 207 browser checks, typecheck, ruff, bandit, docs,
complexity, both smoke scripts, wheel and sdist build with a clean install.
Not run: macOS, Windows, PowerShell 5.1.

## 2026-12-22: Pause all skills

**[SPEC]** "Is it my skills or the agent? Let me switch everything off for a
moment and get it back exactly as it was." On the Project skills page, a
secondary "Pause all skills" button previews with nothing kept ("Turns off N
skills in PROJECT for AGENTS until you resume. Plugin skills are not
affected."), names agents that need a manual step as not paused, and applies
through `project_plans` as one ordinary change group. A banner on Skills,
Project skills and the problem-skill start form says "Paused since 14:05. 12
skills are off in PROJECT for Claude Code." with Resume, which is the group's
undo, refused when settings changed since and checked byte for byte
afterwards. `sneck/pause_all.py`; routes `GET /api/pause` and `POST
/api/pause/preview|apply|resume`. The change-group record gets one additive
optional field, `kind: "pause"` (`native_profiles._group_fields`); records
without it read as before and `last_change` reports `kind`. No new CLI
command, Store method, SQLite change or dependency.

**[NOTE]** Decisions the brief left open: the banner is shown for the newest
pause group that still has a row applied (a group with every row changed since
is not listed, so a hand edit cannot leave a banner nothing can clear; Resume
then answers `changed_since`); a group with some rows changed since keeps its
banner without Resume and names them. "Already paused" covers any agent of the
project. Any open change (not only a pause) blocks a new pause. A search does
not start in a project that has a live pause, whichever agent it picks. The
count in the banner is what the project turns off now per agent, so it can
exceed the number a pause turned off when some skills were already off; when
Sneck can’t read it the banner says "Unknown". Pause turns off every visible
skill for the chosen agents, personal and project ones, but not plugin skills.
Tests: `tests/test_pause_all.py` (engine, record and HTTP, including crash
between agents, concurrent pauses and byte-for-byte resume for Claude Code,
Gemini CLI and OpenCode, with and without an existing settings file),
`tests/test_pause_all_screen.py` and a browser scenario (pause, reload, banner
on both pages, resume, 320 px).

## 2026-12-22: Move rules into skills

**[SPEC]** New tool `#/advanced/rules-to-skills` for instruction files that have
grown long. It reads the files the contradiction check already knows (the same
list, the 256 KiB bound and the rule for links that leave the project, now
shared as `conflicts.instruction_files` and `conflicts.outside_project`), splits
each at headings outside code fences and gives every section one of three
answers (Keep as a rule, Could be a skill, You decide) with one reason and the
quoted lines behind it. The answers are deterministic word and shape signals;
there is no AI and no network. "Draft a skill" opens New skill with a valid
name, a "Use when ..." description that asks to be finished and the section as
the body, handed over in memory. `GET /api/rules-to-skills` lists files and, with
`file`, `section` and the file's SHA-256, returns one section; a file that changed
in between is refused with 409. Sneck never edits an instruction file. New
modules `sneck/rule_sections.py` (pure) and `sneck/rules_to_skills.py`
(files); `markdown_blocks.lines_with_fences` is new. No new CLI command, Store
method, SQLite change or dependency. Tests: `tests/test_rule_sections.py`,
`tests/test_rules_to_skills.py`, `tests/test_rules_to_skills_web.py`,
`tests/test_rules_to_skills_screen.py` and one browser scenario. See
@docs/08-web-ui.md.

## 2026-12-22: Faster first view, compiled page, stack decision

**[SPEC]** From typing the command to the first table row, median on one Linux
laptop with synthetic libraries: 100 skills 1,656 to about 1,030 ms; 2,000
skills 2,746 to about 1,400 ms. Repeat visit with 100 skills: 458 to about
247 ms. The gains come from opening the browser at once, preloading the first
two reads, a start-up read shared with the first request, importing AI modules
on use, reusing connections for complete static answers only, and
`webui/compiled/`, which `tools/webui_build/build.mjs` writes. The server uses
the compiled page only while its manifest matches every source file, so an
edited source still shows on reload. Every skill file is still opened, read
and hashed on every request. The compiled page needs no `unsafe-eval`. CI
fails when the compiled files are out of date.

**[NOTE]** Remeasured on the joined tree, old and new in turns, both with
Python's compiled cache, medians in headless Chrome with synthetic skills.
Start command to first row: 100 skills 1,059 to 579 ms (15 opens each); 2,000
skills 1,521 to 1,077 ms (9 each). Repeat visit: 288 to 155 ms and 843 to
351 ms. Other work was running on the laptop, so compare the two sides of
a pair and not the absolute times with earlier entries.

**[NOTE]** The owner asked to try EL4CTEO/fast-anything 3.2.0. It was built from
inspected source with install scripts off and run without network on a copy
with synthetic skills. No change to `doctor --hygiene` or `list --scope all`
passed its checks (best candidate 0.97 to 1.11 times over three runs, inside
the noise), so nothing was adopted.

**[NOTE]** Stack decision, asked by the owner. The same walk, read, hash and
light parse took 60 ms in Rust on one thread and 200 ms in Python with warm
caches at 2,000 skills, and 2 to 3 ms against about 24 ms at 100. A rewrite
could therefore save about 0.15 s and 0.02 s, while the work above saved more
than 0.6 s. Python and Vue stay; Rust stays for the picker hook, which runs
on every prompt. The owner allowed build steps and other tools on this date;
users still install nothing extra.

**[NOTE]** The owner approved the design of the launch screens. Committing and
publishing are still not approved, and the release name is undecided. The deep
gates on the earlier launch tree passed on Python 3.11 to 3.14 (3,564 tests
each) except one stale browser expectation, since corrected.

## 2026-12-22: Find the problem skill

**[SPEC]** New tool `#/advanced/problem-skill` for "my agent got worse and I
think a skill did it". Sneck turns skills off in one project for one agent,
asks after each step whether the problem went away, narrows it down by halves,
names the skill and puts the starting settings back. 60 skills take 6 to 8
questions (at most `ceil(log2 N) + 2` answers). `sneck/problem_skill.py`
holds a pure `replay(names, answers)` and a private session file
(`<data>/problem-skill.json`, mode 0600); every write goes through the existing
`project_plans` preview, apply and undo, one open change at a time. New routes:
`GET`/`POST /api/problem-skill`. No new CLI command, Store method or SQLite
change. Tests: `tests/test_problem_skill.py`, `tests/test_problem_skill_screen.py`
and one browser scenario. See @docs/08-web-ui.md.

## 2026-12-21: Launch features, first group

**[NOTE]** The owner approved the launch items in
docs/69. This entry covers the
finished parts. Nothing here is committed or published yet.

**[SPEC]** One-command install. `install.sh` and `install.ps1` reuse an
existing install, then uv, pipx, or a private environment. When no Python 3.11
or newer has `venv` and `pip`, they download CPython 3.13.18 from
python-build-standalone 20261215 and check a pinned SHA-256; all nine hashes
match the publisher's list. While the published release has only `sneck`,
they add a `sneck` alias and never replace another program of that name. Each
run ends with a self-check and one next step. Container runs passed on Alpine,
Debian 11 and 12, Ubuntu 24.04, Fedora and `python:3.12-slim`, plus uv, pipx,
no network and two `kill -9` cases. PowerShell ran only under pwsh 7.7.1 on
Linux; macOS, Windows and Windows PowerShell 5.1 have not been run. The curl
command serves `main`, so users get this only after a push.

**[SPEC]** README commands were run against the real 1.0.2 package. What 1.0.2
does not have is marked "from the next release".

**[SPEC]** Check before import. The import preview now lists validator and
local risk-scan results for each skill (`sneck/import_check.py`). It is
information only and blocks nothing that was allowed before.

**[SPEC]** Update warning. A source update names the files edited since the
install, which of them it replaces, and the snapshot that keeps them. New
source locks carry an optional per-file hash map, left out when the lock would
pass 32 KiB because released versions refuse larger ones.

**[SPEC]** Project skill sets (`project_sets.py`,
`project_plans.py`, `native_profiles.py`). It writes only to folders in the
tracking document and never where a project shares the user's own settings.
Preview, apply and undo are bound to the file contents; a failed apply restores
the files already changed. Loading takes about 0.15 s with 400 visible skills,
0.7 s with 2,000 and 4.5 s with 10,000 across seven agents. No results are
reused between requests.

**[SPEC]** "Why isn't this skill used?" (`skill_checks.py`). For each agent it
checks which copy wins, the name, the header, path rules, the description and
the skill list budget. A check says "fail" only where that agent's own
documentation says the skill is refused or skipped; otherwise it warns, or says
Unknown. The list budget loads second because it can take up to a second at
5,000 skills.

**[SPEC]** An independent review of the Python code and installers found no
critical, 8 important and 5 minor defects; all 13 are fixed with a test each.
Among them: `install.sh --uninstall --prefix` could delete an unrelated virtual
environment that had no ownership record; Project skills missed Codex's older
`~/.codex/skills`; and a skill past the 500-copy scan limit was called missing.
Such a skill is now looked up by name directly.

**[SPEC]** A second review by a different model (GPT-6.1 Terra) found 19 more
important or minor defects in code the first model had written, tested and
reviewed. 18 are fixed. Changes made one after another can now be undone in
reverse order, and the change before the last one is offered next
(`undone_file` and `pre_file` in the backup record). A renamed settings folder
is reported as uncertain, not as applied. The installer puts back a private
Python that an interrupted replacement had set aside.

**[NOTE]** Not fixed: another program that saves a settings file in the moment
between Sneck's last check and the rename can lose that save. The standard
library has no portable way to close that window; the module docstring says so.

**[SPEC]** Both models then reviewed the whole feature. Each found that the
"Why" checks ignored a skill turned off in an agent's settings. The table's
project columns read settings from the folder Sneck was started in; they now
read the project that owns the column. The skill page shows the same risk
findings as the import preview, and "Turns off" counts only skills that are
still on.

**[SPEC]** Project skills no longer offers a skill whose folder and header name
differ, or whose header lacks a name or description. Gemini CLI and Codex
compare their settings with the header name, so writing the folder name could
report "off" for a skill that stayed on. This is decided per agent, from the
copies that agent reads. These skills are listed with the
reason and what to change.

**[SPEC]** A last review of those fixes found three more, all fixed. Gemini CLI
ignores case in `skills.disabled`, checked in its source; Sneck compared it
exactly, in released versions too. A Codex path rule on a copy past the
twentieth was missed. The Codex preview counted skills that were already off.

**[SPEC]** Review of the per-agent change (2026-12-22). Fixed: the Gemini CLI
name warning ignored a header that differs only in case; the form counted
skills that none of the chosen agents read; and two agents with different
problems shared one reason, so each reason is now its own row.
A kept skill that only unchosen agents read is no longer reported as missing,
and the preview button is off when the chosen agents have nothing to change.

**[SPEC]** Screen fixes from new screenshots (2026-12-22). The local-edits
warning ran off a phone screen; a browser check at 320 and 390 px now covers
it. Phone rows in Project skills show two lines of the description. The "Why"
page says "your own Claude Code folder" when the project already has a copy,
instead of a plain "No copy in Claude Code". The update page says whether the
skill stays on or off in a full sentence.

**[SPEC]** One finding was rejected with evidence. It said the Codex launch
command drops the user's own `skills.config` rules. Codex 0.179.0 reads rules
from `config.toml` and then from `-c`, and the last match wins
(`skill_config_rules_from_stack` in `codex-rs/config/src/skills_config.rs`).
`codex debug prompt-input` with synthetic skills confirmed it: a skill turned
off in `config.toml` stayed off when `-c` turned off another. Sneck's own note
said the command "replaces" those rules; that was wrong and is corrected.

**[NOTE]** Speed. The Skills table no longer waits for History. Scans build
fewer path objects and still make every containment, link and content check.
Seven alternating pairs, median paired CPU change:

| Skills | First list | Later lists |
|---:|---:|---:|
| 200 | -6.5% | -14.6% |
| 2,000 | -21.0% | -25.3% |
| 5,000 | -19.0% | -23.5% |

Load averages were 5 to 6, so absolute times moved a lot. The time until the
first row shows in a browser at 5,000 skills did not clearly improve: one run
measured +3.5% and another -6.1%.

## 2026-12-21: Launch research and ranked feature list

**[NOTE]** docs/69 records two
research loops and a ranked, unapproved feature list. It found that the
per-project `native-profile` engine has no web screen, that archive import
does not run the skill validator or risk scan, and that a source update
replaces local edits after taking a snapshot. PyPI 1.0.2 installs only
`sneck` while README examples use `sneck`. No product code changed.

## 2026-12-21: Document the project lock versions Doctor reads

**[NOTE]** The CLI reference now lists both project lockfile versions
already handled by `lockfiles.py`. Project v2 compares the portable
`computedHash`, as documented by [Vercel's skills CLI](https://github.com/vercel-labs/skills#lock-file-content-hash).

## 2026-12-20: Less frontmatter work on the first Skills read

**[NOTE]** On the fixed 5,000-skill fixture, a profile of the first list GET
after server initialization attributed 766 ms to frontmatter parsing and
223 ms to cache sizing, out of 2,371 ms profiled. This profile identifies
where CPU work occurs; the paired timings measure latency separately.

**[SPEC]** A closing delimiter is an unindented marker, so finding it
does not need to interpret block scalars. The document size limit also
bounds the enclosed frontmatter. Single-line scalar parsing only checks
for a plain-scalar continuation when one could follow. The existing
frontmatter grammar, coercion, nesting and size limits, file reads, and
containment checks still apply.

**[NOTE]** Eleven alternating pairs against the frozen pre-change tree,
each with one empty-cache and three warm requests, measured cold wall
medians of 1,424→1,395 ms (median paired change −0.7%) and cold CPU
medians of 1,417→1,398 ms (−1.2% paired). The cold wall time was lower in
9 of 11 pairs; warm deltas were within the observed variation. All 88
responses matched byte for byte after normalizing `observed_at`.
An independent deterministic corpus also matched the old parser and
splitter on 50,003 comparisons, including error messages and size limits.

## 2026-12-20: Slim table rows, less work before paint, and faster warm reads

**[SPEC]** The Skills table requests `body=0&slim=1`. The default list still
returns its full shape. On a 2,000-row fixture, the slim response fell from
3,297,321 to 2,130,071 bytes (35%); server timings were similar. Table cells
are filled on first use and the unfiltered A–Z view uses its existing sort
order. In seven interleaved browser runs at 5,000 skills, `Model.build`
fell from 50 to 39 ms and first row after the response from 204 to 182 ms.
The 2,000-skill browser result varied with load.

**[NOTE]** The derived-document cache now holds 8,192 entries. POSIX
recursive scans construct paths only for directories with document names.
A directory listing does not replace the existing per-candidate containment
check or the document probe. Each document is still read and hashed. Merged
scans annotate instance state once after collecting all scopes.
Across seven alternating runs per version and three warm samples per run,
default `/api/skills?scope=all&body=0` medians were 24.3→23.1 ms at 200,
203.1→197.5 ms at 2,000, and 655.0→483.5 ms at 5,000 synthetic skills.
The smaller differences are load-sensitive. All three response pairs
matched after normalizing `observed_at`.
The review also added a 64 MiB budget for retained Python data so the cache
can evict larger records sooner or decline to cache a single oversized
record. This budget does not include in-flight reader copies. With the
budget in place, a second 5,000-row paired run under higher load measured
1,068→769 ms (28%); the normalized payload still matched.
Cold measurements showed a regression from sizing every individual object
on a cache miss. Batching the size checks and traversing only containers
cut the median sizing CPU from 326 to 170 ms across the 5,000 records.
At lower load, 15 paired fresh-process runs measured 959→1,011 ms wall
time and 961→1,013 ms process CPU (median paired changes +5.9% and +5.7%).
This measures an empty document cache after server initialization; OS
filesystem caches are already warm.

**[SPEC]** Deferred pages reuse the Skills load-error frame, with focus on
the page heading after a successful retry if the keyboard focus would
otherwise be lost. Embedded History has an inline error without a second
page heading. The narrow AI panel retains its Close panel button and Escape
handling before the real panel mounts, including on a load error.

**[SPEC]** Static asset revalidation uses separate gzip and identity
validators, honours encoding preferences, and sends `304` without
representation-length headers. The static cache is bounded and refuses
non-regular or oversized files. JSON outside list pages retains its
previous serialization.

## 2026-12-20: Deferred Advanced/AI scripts, read-flight memory, config diagnostics
**[SPEC]** The Skills table no longer loads the eight Advanced/AI scripts
(`screen-advanced`, `ai-request`, `ai-review-tools`, `ai-diagnostic`,
`ai-center`, `ai-panel`, `library-tools`, `tool-center`). `webui/lazy.js`
registers a stable shell per component; the first render appends the
same-origin scripts in dependency order (CSP unchanged), shows the usual
skeleton while loading and a `role=alert` notice with "Try again" on a network
failure. Scripts loaded after start-up register on the running app.
Measured by the worker at 2,000 skills, 7 interleaved rounds: scripts on
`#/skills` 35→28, JS transferred (gzip) 335,040→241,351 B, decoded JS
1,035,223→696,932 B; time to the first row was within noise (cold 548→530 ms,
revalidated 487→475 ms) because the `/api/skills` response dominates.
**[NOTE]** `read_flights` waiters again copy one shared snapshot after they
wake (as before the 2026-12-20 change) using `copy_value`. A synthetic
serialize-and-release harness with 32 readers of 2,000 skills measured
tracemalloc peak 14.59→9.78 MB and median wall time 204→126 ms, with p95
within 1%. Retaining all caller copies raised the peak from 13.36 to
13.75 MB. The harness did not exercise concurrent HTTP connections.
**[NOTE]** `ai_transport` now builds its redirect-refusing opener (including
the TLS context and CA store) on the first request instead of at import.
**[NOTE]** `doctor --explain codex` checks the project's `.codex/config.toml`
first for `[skills.bundled] enabled`, then the user config. Since Sneck
does not verify which layers Codex loaded, the bundled tier stays
unobservable even if a config declares it disabled. Codex's [config documentation](https://learn.chatgpt.com/docs/config-file/config-basic)
describes project overrides for trusted projects. `--explain
opencode` lists the `skills` array of every opencode.json/jsonc it reads:
local paths home-redacted, HTTP catalogs with credentials, query and fragment
removed and marked never fetched. Both are read-only, additive and absent
when not configured (default output pinned). Sources quoted in
`/tmp/opencode/sneck/diag-REPORT.md` and checked against
https://opencode.ai/docs/skills/ on 2026-12-20.

## 2026-12-20: Gate repairs, review fixes, static caching, rebuild and spec gaps
**[NOTE]** CI would have failed on the 17 unpushed commits plus the
uncommitted work. Ruff 0.16.8 (CI's pin) found 78 errors, all from the lazy
CLI imports (`__all__` names and `Store` annotations resolved only through
PEP 562); typing-only imports fix them and the parser still imports no
handler module. The hash-locked mypy ratchet found 32 errors (21 already in
the unpushed commits: `hygiene_codex`, `hygiene_plugins`, `native_state`,
`picker`; 11 from `loader`/`tracking` variable reuse); annotations, renames
and explicit `None` checks bring it to 0 without behaviour change. bandit
1.9.4 flagged six unannotated `picker.py` subprocess calls; each was checked
(list argv; the Codex probe's shell form is `shlex.quote`d) and annotated.
**[NOTE]** An independent hostile review (repros under
`/tmp/opencode/sneck/review-work/`) confirmed six defects, all fixed with
tests that fail on the previous code where a test is possible:
the per-request containment memo let a symlink swapped between two steps of
one GET keep the first verdict, so `webapp._serve` no longer opens one (the
per-sweep memos in `list_all`, `list_scopes` and `stats_summary` stay);
`palette.filterRows` reused haystacks after in-place edits and threw on
stale order indices (now cached per row and validated, +0.05 ms per
keystroke at 2,000 rows); lazy handler proxies broke `pickle`/`deepcopy`
(now a picklable class; CLI output identical for 11 commands); global search
turned document reuse off on a warm cache (the root is now passed);
`_int_param` let over 4,300 digits reach CPython's own error (now capped);
the Rust index reader and writers accepted `.`/`..` folder names (and `\` on
Windows). `list_scopes(records=...)` reusing the caller's snapshot is kept and
documented as a contract. The reader-hints cold-link race was refuted:
`this.m` is set before `checkedAt`.
**[SPEC]** Static assets send `no-cache` with a strong SHA-256 ETag (304 on
match) and gzip level 6 for text of 1 KB or more, computed once per file
version; HTML and API keep `no-store`; JSON stays uncompressed (docs/52) but
compact; listen backlog 64; HTTP/1.0 kept. Measured by the worker at 2,000
skills: index plus 43 assets cold 1,395,327→503,585 B (level 1; level 6 is
smaller), revalidated 29,838 B. A worker draft also gzipped JSON; its own
numbers showed the list request slower (653→698 ms), so that was dropped.
**[SPEC]** `/api/doctor?...&signals_grouped=1` (the Quality page) returns
`unavailable_signal_groups` instead of per-instance rows; CLI JSON and text
are unchanged and pinned. At 5,000 skills the response went 8,140,350→
7,038,755 B; Quality search builds one haystack per finding per refresh
(10 keystrokes 78.5→6.8 ms in Node on the real payload).
**[NOTE]** `db rebuild`/`resync` uses an index-only loader (no tokens,
hashes, observations or cache writes), one walk with husks, one `SELECT` of
existing rows and batched deletes. Interleaved medians: 1,000 skills
0.405→0.324 s, 5,000 skills 1.306→0.958 s; SHA-256 calls 10,001→0.
`tests/test_resync_characterization.py` was recorded on the old code and pins
every persisted column, counts and the doctor report for a hostile tree.
`doctor` and `export` keep the full loader.
**[NOTE]** Checked against the primary pages on 2026-12-20: Grok Build
documents `paths`, `disable-model-invocation`, `icon`, `color`, `metadata`
and legacy `globs`; Antigravity documents `disable-slash-command` and a
20,000-token budget shared by user skills, subagents, workflows and MCP
tools. `key_support.py` and docs/34 now list them, and `doctor --hygiene`
adds an additive `antigravity_listing` section with an estimate for direct
user skills, largest-first eviction order and an info finding above the
budget. The estimate prefers `.gemini/config/skills` on name collisions
and does not resolve manifests, versioned packages or workspace overrides.
**[?]** Antigravity does not document the exact token accounting or whether
the shared `~/.agents/skills` folder counts toward that budget; Sneck
includes that folder in the estimate.
**[NOTE]** Work was split across model workers in separate snapshot trees
(Hy4 Flash, DeepSeek V4.1 Flash, Muse Ember 1.1 via OpenCode Go; the
commandcode provider rejected its token). Reports and patches:
`/tmp/opencode/sneck/*-REPORT.md`, `*.patch`. Open for the maintainer:
`research-REPORT.md` items that need approval (Grok `.grok/skills` roots,
an MCP skills diagnostic, OpenCode `opencode.json` skill paths).

## 2026-12-20: Compact picker index, reader hints and scope summaries
**[NOTE]** The picker index moves to format 4 (`SNCKIDX4`,
`native/sneck-pick/FORMAT.md`): one shared term dictionary plus
fixed-width term IDs in each skill row. Partial saves copy unchanged rows
and append only new terms. Format 2 stays readable and is the writer's
fallback above the file cap. Picks and scores are unchanged: the golden
tests compare compact and format 2 scores bit for bit; width parity
(71,400 terms, 34 explain/hook pairs and one live edit) and ten fresh
parity cases with one cache rebuild matched the previous binary.
**[NOTE]** Paired p50 against the previous working tree, Rust 1.100 musl
binaries `282954ac` → `b5cfb90e`, load average 2.7–3.3. Percentages are
paired medians of time saved with 95% bootstrap intervals; 48 pairs per
warm row, 9 per recovery row.

| Measurement | 74 skills | 1,000 skills | 5,000 skills |
|---|---:|---:|---:|
| Ordinary warm hook (ms) | 3.46→2.91 | 19.28→11.74 | 102.40→57.01 |
| Saved | 15.3% [12.9, 18.5] | 39.0% [38.2, 40.1] | 44.3% [44.0, 44.6] |
| Long warm hook saved | 3.9% [2.2, 4.7] | 25.6% [24.2, 27.1] | 38.9% [37.9, 39.3] |
| First hook after an edit saved | 18.8% [9.5, 27.0] | 50.6% [47.2, 54.2] | 58.8% [54.5, 61.8] |
| Recover missing index saved | −1.2% [−10.2, 1.8] | 0.4% [−1.7, 2.9] | 5.4% [1.3, 13.8] |
| Recover corrupt index saved | −1.3% [−2.4, −0.2] | −1.2% [−7.1, 4.6] | 5.8% [4.3, 6.0] |
| Explicit cold build saved | −2.7% [−5.4, −0.1] | 1.7% [−19.9, 5.8] | −1.2% [−2.9, 2.4] |

On the 50/100/200-folder product workload, ordinary warm p50 went
3.00→2.69, 4.00→3.33 and 5.73→4.19 ms. The explicit build at 74 skills is
about 1.5 ms slower on 66 ms. An earlier revision made recovery prompts
about 7% slower at 1,000 skills because each term was binary-searched twice
against the existing dictionary. A save now builds a hash map of that
dictionary after max(512, dictionary size / 8) lookups, and gives the map
up at the save deadline.
**[NOTE]** At 5,000 skills a warm prompt still costs about 57 ms. An
instrumented profile puts about 17 ms in the per-skill `stat` freshness
scan, 8.5 ms in reading and hashing the index, 5 ms in validation and 8 ms
in ranking; starting the process costs 1.4–1.7 ms.
**[NOTE]** Gates: 161 library, 8 binary, golden and harness Rust tests;
clippy with `-D warnings`; rustfmt; 3,080 Python tests; both smoke suites.
Three end-to-end Python tests now expect format 4: the magic, the reported
`formatVersion`, and the NaN-scale corruption test, which skips the
dictionary before walking entries.
**[NOTE]** The skill reader's Similar skills card no longer calls
`/api/doctor?scope=all&hygiene=1` on open for libraries above 200 skills.
It says the check has not run, that a large library takes a few seconds,
and offers a "Check for similar skills" button. At 200 skills or fewer it
checks on arrival as before. Measured medians of that call were 189, 444,
882 and 1,801 ms at 200, 500, 1,000 and 2,000 synthetic skills. At 5,000,
opening a reader went from 8 API requests and 3.3 MB, including a 5.5 s
doctor call, to 7 requests and 5 KB. One report is shared per data version,
and superseded or closed requests are discarded. Counts such as
"1 places" and "1 files" now use the singular across the web UI.
**[SPEC]** `list_scopes(records=...)` still walks the global folder for
membership, so unindexed, malformed, husk and symlinked documents are counted
as before. It now reuses the token totals already observed in the caller's
records when the record's global provenance path matches; other rows still
load from disk. Global and all-scope `search_ranked` use one active index
query filtered by on-disk names, as `Store._search_uncached` does, rank
first, and then apply the `Store.list()` observation fields to matched rows
only. Bodies stay index-sourced. `/api/skills` rejects bad `limit`, `offset`
and unsupported paging parameters before scanning.
**[NOTE]** `tests/test_scope_search_characterization.py` was written against
the old code first. It pins CLI `search`/`stats`/`scopes`, REST
`/api/scopes`/`/api/stats`/`/api/search` and doctor `scope=all` output for
disabled, trashed, unparsable, husk, unindexed, non-ASCII, stale-index,
deleted and cross-scope duplicate skills, and for an empty library. Medians
at 50/1,000/5,000 synthetic skills, isolated data, other load present:
`/api/scopes` 14.6/251/2,037 → 15.3/145/1,292 ms; `/api/stats`
15.5/308/2,443 → 14.4/192/1,514 ms; `/api/search` 9.0/121/977 →
6.6/36.7/258 ms; CLI `search` at 5,000 1,481 → 897 ms. At 50 skills the
differences are within noise.
**[NOTE]** Picker round four. Folder `stat` calls run on up to four threads
at 256 folders or more, ahead of the unchanged in-order claim pass. The hook
exits right after its last flushed write instead of freeing memory, and the
index read no longer zero-fills its buffer. Library functions free their
memory as before; an earlier draft that leaked their scratch data was
rejected for a 0.04 ms gain. Paired against the format 4 binary, time saved:
50/100/200 ordinary 4.7% [1.2, 9.5], 5.7% [3.4, 7.3] and 7.9% [5.7, 10.6]
(2.88→2.60, 3.04→2.91, 4.17→3.84 ms); 74/1,000/5,000 warm 5.2%, 6.6% and
4.4% with one CPU. On all eight CPUs, warm prompts at 1,000 and 5,000
skills saved 13.7% [11.1, 14.4] and 11.0% [10.0, 11.5] (11.08→9.62 and
47.49→42.51 ms). All outputs matched, including edit, recovery and build
runs. New tests compare the threaded and sequential scans on a mixed tree
(symlinks, disabled-only folders, Codex files, a non-UTF-8 name, 5,001
folders, an expired deadline) and check that the session file and index
are complete after the process exits.
**[NOTE]** CLI start-up imports only what the command needs. Doctor,
hygiene, AI, installer and picker modules load inside their handlers;
`sneck.cli` keeps every adapter name through lazy module attributes,
and no test was changed. With cached bytecode at 50 skills, median of
seven: `--help` 200→38 ms, `list` 174→79 ms, `search` 204→78 ms, `view`
203→71 ms, `validate` 195→71 ms, `stats` 194→72 ms and `picker status`
207→79 ms. Without bytecode, `--help` went 1,003→161 ms. Forty read-only
and error commands gave the same output and exit codes as before. The web
server's own imports are unchanged.
**[NOTE]** The web UI's skills table waits for `/api/scopes` and
`/api/skills?scope=all&body=0`, which already share one `list_all` scan.
With 2,000 global skills (bodies 2–20 KB) plus 372 agent copies, that wait
was 905 ms cold and 746 ms warm. The main cause: `document_reuse_worthwhile`
added the cache's own entries to the new scan's count, so after the first
request the 4,096-entry bound turned reuse off and every global document
was parsed again. It now counts only entries outside the scanned root.
Documents are still read and hashed on every request, and any change in
bytes is reparsed. Other changes: token counts cached by content hash,
string paths and `os.scandir` on hot paths, a per-request memo of
successful containment checks for GET and HEAD only, one copy per waiter
for shared reads, and faster frontmatter fast paths. Medians, 200 → 2,000
skills: table cold 151→88 / 905→504 ms, warm 78→43 / 746→259 ms;
`/api/stats` warm 57→38 / 660→233 ms; `/api/tracking` warm 30→22 / 86→47 ms.
JSON was identical apart from `observed_at`. The old and new frontmatter
parsers agreed on all 5,538 parses of 2,769 real `SKILL.md` files on this
machine (LF and CRLF), including 18 errors, and on the differential test's
fuzzed corpus. New characterization tests edit, rename, add and delete
global and mirrored skills between requests, including a same-size edit
that keeps the modification time. Two read-path test spies now watch
`loader.read_skill_text`, since documents are opened by string path.
**[NOTE]** Typing in the Skills filter cost 10–21 ms per keystroke, mostly
in Vue re-rendering all 200 status squares of the 50 visible rows, even
when the rows had not changed; the match itself took under 1 ms. Rows are
now a small stateless component, each row's search text is computed once
per data refresh, and the sort runs once per refresh or sort change. The
no-match suggestion uses a bounded edit distance. Median flush per
keystroke went 9.8→3.5 ms at 200 skills and 13.7→3.8 ms at 2,000; a
keystroke that leaves the visible rows unchanged went 16.7→3.3 ms. A new
test compares the old and new filters across sorts, non-ASCII text,
special characters and a refresh that changes descriptions; all 193
browser checks passed.
**[NOTE]** Skipping the read and hash when a file's stat is unchanged
would save roughly another 20–25% of the warm wait, but would miss a
same-size edit within the clock's resolution. That is left to the
maintainer.
Evidence: `~/.local/share/sneck-picker-work/picker-round3-lead/integrated6-PiO7pGiL/`,
`picker-round4-small-5dXCnl/`, `picker-round3-profile-r3p8512/` and
`project-audit/` (`REPORT.md`, `REAL-LOAD.md`).

## 2026-12-19: Picker workload and candidate measurements
**[NOTE]** No public representative count of installed or enabled agent
skills per person was found. Published personal audits report examples
around [97](https://besk.tech/articles/claude-code-skills) and
[155](https://zerodraftlab.com/claude-skill-usage-count), with a
[346-folder](https://dev.to/omerbinsaleem/346-skills-installed-53-with-a-recorded-call-4ne0)
setup also reported. These are self-reported and count different scopes.
The 50–200 range is a prioritization assumption; the 5,000 candidate
limit remains an edge stress case.
**[NOTE]** On the added synthetic 50/100/200-folder workloads, the verified
round-two binary's ordinary warm p50 was 4.60/6.23/8.93 ms, compared
with 4.53/6.22/8.85 ms for its carried control. On a long prompt that
actually returned a suggestion every time, p50 was 19.57→17.22,
20.24→18.19, and 25.20→22.66 ms. Each row uses 48 pairs.
**[NOTE]** The independent round-three holdout had 123 prompts. The frozen
lexicon/top-five candidate matched the strict baseline: 37 correct, three
wrong, one unnecessary suggestion and 40 misses on 108 non-ambiguous rows.
The character-trigram diagnostic raised correct suggestions to 52 but
also raised wrong suggestions to four. It failed the false-suggestion
criterion, so the production ranker remains unchanged.
**[NOTE]** The local BM25 scan uses checked slices and a smaller
validation-only loop after passing the final query term. Its paired
ordinary warm p50 at 74/1,000/5,000 was 3.36→3.25, 20.86→19.55,
and 92.03→86.18 ms; p95 was 3.67→3.61, 21.86→20.79, and 100.76→93.84
ms. At 50/100/200, the same change measured 3.01→2.95, 4.01→3.80,
and 5.85→5.51 ms p50. Scoring order, thresholds, cache validation, and
freshness rules are unchanged. The worker's bitwise comparisons included
valid payloads, truncations, and 5,120 synthetic mutations.
At 5,000, the median of the paired warm reductions was 6.5% (paired
bootstrap interval 5.9–7.1% for this workload). Final-tree gates passed:
140 Rust tests, the 26-step differential, ten fresh parity cases with one
cache rebuild, 3,080 Python tests, 193/193 browser checks, both smoke
suites, the docs, complexity and token checks, macOS and Windows
cross-compile checks, and local x86_64 Linux wheel installs with the hook
smoke test. Holdout predictions and explanations were unchanged.
**[NOTE]** A compact term-layout prototype reconstructed all 4,998 enabled
payloads byte-for-byte on the 5,000-folder fixture. It estimates a 32.3→17.8
MB full index; its payload-only read and validation stages measured
12.74→6.90 ms and 31.96→2.14 ms respectively. It is not a hook benchmark
and does not measure rebuilding, freshness, or ranking in the new layout.
Evidence: `~/.local/share/sneck-picker-work/picker-round3-lead/`,
`picker-round3-quality/`, `picker-round3-holdout/` and `picker-round3-adoption/`
under the same work directory.
## 2026-12-19: Picker cold builds and long-prompt checks
**[NOTE]** The tokenizer folds ASCII directly and borrows each word from the
folded text before stemming it. Hook and explain share the prompt guard;
approval checking stops at the fourth word and explicit skill mentions use a
lookup in the sorted index. Ranking stops classifying pasted lines once
its request prefix is full and retained text has ruled out the fallback.
A validated index without mirror-kind entries
does not need mirror groups or their matching state. File, policy, and
mirror-equivalence checks retain their previous coverage.
**[NOTE]** The control is `bd209159` plus the preceding uncommitted picker
improvements (`641c0e50c747`). Rust 1.100 musl binaries ran new prompts on
the same synthetic workload per pair: 74, 1,000, and 5,000 candidate
folders (72, 998, and 4,998 enabled entries). All 6,074 serialized entries
had matching kinds and payload bytes. Cold refers to the picker index;
the OS page cache was left alone.

| Measurement (ms, control → candidate) | 74 skills p50 / p95 | 1,000 skills p50 / p95 | 5,000 skills p50 / p95 |
|---|---:|---:|---:|
| Ordinary warm hook | 3.41→3.36 / 3.78→3.91 | 20.02→20.02 / 21.53→20.98 | 89.66→89.89 / 91.49→91.01 |
| Long warm hook | 28.90→12.75 / 32.25→14.42 | 45.83→29.57 / 48.26→32.46 | 115.39→99.52 / 118.73→102.73 |
| First hook after edit | 7.14→6.76 / 14.85→8.26 | 45.10→44.23 / 62.36→45.68 | 220.45→223.46 / 233.24→235.26 |
| Recover missing index | 97.00→87.92 / 108.73→92.21 | 1,301.34→1,143.17 / 1,364.95→1,198.80 | 7,943.04→7,165.13 / 8,078.82→7,479.38 |
| Recover corrupt index | 98.29→88.88 / 98.48→91.65 | 1,323.56→1,161.36 / 1,458.54→1,183.50 | 8,124.20→7,286.55 / 10,763.40→9,096.53 |
| Explicit cold build | 85.05→62.32 / 88.73→65.19 | 1,085.13→764.99 / 1,124.56→782.00 | 7,046.78→4,833.81 / 7,656.85→5,285.32 |

**[NOTE]** Warm results use 48 pairs. An initial ordinary 74-skill p95
regression (10.92→21.96 ms) did not repeat. Ordinary p50 and the
5,000-skill edit time were essentially flat in the final run.
Timed long prompts were silent in both arms. Separate fresh cases check
that a long positive prompt still fires and late opt-out and explicit
skill mentions suppress it. The timed opt-out case has little median
change; at 5,000 its 12-sample p95 was 7.31→8.96 ms.
Edits, recovery, and explicit build use nine pairs
per size (p95 is the sample maximum). Recovery sums hook time until a fresh,
complete index, excluding status probes; first and ready output matched in
all paired trials. At 5,000, median recovery took 14→13 prompts for a
missing index and 15→13 for a corrupt one. One final corrupt-index baseline
trial needed 19 prompts; its pair finished within 16. In an earlier
missing-index trial the baseline was still building at the 16-prompt cutoff.
**[NOTE]** Early-off medians were 1.71, 1.72, and 1.73 ms versus 100× ordinary
warm goals of 0.034, 0.200, and 0.897 ms. That path omits stdin parsing and
freshness checks. Baseline profiling at 5,000 measured 52.60 ms for strict
index loading and 16.10 ms for enumeration. These are measured costs of
the current process and synchronous-check design on this machine.
**[NOTE]** A worker independently labeled and froze 119 new prompts before
either binary was scored. All hook predictions and full `explain` responses
matched. Among 101 non-ambiguous prompts, each binary gave 54 correct, three
wrong, no unnecessary suggestions, 14 misses, and 30 correct abstentions.
Among 18 ambiguous prompts there were 13 accepted suggestions, one accepted
abstention, and four misses. At the current rank order and with the existing
guards, even an oracle that knew when to emit the top candidate would still
miss 10 positives. Seven of the 14 misses had an acceptable top candidate;
the other seven and all three wrong suggestions require a change in which
candidate ranks first. That caps gate-only error reduction on the set at 1.7×.
The right skill was present in the raw top rank for 61 of 71 positives and
in the top five for 68. The hook got one of seven non-English positives
right; that subset is too small to generalize across languages.
The 100× error target would be about 0.17%; even zero errors in 101 independent
trials would have a one-sided 95% upper bound of about 2.92%. These curated
labels do not establish live-agent task completion.
**[NOTE]** A follow-up stops classifying pasted lines once the ranker's
request prefix is full and the fallback is no longer possible. Compared
with the preceding optimized candidate, long-hook p50 fell
25.01→13.12 ms at 74, 41.77→29.89 ms at 1,000, and 113.20→101.79 ms at
5,000. The scratch prototype matched all 44 full `explain` outputs on
generated prose, logs, and multilingual prompts. The one-skill edit repeat
did not reproduce the first 1,000-skill p95 regression.
The independent review of the bounded extractor found no parity defect;
the measurement audit reproduced all 76 aggregates in the main raw file.
The final binary passed 139 Rust tests, 26 differential hook scenarios
and ten fresh policy, conflict, and long-prompt cases. The cache-upgrade
case rebuilt the old index once. Windows x86_64 and macOS arm64 cross-checks
compiled; native runtime verification is a separate release gate.
Python discovery passed all four shards covering 3,080 discovered tests;
Chromium passed 193/193. The pure wheel, source distribution, and both Linux
x86_64 wheels passed packaging checks. A clean manylinux installation
verified suggestion, repeat suppression, and a new session for both agents.
Evidence: `~/.local/share/sneck-picker-work/picker-round2-uVH2N5Sp/`.
## 2026-12-19: Picker latency and benchmark preflight

**[NOTE]** The index checksum reads full eight-byte words directly and still
zero-pads the final partial word. The checksum algorithm and index layout
are unchanged. In 44 paired Linux x86_64 musl runs per synthetic catalogue, with
warm indexes and the runner pinned to one CPU, median hook time fell from
3.71 to 3.24 ms (74 skills), 31.62 to 22.94 ms (1,000), and 148.73 to
119.40 ms (5,000). Baseline and candidate had identical hook output across
26 synthetic edit, policy, repeat and index recovery steps.

**[NOTE]** Rebuilding an index now serializes entries directly into the output
buffer. At 5,000 synthetic skills, the hook after a one-skill edit took
171.43 ms median, down from 205.30 ms with the checksum change alone
(26 paired runs). The checksum and serialization changes alone read old
indexes without rewriting them.

**[NOTE]** Index validation now recognizes ASCII terms directly and still
validates non-ASCII terms as UTF-8. Against the preceding optimized build,
this reduced the 5,000-skill warm median from 72.91 to 65.81 ms in 34 paired
synthetic runs. The existing source hash rule invalidates older indexes once
because the semantic validator source changed; the on-disk layout is unchanged.
The final binary's 44-pair comparison against `bd209159` measured warm
medians of 3.51→2.89 ms (74 skills), 22.11→14.60 ms (1,000),
and 101.48→64.25 ms (5,000).

**[NOTE]** A cold explicit build can use up to four workers for independent
skill reads and scoring, then merges entries in the original order. In nine
paired 5,000-skill builds, median time fell from 4.14 to 3.46 seconds.
Prompt hooks and builds with an existing partial index retain the sequential
path. Output layout and ranking behavior are unchanged.

**[NOTE]** The local launch harness rejects missing follow-up results, passes
host stdin directly to the hook, and verifies launch task labels and fixture
cleanliness. A failed or missing picker hook record stops new jobs from
starting. Running independent checks on separate copies reduced median
offline preflight time from 10.10 to 6.44 seconds over three paired runs.
The final offline suite passed all 12 task checks and 39 tests; the live
launch gate remains open.

## 2026-12-18: Skill picker local integration

**[SPEC]** `sneck picker` installs a Rust prompt hook for Claude Code and
Codex. The picker uses personal skills only and suggests at most one validated
skill name. Above 5,000 candidate skill folders, the hook stays silent and
status explains the limit. A fresh preview and install can rebuild an
incomplete index without changing an already-current hook configuration.
See @docs/68-skill-picker-design-2026-12-18.md.

**[NOTE]** Local verification ran 136 Rust tests and 3,080 Python tests
(16 skipped, no failures). The Linux x86_64 wheels passed package checks,
and the installed manylinux wheel passed the repeat-window check for both
agents. Chromium closed late during the combined gate; a standalone rerun on
the same code passed all 193 browser checks. Live-project benchmarks and
runtime wheel checks on other platforms remain open.

**[SPEC]** Static shell completions use the built-in scope catalogue plus the
supported project scope names. Generating them from a project with skill folders
no longer duplicates those names or offers project scopes as `sync --from` sources.

## 2026-12-18: Browser e2e waits for observed UI and file conditions

**[SPEC]** `tools/e2e_v2/browser.cjs` now waits for the AI panel's loading
status to clear before asserting Shorten form state and the inline connection
form's disabled state. The preselected concise folder, overlap skill, AI
panel values and restored focus are read through condition waits rather than
immediate checks. Fixed sleeps for file writes, restores, navigation,
template-lookup completion, stale history, Undo, Skip link and zoom use
observed DOM or filesystem conditions (`waitForFunction`, `waitFor`,
`response.finished()`, and a bounded `waitUntil` poll at 25 ms / 5 s). The
simulated slow `/api/batch/execute` route delay and the focused "F makes no
retry while an error is shown" wait remain deliberate timing checks.

**[NOTE]** With a 200 ms delay in the test's `/api/ai/settings` route, the
original enabled-state test failed 2/2 (`true !== false`) and the fixed test
passed 2/2. The full headless Chromium suite passed 193/193 scenarios twice
(`failures: 0`): once clean and once with one bounded busy loop pinned to
CPU 0 (load1 3.85 at start). `check_docs.py` passed.

## 2026-12-18: Plain multi-line frontmatter scalars

**[SPEC]** A plain YAML scalar in frontmatter may continue on following lines indented more than its
key, starting either after `key:` or on the next line. Sneck folds those lines as YAML 1.2 does: single
spaces between ordinary continuation lines, line breaks for blank lines, and leading and trailing
whitespace removed. Comments before the value and a trailing comment on the last line are accepted.
A comment line inside the scalar, `: ` or a trailing `:` in a continuation, a key-like continuation,
tab indentation, and a continuation after a quoted or flow value are still rejected with
`FrontmatterError`. Nested mappings and lists directly under a key keep their existing behavior, and
tabs inside scalar content are preserved. This fixes the Prettier-wrapped form used by
`vercel-react-native-skills`.

**[NOTE]** A test changed with the rule: `test_malformed_block_mapping_is_clean_error` used
`name: valid` followed by an indented line, which is now valid YAML plain folding. It uses a key-like
continuation instead, which stays malformed.

**[SPEC]** Review follow-up: plain scalars now use a plain-only comment splitter, so `'` and `"` are
ordinary characters there and a later ` #` still starts a comment. This fixes multi-line comments
that were previously folded into the value and fixes the same single-line fault in plain mapping
values, nested values, inline mappings, and list items. Quoted and flow values keep the quote-aware
splitter. Inline list mappings now pass the real key column after `-` and any padding spaces, so a
line at that column is rejected as a malformed key instead of forming a continuation.

**[NOTE]** Edits keep the folded value when the body or another field changes, and a no-op edit
leaves the file bytes unchanged. Compared with PyYAML 6.0.1 in a throwaway environment over 975
generated documents: 353 agreed on value, 572 were rejected by both, and 50 differed. Of the
differences, 14 were tabs in scalar content or after a colon, which YAML 1.2 allows and PyYAML
rejects; 24 were Sneck's existing single-line leniency for invalid `: `, trailing `:`, or leading
`- ` and `? ` values; and 12 were quoted or flow values on the next line, explicit `?` keys, or an
indentless sequence, which Sneck's subset does not parse.

## 2026-12-18: Second reviewer fixes for Codex roots, project state and validation text

**[SPEC]** The CLI text renderer now groups `validation` findings by severity
and explanation, printing one summary line per group with its count; the JSON
report is unchanged. The Codex listing reads the project configuration-layer
root `<project>/.codex/skills` first when `<project>/.codex/config.toml` exists,
and walks `.agents/skills` from the repository root down to the supplied
folder, matching Codex 0.177.4 root order and path de-duplication. Claude
project scanning now marks the project source `partial` with a stated reason
when no `.git` repository root is found above the starting folder. Plugin
skill scans de-duplicate records by resolved path so a symlink alias or loop
does not inflate `observed`.

**[NOTE]** Added a live test that runs `codex debug prompt-input` in a fake
home and project and compares root order and skill names with the Doctor
report. Existing CLI project-root tests now expect the current directory for
`codex` and `agents` hygiene scopes as well as `claude-code` and `all`.

## 2026-12-18: Reviewer fixes for listing status, project ancestors and plugin sources

**[SPEC]** An under-budget Claude Code listing is always `incomplete` because
bundled skills are never counted; `within_budget` is no longer returned by the
Claude section and legacy payloads render as incomplete in the Quality card.
The project Claude skill scan walks from the supplied directory through its
parents to the nearest `.git` repository root, keeps identity de-duplication,
and passes the loader error collector so unreadable roots add `claude-listing`
degraded evidence. Marketplace-installed plugin skills ignore `skillOverrides`.
Managed `enabledPlugins` are read from the documented platform
`managed-settings.json` and alphabetical `managed-settings.d/*.json` files;
command-line `--settings`, `--add-dir` and non-file managed sources are stated
as unobserved in `partial_reasons`. Relative plugin `installPath` values,
missing manifests and non-boolean `defaultEnabled` values degrade instead of
counting. Plugin roots are de-duplicated by resolved path, shadowed project
skills-dir plugin copies are skipped, and synced skill names with control or
format characters are excluded under `refused_name` with degraded evidence.
The Codex description explanation now says only the user config layer is read.

**[NOTE]** The CLI text renderer collapses repeated `validation` findings with
the shared explanation into one summary line with the count; the JSON report
is unchanged. Existing tests changed: `test_claude_listing.py` expects
`incomplete` for under-budget Claude listings, and the branch's Quality-card
test expects `within_budget` to render as incomplete. New synthetic tests cover
nested projects, unreadable project roots, managed settings and `.d` files,
marketplace override immunity, relative and root install paths, oversized
settings, odd `enabledPlugins` and `defaultEnabled` types, two plugins sharing
a skill name, project equal to home, shadowed skills-dir plugins, symlink
loops, control characters, `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, read-only
operation and the collapsed validator line.

## 2026-12-18: Doctor counts the Codex roots and synced Claude sources

**[SPEC]** The Codex listing section now follows Codex 0.177.4's read-only
discovery order: `$CODEX_HOME/skills`, `~/.agents/skills`,
`$CODEX_HOME/skills/.system`, enabled plugin skill roots from
`$CODEX_HOME/plugins/cache` in sorted plugin-level order, and project
`.agents/skills` when a project root is supplied. Skills whose resolved
`SKILL.md` is the same real file through directory links count once from the
first root; skills with the same name in different folders both stay. On this
machine the line reports `~/.codex/skills 81`, `~/.agents/skills 33`,
`~/.codex/skills/.system 4` and `~/.codex/plugins/cache 7` for 125 listed
skills. System skills follow the user config's `skills.bundled.enabled` and
enabled plugins follow `[plugins]` with `_default.enabled`; an unreadable or
invalid plugin or settings value leaves that source uncounted and makes the
status `unknown`. Each root reports observed, listed and duplicate counts under
`sources`. Doctor still does not run Codex or read its installed version.

**[SPEC]** The Claude Code listing section now counts synced skills from
`~/.claude/skills/synced` as `anthropic-skills:<name>` and synced plugins from
`~/.claude/plugins/synced`, in addition to personal, installed plugin and
project skills. Synced plugins default on unless settings set
`<name>@synced` to false or `syncClaudeAiPlugins` is false, and synced skills
are skipped when `syncClaudeAiSkills` is false. Stale synced plugin folders
without the `.in_use` marker are ignored when markers exist. The scan reads
only file names, plugin manifests and `SKILL.md` files; it does not read
account files. `user-invocable: false` stays in the listing budget because
Claude put its description in context, while the init event omits it because
users cannot type it; `disable-model-invocation: true` is excluded from the
model listing while still appearing in the init list. The CLI and Quality
card report the new source counts.

**[NOTE]** The two personal-skill count differences on this machine are the
three `disable-model-invocation` personal skills (`grill-me`, `handoff`,
`prototype`) that the init list includes but the model listing excludes, and
`shadcn`, which has `user-invocable: false` so the init list omits it while
the model listing includes it. `vercel-react-native-skills` has a valid plain
multi-line `description` that the current parser rejects, leaving its
description empty; the separate `fix/frontmatter-plain-multiline` branch
fixes that parser, and it does not change the entry count. No existing test
was changed in this follow-up; new fixture tests cover synced sources, Codex
root order, canonical de-duplication, same-name folders, system and plugin
enablement, and Windows-safe paths.

## 2026-12-18: Doctor reports the real Claude and Codex skill listings

**[SPEC]** `doctor --hygiene` now reports the Claude Code skill listing from
every source Sneck can observe on disk: personal skills, enabled plugin skills
and the project `.claude/skills` root. The `sources` block reports observed and
listed counts per source and marks bundled skills as not counted because they
ship inside the Claude Code program. The real listing is therefore larger, and
confidence is `partial`. The later reviewer-fix entry above replaces the
initial status threshold with `incomplete` for every under-budget observed
Claude total. The CLI uses the current working directory as project context
for hygiene with scope `claude-code` or `all`; the web UI keeps its selected
project context.

**[SPEC]** Claude plugin skills reuse the existing `.claude-plugin/plugin.json`
discovery. Installed marketplace plugins are read from `installed_plugins.json`
and enabled by `enabledPlugins` in user, project and local settings with the
documented precedence. Skills-dir plugins use `defaultEnabled` unless settings
override `<name>@skills-dir`. Plugin skills are namespaced as
`<plugin>:<skill>`. Disabled skills, unreadable documents,
`disable-model-invocation: true`, hidden overrides and duplicate names from a
lower-precedence source are excluded and counted in `excluded`. An unreadable
or missing plugin folder or settings file degrades the report and makes the
status `unknown`.

**[SPEC]** The Codex listing section reports `description_listing`: Codex CLI
0.176.0 and later omit descriptions by default, and setting
`[features] omit_skill_descriptions = false` in the user config turns them back
on. Names-only estimates count names and file locations without descriptions.
Doctor does not run Codex or read its installed version, so the rule is marked
version dependent. The CLI prints a description-mode line beside the listing
estimate.

**[NOTE]** Five existing Codex listing tests in `test_codex_listing_and_size.py`
now write `[features] omit_skill_descriptions = false` in their fixture because
they test description rendering, the 1024-character cap and description-budget
overflow, which only apply when descriptions are included. New synthetic
fixtures in `test_doctor_listing_sources.py` cover plugin sources, missing and
unreadable plugin folders, duplicates, a project with no `.claude` directory,
paths with spaces, and 10,000 records. No CLI command, flag, Store method,
SQLite schema, dependency or network call was added.

## 2026-12-17 — Links, keys and 131 code scanning alerts

**[SPEC]** Every open code scanning alert has a verdict in @docs/67-code-scanning-triage-2026-12-17.md. Nothing was
dismissed on GitHub. Checking them found the first three problems below; all were reproduced on `main` first.

**[SPEC]** A Library entry that is a link is never changed through: `path_safety.writable_skill_entry` refuses create,
add, edit, enable, disable, remove, purge and restore, and names the target. Before, they acted on the target, and
purge deleted it. Import still skips such an entry. Agent scopes keep their own rule (SCOPE-3). Links are read from
the entry's own `lstat`: a symbolic link, or a Windows reparse point such as a directory junction, on Python 3.11 too.

**[SPEC]** A document that links out of its skill folder is not read (`documents.document_link_escapes`). The skill is a
`link_escape` row with no text. Library edit, toggle and snapshot restore refuse any linked document, as agent scopes
do. Text indexed by an older version stays in the index until `db resync`. A linked skill folder is unchanged, and
reading 3,000 skills takes as long as before.

**[SPEC]** A key or token must be printable ASCII without spaces, checked before a request is built. `http.client` puts
the whole header value in its error, so a line break inside a key repeated the key to the user.

**[SPEC]** `resync` drops the active row of a folder without a document, so it leaves the same active rows as
`db rebuild`. A folder such as `.cache` is scanned once, not twice. The mutation triage below found both.

**[NOTE]** Eval input files in subfolders are read on Windows too. `ai_evals._case_file_text` splits the relative path on
`/` before containment, as `archive.py` does; a Windows `Path` turns `/` into the backslash the guard refuses.

**[NOTE]** One existing test changed with the rule: `test_bounded_file_reads` asserted that `evals/evals.json` follows
a link out of its skill folder. It now asserts that a link inside the folder is followed and an outside link counts as
missing. The skill reader still answers 400 for a linked document, now saying it is a link outside the folder.

**[NOTE]** Mutation triage of the 2026-12-13 survivors: 346 of 482 in 28 functions of `scopes.py` and `store.py` are now
caught, each run against its mutant twice. The other 136 are message text, SQL case or code with the same effect.

## 2026-12-17 — Playwright 1.66.0 and a clean type check

**[SPEC]** The browser suite uses Playwright 1.66.0. Its Firefox 1586 build no longer ends the page process in the Needs
attention F7 scenario, the reason 1.65.2 was held back. It reports an exact 44px box as 43.9999986, so the touch target
checks now share one limit that allows 0.01px of float error; with the app's target set to 43.9px the check still fails.

**[SPEC]** `typecheck-baseline.json` is empty: mypy reports no error in `sneck`, so any new one fails CI. The last 60
were mostly signatures that understated what a validator accepts. Three internal calls now refuse bad input with a
`StoreError`: a skill name that is not text in `safe_scope_skill_path`, an agent without a config folder in
`config_root`, and an unknown operation in `read_registry`. The type check found them; no user action that reaches them is known.

**[SPEC]** The idle-lock check reads the lock's own depth instead of `RLock`'s private `_is_owned()`. Tests cover a lock
held twice and released once, one held by another thread, and one fully released.

## 2026-12-17 — Research: why installed skills go unused

**[NOTE]** Cited research and a measurement on this machine: @docs/67-automatic-skill-selection-research-2026-12-17.md.
Two findings bear on existing reports. `doctor --hygiene` counts only the `claude-code` scope when it estimates the
Claude listing, so it said "within budget" while the delivered list cut 87 of 133 descriptions. Codex 0.176.0 and
later list skill names without descriptions by default, which the Codex listing report does not mention. No code
changed.

## 2026-12-17 — Weekly Firefox hang, release SBOM, multi-target sync, typing and mutants

**[SPEC]** `sync` to several targets: a target that is damaged (both documents), locked by another process or unsafe is
now left unchanged and listed under `skipped`, and the targets after it still sync. Before, it raised out of the loop
after earlier targets had been written, so the caller saw only an error. Alone, such a target still fails with its own
error and status.

**[SPEC]** A list or object where a saved review's status, a sync strategy, a source-lock kind or state, or a registry
cache state belongs is refused with a reason; it was a raw `TypeError` (HTTP 500). An Anthropic-compatible answer block
whose `text` is not text is ignored, as on the OpenAI path.

**[SPEC]** `tools/sbom.py` describes the copied Lucide shapes. Since 2026-12-13 the package ships
`lucide-LICENSE.txt`, which the SBOM refused as unlisted, so the next release would have stopped there. A test now
builds the SBOM from every vendored file the package ships.

**[SPEC]** An agent copy's `lines` no longer counts the final newline as an extra line, so identical bytes report the same
number in the Library and in an agent folder.

**[NOTE]** The weekly Firefox run of 2026-12-16 hung until its 15-minute limit. Firefox never reports an outcome for some
routed requests that a navigation cuts off (4 of 60 navigations in an isolated probe, 0 of 60 in Chromium), and the suite
waited for one. `tools/e2e_v2/settle.cjs` now waits only for the new page's reads, with a limit, and a scenario without
a result after four minutes is named and ends the run.

**[NOTE]** Playwright 1.65.2 (Dependabot 32) is not adopted. Its Firefox 159 build ends the page process with a
segmentation fault in the Needs attention F7 scenario (2 of 2 CI runs, every local run). The page still answers 1.5 s
after "Skip for now" is clicked and dies only when Playwright's next role lookup runs, so nothing points to the app
itself. Firefox 151 under Playwright 1.61.0 passes the whole suite.

**[NOTE]** The build lock moves to build 1.6.1, packaging 26.4 and pyproject_hooks 1.3.3 (Dependabot 29, 30 and 31):
hashes match PyPI, and the wheel and sdist built with the old and new tools hold identical files. The release checks
(clean install, upgrade from 1.0.2, AI check, SBOM) were rehearsed on a fresh build. No release was made.

## 2026-12-14 — Sealed icon files stay byte-exact on Windows

- CI on `main` (run 49144835001) failed two `test_design_match` tests on the Windows runners only (Python 3.11 and 3.14): `core.autocrlf` rewrote the LF endings of the sealed agent icons and of `lucide-LICENSE.txt`, so the byte comparison in `tools/check_design_match.py` saw "an agent icon that is not one of the files".
- `.gitattributes` now marks `branding/sneck/icons/agents/**`, `branding/sneck/icons/lucide/**` and `SHA256SUMS` as `-text`, and pins `sneck/webui/static/vendor/lucide-LICENSE.txt` to `eol=lf`, as the repo already does for its other byte-checked files.
- Reproduced with a `core.autocrlf=true` clone (2 failures), then green there and on a normal checkout: `test_design_match` OK, `check_design_match.py` 0 known gaps, `check_package_data.py` passes.

## 2026-12-13 — Pre-merge checklist path restored

- `docs/PRE-MERGE-CHECKLIST.md` line 17: a text replacement had changed the local `.autogit` path to a folder that does not exist. It points at the canonical checkout's `.autogit` again, as on `main`.
- Checked on this tree before the push to `main`: unittest discovery 2,662 tests OK (14 skipped) on Python 3.11 and 3.12; `tools/factory/gates.py full` GREEN, 11 of 11 including the browser suite; `check_design_match.py` 0 known gaps; smoke_store, smoke_web, check_docs, check_complexity, check_design_tokens and check_package_data pass.

## 2026-12-13 — Boards and design system follow Grok Build, Gemini CLI and Antigravity

**[NOTE]** Branch `claude/sneck-artifacts-ff779e`, not pushed, after the merge of `claude/agents-grok-antigravity`
(`89ef9089`). The owner's decision on `designs/SYNC-2026-12-13.md` §4 row 7 is built and drawn: Cursor reads Grok Build
("formerly Cursor" as a grey chip in What to track, a "Formerly" line in its details and under the name in the column
menu), Gemini reads Gemini CLI, and Antigravity is a column (`antigravity`, `~/.gemini/config/skills`, shown only
when the folder exists) with its own icon. `designs/sneck_sync/catch_up_agents.py` (safe to run twice, `--check`)
draws it on 40 boards in light and dark; `sync_boards.py` and `sync_design_system.py` brought the Antigravity icon
rule into every board and `bundle.css`; the design-system README, previews and brand kit say Grok Build. The check
(`tools/check_design_match.py`) now also fails a current board that names an agent Cursor or Gemini, says "Found
Gemini", or shows Gemini CLI without Antigravity. The wireframe was rebuilt (51 boards). The merged app was looked at
on made-up skills (Skills table, column menu, What to track, Help, Search; light, dark, 390 px) and matched the
boards. **Not drawn:** an Antigravity row in the Add to agent dialogs, and Command Code in the first-launch scan list.
The four public artifacts are still not updated; their files are prepared (`designs/publish/SEND.md`).

## 2026-12-13 — The app matches the Sneck boards: official agent icons and Lucide

**[NOTE]** Branch `claude/sneck-artifacts-ff779e`, not pushed. Following `designs/SYNC-2026-12-13.md` §2 and only
what the boards and the design system show: `system.css` now carries the rules built from
`branding/sneck/icons/agent-marks.css` (each agent's own icon, light and dark files for OpenCode and Cursor; the three
places keep a Lucide icon in the small tile), the `<logo>` component draws no tile around an agent, `PATHS` in
`ui-core.js` and every inline, mask and starter-layout icon are Lucide 1.91.0 copied from `app-icons.json` (29 icons;
`bolt` was added for the Search action), Search shows a grid for a skill, the `.jf-logo` rules are gone, and
`sneck/webui/static/vendor/lucide-LICENSE.txt` ships as package data and is counted by `check_package_data.py`
(the release SBOM does not list Lucide yet). The shortcuts dialog and the README carry "Agent names and logos belong
to their owners. Sneck is not made or endorsed by them."; `docs/images/agents/*` are the official files and the three
README screenshots were retaken. `tools/check_design_match.py` now also checks the app's own icons and ends with no
known gaps. The boards drew what the app already had (skip link, row checkboxes, Refresh files, Settings tool
navigation, history section, Test this description) and the wireframe was rebuilt and republished (private).
The Help page (board TA-23) was added next: `#/help` and `screen-help.js`, linked from the `?` dialog with "All help",
and `GET /api/stats` gained an `about` field (`version`, `data_dir` with the home folder as `~`) for its About box; a
browser test and route tests cover it. **Not done:** `sneck/agents.py`, agent names and scopes were left alone
for session `support-grok-build-and-a` (Cursor to Grok Build, Gemini CLI to Antigravity). Permission from Anthropic
and OpenAI for their icons has not been asked.

## 2026-12-13 — Design artifacts follow Sneck (design only)

**[NOTE]** Branch `claude/sneck-artifacts-ff779e`; nothing in `sneck/` changed, nothing pushed. The 169
exported boards, the design system (tokens, `bundle.css`, previews, READMEs, 13 logo files), the wireframe, a
new "Start here" board, a canvas index, the brand kit and the Name and Logo page now show one name, logo,
colour set, type and icon set. `designs/current-boards.json` says which boards are current;
`designs/SYNC-2026-12-13.md` lists what the app must change and what the boards have not drawn yet. The
wireframe artifact was republished (private; 208 states identical to the boards). The canvas, design system,
brand kit and Name and Logo artifacts are public and were **not** changed: their new content is in
`designs/publish/` with `SEND.md`. New check: `tools/check_design_match.py` (stdlib, with 19 tests) lists the
app's known gaps by name and fails on anything else. Not checked: the new pages in a real browser on other
engines; the canvas in the live canvas runtime (only a static render was viewed).

## 2026-12-13 — Grok Build and Antigravity research

**[NOTE]** Cited note added: @docs/66-grok-build-and-antigravity-2026-12-13.md. Cursor is now Grok Build and still reads
`~/.cursor/skills`. Antigravity's personal folder is `~/.gemini/config/skills`, which the app does not scan yet. No
behaviour changed; labels and the Antigravity column wait for the maintainer. Branch `claude/agents-grok-antigravity`,
cut from `claude/rename-sneck-2d0088`; not pushed.

## 2026-12-13 — Sneck logo and colours in the app

**[NOTE]** Header word and phone symbol from the kit in the theme ink colour with real eye holes; awake face on the
first-launch card, asleep face beside an empty Trash; `favicon.svg` and `logo.svg` from the kit; accent tokens now
`#205684` / `#98C3EC` (on-accent `#FFFFFF` / `#0A1F2E`, accent-soft `#E9F1F9` / `#1F2D3A`); issue notes and tool
errors lost their side stripe and begin with the word Problem or Check. Open: the owner's trademark check.

**[NOTE]** Follow-up the same day, same branch. (1) The three README screenshots (`docs/images/paper-skills-light.png`,
`-dark.png`, `-phone.png`) were retaken from the app: the real app on twelve made-up skills in five agents,
in a private home folder, driven by headless Chrome at the old sizes (1280x900 light and dark, 390x844 phone), with the
home path in the capture shortened to `~`. They had been taken from the browser suite's fixture. (2) `favicon.ico` and `apple-touch-icon.png` from the
kit are in `sneck/webui/`, linked beside the SVG favicon, served by the existing static route, and counted by
`check_package_data.py` (its install probe) and `smoke_web.py`. There is no web manifest: this is a local tool.
(3) The remaining coloured side lines are gone: `.ai-conflict`, `.ai-conflicts blockquote`, `.ai-warn` and `.note` are
plain tinted boxes; the meaning stays in the words and the warning icon. `.doc blockquote` is a real quotation and is
unchanged. No markup uses `.note` today.

## 2026-12-12 — Sneck chosen as the name; first Sneck logo (design only)

**[NOTE]** No product code changed. The maintainer picked **Sneck** (a door latch) from a top ten after 431
names were screened. On that day the name was free on PyPI, npm, crates.io and Homebrew; the USPTO search
showed one dead mark, for neck cushions. This is a screen, not clearance. The logo is a block S whose middle
bar is a slot, lit for on and empty for off, and a word drawn from the same parts. Proposed colours: plum
`#4B0D26`, sky `#9BD3F7`, and steel `#3484B8` for the slot on dark. IBM Plex stays as the interface type.
The maintainer rejected that logo and its colours the same day. Three fresh directions replace it (a door whose
nose is the latch, a snake as the s, light through an open door), shown in black. The maintainer picked the
door. Three versions of it are on the canvas: 1A the n is the face and its gap is the nose, 1B the door in the
doorway, 1C the door that swings open for on and shuts for off. A text reader (RapidOCR) first read 1A as
"smeck"; after the gap was widened all three read "sneck" at 80, 60, 40 and 24 px. The
maintainer picked 1A. Three colours are offered: pink `#FFA0CB`, green `#21B25C` and duck egg `#A3E2DA`, each
with black and white. Yellow (Hugging Face), blue (Ghostty), red, orange and purple were left out; closeness
was measured against the 3,477 brand colours in Simple Icons. The colours
were then tried in captures of the running app with made-up skills (logo and tokens swapped in the browser, no
product code changed). An AI-slop audit (unslop-ui,
impeccable, design-taste-frontend, gemini-frontend-design, humanizer) then found stock Tailwind shades and a sage
accent, so the colours were retaken from photos of real doors: cottage blue `#7BA7C9` (recommended), duck egg
`#99C2C5` and mews pink `#FFBFED`. Green was dropped. The maintainer picked
cottage blue. The kit is in `branding/sneck/`: one script builds 23 SVG and 21 PNG and ICO files, and `check.py`
passes. The nose was widened from 40 to 48 units because the text reader saw "smeck" at large sizes; it then read
"sneck" in 34 of 36 runs, awake and asleep. Open: the code rename.

## 2026-12-12 — Logo round 2 (design only)

**[NOTE]** No product code changed. 88 new sketches were cut to three marks. The name then under consideration
clashed with existing developer tools, so a new screen ran. USPTO searches are a screen, not clearance.

## 2026-12-12 — Setup pack Tier 1 merged, Tier 2 started, first survivors

**[SPEC]** All six Tier 1 pull requests (#33-#38) are merged. Tier 2:
gradual mypy with a per-file ratchet (#39), a list-request perf gate that
compares a pull request with its base on the same runner after an A/A
control (#40), and the browser suite in Firefox weekly and on e2e tooling
changes (#41). ZAP remains out of scope while the server binds loopback
only; `ruff format --check` is left to the maintainer.

**[NOTE]** Evidence: the perf gate failed a planted 100 ms sleep in
`scopes.list_all` at +60.4% with 1.0% A/A noise and passed an unchanged
tree; Firefox ran the full suite 192/192. The first mutation runs found
real gaps, now covered: a separator inside one path part could take the
lexical shortcut through an escaping symlink if one condition changed, and
a world-writable non-sticky ancestor of the data root was not pinned by any
test (#42); the request policy was only exercised through HTTP (#43).
Writing the mypy ratchet's tests found a bound default argument in its own
baseline loader.

## 2026-12-11 — Setup pack Tier 1 started

**[SPEC]** Six pull requests, one per item, each with its own tests and proof:
CodeQL (Python, JavaScript, workflows; vendored bundles excluded) and OpenSSF
Scorecard (#33); a stdlib CycloneDX 1.6 SBOM of the bundled Vue, markdown-it
and fonts, attested and attached to releases (#34); axe-core on 22 pages at
two widths in both themes (#35); Hypothesis property tests for the
untrusted-input parsers (#36); a frozen golden set of 16 past fixes (#37);
weekly mutmut on `path_safety`, `web_security`, `scopes` and `store` (#38).

**[NOTE]** Findings along the way: Syft lists no components for the wheel,
because the package's third-party code is vendored, hence the stdlib SBOM;
axe-core's first run found WCAG 2.5.3 label-in-name on the Needs attention
link and the New skill layout buttons, fixed in #35; the security-fast job
audited only two of the four locks, fixed in #36; a stale local `build/`
directory put an extra file in a locally built wheel, which the SBOM tool
now refuses. The Hypothesis properties found no defects at 5,000 examples
each. GitHub cancelled several macOS jobs for runner capacity; reruns are
not code failures.

## 2026-12-11 — Adoption map for the setup pack's reference projects

**[SPEC]** The shipped `sneck-management` skill gains a "Common
rationalizations" table. Each row restates a rule the skill already gives
(approval before writes, unresolved effective state, degraded evidence,
same-name copies, sync without preview, stale reviews). No rule changed.

**[NOTE]** Mapping of the pack's adopt list to what the repository already
does:

| Pattern | Where it already lives |
|---|---|
| Plant a wrong answer to test the gate | `tests/test_factory_tools.py` plants failing, missing and vacuous cases; `tools/factory/prove.py` reverts the fix |
| Obligations block "done" | @task.md, the hostile self-review in `AGENTS.md`, `gates.py` MISCONFIGURED |
| Fresh-context review | `tools/factory/VERIFIER.md`, `/verify` |
| Hooks over prompts | Optional pre-commit hooks (security-fast pull request) |
| Token-free analysis | `doctor --hygiene` listing estimates, `ai ... ` previews without `--run` |
| Held-out evaluation | `ai improve-description` scores a held-out half |
| Prune guidance evals show does not help | `ai ablate` keep/remove decision |
| Least-privilege tool boundaries | Allowlisted runner argv, trusted-executable checks, loopback binding |
| Local dead-link check | `check_docs.py` dead link and anchor checks |
| Written assumptions, no invented metrics | `AGENTS.md` judgment boundaries, `/office-hours` |
| Design from reality | `DESIGN.md`, design system v13 |
| Repo map | @docs/02-modules.md, checked by `check_docs.py` symbol checks |

Patterns that would change the product (vendored guidance search, template
catalogue metadata and curation criteria, record/replay run records, a
blind rubric review, a read-only plan mode in the UI) are listed in @task.md
for a maintainer decision.

## 2026-12-11 — Factory commands and one live queue

**[SPEC]** `.claude/commands/` adds `/gate-fast`, `/verify`, `/ship-check` and
`/office-hours`. Each calls the existing `tools/factory/gates.py`,
`tools/factory/prove.py` or `tools/factory/VERIFIER.md` and quotes their
verdict lines verbatim. `PLAN.md` and `TODO.md` now point to @task.md as the
only live queue; their Milestone 11 "start here" line is historical.

**[NOTE]** Adapted from the 2026-12-11 setup pack in
`~/reports/sneck-ai-factory-setup-2026-12-11/`. Its Tier-0 CI items
(security-fast, coverage gate, job timeouts and Dependabot) are separate draft
pull requests because they change `.github/`.

## 2026-12-11 — Feature audit and recovery fixes

**[SPEC]** Scoped CLI Trash restores now address the selected agent. Failed
Library toggles try to restore the previous filename. Add prepares the history
and index in one transaction before publishing. If the final commit fails, it
keeps the installed files and reports where they are. An AI listing-budget
proposal now saves against an observed path and file hash. A newer edit stops
the save. The edit receipt stays in the live response, and an invalid proposal
limit is rejected before any provider call.

**[NOTE]** The fast gate passed all eight steps. Ten focused regression tests
passed the first fix round. Nine raised a failure or error against the
original source. The tenth protects publication rollback after reordering the
transaction. The follow-up retained the live edit guard and rejected invalid
limits with zero provider calls. Both clean package artifacts passed
installation verification.
The browser runner now measures the toolbar in page CSS pixels and resets
the viewport even if its phone checks fail. The final Linux matrix collected
2,518 tests per interpreter on Python 3.11 through 3.14. Chromium and Firefox
each passed 191 scenarios when run separately. The test ledger records the
earlier timeouts, research sources, platform limits and gated work in
@docs/65-feature-audit-2026-12-11.md.

## 2026-12-11 — Sync reports a folder it could not open

**[SPEC]** A default `sync` left a locked or looping agent folder out without a word, and naming one behind a locked
parent stopped with a permission error before Python 3.14. Such folders, project ones included, now appear under
`skipped` in a default sync. Naming only an unreachable home agent folder still returns an error. An unreachable
project folder or a home agent folder that is itself locked is skipped when named. A folder that cannot be entered
now counts as read-only.

**[NOTE]** The first version of this test synced from the repository folder and wrote its `demo` skill into the
repository's own `.claude/skills` and `.agents/skills`. Both copies were removed; the test now runs in a temporary
project. The review of that version failed it: two named targets that used to succeed had begun to fail.

**[NOTE]** A follow-up review of the final sync changes found no new issues. All 17
[CI jobs on `758749d`](https://github.com/udayvarmora07/sneck/actions/runs/48721768403) passed.
An additional CLI check with temporary home and project folders verified how default and named sync report symlink loops.
The task list now records the sync fix and the local Ollama smoke run with synthetic skills below.
The maintainer deferred the public design-system artifact rename (Q7).

## 2026-12-11 — Locked folders, checked position by position

**[SPEC]** A third review found no new breakage but showed the claim above was too broad: a locked folder in the home
directory still stopped `list`, `search` and `doctor`, one link into a locked folder hid its neighbours, the warning
was often missing, and a nested project document linking outside was still read over HTTP. All predate this work.
Discovery now uses `os.path` checks, which do not raise before Python 3.14, and `tests/test_locked_folders.py` locks
one place at a time.

## 2026-12-11 — Second review failed the fixes; fixed

**[SPEC]** A second independent review found that a locked folder or link loop in a folder the report does read still
stopped it (500 over HTTP, older than this work), and that the first fix hid aliases inside searched folders. Both
are fixed, with: the same locked-folder crash in every command run inside such a project; a project `SKILL.md` that
links outside being read over HTTP; a followed link's detail view carrying its target's name; and Undo using one
plan again, going copy by copy only when that plan is refused.

## 2026-12-11 — Independent review of the discovery change failed; fixed

**[SPEC]** A reviewer that had not written the change reproduced these, all fixed before anything was pushed:
the comparison tool ran `--version` with network access; a project folder linking elsewhere could widen what the
report read; a link loop or locked folder in another agent's project folder crashed the report (HTTP 500); a linked
skill took its target's name and disappeared for Codex; one folder reached twice counted as two copies; over HTTP,
links between home skill folders were called "outside"; a locked skill folder vanished for Codex and OpenCode; a
project folder linking out of the allowed folders was read in depth over HTTP; Undo was all-or-nothing. It also
found an older bug: turning a copy off could change the other of two same-named copies in subfolders.

**[NOTE]** Left as is: the command-line report still walks a whole linked project folder without an entry limit,
as the agents themselves do. Trash and Copy already refuse the second of two same-named copies.

## 2026-12-11 — Skill page showed raw data under the description

**[SPEC]** A second computed property named `readerVerdict`, added with the Checks card, replaced the first: the skill
page printed an object where its one-line verdict belongs. The card's property is now `readerRiskVerdict`, the browser
test reads the sentence, and `tests/test_webui_no_duplicate_members.py` fails on any repeated member.

**[NOTE]** This reached `main` with every gate and CI green. It was found by looking at screenshots.

## 2026-12-11 — Discovery checked against installed agents; copies Undo

**[SPEC]** `tools/native_discovery.py` (docs/41) compared four installed agents with the effective report offline and
found three faults, now fixed with tests: the nested-root walk matched any folder named `skills`; links into other
skill folders were reported as invalid documents; Codex and OpenCode subfolders were missed. Skill copies now offers
Undo after turning copies on or off, as board TA-05 draws it.

**[NOTE]** Q12 is closed: TA-05 draws a centred confirmation, which the app already used. Whether to count Codex's
undocumented `.codex` folders is left to the maintainer; the report warns and says Codex 0.175.0 loads them.

## 2026-12-11 — CI failures after the push

**[SPEC]** CI's browser harness did not recognise the redesigned empty Skills page (`.jf-skills-hero`); it now does, and
`gates.py full` runs the harness. The browser suite's hang guard is fifteen minutes: on CI, 185 of 189 tests had passed
with none failing when nine ran out.

## 2026-12-11 — First run against a real local model

**[NOTE]** The AI features ran against `qwen2.5:0.5b` on a local Ollama: settings, connection test, risk second
opinion, Ask, trigger test, overlap and porting returned results; this very small model's unusable answers
(description, concise, draft) were refused with `ai-bad-output`. One call recorded 0/0 tokens and did not recur.

**[SPEC]** Reported token counts count only when positive; input otherwise falls back to the estimate.

## 2026-12-11 — Independent review fixes

**[SPEC]** The local risk check returns `files_unread` (null when the folder was not listed, for example a link). The
skill page says "Partly checked" unless every listed file was read. `prove.py` requires the command to pass with the
change and every `--test` to be part of it; the gate runner now lints as CI does; a full disk no longer reads as
"invalid archive".

**[NOTE]** Found by a verifier that did not build the change. Left as the approved boards have them: the Quality
page's opening sentence (it carries its own caveat) and "What leaves this computer" folded in Settings.

## 2026-12-11 — Screens matched to the design boards

**[SPEC]** Presentation changes across the shared styles, the Skills table and shell, the skill pages and dialogs,
the Advanced tools, and the upkeep screens, compared against `designs/final`. One new element needs data: the skill
page's "Checks" card calls the existing `explain-findings` route with `local_only`. No new route, CLI command or
Store method.

**[NOTE]** Left out where the app has no data for the board: risk lists on Quality, per-folder counts and skill-name
chips on the add forms, built-in agents' "In projects" line, "Different" against "Unchanged" backup tiles, a Help page
and "All help" link, and Undo wording on New skill. Input borders stay darker than the boards for 3:1 contrast
(docs/53).

## 2026-12-11 — Build backend pin

**[SPEC]** The build pins `setuptools==84.1.0`. 84.0.0 has GHSA-xmj3-9gf7-h52w (low; Windows legacy wheel install,
a path this project does not run). A hash-checked build and `check_package_data.py` passed with the new pin.

## 2026-12-11 — Delete race and loose true-or-false flags

**[SPEC]** `remove_skill` holds the per-skill writers' lock and turns `OSError` into `StoreError`. The web API treats
`run`, `force`, `trust_confirmed`, `replace` and `clear_key` as set only when they are JSON `true`.

**[NOTE]** Found by fuzzing every route with malformed and concurrent requests (about 13,000): one HTTP 500 from
concurrent deletes, and a random `run` value that started the install command. The rerun on the fix (about 15,000,
with external commands unavailable) had no 5xx.

**[NOTE]** About 4,000 hostile and damaged archive imports found one raw `OSError` (a 300-character name in a zip),
now a clean `StoreError`. None wrote outside the data folder or changed an existing skill.

## 2026-12-11 — Software factory tooling

**[SPEC]** `tools/factory/` holds the multi-agent working method: `FACTORY.md` (queue, builders, gates, verifier,
integrator, and what stays with the maintainer), `VERIFIER.md`, `gates.py` (one `FACTORY_GATES:` verdict line; a gate
that cannot run is never green) and `prove.py` (removes a change in a throwaway worktree to show its test fails).

**[NOTE]** Modelled on `addyosmani/factory` (MIT). Its cloud routines and issue labels are not installed.

## 2026-12-10 — Readable install and update reviews

**[SPEC]** Found while comparing the app with the design artifact. The update review rendered each file's unified
diff (a list of lines) with interpolation, so it appeared as a JSON array. The install review's risk findings and
validation warnings were only inside the collapsed raw JSON. Both are now listed on the page; the raw block stays.

## 2026-12-10 — Compare two copies on Skill copies

**[SPEC]** Selecting exactly two copies of one skill offers "Compare". It shows the existing document comparison
(`SKILL.md` only) with "Explain changes with AI" while AI assist is on, and closes when the selection changes. Copies
the page can't select (linked or read-only) can't be compared from here. No new route, command or Store method.

**[NOTE]** Board `TA-45` also draws "Use this version everywhere" buttons; the page's reviewed Sync already does that.
Three tests that still waited only 5 seconds for an HTTP answer now wait 30, as the two that timed out on loaded
Windows runners already do. Those two were slow requests rather than hangs, and had been raised after failing.

## 2026-12-10 — Quality findings offer their AI step

**[SPEC]** A `context-over-limit` finding offers "Shorten with AI" and an `activation-description` finding
"Improve with AI", for each copy that can be changed, only while AI assist is on. Nothing is sent until the usual
preview is confirmed. Two faults this exposed are fixed: the dock now reopens for a different skill or request (the
tool reads its skill once), and findings are keyed by their id, so a filtered list no longer shows a row already open.

**[NOTE]** Board `TA-41` also draws a list of risky patterns. It is not built: only reviews and the second-opinion
tool run the risk scan, so listing risks for every installed skill needs a new check and the maintainer's decision.

## 2026-12-10 — Very deeply nested JSON everywhere it is read

**[SPEC]** Python's JSON reader raises `RecursionError`, not `ValueError`, on very deep nesting. Sixteen reads caught
only the latter, among them a skill's own `evals/evals.json`, its two source sidecars, registry and provider replies
and output checked with `is_json`; each now gives its usual refusal. A test walks the source and fails if a JSON read
leaves it uncaught.

**[NOTE]** The morning recheck fixed only the files its fuzzing had damaged; reading every call found the rest.

## 2026-12-10 — A removed or renamed file puts a test result out of date

**[SPEC]** Each recorded iteration also saves `skill-files.json`, the names of the skill's files at the time (for an
AI run, as sent). A skill page marks the result "Out of date" when a file is newer than the result, as before, or when
those names differ. Hidden and `__pycache__` entries do not count, and a turned-off `SKILL.md.disabled` counts as
`SKILL.md`, so off and on is no change. Directory times were not used: hidden editor files and the off switch change
them too. No new route, command or Store method.

**[NOTE]** A result recorded before this change has no file list, so only file times judge it; running the test again
adds the list.

## 2026-12-10 — Recheck: wrong-typed input and a flaky browser test

**[SPEC]** A value of the wrong type is refused with a reason, wherever it comes from. Sending bad input to every
web route, to requests that follow an earlier step, to saved state files and to the AI features (with a fake model)
found these answering "internal error": a non-text AI provider, tag operation or update target path; an AI settings
file with a wrong-typed value; a non-text skill name or fact in a model's answer; a settings or tracking file, or a model answer, nested too deeply to read; and a
model citing a file name that is not text. A wrong-typed value in the AI settings file is refused by name, like a
file that is not JSON, so no default quietly replaces a spending cap or an endpoint.
`tests/test_wrong_typed_input.py` fails on the old code and passes now.

**[NOTE]** The browser flake of this morning (409, then about ten later failures) came from
`waitForFunction` with an `async` predicate, which Playwright 1.61 treats as met at once, so the test's restore
raced Undo's write. It now waits for that response, and a test keeps async predicates out of the suite. The
install and update reviews are now checked in the browser with AI assist off and on.

## 2026-12-10 — Acceptance check of AI in context

**[SPEC]** With AI assist off, no page, dialog or review offers an AI action. A sweep of every page and the 23 tool
pages found "Edit with AI" in the editor and "Create with AI" on New skill; reading the code found the same gap in
the install review, the update review and the Needs attention comparison. All five now follow the switch. Needs
attention's AI button is no longer primary. "Make these match" now lists what the target agent does not document
before you confirm, for the first 20 skills, with "Explain with AI" in the dialog drawer.

**[NOTE]** Checked in Chrome with AI on and off: the Make these match dialog (also its drawer) and the Needs
attention comparison. Not checked: a live model run, and the install and update reviews were not opened with AI off
(a source-level test guards their switch). The same dialog no longer says "1 copies".

## 2026-12-10 — Screenshot check of the new AI entry points

**[NOTE]** Looked at the skill page, New skill and the editor at 1440 px light and 390 px dark against a temporary
library; no console or page errors. Fixed three things it showed: "Improve with AI" under the description looked
like loose text, it and the section buttons sat tight against the line above, and the Similar skills line named
filler words ("and", "for") as what two descriptions share. The text-match scoring itself is unchanged.

## 2026-12-10 — Orca re-check of the Skills square (UX review finding 11)

**[NOTE]** Orca 46.1 with headed Chrome in an isolated X11 and accessibility session, using a silent generic speech
module (no audio). A closed square reads "demo-skill in Codex: On collapsed push button", an open one "… On
expanded push button"; neither says "pressed". Space then announced Working and Off. Also observed: Escape closes
the copy panel only while focus is inside it, not from the table square, which matches the written keyboard model;
left unchanged. Physical phone screen readers remain unchecked.

## 2026-12-10 — The two remaining description buttons

**[NOTE]** Checked the AI-in-context placement table against the app. Added the two missing entries: "Improve with
AI" beside the description on a skill's page, and "Test this description" under the editor's description, which
says it tests the saved text when the field has unsaved changes. Two placements have nothing to attach to, because
the Quality report carries no long-skill or risk finding: "Shorten" and "Second opinion" on a Quality row.

## 2026-12-10 — Similar skills replaces the "AI maintenance" box

**[NOTE]** The skill page now lists other skills whose names and descriptions read alike, from the same local report
Needs attention reads (no model call), with "Ask AI to judge" and "Find more with AI" while AI assist is on. The old
"AI maintenance" box is gone, as the AI-in-context design asked: "Test a prompt or trace" and "Check agent
compatibility" moved into Testing; collection overlap is under Needs attention and profile suggestions on Profiles.
With AI assist off these actions are hidden; Add to agent still shows the porting facts.

## 2026-12-10 — New skill offers an AI draft as an equal choice

**[NOTE]** While AI assist is on, the New skill page opens with two choices: "Write it yourself" and "Describe it,
and AI drafts it". The second opens the existing Draft a skill panel; a verified draft fills the page's own form
instead of opening the old dialog, and replaces typed text only after a yes. Board TA-36 drew the brief inside the
page; it uses the side panel, following the later rule that a page gets the dock. The "Create with AI or add
metadata" button stays for the metadata fields.

## 2026-12-10 — The skill page shows the last test result

**[NOTE]** The approved AI-in-context design (`designs/ai-in-context.md`, data sources decided 2026-11-30) had one
piece that was never built. `POST /api/validate` with `evals: true` now adds a read-only `latest` block for a
library skill, read from the newest iteration in the skill's eval folder; `changed_since` is true when a file in
the skill is newer than that result (hidden and `__pycache__` entries do not count). The Testing section words the
result, marks it "Out of date", and without usable test cases says how to add them instead of offering a run. Two
fields beyond the design's list were needed to word it: `without_skill_cases` and `changed_at`. A result with
several trials reports its newest trial only. No new route, command or Store method.

## 2026-12-10 — Outdated status notes corrected

**[NOTE]** The security report and the threat model still called `SEC-10` open although `docs/13` records it fixed,
and the redesign build notes still listed design differences in Settings and What to track that were fixed on
2026-12-09. Documentation only.

## 2026-12-10 — `--host ::1` starts

**[NOTE]** The loopback policy accepted `::1` and the refusal message offered it, but the server only opened IPv4
sockets, so `webui --host ::1` failed with "Address family for hostname not supported". An IPv6 host now binds an
IPv6 socket and is bracketed in the printed address (web UI and desktop launcher). The default stays `127.0.0.1`,
and the `Host` check is unchanged. This machine has IPv6 off, so the new server test skips here; it was checked in
an isolated network namespace (200 for `[::1]`, 403 for a foreign host) and runs on CI.

## 2026-12-10 — AI case limit and blank generated prompts

**[NOTE]** `max_cases` of 0 (or an empty value) was silently replaced by the default in AI evals and refused by
ablation; both now treat only an absent value as the default. Generated trigger-test prompts that were blank or
only control characters were kept by the routing parser and then failed the whole run, after the generation call
had been made; both prompt parsers now drop them with the same test (`ai_routing.usable_prompt`). The two parsers
otherwise differ on purpose: a draft check returns an incomplete result where a trigger test reports an error.

## 2026-12-10 — One behaviour for tool lists and search limits

**[NOTE]** Two inconsistencies deferred by the untangling review. A tool *list* passed to create was trimmed in the
library and written untrimmed (blank entries and all) in agent folders, and passing a list to edit raised
`AttributeError`; create and edit now trim it the same way everywhere. The CLI and the web API only ever send a
string, so this affects direct Python callers. `Store.search` raised `ValueError` past the query bounds where scope
search raised `StoreError`; both now raise `search.SearchLimitError`, which is both.

## 2026-12-10 — Windows: reads during a replace, and lock waits

**[NOTE]** The raw and list readers already retried a document that Windows reports as "delete pending"; the Skill
page reader (`skill_reader.read_skill_view`) and the scope raw read did not. Both now use
`documents.read_through_replace` (about 100 ms, Windows only). A waiting cross-process lock now polls every 10 ms
with `LK_NBLCK`: `LK_LOCK` sleeps a whole second between retries, so a short wait on another process could cost
seconds and the 60 s deadline was only checked every ten. The concurrent HTTP test timed out once on a Windows
runner (run 48486043966, passed on rerun) with a 5 s limit; the cause is not known. Its limit is now 30 s and a
timeout names the request. Not reproduced on a Windows machine: both fixes are tested with a faked platform.

## 2026-12-10 — A refused request no longer loses its answer

**[NOTE]** The Windows CI failure in `test_post_near_miss_paths_stay_unrouted` (`WinError 10053`, run
48305532503) was a server fault, not a flaky test. A request refused before its body was read (404, 415, 403)
was answered and then closed with input still waiting, which resets the connection; the client could get a network
error instead of the refusal. Reproduced on Linux with a 4 MB body: 20 of 20 attempts ended in
`BrokenPipeError`, and all 20 receive the answer with the fix. The handler now discards the unread body after
replying, up to the upload limit and `DRAIN_SECONDS` (5 s); an over-limit body still gets `413` and is not read.
Two regression tests fail on the previous code. The original Windows case sent a very small body and depends on
timing, so one green Windows run does not prove it gone.

## 2026-12-10 — Dependency pins: setup-node 7.2.0, action-gh-release 3.0.5

**[NOTE]** Replaces Dependabot pull requests 24 and 25, which changed the pins but left the version comments
behind; 24 also failed because the reviewed-SHA list in `tests/test_audit_batch8_contracts.py` still named the
old commit. Both new commits match their release tags (`git ls-remote` and the GitHub API) and both actions stay on
node24. setup-node 7.2.0 changes how Node versions are looked up and adds an `allow-alpha` input; the workflows ask
for Node 22 and set neither. action-gh-release 3.0.5 changes rerun behaviour for generated notes, which
`release.yml` does not ask for. The release step only runs on a tag, so it has not been exercised.

## 2026-12-09 — UX review round 3: findings 22–31

**[NOTE]** A round 3 review of `main` at `368c46e`, with a local mock AI service connected so the AI
flows could be walked, found 10 problems (3 major, 7 minor) in `ux-review.md`; all ten are fixed, and the
maintainer confirmed them the same day ("Looks good"), so their status there is `checked`. The confirmation did not
name a device, so the physical-phone check (Q13) stays open.
**22–24** A copy the app cannot read: Edit and Edit with AI say why they are off (visible beside the
repair button, and as the button's title and hidden label), the repair steps name the top of a skill
file (three dashes, `name:` and `description:` lines, three dashes), the description reads
"Description unknown: this copy can't be read." and a typed `/edit` address shows the reason with a
Back link instead of an empty page. **25** Opened from a skill page, Shorten with AI has that copy's
folder chosen (and the only folder when there is one), says "Choose a folder to continue." with
`aria-describedby` on the disabled button when a choice is still needed, and the field is "Folder", not
"Physical copy". **26** An answer the service gave that the app cannot use (`ai-bad-output`) reads in the
app's voice with the raw reason in parentheses, and the message scrolls into view; before, it sat above
the visible part of the panel and Send looked dead. **27** The tool sidebar lists the AI group only while
an AI page is open. **28** Advanced's Settings card names the AI service and the security scanner.
**29** Both version cards of a Different item say where that version is now. **30** The phone header is
the same two borderless 44px buttons (search, New skill) on every page; the theme button, which showed
on every page but Skills, is hidden on phones (Settings and the palette still switch the theme).
**31** The Undo bar's dismiss button is a plain × (new `close` icon) instead of a circled minus.
Not changed: no route, CLI command, Store method, schema or dependency. Raw editing of an unreadable
copy was left out on purpose; it would be a new feature (see "Ideas for later" in `ux-review.md`).
New checks: a contract test for the repair wording and five browser scenarios (one per group of
findings, plus the dismiss icon inside the malformed-repair scenario). The five scenarios fail on the
previous source and pass on the fix. Verified on the final tree: 183 browser scenarios, 0 failures;
2,407 unit tests on Python 3.11, 3.12, 3.13 and 3.14; the docs and design-token checks. Not checked: a
real AI model's answer, and a physical phone.

## 2026-12-09 — The first-scan wait names where it looks (UX review finding 12)

**[NOTE]** Board A16 animates a scan folder by folder. The app reads every agent folder in
one `/api/scopes` request and loads the tracking report only after the skills arrive, so
it has no per-folder progress to show and no resolved paths yet (the server decides them:
a configured Claude directory, for one). Showing the board's animation would claim
progress nobody can see, so the wait keeps the board's reassurance without it: "Looking for
your agents…", "Checking the usual skill folder of each coding agent. This takes a few
seconds.", the agents it reads by name (Claude Code, Codex, OpenCode, Cursor, Gemini,
Command Code and the Shared folder), and "Only reading. Nothing on disk changes." The
status message stays a polite live region and the name list is a plain list, so a screen
reader hears the message once. Checked held at 1280px light and 390px dark with no sideways
scroll, and by the first-launch browser scenario. The Found-agents card that follows is
unchanged. If the server ever streams per-folder results, the list can turn into per-agent
rows. No route, CLI command, Store method, schema or dependency changed.

## 2026-12-09 — A square says whether its panel is open, not "pressed" (UX review finding 11)

**[NOTE]** Orca read an unselected square as "On toggle button not pressed" and a
selected one as "On toggle button pressed", which sounds like a second On/Off. A square
is not a toggle: choosing it opens the copy's side panel (and moves focus into it), so it
now follows the disclosure pattern. `aria-pressed` is gone. The selected square carries
`aria-expanded="true"` and `aria-controls="jf-copy-panel"` (the side panel's new id); the
others say `aria-expanded="false"`. The accessible name is unchanged ("tdd in Codex: On"),
so the status is spoken once and the open state is spoken as "expanded". The visual
selected state (`is-selected`) is unchanged, and the design system's `sm-square` selector
accepts `aria-expanded`. A browser scenario checks no square has `aria-pressed`, one has
`aria-expanded="true"` with `aria-controls` that resolves to the panel, and closing the
panel clears it. Not checked: a screen reader (the Orca result above is the one before the
change; a re-check with Orca is still needed). No route, CLI command, Store method, schema
or dependency changed.

## 2026-12-09 — What to track shows the effect of tracking up front; Settings keeps the AI service visible (UX review finding 1, S11)

**[NOTE]** Board ATA-05 shows each agent's skill count and "Only here" count, and a
Skills table preview, on the page itself; the shipped page kept them behind each
agent's Details. Each tracked agent's row now reads "Tracked · 4 skills · 2 only here"
and a hint says "Only here" counts skills that no other tracked agent has. A "The
Skills table, as it will look" preview under Agents reuses the existing
`jf-tracking-preview` component (a table at desktop width, a list at phone width) with
one column per tracked agent whose folder is readable. Both read the report that
`/api/tracking` already returns, so no route, CLI command, Store method, schema or
dependency changed. Checked in the browser at desktop and 375px (no sideways scroll).
Settings (S11) was compared with TA-39: the board keeps the AI service section visible,
with a "Show AI actions" switch, while AI assist is off, and the shipped page hid the
section. The maintainer chose to follow the board. The section now always shows. It has
a Show AI actions switch (the AI assist group in What to track, so one setting) and a
"Hidden" pill when off. While hidden the provider, model, endpoint and key fields and the
Save, Test and Turn AI off buttons are not offered; one line says what is kept ("Anthropic
(Claude) · model · key from ANTHROPIC_API_KEY. Kept while AI actions are hidden." or "No AI
service is connected.") and the caps and today's use are read-only text. The privacy notes
and past runs stay. The switch is disabled while the tracking settings cannot be read. The
browser test that asserted no AI service section now asserts the hidden state and the
switch round trip. No route, CLI command, Store method, schema or dependency changed.

## 2026-12-09 — UX review round 2: findings 20 and 21

**[NOTE]** Finding 21: each version card in Needs attention now says which agents hold
it ("Now in Claude Code. Copies to replace in Codex."). Finding 20 (the Skills table
clipped beside the open side panel) was researched before choosing. Measured in the
browser with 4 and 6 agent columns at 1024, 1180, 1280 and 1440px: the table is
`table-layout: fixed` with a 16rem skill column and 6.25rem per agent, so 6 agents
needed 840px and did not fit even at 1280px (21px hidden, statuses wrapping, agent
names cut). Options weighed: (a) moving the sheet cut-over to 1180px would turn a
working side-by-side layout into a modal for every user with 1–3 agents and still not
fit 6 agents; (b) a cut-over computed from the agent count flips 6-agent users at a
common 1280px laptop width to a sheet, which is worse than 20px of scroll; (c) tighten
and keep inline. Chosen: (c), with no change to the 900px sheet contract. Below 1360px
with a side panel or the AI dock open the grid uses a 12.5rem skill column, 12px cell
padding, one-line statuses and a 300px panel; 4 agents now fit at 1024px and 6 at
1280px. What still does not fit scrolls, with soft edges, a sticky skill column so rows
keep their names, and the chosen square scrolled into view when the panel opens (before,
choosing the last of six columns at 1024px pushed it out of view). Header names and paths
carry a `title`. Wider screens keep the approved board sizes. A dynamic sheet for many agents
at narrow widths stays an option if real use asks for it. No CLI command, Store method,
schema or dependency changed.

## 2026-12-09 — UX review round 2: four small fixes

**[NOTE]** From `ux-review.md` (round 2). Finding 16: "AI features are off" named
"Tools → AI settings", a page removed on 2026-12-07; it now says Advanced →
Settings → AI service, and the Edit with AI and New-skill drafting dialogs show an
"Open Settings in a new tab" link (a new tab, so the typed request and unsaved
editor draft stay). The client keeps the server's error `code` for this. Finding 17:
an editor Save whose request gets no answer (offline, server stopped) now says it
cannot tell whether the file was written, that the edits are still there, and that
Save checks the file first, instead of "Failed to fetch". Finding 18: dialog bodies
let long folder paths wrap (`.dlg-b code`, one shrinkable grid column), so the Edit
with AI dialog no longer scrolls sideways. Finding 19: the first-launch card
pluralises ("Found 1 agent and 1 skill"). Covered by a Python test for the message and
one browser scenario for 16–18 (the browser fixture's home path is long enough to
have shown 18). Findings 20 and 21 are still open. No CLI command, Store method,
schema or dependency changed.

## 2026-12-09 — Version cards show where the versions differ

**[NOTE]** Closes UX review finding 10. In Needs attention, the cards for a skill
with two versions showed the first three lines of each, which are usually the
same heading. They now start at the first line where the versions disagree, with
one line of context and a leading ellipsis, and the screen says so when the
instruction text is identical and only the settings at the top or supporting
files differ. The helper is `differingExcerpts` in `model.js` (pure, unit-tested).
Review finding 2 was already done by the 2026-12-07 Settings move; its row now
says so. No CLI command, Store method, schema or dependency changed.

## 2026-12-09 — Switched-off tool page keeps its context

**[NOTE]** Closes UX review finding 9. Opening a tool whose group is switched off
still shows the group heading, now with the tool's title and description and a line
naming the other tools that turning the group on brings back (settings are kept).
The browser suite asserts both for Doctor. No CLI command, Store method, schema or
dependency changed.

## 2026-12-07 — Acceptance run on the AI-in-context surfaces

**[NOTE]** Ran the machine-checkable acceptance items against the built AI
surfaces (skill page and AI panel, editor Improve with AI, Needs attention,
Advanced, Settings, Trigger test, New skill) in light and dark at 1280px and
light at 390px, with axe-core 4.14.1 (WCAG 2 A/AA, 2.1, 2.2 AA and best practice).
Found and fixed two defects from this work: the editor's Improve with AI button
pointed `aria-controls` at a dock that does not exist while closed (critical),
and the AI panel put `role="dialog"` on an `<aside>`, which ARIA does not allow
(the panel is now a `div` with `complementary`, `region` or `dialog`). The panel's
intro line also now has space before its first heading. After the fixes the phone
sweep is clean on every page. One more finding predated this work and is fixed in
the same pass: the top "Search skills and actions" button's accessible name
("Search skills, actions and pages") did not contain its visible text, so it is now
named "Search skills and actions" (the palette dialog keeps its longer title). Unit discovery
passed on Python 3.11 (sharded) and 3.12, and CI covers 3.13 and 3.14.
Not done: the maintainer's 20-minute walkthrough, a screen-reader pass and
headed zoom, which need a person.

## 2026-12-07 — Advanced AI group removed; AI service in Settings

**[NOTE]** Last of the Round 9 navigation changes (boards TA-39 and TA-40).
`advancedDirectory` is `advancedGroups` without the `ai` group; `advancedGroups`
itself stays whole because `offGroupName` and the tool shell read it. Advanced
shows `aiHomes` as a "Looking for the AI tools?" map (AI assist tracked only,
filtered by the same search). The `ai-settings` page renders inside Settings as a
section (`section` prop: no h1, no lede, h2 "AI service"), and every link that
pointed at `#/advanced/ai-settings` now points at `#/settings`. Old routes, the
palette and the tool pages are unchanged, so nothing bookmarked breaks. The skill
page gains "Check for overlap" (seeds the first skill). No new route, Store method
or schema change. Differences from TA-40: the map rows follow what was built, and
the left nav on a tool page keeps its collapsed AI group.

## 2026-12-07 — Add to agent: what changes there, and an AI drawer

**[NOTE]** Add to another agent now shows what changes in each agent you tick:
the settings that agent does not document and the text that names another
agent's conventions, found on this computer from its own documentation (the
existing porting-notes lookup with `local_only`, so no AI and no connection).
With AI assist tracked, "Explain with AI" opens the same tool as a drawer
inside the same dialog (`jf-ai-panel` with `embedded`; one dialog, one scrim,
Tab stays inside). The facts are looked up as soon as the tool is idle, so the
person only sees the "what will be sent" step; opening it sends nothing.
Escape closes the drawer first and returns focus to the button; Escape again
closes the dialog; unticking the agent closes the drawer. Below 900px the drawer
stacks under the dialog. Decision and research: `ui-progress.md` → Round 11.

Same day, the other Round 11 placements. Why didn't it run gains an "Its
description" block with "Test this description", which opens the trigger test
as the same kind of drawer (`openDialogDrawer`; the dialog's `aiDrawer` state
replaces the share-specific one). Profiles gains "Suggest from a project" in its
header, and Add project shows two optional steps ("Suggest which skills this
project needs", "Check for contradictions") once the folder checks out; both
open the existing dock with the folder already filled in. All three appear only
with AI assist tracked, and opening any of them sends nothing. The install
review keeps its inline Explain and Second opinion buttons, as built. Not built
yet: Needs attention items, the inline Connect form and removing the Advanced AI
group.

## 2026-12-07 — AI panel: inline Connect form

**[NOTE]** When AI assist is tracked but no service is connected, the panel (and
the Advanced tool pages) show "Connect an AI service" with the same fields as
Settings → provider, model, endpoint, key and the two spending caps (one shared
block, `CONNECT_FIELDS` in `ai-center.js`, never on screen together) plus the
"this app has no login" note, and "Save and continue" (`connectHere`). It posts
the existing `POST /api/ai/settings`; when that makes the service usable the
panel moves focus to its heading and says "Connected. Check what will be sent
next." A local provider needs no key. "More settings" still links to Settings.
The old "Open Connection" card is gone. No new route, Store method or schema
change. Not built yet: removing the Advanced AI group.

## 2026-12-07 — Needs attention: Worth a look

**[NOTE]** Needs attention has a "Worth a look" group after "To fix". It reads
`GET /api/doctor?scope=all&hygiene=1` once per check (the same report the Quality
page reads) and lists each `near-duplicate` finding ("A and B may overlap", with
the similarity and the shared name and description words) and the
`claude-listing-budget` finding when `claude_listing.status` is
`over_budget_estimate`. They are free, local facts, called a text match and never
a duplicate. They are not counted in "to go" or in the nav badge, are never fixed
from this screen (no write path), and "Skip for now" lasts for the session. With
AI assist tracked, "Ask AI to judge" opens the Overlap check in the dock with the
scope and the pair chosen (`ai-center` seeds `pairs` from a JSON seed when both
skills share a scope), and "Fit with AI" opens the budget tool. Nothing is sent
until the person confirms. If the report cannot be read the group is absent and
the screen shows only what needs fixing. No new route, Store method or schema
change. Not built yet: the inline Connect form in the AI panel and removing the
Advanced AI group.

## 2026-12-07 — Editor: Improve with AI

**[NOTE]** The editor has "Improve with AI" under the Description field. It opens
the existing rewrite tool in the dock with the skill chosen. This is the one
behaviour change the design flagged: in the editor a chosen proposal fills the
Description field (`fill-description` on `jf-ai-panel`/`ai-center`, event
`use-description`) instead of saving at once with a `confirm()` and a `PATCH`.
The person saves with the editor's Save and its Undo. The tool still tests the
saved description, so the panel warns when the field has unsaved changes. On a
phone the panel is a sheet: choosing a proposal closes it and puts focus in the
field. The skill page and Advanced keep the save-at-once behaviour. No new route,
Store method or schema change.

## 2026-12-07 — AI dock on other pages

**[NOTE]** The AI panel also opens as a dock on pages with no side column. The
page moves aside on a wide screen; below 900px it is a modal bottom sheet over a
scrim. Three entries use it while AI assist is tracked: Ask AI which skill fits
(Skills, when a filter finds nothing or reads like a question; the filter text
becomes the question), Fit with AI (Quality, when over the listing budget) and
Check for contradictions (Where agents look). The New skill page already
reaches AI through its dialog, so it is unchanged. Not built: the editor's
Improve with AI (it needs the designed behaviour change that fills the field
instead of saving), Needs attention, Profiles, the add-to-agent and review
dialogs, an inline Connect form, and removing the Advanced AI group.

## 2026-12-06 — AI actions beside the skill

**[NOTE]** With AI assist tracked, the Skill page shows Shorten with AI under
Size and a Testing section: Test which requests pick it, Does it help?, Does it
still earn its place? (the last two for library copies only, as the eval runner
is) and Second opinion on risk. Each opens the existing tool in a new AI side
panel (`ai-panel.js`) beside the skill, with the skill already chosen; the
tools keep their connection check, "what will be sent" step and review. The
panel stays on the page, takes focus, closes on Escape or navigation and
returns focus to its button; at tablet width and below it is a modal sheet.
The other placements, an inline Connect form and the removal of the Advanced AI
group remain open. A browser check covers each entry, the library-only rule,
the panel's focus and close behaviour, the phone sheet and the AI-assist-off
case.

## 2026-12-06 — Start AI-in-context implementation

**[NOTE]** The Skill page offers Edit with AI beside Edit when AI assist is
tracked. It reads the selected copy through the existing editor and opens the
existing AI edit review; no model call or file write happens on opening. Other
AI-in-context placements and the new panel remain in progress. Python 3.12
discovery (2,404 tests, 13 skipped), the complete Chromium suite, and the
documentation, complexity and design-token checks passed. The entry was also
viewed at 1440px and 390px in the isolated browser fixture.

## 2026-12-06 — Wireframe system theme

**[NOTE]** The wireframe now sends system light/dark changes to the current
board without replacing its iframe. The first board render also synchronizes
the theme, covering a preference change while the frame is loading. Boards A03
and ATA-02 have no dark-theme prop and remain as drawn. The
integration candidate `bf24162` passed both hosted Windows and both macOS
suite jobs in [CI](https://github.com/udayvarmora07/sneck/actions/runs/47658784021).
The maintainer delegated the retained-file decision on 2026-12-06. The tracked
handoff, design evidence and branding working files remain: the cleanup audit
did not establish a sufficient reason to remove these project records.

## 2026-12-06 — Recover New skill retry when an agent is removed

**[NOTE]** After a successful inventory refresh, a failed destination whose
agent has disappeared no longer blocks the remaining copies. The old folder
stays visible as a possible partial create. If the agent returns, its folder
must be checked before another create. Failed inventory reads retain the
original error and keep retry blocked. The full scope inventory distinguishes
an absent agent from a read-only agent, which remains blocked. A Chromium
regression covers a lost successful write, removal and retry without overwrite.

## 2026-12-04 — Repository organization and cleanup

**[NOTE]** The build progress and UX review now sit beside the redesign plan
in `docs/redesign-build/`. The project status pages, task tracker and
redesign index link to the new locations. The two original bodies were
verified after rebasing their links and adding document headers. All 20 local
project status HTML file and anchor links resolved.

The original 429-line loop-engineering report was restored byte-for-byte
from `def659c`.
The build spec now records that the handoff was added on 2026-11-28.

A read-only duplicate scan of a clean Git snapshot found 30 repeated copies
totaling 1,218,450 file bytes. The copies include assets required at their
own paths and evidence retained under separate records. The cache review
checked Git ignore state, directory and file types, Ruff's cache signature,
Python bytecode headers against source files, and open file descriptors.
It removed 21 generated files totaling 40,909 bytes from three local cache
directories. [fdupes 2.4.0](https://github.com/adrianlopezroche/fdupes/releases/tag/v2.4.0)

Python discovery ran 2,683 tests with 13 skips. Both smokes, compilation,
Ruff, complexity, documentation and design-token checks passed. The pinned
wheel and sdist built and installed cleanly. The two Python bytecode files
recreated during discovery were also verified against their sources and
cleared.

## 2026-12-06 — Codebase untangling final pass

**[NOTE]** The audit-test clean-up cut the 30 audit files from 391 to 245
tests and discovery now runs 2,403 tests (13 skips) on Python 3.11 to 3.14.
Two rounds of fresh read-only reviewers then checked the final tree. The
fixes: snapshots written within one second kept the wrong undo files; a
failed atomic write walked its grandparent directory; `restore --snapshot`
checked the document before taking the lock; the batch link guard tested a
state value that never exists; the editor description counter counted UTF-16
units; AI integer options were silently clamped or raised `TypeError`; a
damaged earlier trigger-test run lost the new result; `--color` was dropped
from error messages in the first fix and restored in the second.

Verification on the final tree: discovery on four interpreters, both smokes,
164 headless Chromium scenarios, the browser harness, the AI evidence check,
Ruff, documentation, design-token and complexity gates, an import graph with
no cycles, Bandit (one low, seeded-random finding that predates the work),
and a pinned wheel and sdist build with clean installs. Old and new CLI and
HTTP output over 428 fixture steps differs only by the usage parser version,
which was bumped on purpose.

## 2026-12-04 — Codebase untangling continuation

**[NOTE]** The Codex worktree replays the five resolved conflicts from the
paused storage merge on top of the session branch and local `main` at
`def659c`. Three Codex reviewers checked the parent transcript, all 26
Claude subagent transcripts, and the recovered storage, AI and frontend
changes. The decision record is @docs/63-codebase-untangling-2026-12-04.md.

The scoped edits and Store metadata retain the original calling behavior.
AI confirmations show the full disclosure, saved runs drop the temporary
review fields, and open Settings reflects preference changes from elsewhere.
The test pass exercises Vue reactivity, confirms async assertions finished
and checks the actual written review. A browser test now selects the exact
agent label even when the fixture path contains the same name.

The replay matched all 428 recorded CLI, HTTP and filesystem observations
after restoring the lock order for a missing Trash copy. The offline AI
transport comparison matched 1,596 captured request attempts. Filesystem
scope counts matched 0, 1 and 10,000 items with no SQLite index created.

Final Linux discovery ran 2,683 tests with 13 skips. The earlier combined
checkpoint passed with the same test count on Python 3.11–3.14.
After correcting restore, 50 focused Store, concurrency and AI checks
passed on each interpreter. The final headless Chromium run passed all
164 scenarios, including the fixed reader selector and the full phone
sweep. The browser harness, both smoke tests, compilation, Ruff, complexity,
documentation, design tokens and offline AI evidence passed. The pinned
wheel and sdist built and installed, and the installed wheel passed its
fake-provider probe. Bandit reported the existing low-severity finding for
the seeded statistical bootstrap. Its output is unrelated to authentication
or identifiers.

Native Windows and macOS CI and maintainer acceptance remain open. The
headless run covers the browser scenarios at their fixture widths.

## 2026-12-04 — Session integration review

**[NOTE]** The acceptance and AI study changes were replayed on `34a4c3e`,
keeping the newer design updates and both sets of progress notes. New
skill now checks the current folder when a failed destination moves.
A failed or mismatched read keeps retry blocked. A matching absence check
returns the destination to the preview for explicit creation.

Local verification passed discovery on Python 3.11–3.14, the targeted
retry regression on all four versions, all 163 Chromium scenarios with
CSS coverage, focused Firefox and headed zoom checks, both smokes, and
clean wheel and source installs. The isolated OpenCode replay passed its
12 archived cases with 32 scripted requests. Local timeouts during the
overlapping runs were followed by clean verification runs.

Both hosted Windows suites exposed a relay test assumption that a 1 MiB
write would fill the socket buffer and block. The timeout test now
supplies a partial send and then a timeout, and checks the remaining
deadline and exact unsent bytes. Real-socket round-trip tests still run.

Both Windows jobs passed on the follow-up. Two hosted Chromium attempts
passed 161 scenarios before the six-minute watchdog interrupted the
final phone sweep. The preceding successful hosted run used nearly all
six minutes. The ordinary runner now uses the existing nine-minute
watchdog for the whole suite. Scenario timeouts and performance
assertions keep their existing limits.

## 2026-12-03 — Wildcard search no longer backtracks

**[NOTE]** `a*a*a*b` against a 1024-character description ran for over 20
seconds: each `*` became `.*` and a failing match retried every split, which
the 10-star cap and star collapsing did not stop. `search.py` now places each
segment between stars atomically and searches from line starts only; time is
linear in text length (the slowest accepted pattern tried took about 1 s on
1 MiB). `compile_wildcard` returns a `WildcardPattern` instead of
`re.Pattern`; ranking, case folding, newline handling and limits are
unchanged. Two tests: a child-process time bound (no SIGALRM, so it runs on
Windows) and a seeded comparison with the naive translation.

## 2026-11-30 — Wireframe rebuilt from the finalized boards

**[NOTE]** The first wireframe was drawn from notes and didn't match the
canvas. `designs/wireframe/sneck-wireframe.html` is now built from the
boards: `designs/wireframe/build.mjs` copies each current board in, and a
small runtime runs its own template, styles and click logic at its frame
width, so each screen looks exactly as on the canvas (a Lo-fi switch shows it
greyscale). 27 screens, 9 dialogs, 209 states from 51 boards. Research found
no free tool that does better (`designs/wireframe/README.md`). `compare.cjs`
found all 208 non-animated desktop states identical to the boards rendered by
`render.js` (element boxes ±1px, colours, borders, shadows, fonts, text); `check.cjs` visits
every view, state, AI-off fallback and tour step at 1440px and 375px with no
errors. `render.js` now also accepts a JSON props argument. Design files
only; no product code changed. Record: `ui-progress.md` → Wireframe.

## 2026-11-30 — Panel tables squashed in short phone sheets

**[NOTE]** Checking the published wireframe showed the AI panel's tables cut
to their header row in a short phone sheet. The panel body is a scrolling
column whose children could shrink; they now keep their height and the sheet
scrolls (`.ai-panel__b>*{flex-shrink:0}`, `ctx_common.py`; boards TA-34…45
and dark twins; canvas version 71). The wireframe is rebuilt from them. Design
files only. Record: `ui-progress.md` → Review fixes.

## 2026-11-30 — Clickable wireframe of the whole design

**[NOTE]** `designs/wireframe/sneck-wireframe.html` walks every page,
dialog and AI step as one low-fidelity, clickable page, with notes per
screen (canvas board, states, data source), an AI on/off switch, a phone
width and six guided demo tours. Every view, state and tour step was
exercised by script with no errors. Design files only; no product code
changed. Record: `ui-progress.md` → Wireframe.

## 2026-11-30 — Design canvas: data sources for Round 9

**[NOTE]** An audit of the code settled the three facts the Round 9 boards
showed without a source. Near-duplicate pairs and the listing budget are
already in `GET /api/doctor?scope=all&hygiene=1`; the last eval result is
kept per skill in its eval folder but no read returns it, and the saved-runs
list is too short to rely on. The plan now specifies one read-only `latest`
block in the existing eval answer of `POST /api/validate`, with
`changed_since`. TA-34 and TA-38 were redrawn to match (canvas version 68).
No product code changed. Record: `ui-progress.md` → Data sources for Round 9.

## 2026-11-30 — Design canvas: review fixes

**[NOTE]** Four Claude reviewers read every board on the design canvas
against `sneck/`. The high findings were checked by hand; one was wrong
(today's token usage is already served). Canvas version 66 fixes the rest:
boards that promised a backup scope, an Undo or a flow the app doesn't have,
budget and template numbers the code contradicts, dark boards linking to
light ones inside data, and Round 9's panel covering the page it explains.
Superseded boards now say so inside the board. The plan
(`designs/ai-in-context.md`) records three free facts that need a read
route and one apply-path change, both for the maintainer to approve. Design
files only; no product code changed. Record: `ui-progress.md` → Review fixes.

## 2026-11-30 — Design canvas: AI in context

**[NOTE]** The maintainer asked for AI features to sit with the ordinary
features they help, not on separate pages in Advanced. The plan
(`designs/ai-in-context.md`) maps each AI feature to a home: the
skill page, the editor, New skill, the Skills filter, Needs attention,
Quality, Where agents look, Add to agent, the update review and Skill
copies, with the connection in Settings. Round 9 (canvas version 65) draws
it in 12 boards, light and dark, with one shared side panel and an “AI off”
state on each. Front end only; no new routes, Store methods or CLI commands.
Record: `ui-progress.md` → Round 9.

## 2026-11-30 — Design canvas: skill dialogs

**[NOTE]** A second gap check compared every route in `router.js` and every
`openDialog` call in `app.js` with the canvas boards. Every route had a
board; eight dialogs had none. Round 8 (canvas version 63) adds them in
light and dark: add to another agent, move to trash, delete permanently,
restore, make these match, Edit with AI, why didn't this skill run, and
broken copy help. Their defaults follow the code: nothing is pre-ticked when
there is more than one place, and delete has no Undo. The Empty trash board
claimed to delete agents' trash too; `Store.purge_trash` empties only the
library trash, so the board now says the agents' trash stays. Record:
`ui-progress.md` → Round 8.

## 2026-11-30 — Design canvas: every remaining page

**[NOTE]** The approved design boards covered 2 of the 23 Advanced tools plus
Settings and What to track. Round 7 on the Sneck canvas (version 62) adds
the full tool directory, every tool page, Help and shortcuts, Backups and the
Empty trash confirmation, in light and dark with phone frames. Install got
three variations; A (steps) was picked on the maintainer's delegation. The
Shorten page now matches `ai_concise.py`, which shortens the whole SKILL.md and
not only the description. Every board's logic was run in each state by script,
and static renders were checked at 1440px and 390px. The canvas runtime itself
was not rendered. Sources are in `designs/final/` and
`designs/generator-round-7/`; the record is `ui-progress.md` → Round 7.

## 2026-11-30 — Phase 7 review follow-ups

**[NOTE]** The alias gate now also rejects any token that only forwards to
another token and any of the 52 retired alias names, so re-adding an alias
without its comment fails. A second stylesheet pass removed 80 blocks (73
from `styles.css`, 7 from `tools.css`) that a fresh Chromium coverage run left
unmatched and whose selectors each need a class that nothing names; the
computed-style snapshot matched the pre-change baseline. `JF_CSS_COVERAGE`
is refused with Firefox or `--pilot`, and the docs describe it.
`parallel_tests.py` gains `--timeout` (default 1800 seconds), stops a hung
shard and stops discovery on Ctrl-C. A contract covers late Quality reads
that must not replace newer evidence. The redirect table lists
`#/advanced/settings`.

## 2026-11-30 — Phase 7 review: Sync map wording

**[NOTE]** The Phase 7 review found the divergent-copy guidance still named
the Sync map at its source in `sneck/hygiene.py`. The CLI rewrote it on
output, but the web UI Quality screen showed the original through
`/api/doctor?hygiene=1`. The text now names the Skills table in `hygiene.py`,
and the CLI rewrite is removed. The What to track form's new-column note
and a `tool-center.js` comment no longer mention the Sync map. The guidance
contract now checks the web payload, and a new contract rejects "Sync map"
in shipped Python, JavaScript and HTML.

## 2026-11-30 — Shorten preview and send

**[NOTE]** The configured TA-18/TD-18 comparison used the real Shorten
preview and review staging with a scripted model response. The preview
shows the exact request text, destination and output allowance. The
generation request must carry the preview plan for the same physical
copy, tree and destination. Editing the fixture after preview returned
409 before any model call. Rechecking and sending staged a review and
kept the source bytes unchanged. The final run passed 163 Chromium
scenarios with CSS coverage, the focused Firefox regression, Python 3.12
discovery with 2,669 tests, both smokes, and clean wheel and sdist
installs. See @docs/redesign-build/ux-review.md.

## 2026-11-30 — Offline v58 board preview

**[NOTE]** The historical handoff runtime mounted all 50 tracked v58
boards in offline Chrome 158 at 1440 × 900 with bundled IBM Plex fonts.
Each default render produced content with no console errors or external
requests. Side-panel selection and palette filtering worked in both
themes. The desktop tracking confirmation changed visible state and
logged runtime errors. Escape did not dismiss the light palette.

The private ZIP opens from a 50-link index, includes the font licence
under each theme and contains 74 verified member checksums. Independently
generated ZIP bytes matched. An extracted desktop board and the 390 px
dark tracking board both rendered. The full v13 export and runtime from
the approved export are still needed for the Q9 handoff. See
@docs/redesign-build/09-open-questions-and-risks.md.

## 2026-11-30 — Connection setup and test status

**[NOTE]** Paired the configured Connection form with TA-09/TD-09 at three
desktop widths and 390 px in both themes. The page showed “Connected”
immediately after reading the fixture settings. It now shows “Configured”
for a saved model and reports a passed test after the response arrives.
Unsaved connection edits disable the test button. A retry clears its old
result before sending. Saving a different endpoint drops the stored key
unless a replacement is supplied. The final run passed 162 Chromium
scenarios with CSS coverage and the focused Firefox regression. Python
3.12 discovery ran 2,667 tests, and both clean package installs passed.
See @docs/redesign-build/ux-review.md.

## 2026-11-30 — Tool action assertions in eval imports

**[NOTE]** The existing eval import now grades ordered, case-sensitive
tool names against a supplied trace. A missing or incomplete trace leaves
the case out of the pass-rate denominator, and a complete empty trace can
establish that a tool was absent. The text-only AI eval and ablation paths
refuse cases that require action evidence before calling a model. The
installed-wheel CLI graded a complete trace and excluded an incomplete
trace. Linux discovery ran 2,667 tests per version on Python 3.11–3.14.
Both smoke tests and clean installs of the wheel and sdist passed. See
@docs/03-cli-surface.md.

## 2026-11-30 — Shared OpenRouter study budget

**[NOTE]** The saved simulator and the isolated native capture now reserve
against the same one-use budget in a single process. The handoff binds the
reviewed backend, the exact saved result and the same credential. An
unverified exchange retains its reservation and stops further admissions.
The comparison can check the recorded simulation charge alongside the
native request records. The mocked pair verified 24 native requests and
stopped after one on a backend mismatch. Linux discovery ran 2,659 tests
per Python version from 3.11 through 3.14. Both smokes and both clean
package installs passed. DeepSeek's offline recipe counted all 34 bodies
in a separate scripted paired pass. The study still needs a conservative
estimator for the selected backend and verified prior day usage. See
@docs/48-ai-http-study-2026-11-17.md.

## 2026-11-30 — Isolated OpenCode relay

**[NOTE]** Pinned OpenCode 2.3.2 completed the 12 archived prompts through a
Bubblewrap relay and the host request guard. A separate paired run verified
the saved simulator and the relay against the same scripted OpenRouter
backend. The local checks confirmed a loopback-only network, a private host
socket and removal of per-case working files. The fixed TLS transport now
puts DNS, connection setup, HTTP headers and the SSE body under a subprocess
deadline. A mismatched backend stopped capture after the first guarded
request and preserved its accounting. Linux discovery ran 2,646 tests per
Python version from 3.11 through 3.14. Both smoke tests and clean installs of
the built wheel and sdist passed. An estimator and verified usage already
incurred on the selected route are still needed before attended capture. See
@docs/48-ai-http-study-2026-11-17.md.

## 2026-11-30 — Paired OpenRouter route binding

**[NOTE]** The private study path checks the archived fixture and pins the
product simulator and guarded capture to the same OpenRouter backend.
Mocked exchanges verified that a complete saved result can feed the native
guard, that fallback overrides are refused before sending, and that
comparison excludes unverified backends. The standalone transport fixes
the TLS destination and bounds response size. The isolated OpenCode relay
and attended provider verification remain open.

The filesystem-backed estimate found all four archived skills and 12
prompts and estimated 28,863 tokens for three passes with zero calls.
The rebuilt wheel and sdist both contained the study module and passed
clean-install checks. The pinned loopback replay still passed all 12 cases.

## 2026-11-30 — OpenCode capture guard

**[NOTE]** The loopback replay now reserves tokens before each scripted
provider request. It counts bootstrap traffic, caps output at the request,
checks model identity and usage from the completed response stream, and
preserves the accounting for a failed attempt. The guard serializes
admission across cases and stops further sends when a response cannot be
verified. The pinned CLI settled 32 scripted requests for 12 prompts,
accepted a terminal-choice usage fixture, and refused a second request
under a one-request limit. Live same-model evidence remains open. See
@docs/48-ai-http-study-2026-11-17.md.

## 2026-11-30 — Populated Skill reader review

**[NOTE]** Paired the Skill reader, with two divergent copies and a long
project path, with A04/D04 at 1280, 1440, 1920 and 390 px in both themes.
The copy selector now stays beside its label and the first document
paragraph moved about 30 px higher in the checked fixture. At 390 px the
selector stayed 44 px tall and the page had no horizontal overflow. The
board’s desktop layout adapts at 390 px. The live screen uses a place grid
and a bottom sheet for the selected square. See @docs/redesign-build/ux-review.md.

The same walkthrough found that reviewing a selected OpenCode comparison
opened Codex. The reader now checks that the replacement panel represents
the exact pair. It offers Needs attention when the panel cannot review
that pair, and the comparison stays available for reading. Closing the
review returns focus to the button that opened it without jumping back
to the square.

The final patch passed all 161 Chromium scenarios with CSS coverage, the
focused Firefox regression, Python 3.12 discovery with 2,596 tests and
both smokes. The phone keyboard check preserved focus and scroll position,
and all six fixture file hashes matched.

## 2026-11-30 — Contradiction judge review

**[NOTE]** Added an offline review packet and scorer for saved contradiction
checks. The packet includes the stored quotes and layers and withholds model
verdicts and candidate ranking. The scorer checks the exact run hash
and reports positive predictive value only when the run is complete and every
flagged pair has a decisive independent label. No predictive value has been
measured because the repository has no such labeled run.

## 2026-11-30 — OpenCode evidence verifier

**[NOTE]** Added an offline verifier for supplied attended OpenCode
observations. It binds the observations to a complete saved simulation,
validates matching prompt and listing hashes, compares first successful
skill calls, and excludes inconclusive trials. The loopback probe now emits
sanitized observations. Its OpenCode 2.3.2 replay checked 12 prompts across
32 requests, with eight scripted calls and four scripted no-calls. The
verifier rejects synthetic replay evidence. Live capture with enforced
limits and attended same-model agreement remain open.

Full discovery collected 2,590 tests on each of Python 3.11–3.14, with
13 skips on 3.11–3.13 and 12 on 3.14. Static, documentation, design token,
complexity, Store and web smoke, and retained AI evidence checks passed.

## 2026-11-30 — Handoff source preparation

**[NOTE]** Q9 now has a local archive of verified inputs. All 50 v58 boards
matched their tracked files at `4417012`, including four whose sample paths
were normalized before commit. Three briefs matched the same commit. The
Phase 0 token JSON, CSS, component implementation and font assets came from
`c3087ec`. Its token generator reproduced the checked-in CSS byte for byte.
Two builds of the 75-file input archive matched, and the archive's CRCs and
member bytes verified. The full design-system export and compatible canvas
runtime remain unverified. Q9 remains open.

The historical ZIP passes its CRC check and has all 168 file paths from
the tracked handoff folder. One IBM Plex licence file differs in line
endings and a single trailing space. The difference is present in the
introducing commit `3c67c42`. The folder copy matches the current app's
licence bytes. Both historical copies were preserved.

## 2026-11-30 — Editor reload confirmation

**[NOTE]** Headed Chrome received Ctrl+R with an unsaved editor draft at
1440 and 390 px in both themes. Browser dialog events confirmed the native
reload prompt. Cancel kept the draft and editor focus. Confirming a second
reload reopened the same editor with the saved text. The file hash matched
throughout, and a clean reload showed no prompt. The browser regression
exercises both choices in fresh tabs and passed in Chromium and Firefox.
The local patch against `24d3e8c` passed all 160 Chromium scenarios with
CSS coverage, Python 3.12 discovery with 2,576 tests and both smokes.

## 2026-11-30 — Round 7 visual comparison and install review

**[NOTE]** Compared the Round 7 static boards with the running app using
disposable data. The directory, Install and Skill copies were checked at
1280, 1440 and 1920 px and 390 px in both themes. Quality, Connection,
Shorten, shortcuts, backup and Empty trash states were sampled at 1440
and 390 px. A second pass opened the remaining Round 7 tool entry states.
The review records mismatched fixture states and layout decisions.

The filled Open Connection link now uses its button text color. Computed
contrast measured 16.86:1 in light and 15.98:1 in dark at 390 px. The
desktop and phone browser checks also passed on hover. Install discards an
obsolete registry lookup after the source or tab changes, including a late
failure. Editing the source also clears a completed review and its trust
confirmation. The browser regression uses stubbed responses and checks
that only the requested new artifact can appear for review.

The isolated replay also corrects the Round 7 directory's Shorten wording
in the generator and both boards. Shorten proposes an update to the whole
document and references. The offline Contradiction result was separately
checked with “1 source read” and “5 sources read” on the fixture.

The exact patch against `24d3e8c` passed all 159 Chromium scenarios in CSS
coverage mode and discovered 2,576 Python 3.12 tests with the two-shard
coverage check. Focused Firefox tests covered the connection link and
registry review. Both smokes, static documentation and token checks,
complexity, Ruff, clean package installs and wheel AI verification passed.
The 58 current Round 7 artboards passed their offline design checks.

## 2026-11-30 — Backup replacement review

**[NOTE]** The preview follows the Round 7 Backups board's warning when
the plan has a Replace row. Loading overwrites those matching entries
without moving the previous entries to Trash. The Load action references
the warning for assistive technology. A malformed plan leaves the chosen
file ready for another preview and prevents loading.

The combined tracking and backup changes passed 157 Chromium scenarios in
CSS coverage mode against `24d3e8c`. Python 3.12 discovery found 2,576 tests
and passed the two-shard coverage check. Documentation, design tokens,
complexity, Ruff, both smokes, clean wheel and source installs, and wheel AI
verification passed. The six frontend files covered by these fixes matched
that checkout in both artifacts. Firefox passed the focused tracking recovery,
folder feedback and backup preview checks. Two earlier instrumented runs
reached the phone sweep before their process deadline. The final run
completed the sweep and produced the coverage report.

## 2026-11-30 — Tracking form feedback

**[NOTE]** Add agent and Add project display the reason beside an unavailable
submit action. The action stays focusable and its description gives the
same reason. A rejected path withholds the preview, and a valid empty
project can still be added. When validation itself cannot complete, Check
folder again keeps the path and reruns the check. The check sends no
tracking write.

Both themes passed the form regression. Phone-layout checks at 320 and
390 px found 44 px Add controls, the reason associated with the control
and no horizontal overflow.

## 2026-11-30 — Tracking save recovery

**[NOTE]** What to track checks current settings after a conflicting revision
or an unconfirmed write. When the read succeeds, the notice explains the
outcome and the current controls reflect the saved settings. When the read
fails, Reload tracking settings is available and changes wait for a
successful read. Reload sends only reads. A confirmed save keeps Undo
available when refreshing the Skills table fails. An edit keeps its draft
when the same agent changes in another window and blocks saving it over the
current settings. Undo checks the current settings when its response is
lost. A delayed read that started before a confirmed save cannot overwrite
the new values.

A 390 px keyboard check confirmed a 44 px Reload action, only reads after
activation and focus returning to the What to track heading.
The tracking recovery checkpoint passed 2,576 discovered tests per
interpreter on Python 3.11–3.14 against `24d3e8c`.

## 2026-11-30 — Editor keyboard focus and palette ordering

**[NOTE]** A keyboard save keeps focus on the Save control while the write
is pending. After the reader replaces the editor, the heading receives lost
focus. Keyboard Undo restores that heading if the user stays on the same
visit and focus has not moved elsewhere. A held write tested one write after
a repeat Enter. The test also checks focus after an external file change
rejects the save. Manual runs at 1440 px light and 390 px dark restored the
original bytes after Undo.

The palette ranks skill name prefixes, then other name and description
matches. Category and agent matches stay in the results and count. A live
synthetic search put the direct matches first, opened the highlighted skill
with Enter and showed all 19 matches in the Skills table.

All 151 Chromium scenarios passed in CSS coverage mode, and Firefox passed
the focused editor regression. Python 3.11–3.14 each discovered 2,568 tests
and passed the two-shard coverage check. Both smokes, the documentation,
token, complexity and Ruff checks, clean package installs and installed
wheel AI verification passed. Palette fixtures with zero, one and 10,000
skills preserved the matching count and the five-result display limit.

## 2026-11-30 — New skill retry after a lost connection

**[NOTE]** New skill can check failed places without losing the draft.
The check refreshes the inventory and tests the exact flat destination
on disk before another Create can send a write. The create call still
rechecks the path. A committed file whose response was lost stays excluded,
and a place that is still unavailable keeps the form open even when another
retry writes successfully. Recheck occupied places can confirm that a
previously occupied destination has become vacant.

All 151 Chromium scenarios passed in CSS coverage mode. The three new
retry cases passed in Firefox across two runs. The combined Firefox run
timed out, and the occupied-place case passed when run independently.
Python 3.11–3.14 each discovered 2,567 tests and passed the two-shard
coverage check. Both smokes, the documentation, token, complexity and
Ruff gates, clean wheel and source installs, the same-name upgrade and
AI evidence and artifact verification passed.

The F5 keyboard sample verified the leave guard at both widths and in
both themes, and Save and Undo in one combination. The T3 keyboard sample
verified preview, save and Undo at 390 px dark and 1440 px light, with
invalid paths checked at the phone size. [UX review](redesign-build/ux-review.md)

## 2026-11-30 — Distribution replacement rehearsal and Phase 8 keyboard sample

**[NOTE]** Rehearsed replacing the published 1.0.2 distribution with one under a
different name on pip, pipx and uv. Uninstalling the old one first, then
installing, worked everywhere tested. An upgrade through a pointer package could
leave broken commands behind a successful exit.

**[NOTE]** A separate Phase 8 keyboard sample checked F8 at 1440 and 390 px
in both themes. Tab reached Refresh and Enter updated the row, cleared the
notice and returned focus to the Skills heading. The two dark variants
captured the transient row highlight. File hashes matched in all four
variants. [UX review](redesign-build/ux-review.md)

## 2026-11-30 — Phase 8 tracking, first launch and search comparisons

**[NOTE]** Recorded 136 board and product pairs across four widths and
both themes. Six What to track modes used the default settings, an
existing configuration, a deliberately unreadable file, a held read, a
blocked save and a real revision conflict from a second client. The
failed saves left the last confirmed agent selection in place. The
revision conflict preserved the other client's tool-group change.

The add forms were captured with valid and outside-home paths, and the
project form with a valid empty folder. The forms validate the paths.
Their unavailable actions and the tracking save guidance differ from
the boards. Skills captures include a held scan, its welcome card, a
filesystem with no skills and a notice after a real synthetic file
rename. The `code` search sample confirmed agent labels can promote
unrelated skills. A synthetic Improve a description proposal was used to
compare the tool page layout. No provider calls were made. [Review](redesign-build/ux-review.md)

## 2026-11-30 — Phase 8 Orca speech spot checks

**[NOTE]** Orca 46.1 and headed Chrome 158 completed the F2 and T1 spot
checks in an isolated X11 and AT-SPI session. Connecting a private Speech
Dispatcher to the local PulseAudio-compatible socket let its dummy output
module initialize. Orca recorded its utterances and the dispatcher
recorded delivery to the module.

F2 spoke the Codex copy's state, the available Undo, and the restored On
square with “Undone.” T1 spoke the Cursor dialog, its disk-impact text,
and tracking again after Undo. The Skills table lost and regained the
Cursor column, and hash checks confirmed that its files stayed intact.
The F2 square's pressed state describes the open panel, which was adding
an ambiguous cue alongside the copy's On state. The review records that
finding and the remaining physical-device checks. [Review](redesign-build/ux-review.md)

The Q8 record and status boards now agree on the November 28 decision to
include the existing handoff. Q9 still covers refreshing it from the
approved design system and canvas. [Decision register](redesign-build/09-open-questions-and-risks.md)

## 2026-11-30 — Phase 8 matched visual and Orca follow-up

**[NOTE]** Captured the four A15/D15 side-panel states at four widths in
both themes, for 32 board and product pairs. The Working sample held
the fixture's file lock. The Failed samples exercised both a failed
preview and an unconfirmed execution.

The editor and Needs attention comparisons use an unsaved TDD draft and
a Different item, respectively. When opening lines match, the revision
details are visible in the comparison after a version is selected and
before any write. The switched-off AI tool was tested from bookmarks.
It can be turned on and undone on the selected route. The board's longer
explanation and the indistinguishable initial version previews are open
review findings. [Review and walkthrough](redesign-build/ux-review.md)

The isolated Orca preflight emitted speech text without an audio server.
In the app, Firefox stalled after loading. Chrome emitted the Skills
heading, filter and result count before stalling. The preflight proves
the capture path, while F2 and T1 speech remain unverified.

## 2026-11-30 — Phase 8 keyboard and phone follow-up

**[NOTE]** Agent tracking, project counts, project selection and tool-group
controls keep focus during a save and show the most recent confirmed
setting. The browser regression holds a response, exercises a rejected
save, and checks that a repeat keypress sends one write. Keyboard focus
moves to the relevant heading when the Skills welcome or a notice is
dismissed or a copy comparison opens. Back returns to the comparison
action. The Add other agent preview names the Skills table.

The phone Undo bar uses both gutters for its available width. The
synthetic Trash message wrapped from about nine lines to two at 390 px
while keeping the actions visible. The typo and populated Trash board
comparisons added evidence for the missing-skill recovery and Restore
flows. Physical phones, the F2 and T1 speech checks, and the maintainer's
review and walkthrough are still open. [Review and walkthrough](redesign-build/ux-review.md)

All 148 Chromium scenarios passed with CSS coverage against frozen
production assets. Headed Chrome passed at actual 200% and 400% zoom.
Python 3.11–3.14 each ran 2,566 tests with 12–13 skips. Both smokes, all
local gates, clean wheel and source distribution installs, and the AI
verification checks passed. The tracking regression also passed in
Chromium and Firefox after its test used Shift+Tab to reach the preceding
control. Firefox passed the comparison regression as well.

## 2026-11-30 — Phase 8 acceptance in progress

**[NOTE]** The Skills table restores the refreshed square's focus when a
keyboard user invokes Undo on a toggle and stays on that visit. The browser
test also holds an Undo response while the user moves focus and verifies
that the new focus stays put. Python 3.11–3.14 each ran 2,566 tests with
12–13 skips. Both smokes, the token, documentation, complexity and Ruff
gates, the build and clean installs, and AI artifact verification passed.
All 146 Chromium scenarios passed with CSS coverage enabled after two
default runs reached the six-minute timeout. Focused F2 scenarios passed
in Chromium and Firefox. The prior commit `5bb4c0c` passed all 17 hosted
CI jobs.

The local Phase 8 review also passed the headed Chrome 200% and 400% zoom
check and found zero automated axe violations in 20 sampled states. The
review records the reproducible New skill offline retry blocker and
differences in Settings, What to track and global search. Physical phones,
the F2 and T1 Orca walkthroughs, S9 and the maintainer's five-task trial
remain open. [Review and walkthrough](redesign-build/ux-review.md)

## 2026-11-30 — Release brand checks

**[NOTE]** The public USPTO and EUIPO searches both show the earlier name
already registered in software-related classes. `.com`, `.org` and `.app` have RDAP registrations.
The agent mark terms review identified restrictions or unverified permission
for the small monochrome masks. The maintainer owns the release decisions on
the name and the four marks. Source records are in git history.

The release rename audit identified the pinned distribution names in the
installers and verification scripts. In a disposable three-wheel test,
pip 24.0 installed the new dependency before uninstalling the old full
distribution. The upgrade reported success even though uninstall removed
the shared module and command. The old-name pointer requires an upgrade
test that checks ownership of both.

A fresh synthetic bridge and the explicit uninstall-old, install-new,
install-bridge order both ran the expected code under pip 24.0. With uv
0.13.8, the fresh bridge worked, but the ordered run loaded old bytecode
when old and new source files shared a byte length and timestamp second.
Both dependency checks passed. The real artifacts and pipx still need
runtime verification.

## 2026-11-30 — Offline fidelity evidence recheck

**[NOTE]** The retained hashes, no-send prompt join and harness tests passed.
A private, hash-verified OpenCode 2.3.2 repeated all 12 cases in a network
namespace with only loopback. The fake provider scripted eight skill calls
and four no-call outcomes. The attended same-model comparison remains
open. [Study](48-ai-http-study-2026-11-17.md)

## 2026-11-30 — Repeatable computed-style captures

**[NOTE]** Snapshot runs seed displayed dates, restore explicit theme
preferences at the disclosure test boundary and park the pointer before
sampling the permanent-removal sheet. The reader copy and batch review
captures wait for their displayed results. Both fresh Chromium runs
passed 146 scenarios and matched all 872 snapshots byte for byte.
The standard browser run exercises real elapsed time.

## 2026-11-30 — HTTP fixture shutdown timing

**[NOTE]** Per-case HTTP fixtures waited for the standard server's
half-second idle shutdown poll. The shared fixture helper now checks every
20 milliseconds. The eight measured modules ran the same 113 tests before
and after, with combined runtimes of 67.246 and 12.227 seconds on Linux.
Each retained its request assertions and cleanup. Production uses its
original server loop.

## 2026-11-29 — Faster test feedback

**[NOTE]** The local sharder compares collected test IDs against discovery
under each requested interpreter. It reports shard time and skips. Independent
worker logs let shards continue while another shard finishes. On this Linux
machine, two-shard runs collected 2,566 tests in 150 seconds on Python 3.11
and 163 seconds on Python 3.14.

**[NOTE]** Windows Python 3.14 reports the slowest discovery entries.
The manual `benchmark_windows_shards` input adds a two-shard run after
full discovery and installer checks on both Windows jobs.

## 2026-11-29 — Phase 7 verified on main

**[NOTE]** The eight removal and documentation commits landed through
`140e988`. The final local suites ran 2,560 tests per Python version from
3.11 through 3.14, with 12–13 skips per version and no failures. All 146
Chromium scenarios passed. All 872 computed-style snapshots
matched the baseline with the same synthetic fixture paths, timestamps and
browser preferences. All 17 hosted jobs passed, including the standard
headless Chrome run. [GitHub CI](https://github.com/udayvarmora07/sneck/actions/runs/46288249862)

## 2026-11-29 — Phase 7 web UI documentation

**[NOTE]** The web UI docs describe the four shipped places, the phone tab bar,
legacy redirects and the frontend files. The README shows three synthetic
Skills table screenshots in desktop light, desktop dark and phone layouts.
The design docs record the canonical tokens and Q14's deferred extraction.

## 2026-11-29 — Phase 7 Doctor guidance

**[NOTE]** Doctor names the Skills table in the CLI's text and JSON guidance
for divergent copies. The contract exercises both formats and keeps the
`update preview` option. No Python function was removed.

## 2026-11-29 — Phase 7 unused stylesheet rules

**[NOTE]** Removed 289 unmatched selector blocks and 10 empty media wrappers
after checking the Chromium coverage union and current source references.
The design-system bundle and stylesheet order stay in place.
@docs/62-redesign-review-2026-11-28.md records the retained rules.

## 2026-11-29 — Phase 7 Home and helper removal

**[NOTE]** Removed 55 lines of Home markup, 134 lines of JavaScript and
three unused icons. Advanced still uses the map icon for Workspaces.
The route contract covers both the root and Home redirects to Skills.

- Retired the legacy token-toast test with its unused toggle and bulk helpers. The Paper F2 keyboard and mouse scenarios cover the current per-copy toggle and Undo. Those toasts have their own copy.
- Retired Home's independent listing fetch test with its card. The Paper "Quality lists observed Claude Code evidence and recovers from a failed read" scenario covers the retained evidence flow.
- Retired Home's failed and late read test with the card's request lifecycle. The Paper Quality scenario covers the retained failure and retry states.
- Retired Home's unknown-budget and absent-instance card test. The Paper "follow-up explains incomplete Quality scans and estimates plainly" scenario covers the retained Quality uncertainty disclosure.
- Retired Home's all-excluded and unrecognized-status card test. The Paper Quality evidence and incomplete-estimate checks cover the current messages. The card's status labels are retired.
- Retired Home's locale-specific number test. "V2 Workspace evidence and settings persist through navigation" checks Indian digit grouping in Paper Settings.
- Retired Home's unmount test with the card's pending request. The Paper Quality checks exercise navigation and recovery on the retained surface.
- Retired Home's missing report section test with the card's retry message. The Paper Quality evidence scenario exercises the live retry.
- Retired the Home Codex subtotal assertion with the card. `test_listing_text_separates_unknown_metadata_from_known_budget` covers the retained CLI distinction, and Paper's simulation-label test continues to cover the live AI views.

## 2026-11-29 — Phase 7 classic Skills shelf removal

**[NOTE]** Removed a net 72 lines of shelf markup and 106 lines of
JavaScript. The Paper Skills table owns the current filters. Route contracts
cover the saved search on all retired Skills views, and the browser checks a
readable linked copy with only its Claude Code column showing.

- Retired the shelf card label and library wording test with the cards.
  The Paper browser test "Skills reads copy states, filters, and returns
  keyboard focus from details" and the peer-link check cover named table
  controls. The old card wording has no table equivalent.
- Retired the shelf density test with the Comfortable and Compact choices.
  Paper has one table layout per width. The phone and desktop browser checks
  cover the shipped layouts.
- Retired the shelf letter header test with the letter sections. Paper has
  no letter groups. The browser checks "Responsive layouts in both themes"
  and "Phase 6 phone target and overflow sweep" cover the current layouts.

## 2026-11-29 — Phase 7 Sync map removal

**[NOTE]** Removed a net 114 lines of legacy map markup and 185 lines of
map state, menus, and actions. The classic shelf's project menu remains
with its callbacks until the shelf is removed. Legacy map links still open
Skills with their filters, and What to track keeps its confirmation dialog.

## 2026-11-29 — Phase 7 canonical tokens

**[NOTE]** Replaced 446 exact alias references and removed 52 alias
declarations. The contrast contract checks the same canonical colour pairs,
and the CSS gate rejects `alias:` markers in every top-level stylesheet.
Q14 records that Phase 7 preserves the current stylesheet order and leaves
screen and mixin extraction for after acceptance.

## 2026-11-29 — Phase 7 verification tooling

**[NOTE]** `JF_CSS_COVERAGE` collects Chromium's matched rule ranges from
each page and writes `unused-rules.json`. The static inventory reads 840
selector blocks in `styles.css`, 297 in `tools.css` and 545 in `layout.css`.
`tools/css_unused.py` checks class names against the HTML and JavaScript.
`JF_STYLE_SNAPSHOT` records computed styles after routes settle and during
the phone sweep, including expanded sheets and dialogs. The snapshot uses a
fixed display prefix for the randomized fixture directory. Opt-in collection
has its own outer timeout. The default suite retains its 360-second deadline.

## 2026-11-28 — Research and tools guidance

**[NOTE]** @AGENTS.md asks agents to research throughout the task, examine
decisions from several perspectives and check their assumptions. It
directs agents to use relevant tools already available on this laptop
and to learn from suitable free tools and open-source projects.

## 2026-11-29 — Large text on the smallest phone

**[NOTE]** Reading the public `mobile-agent-testers` project (MIT) showed a
test axis the suite lacked: its personas include the largest text size on a
small phone, where it found a blocker in another app. Sneck has a
"large" text size, but only the Settings round trip used it. A new e2e
scenario sets large text at 320px and runs the target-size and overflow
audit over twelve routes in both themes. It found no problems, takes about
ten seconds, and failed with a named selector when a probe forced an
overflow. No code from that project was copied. The agent-driven runs it
offers need a Claude token and repository secrets, and their findings vary
from run to run, so they are not part of the gate.

## 2026-11-29 — Faster local test runs

**[NOTE]** Profiling one interpreter showed the unit suite is mostly
waiting: 75 s of CPU in 224 s of wall time, with the 30 slowest tests adding
up to about 60 s. A RAM-backed temp root saved only about 11%. Four
concurrent shards, each with its own temp root, finished in 71 s with all
2,568 tests green, so `tools/parallel_tests.py` does that with the standard
library only. It repeats the setup module in every shard, as discovery
does, and fails unless the shards add up to the discovered count. Four
interpreters took about 5 minutes instead of about 16. CI, the release
checks and the documented ladder still use `discover`. The e2e script is
one sequential browser session and is not sharded: its scenarios share
fixture state, and a run under memory pressure (7 GB of swap in use, other
desktop apps open) failed four unrelated scenarios once, then passed
three times. Run it alone.

## 2026-11-29 — Phase 6 review follow-ups

**[NOTE]** A multi-reviewer pass over `6e7412a` found no runtime defect in
the phone layouts. It found test and record gaps, and those are now closed.
The 600px contract test reads every width query in the Paper and tool
stylesheets and in the page scripts. A max-width within 60px of the phone
cut-over must equal it, and a min-width must be one pixel above. Design
System rules keep their own 640px fold, which the test pins. Probes that
added a 640px block, a 640px min-width and a 640px script breakpoint each
failed the test. Markdown table header labels are now cut by character, so
a long emoji header never ends in half a character. The Skills sheet focus
restore always clears its pending flag.

The phone e2e scenarios gained: a background refresh that removes the
selected row while its sheet is open, the per-place status square on the
one-record desktop table, keyboard scrolling of a wide Markdown table above
the phone width, a check that the sticky-action forms really scroll, the
discard sheet at 390px as well as 320px, focus return after a toggle, the
long Attention and Trash lists in the touch-target sweep, and two animation
frames after each viewport change. Probes that broke the keyboard-scroll,
focus-return and scrolling assertions each failed their test.
Paper layouts now treat exactly 900px as wide, matching the Sheet's
`width < 900px`, and the contract test enforces it. The review's worry
that the bottom tabs stretch into the safe-area inset did not hold: the
existing `.bottomnav` padding already reserves it. A phone test now
fails if that padding goes. On desktop,
closing the panel returns focus to the grid cell the keyboard last
reached. The audit table has a Status column, and the checks emulation
cannot give (a real phone, screen readers, headed zoom) are Q13. Further
e2e coverage: a settled-render wait, fresh loads at 320 and 375px,
focusable controls hidden from assistive technology, the Undo toast and a
completed repair at 390px, and click plus keyboard on the tabs in both
themes.
`AGENTS.md` again asks for suitability checks before installing external
code. Q10 keeps "Developer" as owner, and the status page links both CI runs.

## 2026-11-28 — Paper phone layouts

**[NOTE]** Phase 6 aligns the Skills table, shell and Advanced at the 600px
phone breakpoint. Phone row taps open the selected place's sheet, and
closing it restores focus even when the selected row has left the table.
New skill keeps Create above the bottom tabs, and app confirmations open
as full-width sheets. The Reader, Why, Trash and Advanced fixes cover
touch areas and narrow layouts. Formatted Markdown tables and diagnosis
results wrap by label and value on phone. See the [Phase 6 audit](62-redesign-review-2026-11-28.md#phase-6-audit).

All 2,567 tests passed on Python 3.11–3.14 with platform-specific skips,
and both local Chromium runs passed all 145 scenarios. The smoke,
browser harness, Ruff, documentation, token and complexity checks
passed. Phase 6 landed at `6e7412a`. [GitHub CI run](https://github.com/udayvarmora07/sneck/actions/runs/46173130577).

## 2026-11-28 — Retry reads afresh

**[NOTE]** Root cause of the intermittent e2e failure "Copy comparison wraps
on phones, reads the selected path and recovers after a read failure": choosing
"The shared version" re-reads the Codex copy while the fixture still answers
503, and the earlier failure's alert stays on screen during that read. The test
then allowed reads and pressed Retry, and Retry joined the in-flight read
twice over: through `bodyInflight` in `ensureBodies`, and through the URL fan-in
in `Domain.api`. It reported that read's stale 503, and nothing read again. A
400 ms response delay reproduced it every time. The background refresh on
entering Needs attention was not involved: the test enters by a full page load,
and the request log showed only the boot refresh. Explicit retries now go
through `retryBodies`, which issues a fresh read in both layers. The replaced
read's outcome is ignored, and callers still waiting on it follow the
replacement. Unit tests cover both layers and both settle orders.

## 2026-11-28 — Project folder names in Advanced

**[NOTE]** A re-review of `3daaa20` found that Skill copies, and through the
shared `scopeName` change in `d14c572` the other Advanced tools, named every
project folder "This project". A project can have up to seven skill folders,
so the Location filter and the Sync place list showed identical entries.
Advanced now uses `placeName` from `model.js`, which keeps the folder name
("This project · .claude"). The Paper screens still use `scopeName` and show
one merged "This project". `tests/test_v2_tool_behaviors.py` covers both
Advanced components and the merged name.

## 2026-11-28 — Advanced re-review polish

**[NOTE]** Skill copies now uses clearer copy and place wording and catches duplicate new-profile names before saving. Phone touch targets are scoped to Advanced, including the review dialog. Five focused comparison retries passed under CPU load. The first full-suite attempt was interrupted after malformed inherited Git configuration affected its concurrent unittest run. The centred confirmation remains for Phase 8 review.

## 2026-11-28 — Paper follow-up recovery and layout

**[NOTE]** Returning to Needs attention or New skill refreshes folder
observations after a failed write. The project name and mark are consistent,
and the Read copy picker identifies project folders by path. The remaining
phone targets, disclosure chevrons, panel insets and welcome rows have
browser checks. Quality explains partial scans and text-length estimates in
plain language. See @docs/62-redesign-review-2026-11-28.md.

## 2026-11-28 — Paper write confirmations

**[NOTE]** Create and permanent removal confirmations stay visible and in
the live region on the route opened by the action. Leaving a screen clears
its old feedback. A late success stays with its original visit, while a late
write failure is still announced. Chromium covers creation, permanent
removal, manual navigation and navigation during the post-write file check.

## 2026-11-28 — Advanced Skill copies

**[NOTE]** The maintainer chose Advanced → Add skills → Skill copies for bulk
tags, profile assignment and operations on individual folders. A profile save
preserves the existing profile's description and native settings and refuses
a stale edit. Linked copies remain read-only. Chromium covers selection,
tagging, creating and extending profiles, inventory retry, and removal with
Undo.

## 2026-11-28 — Paper browser smoke

**[NOTE]** The browser smoke harness opens the Paper Skills route and waits
for two stable checks. It dismisses the welcome card for the populated
scenario so the table rows and Needs attention count are both exercised.
The empty and failure scenarios check their Paper messages. The harness
keeps its existing JSON fields.

## 2026-11-28 — Paper review fixes, Batch 2

**[NOTE]** New skill confirms before replacing edited instructions and
explains failed previews and creates. The Editor and phone touch targets
follow the approved rows. The Skills table uses chevron controls and falls
back to all desktop places for unknown filters. Needs attention names the
replacement source and blocks the fix shortcut after an error. Needs
attention and Trash reveal long lists in batches. The Skill page, Advanced,
Why and Trash use the approved terms and explain their evidence in plain
language. See @docs/62-redesign-review-2026-11-28.md for dispositions.

**[NOTE]** A Node benchmark of square statuses and row verdicts for 10,000
synthetic skills measured 340 ms before and 98 ms after, using medians of
five timed runs per revision. The browser now renders the Working indicator
on visible cells while retaining its existing status and verdict data until
the filesystem refresh. This benchmark measures model work only.

**[NOTE]** The final tree passed 2,561 tests on each of Python 3.11–3.14
(13 skipped on 3.11–3.13 and 12 on 3.14), all 124 Chromium checks,
the focused Firefox popup check, both smokes, documentation, tokens,
complexity, and Ruff. Synthetic screenshots cover both themes at 390,
1,280, 1,440 and 1,920 px.

## 2026-11-28 — Paper review fixes, Batch 1

**[NOTE]** First launch shows the detected folders and the A16 welcome card.
The Paper disclosure icon keeps its size across the reader, Editor, Trash
and tool and Settings rails. Old Skills routes replace their history entry
with the Paper table. The Skill page’s Read copy picker retains access to
same-name copies, including reloads from an exact tool result.

**[NOTE]** Doctor separates index health from its broader findings and
links to Needs attention when there are items. Why checks existing copies
first and links to the Skill page. Trash receipts, backup reviews, Needs
attention errors, and success notices clear on navigation. In-flight write
failures still appear when they finish. See @docs/62-redesign-review-2026-11-28.md.

**[NOTE]** Commit `6e0fa71` passed 2,560 tests on each of Python 3.11–3.14
(13 skipped on 3.11–3.13 and 12 on 3.14), 113 Chromium browser checks,
both smokes, documentation, tokens, complexity, and Ruff.

## 2026-11-28 — Redesign review at Phase 5

**[NOTE]** Five parallel read-only reviews covered design fidelity, UX,
frontend code, backend data safety, and process and docs. They checked the
build at `3c67c42`. Findings are in @docs/62-redesign-review-2026-11-28.md.
The fix-now items are:

- the 6 px disclosure chevron caused by the classic `styles.css` override;
- the first-launch screen not matching A16;
- links into classic views (Exact instances, Agents overview, Sync map);
- Doctor's index pill contradicting its own findings;
- Why isn't it running? opening on a non-problem;
- state carrying over between routes.

The backend found no data-loss path and no locked-constraint change. On
Python 3.12 the suite ran 2,557 tests, OK, 13 skipped. Python 3.11, 3.13 and
3.14 and the Chromium e2e were not re-run.

## 2026-11-28 — Paper Advanced directory

**[NOTE]** The maintainer approved Q2. Advanced groups existing tools by
task, keeps Settings and What to track available when tool groups are off,
and preserves the directory search when returning from a tool. The Add
skills switch now controls Update from folder. Doctor has its own report
in Check my setup and uses the existing hygiene API.

**[NOTE]** The maintainer requested all current work be pushed to main,
including the older handoff package. The S9 screen remains ready for review.

**[NOTE]** Local verification passed on Python 3.11–3.14 and in all 104
Chromium checks. Advanced is ready for the maintainer's S9 screen review.

## 2026-11-28 — Phase 4 passed hosted CI

**[NOTE]** Needs attention and Trash & backups landed at `382364b` on `main`.
All 17 GitHub CI jobs passed. The Advanced tool mapping decision (Q2)
precedes Phase 5 implementation.
[GitHub CI run](https://github.com/udayvarmora07/sneck/actions/runs/46113385797).

## 2026-11-28 — Paper Trash & backups

**[NOTE]** The maintainer approved Needs attention and delegated the scope
and restore-conflict choices. Trash & backups shows a unified library and
agent list. Restore addresses the exact saved copy and preserves it when
the destination is occupied. Permanent emptying applies to the library.
Checked library imports preserve the reviewed action for each entry and
keep existing folders when an addition's destination becomes occupied.
The download date and size are shown after browser handoff and stored per
browser.

**[NOTE]** Local verification passed on Linux with Python 3.11–3.14,
including 103 Chromium checks and headed zoom at 200% and 400%. The
maintainer approved Trash & backups for Phase 4 integration.

## 2026-11-28 — Paper Needs attention

**[NOTE]** The redesigned screen uses the same per-place issues for To fix
and the navigation count. Review shows the exact folders and document
comparison before checked replacement. Skipped issues remain selectable.
Verified repairs appear under Fixed, and Undo checks the installed tree
before restoring the prior folder. Binary and ambiguous copies keep manual
guidance.

## 2026-11-28 — Phase 3 passed hosted CI

**[NOTE]** Commit `614bc4b` landed as a fast-forward on `main`. All 17 GitHub
CI jobs passed, including the cross-platform suites and the browser run.
[GitHub CI run](https://github.com/udayvarmora07/sneck/actions/runs/46056334181).

## 2026-11-28 — Editor approved for Phase 3 integration

**[NOTE]** The maintainer approved the Editor checkpoint. A failed staging
cleanup after publication now leaves confirmed saves and their Undo receipts
in the response. Sneck records the leftover staging path for diagnosis.

## 2026-11-28 — Editor saves to missing places

**[NOTE]** The Editor now lists missing writable places unchecked. Save
publishes the edited document with the source’s supporting files. The
server verifies the exact source document and each observed destination
root. It refuses occupied destinations and returns a tree receipt for
every confirmed addition. Undo restores existing snapshots and moves an
added folder to Trash while its tree still matches the receipt. A failed
index update after a successful move returns the actual Trash path.

## 2026-11-28 — Paper review and Phase 3 integration

**[NOTE]** The integration includes the four-artifact review corrections and
the Skill page, Editor, New skill page and per-skill diagnosis completed so
far. Saving an edited skill to a new location remains open in @docs/redesign-build/build-progress.md.

## 2026-11-27 — Exact Skill page documents and Details

**[NOTE]** Read and File text use the same on-disk document from the selected
folder. Details shows supporting-file line counts where available and the
personal Claude Code skill listing estimate. The reader checks the selected
folder and hash before showing the document. An out-of-date library index
can no longer supply the Skill page’s rendered body.

## 2026-11-27 — Paper everyday skill workflows

**[NOTE]** The working tree has the Paper Skill page, Editor, New skill page
and per-skill diagnosis. The reader reuses the Skills table’s checked changes.
Editor writes and Undo verify an exact folder and document hash. The create
preview uses the same serializer as the write, and the diagnosis distinguishes
observed settings from unknown runtime behavior. The open acceptance items are
recorded in @docs/redesign-build/build-progress.md.

## 2026-11-27 — Phase 3 status check

**[NOTE]** Updated the project status board to show Phase 2 on `main`, the
four-artifact corrections in the working tree, and the Skill page as the first
Phase 3 task. The build plan lists the four browser flows required to close
Phase 3. See `project-status.md` (now only in Git history).

## 2026-11-27 — Paper and tracking corrections from the four-artifact review

**[NOTE]** Skills now reports Claude Code's observed Off declaration and
OpenCode's Deny rule. Replacement previews state how each affected skill file
will be switched. The two-version panel reads both versions and marks their
squares on hover and focus. Below 900 px the panel is a sheet and returns focus
to its opener. The Skills table now hosts the stop-tracking confirmation and
project-picker shortcuts. The navigation count uses the same evidence across
routes, and Undo stays available while the user is on the page.

**[NOTE]** Tracking Undo uses the revision of the save it reverses. The write
response carries that operation's revision even if another writer advances it.
Readable broken settings get a private backup. Links, non-regular entries
and oversized files are moved aside intact. An incomplete folder scan
withholds exact disappearance counts. The favicon uses the kit's small mark,
the data-root example resolves correctly, and the tests check inline tokens,
the replacement file state and the browser latency budgets.

## 2026-11-27 — Paper redesign Phase 2 Skills table

**[NOTE]** The Skills route now opens the table and its selected-square
panel. The phone-width list shows one agent and opens a modal sheet. The
artifact review checked the approved local v13 tokens and v58 boards against
the implementation and consulted the corresponding Claude session records.
It fixed wrapped agent-folder headers and keyboard focus after choosing a
“Did you mean” search suggestion. See @docs/redesign-build/build-progress.md.

**[NOTE]** The table uses existing checked batch operations and exact Trash
entries for copy changes. Regression cases exercise a populated folder
appearing during Sync, a dangling destination link, and permissions changes
invalidating a reviewed batch. The guarded Undo checks the replacement
before moving it to Trash and putting back the saved folder.

**[NOTE]** All 87 Chromium scenarios and the Python 3.11–3.14 discovery
suites passed locally. Retrying the live design references in the regular
Chrome profile verified the Shadows values, the canvas artboard list, and the
naming and brand-kit guidance. The exported boards still support comparison
of prototype screen content.

## 2026-11-27 — Paper redesign Phase 1 shell

**[NOTE]** Added the four-place desktop and phone navigation, hash router and
redirects, shared dialog and Undo components, search and command palette, and
Not found screen. Existing Agents overview and Sync map workflows are
available from Skills views during the transition. Browser regression checks
cover search and navigation, including clearing URL filters on return to
plain Skills. See @docs/redesign-build/build-progress.md for local and integration status.

**[NOTE]** The Python 3.11–3.14 suites and 78 Chromium scenarios passed
locally, along with smoke, static, HTTP and packaging checks. Search and Not
found were inspected in both themes at desktop and phone widths.

**[NOTE]** The integration review found draft loss on Back and Cancel, a
late template response that could overwrite typed instructions, and a direct
editor route that could not retry a failed read. Added browser regressions and
fixed these cases. A tracking form also retains input when only the hash query
changes.

**[NOTE]** Phase 1 reached `main` as `72401c7` after local verification of
the staged tree. All 17 GitHub jobs passed, including the Linux, macOS,
Windows and headless Chromium suites.
[GitHub CI run](https://github.com/udayvarmora07/sneck/actions/runs/45997716936)

## 2026-11-27 — Paper redesign Phase 0 foundations

**[NOTE]** Imported the approved v13 design-system export into the current web
UI. The generated token sheet changes both themes through temporary aliases.
The app uses the approved Sneck lockup and monochrome agent marks, and
ships the IBM Plex subsets with their licence. The contrast and package checks
cover the new assets. The Turned off filter now includes mixed-state copies,
and Contradiction check recognises unqualified tabs versus spaces directives.
See @docs/redesign-build/build-progress.md for the remaining screen work.

**[NOTE]** The browser fixture now runs from an empty project inside its
temporary home. The existing checkout's installed project skills were changing
search matches and Add to agent targets. All 71 browser checks passed after
isolation. The Python 3.11–3.14 suites, smoke checks, token and documentation
checks, and pinned wheel and sdist clean installs also passed locally.

**[NOTE]** Phase 0 reached `main` as `c3087ec` after the staged snapshot passed
the local verification ladder. All 17 jobs passed on GitHub, including the
Linux, macOS, and Windows suites.
[GitHub CI run](https://github.com/udayvarmora07/sneck/actions/runs/45982680566)

## 2026-11-27 — Redesign status board refreshed

**[NOTE]** Updated `project-status.md` and `project-status.html` from the approved
v13 design system, v58 screen inventory and current build checklist. The board
records Q3 as settled, flags the older handoff package, and points to Phase 0
when the maintainer resumes implementation.

## 2026-11-27 — Brand working files and project status committed

**[NOTE]** Committed the remaining brand exploration files in `branding/sneck/`
(work boards, Field J variants, concept sheet, kit check, shelf and test sheets,
and `renders/`) plus the root `project-status.md` / `project-status.html` board.
Before commit: gitleaks found no leaks, and a scan found no emails other than the
`alex@example.com` placeholder, no home paths and no PNG text metadata. Per Q8,
`handoff/` (and its zip, a byte-identical copy of the folder) stays out of git.
No product code changed.

## 2026-11-27 — Redesign decisions Q1, Q3, Q4, Q8

**[SPEC]** The maintainer chose the recommended answers: Cursor and custom-agent squares say On
with "settings aren't checked" in the panel (Q1); the token gate reads `design/tokens.json` and
`DESIGN.md` becomes a guide without colour values (Q3); Off in settings does not count in Needs
attention (Q4); `requirements.md`, `ui-progress.md` and `designs/final/` are committed after the
sample home path in four boards was changed to `/home/you/` (Q8). Recorded in
@docs/redesign-build/09-open-questions-and-risks.md.

## 2026-11-27 — Redesign build spec

**[NOTE]** Added @docs/61-redesign-build-spec-2026-11-27.md and ten files in
`docs/redesign-build/`: the plan to build the approved redesign (design system
v13, canvas v58) into `sneck/webui/` without a build step or new backend
routes, in phases 0–8. Sources were read on 2026-11-27: the design system
artifact (tokens, README, 18 component guides, `bundle.css`), all 25 light
boards in `designs/final/` (byte-identical to the canvas; sampled sha256), the
briefs, and the current code (routes, model, API calls, packaging and the 12
test files that read the frontend). No product code changed.

**[NOTE]** Findings recorded in the spec: the handoff package is stale (DS v11,
14 screens); the Advanced board lists 11 tool rows while the app has 21 tool
ids (Q2); Cursor and custom agents have no settings reader, so whether their
squares may say On is open (Q1); `requirements.md`, `ui-progress.md` and
`designs/final/` are untracked although the spec cites them (Q8); two board
pairs hard-code a sample home path with the maintainer's first name in their
scripts.

## 2026-11-27 — Seven-day session audit, repository cleanup, suite isolation

**[NOTE] Audit.** All 16 Claude sessions of 2026-11-20…27 (and the Codex
sessions that resumed two of them) were read against `main`. Every change they
made is on `main` and `origin/main`; CI is green on `10e4aec`. The two sessions
that ended mid-work (2026-11-22 AI QA batch 3, 2026-11-23 UI pass) were finished
in `bd67b89` and `f814d4f`/`0766a0f`.

**[NOTE] Cleanup.** Removed the worktrees and branches whose work was already
on `main`: `claude/ci-portability-4e60d5` (every patch on `main`),
`claude/list-perf-965a4d` (landed as `82a4bfd`/`5db30c6`) and the agent
worktree `agent-a08c0fe58a3d5c3ea`, whose uncommitted diff is on `main` in
`868e67a`, except a stat-counting fixture that `487de61` replaced on purpose.
Deleted the two stale Dependabot branches (PRs #16 and #18 closed; `main` pins
`checkout` 7.0.1 and `setup-node` 7.1.0). Each tip and the worktree diff are
kept under `refs/wip/branches/*` and `refs/wip/stale-worktrees/agent-a08c-20261127`.
The installed third-party skills in `.agents/skills` and `.claude/skills` are
excluded locally (`.git/info/exclude`), not committed.

**[SPEC]** The unit suite no longer treats the checkout as a project.
`tests/test_00_portable_environment.py` wraps `scopes._cwd()` so that, while the
working directory is the repository root, project scopes read an empty folder.
Before this, those installed skills made 15 "all scopes" tests fail locally
while CI (a clean checkout) stayed green. Tests that `chdir` or patch `_cwd`
are unaffected; `test_the_checkout_is_not_a_project_but_other_folders_are`
covers both sides.

## 2026-11-27 — Checkout move and two defects

**[NOTE]** `git worktree repair` updated the worktrees after the local checkout
moved. `check_docs.py` had silently stopped checking all 37 README links after the
GitHub repository changed name; it now checks the current prefixes.

**[NOTE] Defects found.** (1) In-process `--data-dir` set the data variable for
the rest of the process, and the leak pointed 478 tests at deleted temp roots.
`cli.main` now scopes the override to one command (`_scoped_data_env`). (2) The
suite clears an inherited data variable and the harnesses set it, so a
developer's own setting cannot aim tests at their library. (3) The unsafe-root
hint first suggested a base that resolved back to the same unsafe folder; it now
names a fresh private subtree.

## 2026-11-26 — Agent tracking web UI

Mapped the approved Agent tracking screens onto the shipped UI (option A): What to track at
`#/settings/tracking` with Add other agent / Edit and Add project folder
(`index.html` markup, `trackingMixin` in `app.js`), Sync map column ▾ menus
whose Stop tracking confirm opens in the map's side panel, the Skills project
picker and notices (Found agent, broken file, missing project, no agents),
Tools hiding switched-off groups with a Turn it on page, a Tools → Settings
"What to track" row, and palette entries. `model.js` gains `agentMark` (marks
for agents the table doesn't list). Every change is one revision-checked PUT
with Undo; only the newest change keeps its Undo, because Undo restores the
whole earlier document. Failures, including 409, show beside their row.

Verified by hand in the built-in browser on the seeded e2e fixture: stop and
Undo, the panel confirm (focus to its heading, Esc back to ▾), add Kilo with
live checks, tool groups off/on, the project picker, the Found Gemini notice,
a 409 from a file changed on disk, a broken file and Reset, and no horizontal
scroll at 375 px. `tools/e2e_v2/browser.cjs` gains two tests (stop tracking
with Undo; add then remove a custom agent) and the tracking pages join the
overflow sweep; `run.py` seeds `~/.kilo/skills`.
`tests/test_v2_interface_contracts.py` now allows the documented
`/api/tracking` family.

Fixed after the first e2e run: `refresh()` had awaited the tracking report, so
every refresh took as long as its slowest read; "Backup download/import"
failed because its second file was picked while the first import's refresh
still held `busy`. The report now loads alongside, never blocking the skills,
and a sequence number keeps an older read from replacing a newer read or a
save's answer. The column menu and project picker follow the WAI-ARIA menu
button pattern: focus moves to the first item on open, arrows move, Esc returns
to the button, Tab out closes. "Add-to-agent single target is selected and
creates a copy" fails on untouched `HEAD` too (checked on a `git archive HEAD`
copy with the repo-root skill folders present), so it was not caused here.

The maintainer confirmed A ("A: fit shipped UI") afterwards. Per its second
condition, both stop-tracking confirms gained the mini table preview: today's
columns and their skill counts, the leaving one struck through and hatched.

An independent review (Sonnet subagent) found state bugs, all fixed:
- Undo is not offered when removing a project folder or custom agent whose
  folder is gone (the server would refuse to re-add it).
- An "Only <agent>" Skills filter resets when that agent leaves.
- Switches and radios re-render after a failed save.
- Failures off the What to track page show as a toast.
- Undo waits while another save runs.
- Focus returns to the picker button after a choice.
- The info lines sit outside `role="menu"`, and Home/End work.
- The column menu is placed on the viewport, so the scrolling table no longer
  clips it.
- Names compare with spaces collapsed, as the server does.
- A folder check for earlier text can't land.

A full e2e run then caught a regression the manual checks had missed: the
shared dialog read `dialog.columns.length` for every dialog, so every other
dialog failed to render (14 tests). It is guarded now. "No uncaught page
errors" stayed green throughout: a Vue render error is not a page error, so
that check can't see this class of failure.

"Backup download/import" raced the first import's refresh, which holds the
disabled picker for about 50 ms. It passed or failed by timing. The test now
waits for the picker to be enabled before the second pick.

Final run: 69 pass. Two fail, and both fail on an untouched `HEAD` copy too:
"Header search reopens…" and "Add-to-agent single target…".

## 2026-11-26 — Agent tracking backend

- New `sneck/tracking.py` (named by the signed-off contract) for
  `<data>/tracking.json`: hand-readable, home-relative paths, atomic write with
  mode 0600 under the cross-process mutation lock, `revision` checked (stale →
  409 "These settings changed in another window."), a broken file shown as
  "track everything found" and copied to `<data>/tracking.broken-<stamp>.json`
  before the first new save.
- Routes: `GET /api/tracking` (settings plus live report: per agent found /
  folder status / skill count / skills only here / folders read / also reads;
  Shared folder; project folders; newly found agents), `PUT /api/tracking`
  (whole document, every rule re-checked; Undo = PUT the previous one) and
  `POST /api/tracking/check-folder` (read-only; counts skill folders by
  existence of `SKILL.md`, never opens a file).
- `scopes.known_scopes()` gains an optional overlay that only the web server
  binds per request thread, so `/api/scopes`, stats, skills, search, tokens,
  batch, sync and per-skill writes filter or refuse untracked agents on the
  server ("Cursor isn't tracked…"); custom agents get a writable flat scope;
  project scopes follow `projects.showing`. The CLI binds nothing, so
  `--scope` is unchanged. A missing file reproduces today's view exactly.
- Hostile review fixes before declaring done: a hand-edited file can't point a
  custom agent or the shown project outside the home folder (left out of the
  view, never writable); the home folder is never auto-listed as a project;
  links inside a tracked agent into an untracked agent's folder still read as
  the tracked agent's skill; agents on the page at the first choice count as
  seen, so the "Found Gemini" notice fires only for later arrivals.
- Complexity ratchet: `known_scopes`, `_route_library_get`, `_route_new_post`
  and `_route_put` were split into helpers; their baselines go down, none up.
- Found while verifying: the repo-root `.claude/skills/` and `.agents/skills/`
  installed on 2026-11-24 are picked up as start-up project scopes, so 15
  existing tests fail when the suite runs from the repository root — on an
  untouched `HEAD` checkout too — and pass from a clean working directory.
  Not caused by this change; left as is.
- UI not started: the approved screens assume the unshipped "one table"
  redesign; waiting on the maintainer's choice (see `task.md`).

## 2026-11-24 — Install AI Tooltip project skills

- Installed `uxui-workflow` and all 12 skill folders from `ai-tooltip-skill-set`
  under both `.agents/skills/` and `.claude/skills/`. The upstream skill files,
  phase references and per-skill `LICENSE.txt` notices are copied unchanged.
- Sources: [AiTooltip/uxui-workflow](https://github.com/AiTooltip/uxui-workflow)
  at `2f507d7c50efaaaefc7a05e16aecbc8b4aa6df18` and
  [AiTooltip/ai-tooltip-skill-set](https://github.com/AiTooltip/ai-tooltip-skill-set)
  at `e200967b38c4d4193af21c71c96e431cfc15eee8`.
- Codex's current project skill root is `.agents/skills/`; Claude Code's is
  `.claude/skills/`. Other agents that implement the shared project skill root
  can discover the `.agents/skills/` copies. The skill sources remain Claude
  authored; UI steps that depend on Claude Design may need the documented HTML
  fallback in other agents.
- Verified all 13 skills in each root and compared the copies with the cloned
  source trees. No automated tests were run; this change only adds skill files
  and project delivery records.

## 2026-11-24 — Repeat UI and workflow audit

- Sync map actions wrap within the side panel. An inventory with tied copies
  exposed a clipped Inbox link at a 1366-pixel viewport.
- Browser Back closes an idle dialog from the previous page and moves focus
  to the destination heading. Unsaved editor changes still trigger a discard
  confirmation.
- The AI draft scope selector uses singular wording for a one-skill library.
- Browser regressions cover a tied-copy panel at 1366, 1024 and 320 pixels
  and the Back sequence from an open New skill dialog.
- Repeat verification passed 70 Chromium and 69 Firefox scenarios, plus
  2,473 Python test cases with 13 skips. Chromium included real 200% and 400%
  zoom. The audit recorded five visual checks per image for 85 captures.
  Axe reported zero violations across 124 page and 14 dialog scans.

## 2026-11-23 — Desktop UI and workflow audit

- Empty Home, Skills, Inbox and Sync map states now describe the observed
  state and offer relevant actions. The populated Home cards show a navigation
  affordance, and Skills sorts controls and status counts into readable rows.
- Exact-copy reviews keep their heading and actions in view while long
  selections scroll inside a keyboard-focusable list. Checkbox accents follow
  the app palette.
- The reader exposes copy selection and highlighting alongside the document
  at laptop and narrow widths. The editor has labeled formatting controls, a
  shared Write/Preview switch and an in-flow save area on shorter screens.
- The header command palette has a pointer entry. Global search clears stale
  Skills filters, arrow selection stays in view, and single-key shortcuts
  respect focused controls. Search and the reader tree omit non-skill
  observations. Reader history is refreshed on skill navigation.
- Trigger, eval, budget, overlap, description and contradiction previews must
  still match the displayed inputs before the UI permits a model send. Late
  estimates are discarded when their inputs change. The Trigger test picker
  hides records ineligible for simulation.
- Reference decisions came from Linear's empty and detail states, Raycast's
  grouped keyboard search and Primer's data-table guidance. Sneck
  retains its own desktop layout and the tokens in DESIGN.md.
- Verification covered 2,473 Python test cases with 13 skips, 68 Chromium
  scenarios, 67 Firefox scenarios, both smoke suites, and 16 HTTP contract
  requests. Chromium ran 200% and 400% zoom checks. Automated accessibility
  scans covered 31 views in both themes at 1366 and 320 pixels. The separate
  visual log records five checks on each of 81 captures. Model-enabled browser
  scenarios used synthetic responses.

## 2026-11-23 — One interface at `/`, desktop-first redesign pass

- The classic interface is removed. The interface moved from `webui/v2/` to
  `webui/` and is served at `/`; `/index.html`, `/v2`, `/v2/`, `/classic` and
  `/classic/` answer a 307 to `/` with fixed local locations. `/v2/<asset>` still
  serves old asset links. Classic-only tests (131), `tools/e2e_classic` and
  `static/fonts/plex.css` are deleted; shared domain, preference and renderer
  tests are kept, and the exact state-label map test now loads `domain.js`
  directly.
- The look follows `DESIGN.md` again, rewritten for the one interface: cool
  bone ground instead of cream, IBM Plex Sans (vendored) instead of Jakarta and
  Newsreader, Plex Mono for every identifier, ink primary buttons, a teal signal
  ink for focus, the current tab and counts, and a cool graphite dark theme.
  `check_design_tokens.py` reads the current tokens (light and dark) and passes.
- Desktop first (the server is loopback-only, so users are on laptops and
  monitors): Home agent cards use an auto-fill grid with meters on the card
  floor; the Skills header fits a 768px screen; the reader shows the skill's real
  name in mono and folds long descriptions; code blocks scroll sideways; the Sync
  map fits six agents at 1280px and is capped on wide screens; Recovery stacks
  its short cards; Tools pages share one frame with a pinned "All tools" link.
- Quality renders findings 50 at a time (a 2,000-finding library was a
  110,000px page). Validate a copy and Update from folder filter their copy
  pickers instead of listing 2,077 options.
- The command palette is a grouped, arrow-key list that finds pages by
  synonyms; the header search lists matches instead of switching pages while
  typing. Disabled buttons look unavailable; focus rings are one teal ring.
- AI pages with AI off say what the tool does and show the three-step flow; the
  AI settings page leads with the no-login warning. Copy fixes: "Can't be read"
  everywhere, "Review" instead of "Fix it", sizes in KB/MB, no middle-dot
  metadata, no stale "both interfaces" or CLI-only wording.
- Evidence: two audits and seven five-pass reports covering 182 captures.
  The dark-core and laptop drafts were recovered from the interrupted session.
  The earlier Help capture showed search. Help, diagnosis and add-to-agent
  dialogs were checked separately with local fixtures.
- The resumed review made selected controls easier to see in both themes,
  restored the height of new-skill textareas, showed full reader paths by
  agent, and fixed the Quality evidence disclosure and narrow-window Tools
  navigation. Header search clears between reader entries, and Show all opens
  the filtered shelf even when a suggestion is highlighted. The diagnosis
  dialog groups its controls and makes the full skill path available on demand.
- Package commands again show offline registry evidence beside the exact
  command. Workspace inspection ignores duplicate submissions while loading.
- Porting notes and Explain risk findings work with AI off. When a model is
  configured, the app shows the optional request and destination before sending,
  and a change to the prompt or destination invalidates the preview.
- The browser harness checks the root interface on six viewports and five
  scenarios. The remaining migration tests and complexity baseline were
  brought into line with the root interface and simplified routing.

## 2026-11-23 — Render skill Markdown in both readers

- Both readers and the editor previews share the locally bundled markdown-it
  15.0.3 parser. Pipe tables have column headers and scoped scrolling. Nested
  lists, task checkboxes, quotes, headings and code render from Markdown tokens.
- V2 comparison marks rendered blocks and table rows. HTML remains text,
  images render as alt text, and v2 retains visible link destinations.
- Added the upstream bundle integrity check and packaged license notices.
  Regression cases cover formatting, content safety and narrow screens.

## 2026-11-22 — Resume AI feature QA

- Resumed the interrupted Claude QA on the staged batch 3 tree and recovered
  the CLI, browser, accessibility, static-analysis and mutation evidence.
- Fixed ablation intervals that changed when identical outcomes arrived in a
  different order. Section ablations match historical runs only for the same
  section and skill revision. Form feeds no longer create section boundaries.
- Kept fenced examples out of contradiction candidates when a would-be
  closing fence has an info string. Malformed judge and routing answers no
  longer abort the run when their IDs or choices are arrays or objects.
- Fixed home-relative source labels for Windows in contradiction reports,
  following failures in the hosted Windows suites.
- The CDP smoke harness opens a blank tab and attaches scenario hooks before
  navigating, so it starts one navigation per check.
- Description rewrites need usable held-out scores to recommend a candidate.
  The gap needs four answered prompts per split. Repeats of one prompt count
  once toward that minimum.

## 2026-11-22 — Rewrite gap, three-vote judge, reasons per rule

- Description rewrites report `gap` (seen-prompt score minus held-out score),
  flag `overfit` at 0.2 or more, and add a `selection_note` when several
  candidates compete on the same prompts.
- The contradiction judge accepts `votes` 3 (both orders plus a repeat,
  unanimous or `unclear`); `--votes` on the CLI and a v2 control.
- `density` rows count `with_reason`, `conditional` and `prohibitive`
  directive lines (wording effect from arXiv 2611.04367, model-dependent).
- New test: instruction text planted in a skill reaches the judge only inside
  an untrusted block and never in the system prompt.
- `ai ablate` adds `previous`: the last ablation of the same skill and section,
  labelled with its model and whether model and revision still match.
- Claude Code listing sections add `largest_cuts`, ranked across all entries,
  because `entries` stops at 100 and could hide the biggest cuts.
- Built in a separate worktree while the previous batch's ladder ran.

## 2026-11-22 — Thin descriptions, placebo arm, density and stale references

- Listing entries carry `thin` (description under the validator's 20
  characters, name-only entries excluded); `doctor --hygiene` and the v2
  listing card list them.
- `ai ablate --placebo` / `placebo: true` runs a third variant with the removed
  text swapped for same-length neutral filler and reports `placebo_statistics`.
- `ai conflicts` reports `density` per instruction file (dense above 150) and,
  with a project, deterministic `stale_references` for paths, package scripts,
  make targets and Python files that do not exist. On this repository it found
  none after bare file names were resolved project-wide.

## 2026-11-22 — Round 4 research and literature-driven statistics fixes

- Read Reddit, X, Instagram and Quora through the user's own Chrome (reports
  15–17) and about 58 papers (report 18); summarized in docs/60 "Round 4".
- `trial_stats` bootstrap resamples cases only and adds `min_detectable`;
  `ai ablate` adds the `untested` decision for all-pass or all-fail runs and
  states the detectable loss; the contradiction judge requires agreement in
  both orders. v2 shows the detectable difference on every statistics card.
- Two X handles of accounts that are not public figures were redacted from
  report 16.

## 2026-11-22 — Ablate and retire, contradiction check, description cuts (slice 2)

- `sneck/ai_ablate.py` and `sneck ai ablate` (docs/60 G1): replays a
  library skill's eval cases with the whole skill and without one section or
  the whole skill. Removal is proposed when the interval's upper end is at most
  10 points; a section removal is staged as an ordinary reviewed edit (Recovery
  labels it "removal test"), a whole skill gets the slash-only, disable,
  archive ladder. A `coverage_warning` says when no check ever differed, since
  such cases may not test the removed text.
- `sneck/conflicts.py`, `sneck/ai_conflicts.py` and `sneck ai
  conflicts` (G2): heuristic candidate pairs between user and project
  CLAUDE.md/AGENTS.md/GEMINI.md and one scope's skills, with verbatim quotes and
  file line numbers; an optional AI judge sees only the two quoted lines.
  Skill-against-skill pairs were dropped after a run on a real 220-skill
  library produced 200 noisy pairs; with that rule it produced 5 plausible ones.
- Listing report (G3): `cut_chars` per Claude Code entry and per-skill
  `entries` for Codex; `doctor --hygiene` prints the five largest cuts and the
  v2 listing card lists them.
- v2 tool pages "Does it earn its place?" and "Contradiction check", checked in
  the browser against a fake local model. Fixed during that check: library
  skills had no body in the conflict scan (the index holds none).
- Command inventory is now 33 + 28 + 3 = 64.

## 2026-11-22 — AI features research loop

- Ran three rounds with twelve research agents across Reddit, X, YouTube,
  GitHub, Hacker News, forums, Bilibili, V2EX, Quora, Instagram, vendor docs,
  products and literature, using `opencli`, `agent-reach`, `agent-browser` and
  `gh` read-only. Instagram search returned nothing usable and Zhihu and
  Xiaohongshu were blocked.
- Fact-checked 30 weight-bearing claims: 23 confirmed, 7 partly right with
  corrections applied, none wrong.
- Consolidated proposals G1–G15 and a proposed slice 2 (ablate and retire,
  delivered-listing report, contradiction check) in
  @docs/60-ai-features-research-loop-2026-11-22.md, with sanitized raw reports
  in @docs/research/2026-11-22-ai-loop/README.md. Documentation only.

## 2026-11-22 — Honest AI test statistics and per-hunk accept (slice 1)

- Added `trial_stats.py`: paired lift over cases with a 95% bootstrap interval
  that resamples cases and trials, and a verdict of helps, hurts, inconclusive
  or ungraded. Fewer than three graded requests or four graded paired
  observations are always inconclusive, because repeats of one request say
  nothing about others. Simulation on known effects gave 95–98.5% interval coverage and
  a 0.7% false "helps/hurts" rate with no effect, which is conservative.
- AI evals and current-vs-proposed comparisons accept `trials` (1–5; v2 defaults
  to 3), shuffle call order, and report statistics, output-token regressions and
  assertions that never discriminate. Each eval repeat is its own iteration.
- AI edits list line hunks. Keeping a subset restages a fresh review with no
  model call and cancels the full proposal. Reviews and the snapshots they
  create carry AI provenance, shown in the snapshot list as "Before AI edit by
  MODEL: request · kept N of M changes".
- A hostile review found three defects, now fixed with regression tests: an
  uncapped diff (86 s on a repetitive 2,000-line body, now bounded), a hunk
  selection that could orphan or wrongly cancel a review, and a "helps" verdict
  from one request repeated five times.
- Verified in the browser against a local fake model: hunk selection, a
  12-call comparison with statistics, reviewed save, the Recovery label and
  repeated evals. Marked slice 1 shipped in
  @docs/59-ai-everywhere-research-2026-11-22.md.

## 2026-11-22 — Research AI across every feature

- Ran four sourced research passes (user demand, competitors, literature, AI UX
  patterns) and checked their reported gaps against the repository. Mapped all
  CLI and v2 surfaces to current and proposed AI support, and ranked 15 new
  proposals led by a library health and retire assistant, a model-upgrade
  recheck and repeated-trial statistics. Recorded the approval decisions they
  need. See @docs/59-ai-everywhere-research-2026-11-22.md. Documentation only.

## 2026-11-22 — Integrate AI authoring into the v2 skill lifecycle

- Added editable drafts with optional examples and confirmed trigger cases to
  New skill. Added selected-text and whole-body proposals to the exact-copy
  editor, with a current-tree check, explicit apply and Recovery snapshot.
- Integrated paired output comparisons, downloadable evidence, agent discovery
  and routing diagnosis, browser-local OpenCode trace reading, and a handoff
  from a failed request to the editor. Added shortlist preview and copy links
  to library search, plus cited explanations in Sync map and Inbox comparisons.
  See @docs/08-web-ui.md.
- Hostile review fixes: the edit preview plan now binds the selected offsets,
  so a repeated phrase cannot be swapped after preview. A failing second
  comparison model keeps the first model's paid results as a `partial` run with
  `alternate_error`, and results list every model used. A JSON `null` example
  counts as absent. Added plan-binding, second-model and CRLF round-trip tests.
  Verified: 2,494-test suite, docs, complexity, both smoke tests and the v2
  browser e2e suite (56 checks), rerun after the fixes with 2,500 tests.

## 2026-11-22 — Research AI authoring and the skill lifecycle

- Compared current AI workflows with user reports, vendor implementations and
  paired skills evaluations. Recommended in-context AI creation and exact-copy
  editing, followed by comparative tests and runtime diagnosis.
- Documented shipped capabilities, a ranked backlog, proposed acceptance tasks,
  and the limits of present simulation and native evidence. See
  @docs/58-ai-authoring-and-skill-lifecycle-research-2026-11-22.md.
- Passed the documentation consistency check and the focused AI verification
  runner, including 85 tests and the saved-evidence dry run.

## 2026-11-22 — Compare exact copies and review agent restores

- Applied the comparison research to Sync map and Inbox. Both show the
  actual copy paths and bounded Markdown changes, with aligned panes where
  they fit and a wrapped unified view on narrow screens. Inbox allows review
  of any affected target. Skills carries the typed name into Sync map and
  keeps the exact reader selection visible.
- Agent trash restores show the saved folder and restore coverage before the
  action. The dialog keeps the selected entry visible on failure. Agent trash
  read errors identify their scope and expose a retry. See @docs/08-web-ui.md.
- Exercised keyboard retry and cancellation, same-name restore selection,
  occupied destinations, and wrapped changes at 320 px and 390 px in Chrome.
  Checked comparison roles and change labels in the Linux accessibility tree.

## 2026-11-21 — Compare public Mobbin collections and narrow-screen diff views

- Opened public Mobbin collections and screen previews anonymously. Selected
  Intercom for keeping item identity and details together and Philips Hue for
  wording and actions after a failed read.
- Exercised Pierre Diffs, diff2html and Diffchecker in Chrome. Selected
  Pierre's single-column layout for narrow text comparison and documented
  its demo's inner scrolling and page overflow. Reviewed Kaleidoscope and
  Meld for file-level comparison and evidence coverage.
- Verified all three pages and five embedded captures in the editable
  Draw.io comparison board on 2026-11-22 without an account.

## 2026-11-21 — Repeat reference selection with live screens and source

- Replaced the initial reference shortlist with Zed Extensions, Obsidian
  Community, Playwright Trace Viewer and GitButler Operations History. The
  selection went through discovery, live walkthroughs or published product
  captures, and a comparison against alternatives.
- Reviewed pinned frontend source from GitHub and opened a synthetic
  comparison trace in the actual viewer. The trace showed different
  evidence in Before and After while retaining the selected action.

## 2026-11-21 — Study reference workflows for the next v2 design pass

- Compared live Raycast Store search, Astro's mobile page outline and a
  public GitHub Issues empty-result flow. Studied native and signed-in
  recovery, scope and triage flows through the vendors' guides.
- Measured current v2 positions at 390 × 844 CSS pixels in a synthetic
  workspace. Documented which patterns fit local skill workflows, which
  claims the references support, and what to test with participants.
- Assembled 13 source-linked reference cards and eight screenshots into a
  five-page editable Draw.io board. Checked every page in the Draw.io editor
  without signing in.

## 2026-11-21 — Make Tools, Quality and Recovery easier to navigate

- Tools now filters its grouped directory by name or task. Narrow tool pages
  show an All tools link above the page title. The desktop sidebar scrolls
  independently when needed.
- Quality and Recovery provide section shortcuts that scroll and move keyboard
  focus without rewriting the route. Recovery uses a two-column layout when
  space permits and labels the library backup and full archive separately.
- Consulted Awwwards' Viture Dashboard for hierarchy, Godly/Recent Design's
  Sidebar Sub-Menu by Pranav Patel for grouped navigation, and Inspo's Raycast
  and Astro Docs results for search and section navigation. The changes use
  existing v2 layout, type and color tokens.
- The native desktop accessibility tree showed focus on the Findings heading
  after activating its shortcut. Axe 4.10.2 reported zero violations across the
  three changed pages at 320px and 1440px in both themes.
- Verified with 2,489 unit tests (13 skipped), 53 v2 browser scenarios,
  40 classic browser scenarios, both smoke tests and the documentation,
  design-token and complexity checks.

## 2026-11-21 — Close the delegated review and add library archiving

- Added explicit, previewed `archive apply` and guarded `archive restore`
  for a selected manager-library folder. The receipt binds the original
  name and reviewed bytes. The operation preserves companions and disabled
  state and refuses changed copies, links, pins, and occupied destinations.
  Staleness-based selection still requires independent continuity evidence.
- Direct keyboard and Orca review and a visual pass across 26 route and
  viewport combinations supported the release decision. The current tool
  tab stays visible on narrow layouts. Toasts no longer cover modal actions.
- Each of five synthetic pilot rehearsals restored the original Codex
  document and supporting file. Same-name Recovery entries now identify
  their order and target. The release decision uses synthetic and screen
  reader diagnostics. Participant research retains its consent protocol.
- The local suite ran 2,489 tests with 13 skips and no failures. All 51 v2
  browser scenarios and both smoke tests passed. Both exact artifacts
  passed clean installation and the 1.0.2 upgrade and restore rehearsal.
  The installed wheel also passed the archive and restore round trip.

## 2026-11-21 — Rehearse the v2 screen-reader walkthrough

- The desktop and phone Inbox links now use the same accessible name and
  pluralize the current count. The page skip link is inert while a v2 dialog
  is open and works again on dismissal.
- Chromium's accessibility tree and keyboard input verified the walkthrough
  on the synthetic pilot. The evidence and fixture instructions are in
  @docs/32-continuation-verification-2026-11-06.md. Spoken sign-off remains open.
- All 51 v2 browser scenarios passed, including the tool routes at widths of
  320, 768 and 1280 pixels in both themes. Both smoke tests and clean installs
  of the rebuilt wheel and source distribution passed.
- The navigation regression also passed in Firefox 151. The local suite
  ran 2,481 tests with 13 skips and no failures. Hosted macOS and Windows
  repeated the exact-artifact install, upgrade, restore and downgrade checks
  on `9a43357`.
  [Follow-up hosted rehearsal](https://github.com/udayvarmora07/sneck/actions/runs/44904992122)

## 2026-11-21 — Preserve shared-root pin evidence in the archive preview

- When equivalent scope scans resolve to one physical root, the consolidated
  archive row includes pins from the represented scopes and shows which
  scopes supplied them. A regression verifies that a Codex pin appears on a
  coalesced Claude Code row and no longer appears there after the roots diverge.

## 2026-11-21 — Record hosted rehearsal and fidelity preflight

- GitHub-hosted macOS and Windows passed exact wheel and source distribution
  checks and clean installs at `06943c5`. Both upgraded an existing 1.0.2
  library to 1.1.0, restored the 1.0.2 full backup in a fresh library, and
  reopened the original library after reinstalling 1.0.2. The run was
  manually dispatched for verification.
  [Hosted rehearsal](https://github.com/udayvarmora07/sneck/actions/runs/44903486924)
- The OpenCode-scoped simulator preflight matched all four synthetic listing
  entries and estimated three passes over 12 prompts with zero provider
  calls. The separate native replay reproduced eight scripted skill calls
  and four scripted no-call cases. The attended same-model comparison
  remains open. See @docs/48-ai-http-study-2026-11-17.md.

## 2026-11-21 — Preserve package-data bytes on Windows checkouts

- The hosted macOS release rehearsal passed at `1e8bcd1`. Windows failed
  the exact-artifact check before running the upgrade because Git converted
  the Bash completion file to CRLF. An isolated checkout with
  `core.autocrlf=true` reproduced the failure against the hosted artifacts.
- Git now keeps LF for both shell completions, the packaged example
  documents and the license. The verifier still compares exact bytes.
  [First hosted rehearsal](https://github.com/udayvarmora07/sneck/actions/runs/44903097110)

## 2026-11-21 — Fix Windows backup and uninstall failures

- Backup capture compares the creation timestamp reported by both path and
  handle stats on Windows Python 3.12 and later. This prevents false source
  conflicts on Python 3.14 while retaining the file identity, size and
  modification-time checks.
- Legacy PowerShell uninstall closes the distribution metadata reader before
  removing the verified environment. A handle probe reproduced the leak and
  checked the fix.
- The local suite ran 2,480 tests with seven skips and no failures. Both
  smoke tests, clean package installs and the upgrade rehearsal passed.

## 2026-11-21 — Restore the hosted Hurl check

- GitHub moved `ubuntu-latest` to Ubuntu 26.04. The Hurl 8.1.0 binary
  requires `libxml2.so.2`, so the HTTP job now uses Ubuntu 24.04 and
  installs its `libxml2` package. A version check tests binary startup
  before the fixture server starts.
- Hurl 8.1.0 started locally on Ubuntu 24.04 and all 16 requests passed.
  The CI and QA contract suite passed all 37 tests.

## 2026-11-21 — Fail backups with unreadable supporting folders

- Slim and full backups now report a supporting folder read failure during
  capture or verification. Previously both scans could omit the same
  unreadable directory and publish an incomplete archive. A failed scan
  preserves the existing archive and removes the staged file.
- With a real unreadable folder, the installed CLI exited with an error
  and kept the previous archive. The Web API returned HTTP 400 without a
  download. Python 3.12 ran 2,479 tests with seven skips and no failures.
  Archive contracts passed on Python 3.11–3.14. Both smoke tests, all 16
  Hurl requests, both artifact installs, and the 1.0.2 upgrade and downgrade
  rehearsal passed.

## 2026-11-21 — Verify backup checksums before restoring

- A full restore now checks recorded skill checksums before changing any
  skill, trash entry, template, or catalog file. A missing checksum remains
  valid for older backups. Ordinary imports still report per-skill skips.
- The installed CLI and REST API refused an archive with a mismatched
  checksum and preserved the existing data. The verified public 1.0.2
  backup still restored into the candidate. Both release artifacts and both
  smoke tests passed. Python 3.12 ran 2,478 tests with seven skips and no
  failures, and the archive contracts passed on Python 3.11–3.14.

## 2026-11-21 — Explain and retry backup conflicts in Recovery

- An export that sees a concurrent source change returns a `409` response
  with `backup_source_changed`. Recovery shows progress while preparing a
  download and a persistent retry message if the library changes. Both views
  block duplicate export actions while a download request is in progress.
- The REST regression verified that a real source change returns no
  attachment. Chrome passed all 50 v2 scenarios and 40 classic scenarios
  with 352 classic assertions, including the conflict and retry in both
  views. Python 3.12 ran 2,477 tests with seven skips and no failures. Both
  smoke tests and all 16 HTTP requests passed. The rebuilt wheel and sdist
  installed cleanly and the published-version upgrade rehearsal passed.

## 2026-11-21 — Check backup sources before publishing

- Export checks the membership of the selected roots and the paths and file
  revisions it captured. A detected change returns a retry message and leaves
  any previous archive untouched. Root membership checks also catch moves
  when directory timestamps are unchanged.
- Regression tests cover trashing and restoring a skill during export,
  changing and adding a supporting file, and downloading an empty library
  without creating its data directory.
- The installed candidate wheel preserved 10,000 supporting files through
  a full export and import. For that Linux fixture the median export time
  was 1.71 seconds, up from 1.51 seconds in the previous build over three
  runs each. Both release artifacts installed cleanly and the upgrade
  rehearsal passed. The full Python 3.12 suite ran 2,475 tests with seven
  skips and no failures. Both smoke tests and all 16 HTTP requests passed.

## 2026-11-21 — Protect managed state from backup destinations

- Backup and export preserve managed data such as pins, usage consent and
  undo receipts. Explicit archive paths under `backups/` and root-level
  `.tar.gz` names still work. A backup folder linked to another managed
  state directory is refused.
- Export writes to the checked physical parent. If the requested parent
  link is redirected during the scan, it returns the actual archive path.
- The installed candidate CLI preserved active pin and consent files when
  they were selected as output paths. Its default full export still worked.
  Both release artifacts passed clean installs and the published-version
  upgrade and restore rehearsal passed. The full Python 3.12 suite ran
  2,471 tests with seven skips and no failures. Both smoke tests and all 16
  HTTP requests passed.

## 2026-11-21 — Make the published-package quickstart safer

- The README starts with a read-only inventory. Bash and PowerShell examples
  create, trash, and recover a sample skill in a temporary manager library,
  leaving existing agent roots out of the write path.
- Repository documents and images use absolute URLs so the packaged README
  resolves them from PyPI. The documentation gate checks these URLs against
  the repository as well as checking internal headings.
- The Bash and PowerShell samples passed on Linux with the published 1.0.2
  wheel and the 1.1.0 candidate. Both candidate artifacts passed clean
  installs and contain the exact updated README. PyPA's renderer found no
  unresolved same-page links. Python 3.12 ran 2,467 tests with seven skips
  and no failures.

## 2026-11-21 — Preserve unrelated environments during PowerShell installation

- Added an ownership marker and a per-prefix lock to the PowerShell
  installer. It leaves unrelated environments and linked prefixes intact,
  and uses literal paths when removing an owned environment.
- Older installations in the default Windows path are recognized by the
  existing launcher and package metadata. An unmarked custom prefix lacks
  that ownership evidence and is preserved. The hosted workflow now runs
  the ownership tests with Windows PowerShell 5.1.
- PowerShell 7.4.20 on Linux passed the offline 1.0.2 to 1.1.0 upgrade and
  uninstall in a directory with spaces and brackets. A separate process was
  refused while the prefix lock was held. All 31 installer tests passed,
  and the Python 3.12 suite ran 2,466 tests with seven skips and no failures.
  Native Windows verification remains pending.

## 2026-11-21 — Preserve unrelated environments during POSIX installation

- The shell installer checks for a launcher collision before installing. It
  keeps existing foreign links and publishes a new launcher without replacing
  an occupied path. An ownership marker and per-prefix lock protect creation,
  retry and removal of the installer's virtual environment.
- Older installs still upgrade or uninstall when their launcher identifies
  the environment. The shell installer refuses unrelated virtual environments
  and leaves their files intact.
- The local 1.1.0 wheel passed offline install, legacy adoption, and uninstall
  with spaces in both paths. The rehearsal preserved an unrelated environment
  and a dangling foreign launcher. The Linux Python 3.12 suite ran 2,460 tests
  with eight skips and no failures. Installer tests passed on Python 3.11–3.14.

## 2026-11-21 — Preserve archive inventory across scope aliases

- The archive dry run uses the scope's discovery rules when a flat, grouped,
  or recursive scope shares a physical root. Project aliases participate.
  Equivalent stable scans share their inventory. Reader hints cover selected
  scopes observed at the same root.
- Candidate rows identify the relative skill folder, so grouped copies with
  the same name are distinguishable. An omitted unaddressable skill marks the
  inventory partial. Archive eligibility remains gated on continuous evidence.
- Both release verifiers now start virtual-environment creation through the
  resolved Python interpreter. The package check previously failed with a
  symlinked launcher even though the artifact itself was valid.
- The installed 1.1.0 wheel reported 10,000 distinct grouped folders through
  a project alias and flagged truncation at 10,001. Both packaged artifacts
  passed a clean install through a symlinked interpreter, and the upgrade,
  full restore and previous-version reinstall passed on Linux Python
  3.11–3.14. Python 3.12 ran 2,453 tests with eight skips and no failures.
  Both smoke tests and the 16 HTTP regression requests passed.

## 2026-11-21 — Wire HTTP regression contracts into CI

- Added a GitHub CI job that verifies Hurl 8.1.0 by SHA-256 before running
  the synthetic HTTP contracts. Failed runs with a JUnit report retain it as
  `http-contract-failures`.
- Added the Recovery contract for a skill named `purge`, checking that
  restoring it preserves unrelated trash. All four contracts and 16 requests
  passed locally. A deliberate wrong expectation confirmed the JUnit summary
  identifies the Recovery assertion and prints its actual and expected values.
- Verified the hash-pinned Keploy v3.7.13 Linux binary against a synthetic
  saved run in an isolated network namespace. The summary accepts its known
  cgroup startup warning in `--keploy` mode and names the failing
  `restore-skill` case with HTTP 200 expected and 404 observed.
- Verified the local workflow step against the upstream Hurl archive, a failing
  contract, and a corrupted archive. The Python 3.12 suite ran 2,448 tests with
  eight skips and no failures. The QA and workflow contract tests passed on
  Python 3.11–3.14. The new job still needs its first hosted run.

## 2026-11-21 — Rehearse upgrades before publication

- Added a reproducible upgrade check against the hash-pinned public 1.0.2
  wheel. It checks CLI state and exact document and supporting-file bytes for
  active, disabled and trashed skills, along with a saved template. It verifies
  a full restore in a fresh candidate library and reopening the original
  library after reinstalling 1.0.2.
- The release verification job now installs the same built wheel and source
  distribution and runs the upgrade check on Linux, macOS and Windows.
  A manual run stops after verification. Matching version tags still control
  attestation and the publication jobs.
- The exact candidate wheel passed the upgrade, restore and previous-version
  reinstall on Linux with Python 3.11–3.14. The Linux installer also passed
  with Python 3.11 on a symlinked path, including removal of the launcher.
  The final Python 3.12 suite ran 2,445 tests with eight skips and no
  failures. Hosted macOS and Windows CI passed at baseline `80f1dd8`.
  The follow-up hosted rehearsal is recorded above.
  [Baseline CI run](https://github.com/udayvarmora07/sneck/actions/runs/44743791588)

## 2026-11-21 — Add developer HTTP regression reports

- Added an optional Hurl runner with synthetic Library, project discovery,
  and toggle contracts. Hurl 8.1.0 passed all three contracts and ten
  requests. The JUnit summary lists failed cases and their assertions,
  with a nonzero exit status for failures or invalid reports.
- Reviewed Snyk Agent Scan and Keploy's published source and data handling.
  The QA runner uses local synthetic requests and accepts JUnit reports
  exported from Keploy. The Linux release asset and official OCI layer timed
  out in this first check. The follow-up above records the native Linux export.
  [Developer QA guide](../tools/qa/README.md)

## 2026-11-21 — Observe standalone Gemini skill documents

- Doctor can report a Gemini or shared root's direct `SKILL.md` using its
  frontmatter name and exact file path. The observation is read-only.
  Managed-root reports omit standalone documents outside their allowlist.
- Archive preview marks manager inventory partial when it sees a standalone
  Gemini document. A recursive scope scan excludes the scope directory
  itself from its per-skill folder rows.
  [Gemini skill loader](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/skills/skillLoader.ts)
- Linux Python 3.11–3.14 each ran 2,439 tests without failures, with seven
  or eight skips. Both smoke tests and both package clean installs passed.

## 2026-11-21 — Verify the published-version upgrade path

- Installed the hash-verified public 1.0.2 wheel into an isolated environment,
  created active, disabled and trashed sample skills, then upgraded to the
  1.1.0 candidate. All three documents retained their exact bytes. A full
  backup created by 1.0.2 restored the same files into a fresh candidate
  library.
- Updated the README's supported-scope, diagnostic and recovery claims to
  reflect the shipped product boundaries.

## 2026-11-21 — Discover Gemini and Command Code project skills

- Workspaces previously recognized project-local Gemini and Command Code
  roots that were missing from the scoped CLI, REST inventory and archive
  preview. They now share the same project-root conventions. Shell
  completions include `project-gemini` and `project-commandcode`.
- Command Code finds skills in grouping folders in both its project and user
  scopes. Inventory and Doctor stop walking when they reach a skill folder,
  including a disabled one, so supporting files stay part of that skill.
  Gemini inventory uses immediate child folders.
  [Command Code docs](https://commandcode.ai/docs/skills)
  [Gemini loader](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/skills/skillLoader.ts)
- The installed CLI listed and opened both project skills. The REST test
  matched Workspaces roots and scope counts to the corresponding skill
  lists. Linux Python 3.11–3.14 ran 2,434 tests per interpreter with zero
  failures and seven or eight skips. Both smoke tests and both clean installs
  passed. Headless Chrome passed 49 v2 checks and 39 classic scenarios
  with 349 classic assertions.

## 2026-11-20 — Validate cached usage evidence

- Reproduced malformed scan summaries breaking consumers and cached summary
  fields claiming complete coverage. Cached reports now return documented
  observations only. A damaged summary is marked `cache-invalid` for its
  agent, and valid counts and other agents' summaries remain available.
- Saved count buckets require canonical UTC days and supported nonnegative
  counts. Legacy integer counts still load. A successful refresh can rebuild
  a damaged aggregate cache from the consented transcripts.
- On 2026-11-21, Linux Python 3.11–3.14 each ran 2,431 tests with zero
  failures and seven or eight skips. Both smoke tests, clean installs,
  offline AI verification, and an installed CLI check for usage reporting
  and archive preview passed.

## 2026-11-20 — Honor project lockfile write protection

- Vercel checks an existing lockfile's write permissions before replacing it.
  Sneck now checks write access before staging an apply and before
  publishing an apply or undo. Preview remains available for readable files.
  [Vercel lock source](https://github.com/vercel-labs/skills/blob/main/src/local-lock.ts)
- Two regressions reproduced apply replacing a read-only file and undo
  overwriting a file after write access changed. Both now refuse the mutation
  and preserve the file. Undo also preserves the receipt for a later retry.
- Linux Python 3.11–3.14 each ran 2,428 tests with no failures and seven
  or eight skips. Both smoke tests, package clean installs, and an installed
  CLI check for refused apply and successful apply and undo passed.

## 2026-11-20 — Recover interrupted native settings and project lock writes

- Both writers used to replace their target before a final receipt write
  could fail. New receipts retain the original bytes and identify the staged
  file before replacement. Undo checks that file's identity, content hash
  and permissions. Neither vendor file format changed.
- Interruption tests complete each rename, raise before apply returns and
  restore the previous file through undo. A separate byte-identical native
  replacement and a matching lock written after a failed publish are refused.
- The project-lock writer reads the staged revision after closing all write
  handles so Windows can report the final write timestamp.
  [Microsoft file times documentation](https://learn.microsoft.com/en-us/windows/win32/sysinfo/file-times)
- Linux Python 3.11–3.14 each ran 2,426 tests successfully, including seven
  or eight skips per version. Both smoke tests and the clean-install wheel
  and sdist interruption checks passed. Receipts from the previous checkpoint
  restored the exact original files. A forced exit left the project lock's
  companion lock in place. Undo recovered once the test cleared that lock.

## 2026-11-20 — Keep pin undo available after an interrupted write

- Reproduced a pin being saved when finalizing its receipt failed. Undo used
  to refuse the pending receipt. The file now carries the exact plan ID and
  the pre-write receipt can be used once the new file is in place.
- Undo checks the current file, the matched plan and the retained preimage.
  An older interrupted unpin cannot undo a later unpin of the same skill.
  Earlier confirmed receipts still match by their saved hash. If updating a
  consumed receipt fails after restoring the pin, undo reports the successful
  restore and emits a diagnostic for the receipt.
- Both clean-installed packages restored the exact original pin file from a
  separate CLI process after interrupted unpin. Linux Python 3.11–3.14 each
  ran 2,423 tests with no failures, and both smokes passed.

## 2026-11-20 — Restore full archive metadata before replacing skills

- A full import used to replace active skills before a metadata write could
  fail and return an error without a skill result. The rollback group for
  trash, templates and catalog now completes first. A later per-skill
  replacement still produces an individual success or skip result.
- Fixtures deny a template copy and trash index update. The original skill,
  binary companion and history survive, and new skills are left uninstalled.
  A retry restores the archive. An active and trashed copy of the same name
  remain distinct and the active copy owns the index row.
- Duplicate trash or template labels now fail preflight before installation.
- Both failures reproduced on the previous checkpoint. Linux Python
  3.11–3.14 each ran 2,419 tests without a failure. Store and web smokes
  passed. Both unpublished 1.1.0 packages passed all four targeted
  full-restore checks after clean installation.

## 2026-11-20 — Keep failed imports from replacing skills

- Forced full imports check existing trash, template and catalog destinations
  before any active-skill installation. The metadata restore rechecks those
  destinations under its mutation locks before replacing them.
- Import writes the skill row and its history in the same SQLite transaction
  while the original files are still available for rollback. A regression
  test denies history inserts through SQLite and verifies that the original
  disabled document, binary companion, index row and history survive. The
  same archive imports successfully once writes are allowed.
- Both Recovery interfaces display the import result beside the controls.
  In Chrome, one real synthetic full import installed a skill, restored a
  trash entry, template and catalog, and reported why another skill was
  skipped. An invalid archive left an alert visible in v2.
- Linux Python 3.11–3.14 each ran 2,417 tests without a failure. Store and
  web smokes passed, as did 49 v2 and 39 classic Chrome checks. Both
  unpublished 1.1.0 packages passed five archive regressions after a clean
  install. The package, complexity, documentation, workflow and lint checks
  also passed.

## 2026-11-20 — Verify primary documents and protect backup destinations

- Reproduced an export that listed a skill whose document vanished after
  inventory. Export now validates the primary document bytes written for each
  active skill with the importer's rules. Missing or conflicting documents and
  empty listed trash entries fail before publication.
- Reproduced an explicit export into a live skill document. Destination
  validation now protects the library, recovery folders, catalog and SQLite
  files. A check of the resolved parent also covers writes through a directory
  alias while allowing ordinary backup destinations.
- Manifest and catalog JSON recursion errors use the existing import
  preflight diagnostics. Tests inject the decoder error and verify that no
  skill is installed.
- Linux Python 3.11–3.14 each ran 2,414 tests without a failure. Both smokes
  and the clean-installed wheel and source archive passed. The CLI refused
  a backup destination on a live skill, and the web route returned HTTP 400
  for an invalid document without sending an archive.

## 2026-11-20 — Preserve concurrent backups and validate archive paths

- Reproduced two same-second default backups returning the same path. The
  backup directory lock now covers name selection and publication after TAR
  verification. Existing names include dangling links, which reserve their
  own path without being followed.
- Six simultaneous processes with the same default timestamp published six
  different TAR files. All six passed archive validation.
- TAR and ZIP preflight reject a file that conflicts with an explicit or
  implicit directory before extracting members. On Windows the same checks
  reject reserved components, duplicate file names with different casing,
  and directory case aliases.
  [Windows filename rules](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)
- Linux Python 3.11–3.14 each ran 2,408 tests without a failure. The Windows
  path rules were exercised in the Linux suite. Both smokes, the shared
  temporary-root test, documentation, complexity, workflow and lint checks
  passed. The current tree also restored the 10,000-file and 120-template
  fixture under the 64-descriptor limit.
- The clean-installed wheel and source distribution passed full backup recovery
  and restored the 1.0.2 archive. The unpublished artifacts and logs are in
  `backup-address-verification` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.

## 2026-11-20 — Make exported backups restorable at larger file counts

- Reproduced a successful TAR export that its own importer rejected at 200
  members. TAR now permits 12,000 members and 12,000 directories under fixed
  byte, nesting and compression limits. ZIP retains its 200-member limit.
  Export applies the importer's resource checks before publishing the archive.
- Export hashes the paths and bytes it saves, records hardlinked file contents
  as regular files, and omits install-local evidence. Clean installs of both
  candidate packages restored an archive from the published 1.0.2 CLI whose
  legacy manifest included a source-lock file. The restored skill and binary
  reference matched the original and the source-lock file was removed.
- A Linux tmpfs fixture exported 10,000 references and 120 templates in
  2.672 seconds. Import took 5.396 seconds under a soft limit of 64 open
  descriptors. Reference hashes and template bytes matched and Store doctor
  passed. A shared template-directory lock replaces the per-file import locks.
- The unpublished packages and round-trip logs are in
  `archive-portability-verification` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.
- Linux Python 3.11–3.14 each ran 2,403 tests with no failures. The shared
  temporary-root test, both smokes, Ruff, Bandit on the touched runtime modules,
  documentation, complexity and workflow checks also passed.

## 2026-11-20 — Preserve original files across failed archive imports

- Reproduced two failures with disposable libraries. Full import left a
  template absent after a replacement rename failed. Ordinary import erased
  the displaced skill and its supporting file when both replacement and
  rollback were denied.
- Both paths stage beside the destination and record the swap before the
  first rename. A blocked rollback keeps the private backup and reports its
  location. Index resync and later import attempts preserve that directory.
- Full-backup trash, templates and catalog metadata roll back together on
  publication failure or an index reconciliation error. Catalog restore
  requires the declared metadata file and preserves companion files beside
  it. The per-skill import locks the destination and shares the index lock.
- Restored across separate staging and destination mounts. In five pairs of
  simultaneous CLI imports, exactly one installed the skill and exactly one
  restored the catalog. Both fresh package installs recovered the active
  skill, binary supporting file, template, catalog and trash from a full
  backup. The unpublished packages and logs are in
  `archive-import-verification` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.
- Linux Python 3.11–3.14 each ran 2,396 tests without a failure. The shared
  temporary-root trust test passed separately on all four versions. Store
  and web smokes, documentation, complexity and workflow checks passed.

## 2026-11-20 — Verify release recovery and public artifact identity

- Reproduced a failed source-package install on a fresh Python 3.12 venv.
  The installer now provisions the hash-locked build toolchain and installs
  the local source archive with dependency and index lookup disabled. A local
  wheelhouse also allows the toolchain bootstrap to run without an index.
  [Python 3.12 venv dependency changes](https://docs.python.org/3.12/library/venv.html)
- The CI and release jobs run the packaged recovery probe against both exact
  artifacts. Both verified CLI creation, trash and byte-for-byte restore of
  the document and supporting file. The release gate also runs the existing
  offline AI probe on the exact wheel.
- After PyPI publication, a read-only job compares the listed hashes and
  downloads of both distributions. GitHub Release creation depends on that
  check. The write-capable job uploads the two tested artifacts. The new
  verifier passed against the independently downloaded GitHub assets for
  the existing 1.0.2 release. [PyPI release API](https://docs.pypi.org/api/json/#get-a-release)
- The unpublished 1.1.0 wheel and source distribution, with checksums, are
  in `release-recovery-verification` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.
- The full suite ran 2,388 tests per interpreter on Linux Python 3.11–3.14
  with no failures. The shared temporary-directory trust test also passed
  separately on all four versions. The workflow syntax check passed locally.

## 2026-11-20 — Make archive preview evidence explicit

- Archive previews now retain scope-scan diagnostics and distinguish
  scanned, missing, partial, shared and unscanned roots. Real CLI fixtures
  covered an empty directory, a file in place of a scope root, aliases
  to one physical directory and a later scope omitted by the row limit.
- Project-scope reader hints now use the documented project-relative roots
  in the consumer catalog. A row with a cached name match identifies that
  evidence separately from a recent primary document modification. Exact
  copy attribution and continuous usage and edit/install coverage remain
  unverified.
- Both unpublished 1.1.0 packages reproduced the JSON and text results in
  clean installs. Previewing the synthetic library preserved skill files,
  the transcript and the usage cache, and created no index. Store and web
  smokes, the offline AI probe and static checks passed. The packages and
  hashes are in `archive-preview-evidence` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.
- The Linux suite ran 2,381 tests per interpreter on Python 3.11 through
  3.14 with zero failures and seven or eight skips. The shared sticky
  temporary-directory check passed separately on `/tmp` for all four.

## 2026-11-20 — Resume transcript discovery across projects

- Directory discovery now yields transcripts as it finds them and keeps
  earlier events when later discovery reaches the deadline. A separate
  metadata limit bounds directory walks. When the file budget is reached,
  the next refresh can resume by numeric position without saving project
  or transcript names. Resumed coverage remains partial.
- A synthetic collection of 10,001 transcripts across 101 project folders
  counted 10,000 events on the first refresh and one on the second. A third
  refresh preserved the count. Regressions cover cursor wrap after a library
  shrinks and bounded per-agent file marks.
- Multi-agent refreshes rotate their starting agent after reaching the
  shared byte or time limit. Regressions cover an active Claude Code source
  and a waiting Command Code event, and confirm that deferral keeps the
  waiting source's saved position. Report order follows the caller's selection.
- A fresh wheel and source distribution passed installed CLI pagination and
  cross-agent rotation checks, plus the earlier long-file, OpenCode and
  repeated-agent checks. Store and web smokes, the offline AI probe and the
  documentation, complexity, Ruff and Bandit checks passed. The unpublished
  candidate and checksums are in `fair-transcript-refresh` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.
- The first verification attempt encountered a full filesystem. After
  cleaning generated fixtures and install environments, the Linux suite ran
  2,377 tests per interpreter on Python 3.11 through 3.14 in a private
  temporary directory, with zero failures and seven or eight skips. The
  shared-sticky-directory check skipped there and passed separately on
  `/tmp` on all four interpreters.

## 2026-11-20 — Forward progress within usage scan budgets

- JSONL refreshes count complete records within the available byte and time
  budgets. Each refresh resumes at the saved position. Reaching a deadline
  preserves events already counted. A single 35,651,966-byte synthetic
  session was read in two default-budget refreshes. A separate 10,000-record
  fixture reached all counts in five refreshes at a 450,000-byte scan budget.
  Repeated refreshes left counts stable.
- Long JSONL sessions can exceed one refresh's per-file budget. An oversized
  record stays in discard mode until its newline, even across refreshes.
  Synthetic regressions cover a valid-looking JSON suffix that must be
  skipped and a valid event on the next line that must be counted. Repeating
  an agent selection now spends the same budget as selecting it once.
- OpenCode reports prioritize the current table and newest inserted rows
  within each table. Timed-out reads retain events extracted before the
  deadline after verifying the database snapshot was stable. Tests also
  interrupted a live SQLite query and checked its retained evidence.
- Both unpublished 1.1.0 packages passed package-data and clean-install
  checks, including the long JSONL session and a read-only, byte-limited
  OpenCode scan and repeated `--agent` flags. The wheel passed offline AI
  verification. The packages and checksums are in `usage-scan-budgets` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.
- The Linux suite ran 2,370 tests on each of Python 3.11, 3.12, 3.13 and
  3.14 with zero failures. Python 3.11 through 3.13 had seven skips each
  and Python 3.14 had six. Store and web smokes, documentation, complexity,
  Ruff, Bandit and design token checks passed.

## 2026-11-20 — HTTP response cleanup and documentation links

- The AI provider and registry clients close HTTP error responses as soon
  as the status, headers and required body details have been read. Three
  cases reproduced the leaked response, then passed with the fix. The AI
  transport and registry suite ran 50 tests on Python 3.14 without resource
  warnings. Both exact release artifacts passed clean-install checks for
  error response closure, along with the earlier usage and archive cases.
  [Python HTTPError response contract](https://docs.python.org/3.14/library/urllib.error.html#urllib.error.HTTPError)
- The documentation gate now resolves Markdown anchors in directly linked
  repository files when Git discovery fails. A real link from the study docs
  to the OpenCode probe instructions exposed the error. Regression tests
  verify valid and missing anchors and keep linked reads inside the repository.
- The final Python 3.12 run completed 2,362 tests with seven skips and zero
  failures. The 23 focused checks also passed on Python 3.11, 3.13 and 3.14.
  The documentation gate passed with Git and with an empty executable search
  path. Ruff, complexity, offline AI evidence and release contract checks passed.
- Chromium and Firefox each passed 49 v2 scenarios and 39 classic scenarios,
  covering 349 assertions per classic run. The unpublished packages, their
  hashes and the browser reports are in `http-response-cleanup` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.
- Two builds with the pinned toolchain produced identical member contents
  in both distributions. The wheel metadata timestamps and the sdist gzip
  timestamps differed, changing both archive hashes. The lock now documents
  the release workflow's build-once artifact identity guarantee.

## 2026-11-20 — Resume bounded transcript refreshes

- A JSONL refresh now resumes from the saved offset when the prior scan
  stopped at an unfinished append. Comparing the previously read prefix
  also lets a short transcript grow without restarting from byte zero.
  Successfully resuming after a skipped oversized or malformed record
  keeps the source marked partial.
- Two regressions reproduced the missing events when only the appended
  record fit the remaining budget. Both now pass. The focused usage and
  lifecycle suite passed 45 tests on each supported Python version, 3.11
  through 3.14. The full suite ran 2,358 tests on each version with zero
  failures. Python 3.11 through 3.13 had seven skips each and Python 3.14
  had six. The Store and web smokes and the documentation, complexity, Ruff
  and design gates passed.
- Rebuilt the unpublished 1.1.0 wheel and sdist and verified both in clean
  environments. Each found OpenCode's selected database and its activation,
  showed the archive evidence gaps, and resumed a capped JSONL refresh.
  The wheel passed the offline AI verification. Packages and checksums are
  in `archive-and-usage-refresh` under
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.

## 2026-11-20 — OpenCode consent and archive evidence

- Usage consent follows an absolute `XDG_DATA_HOME` and a configured
  `OPENCODE_DB`. Changed roots require new consent. A cached report suppresses
  evidence if the cache belongs to a different root. An authorized refresh
  rebuilds that agent's aggregates from the consented root.
- The read-only OpenCode reader now counts durable explicit skill activations
  alongside completed skill-tool calls. In an isolated OpenCode 2.3.2 run,
  an explicit activation with `resume: false` appeared exactly once in each
  of two refreshes. The SQLite database hash stayed identical across refreshes.
  [OpenCode database selection](https://github.com/anomalyco/opencode/blob/v2.3.2/packages/cli/src/database-path.ts)
- Archive previews show documented scope consumers and each reader's coverage
  status. Modification evidence is compared in UTC even if a timestamp
  carries a local offset. Consumer mapping is partial and continuous usage
  and edit/install evidence remain unverified, so archive moves stay gated.
- The full Python 3.12 suite ran 2,356 tests with seven skips and zero failures.
  The 43 focused usage and lifecycle tests also passed on Python 3.11, 3.13
  and 3.14. Store and web smokes, documentation, static, complexity and offline
  AI evidence gates passed. The rebuilt unpublished 1.1.0 wheel and sdist
  passed package-data checks and clean-install consent, usage and archive
  preview checks. Packages and checksums are in `archive-evidence-refresh`
  under `<artifacts>/2026-11-20-release-candidate-1.1.0/`.

## 2026-11-20 — Native replay and moderated pilot fixture

- Replayed all 12 saved prompts through OpenCode 2.3.2 in a loopback-only
  namespace, with a fresh home and project for each case. The four skill names
  and descriptions matched the saved simulation listing. Across 32 scripted
  provider requests, eight cases completed a skill call and carried its body
  into the follow-up request. Four cases stopped without a skill call. Two
  replay reports were byte-identical. The saved report is
  `<artifacts>/2026-11-20-fidelity-replay/opencode-offline-replay.json`.
  The stub scripted the outcomes. An attended provider run is still needed
  for any same-model agreement rate.
- The v2 test launcher can keep a seeded fixture open for a moderated pilot.
  Fixture processes use private agent roots and a server environment without
  inherited provider credentials or proxy settings. The browser rehearsal
  synced the synthetic Codex copy, confirmed that Recovery refuses to
  overwrite an occupied folder, and restored the original text and companion
  file after the synced copy was moved aside. Ctrl-C stopped the server.
- Fixed an obscured Inbox Sync button found during the rehearsal. Document
  scroll padding now keeps controls clear of the sticky header and phone
  navigation. The regression reproduced the desktop failure at `80f1dd8`
  and passed on the working tree in Chromium and Firefox, at 1280 × 577 and
  390 × 577. [W3C focus visibility guidance](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html)
- Closed [issue #14](https://github.com/udayvarmora07/sneck/issues/14)
  after confirming both Host-header cases were covered on `main`.
- Rebuilt the unpublished 1.1.0 candidate with the scroll fix. Both exact
  artifacts passed the package-data gate, clean installs and installed CSS
  checks. The wheel passed the offline provider smoke. The refreshed
  checksums and packages are in the `pilot-and-focus-refresh` subfolder of
  `<artifacts>/2026-11-20-release-candidate-1.1.0/`.

The final local suite ran 2,352 tests on Python 3.12 with seven skips and
zero failures. Chromium and Firefox passed 49 v2 scenarios each. Headed
Chrome passed actual 200% and 400% zoom. The web smoke, AI evidence,
documentation, design token, complexity and static checks passed.

## 2026-11-20 — Usage, Sync and release-candidate review

- Verified the original Windows and browser fixes on
  [CI for `80f1dd8`](https://github.com/udayvarmora07/sneck/actions/runs/44743791588).
  All 16 jobs passed. The F-1 and F-2 Host behavior reported in issue #14
  is covered by the current web-client contracts.
- Checked OpenCode 2.3.2 through the isolated fake provider and the database
  it wrote. Both usage refreshes counted the one completed synthetic skill
  call and left the database hash unchanged. The reader supports legacy
  rows and checkpointed assistant messages, retains partial coverage for
  capped scans, and ignores timestamps outside the report's UTC window.
  The archive move remains gated on continuous evidence for all consumers.
- The v2 reader guards repeated Sync clicks. Recovery identifies previous
  copies saved by Sync, and the affected surfaces explain when to use the
  full folder in Recovery instead of text Undo.
- Set the local candidate version to 1.1.0 and retained the current PyPI
  distribution. Both publication jobs pin the reviewed v1.14.3 commit of
  the PyPI publish action. A matching version tag triggers the workflow,
  with TestPyPI preceding PyPI. [Upstream release](https://github.com/pypa/gh-action-pypi-publish/releases/tag/v1.14.3)
- Retained the tracked `.specs/` evidence and Git history. Recorded the
  product and market decisions in docs/27 and docs/45. No buyer demand or
  participant evidence was added.
- Approved the nine-image `d2257c8` pilot package for dated product
  illustrations. Verified each PNG's hash, size and metadata, and inspected
  the captures, including the disposable path in the Inbox. The ZIP's
  SHA-256 is `551858fffabbd8246f4137182ed32e6e8c60b6614a57bf61f1ffa149f875c8a2`.
  The captions name the older checkpoint. Participant and human accessibility
  checks remain open.

Local verification ran 2,348 cases on Python 3.12 (7 skips, zero failures)
and 123 focused cases each on Linux Python 3.11, 3.13 and 3.14. Both smokes,
Ruff, Bandit, syntax, complexity, docs, design tokens and offline AI
evidence checks passed. The Chrome and Firefox v2 suites passed 48
scenarios each. Classic passed 349 assertions in each engine. Headed
Chrome passed actual 200% and 400% zoom on the six main routes. A synthetic
10,000-activation fixture kept one count per activation across concurrent
refreshes. The new usage and repeated Sync regressions failed against
`80f1dd8` and passed with these changes.

The hash-locked 1.1.0 wheel and source distribution passed the exact
package-data gate, clean installs, and installed CLI creation, reading, and
lifecycle report checks. The wheel passed the offline provider test. The
checksummed artifacts are in
`<artifacts>/2026-11-20-release-candidate-1.1.0/`.

## 2026-11-20 — Windows CI follow-up and offline fidelity probe

- GitHub CI reproduced the same four failing tests on Windows 3.11 and
  3.14. A new lockfile receipt now records the platform's writable mode, and
  Undo accepts older receipts for newly created Windows locks while still
  checking the written bytes and the Windows read-only flag. Bounded
  descriptor reads use binary mode, which preserves the exact bytes in
  portable hashes and incremental transcript offsets. Codex command parsing
  preserves Windows path separators and quoted paths. The next manual
  refresh on Windows rereads old text watermarks and retains known event
  IDs for deduplication.
- The Chrome smoke harness retries only temporary profile cleanup failures
  with `ENOTEMPTY` or `EEXIST`. A persistent error still fails the harness.
  GitHub logged successful page probes before an `ENOTEMPTY` cleanup failure.
  [CI with the cleanup failure](https://github.com/udayvarmora07/sneck/actions/runs/44738831473)
  [Latest CI at the start of this work](https://github.com/udayvarmora07/sneck/actions/runs/44741155867)
- Added a repeatable, development-only OpenCode 2.3.2 probe. The Linux
  loopback-only run saw three fake-provider requests, two containing the
  synthetic listing, one completed skill event, and one follow-up request
  carrying the skill's synthetic body. The stub selected the tool.
  @docs/48-ai-http-study-2026-11-17.md records the run.

Linux ran 2,342 unit cases on each of Python 3.11–3.14 with 7/7/7/6 skips
and zero failures. Both smokes passed, and Chrome passed six viewports and
four scenarios. Compile, Ruff, Bandit, complexity, docs, design tokens and
offline AI checks passed. Pinned wheel and sdist checks passed, and eight
lifecycle cases passed from a clean install of each artifact. The new Windows
behavior still needs confirmation on GitHub's Windows runners.

## 2026-11-20 — Pilot capture refresh and Recovery rehearsal

- Captured nine screens from `d2257c8` in headless Chrome, including the
  Inbox overwrite preview and the previous Codex folder in Recovery after
  Sync. The synthetic fixture includes a disabled skill, an unreadable
  document and a divergent copy with a supporting file. All image dimensions
  and SHA-256 checksums matched the manifest. Visual review confirmed that
  the Inbox path points inside the disposable fixture. The private ZIP is
  `<artifacts>/2026-11-20-pilot/2026-11-20-d2257c8-pilot-screenshots.zip`.
- Selecting Claude Code as the source showed one destination, Codex.
  Selecting Codex showed two destinations, Claude Code and the shared folder.
  Sync from Claude Code copied both fixture files to Codex and saved both
  original files in Recovery. Restore refused the occupied path. After the
  rehearsal set the current copy aside, the exact Recovery entry restored
  both original files. External use and consented participant sessions
  still require human approval and participation.
- To inform the `.specs/` retention decision, the current subtree at `d2257c8`
  produced a 37,883,054-byte gzip-compressed Git archive. Twelve tracked
  Markdown files outside the subtree contain literal `.specs/` references.
  These measurements describe the current archive and reference surface.
  They do not estimate the size of a history rewrite. The owner decision
  remains open.

## 2026-11-20 — Lifecycle evidence and remaining-task review

- `archive candidates` now shows the primary document modification time
  for active and disabled copies. The CLI skips linked or malformed documents
  and keeps the scan independent of the SQLite index. Recent mtime and cached
  usage use the same UTC date window. Archive apply and restore still require
  continuous usage coverage, verified consumer mapping and edit/install
  evidence. See @docs/54-usage-lifecycle-lock-native-profiles-2026-11-20.md.
- Reviewed the dated `2359e7a` pilot ZIP locally. All seven PNGs matched the
  manifest hashes and viewport dimensions, and the files contained only PNG
  header, image data and end chunks. Visual review found synthetic names and
  no visible personal paths or account identifiers. The captures document the
  named checkpoint and predate the later Inbox overwrite preview. External
  approval and consented sessions remain with the maintainer.
- Rechecked the ten retained HTTP study artifact hashes. The native harness
  joined all twelve saved prompts to the DeepSeek simulation in dry-run mode,
  including verification of the captured listing fingerprint. This is
  offline input validation. The same-model native run remains an attended
  study. See @docs/48-ai-http-study-2026-11-17.md.

Linux verification ran 2,335 unit cases on each of Python 3.11–3.14, with
7/7/7/6 skips and no failures. Both smokes, compile, CLI help, Ruff, Bandit,
complexity, documentation, design tokens and offline AI evidence checks
passed. The pinned wheel and sdist passed package-data checks and eight
lifecycle tests each after clean installs. Synthetic CLI checks covered an
empty library, two concurrent reports of a single skill, and a 10,001-skill
library truncated at 10,000 rows.

## 2026-11-20 — Claude Code recovery hardening handoff

Continued from Claude Code's `Sneck recovery hardening` after
verifying that the recovery commits through `487de61` had reached `main`.
That revision's GitHub CI run completed all 16 jobs successfully.

- Forced Sync identifies the actual v2 Inbox targets, records the previous
  folder in Recovery when its supporting files would change, and reports
  a retained backup path when the move fails. Resync preserves Recovery
  payloads and retained backups. New scoped Recovery entries record and
  validate the original location of nested skills.
- CLI-only usage consents record the selected roots, while usage reports
  distinguish observed counts from parser coverage. Lifecycle reports
  and reversible pins are available. Archive moves await continuous,
  all-consumer observation evidence.
- The CLI verifies Vercel project lockfiles offline and previews guarded
  v2 updates with undo. Native project changes support reviewed settings
  writes, a saved profile's off list, and read-only handoffs. See
  @docs/54-usage-lifecycle-lock-native-profiles-2026-11-20.md.

Verification on Linux: the full Python 3.12 suite ran 2,332 tests with
7 skipped. The 44-test recovery, CLI and profile subset passed on
Python 3.11–3.14. The final lock and usage checks passed 66 tests. Both
smokes, Ruff, complexity, design tokens and documentation gates passed.
Chromium 158 and Firefox 151 each passed 47 v2 checks and 349 classic
assertions. Agent-browser and agent-desktop independently confirmed the Inbox
Sync action's source and destination on an isolated desktop fixture.
The v2 lock hash matched Vercel's `skill-hash.ts` at `57217cf` on a
fixture with nested links, Unicode names, binary bytes and CRLF. Both
distribution artifacts passed package-data checks and all six installed
CLI integration tests. Human perceptual and spoken screen-reader
sign-off remain separate.

## 2026-11-20 — Recovery follow-ups from parallel review

Four parallel subagents (Sonnet/Haiku) worked from this session's gaps: an
agent-scope implementation in an isolated worktree, a hostile review of
`9ca8ff6..4d83e86`, an investigation of a stray CI log line, and a flake hunt
under CPU contention. Their diffs and claims were re-checked before landing.

- Agent-scope `restore_trashed` now shares the global copy, verify, publish,
  retire helper (moved to `atomic_io.move_trash_tree`). The global default
  restore orders by trash stamp and serial with mtime as the last tiebreak,
  so an mtime bump on an older entry no longer changes which copy returns.
  An entry that vanishes during selection is skipped; other inspection
  errors become `StoreError`.
- Review found that `POST /api/trash/purge` with a `{"trash_path": ...}` body
  and no `?scope=` emptied the whole trash (`purge` is a valid skill name).
  Only a bare request purges now; a regression covers both body shapes.
  The shipped UIs always send `?scope=`, so neither was exposed.
- Not changed, recorded for later: Windows directory renames that fail with
  a held handle no longer fall back to copy and delete (only `EXDEV` does);
  new trash names add 26 characters, which matters near MAX_PATH; a crash
  between publishing and retiring leaves both copies until resync.
- The stray `FAIL: File is not a zip file` was a negative-path test writing to
  stderr. It is now captured, and the test asserts the reason for both the
  wheel and the sdist reader, which it previously never reached.
- Flake hunt (18 timing modules, 15 runs each under load): the fidelity
  descendant test failed 4/15 (`State: R` with SIGKILL pending) and the
  skill CI recipe test 1/15 (SIGTERM between `mktemp -d` and `trap`). The
  first now polls up to 5 s, the simulator test uses its short timeout only
  for the timeout case, and the recipe test signals after the stub starts.
  Both modules then passed 10/10 under six busy loops, and on Python 3.11.
- Ladder on the integrated tree: Ruff 0.16.8, compile, complexity (one stale
  baseline entry removed, `_route_trash_post` ratcheted 5 → 4), docs, design
  tokens, unit suite on 3.12 and 3.11, both smokes, v2 and classic e2e.

## 2026-11-20 — Recovery across linked and cross-volume trash

- Global Recovery accepts either the listed trash path or the physical path
  `remove()` returned when the trash folder is a link to another location.
  The incoming string is only compared against listed children of the trash.
- Restore and its rollback now survive `EXDEV`. The fallback stages a copy
  beside the destination, verifies relative names and bytes with
  `tree_content_hash`, publishes it, then parks and deletes the original.
  If the original cannot be parked, the published copy is withdrawn, so only
  the untouched original remains and the restore can be retried.
- New regressions cover a successful cross-volume restore, a copy that does
  not match, an original that cannot be retired (mutation-checked: red with
  the withdrawal disabled), and listed versus returned paths through a linked
  trash. A manual run with data on ext4 and trash linked to `/dev/shm` tmpfs
  restored a skill and its binary companion through a real `EXDEV`.
- `test_restore_reports_a_lost_trash_copy_as_a_store_error` mocked
  `shutil.move`, which restore no longer calls; it now injects the failure at
  `os.rename` and again proves the clean `StoreError`.
- Ladder on the final tree: 2,252 unit cases with 7 skips on Python 3.12 and
  3.11; Store and Web smokes; v2 and classic e2e (39 scenarios, 349
  assertions) in a chmod-700 temp dir; docs, complexity and design tokens.
  macOS and Windows coverage comes from CI.
- CI run 44705858668 then failed only `unit (py3.13)`:
  `test_timeout_terminates_fake_descendant` read `/proc/<pid>/status` while
  the killed child was in the transient `X (dead)` state. The test now accepts
  `Z` or `X`; both prove the child stopped. All nine cross-platform jobs
  (ubuntu, macOS, Windows on 3.11 and 3.14) had already passed.
- The rerun (44707293366) passed 3.13 but hit two other races. On macOS,
  `os.killpg` returned EPERM for a process group holding only zombies; the
  fidelity harness's `_stop` now treats EPERM like ESRCH after killing the
  direct child if it is still alive. The v2 "Peer scope link" scenario read
  `.use` rows once without waiting; it now waits for the shared-folder row.
  The fidelity tests and the full v2 e2e suite pass locally.

## 2026-11-20 — Recovery paths for repeat removals

- A restore followed by another removal in the same UTC second could reuse
  the earlier path in either trash. A browser with the old path could then
  restore the new version. New paths add a numeric suffix ordered by the
  host's monotonic clock, with extra entropy for equal readings. Both trash
  readers still accept dated paths and collision counters from earlier builds.
- Regressions freeze the clock, restore the first version, change the body
  and remove it again. The old path is refused and the new path restores the
  expected bytes. An agent name-only restore still picks the later copy in
  the same second. A full backup containing old and new path formats imported
  both and restored each by its exact path.
- On Linux, Python 3.11–3.14 each ran 2,245 cases with no failures and
  7, 7, 7 and 6 skips. Store and Web smokes, checked package contents and
  clean wheel and sdist installs passed. Chromium and Firefox each passed
  46 v2 scenarios and 39 classic scenarios with 349 classic assertions.

## 2026-11-20 — Firefox replay and pilot screenshot package

- The matching Firefox 151.0 build in a private Playwright cache passed all
  46 v2 scenarios. The classic runner now also accepts `--browser firefox`,
  isolates Codex and Gemini config paths, and records browser and version in
  `results.json`. Both engines passed 39 classic scenarios and 349 assertions.
  Chromium remains the default for CI. The Linux Python 3.12 suite passed
  2,242 cases with seven skips after the runner change.
- Captured seven screenshots from local checkpoint `2359e7a` with synthetic
  skills. The package covers Skills, Sync map and exact copy evidence,
  Workspaces discovery, Quality and Recovery. It includes a phone capture
  of the Sync map and a manifest with dates, viewport sizes and SHA-256
  digests. The ZIP is at
  `<artifacts>/2026-11-20-pilot/2026-11-20-2359e7a-pilot-screenshots.zip`.
  The package is ready for external-use review. Participant sessions and
  human visual and spoken sign-off remain open.
- The Unreleased changelog records the Sync map and exact Recovery changes
  for the maintainer's release-candidate review.
- The `.specs/` checkout contains 288 tracked files totaling 40,234,010
  bytes. Of those, 30,222,125 bytes are under `evidence/` and 9,951,650 under
  `prototypes/`. Git reported 277 unique `.specs/` blobs across named refs
  with 40,787,437 uncompressed bytes. That count includes blobs still in the
  checkout. The checked wheel and sdist contain no `.specs/` entries. The
  [combined verification report](31-combined-e2e-verification-2026-11-06.md)
  and other records still reference this evidence. Retention and any history
  rewrite remain a maintainer decision.

## 2026-11-20 — Sync map review filter and exact Recovery restore

- Sync map can show only skills with a copy that needs review in a displayed
  scope. The filter combines with name search and returns to the first page.
  Opening a different skill copy clears the previous repair selection.
- Both interfaces restore the selected global trash entry. Scoped restore
  also works for a skill named `purge`, while the explicit empty-trash action
  still uses its existing endpoint. A missing selected entry fails without
  restoring a different version. The Store matches paths against listed
  children while holding the index and trash locks.
- Older v2 responses can no longer overwrite newer global trash, agent trash,
  catalog or Recent changes results and errors.
- Linux verification ran 2,242 unit cases on each of Python 3.11–3.14 with
  7, 7, 7 and 6 skips, respectively. Both smokes, the viewport harness,
  Ruff, the medium/high Bandit check, docs, design tokens and complexity
  passed. The pinned wheel and sdist built, passed package inspection and
  installed in fresh environments. Offline AI verification passed.
- Chromium passed 46 v2 scenarios and a separate 200%/400% zoom check.
  Classic passed 39 scenarios and 349 assertions.
  The Sync map filtered 10,000 fixture records, and 20 concurrent restore
  rounds each preserved the unselected trash entry. agent-browser reported
  zero axe violations on the sampled light desktop and dark phone map.
  agent-desktop exposed the filter, table and row through Linux AT-SPI.
- The Playwright Firefox download timed out. A WebDriver smoke on installed
  Firefox 157.0.1 verified the Sync map and review filter. macOS, Windows
  and human spoken or visual sign-off remain outside this run.
- The remaining release, native-tool, and human-study decisions are listed
  in @task.md.

## 2026-11-20 — Shelf density and Sync map matrix

- The Skills shelf remembers its card density. Compact uses a tighter grid and
  one-line description previews. Exact instances uses its existing layout.
- Sync map shows one skill per row and one observed agent scope per column,
  with name search, sticky table headers and 48 rows per page. Cells use glyphs
  and accessible labels for file and content states. Copy details open the
  existing repair panel and can return keyboard focus to the selected cell.
  Same-name copies within one scope are flagged for review.
- Map sync acts on selected eligible rows visible in the repair panel. A
  double-click sent one sync request in the disposable browser fixture.
  Undo restored the original file content. If a later copy fails, the panel
  reports the failure and retains Undo for completed copies with snapshots.
- Browser regression cases cover density after reload, observed states, focus
  return, mobile table scrolling, empty and single-row inventories, and
  filtering and paging a 10,000-skill fixture.
- The 13 px control-label trial saved no toolbar height at seven widths.
  The proposed translucent ink ramp fell below the text threshold on several
  surfaces. Kept the measured scale and palette, improved reader group and
  heading contrast, and added both reader surfaces to the contrast test.
- Quality links to Microsoft APM's audit reference when project metadata
  includes an APM manifest or lock. APM retains ownership of manifest
  validation and package import/export. The research and decisions are in
  @docs/53-apm-and-interface-decisions-2026-11-20.md.
- Verification on the updated tree ran 2,238 unit tests with seven skips,
  43 v2 cases in Chrome, 42 in Firefox and 342 classic browser assertions.
  Chrome covered actual 200% and 400% zoom. Both smokes, package checks
  and offline AI verification passed. Axe reported zero violations in the
  sampled light desktop and dark phone Sync map. Linux AT-SPI exposed the
  search field, table and named copy buttons. Spoken sign-off remains
  a human review item.

## 2026-11-20 — Two residuals closed: legacy Windows archives, repo credential helpers

- **Legacy Windows archives import again.** Tree hashes join names with `/` on
  every OS since 2026-11-20, so a manifest a Windows build wrote earlier (with
  `\`) failed verification for any skill with nested files.
  `atomic_io.tree_hash_matches` accepts the legacy digest only on an exact
  match (top-level files hash the same either way; the bytes are still fully
  hashed). `tests/test_archive_legacy_windows_hash.py` builds such an archive
  and imports it; a wrong digest is still skipped with "content hash mismatch".
- **Repository credential helpers.** `backup_sync.git_fetch` now refuses a
  `credential.helper` (incl. URL-scoped `credential.<url>.helper`) whose scope
  is the repository's own config, before fetching: a helper is a program, so a
  crafted repository could run code. Global/system helpers stay in use (a
  `-c credential.helper=` reset would have broken private HTTPS remotes).
  `_run_git` takes explicit `ok_codes` for the one `git config` lookup that
  exits 1 when nothing matches. Regression test in
  `tests/test_backup_sync_contracts.py` (fails without the fix).

## 2026-11-20 — v2 component ports and guideline pass

**[NOTE]** From the component-library survey (Aceternity, Magic UI, Untitled
UI, and the Vue libraries Inspira UI, shadcn-vue and Reka UI; 68 components
assessed, 13 rewritten for this stack outside the repo under
`~/design-refs/ports/`; Uiverse was blocked by Cloudflare). React/Tailwind/
framer-motion code cannot ship here (no build step, no new runtime
dependency), so only patterns were ported, rewritten from scratch.

- **Recovery backup dropzone** (visual spec: Untitled UI FileUploadDropzone,
  MIT): the bare native "Choose File" input became a labelled drop target. The
  native `#imp-file` input stays inside the `<label>`, so click, keyboard and
  screen readers need no script; a dropped file must end in
  .tar.gz/.tgz/.tar/.zip (the server still decides whether the bytes are an
  archive); status text is `role=status`. New `upload` glyph in the icon set.
- **Switch (WCAG 1.4.11):** the off track (~1.5:1 against the page) gets a 1px
  `--line-strong` ring (3.6:1).
- **Web Interface Guidelines (vercel-labs) pass:** `theme-color` meta for both
  schemes; `touch-action: manipulation` on controls; `scroll-margin-top` on
  anchored headings to clear the sticky bar; `overscroll-behavior: contain` on
  dialogs and the skill tree; `translate="no"` on skill names (identifiers were
  open to browser auto-translation); explicit text colour on `.field` for
  Windows dark-mode selects.
- **Browser surfaces (impeccable craft floor):** text selection uses the
  highlighter token, the caret is brand, scrollbars are quiet.
- CI hygiene: `65f3a62` went red on Windows / Python 3.11 only, three
  unrelated tests erroring in `TemporaryDirectory.cleanup` with WinError 32 on
  a `locks/*.lock` file (the lock code closes its handle on every release; the
  prior seven runs on the same code were green). `tests/test_00_portable_
  environment.py` now retries Windows temp cleanup for up to 2 s; a genuinely
  leaked handle still fails. Windows-only regression test.
- Not ported on purpose: the app already has a switch, tabs, toasts, dialogs
  and a command palette that pass axe and the browser suites; replacing them
  would churn tested markup for little gain. The ports remain a spec to diff.

## 2026-11-20 — v2 reference-driven polish: radii, icon stroke, history runs

**[NOTE]** From the measured reference study (`~/design-refs/`, 14 product UIs
incl. Linear, Vercel, Raycast, Resend, Supabase, Attio, via the godly/awwwards/
inspo MCPs and live pages): the near-universal radius family is 6/8/12/pill,
and icons render at a constant ~1.5px stroke.

- `--r-lg`/`--r-xl` 10 → 12px (cards, panels); controls keep 6, groups 8.
- Icons: `stroke-width: 1.5px` with `vector-effect: non-scaling-stroke` on the
  shapes, so every size renders the same stroke; the 2.4 / 2.2 / 1.2 per-size
  overrides are gone (measured: 1.5px at 14 and 18px).
- Recovery history collapses consecutive rows with one action in one minute
  ("6 skills · Create", names in a native `<details>`); single events are
  unchanged. `tests/test_v2_tool_behaviors.py`.
- Skills shelf letter headers are sticky under the 66px top bar (z-index
  below it), so a long shelf keeps its place; contract-tested.
- Skills toolbar: the Tag filter joins the filter row with a visually-hidden
  label like Agent and Sort (it was the only visible-label filter and sat
  alone on a second row); on phones the header actions span the page gutter
  instead of shrinking to a ragged right edge (measured: right edges 372/372/372
  at 390px).
- Sync copy rewritten in plain words ("whether the skill is on or off, and its
  supporting files"), replacing "file enabled state and companion files".
- Kept on purpose: the three font families and the serif page titles (the
  study endorses a serif display + sans UI + mono system); Plus Jakarta vs Inter
  density was not measured on our screens, so no family swap.

## 2026-11-20 — v2 interface pass: type scale, spacing rhythm, a11y, Home layout

**[NOTE]** Driven by the `better-interface` review (accessibility, layout,
writing, typography, colour, UI skills), two read-only audit subagents (a
designer walk-through at 1440/768/390 in both themes, and an axe-core 4.7
sweep of 11 routes × 2 themes), and design references gathered with the inspo
MCP plus Godly/Awwwards/vendor product UIs (report kept outside the repo at
`<design-refs>/sneck-references.md`).

- **Type scale.** 28 ad-hoc font sizes became 11 named tokens (`--fs-caption`
  12 … `--fs-display` 52) in `v2/styles.css`; every size is `calc(N px ×
  --fs-k)`. The "Large text" preference used to enlarge only `body` (almost
  every element sets its own size), so it barely changed anything; it now sets
  `--fs-k: 1.133` and every step follows (verified: card text 13 → 14.7px, h1
  44 → 49.9px, no horizontal overflow). Agent-logo initials stay fixed to their
  tiles. Fonts unchanged: Plus Jakarta Sans / Newsreader / IBM Plex Mono is the
  serif-display + sans-UI + mono pairing the references endorse.
- **Spacing.** 20 distinct `gap` values snapped to one rhythm
  (2/4/6/8/12/16/20/24/32/56).
- **Typography.** `text-wrap: balance` on headings, `pretty` on ledes and card
  descriptions; the empty-state icon stroke (rendered ~2.75px) now matches the
  ~1.5px set.
- **Accessibility.** axe `aria-allowed-attr` (serious): skill-tree status dots
  carried `aria-label` without a role (`role="img"` added); the Inbox badge's
  label moved to visually-hidden text; the formatting bar is a `toolbar` and the
  mini-diff a labelled `region`; the Sync map's mobile list had a second `h1`
  (now `h2`). axe: 0 violations on every route in both themes after the change.
- **Home.** "Shared by most agents" and "Recent changes" moved from the long
  right rail into the main column under the agent cards, removing a ~1,300px
  empty area; agent paths show their informative end (`…/.claude/skills`, full
  path in the tooltip) instead of a leading-ellipsis cut; the "If read in full"
  meter says "under 0.1%" instead of a misleading "0%" over a forced 1.5% bar,
  and its limit tick has a title.
- **Copy.** "skills in all" → "skills in total"; detected apps are "agents"
  throughout the shelf (was "tools"); "Delete forever" → "Delete permanently"
  (matching the rest of the UI).

## 2026-11-20 — Open-queue pass: peer-user check, list payload, card names, Windows reads

**[NOTE]** Work on the agent-actionable entries of the "Open for the maintainer"
list, done unattended at the maintainer's request.

- **ADR-001 revisit (Linux).** `web_security.require_same_user` refuses a
  loopback connection whose client socket another OS user owns, read from
  `/proc/net/tcp[6]` once per connection (~0.2 ms). Unknown ownership keeps the
  old behaviour, so macOS/Windows and restricted `/proc` are unaffected; no
  token, no client contract change. ADR-001 v1.2.0. `tests/test_peer_user.py`.
- **List payload.** `GET /api/skills?body=0` (both UIs' list request) also drops
  `portable_frontmatter` and `frontmatter_extensions`: 896 KB of the 4.8 MB
  body-less `scope=all` response on the maintainer's 2,082 rows, read by no
  list. The detail route and `body=1`/absent are unchanged.
  `test_performance_http`'s projection contract now names the omitted set.
- **Shelf cards (WCAG 2.5.3).** The card link's `aria-label` omitted visible
  text, failing axe's label-content-name-mismatch. The label is gone; the name
  block precedes the status row in the DOM and `.sk-top { order: -1 }` keeps the
  layout. axe 4.7: no violations on the Skills page. A library-only card said
  "In 0 tools"; it now says "Only in your library".
- **Windows reads racing a replace.** `documents.document_text` (the raw route)
  and `loader._probe_document` retry for ≤100 ms on Windows when a document is
  momentarily delete-pending (PermissionError / `is_file()` False). An absent
  document is never retried in scans. `tests/test_windows_read_retry.py`
  patches the platform flag so the branch runs everywhere.
- **Housekeeping.** Leaked 2026-10-09 fixtures `agent-only`/`demo` trashed from
  the maintainer's agent roots (restorable); two dangling Claude links removed.

## 2026-11-20 — Scope scan no longer blanks non-canonical names

**[NOTE]** Found by exploratory testing of the v2 Skills page against the
maintainer's real roots: a Codex row named `.system` showed as an "active"
skill with no description. `loader.scan_dir` passed each enumerated entry to
`path_safety.contained_entry_under`, which applies the skill-name rule to a
single-part path; the resulting `ValueError` was handled as a *link escape*.
So every directory whose name fails `NAME_RE` (`Upper-Case`, `.hidden-skill`)
was listed as a blank link-escape stub ("path escapes managed root"
reason, empty description), and a container with no `SKILL.md` of its own
(Codex's bundled `~/.codex/skills/.system/`) appeared as a skill.

**[SPEC]** `contained_entry_under(..., check_name=False)` is for scans only: the
entry was enumerated, not named by a caller, so containment and the Windows
separator check still run but the name rule does not. Non-canonical rows now
keep their real content and stay marked `unaddressable` (SCOPE-14). A
non-canonical directory with **no** document (Codex's `.system/`) stays visible,
because the v2 Inbox's "Not a skill" note depends on it (docs/08), but as a
document-less husk (`document_missing: true`, `addressable: false`) instead of
a link escape; `husk_record` now carries `addressable`. An empty folder with a
valid name keeps the old contract (not listed outside doctor). Name-addressed
callers keep the default. Doctor output on the maintainer's roots is
byte-identical before and after.

**[NOTE]** The first cut dropped document-less dot-folders entirely; unit tests
stayed green but the v2 browser suite failed ("Home Inbox count equals queue"
expects the `.system` note). Fixed before commit — the browser suites are the
only evidence for that contract.

Also in this pass (v2 copy): the on/off toast read "turned off in Codex. —
frees about…"; the token effect is now its own sentence. The AI "Shorten a
skill" page was titled "AI assist" while no model was configured (its id was
missing from the fallback heading map). Regression tests:
`tests/test_audit_batch4_contracts.py`, `tests/test_v2_interface_contracts.py`
(each fails without its fix).

## 2026-11-20 — Full suite on every OS, browser e2e in CI

**[NOTE]** CI ran only a four-module path/archive subset on macOS and Windows,
and `tools/e2e_v2` / `tools/e2e_classic` (not unittest modules, so `discover`
never reaches them) ran nowhere. The `xplat` job now runs `python -m unittest
discover -s tests` on ubuntu, macOS and Windows (Python 3.11 and 3.14), and a
new `e2e` job (Ubuntu, headless Chrome, sandbox on) runs both browser suites
against throwaway fixtures. Playwright comes from `tools/e2e_deps`, a
hash-verified lockfile installed with `npm ci --ignore-scripts`; it is CI/dev
tooling only, never a package or runtime dependency.

**[NOTE] Product portability bugs the full suite exposed** (each fixed with a
regression test):

- **macOS:** `/var` is a symlink to `/private/var`, so a folder upload
  (`web_upload`: resolved target vs unresolved `mkdtemp` root) and every
  registry fetch/commit (`install`: staging below a symlinked ancestor) failed
  on every default macOS install. Staging directories are now canonical
  (`path_safety.canonical_mkdtemp`). `check_docs` anchors were keyed by an
  unresolved path for the same reason.
- **Windows:** `os.fchmod` does not exist (registry cache, sidecar and review
  writes crashed; `fchmod_private`); `DirEntry.stat()` reports inode 0, so the
  risk scan marked every nested directory "changed" and returned
  `listing-incomplete` with no findings; the regex-assertion deadline needs
  `SIGALRM` and now refuses the pattern (fail closed) instead of raising
  `AttributeError`; the registry provenance manifest sorted `Path` objects
  (case-insensitive on Windows) against a string-sorted snapshot, so any tree
  with `SKILL.md` and `references/` looked like drift; `tree_content_hash` used
  `\` separators, giving an archive a different manifest hash per OS; the
  source-lock digest sorted `Path` objects (now `parts`, which keeps the
  existing POSIX order); `os.replace` onto a document a reader had open raised
  `PermissionError` (now retried briefly on Windows).

**[NOTE] Skips, each precise.** POSIX mode bits (assertions guarded, not whole
tests), shebang-script fake scanner (SkillSpector hook, skipped on Windows),
`fork`, FIFOs, `SIGALRM`, ESC in file names, `~user`, replace-while-open
descriptor races, WSL `bash`, and three concurrency stress tests whose racing
reader/renamer sees a transient sharing violation on Windows (see Open items).
The suite now normalises two platform differences before any test runs
(`tests/test_00_portable_environment.py`): a symlink-free temp root and LF from
`Path.write_text`.

**[?] Open items.** On Windows a reader that races an in-flight document
replace can get a transient `PermissionError`; the writer now retries, readers
do not (reader retry added 2026-12-10). The external-scanner hook is not exercised against a fake tool on
Windows. A `macos-latest` leg can sit queued and be cancelled; that is runner
capacity, not a test result.

## 2026-11-19 — Faster all-scope list request (v2 Home first paint)

**[NOTE]** `GET /api/skills?scope=all&body=0` is 29–49% faster on a synthetic
fixture with an unchanged response: paired medians 212 → 128 ms (1,000 records,
root 6 components deep), 270 → 138 ms (10 deep) and 3.95 → 2.79 s (10,000).
Profile: about 30% of the request was `os.path.realpath` re-walking every path
component per row. Changes: one-`lstat` containment below a resolved root
(deferring to `realpath` for links and anything odd), a per-scan memo of resolved
parents for `physical_path`, the global scan's resolved root reused per row, the
reserved-name set hoisted, `os.path.isfile` and a string sidecar probe, and
compact JSON for list pages only. Parsed output identical at 1,000 and 10,000
records. gzip was measured and rejected (loopback-only). No field, schema, CLI or
Store change. Evidence: @docs/52-list-request-performance-2026-11-19.md,
@benchmarks/list-request-2026-11-19.json; tool `benchmarks/list_perf.py`.

## 2026-11-19 — Accept the `localhost` Host alias (issue #14 F-2)

**[NOTE] AI Center busy state.** One `busy` boolean was cleared by whichever
guarded request finished first, re-enabling buttons that start paid model
calls while another request ran. An in-flight counter now keeps it set until
the last one ends; a new Node test fails on the old code ([true, false, false])
and passes now.

**[NOTE] v2 follow-ups and PR #23.** The remaining frontend-review findings
were fixed: the "Compare with" select rendered blank while a copy was already
compared (now bound to the compared copy, verified live), a failed re-read was
shown only on Home, a new import kept the previous result line, and the
command palette navigated while a dialog refused to close. PR #23 (list
request) was reviewed and merged: its lexical containment shortcut answers only
when every component below an already-resolved root is a present, non-link
plain entry (exactly when `realpath` returns the joined path) and defers to
`realpath` otherwise. One post-merge suite run showed a single intermittent
failure that two further full runs did not reproduce.

**[NOTE] Security review.** A subagent reviewed archive, install, upload,
source-lock, backup-sync, frontmatter, CLI and AI paths; five findings were
reproduced and fixed. (1) Any caller of the settings API could point
`base_url` at itself and receive `OPENAI_API_KEY` from the server's
environment on the next call; environment keys now go only to the provider's
default endpoint unless the operator names one endpoint in
`SNECK_AI_ENV_KEY_ENDPOINT` (the 2026-11-17 study workflow needs that
variable now). The end-to-end repro's fake server received no Authorization
header afterwards. (2) `untrusted_block` put labels into an attribute
unescaped and only defanged lowercase `</untrusted`. (3) `local_manifest` read
a file before its 4 MiB check and `tree_content_hash` read whole files and
blocked on FIFOs; both are bounded/streamed, with an identical digest.
(4) `git_fetch` let `remote.<name>.uploadpack` run a program; it now pins
`--upload-pack` and the pager (a repo-local credential helper is a recorded
residual). (5) `validate --path` printed raw directory names.

**[NOTE] v2 bug review.** A subagent traced the v2 code; each finding was
checked. Ctrl/Cmd+S skipped the Save button's guard, so with no target ticked
it discarded the edit (reproduced, then fixed and re-verified). Clicking inside
a dialog left focus on `body`, so Escape and the Tab trap stopped working
(fixed: the dialog takes focus). `refresh()` and skill history had no
stale-response guard; history never reloaded after a change; Test connection
reloaded the AI form and wiped unsaved edits including a typed key; several
counts printed "1 skills".

**[NOTE] Docs audit.** A subagent compared README and the CLI surface doc with
real runs in an isolated HOME; each finding was re-run before editing. The
README told users to `chmod 700 ~/.local/share/sneck`, but the check
is on the base folder, so that never cleared the error; it still said to avoid
`localhost`; and its drift recipe missed body-only differences (plain `doctor
--scope all` flags differing descriptions, `--hygiene` flags differing bodies).
The CLI surface doc lacked `create --metadata` and `trash restore --snapshot/
--scope` and described `templates new` wrongly. `--scope` help omitted
`commandcode`.

**[NOTE] CLI typo hints.** A first-time-user pass found clear errors and exit
codes but no help for typos: `sneck lst` listed 32 commands with no hint on
3.11–3.13 (argparse's `suggest_on_error` exists only on 3.14), and `view
pdf-tool` did not mention `pdf-tools`. Both now suggest the closest match;
skill suggestions come only from library folder names that pass the name rule,
so a hostile directory name cannot reach the terminal. Exit codes are unchanged.

**[NOTE] Tablet help.** The header hid the "?" keyboard-shortcut button from
601 to 900 px although it fits there (checked at 900/820/700/640/601 px with no
overflow and unclipped tabs); it now hides only below 600 px.

**[NOTE]** Maintainer-approved. Opening `http://localhost:<port>` against the
default `127.0.0.1` bind returned 403 on every request. `WebAppServer` now
allows exactly `localhost:<port>` beside the bound literal; Origin follows the
same set. `localhost` resolves on this machine, so a DNS-rebinding page, which
arrives under an attacker-controlled name, is still refused, as are other
ports, bare `localhost`, `sub.localhost` and `localhost.evil.example`. The
pinned rejection test became an acceptance test plus a boundary regression;
ADR-001, the threat model and the web UI client contract were updated.

## 2026-11-19 — Review loop 1: UI fixes, pyflakes gate, repository cleanup

**[NOTE]** An in-depth review (backend, web security boundary, live v2 UI,
lint) produced three v2 fixes: the narrow-width tab mask now applies only
while tabs are clipped (it dimmed "Tools" when every tab fit); a skill held
only in the library reads "only in your library" instead of "in 0 places";
and a Markdown link address containing parentheses is no longer cut short
(new regression test). Ruff now selects all of pyflakes, and 40 dead
imports/variables were removed. Seven `prototype-*` folders, `design-concepts/`
and `.design/` (about 18 MB, referenced by no code, test, CI or packaging)
were removed; three historical links now point at commit `515f5be`.
`.specs/` evidence is kept pending a maintainer decision.

**[NOTE] Loop 2 (accessibility).** Lighthouse scored v2 accessibility 96: 1,508
text nodes on turned-off skill cards fell to 2.4–2.8:1 because the card was
dimmed with `opacity: .6`. Those cards are links, so AA applies; they now use a
dashed edge and passing muted tokens. axe-core (agent-browser `a11y`, WCAG 2.2
AA tags) then flagged white initials on the Claude (3.1:1) and Gemini (4.1:1)
badges; both fills were darkened along their hue to 4.6/4.8:1, and a test pins
every badge fill at 4.5:1 or better. All seven v2 routes now pass axe in light
and dark; Lighthouse reports accessibility, best practices and SEO at 100.

**[NOTE] Brand mark.** v2 had no favicon (`data:,`) and a text "SM" tile. The
new mark is drawn by hand on a 32-unit grid: a folded skill page carrying a
switch, the product's core action. `sneck/webui/v2/logo.svg` is the
favicon and README logo and inverts on dark colour schemes; the header carries
the same drawing coloured by theme tokens so it follows the in-app toggle.
Checked at 16–160 px on light and dark grounds; a test keeps the file
well-formed XML, since a malformed SVG decodes to a silent 0x0 image.

**[NOTE] Loop 3.** At 375 px no v2 route overflows horizontally. A read-only
fuzz sent 3,528 GET requests with malformed parameters (negative, huge, NUL,
traversal, invalid UTF-8) to every read route and received no 5xx. axe found
one classic violation, a scrollable first-scan list keyboard users could not
reach; it is now a focusable, named region. A keyboard walk of v2 showed text
fields signalled focus only by a 1 px border change; they now carry the same
2 px outline as every other control.

**[NOTE] Logo restart.** The owner rejected the page-and-switch mark. A
research pass (studio process: brief, volume, reduction, choosing by function;
2024–26 clichés: sparkles, gradients, circle-with-hole, hexagons, node
networks, documents with badges, toggles) informed five concepts drawn in
parallel with the vetted MIT `logo-designer` skill. Each was rendered at 128,
32 and 16 px, in 1-bit and on dark (board: `docs/images/logo-concepts-2026-11-19.png`, now only in Git history).
The S monogram was legible but generic; the bars read as a sort icon; the
stepped and pixel S read as "5". The winner is **the switchboard**: rows are
skills, columns are agents, one row has slipped out of step and its last copy
is the one the tool flags in terracotta. The offset carries the meaning in
1-bit, and every edge sits on a whole pixel at 16 px.

**[NOTE] Real agent marks.** v2 now shows the official marks for Claude Code,
Codex, Cursor, Gemini and OpenCode instead of initials badges. Path data is
vendored verbatim from Simple Icons (CC0-1.0) and theSVG (MIT, Codex), with
the source and licence beside each entry; marks remain their owners'
trademarks and only identify the agent. Monochrome marks take the theme ink,
so they invert in dark mode. Command Code and the shared skills folder keep
initials badges because no open mark exists. All seven routes still pass axe
WCAG 2.2 AA in light and dark.

**[NOTE] Missing marks filled.** The Agent Skills standard's own repository
(agentskills/agentskills, Apache-2.0) carries official adopter logos, so
Command Code now shows its ⌘ symbol (extracted from its lockup) and the shared
`~/.agents/skills` folder shows the Agent Skills hexagon. "Your library" shows
Sneck mark. The icon table supports several paths per mark, a
custom viewBox and theme-token fills. `docs/images/agents/*.svg` are generated
from the same table with a dark-scheme rule and form the README agent row.

**[NOTE] Logo research and refinement (superseded mark).** A survey of logo tooling found no
MCP server worth adopting: the SVG-generation servers wrap an image model
(the "AI slop" risk), and the icon servers only search existing sets. The
adopted pipeline is free CLI tooling: resvg (via `@resvg/resvg-js`) rasterised
the mark at 16/24/32 px for an 8x nearest-neighbour legibility check, which
showed half-pixel edges blurring at 16 px. The mark was redrawn with every edge
on an even coordinate (one whole pixel at 16 px), a solid text line and a
full-width switch track. No PNG/ICO set ships: every supported browser takes
the SVG favicon, and nothing else in the product displays an icon.

## 2026-11-18 — Evidence-based context sweep

**[NOTE]** Applied the supplied video's context-management practices to
the development workflow. `AGENTS.md` now distinguishes verified behavior
from intended change, uses the active task status and routes historical
lookups explicitly. `CLAUDE.md` imports the shared entry point with literal
router pointers. The developer-only context sweep asks for present evidence
and history, gives independent reviewers the claims without the proposed
verdict, and reports before any authorized correction.

The first sweep corrected current guidance for the v1.0.2 release, default
v2 paths, the insights compatibility module, and the data root. It also
updated the historical task label and retired manual release approval claim.
The research and file evidence are in @docs/51-agent-context-sweep-2026-11-18.md.

Initial verification exposed a collision between the skill trial and
the product's project-root discovery. Its test-generated files were
relocated to a private evidence directory. The final procedure lives
under `tools/` with a manual Claude command and an explicit Codex route.

**[NOTE] Verification.** Claude Code 2.1.325 listed `/context-sweep` in an
offline startup probe. Sneck's validator accepted the procedure,
and scope discovery found no project skill roots from this change. The
2,175-case test suite passed on Python 3.11–3.14 with 5/5/5/4 optional skips.
Both smokes, docs, complexity, design-token and static gates passed.
The pinned wheel and sdist passed package-data checks and excluded the
developer tooling. The installed-wheel AI probe also passed.

## 2026-11-18 — Published and verified v1.0.2

**[NOTE]** GitHub rejected a retry of the original run because it was
more than 30 days old. Recovery verified the original tag and retained
artifact against both TestPyPI hashes and the original GitHub build
attestations. The run used the existing `release.yml` Trusted Publisher
to publish both files to PyPI with publish attestations. It then created
the GitHub release on the existing tag and passed the published install
and CRUD smoke job.
[Recovery run](https://github.com/udayvarmora07/sneck/actions/runs/44252837346)
[GitHub release](https://github.com/udayvarmora07/sneck/releases/tag/v1.0.2)

**[NOTE]** Both PyPI file digests and both downloaded GitHub release assets
matched the original artifact. A separate fresh install with the pinned
wheel hash confirmed the version, vendored Vue and CLI create/list. The
original tag still resolves to `ef9bfd6`. The one-time dispatch was removed
from `main` after verification. Future tagged releases use the automatic
TestPyPI-to-PyPI workflow.

## 2026-11-18 — Automatic PyPI release after TestPyPI

**[NOTE]** The maintainer removed the GitHub deployment approval requirement
for package publication. GitHub's API confirmed the existing `release`
environment now has zero required reviewers. The workflow still publishes
through `testpypi` before the `release` environment, which remains the
environment named in the publish job. The completed `v1.0.2` run remains
failed. A retry or a new release tag would start a separate publishing action.
[Release environment](https://github.com/udayvarmora07/sneck/settings/environments/21667496623/edit)
[Failed job](https://github.com/udayvarmora07/sneck/actions/runs/37442412642/job/112279779295)

## 2026-11-18 — Browser coverage, APM evidence, and offline fidelity probe

**[NOTE]** The v2 browser runner can replay the regression suite in
Playwright-managed Firefox. It records the engine and version and redirects
Codex and Gemini settings reads to fixture paths. Firefox 151 passed all
38 scenarios and headed Chrome 157 passed all 39, including real zoom at
200% and 400%. Both passed the forced-colors focus check. Browser results
are under `<tmp>/remaining-20261118/final-firefox` and
`<tmp>/remaining-20261118/final-chrome`. The classic harness passed
six viewports and four first-scan scenarios. Its six dated screenshots are under
`<tmp>/remaining-20261118/pilot-screenshots-final`. External
screenshot review, human visual and spoken sign-off, and consented
participant sessions remain pending. The protocol is in
@docs/25-design-partner-pilot-kit.md.
[Playwright Firefox setup](https://playwright.dev/docs/browsers#firefox)

**[NOTE]** Selected projects in v2 Quality now report `apm.yml` and
`apm.lock.yaml` as separate unavailable signals. Microsoft defines the first
as the project declaration and the second as a resolved lock. The check uses
two metadata probes, ignores leaf symlinks and non-regular files, and keeps an
inspection error local to the affected signal. APM YAML parsing, installation,
export and project-lock ownership remain deferred. Native profile writes
still need a per-agent write policy. Transcript usage needs a privacy
decision before collection, and stale-archive policy depends on that evidence.
[APM manifest schema](https://github.com/microsoft/apm/blob/main/docs/src/content/docs/reference/manifest-schema.md)
[APM install and lockfile documentation](https://github.com/microsoft/apm/blob/main/docs/src/content/docs/consumer/install-packages.md)

**[NOTE]** An OpenCode 2.3.2 offline probe confirmed that the JSON CLI emits a
completed `skill` tool call and the next model request receives the synthetic
skill instructions. The fake provider directed the call. An attended run
using an approved model and the real transport remains required for native
routing agreement. Source paths, protocol and observed limits are recorded
in @docs/48-ai-http-study-2026-11-17.md.

**[NOTE]** The first parallel matrix run exposed an existing cleanup-test
race on Python 3.12. The process-group kill was pending for the child when
the test inspected `/proc`. The test now polls for an exited or reaped child
with a three-second deadline. The v2 double-click test likewise waits for
the sync response and the completed Undo message before checking filesystem
state. Fresh hash-locked wheel and source artifacts
passed inspection and offline install probes with the pinned backend. The
installed-wheel AI probe passed. The artifacts identify as 1.0.2 and were
built for local verification. The complete Linux matrix passed 2,175 tests
on each of Python 3.11–3.14 with 5/5/5/4 optional skips. Both smokes, the AI
suite, compilation, the docs gate, the complexity ratchet, design tokens,
Ruff and Bandit passed. Current macOS and Windows execution was unavailable.

## 2026-11-18 — Release state recheck

**[NOTE]** The `v1.0.2` release run completed with failure on November 5.
Attempt 3 shows the TestPyPI publish succeeded, the PyPI publish job failed,
and the GitHub Release and published-distribution verification jobs were
skipped. The run reports zero pending deployments. The job has no listed
steps and its log is unavailable, so the cause of the PyPI failure remains
unknown. TestPyPI lists the non-yanked 1.0.2 wheel and sdist; PyPI lists
1.0.1. The repository still declares 1.0.2, so a future 1.1.0 candidate
requires an owner-selected version and a matching reviewed tag. The
workflow builds and verifies once, attests the bytes, then requires the
TestPyPI stage and protected release environment.
[Release run](https://github.com/udayvarmora07/sneck/actions/runs/37442412642)

**[NOTE]** Public CI for `9aafb94` shows successful jobs except the cancelled
macOS Python 3.14 leg. GitHub's annotations say the hosted runner never
acquired that job and cite macOS ARM64 capacity constraints.
[CI run](https://github.com/udayvarmora07/sneck/actions/runs/44135509064)

## 2026-11-17 — Measured size/performance improvement and Rust assessment

**[NOTE]** Completed the maintainer's research-first Rust/stack assessment and
kept the optimized Python/Vue reference. Conditional permission for migration
is recorded; no runtime language, framework, dependency or data/schema change
was justified by the present evidence. The assessment compares optional Rust,
native backends, Tauri, GPUI/Iced/Slint, Go and full rewrites, including size,
startup/RSS, frontend, safety, portability, maintenance and rollback. Sources,
limits and the decision are in
@docs/50-rust-size-and-performance-assessment-2026-11-17.md.

Used all four requested research tools: agent-reach retrieved the uv README and
the original Discord CTO post through its OpenCLI-backed Twitter channel;
OpenCLI Browser read the Vue performance guide in an owned session; Vercel's
agent-browser read Cargo documentation and verified the isolated app. The CTO
post confirms a Rust/GPUI client effort and upcoming testing, not independently
measured resource gains or general availability. No external message/post or
live model request was sent.

Four byte-identical Plex Sans resources now share canonical files. All twelve
font-face weight/style/range descriptors and font bytes remain identical;
prototype references were corrected too. The wheel shrank **14.32%**, from
1,069,942 to **916,682 bytes** including the scan optimization. An incremental
build retained deleted fonts in ignored output; the unchanged exact-members
gate rejected it. Fresh-source, hash-locked wheel/sdist builds and exact installs
pass; all **99** packaged files match source. The isolated wheel target has
4,258,350 file bytes including generated bytecode/metadata, excluding shared
Python/browser runtimes and filesystem allocation overhead.

Combined single-agent Doctor/hygiene requests reuse one diagnostic observation,
with distinct husk/duplicate handling and fresh reads on the next request.
Malformed recursive document directories/links retain separate-scan behavior;
collector errors remain visible. Standalone/global/all paths are unchanged.
Three alternating warm-cache synthetic CLI samples including JSON show
1,000-skill median **829.5 → 674.6 ms** (−18.7%) and 10,000-skill median
**8,127.2 → 6,045.1 ms** (−25.6%). Each after range is below its before range;
small sample counts and shared-host activity preclude p95/portable/UI/global-
scope or Rust-speed claims. Raw samples, CPU/RSS and source hashes:
@benchmarks/rust-assessment-2026-11-17.json.

**[NOTE] Verification:** **2,172 tests** pass on each Python 3.11–3.14
(5/5/5/4 optional skips), including eight new reuse regressions. Both smokes,
docs, unchanged complexity budget, design tokens, Ruff/Bandit, compilation and
exact wheel/sdist install/AI probes pass. Browser checks load all three Sans
weights from two canonical resources with no page errors/overflow, including
320px layouts; v2 fonts also load. Independent review found and verified the
prototype-reference and recursive-directory corrections. No full native-agent,
other-OS, human accessibility or fresh-machine runtime comparison is claimed.
Private traces, source snapshots, artifacts and recovery evidence are retained
at `<tmp>/rust-study-20261117`. The earlier five-task batch is already
pushed as `d97072e`; normal verified main integration remains authorized.
The original 15 owner/release/human/native/deferred entries remain open.

## 2026-11-17 — Second five-task continuation verified for main

**[NOTE]** Completed five bounded tasks: grouped personal Claude folder
observations; supplied-project Codex declarations; plugin manual-only intent
caveats; lockfile normalized-name collisions/source-path uncertainty; and
lossless tracker/progress archival. Native discovery, trusted/session settings
and unique upstream source resolution remain unknown. The two originally cited
lockfile bugs are closed upstream; no stale bug verdict is added. Sources and
bounds: @docs/49-read-only-compatibility-followups-2026-11-17.md.

Review corrected false collisions from display-path truncation, explicit null
source paths mistaken for absence, and display-name truncation changing the
folder being checked. Incomplete advisory reads remain separate from primary
skill-document coverage, so unrelated config/group evidence does not block a
complete document baseline. CLI and both UIs expose group/collision evidence;
scrollable v2 finding JSON now has a named keyboard-focusable region.

**[NOTE] Verification:** All 2,164 tests pass on each Python 3.11–3.14
(5/5/5/4 optional skips), including 34 added tests. Both smokes, docs,
complexity (1,364 functions across 49 files), design tokens, Ruff 0.16.8,
Bandit 1.9.4 (zero findings), compilation and changed JS syntax pass. The two
new observer modules are included in the unchanged complexity budget. Fresh
hash-locked wheel/sdist builds, isolated installs and installed compatibility/
AI probes pass; all 103 packaged source files match both delivery installs.

Agent-browser verified all new finding types, contained project selection,
classic group/collision names, keyboard focus, no page errors and no horizontal
overflow at checked 320/1,440px views. Expanded-view axe 4.12.0 reports zero
automatic violations after the scroll-panel correction. Some contrast checks
and two classic ARIA rules remain inconclusive; no full accessibility or human
spoken-screen-reader sign-off is claimed. Real Windows/macOS and native-agent
comparison remain untested; unsupported safe-reading capabilities report
unavailable. No live model provider was called for this continuation.

All 136 original task sections and 99 original progress sections remain
byte-identical in the live files or new indexed archives. The original 15
gated/deferred live entries remain open, including historical overlaps. Prior
archives and skill data were not modified. The maintainer's additional request
is recorded in `AGENTS.md` v0.3.1: research first, use/install suitable tools,
skills, custom agents, MCP servers and open-source projects as needed, with
Terra/Luna preferences and the specific existing product/release gates retained.

Private matrix logs, browser observations, artifact hashes, source/archive
receipts and recovery checkpoints are retained at
`<tmp>/next5-20261117-wia_vn2t`. Main integration and a normal push are
authorized after this current-tree verification and hostile diff review.

## Resident-history rule (2026-11-17)

**[SPEC]** Keep current delivery receipts and live pending work resident. Move
historical entries verbatim into indexed archives when the resident log grows
past approximately 100,000 characters. Sections with relative Markdown links
stay at their original location; this avoids rewriting historical evidence.
The archival receipt verifies each original entry is still present byte-for-byte
in either its original file or the new archive. The original 15 open tracker
entries remain in the live queue. No skill data, releases or prior archive was
modified by this documentation move.

## 2026-11-17 — Five-task batch verified for main

**[NOTE]** Completed the five selected unlocked tasks: F8 packaged static
Bash/Zsh completion and optional Python 3.14 suggestions; per-skill discovery
evidence in Workspaces; filesystem acquisition degradation for hygiene;
accurate model-simulation wording; and conservative unknown Codex invocation
metadata. History archival was replaced by the last concrete estimate fix.
No new command, flag, Store method, schema or runtime dependency was added.

GPT 6.1 Terra handled completion/packaging and scanner changes in separate
file-owned tasks; GPT 6 Luna handled Codex metadata and independent review.
Root integration added the UI/evidence work and owning docs. Actual Python
3.14 root and nested command typos exit 2 with a suggestion; unsupported Python
versions keep their existing error behavior. Completion scripts are static and
never scan skills, contact a service or change shell startup files. Final
shell review also replaced the Zsh-special `path` variable with a private
grammar variable; its path-preservation regression fails with the original
script and passes with the correction.

The scanner regressions were red before their fixes. Review also corrected
ordinary-folder and file-link false degradation, classified wrong-type roots,
and preserved managed peer links. Discovery matching now enforces flat versus
recursive roots and lexical boundaries, deduplicates represented physical
copies, and labels missing/suppressed scope mappings unverified. A bounded empty
result keeps its partial-evidence notice. These views do not assert runtime
activation or elect precedence winners. Unknown Codex metadata produces a
known-only token subtotal and unknown inclusion, independently of the budget.

**[NOTE] Verification:** 2,130 tests pass on Python 3.12 (five optional skips),
including 36 added tests. Sixty-six focused cases pass on each Python 3.11,
3.13 and 3.14 (two optional skips on 3.11/3.13, one on 3.14). The ordinary host
PATH has no Zsh and skips its case; a separate run using a temporary extracted
Ubuntu Zsh 5.9 passes, including shell-path preservation. Bash execution/syntax,
static grammar parity and exact packaged script bytes are checked. Both smokes,
docs/design/complexity (1,336 functions), pinned Ruff 0.16.8/Bandit 1.9.4 (zero
findings), compilation and changed JS syntax pass. Initial full runs exposed
synthetic archive fixtures missing the new package data; the fixtures were
updated without changing their security assertions. The final full run is green.

Fresh hash-locked wheel/sdist builds pass package-data checks, installed-wheel
AI verification, and isolated five-task probes from each exact artifact. All
101 packaged files match current source. Private logs, artifact hashes,
source manifests and recovery data are retained at
`<tmp>/five-20261117-42g781b1`.

Agent-browser observed the shared-skill discovery rows and Home's unknown
Codex listing/known budget, plus simulation notices on configured synthetic
Trigger/Budget pages. The fixture used a no-key localhost provider setting
without a provider request. New discovery-panel axe audits passed in settled
light/dark themes with zero violations or incomplete rules. Checks at 320,
768 and 1,440 px found no overflow; no page runtime errors were observed.
No real native-agent comparison, Windows/macOS execution or human visual/
spoken-screen-reader sign-off is claimed. Existing scans remain non-atomic;
files removed before observation can still look absent. Vendor root rules
were reused, not newly re-verified. The maintainer authorized a normal main
push after current-tree verification and hostile diff review. The original
15 release/owner/human/native-fidelity/deferred entries remain open.


## Historical sections retained for relative links

**[NOTE]** The following dated receipts remain verbatim to preserve their
relative Markdown link targets. They are historical, not current test counts.

## 2026-11-06 — Plan: optional SkillSpector hook, then stdlib risk patterns

**[NOTE]** Plan only; no source changed. NVIDIA SkillSpector cannot be merged
(about 20 runtime dependencies, Python >= 3.12, LLM/OSV egress, and a
DO_NOT_INSTALL verdict that conflicts with the advisory-only rule), so the plan
runs an installed copy as an optional external program in the two existing
review chokepoints and later rewrites a few static checks with the stdlib.
Verified locally on v2.12.0: `--format json --no-llm` reported AR1/PE3/SC2 on a
hostile fixture. SC4 still contacts `api.osv.dev` under `--no-llm`, with no
offline switch.

## 2026-11-06 — Complete v2 feature parity and promote the default

**[NOTE]** The maintainer first approved clickable mockups, then explicitly
requested production integration using the existing v2 design and default
promotion after verification. Work is local on `feat/v2-feature-parity`.
The
[earlier mockup](https://github.com/udayvarmora07/sneck/blob/515f5be/prototype-v2-parity/README.md) remained an isolated design aid (removed from the tree 2026-11-19; last present in `515f5be`).

V2 now contains the remaining classic workflows: registry/runner/folder install,
profiles, templates, hygiene/validation/diagnostics, workspaces, preferences and
index maintenance, exact-copy source update/whole-tree rollback, logical tags,
reviewed batch operations, rich metadata editing, persistent scoped history and
full archive recovery. `/` and `/index.html` redirect to `/v2/`, preserving
query/hash; classic remains at `/classic/`. Existing v2 fonts, colours, document
reader, daily navigation and dark theme remain the visual authority. Inspo's
configured HTTPS MCP endpoint supplied recommendations/searches and three
archived captures; it was not enabled globally. UI/UX Craft, Design Taste
Frontend, Better Accessibility and Frontend UI Engineering informed the work.

The backend additions are contained template reads and explicit PATCH optional
field/body clears. Omission preserves values; empty descriptions are rejected.
The shared field guard's complexity budget tightened from 7 to 6. No public
Store method, application CLI command, schema or runtime dependency changed.
Luna/Terra reviews found races and copy-identity problems; fixes bind folder
approval to File identities, use the selected copy's description/scope, send
only changed editor fields and isolate independent read results. Behavioral
and real-HTTP regressions cover these cases. The final narrow Terra review
reported no unresolved defects in those fixes.

All write checks use temporary HOME/data roots. The classic browser suite
passed 38 scenarios / 318 assertions; the expanded v2 suite passed 34 scenarios,
including real template/profile operations, retry and 320/768/1280 layouts in
both themes. The six-viewport classic smoke harness also passed after moving
its probes to `/classic/`. The final current-tree suite passed 1,386 tests on Python 3.12; both smokes,
syntax/compilation, docs, design tokens, complexity, Ruff and the medium/high
Bandit scan passed. The final v2 browser repeat again passed all 34 scenarios. Packaging with the pinned hash-checked
toolchain includes all three new v2 assets in wheel and sdist. Live registry
fetch/commit, actual external runner execution and human screen-reader sign-off
are not claimed. Agent-scope trash has no in-app restore, and the interface
states that limit. No personal skills were changed; no commit or push was made.

The live queue and current delivery state remain in @task.md.
