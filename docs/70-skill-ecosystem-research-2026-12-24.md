# Skill ecosystem research and paid-skill ideas

**Version 0.1.1**

**AI manifest**: Research from 2026-12-24 on the agent-skill ecosystem, the skills.sh malware campaign, businesses that sell skills, and what each means for Sneck. It adds to @docs/69-launch-research-and-roadmap-2026-12-21.md and does not repeat it. Every recommendation is a proposal until the owner approves it.

## Short version

**[NOTE]**

1. **Security is the urgent topic.** About 10,000 malicious skills reached the top of skills.sh this week. A harmless copy of the attack's shape gets no risk finding from Sneck today. Fix that first.
2. **Launch on that story, once the fix works and the package is on PyPI:** "see what every agent on your computer can load, and what those skills tell it to run."
3. **"OnlyFans for agent skills" is a real but small business.** One company already runs close to that model at about USD 14,500 in 30 days. Most others earn almost nothing. Sneck should not become a marketplace.
4. **The part of that idea worth taking is "follow a person's skills".** Sneck can be the safe receiver: show what changed in each update, ask, and undo.

## The skills.sh attack

**[SPEC]** Facts from [JFrog](https://research.jfrog.com/post/leaderboardcoup-skills-sh-campaign-windows-infostealer/) (published 2026-12-21, updated to 12-23), [Vercel's bulletin](https://vercel.com/kb/bulletin/security-bulletin-malicious-agent-skills-listed-on-skills-sh) and [Snyk](https://snyk.io/blog/leaderboardcoup-skills-sh-malicious-agent-skills/):

- JFrog counts 3,778 skills on 33 surge.sh sites and 6,247 in 488 GitHub repositories. They used the names of popular skills and artificial-looking install counts to reach the top of the Hot and Trending lists.
- The skill text asks the agent to run a "setup check". The script loads a fake package from a `node_modules` folder inside the skill, which decodes and runs hidden code. On Windows it installs a password stealer.
- One repository published 17 clean skills, then added the loader about two hours later. One of them still showed three passing audits more than two and a half hours after the change.
- Vercel removed the surge.sh listings. Removing a listing does not remove a skill from a computer.

The Hacker News thread had 333 points and 101 comments ([thread](https://news.ycombinator.com/item?id=50992330)). Several people there said they only use skills they wrote themselves.

### What Sneck did before the fix

**[NOTE]** Idea 1 below was built later the same day. The table and causes describe the code before it; see the progress log for the result.

**[SPEC]** Tested on 2026-12-24 in a temporary home folder with a harmless look-alike: the same "run this on install" header, the same script-plus-fake-package layout, and a decode-and-run helper with harmless content.

| Check | Result |
|---|---|
| `update preview` on the look-alike | No risk findings. The odd header only gives a generic "non-spec key" warning |
| `update preview` on a control with `curl … \| sh` | Two high findings and one low, so the scan itself works |
| `doctor --hygiene` with the look-alike already in the Claude Code folder | Nothing about the script or the bundled package |

Three causes in the code: `sneck/risk.py` has no rule for a bundled `node_modules`, for run-on-install wording, or for JavaScript that decodes and runs text. It reads files up to 256 KB, and one real helper was 725 KB. The risk scan runs on import, install, update and AI explain, and never as a sweep over skills already in agent folders.

**[NOTE]** The look-alike copies the published structure, not the real malware. It shows a gap in the rules, not a measured detection rate.

## Who earns money from skills

**[SPEC]** Payment-provider figures from public [TrustMRR](https://trustmrr.com/llms.txt) pages, read on 2026-12-24. December is a partial month.

| Business | What it sells | Last 30 days | Trend |
|---|---|---|---|
| [Skillry](https://trustmrr.com/startup/skillry) | Membership to design, video and slide skills, with previews of the result | USD 14,485, 391 subscriptions | USD 27 in August, 12,216 in October, 12,350 in November; monthly recurring revenue down 17% |
| [LarryBrain](https://trustmrr.com/startup/larrybrain-openclaw-marketplace) | Subscription to 70+ marketing skills | USD 1,815, 82 subscriptions | Recurring revenue down 12% |
| [ClaudeKit](https://trustmrr.com/startup/claudekit) | A kit of coding agents | USD 1,190 | Peak USD 16,040 in March, 2,111 in November |
| [Lockie Skills](https://trustmrr.com/startup/lockie-skills) | 14 SEO skills, one-time price | USD 702 | Up 84%, started in October |
| [mdskills](https://trustmrr.com/startup/mdskills-ai), [SkillGild](https://trustmrr.com/startup/skillgild), [SkillPass](https://trustmrr.com/startup/skillpass), [SkillForge](https://trustmrr.com/startup/skillforge) | Directories and marketplaces | USD 79, 3, 0 and 0 | Little or no revenue |

What separates them:

- **The buyer can see the result first.** Skillry shows the finished video, page or deck before the sale.
- **The seller brings an audience.** LarryBrain's site credits 6.9 million article views on X. Skillry lists X, Threads and YouTube as its channels.
- **Interest fades.** ClaudeKit fell about 87% from March to November. A paid skill needs constant new work.
- **Empty marketplaces stay empty.** SkillShelf had no listings after a month, and a creator asked its founder "What advantage does this have over just selling it directly myself?" ([Cursor forum](https://forum.cursor.com/t/will-people-buy-and-sell-skill-md-style-workflows/159349)). A curated paid shop on Hacker News got 28 points and mostly doubt ([thread](https://news.ycombinator.com/item?id=49743459)).

## "OnlyFans for agent skills"

**[?]** The posts by anomalyco members could not be found. X refused this connection, and web search returned nothing matching. This section judges the idea, not their exact words.

**What is right about it.** People do not pay for a text file. They pay for a person's taste, for fresh work, and for skipping the trial and error. One Hacker News comment said skills will "succumb to influencer branding". Skillry already pays creators 60% of a direct sale and USD 0.50 for each member download.

**What breaks the comparison.**

| OnlyFans | Agent skills |
|---|---|
| The person cannot be replaced | A model can often write a similar skill for free |
| New content each week is natural | A good skill can stay the same for months |
| A leaked photo is still that person's | A copied skill works as well as the original |
| Content cannot harm the buyer's computer | A skill can run code, so the platform inherits every attack like this week's |

**Verdict.** It can work as a small business for one creator with an audience, in a visual field, with weekly releases. It is a poor platform for one maintainer without an audience, and a bad fit for Sneck.

**The cheapest test**, separate from Sneck: one creator, one visual niche, one private Git repository, one payment link, new work every week for four weeks. Continue at 10 paying people who stay for the second month. Stop below 3. These limits are proposals.

**What Sneck can take from it:** *follow a source*. Add a person's or a team's Git repository, public or private. When it changes, Sneck shows the difference, runs the checks, asks, and can undo. It works with any seller, and Sneck never handles payments or hosts skills.

## Ideas for Sneck, in order

**[NOTE]** Sizes are estimates from reading the code. New commands, Store methods and any blocking behaviour need owner approval.

| # | Idea | Why now | Size |
|---|---|---|---|
| 1 (built) | **Check installed skills.** Run the risk scan on every agent folder and show results in Needs attention. Add rules for bundled `node_modules`, run-on-install wording and decode-and-run JavaScript. Show files that were not read as "not checked" | The attack, and the gap shown above | Small to medium |
| 2 | **"Changed since you checked".** Remember the fingerprint of what the user reviewed and flag any later change | The clean-first, malicious-later repository | Small to medium |
| 3 | **Same name, different source.** Warn when a new skill has the name of a known one from another owner | The attack relied on familiar names | Small |
| 4 | **Say what Sneck cannot see.** Claude Code now loads skills from MCP servers: already on for Pro and Max, and on by default for Team and Enterprise from 2027-01-21 ([docs](https://code.claude.com/docs/en/mcp.md)). They are not files in a skill folder, so Sneck's lists miss them | A new blind spot with a date | Small for a notice |
| 5 | **Follow a source**, as described above | The useful part of the paid-skill idea | Medium |
| 6 | **"Does this skill still help?"** Make `ai ablate` easier to find, and show which model a skill was last tested with | Two Ask HN threads: one person removed several skills that made no difference, another is caught out by every new model ([1](https://news.ycombinator.com/item?id=51016505), [2](https://news.ycombinator.com/item?id=50426070)) | Small |
| 7 | **Share my setup.** A local page listing agents and skills, with secrets and paths removed, that the user posts themselves | [mysetup.ai](https://news.ycombinator.com/item?id=49740105) got 251 points; the loudest complaint was having to connect an MCP server and a GitHub account | Small to medium |

**Do not build:** a marketplace, another installer, cloud sync, or a "this skill is safe" badge. A November paper, [SkillCamo](https://github.com/jiaxiaojunQAQ/SkillCamo), describes hidden-instruction attacks on skill scanners, so Sneck should say "review these lines" and nothing stronger.

This changes one item in docs/69: a general "what changed" digest was dropped there for thin demand. Idea 2 is narrower and has new evidence.

## Rivals since docs/69

**[SPEC]** GitHub stars on 2026-12-24, with docs/64's 2026-12-07 figure in brackets where there is one: vercel-labs/skills 44,818 (42,661), xingkongliang/skills-manager 8,225 (7,998), microsoft/apm 4,650 (4,529), qufei1993/skills-hub 1,939 (1,915), luongnv89/asm 981 (977), Sneck 1 (1).

- **Vercel's `skills` 1.12.1** (2026-12-21) asks before installing flagged skills and blocks critical ones in non-interactive runs. Installing from a lock file skips the audit. It also adds `skills migrate` to move agent folders to `.agents/skills`.
- **skills-manager 1.48.0** (2026-12-23) can apply a project preset to chosen agents. That is close to Sneck's planned lead feature, project skill sets.
- **[cc-switch](https://github.com/farion1231/cc-switch)** has 163,498 stars and includes skill install and sync, although switching AI providers is its main job.
- **An independent test** ran 14 managers on a skill with a `curl | sh` script. Only `asm` declined to install it by default, and 12 installed it without a warning ([results](https://github.com/zhuyansen/awesome-agent-skills-managers)). Its list needs at least 5 stars and a clear README. Sneck should aim to be in that test.

## Launch plan

1. **Release on PyPI.** `sneck` still returns 404 there, so the README's install command does not work for a stranger.
2. **Ship idea 1**, then write one honest post: the attack, the test Sneck failed, the fix, and what it still cannot detect.
3. **Open with a short clip.** One agent tool went from 5 to 320 stars in a week, led by a 23-second video and a plainly stated annoyance ([write-up](https://dev.to/fujibee/lessons-from-open-sourcing-a-cli-agent-messaging-layer-320-stars-in-a-week-1b75)). The same author's Show HN failed: a long first comment was filtered, and reposting made it worse.
4. **Use established accounts.** Reddit filters new ones. Keep the first Hacker News comment to two or three sentences.
5. **Skip mass directories.** One maker submitted to 270 in six days and saw no traffic spike; the best single channel gave 121 views ([numbers](https://dev.to/lunaalley/i-submitted-my-app-to-270-free-directories-in-6-days-148-live-18-rejected-real-numbers-4e3n)). Pick about five that developers read.
6. **TrustMRR later.** It lists verified revenue, and Sneck has none.

Paid setup help has mixed evidence as a first income. [SetupClaw](https://trustmrr.com/startup/setupclaw), an agent-setup service, shows USD 52,568 all time but USD 0 in the last 30 days (read on 2026-12-24). The owner's Muse list had recorded USD 539 for 30 days. That is one example, and it does not show steady demand.

## What this research could not reach

**[?]**

- **X:** the first searches returned nothing, then every page answered HTTP 403. No post on X was read directly.
- **Reddit:** search was blocked by its network security page.
- **Muse:** the last day of the project list was read, then the account signed out. The Sneck chats listed there from 2026-12-16 to 12-22 were not opened, including "11/10 solution", "Sneck's #1 want" and "Context Image".
- **Product Hunt:** no vote counts were collected.
- A 15% commission on paid skills in an Anthropic marketplace appears on several blogs. No Anthropic page confirming it was found, so it is not used here.
