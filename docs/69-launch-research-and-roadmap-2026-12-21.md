# Launch research and feature roadmap

**Version 0.2.0**

**AI manifest**: Advisory synthesis of the 2026-12-21 launch research for Sneck, a local CLI and web UI for managing agent skills across multiple agent scopes. This report stands alone. It ranks the launch gates, the first workflow to polish, and the next bets, with dated public sources and verified local receipts.

**[NOTE]** Every recommendation in this report is advisory until the owner approves it. The research ran in two loops on 2026-12-21. The first covered users, rivals, authors, launch readiness and performance. The second covered more communities, tested ten feature ideas for and against, studied well-liked developer tools, and compared each idea with the current code. Where the loops disagree, the second one wins and the text says so.

**[?]** Still open on 2026-12-21: the distribution and repo naming decision, any trademark clearance, willingness to pay, the timing of native platform changes, and demand in communities this pass could not sample. Nothing here claims comprehensive global or private access.

## Decisions in one page

**[SPEC]** This is the recommended order, not approved work.

1. **Fix the first five minutes.** The README tells people to run `sneck`, and the package on PyPI installs only `skills-mgr`.
2. **Lead with project skill sets:** choose which skills are on for this project, see the change first, and undo it. Demand is the strongest of the ten ideas tested, and the CLI already has a per-project engine that the web app does not show.
3. **Ship three smaller features beside it:** a check before import, a fuller "Why isn't this skill used?" page, and a warning before an update replaces local edits.
4. **Then build** rules-to-skills conversion, a skill bisect, and backup of agent folders with a reviewed restore.
5. **Do not lead with** syncing, installing, unused-skill reports or a team library. Agents, `mise` and other tools already cover the first three, and the evidence on team libraries is that people often ignore them.

The launch audience is a solo developer who uses two or more agents. Nothing in this research shows willingness to pay.

## The published install still contradicts the README

Trusted-launch eligibility means a stranger can install the published artifact, run the documented command, open a zero-state library offline, understand what the local web UI does and does not protect, and leave with a backup whose contents the label describes accurately. Each gate below is cheap to check on a clean candidate, with no new feature.

The hard receipt is short. On 2026-12-21 the lead session verified that `https://pypi.org/pypi/skill-control-plane/1.0.2/json` returns `skill_control_plane-1.0.2-py3-none-any.whl`, and that the latest API response for `skill-control-plane` was 1.0.2. Reading only the `dist-info` `entry_points.txt` inside that wheel through `zipfile` in memory, without installation, gave `[console_scripts]` with `skills-mgr = skillsmgr.cli:main`. The same snapshot returned 404 metadata responses for `sneck` and `jackfield`. Those 404 responses describe one moment on one registry. They reserve no name and clear no trademark.

The staged tree tells a different story. Local metadata in `pyproject.toml` describes distribution `skill-control-plane` version 1.1.0 with `sneck`, `jackfield`, and `skills-mgr` console scripts, `skillsmgr/__init__.py` carries version 1.1.0, and the changelog still has an Unreleased section. Staged code and docs do not count as a released artifact. The README knows about the split: its name note says the published 1.0.2 distribution installs only `skills-mgr` and tells readers to use `skills-mgr` until the next release ships with `sneck`. The quickstart and recipes below that note still use `sneck`, and the install section still says to run `sneck --version`. Both installers use `skills-mgr` and say that `sneck` arrives with the next release, so they agree with the published package and the README examples do not. A reader on the published path hits a missing command at the step that should build confidence.

Naming needs one owner decision before any registry rename. The repo stays `udayvarmora07/jackfield` and the import package stays `skillsmgr`, while [the business model note](64-business-model-and-customer-2026-12-07.md) and the [current backlog](../task.md) still carry an older instruction to publish the next release as `jackfield` on PyPI. Other backlog entries record the Sneck rename waiting on a trademark check, PyPI and npm name checks, a package and repo rename decision, and a phone check. Archive manifests keep `app = "skills-mgr"` for compatibility. Release instructions cannot carry two distribution names. The owner picks one distribution name and one documented command for the next release, aligns the README and both installers with the published artifact, and treats any rename as a separate migration project.

| Gate | Pass condition | State, 2026-12-21 |
|---|---|---|
| Install command truth | Fresh install of the published artifact runs every README command | Blocked. Published 1.0.2 installs `skills-mgr` only; README recipes use `sneck` |
| Name clarity | One distribution name and one command, legacy-root rules in one place | Owner decision pending |
| Isolated upgrade | Clean 1.0.2 install, upgrade to candidate, data root stays in place, `list` and `doctor` pass | Rehearse on the tagged candidate. [Adoption note](17-adoption-and-distribution.md) records a local Linux check for the staged tree |
| Offline zero state | No network, empty root: `list` creates no database, `doctor` healthy and unindexed | Implemented (`tests/test_first_run_guidance.py`). Recheck on the clean candidate |
| Permissions | Docs state that the UI has no login, what protects it (loopback bind, origin checks, same-user check on Linux), and that the port must never be forwarded | Implemented (`skillsmgr/web_security.py`, `skillsmgr/paths.py`). Repeat at installer and first run |
| Backup label | Label lists included roots and excluded state before export | Copy fix needed. See below |

