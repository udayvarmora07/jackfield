# Automatic skill selection: research — 2026-12-17

**Version 1.0.0**

**AI manifest**: Why installed skills go unused, what has been measured about
fixing it, the open-source tools that try, and a measurement on this machine.
Evidence for the per-prompt skill picker proposal. It decides nothing: the
design and any new CLI command still need maintainer approval (AGENTS.md).
Read before designing skill routing, a prompt hook, or a listing-budget change.

## Method

**[NOTE]** Sources read on 2026-12-17: Anthropic and OpenAI documentation and
posts, Claude Code and Codex GitHub issues, nine arXiv papers, five open-source
routers, Reddit threads read in the user's own browser through `browse`
(read-only), Hacker News comments, and the subtitles of the Anthropic talk.
X's search returned no results for these terms, so no X post is relied on.
Secondary write-ups are marked as such. Numbers from a page's summary rather
than its text are marked **[S]**. The local measurements used only this
machine's installed skills and invented prompts; no user prompt was read.

## The claim about Anthropic

**[NOTE]** Anthropic's position is "one general agent plus a library of
skills", not "never build agents". Barry Zhang and Mahesh Murag's talk ([video](https://www.youtube.com/watch?v=CEvIs9y1uog))
says an agent can hold "hundreds or thousands of skills" and pull one in at
runtime, and names, as unfinished work, tooling "to make sure that these agents
are loading and triggering skills at the right time and for the right task".
The January 2026 post ([link](https://claude.com/blog/building-agents-with-skills-equipping-agents-for-specialized-work))
says the team stopped building specialized agents and lists the cost of skills
as depending on a well-written description to trigger. The 22 October 2026
guide ([link](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop))
found a single agent with skills often beat subagent designs, keeps subagents
for parallel work, context bloat, verification and tight permissions, and asks
for skill descriptions "that trigger at the right times".

## Why skills go unused

**[NOTE]** Five causes, each with evidence.

| Cause | Evidence |
|---|---|
| The agent never sees the description | Claude Code's listing budget is 1% of the context window; descriptions are dropped starting with the least-invoked skills ([docs](https://code.claude.com/docs/en/skills)). On this machine: 277 skills listed on 2026-11-27 with 221 name-only; 275 on 2026-12-11 with 234 cut to about 44 characters; 133 today with 87 cut. Codex 0.176.0 and later list **names only** by default ([docs](https://learn.chatgpt.com/docs/build-skills.md), [openai/codex#67374](https://github.com/openai/codex/issues/67374)). This machine runs Codex 0.177.4: `codex debug prompt-input` lists 125 skills and 0 descriptions; with `--disable omit_skill_descriptions`, all 125 have one. Cursor drops descriptions locally and calls `/skill-name` "the only guaranteed trigger today" ([forum](https://forum.cursor.com/t/skill-descriptions-are-truncated-in-initial-agent-context/163761)). |
| The model sees it and does the task itself | [anthropics/claude-code#20986](https://github.com/anthropics/claude-code/issues/20986), [#38588](https://github.com/anthropics/claude-code/issues/38588), [#30387](https://github.com/anthropics/claude-code/issues/30387). Vercel: the skill was never invoked in 56% of eval cases; pass rate equalled no docs at all ([post](https://vercel.com/blog/agents-md-outperforms-skills-in-our-agent-evals)). SkillsBench App. K: invocation of supplied skills ranged 46%–99% by harness; Claude Code with Opus 4.7 68.2% ([paper](https://arxiv.org/html/2602.12670)). A Reddit user: one skill, 16 runs, 0 calls. |
| Descriptions say what, not when | Most common cause found by a directory owner who read about 1,000 skills (r/ClaudeCode). Anthropic best practices: say what and when, third person, key terms ([docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)). |
| Names and descriptions are a weak signal | SkillRouter: hiding the skill body cost 31–44 points of Hit@1 for every retriever; BM25 fell from 31.4% to 0% ([paper](https://arxiv.org/html/2603.22455v2)). Measured on about 80,000 skills, not a personal library. |
| Context the hook depends on can be lost | Some hosts strip descriptions ([#85027](https://github.com/anthropics/claude-code/issues/85027)); a hook-injected hint can be dropped silently in some apps ([#90296](https://github.com/anthropics/claude-code/issues/90296), ZCode). |

**[NOTE]** Asking the agent to "use any skill that fits" does not fix the
first cause: the model cannot match a description it was never shown.

## What has been measured

| Approach | Result | Source |
|---|---|---|
| No hook | 50–55% on 22 straightforward prompts, 4 skills, Sonnet 4.5; about 0% for indirect wording | [Spence, sandbox](https://scottspence.com/posts/measuring-claude-code-skill-activation-with-sandboxed-evals) |
| Generic reminder hook | 50–59%, no better than none | same |
| "Evaluate every skill, then act" hook | 100% on easy prompts; 75% on 24 harder ones, 0 false fires; slower (10.7 s vs 8.7 s) | same; only 4 skills, so the cost at 100+ skills is untested |
| Model pre-picks a skill | 100% on easy prompts; fired on 4 of 5 prompts that needed no skill | same |
| BM25 alone, 581 skills | 17/32 right, silent on 2/6 no-skill prompts | [holstered](https://github.com/tupe12334/holstered) (single labeler, small set) |
| BM25 then a reranker | 25/32, silent on 2/6; a reranker always returns something | same |
| BM25 then a decision model that can answer "none" | 29/32, silent on 6/6; median 915 ms hosted; 26/32 with a local 4B model | same |
| Local embedding hook, lexical fallback | the lexical fallback's 206 hints were followed 3 times, so it was removed | [meta-router](https://github.com/dmmdea/meta-router) |
| BM25 calibrated per skill on 816 labeled examples, 155 skills | F1 0.728, precision 0.585, recall 0.963 | [Bruniaux](https://cc.bruniaux.com/guide/workflows/smart-suggest-routing/) |
| Anthropic tool search (tools, not skills) | Opus 4 49% to 74%; Opus 4.5 79.5% to 88.1% | [Anthropic](https://www.anthropic.com/engineering/advanced-tool-use) |
| Explicit instruction to use the skill | 79% vs 53% default; wording mattered: "explore first, then invoke" beat "you MUST invoke" | Vercel, above |

**[NOTE]** How many skills to show: SkillsBench gains were +18.0 points with
one skill, +19.0 with two or three, +10.1 with four or more **[S]**; very long
skills gained +0.7 **[S]**. SkillRouter's end-to-end success barely changed
from top-1 to top-10, and a wrong top-1 skill scored 0/12 where the right one
scored 12/12 **[S]**. Skills hurt on 13 of 87 SkillsBench tasks.

## Risks a picker must handle

- **Description manipulation.** One added sentence made agents choose an
  adversarial twin in 77.6% of paired trials ([2605.11418](https://arxiv.org/html/2605.11418));
  implicit cues raised selection from 15.2% to 63.5% and passed five LLM
  inspectors 82.9% of the time ([2609.02035](https://arxiv.org/html/2609.02035)).
  A local ranker is just as easy to steer with keyword stuffing.
- **False fires cost more than misses.** A miss leaves today's behaviour; a
  wrong skill spends context and can steer the work (SkillsBench harm cases).
- **Latency and failure.** Hooks run on every prompt; Claude Code's default
  hook timeout is 30 s and a timed-out hook's context is discarded. A picker
  must fail open and silent.
- **Privacy.** A hosted decision model receives the prompt (holstered sends
  the first 500 and last 1,500 characters to OpenRouter).
- **Trust prompts.** Codex skips new or changed hooks until the user trusts
  them in `/hooks`; managed hooks are trusted by policy ([docs](https://learn.chatgpt.com/docs/hooks.md)).

## Hook support per agent

| Agent | Per-prompt event | Adds context | Notes |
|---|---|---|---|
| Claude Code (2.1.346 here) | `UserPromptSubmit` | `additionalContext`, 10,000 characters | default timeout 30 s; failure is non-blocking unless `onFailure: block` |
| Codex (0.177.4 here) | `UserPromptSubmit` | `additionalContext`, about 2,500 tokens by default | `~/.codex/hooks.json` or `[hooks]` in `config.toml`; trust step; 600 s default timeout |
| Gemini CLI | `BeforeAgent` | `additionalContext` for this turn | 60 s default timeout; being replaced by Antigravity |
| OpenCode | plugin events | not confirmed | the plugins page lists no events; holstered and ocean do not wire it |
| Cursor, Windsurf, Amp | prompt hooks allow or block only | no | holstered README |

## Open-source routers

| Project | Method | Agents | License, activity |
|---|---|---|---|
| [holstered](https://github.com/tupe12334/holstered) | BM25 top 20, then a hosted or local decision model picks one or none; injects the whole SKILL.md (8 KB cap) | Claude Code, Codex, Gemini CLI, Hermes, Cline | MIT, Rust, active Dec 2026 |
| [meta-router](https://github.com/dmmdea/meta-router) | local embeddings with a cosine gate, silent when the embedder is down | Claude Code | Apache-2.0, Go; needs a local embedding server |
| [skill-advisor](https://github.com/DEEP-CONTENT/skill-advisor) | local BGE-small embeddings, optional `claude -p` judge; hashed telemetry | Claude Code | MIT, Python |
| ocean ([PR #327](https://github.com/amoree-code/ocean/pull/327)) | BM25 with normalized IDF, phrase and name boosts, project-signal tie-break, silent when two candidates tie; once per skill per session | Claude, Codex, Qwen, Gemini | inside a larger product |
| ccc-node ([PR #2648](https://github.com/jinwon-int/ccc-node/pull/2648)) | BM25 plus IDF-coverage gate, synonyms; logs suggested vs used | Claude, Codex | inside a larger product; 274 skills, 17 used in 30 days |

## Measured on this machine

**[NOTE]** Throwaway code in the session scratchpad, not in the repository.
74 enabled personal Claude Code skills; 50 invented prompts that never name a
skill (36 with an accepted answer, 14 that need none). One labeler; labels
written before the first run.

| Local ranking (BM25, 0.13 ms per prompt) | Right first | In top 3 | In top 5 | Right with zero false fires |
|---|---|---|---|---|
| Name and description | 19/36 | 25/36 | 31/36 | 14 right, 7 wrong, 15 silent |
| Name, description and body | 22/36 | 23/36 | 26/36 | 19 right, 7 wrong, 10 silent |

**[NOTE]** Indexing the body helped the first pick and hurt the top 5 here,
unlike SkillRouter; long bodies about related topics drowned short ones. No
single score cut-off separated "no skill" prompts from real ones: the cut-off
that silenced all 14 also silenced 10–15 of the 36. Simple keyword ranking
finds the right skill in a short list far more often than it puts it first.

**[NOTE]** Live test, same day: `claude -p` (Sonnet 5.5, Claude Code
2.1.346, the real 133-skill listing) in an empty folder, up to 5 turns, no
saved session. 22 prompts drawn with a fixed seed (16 with an answer, 6
without), one run each per arm, about $0.15 of subscription usage per run.

| Arm | Hook adds | Right skill loaded | Wrong skill loaded | Skill on a no-skill prompt |
|---|---|---|---|---|
| None | nothing | 1/16 | 0 | 0/6 |
| Soft list | top 5 by keyword score with descriptions, "use one if it clearly matches, otherwise ignore" | 2/16 | 0 | 0/6 |
| Direct | "The installed skill `X` matches this request. Load it with the Skill tool before you start", top keyword match, no cut-off | 9/16 | 0 | 0/6 |

**[NOTE]** The soft list held the right skill for 14 of 16 prompts and still
changed almost nothing. This agrees with meta-router (3 of 206 lexical hints
followed). In the direct arm the top match was right 9 times. The agent
followed 7 of those 9 and none of the 13 wrong or unneeded instructions
("yes", "what time is it in Tokyo"). Twice it rejected a wrong instruction
and loaded the right skill itself. So the agent filtered the wrong
instructions itself, and the picker's ranking capped how many prompts it
could get right.

**[?]** Limits: one run per prompt, one model, one labeler, invented
prompts, an empty folder (agents often stopped to ask for the missing file,
which lowers every arm), and wording of a single hint. Treat it as a
direction. Before building, repeat with three runs, a real project folder,
Haiku and Opus, and prompts taken (with consent) from real sessions.

## Which language for the hook

**[NOTE]** Same throwaway picker written four times: read the hook JSON, split
the prompt, look words up in a memory-mapped index with precomputed weights,
print the top skill. All versions gave identical output on all 50 prompts, at
74 skills and at 592 (the 74 copied eight times). i5-1135G7, Linux; medians
of 500 process runs (Python 100–150), range over repeated passes.

| Version | Ranking only, 74 skills | Ranking only, 592 | Full hook run, 74 | Full hook run, 592 | Binary |
|---|---|---|---|---|---|
| Zig 0.17.1 (musl) | 13–15 µs | 132 µs | 125–134 µs | 340–343 µs | 110 KB |
| C++20 (musl) | 13 µs | not run | 161–170 µs | not run | 222 KB |
| C++20 (static glibc) | 14–15 µs | 140–144 µs | 220–230 µs | 468–469 µs | 854 KB |
| Rust 1.100 (musl) | 18 µs | not run | 194–197 µs | not run | 427 KB |
| Rust 1.100 (static glibc) | 16–17 µs | 164–173 µs | 243–256 µs | 509–521 µs | 1.2 MB |
| Python 3.12 `-I -S` | 1,220–1,250 µs | about 8,000 µs | 9,100–9,300 µs | 16,400–17,000 µs | none |

**[NOTE]** `/bin/true` alone takes about 275 µs, so starting a process costs
more than ranking in every native version. Running through `sh -c` adds about
0.4 ms. `sneck --help` takes about 230 ms, so the hook must not go through the
existing CLI. The Python version searches the index linearly; a better one
would mostly save the ranking part, not the roughly 8 ms of startup.

**[NOTE]** Rust, C++ and Zig differ by less than 0.1 ms per prompt, against
model turns of 10 s and more. That difference should not decide the language.
Rust checks memory safety at compile time, which matters for code that reads
untrusted prompt and skill text on every message. Zig is pre-1.0: the test
file needed three fixes to compile, one because 0.17 removed `@cImport`.

**[NOTE]** The maintainer asked about [Blood](https://github.com/anomalyco/blood)
(Anomaly, MIT): a compiled systems language with no `unsafe`. As of 2026-12-17
it cannot be used here. The repository holds a README, licence and issue
template; its README says the compiler and standard library source "drops next
week", and blood-lang.org has no docs page. Only finished tools (`bgrep`,
`bfd`, `bdu`, `bjq`, `bawk`) are available, with their makers' own benchmark
figures. It was therefore not timed. A picker with a fixed contract (index
file plus hook JSON in, one line out) could be rewritten in Blood later and
checked against the same 50 prompts and timing harness.

**[?]** A native helper changes how Sneck ships: today it is one pure-Python
wheel with no build step (locked constraints 3 and 4). It would need a build
per operating system and processor, checksums, the SBOM and, on macOS and
Windows, signing. A Python fallback keeps Sneck working where no helper is
shipped. Not measured: Windows, macOS, and a cold file cache.

## What this means for Sneck

**[NOTE]** Proposals only. Each new command or stored setting needs approval.

1. **Report the real cause first.** `doctor --hygiene` estimates the Claude
   listing from the `claude-code` scope only and said "within budget" today
   (74 skills, about 32,300 of 40,000 characters) while the delivered list
   held 133 skills with 87 descriptions cut. It does not count bundled,
   plugin or project skills. The Codex section reads the user root and does
   not report that 0.176.0+ omits every description by default.
2. **A per-prompt picker** fits the existing "Why didn't it run?" and G3
   routing-trace work in @docs/60-ai-features-research-loop-2026-11-22.md.
3. **Speak plainly, rank well, let the agent refuse.** The live test favours
   one direct, named recommendation over a soft list; the ranking quality,
   not the agent, limited the result. A cheap local ranker plus a firm
   one-line instruction is the simplest thing that worked here.
4. **Codex now needs this most.** Since 0.176.0 it sees names only, so even
   the soft "the model reads descriptions" route is closed there unless the
   user sets `omit_skill_descriptions = false`.
5. **Measure before claiming.** The usage parsers already read transcripts;
   logging suggested-versus-used, as ccc-node does, is what shows whether a
   picker helps.
