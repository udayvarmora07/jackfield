# Business Model and Customer — 2026-12-07

**Version 1.0.0**

**AI manifest**: Who Jackfield is for, what it is for, and how it could make money, refreshed on 2026-12-07. It builds on @docs/27-monetization-five-pass-analysis-2026-10-30.md and @docs/29-user-demand-and-competitor-analysis-2026-11-06.md and keeps the 2026-11-20 decisions recorded in docs/27. Proposals only: nothing here is approved, and every price and revenue figure is a target to test, not a forecast.

## Status and authority

**[NOTE]** This is strategy, not a decision. It changes no code, CLI command,
Store method or schema. Where it differs from docs/14 or docs/27, those
documents and the 2026-11-20 decisions stand until the maintainer chooses.

## 1. The starting position, measured

**[SPEC]** Measured on 2026-12-07 through the GitHub API and pypistats:

| Signal | Jackfield | Reference |
|---|---|---|
| GitHub stars | 1 | xingkongliang/skills-manager 7,998; vercel-labs/skills 42,661; microsoft/apm 4,529; qufei1993/skills-hub 1,915; luongnv89/asm 977 |
| PyPI downloads, all time (`skill-control-plane`, without mirrors) | about 300 | — |
| Commits / docs | 692 commits; 63 numbered docs before this one | — |
| Real pilot participants or paying users | 0 (pilot rehearsed only on synthetic fixtures) | The 8k-star leader is funded by a tip jar |

**[NOTE]** The bottleneck is distribution and customer contact, not features.
The 2026-11-20 decision to start a services pilot has not yet reached a real
participant; time since then went to AI features and the redesign.

## 2. Who it is for

| Segment | Pain | Pays? | Alternatives | Verdict |
|---|---|---|---|---|
| Solo developer, one agent | Low | No | Native on/off switches in Claude, Codex, Gemini | Out |
| Solo developer, 2–4 agents | High | Rarely | About five free MIT tools | Free user and distribution |
| Tech lead or platform engineer of a 5–50 developer team using 2+ agents | High: drift across machines, unknown loading, no review, no undo | Yes, team budget (Tessl Team is USD 100/month) | Anthropic admin provisioning covers Claude only; Tessl is a registry, not local evidence | **Buyer** |
| Agencies and consultants setting up agents for clients | High | Yes, billed to the client | None found | Second buyer |
| Enterprise | High | High | Anthropic, Tessl, AIR (USD 50M) | Out: crowded |
| Skill authors and sellers | Medium | Some | Marketplaces | Later, through CI |
| Non-programmers | — | — | — | Out |

**[NOTE]** The user is a developer running more than one coding agent and gets
the tool free. The buyer is whoever owns a team's agent setup.

## 3. What it is for

**[NOTE]** Positioning sentence to test: *every agent, on every machine, loads
the right skills — and you can prove it and undo it.* It covers four jobs:

1. **Does it load?** Silent skips, listing budget, wrong folder, native off switches.
2. **Is it the same everywhere?** Drift between agents and between machines.
3. **Is it safe?** Review before update; advisory risk findings.
4. **Can I undo it?** Snapshots, trash, backups.

"Skill manager" alone is a commodity: at least eight free tools exist.

## 4. Revenue models compared

| Model | Fit | Time to first USD | Verdict |
|---|---|---|---|
| Donations / GitHub Sponsors | Low; the leader shows it barely pays | Fast, tiny | Add the button, expect little |
| Paid Pro for individuals | Poor; free alternatives, MIT forkable | Slow | Reject |
| Marketplace or skill packs | Poor; free supply is commoditised | — | Reject |
| Security scanning | Poor; funded vendors own it | — | Reject; integrate scanners as advisory sources |
| A. Setup audit (service) | Strong; doctor, tokens, risk and hygiene already compute most of it | Weeks | **Start here** (matches the 2026-11-20 decision) |
| B. Skill CI GitHub Action on a team's skills repository | Strong; teams already pay for CI; paywalls nothing local | 1–3 months | **First recurring product** |
| C. Team drift report / shared profiles | Good | 3–6 months | Only after customers ask |
| Hosted SaaS with accounts | Medium; heavy for one maintainer, breaks "no account" | 6+ months | Later, maybe never |
| Custom skills for companies | Good demand, services | Weeks | Fallback if A fails |

**[NOTE]** Recommended shape: free MIT tool for adoption, paid service for the
first income, Skill CI as the recurring product. Paid parts are what
companies need (CI on private repositories, team reports), not local features.

