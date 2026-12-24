# Skills market, X and future research

**Version 0.6.0**

**AI manifest**: Second research pass of 2026-12-24. It reads the sources @docs/70-skill-ecosystem-research-2026-12-24.md could not reach (X, Reddit, Product Hunt, the Muse project list), answers the "OnlyFans for agent skills" question with sales history, looks at where skills are heading, and re-ranks ideas for Sneck. Every recommendation is a proposal until the owner approves it. No product code changed.

## Short version

**[NOTE]**

1. **"OnlyFans for skills" was a joke, but it already exists.** Capafy has creator pages, followers, subscriptions and skills whose files stay hidden. A few sellers do very well. In a random sample of 300 of its listings, 264 show no sales.
2. **Sneck should not become a marketplace.** It should be where a person sees, reviews and undoes what sellers, vendors and plugins put on their computer.
3. **The loudest user need is cleaning up, not malware.** Claude Code's creator tells people to delete their skills every six months and see what happens. Videos about that have far more views than videos about this week's attack.
4. **Best next step: a clean-slate trial.** Turn every skill off, work for a week, bring back only what was missed. Sneck has most of the parts, and none of the 334 skill tools whose documentation was searched describes one, as far as a keyword search can show.
5. **Skills are leaving the skill folder.** They also arrive inside plugins and from MCP servers, so a tool that only lists folders shows less of the truth each month.

## The post

