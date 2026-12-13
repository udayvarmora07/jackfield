# Grok Build and Antigravity: where skills load now — 2026-12-13

**Version 1.0.0**

**AI manifest**: Dated, cited facts about two agents that changed: Cursor, now Grok Build, and Gemini CLI, being replaced by Antigravity. Covers the folders each one reads, which same-name copy wins, and what its maker does not say. It updates the Cursor and Gemini rows of @docs/34-agent-skill-loading-research-2026-11-07.md. It ends with what the maintainer decided and what the app does now.

## Method

**[NOTE]** Every page below was fetched on 2026-12-13 from the maker's own site. One source is a file that the `grok` terminal app installs on this computer, and it is older than the pages; its row says so. Nothing was tested by running an agent. "Not stated" means the pages read here do not say, and the app must not guess.

## What changed

**[SPEC]**

| Before | Now | Since | Source |
|---|---|---|---|
| Cursor, the app | Grok Build, the desktop app. The maker says the core app experience is unchanged | 2026-11-30 | [grok.com news](https://grok.com/news/cursor-is-now-grok-build) |
| Grok Build in the terminal (`grok`) | The same terminal app, now running a version of Cursor's agent harness. `cursor-agent` is called the legacy CLI | 2026-11-30 | same, and [Customize](https://docs.grok.com/build/agents-window/customize-cursor) |
| Gemini CLI, for free, Pro and Ultra users | Antigravity CLI; Gemini CLI stopped serving these users | 2026-06-18 | [Google developers blog](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/) |
| Gemini CLI, for Code Assist Standard and Enterprise licences and paid API keys | Still works. The home page now says access lasts "during the transition window" and gives no end date | — | same, and [geminicli.com](https://geminicli.com) |

**[NOTE]** Gemini CLI is still being released: v0.73.0 came out on 2026-12-08 ([repository](https://github.com/google-gemini/gemini-cli/releases)).

## Grok Build (formerly Cursor)

**[SPEC]** The app and the terminal read different folders.

| Folder | App (Agents Window) | Terminal (`grok`) |
|---|---|---|
| `~/.cursor/skills`, project `.cursor/skills` | Yes | Yes by default, for compatibility; can be turned off |
| `~/.agents/skills` | Yes | Yes |
| project `.agents/skills` | Yes | Yes, per the installed guide only |
| `~/.claude/skills`, project `.claude/skills` | Yes, for compatibility | Yes by default, for compatibility; can be turned off |
| `~/.codex/skills`, project `.codex/skills` | Yes, for compatibility | Not stated |
| `~/.grok/skills`, project `.grok/skills` | Not listed | Yes |

Sources: [app skills](https://docs.grok.com/build/agents-window/skills), [terminal skills](https://docs.grok.com/build/features/skills-plugins-marketplaces), [settings reference](https://docs.grok.com/build/settings/reference) (`GROK_CURSOR_SKILLS_ENABLED`, `GROK_CLAUDE_SKILLS_ENABLED`, `[compat.cursor]`, `[compat.claude]`), and the guide installed with `grok` 1.0.40 of 2026-09-20 (`~/.grok/docs/user-guide/08-skills.md`).

**[SPEC]** The app searches its skill folders recursively, and also finds `.cursor/skills` and `.agents/skills` in subfolders of a project. Those nested skills apply only to files below them.

**[SPEC]** Which copy wins:

- App: not stated. The current page still gives no same-name order, so `doctor --explain cursor` must keep saying so.
- Terminal: the installed guide says current folder, then repository, then home, and a higher place replaces a lower one. The current web page gives no order. The guide is older than the 2026-11-30 change, so this order is not confirmed for today's version.

**[?]** The makers' pages disagree. The app page says `~/.agents/skills` is the only folder both sides read. The settings page says the terminal also scans `.cursor` and Claude skill folders by default.

**[?]** Not stated: whether the desktop app will ever read `~/.grok/skills`, and whether `~/.cursor/skills` will be renamed.

## Antigravity

**[SPEC]** The app, the terminal (`agy`) and the IDE share one personal folder.

| Folder | App | Terminal (`agy`) | IDE |
|---|---|---|---|
| `~/.gemini/config/skills` | Yes | Yes | Yes |
| project `.agents/skills`, and parent folders up to the repository root | Yes | Yes | Project folder yes |
| `~/.agents/skills` | Yes, since v2.36.0 (2026-11-27) | Yes, since v1.5.16 (2026-11-24) | Not stated |
| `~/.gemini/skills` | No | Yes | Not stated |
| `~/.gemini/antigravity-cli/skills` | No | Yes | Not stated |
| `~/.gemini/antigravity/skills` | Not listed | Not listed | Yes, as a legacy folder |
| project `.gemini/skills` | Not listed | No: the skills must be moved to `.agents/skills` | Not listed |

Sources: [skills](https://antigravity.google/docs/skills), [customization discovery](https://antigravity.google/docs/customization-discovery), [changelog](https://antigravity.google/docs/changelog), [moving from Gemini CLI](https://antigravity.google/docs/cli/gcli-migration).

**[SPEC]** Antigravity looks one level deep: `skills/<name>/SKILL.md`. A skill inside a category folder is skipped unless a `skills.json` file names it. `skills.json` can also add other folders or hide skills, so a folder scan alone cannot prove what loads. Plugin skills are named `<plugin>:<skill>` and do not clash.

**[SPEC]** Which copy wins, highest first:

1. Terminal only: `~/.gemini/antigravity-cli/skills` and `~/.gemini/skills`. Their order between each other is not stated.
2. A personal folder inside the repository, when `.gemini/config.json` sets one up.
3. The project's `.agents/skills`.
4. `~/.gemini/config/skills`.
5. Built-in skills.

**[?]** `~/.agents/skills` loses to the copies in `~/.gemini`, per the changelog. Its place against the project and the built-in skills is not stated. The discovery page does not mention this folder at all.

**[?]** For the `.agents/skills` folders between the project folder and the repository root, the page does not say which one wins.

## Gemini CLI

**[SPEC]** The folders and the order are unchanged: built-in, extension, home, project, from lowest to highest. At the same level, `.agents/skills` beats `.gemini/skills` ([source](https://geminicli.com/docs/cli/skills/)).

**[NOTE]** docs/34 already recorded the same-level rule, but the `gemini` row in `skillsmgr/effective.py` said no order was recorded and reported a tie. Corrected on 2026-12-13: each level is now two steps, `.agents/skills` first.

## What the app does now

**[NOTE]** The maintainer answered "Yes, do all three" on 2026-12-13 to the first three items below. Item 4 is the correction described under Gemini CLI.

**[SPEC]**

1. Cursor is shown as "Grok Build". "formerly Cursor" shows in What to track, in the column's menu, in `sneck scopes` and in `doctor --explain cursor`. The scope id `cursor` and the folder `~/.cursor/skills` are unchanged.
2. Gemini is shown as "Gemini CLI". The scope id `gemini` is unchanged.
3. Antigravity has its own column, "Antigravity", scope id `antigravity`, for `~/.gemini/config/skills`. It appears only when that folder exists, one folder deep.
4. For Gemini CLI, `.agents/skills` wins over `.gemini/skills` at the same level.

**[SPEC]** `doctor --explain antigravity` names a winner only where the order above is documented. It says `ambiguous` when the project's `.agents/skills` and `~/.agents/skills` both hold the skill and `~/.gemini/config/skills` does not, and when the terminal would use a copy the app does not read.

**[SPEC]** No file is moved or deleted. Tracking choices, Trash, snapshots and pins are stored by scope id, so those made under `cursor` and `gemini` keep working (`tests/test_agent_renames.py`). Someone who had already added `~/.gemini/config/skills` as a custom agent keeps that column, its Trash and its snapshots, and the built-in column stays out until they remove theirs. A custom agent already named Grok Build, Gemini CLI or Antigravity does not block saving.

## Not covered

**[NOTE]**

- `~/.grok/skills` has no column. The Grok Build notes in `doctor --explain cursor` say it is not read. It can be added as a custom agent.
- Until the official agent icons are wired in for every agent, Antigravity shows the neutral custom-agent mark.
- `doctor --explain cursor` searches project subfolders for `.cursor/skills` but not for nested `.agents/skills`, which the Grok Build app also reads.
- What to track says Antigravity also reads Gemini CLI's folder. That is true for its terminal only; the list has no way to say so yet.
- Antigravity's `skills.json` files, its parent-folder search and the IDE's older `~/.gemini/antigravity/skills` folder are not read.