### Prices to test

| Offer | Starting price to test |
|---|---|
| Solo setup audit | USD 149–299 |
| Team setup audit (up to 15 developers) | USD 1,500–3,500 |
| Skill CI, private repositories | USD 49–99 per organisation per month; free for public |
| Team drift report | USD 8–15 per active developer per month |

## 5. Changes ranked by revenue impact

**[NOTE]** Proposals. Items marked *approval* touch AGENTS.md judgment boundaries.

**Now — remove adoption friction**

1. Publish the next release on PyPI as `jackfield` so the documented command
   installs (release publishing needs the maintainer).
2. A shareable Skill Health Report (one HTML or Markdown file built from
   `doctor`, `tokens` and `validate` output). It is the audit deliverable and
   the shareable artefact. *Approval* if it needs a new command or flag.
3. A 60-second demo and a one-command try-it path at the top of the README.

**Next — the money product**

4. Skill CI GitHub Action in a separate repository, calling existing JSON
   output and posting a PR comment. Needs no change here unless a new flag is
   wanted (*approval*).
5. Cross-machine team drift report: each machine exports a fingerprint, then
   compare. *Approval* (new surface).

**Trust work already in place or pending**

6. Native off switches: `skillsmgr/native_state.py` now reads Claude Code,
   Codex, OpenCode and Gemini settings read-only, closing the docs/29 §1
   item 3 gap. Keep it current as agents change.
7. The `.agents/skills` explanation and bridge (claude-code #31005, 447
   thumbs-up in docs/29) remains the largest single demand signal.

**Pause** — further AI features, redesign polish and new internal research
docs until there are real users; none brings a user or a payment.

## 6. Scenarios

| Scenario | Likelihood (judgement) | Response |
|---|---|---|
| Anthropic or OpenAI ship cross-agent management | Medium; a single aggregator reports a Claude plugin-management screen for Team plans, Claude only [?] | Stay vendor-neutral; services survive absorption |
| Skills replaced by plugins or packages | Medium | Sell agent-setup health, not skill management |
| The free tool is copied | Certain (MIT) | Acceptable; the moat is reports, reputation and customers |
| Nobody buys audits | Medium | Day-30 kill rule below |
| Buyers want MCP and AGENTS.md too | High | Out of scope per 2026-11-20; revisit if two audit customers ask |
| It works | — | Audits produce public write-ups that bring the next audits and define Skill CI |

## 7. Next 30 days and kill rules

1. Ship the PyPI rename and the Health Report.
2. Reach 50 developers who run 2+ agents (r/ClaudeAI, r/ClaudeCode, r/cursor,
   Hacker News, vercel-labs/skills and claude-code #31005 threads). First five
   audits free, then USD 149.
3. One launch post, for example "Show HN: see which of your agent skills never load".
4. **Day 30:** fewer than 3 paid audits after 50 qualified conversations → switch
   to custom skills for agencies.
5. **Day 90:** two or more teams ask for the same check → build Skill CI, and
   only that.

**[NOTE]** A first-year target of USD 5–10K a month, mostly services, is a
target to test. No buyer has been asked to pay; every price above is untested.

## Sources

- [Tessl pricing](https://tessl.io/pricing); [Toolradar on Tessl](https://toolradar.com/tools/tessl)
- [Anthropic: organization skills and directory](https://claude.com/blog/organization-skills-and-directory); [Introducing Agent Skills](https://www.anthropic.com/news/skills)
- [Claude plugin management for Team plans (aggregator, unconfirmed)](https://digestai.news/story/anthropic-adds-claude-plugins-management-to-team-plans-and-expands-aut)
- Comparable managers: [asm](https://github.com/luongnv89/asm), [ericmaster/skills-manager](https://github.com/ericmaster/skills-manager), [skillsmanager.dev](https://skillsmanager.dev/), [JetBrains Agent Skills Manager](https://plugins.jetbrains.com/plugin/29975-agent-skills-manager)
- [Open-source monetization models (DEV)](https://dev.to/whoffagents/how-to-monetize-an-open-source-project-freemium-open-core-and-license-gating-4il6); [free AI coding tool to five-figure MRR (Indie Hackers)](https://www.indiehackers.com/post/xRJqBpXUMxlHQQ01axeK)
- Earlier evidence: docs/27 and docs/29. Star and download counts: GitHub API and pypistats, 2026-12-07.