**[SPEC]** Juliana Ardila, Chief of Staff at OpenCode/Anomaly, posted ["onlyfans but for skill files"](https://x.com/juliana_ardila3/status/2135156711103357168) on 2026-12-22. It had 59 likes, 4 replies and about 1,815 views when read.

- To "Isn't that gumroad", the answer was "haha anomaly team skill files, I should have specified".
- The next day: ["there is demand"](https://x.com/juliana_ardila3/status/2135513349836415059), linking a teammate being asked to "just gimme the skill file".
- The background is people asking the team which skill makes its launch videos. The team's own answer is that there is none: ["vanilla opencode + trying hard"](https://x.com/thdxr/status/2133569436355600390).

**[NOTE]** So this is an in-joke and not a product plan. One post with 59 likes does not prove a market.

## Does selling skills work?

### Sales history

**[SPEC]** Monthly revenue from TrustMRR's public pages, read 2026-12-24. December is incomplete, so November is the last full month.

| Business | What it sells | Best month | November | Change |
|---|---|---|---|---|
| [Skillry](https://trustmrr.com/startup/skillry) | Skill library, membership | $12,350 (Nov) | $12,350 | Started in August; flat since October |
| [Claw Mart](https://trustmrr.com/startup/claw-mart) | Paid personas and skills | $107,721 (Mar) | $1,408 | −99% |
| [ClaudeKit](https://trustmrr.com/startup/claudekit) | Skill and agent pack | $16,040 (Mar) | $2,111 | −87% |
| [LarryBrain](https://trustmrr.com/startup/larrybrain-openclaw-marketplace) | Skill marketplace, subscription | $7,475 (Mar) | $1,877 | −75% |
| [AgentsKit](https://trustmrr.com/startup/claudethings), formerly ClaudeThings | Agent and skill pack | $1,183 (Aug) | $588 | −50% |

- The founders of Skillry, LarryBrain and Claw Mart have about 68,000, 51,000 and 21,000 X followers. Audience came first.
- Among 581 developer tools in an [open census of TrustMRR](https://github.com/mifanr/trustmrr-research) (2026-09-04), 57% earned nothing in 30 days and 9% earned USD 1,000 or more.
- **[?]** These businesses chose to list themselves, so the table is not a fair sample of all sellers.

### What kind of business earns

**[SPEC]** TrustMRR's 30-day figures for 326 agent-related businesses, sorted by keywords in their descriptions (2026-12-24). A few snapshots are stale, so treat the shares as rough.

| What it sells | Businesses | Earning nothing | USD 1,000 or more |
|---|---|---|---|
| Data or tools that agents call (MCP, API) | 18 | 44% | 28% |
| An agent that does a job | 121 | 64% | 9% |
| Skill, prompt or template files | 70 | 60% | 7% |
| Hosting or setting up agents | 78 | 68% | 6% |
| Tools around coding agents | 39 | 69% | 5% |

**[NOTE]** Sneck is in the last row. That supports keeping it free and treating paid work as a later, separate question. The first group is small, but it fits the pattern: people pay for access and results more than for files.

### What a creator would earn

**[SPEC]** Skillry opened [creator payouts](https://skillry.dev/creators) on 2026-12-10, only for people who bought its Founding Lifetime plan. Creators keep 60% of net direct sales at $4.90 to $12.90 per skill, or get $0.50 per eligible member download. Each monthly subscriber counts for at most 6 paid downloads a month.

**[NOTE]** That caps the download pool at $3 per subscriber per month. With the 391 subscriptions TrustMRR shows, that is at most $1,173 a month shared by all creators, before Founding Lifetime members are counted. It is pocket money, not a living.

### Capafy: the closest thing to the idea

**[SPEC]** [Capafy](https://capafy.ai) launched in May 2026. A skill runs on its servers, so the buyer gets the result and never the file. Creators have profiles and followers, set a weekly, monthly, hourly or one-time price, and pay a [20% platform fee](https://capafy.ai/publisher-agreement). Read on 2026-12-24:

- The top listing, a short-video maker, shows "80.5k sold" at $12.50 a month. The next paid one shows 12.7k.
- Its sitemap lists 5,724 pages. In a random sample of 300, **264 show 0 sold**, 10 show 10 or more, and none reached 100.
- "Sold" also appears on free listings, so it does not mean paid sales. No verified revenue was found.
- The best sellers make videos, colouring books and games. They sell a finished result with the AI model cost included, not advice for a coding agent.

### The version that works for one person

**[SPEC]** Two people already run the useful form of this idea:

| Person | Free | Paid |
|---|---|---|
| [Emil Kowalski](https://x.com/emilkowalski) | [Skills repository](https://github.com/emilkowalski/skills), 67,656 stars | [AI for UI](https://aiforui.dev), $399 one-time, with 26 course-only skills. The page says 6,000+ people have taken it |
| [Matt Pocock](https://x.com/mattpocockuk) | [Skills repository](https://github.com/mattpocock/skills), 356,121 stars | [AI Hero](https://www.aihero.dev) courses and live groups. The page says 13,500+ trained in groups |

**[NOTE]** Enrolment numbers are the sellers' own. Prices paid varied, so do not multiply them into revenue. Both sell learning, taste and updates, with skills as one part of the package.

### Verdict

**[NOTE]** As a platform: do not build it. Capafy already has the hosted, hidden-file version, and most of its sellers sell nothing. For plain files, a copy works as well as the original, and free versions of "turn a person into a skill" already have [41,000 stars](https://github.com/alchaincyf/nuwa-skill), and every store needs both known sellers and buyers.

As one person's business: it can work, in this order.

1. Pick one area where the result can be seen, such as launch videos or interface design.
2. Give away one to three skills and show finished work every week.
3. Sell the judgement: a course, live feedback or a membership with updates.
4. If the skill makes a finished thing, sell the result as a hosted service. Serving skills over MCP lets the seller stop access when payment stops. The model still reads the text, so it can still be copied.

A cheap test before building anything: ask three known makers to agree to sell, then get 20 people to pay in advance. If either fails within a month, stop. These two numbers are a judgement, not research.

Sneck's part is the buyer's side. A paid pack has to be installed, and later replaced by a newer version. For an unpacked folder, `update preview NAME --from DIR` can already show what a new version changes before it replaces the old one. No seller page read here offers that.

## Where skills are heading

**[SPEC]** What has already changed:

- **Skills come from servers.** [Skills over MCP](https://modelcontextprotocol.io/seps/2640-skills-extension) is final, and [Claude Code](https://code.claude.com/docs/en/mcp.md) loads such skills from version 2.1.331. The server either gives a fingerprint per file or marks the content "dynamic", which means it can change without any check. Codex does not support it yet ([request](https://github.com/openai/codex/issues/48000)).
- **Skills come inside plugins.** [Agent Plugins](https://agent-plugins.org/) is a shared format whose steering group has people from Amazon, Cursor, Microsoft, OpenAI and Vercel. One folder holds `plugin.json`, `skills/`, `mcp.json` and `hooks.json`. Claude Code documents its own `.claude-plugin/plugin.json`; no Anthropic support for the shared format was found.
- **Skills come with the tool they describe.** [packslip](https://jdx.dev/posts/2026-09-05-introducing-packslip/) ships a skill that matches the installed version of a program.
- **Rules are becoming enforced.** [ratchet](https://github.com/itsthecsguy/ratchet) turns written guardrails into checks at tool-call time and gained 610 stars in under four weeks.

**[NOTE]** Forecast for 2027. This is opinion:

- Skills that only tell a model what it already knows will die. A [Reddit post saying so](https://www.reddit.com/comments/1uhed8x) has 936 points. What stays useful is private procedure, personal taste, fresh facts and checks.
- Stores for general skills will be squeezed between free repositories and the agent makers' own directories.
- "Which folder is it in" will matter less. "What can this agent load right now, who sent it, and did it change since I agreed" will matter more. That question is Sneck's best long-term position, because no agent maker will answer it for its rivals.
- **What would prove this wrong:** agent makers adding one shared, trustworthy review screen, or most users keeping only skills they wrote themselves.

## What users ask for

### Cleaning up

**[SPEC]**

- Boris Cherny, who created Claude Code, advised people to delete their `CLAUDE.md`, skills and hooks every six months and see what the model does ([quoted here](https://x.com/rohanpaul_ai/status/2096117661172384137)). The [interview](https://www.youtube.com/watch?v=qyPCVqFUyDo) has about 418,000 views, and ["I Deleted All My Claude Skills... And Claude Got Smarter"](https://www.youtube.com/watch?v=XNQBCRcwXV4) about 143,000. Eight videos found about the skills.sh attack had between 1 and 193 views, though they are only days old.
- [Garry Tan](https://x.com/garrytan/status/2118920030243139596) removed a skill because the newer model did better without it.
- A [study of 307 failures caused by skills](https://arxiv.org/abs/2608.11888) found that a skill that looks relevant can still make an agent do worse.
- [Uber](https://www.uber.com/us/en/blog/optimizing-ubers-agent-skills/) went from 1 shared skill to more than 5,000 in a year. It removes skills in tests to see whether they help. One data skill clearly did: without it, tool errors were six times as high. So deleting everything for good is also wrong.
- Claude Code has [`/skill-doctor`](https://code.claude.com/docs/en/skills.md), which shows cost and use. It covers Claude Code only.

### Other needs

**[SPEC]**

- [Ask HN: How do you manage skills files?](https://news.ycombinator.com/item?id=49589914) (320 points, 299 comments). A keyword count over the comments found versions and updates in 31, sharing with a team in 29, a personal Git repository in 23, measuring in 18, context size in 16 and security in 8. This is a rough count.
- The [Reddit thread on pointless skills](https://www.reddit.com/comments/1uhed8x) complains about "You are an expert with 20 years of experience" files. One reply: "A good skill should be a scar, not a resume." In a [check of 10,000 popular repositories](https://dev.to/reporails/state-of-ai-instruction-quality-files-with-persona-lines-score-lower-3dff), instruction files with a "You are a" line scored 6.6 of 10 against 7.7 for the rest. The scorer is the author's own tool, and it does not prove the line causes harm.
- Matt Pocock's skills now come as a plugin and as copied files. His README says installing both [gives you every skill twice](https://dev.to/speccoding/npx-skills-add-mattpocockskills-installs-39-skills-not-the-plugins-27-we-ran-it-in-an-empty-4o8p).
- OpenCode users want [malformed skills reported](https://github.com/sst/opencode/issues/66716) instead of silently dropped. Codex users report [missing skills](https://github.com/openai/codex/issues/62715).

## The GitHub field

**[SPEC]** A count on 2026-12-24 over 35 topics and 20 searches found 17,285 different repositories, 9,432 of them with "skill" in the name, description or topics. They were sorted by keywords, so groups overlap and include false matches.

| What it does | Repositories | Median stars | 100+ stars | Started since 15 October |
|---|---|---|---|---|
| Manage or sync | 1,792 | 3 | 206 | 501 |
| Scan or secure | 994 | 3 | 120 | 361 |
| Test or evaluate | 738 | 6 | 123 | 244 |
| Registry or market | 718 | 5 | 131 | 163 |
| Check quality | 506 | 2 | 50 | 207 |
| Improve automatically | 344 | 37 | 113 | 68 |
| Package or lock | 292 | 1 | 7 | 77 |
| Usage or clean-up | 119 | 3 | 11 | 39 |

**[NOTE]** Managing and scanning are crowded, and most new entries stay unnoticed. Clean-up is the smallest group although it has the most public attention. Many of the fastest new repositories of December make something visual, such as 3D, video or animation.

### What 334 skill tools offer

**[SPEC]** The documentation of 1,103 repositories was downloaded and searched. 334 of them are tools that manage, install, check or scan skills for known agents. The shares come from keyword matches, so they are rough. The five rarest rows were read one by one, and the counts given are the real ones.

| Feature | Tools |
|---|---|
| Works with several agents | 73% |
| Turn a skill on or off | 46% |
| Undo or restore | 45% |
| Find duplicates or shadowed skills | 38% |
| Desktop app or web page | 37% |
| Lock file or pinned version | 35% |
| Security scan | 26% |
| Show changes before an update | 19% |
| Find unused skills | 12% |
| Test with and without a skill | 10% |
| Read the shared `plugin.json` format | 8 mention it |
| Notice a change after approval or install | 4 clear cases |
| Explain which agent will not load a skill, and why | 1 clear case, [NVIDIA SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) |
| Handle skills served over MCP | 1 mentions it |
| Turn everything off for a trial | 0 |

**[NOTE]** Sneck's most unusual existing feature is `doctor --explain`, which says why a skill does or does not load. It deserves a bigger place in the README and the demo than scanning or syncing.

### What users of those tools vote for

**[SPEC]** From 3,394 issues in 142 repositories, 1,206 are about skills or plugins and date from March 2026 or later.

- [Claude Code should read `.agents/skills`](https://github.com/anthropics/claude-code/issues/31005) and AGENTS.md: 549 votes, still open. Claude Code now reads AGENTS.md, but its skills page does not mention the shared folder. DHH calls the refusal ["so petty"](https://x.com/dhh/status/2084623526820970543).
- [Restore all skills from a lock file](https://github.com/vercel-labs/skills/issues/549): 50 votes, open.
- [Turn skills on and off](https://github.com/vercel-labs/skills/issues/634) in Vercel's installer: 27 votes, open.
- Security has the most separate issues (131 in 52 repositories) but only 31 votes. Many come from the projects themselves.

### Real installs, not stars

**[SPEC]** Measured on 2026-12-24. npm counts include automated runs and mirrors, so they are not people. Desktop counts are GitHub release downloads, including repeat downloads for updates.

| Tool | Kind | Downloads |
|---|---|---|
| [skills-manager](https://github.com/xingkongliang/skills-manager) | Desktop app | 227,022 over 96 releases |
| [skill-buddy](https://github.com/konnga/skill-buddy) | Desktop app | 2,178 over 17 releases |
| [skill-flow](https://github.com/VintLin/skill-flow) | Desktop app | 1,706 over 79 releases |
| [skillkit](https://github.com/robotbird/skillkit) | Desktop app | 743 over 19 releases |
| [skills-hub](https://github.com/liuxingqitd/skills-hub) | Desktop app | 489 over 12 releases |
| [agnix](https://github.com/agent-sh/agnix) | Linter | npm: 28,287 in July, 190,576 in November |
| `claude-code-lint` | Linter | npm: 20,758 in July, 64,086 in November |
| `skill-check` | Linter | npm: 99,493 in July, 88,970 in November |

- Among the desktop apps checked, one has almost all the downloads. Being another skill manager is a weak position.
- agnix has 530 stars but is growing through automated use: GitHub code search finds it in 125 workflow files. A check that runs on every change is used without anyone remembering to open it.
- npm's own search returned 503 skill packages, with a median of 625 downloads a month. The VS Code marketplace returned 146 skill extensions, with a median of 186 installs.
- [Skills Janitor](https://github.com/khendzel/skills-janitor) (167 stars) cleans up skills by swiping. Product Hunt lists it at #4 for its day, and search results say its maker has moved it to maintenance mode. A fun clean-up launch gets attention, but that alone did not keep it going.

### The wider agent field

**[SPEC]** The same census of 17,285 repositories, grouped by keywords. Groups overlap. "New" means created since 2026-10-15.

| Group | Repositories | With 1,000+ stars | New | New ones that reached 100 stars |
|---|---|---|---|---|
| Orchestrating many agents | 1,993 | 170 | 613 | 9% |
| Agent harnesses | 1,616 | 147 | 497 | 9% |
| Memory and knowledge | 1,555 | 112 | 429 | 8% |
| Permissions and sandboxes | 1,323 | 47 | 478 | 5% |
| Hooks | 1,182 | 33 | 395 | 2% |
| Agent settings and dotfiles | 1,015 | 22 | 324 | 2% |
| MCP gateways and managers | 936 | 31 | 330 | 2% |
| Control from a phone or remotely | 208 | 25 | 86 | 20% |

**[NOTE]** Star counts can be bought, so read these as attention only. Settings tools, Sneck's nearest group, rarely get noticed on their own. A launch needs a result people can see, not "manage your setup".

- One-source setup tools are a busy group: [caliber](https://github.com/caliber-labs/ai-setup) (1,332 stars), [mcptoon](https://github.com/activeing123/mcptoon) (453), [anywhere-agents](https://github.com/yzhao062/anywhere-agents) (302), [kasetto](https://github.com/pivoshenko/kasetto) (225) and [agentsync](https://github.com/spxrogers/agentsync) (45). Codex also has its own import from other agents. Sneck should not compete on moving settings.
- [driftlint](https://github.com/alifurkangokce/driftlint) (60 stars) checks instruction files against the code, the closest match to idea 3.

### What replies on X add

**[SPEC]** Replies under five posts were read on 2026-12-24. X shows only some of them, so these are examples, not a count.

- Under DHH's post, people already know the symlink workaround and still object to needing it.
- Under [Cherny's advice to delete skills](https://x.com/rohanpaul_ai/status/2096117661172384137), several people refuse ("No way I'm deleting that"). That supports pausing with a way back over deleting.
- Under [Addy Osmani's clean-up tip](https://x.com/addyosmani/status/2086871426653356066) and [a post on stale memory](https://x.com/kunchenguid/status/2067728608584675465), people ask for saved memories to be checked too. That could extend idea 3 later.
- [skillkill](https://github.com/vltansky/skillkill) (3 stars), found in those replies, moves unused skills to an undoable quarantine. It picks skills by past use. It does not start from an empty setup.

### Out-of-date instruction files

- [An October study](https://arxiv.org/abs/2610.30571) made 40 projects whose instruction file disagreed with the code. In 320 runs, agents without a fix followed the file in 90.1% of choices. One sentence giving the code priority raised choices that follow the code from 4.2% to 91.4%.
- [A November study](https://arxiv.org/abs/2611.09802) followed three real stale instructions over 732 runs and describes them as a cost added to every later session.
- [A December study](https://arxiv.org/abs/2612.33355) of 1,608 runs is more cautious: its main test found no significant difference between a stale line in AGENTS.md and one in a code comment.

**[SPEC]** Tested on 2026-12-24 with a temporary home: `ai conflicts --project` found all three planted errors (a missing test file, npm script and make target) and called no model.

### Claude Code mods

**[SPEC]** [Mods](https://code.claude.com/docs/en/plugins/mods/overview.md) are plugins made of event handlers. The documentation says a mod runs with the user's permissions, can read files and secrets, and that processes it starts run outside the sandbox. A search of Sneck's Python code found no mention of mods. A plugin installed for its skills can therefore bring code that Sneck does not show.

## Rivals docs/70 did not cover

**[SPEC]**

- **[Skillbox](https://skillbox.so)** is the closest. It follows GitHub and GitLab sources, shows changes, ties approval to exact content and scans with Cisco's scanner. It is free for 3 devices, then £6.99 a month, or £12.99 per team member.
- **[Tencent teamai-cli](https://github.com/Tencent/teamai-cli)**, about 6,100 stars: team skills, rules and MCP settings in one Git repository.
- **[niksi](https://github.com/osrim/niksi)**, 8 stars: scan, changes on update, an audit of installed skills and a lock file.
- **[drskill](https://github.com/dbreunig/drskill)**, 99 stars, is the closest to Sneck's checks. It covers plugin skills, skills loaded twice, broken links, MCP servers and use from session logs, and it hides a finding until the skill changes. It also checks the shared plugin format. It never edits a skill, and it is command line only.
- **[loadout](https://github.com/migsilva89/loadout)** (111, Mac app), **[skillreaper](https://github.com/thousandflowers/skillreaper)** (71) and **[skilldiet](https://github.com/codegobrrrr9/skilldiet)** (2) show how often skills fire; the last two park unused ones and can restore them. **[toolport](https://github.com/btsouth/toolport)** (252) and **[cross-code-organizer](https://github.com/mcpware/cross-code-organizer)** (398) cover settings across agents.
- **[capshelf](https://github.com/genged/capshelf)**, 22 stars: pinned skill versions per project.

**[NOTE]** Sneck is free, open source and local, and it explains why a skill does not load; Skillbox's pages showed no such explanation. Skillbox's site offers a Mac download. **[?]** Its full agent list and whether it works without an account were not checked. "Approve and see changes" alone no longer sets it apart.

## Ideas for Sneck, re-ranked

**[NOTE]** Sizes are estimates. New commands, Store methods and any blocking behaviour need owner approval. Ideas marked (70) come from docs/70; its idea 1, checking installed skills, is built.

| # | Idea | Why now | Size |
|---|---|---|---|
| 1 | **Clean-slate trial.** One guided flow: pause all skills in a project, note the date, and after a week show what was missed. Bring back chosen skills, archive the rest, undo at any time | The advice above is popular but asks people to delete. Sneck already has pause and resume, usage reports, archive and `ai ablate`. Gaps: plugin skills are not paused, and Codex and Command Code need a manual step | Medium |
| 2 | **"Claude can't see these."** Built 2026-12-24. On the web page, list skills that sit only in the shared `.agents/skills` folder, with a button that copies them for Claude Code and can be undone | The most-voted request found, and [DHH's complaint](https://x.com/dhh/status/2084623526820970543) about it has 6,176 likes and 393,870 views. Sneck already detects this, but only in `doctor --hygiene`, and `sync` already does the copy | Small |
| 3 | **Out-of-date instruction lines.** Built 2026-12-24, after cutting false alarms (see the progress log). Show lines in CLAUDE.md and AGENTS.md that name a missing file, script or make target on the Needs attention page | Three studies in this document. [A post about the first one](https://x.com/LimestoneHQ/status/2119808229236699466), with a prompt that finds stale lines, has 285,227 views and 3,340 bookmarks, twice its likes. `ai conflicts` already finds these without a model, but only there and on the AI page; `doctor --hygiene` does not show them | Small |
| 4 | **Installed twice, and what came with it.** Name the plugin's mods as well as its hooks. Say when a plugin and a folder give one agent the same skill. Show the plugin's hooks and MCP servers. Read the shared `plugin.json` | Tested today with a made-up plugin: Sneck counted both copies in the total but gave no warning, and never mentioned the plugin's hook, which runs a command | Small to medium |
| 5 | **"Changed since you checked"** (70, idea 2) | The attack changed clean skills later. Skillbox, niksi and drskill do this, and MCP approval is tied to exact content | Small to medium |
| 6 | **Say what Sneck cannot see** (70, idea 4). A notice that skills from MCP servers are not listed, then later their origin and "fixed" or "dynamic" | Now live in Claude and Claude Code | Small for the notice |
| 7 | **Same name, different source** (70, idea 3) | The MCP specification also treats this as impersonation | Small |
| 8 | **Filler check.** Point at lines such as "You are an expert with 20 years of experience", then offer `ai ablate` to test whether removing them matters | The Reddit thread and the persona-line data. A code search found a filler check for descriptions and none for the body | Small |
| 9 | **Update a bought or downloaded pack.** A web page flow for several skills over the existing one-skill preview, with undo | Paid courses ship 26 or more skills and update them | Medium |
| 10 | **Project skill versions kept in Git** | Team sharing was the second most common topic on Hacker News; Uber and teamai-cli keep skills in a Git repository | Medium to large |
| 11 | **Ready-made check for repositories.** A GitHub Action and a pre-commit hook that run `validate` and the out-of-date line check. The README already shows how to lint in CI by hand | agnix's growth above. It also gives teams a reason to meet Sneck | Small to medium. Build after idea 3 |

Moved down: **Follow a source** (70, idea 5), because Skillbox already does it well. Idea 9 covers the same need without a background service.

**Do not build:** a marketplace, payments, a creator directory, cloud sync or a "safe" badge.

## Launch

**[SPEC]** Of 346 Show HN posts since September 2025 with skill or AGENTS.md wording in the title, the median got 2 points and 21 got 10 or more. For the 72 about managing, scanning, packaging or selling, the median was also 2, and 4 reached 10. The search index may miss some posts. One [guide](https://business.daily.dev/resources/hacker-news-marketing-developer-tools-show-hn-launch-day-sustained-coverage/) gives 2 points as the median for all Show HN posts, so skill tools do no worse than others. The best one showed a finished thing: [skills that build complete Godot games](https://news.ycombinator.com/item?id=47400868), 337 points.

**[NOTE]**

- Do not launch as "a manager for skills". There are about 1,800 of those.
- Small launch directories bring little: on DevHunt, of eight products matching "skills", seven had 1 vote and one had 6.
- Hacker News since June: the top stories in this area were Claude Code reading AGENTS.md (741 points) and malicious skills (334 and 379 points). News about agent files travels further than tools for them.
- Launch with an experiment: "I turned off all 207 of my skills for a week. Here are the ones I missed." The owner has 207 different skill folders, so this can be real. Publish the numbers whatever they show.
- Keep the security finding as the second story: "Here is what the skills on my computer can run."
- The best small launch in the tools group, a [linter where every rule quotes the docs](https://news.ycombinator.com/item?id=50889337) (34 points), won on evidence. Sneck's checks already link to sources, so show that.
- Ask to be included in the [independent manager test](https://github.com/zhuyansen/awesome-agent-skills-managers). In October, 12 of 14 tools installed a `curl | sh` skill with no warning. Run the same test on Sneck privately first.
- The package must be on PyPI before any of this.

## Corrections to docs/70

**[SPEC]**

- SkillPass is a tool for employee handover reports, not a seller of agent skills. Leave it out of the revenue table.
- X, Reddit, Product Hunt and the Muse list have now been read, within the limits below.
- God of Prompt's TrustMRR page shows USD 22,836 for 30 days but nothing for the last six months. Do not quote that figure as current.

## Limits

**[NOTE]**

- X's own search returned nothing for this account, even for the single word "skills" in the owner's Chrome, and was also broken through agent-reach. X was read through about 20 profiles, single posts, and about 26 rounds of a web search limited to x.com, some in Chinese and Japanese. The last rounds mostly returned posts and tools already seen. Quotes from posts are secondhand where the post quotes someone else. Useful posts were certainly missed.
- YouTube limited transcript requests, so videos were judged by title and views only.
- Reddit limited requests. Search returned about seven posts per query.
- The Muse thread's list has 1,465 projects and 336 ideas. All were searched; 227 mention skills, MCP or coding agents, and mostly carry founder-claimed numbers. The verified earners there sell results, data access or hosting. Other Muse chats were not opened.
- `browse` 0.5.1 drove the owner's Chrome from its command line, reading only. It opened X posts and their replies. Version 0.5.0 of this document wrongly said it could not be used. `agent-desktop` 1.3.1 works, but no source needed a desktop app.
- `trustmrr-mcp` needs a TrustMRR account and an API key, so public pages were read directly.
- BetaList, DevHunt, V2EX and Bilibili were read, and Indie Hackers through web search. They added no skill business with proven income. Peerlist, AlternativeTo and There's An AI For That showed a bot check, which was not bypassed. Uneed and Fazier search pages did not open.
- GitHub search returns at most 1,000 results per query, and this count stopped at 700 per topic. The documentation of 1,103 projects was searched by program; only a few dozen were read by eye, and a keyword search can miss a feature described in other words.
- Capafy's sample was read from public pages once. New listings naturally have fewer sales.
- The plugin test used a temporary home folder and one example. Idea sizes come from reading code, not from a design.