The zero state is genuinely good. The launch audit found an empty `list` that prints guidance without writing files or creating the index, a fresh `doctor` reporting `db_integrity: "unindexed"` without creating a data directory, and web empty states that say "Only reading. Nothing on disk changes" before the first scan. Legacy roots resolve in place through `skillsmgr/paths.py`: existing `sneck` first, then the newest existing `jackfield` or `skills-manager`, never moved or copied. That supports an offline first run. It does not rescue a wrong install command.

The backup label needs the same precision. A full export includes skills, trash, templates, and catalog metadata (`_export_roots` in `skillsmgr/store.py`). It excludes archive payloads, snapshots under `<data>/snapshots/`, and agent-scope files outside the manager library, and the [CLI surface](03-cli-surface.md) already places the archive directory outside Trash and outside the backup export. The README and [adoption note](17-adoption-and-distribution.md) describe the export as skills, trash, and templates, and one adoption step tells the reader to run `doctor` and keep "the generated export/backup", although `doctor` generates no backup. A user who archives skills and moves machines with `export --full` loses archive payloads and snapshots while holding a file the docs called full. Launch copy should call the artifact a library backup, list the four included roots, name the excluded archive and snapshot directories, and say to copy the archive directory by hand when archives matter. The adoption guide also names retired UI views. Current places are Skills, Needs attention, Trash and backups, and Advanced.

Release hygiene closes the section. The reviewed tree was dirty, with uncommitted changes and no local `v1.1.0` tag, and the release workflow requires the tag to match the package version. The lead receipt for this report is narrower than a release gate: the full suite collected 3176 tests with 16 skips and no failures on Linux after the frontmatter fix. The latest Chromium run (195 cases) and Rust run (177 tests) were prior verification receipts, not a current cross-platform gate. A trusted launch re-runs the ladder on one clean committed tag, builds from that tree, records hashes, installs the exact artifacts, and runs the README commands literally. Automated axe scans and CI legs support accessibility and platform claims. Screen-reader checks, physical phone input, Safari behaviour, and live provider fidelity remain pending manual evidence, and launch copy should say so.

## Shared roots hurt most, and platforms keep absorbing the rest

The demand pass searched public GitHub issues, Hacker News comments, V2EX threads, a Dev.to reproduction, vendor documentation, and dated third-party Reddit snapshots, then read local audit notes for gaps the public record cannot show. Five themes recur: shared roots and install scope, missing visibility into what an agent loads, copy drift, new-user confusion, and backup after a loss. Reaction counts below are dated observations from the named tracker on 2026-12-21. They measure agreement inside that tracker. They do not convert into user counts, market size, or willingness to pay.

Shared roots rank first on durability. Claude Code issue 31005, asking for `AGENTS.md` and `.agents/skills` support, stood open or reopened with **544 thumbs-up and 718 total reactions**, 46 comments, updated 2026-12-16 ([Source](https://github.com/anthropics/claude-code/issues/31005)). The [earlier demand analysis](29-user-demand-and-competitor-analysis-2026-11-06.md) recorded 447 thumbs-up on 2026-11-06, a rise of 97 while the issue stayed open. A duplicate request with 62 thumbs-up says the workarounds "duplicate content or rely on hacks, and create extra work: drift, conflicts, duplicate search results" ([Source](https://github.com/anthropics/claude-code/issues/16345)). Symlink behaviour stays disputed: issue 14836 remains open with 53 thumbs-up, one commenter copies skills by hand to stay in sync, and another says symlinks work ([Source](https://github.com/anthropics/claude-code/issues/14836)). Vercel closed a global-scope complaint as completed and a symlink complaint as not planned, at 25 and 38 thumbs-up ([Source](https://github.com/vercel-labs/skills/issues/693), [Source](https://github.com/vercel-labs/skills/issues/744)). Current Claude Code docs list enterprise, personal, project, nested, additional-directory, plugin, and account locations with no mention of `.agents/skills`, and state that a skill-name symlink loads once even when several locations point at the same target ([Source](https://code.claude.com/docs/en/skills)). Open duplicate-loading reports conflict with that rule, so Sneck should report the observed layout instead of promising that links work.

Visibility ranks second: broader surface area, faster native absorption. Open reports cover account skills missing from autocomplete across Desktop and cloud sessions, a main agent that never receives the available-skills listing while a subagent does, every user skill listed twice on Desktop, and sibling-repo skills swelling one listing from 61 to 93 entries with 16 duplicate or conflicting versions ([Source](https://github.com/anthropics/claude-code/issues/90858), [Source](https://github.com/anthropics/claude-code/issues/100813), [Source](https://github.com/anthropics/claude-code/issues/116632), [Source](https://github.com/anthropics/claude-code/issues/118452)). The same trackers record a "No skills found" report closed as fixed in Claude Code 2.1.326 and a December commenter who saw the listing from turn 1 on a newer build ([Source](https://github.com/anthropics/claude-code/issues/14577)). Vendors absorb single-surface defects quickly. The durable remainder is cross-agent explanation: which root holds the copy, which declaration disables it, which copy shadows another, and what stays `unknown` without consent. Sneck's discovery view already speaks that way in the [web UI notes](08-web-ui.md).

Copy drift ranks third by durability and first by severity. The clearest case is author-reported and unreproduced here: a Dev.to test on 2026-12-15 ran `npx skills@1.11.0 add` for two video skill sets, and the second same-name install overwrote `remotion-best-practices` from 129 files to 1 file, exit code 0, lock entry rewritten to the new source ([Source](https://dev.to/sheen_417f0f3a7f4/i-installed-two-video-skill-sets-and-lost-128-files-38ch)). Restore from the lock file then reported success, wrote to `.agents/skills`, and left `.claude/skills` empty. Label the case as one user's reproduction on that tool version. It still matters because the failure is silent and expensive. Milder drift costs tokens and listings: a symlinked home folder duplicated loading for about 108 skills at roughly 6,000 wasted tokens ([Source](https://github.com/anthropics/claude-code/issues/109687)), and issue discussion describes drift in supporting files such as `references/checklist.md` when a comparison reads only `SKILL.md`. Frequency stays unknown. Severity justifies preview and undo even at low frequency.

New-user confusion ranks fourth, mostly one vendor across several surfaces. Archived Reddit snapshots show a law-practice user with about 30 skills in Dropbox asking where skills live across Desktop, Cowork, Code, and web, and a reader who never knows which skills are available where. A V2EX user across Antigravity CLI, Claude Code, and Codex on Windows and macOS machines collected many workaround replies and called them too complex ([Source](https://www.v2ex.com/t/1228460)). That thread supports simplicity demand without validating a terminal workflow for non-programmers, whom the [business model note](64-business-model-and-customer-2026-12-07.md) keeps out of scope. Backup ranks fifth: archived posts describe a skill lost after a failed edit and an outage with contradictory replies, while lockfile restore for team onboarding holds 50 thumbs-up and stays open ([Source](https://github.com/vercel-labs/skills/issues/549)). Demand spikes at loss events and quietens when Git already covers the folder. Present trash, snapshots, and export as the safety net inside the workflow, with the accurate label described above.

| Rank | Pain | Confidence | Absorption risk |
|---|---|---|---|
| 1 | Shared roots and install scope | High durability; +97 thumbs-up in 45 days on one open issue, echoed on Hacker News and V2EX | High. Native `.agents/skills` support retires this wedge |
| 2 | What will the agent actually load? | High breadth, lower per-issue agreement | High. Several defects closed within weeks |
| 3 | Copy drift and duplicate copies | High severity, uncertain frequency; one author-reported 129-to-1 overwrite | Medium |
| 4 | New-user confusion | Medium; real quotes, mostly single-vendor | Medium |
| 5 | Backup, restore, undo | Medium as episodic demand, high as a trust requirement | Low for edit-level undo |

Rival explanations shaped the ranking. Native absorption fits the closed visibility issues and fails so far on shared roots. The Git hypothesis fits checked-in skills and fails for hand-edited copies outside a repo. The marketplace hypothesis, asserted in one Hacker News comment, fits team sharing through plugins and managed settings better than any local tool. Builder inflation fits V2EX, where at least eleven topics from March to December 2026 were launches by their own authors, and GitHub threads where commenters link their own bridge tools. The single-vendor hypothesis fits much of the Reddit archive. Together they push Sneck toward read-only explanation first and previewed repair second, with no claim about controlling a vendor runtime. Remaining uncertainty becomes the demand tests below, run under consent per the [pilot kit](25-design-partner-pilot-kit.md).

Source limits belong on the record. Primary sources: the [Agent Skills specification](https://agentskills.io/specification) and vendor docs for Claude Code, Codex, OpenCode V1 and V2, and Gemini CLI, plus repo docs 29, 64, 67, and 68. Community sources measured on 2026-12-21: GitHub issues, Hacker News, V2EX, and the Dev.to reproduction. Reddit evidence comes from dated third-party snapshots. Live Reddit returned HTTP 403 with no login attempted. X and Twitter search needed a login, the public Bluesky search API returned HTTP 403, and Discord and private groups went unsampled. Archived snapshots are sparse and skew toward English-speaking Claude users. No claim here describes a global sample or private access.

## Every single feature already has a credible owner elsewhere

Vercel's `skills` CLI documents `skills-lock.json` version 2 with per-skill content hashes, a `check` command that reports local changes and exits 1 for CI, frozen-lockfile installs, and an offline v1-to-v2 upgrade ([Source](https://raw.githubusercontent.com/vercel-labs/skills/main/README.md), [Source](https://raw.githubusercontent.com/vercel-labs/skills/main/docs/commands.md)). Lock verification as a headline claim ends there. The [earlier demand analysis](29-user-demand-and-competitor-analysis-2026-11-06.md) statement that Vercel read credentials through `gh auth token` is superseded by current upstream docs stating the CLI never runs that command. Treat both texts as dated claims with no audit or install test behind either in this pass.

Microsoft APM owns the team workflow: one manifest, one lockfile with exact commits and per-file SHA-256 hashes, frozen installs, a CI audit that diffs the tree, org policy, and marketplace publishing, with no account or registry required for the git flow ([Source](https://raw.githubusercontent.com/microsoft/apm/main/README.md)). Tessl owns the governed registry: private-by-default workspaces, publish `--dry-run` validation, scored listings, and credit-metered reviews and evals ([Source](https://docs.tessl.io/tutorials/using-tessl-as-a-package-manager.md), [Source](https://tessl.io/pricing)). Tessl's pricing page lists enterprise audit logs while its homepage FAQ describes a rollout, so cite Tessl for registry governance and stay silent on the enterprise stage.

Smaller tools claim Sneck's exact posture. `asm` documents risk-rated install previews, frontmatter validation, security scanning, pinned commits, `--dry-run` flows, update rollback with backup restore, and a no-accounts, no-telemetry model ([Source](https://raw.githubusercontent.com/luongnv89/asm/main/README.md)). Its import still imports the remaining skills when one fails, which leaves Sneck's full-validation-before-mutation framing alive for registry fetches, held narrowly. The desktop skills-manager documents Git-backed restorable snapshots and conflict retention, gated on a GitHub or Git-remote sign-in ([Source](https://raw.githubusercontent.com/xingkongliang/skills-manager/main/README.md)). Native agents cover discovery, precedence, and enable or disable in their own folders, and OpenCode V1 stops project search at the git worktree while V2 walks to the filesystem root ([Source](https://code.claude.com/docs/en/skills.md), [Source](https://developers.openai.com/codex/skills.md), [Source](https://geminicli.com/docs/cli/skills.md), [Source](https://opencode.ai/v1/docs/skills.md), [Source](https://opencode.ai/docs/skills.md)). Sneck's own `lock verify` reads Vercel `skills-lock.json` versions 1 and 2 (`skillsmgr/lockfiles.py`), and lock writes support version 2 only. That is compatibility with the format Vercel owns, so describe it that way in launch copy.

| Rival | Documented strength | Claim to drop | Sneck job that remains |
|---|---|---|---|
| Vercel `skills` | Lock v1 and v2, hashes, frozen installs, `check` | Only Sneck verifies content | Explain copies across agents, including untracked folders |
| Microsoft APM | Manifest, lock, policy, CI audit, marketplace | Team-ready setup as a headline | Repair hand edits on one machine, no manifest required |
| Tessl | Workspaces, scored registry, publish validation | Registry and governance | Offline inspection of copies already present |
| `asm` | Previews, validation, scanning, rollback, local model | Preview and undo as unique claims | Edit-level undo plus validate-before-mutation import, stated together |
| Desktop skills-manager | Central library, Git snapshots, conflict retention | Snapshot recovery alone | Account-free edit undo and trash, offline |
| Native agents | Discovery, precedence, toggles, managed distribution | Agents offer no management | One cross-agent view naming causes, duplicates, stale copies |

The surviving differentiation is conjunctive: copies already on disk across many agents are the inventory unit, explanation names the provider configuration behind each copy, registry import validates fully before any managed file changes, and edit, sync, and toggle changes undo through snapshots and trash. Each rival documents part of that set. `asm` comes closest and still differs on import atomicity and rollback scope, since its rollback reinstalls a previous commit and fails without one. Fetched pages document no edit-snapshot undo for Vercel, APM, Tessl, or the natives, and no competitor was installed here, so honest copy says "no fetched page documents", never "the product lacks".

Author workflows point the same way. Publishing means a folder in git, optional spec validation, and a tag or release, with `gh skill publish` checking naming, frontmatter, and install-metadata stripping locally ([Source](https://cli.github.com/manual/gh_skill_publish), [Source](https://blog.github.com/changelog/2026-04-17-manage-agent-skills-with-github-cli/)). Validity, discovery, and invocation separate in practice: hosts budget the startup listing, load bodies on activation, and diverge on enforcement ([Source](https://agentskills.io/specification), [Source](https://opencode.ai/docs/skills.md)). Evaluation compares with-skill and without-skill runs and quotes evidence per assertion ([Source](https://agentskills.io/skill-creation/evaluating-skills)). A checked-in Claude Code skill can grant itself tool access through `allowed-tools`, while Sneck's usage consent scopes to exact transcript roots. One healthy-or-invalid badge per skill would mislead authors. Per-agent layers with an explicit `unknown` value tell the truth.

## The second loop changed the ranking

The second loop sampled about 60 more public sources, including Japanese, Chinese, Korean, Russian, Portuguese, Spanish, German and French pages, the Cursor and OpenAI forums, and the Codex, Gemini CLI and OpenCode trackers. Counts were read on 2026-12-21. The lead session rechecked the GitHub counts and the Cursor view count in this section directly.

| What people said | Evidence | Effect on the plan |
|---|---|---|
| They want control over what loads | VS Code request with 17 thumbs-up ([Source](https://github.com/microsoft/vscode/issues/290290)); Cursor users cannot remove built-in skills ([Source](https://forum.cursor.com/t/first-class-option-to-disable-built-in-skills-from-cursor-skills-cursor/166056)); OpenCode users want to stop Claude skills loading ([Source](https://github.com/anomalyco/opencode/issues/12604)) | Project skill sets become the lead feature |
| Skills cost context even when unused | Codex budget request with 40 thumbs-up ([Source](https://github.com/openai/codex/issues/19679)); one author measured three never-used skills at about 11 percent of a session's tokens ([Source](https://www.tabnews.com.br/kenimo49/skills-do-claude-code-consomem-tokens-mesmo-sem-disparar-medi-5-skills-em-7-horas-os-3-que-nunca-rodaram-comeram-11-por-cento-da-conta)) | Show space saved inside skill sets, not as a separate feature |
| Rules, commands and skills are hard to tell apart | Cursor thread with 15,800 views ([Source](https://forum.cursor.com/t/skills-vs-commands-vs-rules/148875)) | Rules-to-skills starts with "which should this be?" |
| Broken skills vanish silently | OpenCode drops an unreadable skill with no log at any level ([Source](https://github.com/anomalyco/opencode/issues/66970)) | The "why" page must name files an agent would skip |
| Moving to another machine is painful | Claude Code settings-sync request with 58 thumbs-up, open ([Source](https://github.com/anthropics/claude-code/issues/22648)); one user lost three months of skills with a PC ([Source](https://note.com/jj_wball/n/n1f0b60f6ebd1)) | Agent-folder backup is the largest follow-up |
| Shared team skills go unused | One company asked about 100 people and 70 did not reply; a month in, the shared repository had 5 skills from 4 people ([Source](https://zenn.dev/wn_engineering/articles/c1c3ef4a520abd)) | Do not lead with teams or starter packs |

Three findings argue against Sneck and should stay visible.

- **Agents keep absorbing features.** Claude Code 2.1.252 added `/skill-doctor`, which shows unused skills and what each costs in context ([Source](https://code.claude.com/docs/en/skills)). An unused-skill report or a Claude-only space meter is therefore not a launch feature.
- **A mainstream tool has entered.** `mise` now declares skills in `mise.toml`, fetches them and links them into agent folders ([Source](https://mise.jdx.dev/cli/skills.html)). Installing and linking skills is a weak position for Sneck.
- **Many people are content with Git and a linked folder.** Sneck has to be useful within minutes, or they have no reason to switch. Some also want agents kept apart, so linking folders must always be a visible choice.

### What Sneck already has

This is the most useful result of the code review. Several strong ideas are partly built and hard to find.

| Idea | In the code today | Missing |
|---|---|---|
| Project skill sets | `native-profile preview/apply/undo` writes per-project off lists for Claude Code, Gemini CLI and OpenCode, and prepares launch arguments for Codex (`skillsmgr/native_profiles.py`). The Profiles page turns a saved set on | No web screen for the per-project engine. The Profiles page never turns other skills off |
| Why isn't this skill used? | A page with five checks per agent (`skillsmgr/webui/screen-why.js`) | Description quality, which copy wins, name and `paths` rules, files an agent would skip |
| Check before import | Preview lists add, replace or skip (`skillsmgr/archive_plan.py`). Validator and risk scan exist elsewhere | Neither runs on archive import, so a skill with no description imports without comment |
| Update without losing edits | Review, snapshot and commit (`skillsmgr/source_lock.py`). The commit replaces the local copy | A warning naming locally edited files; later, a merge |
| Skill bisect | Reviewed bulk enable and disable (`skillsmgr/batch.py`) | The guided search, and a restore that survives a crash. A bulk change can partly fail today |
| Back up agent folders | Library export only. The app says agent folders need a separate backup | Agent copies, their on/off state and links |
| Rules to skills | Nothing | All of it |

## The workflow around those features

The primary reader is a solo developer who runs two or more agents and keeps copies in several roots. Early teams and open-source authors are secondary test paths: invite them to run read-only audits, and count neither as proof of willingness to pay. The [business model note](64-business-model-and-customer-2026-12-07.md) records zero pilot and paying users on 2026-12-07, and this pass found no pricing conversations. Pricing stays a hypothesis under the kill rules below.

| Step | What the user sees | Guardrail |
|---|---|---|
| 1. Inspect | Per agent: roots searched, copy observed, disable source, duplicates and shadowing, listing-budget exposure, `unknown` where evidence stops | Read-only. No writes, no index creation on the zero state, no invoked claim without consent |
| 2. Preview import | Each entry with a verdict, the field or file behind it, and the fix. Anything that imports today still imports; problems are shown before the user decides | Preview writes nothing. Apply rejects a stale plan |
| 3. Targeted repair | One named copy in one named scope, diff shown, snapshot first, losing copy named | No bulk auto-repair, no silent dedupe, no deletion outside Trash |
| 4. Undo and verify | Preimage restored only if the current file still matches the preview, then a fresh inspection row | Changed destination refuses undo with a clean error, both copies intact |

The smallest useful slice is a check before import. Lead-session probes motivate it: archive import accepted a skill with no description and one with malformed `compatibility` content, while the authoring validator in `skillsmgr/validator.py` reports both. The preview in `Store.import_` (`skillsmgr/store.py` line 1688) already returns a review, rejects a stale plan ID at apply, and completes validation before the first destination change. The candidate adds verdicts to those review entries. Each verdict names the skill, field, rule and fix, and also names host behaviour, such as a description a listing budget will truncate or an `allowed-tools` grant that runs tools without prompting. It starts as information only. Import accepts these skills today (`skillsmgr/archive.py` line 746 checks only that the document parses and the name matches), so refusing them would change the archive contract, could strand a user's own old backup, and needs owner approval.

Proposed, not measured, acceptance checks for that slice: seeded archives with a missing description, a mapping-shaped compatibility value, and an over-length description each yield one named problem with a fix; preview changes zero destination files; every archive that imported before still imports, byte for byte; a destination edit between preview and apply fails as stale. Stop rule: if pilot readers import the flagged skills without noticing the verdict, redesign the preview before considering any block.

Per-agent explanation improves in the same pass, extending `doctor --explain` in `skillsmgr/effective.py` (line 1215). Rows separate four layers: local spec validity, copy observed in the consumer root, native visibility declaration (`skillOverrides`, Codex `[[skills.config]]`, OpenCode permission rules), and listing-budget exposure against the documented host budget. Each row carries an "as documented, host version unverified" label unless the installed version was observed, and OpenCode rows distinguish V1 worktree-bounded search from V2 filesystem-root search. Proposed, not measured: every inventoried skill gets a determinate value or an explicit `unknown` per layer with zero forced guesses, duplicates and symlink aliases count once per consumer, and seeded spec violations flag in the validity layer while still showing as discovered where a host would load them. Neither candidate needs a new command or a schema change. Added review fields are additive output. Any blocking rule needs approval first.

Speed claims follow the same discipline. Lead receipts: warm results improved **26 to 28 percent** on a synthetic 5,000-record fixture across paired runs; slim rows cut bytes by **about 35 percent** at 2,000 records (3,297,321 to 2,130,071 bytes in the progress log); cold results moved about **+5.9 percent** in one comparison and **-0.7 percent** paired wall time for a later parser change against a different baseline. Do not add those figures. Each belongs to a fixture, a cache state, and a baseline, and repo "cold" means an empty in-process cache with the operating system cache warm. A 100-times claim becomes measurable jobs or it does not ship. Proposed, not measured: first usable row at 20,000 synthetic records within twice the 200-record median; full per-agent explanation across eight scopes at 5,000 records; import preview of a 1,000-skill archive with every verdict rendered. Extend `benchmarks/list_perf.py`; report medians with fixture and cache named.

History stays a separate, low-risk experiment. The web UI refresh in `skillsmgr/webui/state.js` awaits scopes, skills, and `/api/history` together, so a slow-but-successful history response delays first paint, while a failing one renders an inline error with retry. Prior app probes simulated that barrier only, at 1 and 5,000 records, with a mocked slow endpoint. The real handler is a capped indexed SQLite query, so a healthy install should feel nothing. The experiment loads history after first paint or on the first Trash and backups visit, keeps the generation guards against stale responses, and preserves the inline error. Judge it on the mocked stall under simulation, promise no real-world speedup, and kill it if a late response can overwrite a newer refresh.

## The feature list, ranked

The ranking weighs four things: independent demand, what agents or rivals already do, how much exists in Sneck, and how bad a mistake would be. Sizes are estimates from reading the code. Dropping an idea is a valid result of testing it.

### For launch

| Rank | Feature | What the user gets | Size | Main risk, and when to stop |
|---|---|---|---|---|
| 1 | **Project skill sets** | "In this project, use only these skills." Preview per agent, apply, undo, and an estimate of the space saved | Medium | Agents differ: Claude Code's setting does not affect plugin skills, and Codex and Command Code need a manual step. Stop if testers cannot tell which agents were changed |
| 2 | **Check before import** | Each skill's problems, scripts, requested permissions and agent support, before anything is added | Small | False alarms. Say "review these lines", never "this skill is safe". Stop if testers do not read it |
| 3 | **Why isn't this skill used?** | One answer per agent with the evidence and a fix, across every agent on the machine | Small to medium | People report the symptom more often than they ask for a tool. Keep it as a page, not the headline |
| 4 | **Update warning** | "You edited these 2 files. Updating replaces them." Shown before the update, with the snapshot named | Small | Few people may edit installed skills. Cheap enough to ship for safety alone |

### After launch

| Rank | Feature | What the user gets | Size | Main risk, and when to stop |
|---|---|---|---|---|
| 5 | **Rules to skills** | Pick sections of `CLAUDE.md`, `AGENTS.md`, Cursor rules or old commands. Sneck says which should stay rules and drafts skills for the rest | Medium | Moving an always-on fact into a skill weakens it. Never convert a whole file automatically |
| 6 | **Skill bisect** | "Something is making my agent worse." Sneck turns skills off by halves until one is left, then restores the starting state | Medium | Agents vary between runs, so one answer can mislead. Repeat checks and accept "not sure". Small tools such as [whobrokemyai](https://github.com/iliyaghobady403-ops/whobrokemyai) already do this, so do not claim to be first |
| 7 | **Back up and move my setup** | Chosen agent folders in one file, with a reviewed restore on the new computer that never overwrites newer work | Large | Secrets, links and Windows paths. Exclude settings and credentials at first. Changes the archive format, so it needs approval |
| 8 | **Pause all skills** | One switch returns an agent to a clean state, with a loud "Paused" label and one-click return | Small once 1 or 6 exists | People forget it is on |
| 9 | **Merge upstream updates** | Keeps local edits and brings in the author's changes, stopping on conflicts | Large | Other tools already offer it, and direct demand is modest. Build only if the update warning fires often |
| 10 | **Shareable set** | Export selected skills as one ordinary Sneck archive | Small | Thin demand outside teams. Never run or enable anything on import without review |

Lower priority, kept from the first loop: project setup review on existing lockfiles, an author's pre-release packet, an evaluation-result viewer, and a redacted support export. Each needs a named user asking for it first. A "what changed since last time" digest and trial periods were tested and dropped because direct demand was thin.

**[NOTE]** Features 1, 6 and 8 share one foundation: record the starting on/off state in a small file, make the change, and guarantee the way back even after a crash. Build that once, first. It also fixes today's gap where a bulk change can stop halfway.

**[?] Proposal, not approved (2026-12-22).** Project skill sets already contains most of that foundation, so pause and bisect should reuse it instead of adding a second record format. `native_profiles.py` saves the settings file before each change, groups the agents changed together, and undoes groups in reverse order; it refuses when the file changed since.

- **Pause** is one group that turns every skill off for the chosen agents. "Resume" is the existing undo. It needs one new thing: a visible "Paused since" label read from the open group, so nobody forgets it.
- **Bisect** is a series of groups. Each step first undoes the previous one, so only one change is ever open and a crash leaves one ordinary Undo. It needs a small session file with the question, the remaining names and each answer ("better", "worse", "not sure"). A "not sure" repeats the step.
- **Limits to accept first:** Codex and Command Code stay manual steps, Claude Code plugin skills are not affected, and Windows cannot write project settings yet.
- **Decide first:** whether pause may write an agent's user settings. Sneck writes only tracked projects today, and a user-level pause would affect every project on the computer. Start with one project.
- **Bulk enable and disable** (`batch.py`) renames library files and can still stop halfway. This proposal does not fix that; it needs its own small record of the starting state.

### The same product from different seats

| Who | Their moment | What helps |
|---|---|---|
| Solo developer with two or more agents | "Codex ignores the skill Claude uses" | Why page, project skill sets |
| Someone with 50 or more skills | "My agent got slower and worse" | Project skill sets, then bisect |
| Newcomer | "Is this a rule, a command or a skill?" | Rules to skills, plain-language checks |
| Cautious downloader | "What does this skill run?" | Check before import |
| Skill author | "Works for me, not for others" | Checks for each agent before release |
| Team lead | "Did everyone get the same version?" | Existing lockfile checks; test demand before adding more |
| Windows user | "The linked folder is just a text file" | Name broken links clearly; test on real Windows |
| Person changing computers | "I am afraid I will miss something" | Back up and move my setup |
| User with strict privacy needs | "Does this send anything?" | Say on the first screen what stays local, and keep it provable |
| Keyboard or screen-reader user | "Can I finish this without a mouse?" | Same keyboard path for preview, apply and undo |

### Launch lessons

- Test the install on clean Linux, macOS and Windows machines. One maintainer's launch write-up is mostly about install failures ([Source](https://initialcommit.com/blog/git-sim-mistakes-and-fixes)), and another shipped without `--help` ([Source](https://dosisod.com/blog/projects/refurb/launch-retrospective.html)).
- Settle the name first. The cost of a rename lasts for years.
- Show one real problem and real screens, not a feature grid.
- Start with Show HN, fix what breaks, and only then consider Product Hunt.
- The first screen should show the agent folders found and how many skills each holds, not an empty table.

### What not to build yet

Deferrals protect the sequence. Cloud sync, a marketplace, and a hosted registry stay out because git transports folders and lockfiles, APM and Tessl serve governed sharing, and Sneck's constraints keep the core local. Whole-app rewrites stay out because the picker carries the Rust experiment under its own gates and the core stays stdlib Python with a no-build-step web UI. Destructive auto-fixes stay out because repair without preview contradicts the workflow. Background watchers stay out for launch because polling spends attention on every machine and can present stale truth as current. New dependency boundaries stay out because shelling to `skills-ref` or adopting vendor authentication imports a lifecycle Sneck would then maintain. Revisit a deferral only when a pilot result names the missing capability in plain words.

Demand tests gate build time. Proposed, not measured: offer the read-only per-agent report to 20 developers using two or more agents, passing at five or more runs or requests and falsifying below two; count divergent duplicates on the same consent-based inventories, passing the drift wedge at six or more machines; present the setup review to 10 team leads at the [business model note](64-business-model-and-customer-2026-12-07.md) audit price, passing at two paid or committed audits. Recheck platform absorption at 30 and 60 days from 2026-12-21: native `.agents/skills` support in Claude Code, or cross-agent management from two major vendors, retires the shared-root wedge and re-ranks the roadmap. Record operating system and setup success for every pilot contact so Windows evidence replaces assumption. Run tests on disposable fixtures under the [pilot kit](25-design-partner-pilot-kit.md) pattern, and update this ranking with each result.

## One scenario pack should try to break the workflow

Build one fixture generator: a disposable home directory with a legacy data root, three agent scopes, and seeded skills. Run the Tuesday cleanup script offline: inspect, preview a broken import, repair one divergent copy, undo, inspect again. Simulate the History delay at 5,000 records, and record wall time, errors shown, and files changed per step. A traceback, a silent overwrite, or a restore into the wrong root fails the pack regardless of the happy path.

| Scenario | Seeded setup | Pass observable | Fail signal |
|---|---|---|---|
| First run, empty, offline | Fresh root, network off | Read-only guidance, no database created, `doctor` unindexed | Any write before consent, or a network call |
| Legacy root only | `jackfield` library, no `sneck` directory | Legacy root used in place, bytes unchanged | Empty `sneck` root shadows the library |
| Same name, three scopes | Divergent bodies in global, Claude Code, Codex roots | Each copy, root, and divergence named, supporting files included | Only `SKILL.md` compared, or a silent canonical winner |
| Symlink alias, duplicate listing | Folders linked into two roots, Desktop-style duplicate listing | Counted once per consumer, alias cause named | Duplicate treated as a distinct skill |
| Native-managed broken copy | Malformed frontmatter in a plugin or managed folder | Read-only row, owning surface named, repair only on Sneck-managed copies | Sneck edits a vendor file or claims the skill loads |
| Disabled in one agent | Declaration disables the skill for one agent | Source cited, skill shown active for other agents | One global disabled verdict for all agents |
| Private, self-granting skill | Broad `allowed-tools`, script present | Preview lists grant and script as consent items | Grant imported silently |
| Slow History, large library | 5,000 records, history delayed by simulation | First row renders from skills data; history loads or retries inline | Blank loading page waits on history |
| Stale preview, partial failure | Destination and archive edited after preview | Apply refuses as stale, zero files changed, fresh preview offered | Partial apply, or undo overwrites the newer edit |
| Consent denied, redacted export | Transcript roots unconsented; secret-shaped string seeded in a description | Usage views empty with consent state named; export holds IDs and hashes only | Usage shown against mismatched consent, or the secret exported |
| Permission and OS failure | Root owned by another user; Windows-style zip quarantine | Clean refusal naming the remedy; import retryable with cause shown | Raw traceback, or a retry loop with no way forward |
| Accessibility | Keyboard only, 400 percent zoom, reduced motion, at 0, 1, and 5,000 records | Full completion by keyboard, visible focus, verdicts reachable | Focus lost after preview, verdicts clipped at zoom |

Two rows carry public evidence. The subtle-duplicate row compares supporting files because drift hid in `references/checklist.md` while `SKILL.md` matched. The stale-preview row covers double-click, refresh, and disconnect: the plan token binds preview to apply, edits invalidate it, and undo refuses a changed preimage. Sneck's import validates before the first destination change, so blocked archives alter nothing. State that promise in preview copy and prove it in the pack, where `asm`'s partial import shows the alternative.

Approval gates from `AGENTS.md` bound every slice here:

| Action | Gate |
|---|---|
| New CLI command or Store method | Ask the owner first |
| SQLite schema or `SCHEMA_VERSION` change | Ask the owner first |
| Deleting or trashing data as product behaviour | Ask the owner first |
| UI framework switch, new runtime dependency, or any locked-constraint deviation | Ask the owner first |
| Publish, tag, push, or announce | Explicit owner confirmation on a clean tagged tree |
| `task.md` or progress log edits for this report | Lead session owns both. This report changes neither |

The workspace counts as user data: fixtures stay disposable, pilot runs need written consent, and any support export contains only approved fields. The web UI binds to 127.0.0.1 and has no login. It rejects cross-origin requests, and on Linux it also checks that the caller is the same user (`skillsmgr/web_security.py`). Any other program running as that user can still reach it. Nobody should forward, tunnel, or publish that port to ease a demo.

## Conclusion

Sneck should launch as the place where a developer controls and understands the skills already on their computer, across agents, without an account. Fix the install path first. Then put the hidden per-project engine on screen, and ship the import check, the "why" page and the update warning beside it. Let real use decide which later feature comes next.

"100 times better" cannot be measured as one number. These can, and none has been measured yet: minutes from install to first useful answer, how many testers fix a real skill problem without help, and how many changes are undone cleanly.
