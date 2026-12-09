# Jackfield — UX review (round 3)

**Date:** 2026-12-09 · **Reviewed:** `main` at `368c46e` (all fixes from rounds 1–2 and the 9 Dec decisions are in),
served by `python3 -m skillsmgr webui` on a throwaway home with fixture skills: Claude Code, Codex, shared folder and
one project folder; one split skill (`tdd`), one unreadable skill (`broken-one`), one very long description
(`long-one`). A **local mock AI service** (an OpenAI-compatible endpoint on 127.0.0.1 that always answers
`{"ok": true}`) was connected in Settings, so the AI flows that round 2 could not exercise were walked with a service
connected. No real skill folder was touched.

**Reviewed as:** a developer who keeps skills in more than one coding agent (the primary user in `ux-brief.md`).
**Jobs walked:** the benchmark task (find `code-review`, turn it off for Codex only, at phone size); fix a split skill
(Needs attention); fix an unreadable skill; connect an AI service and test it; Shorten with AI from a skill page;
close the AI panel with the keyboard; where things live in Advanced and Settings.

**Builds on** [round 2](docs/redesign-build/ux-review.md) (findings 1–21, all fixed or decided; the round 2 text is in git
at `934b7cc`). Numbering continues from 22.

## Summary

- **0 blockers · 3 major · 7 minor. All ten fixed and confirmed by the maintainer on 2026-12-09 ("Looks good"). What a person still has to check is under "Not covered".**
- **Most important:** a skill that can't be read can't be fixed in the app, and nothing says why. Edit and Edit with AI
  are disabled with no reason, and the how-to dialog says to "repair the first lines by hand" without saying what the
  lines should be (22).
- **Working well, leave alone:** the benchmark task takes 5 taps at phone size and ends with a plain bottom sheet
  ("The file is renamed so the agent skips it. Nothing is deleted, and you can undo it.") then an Undo bar; fixing a
  split skill shows a line-level comparison and says "Fixed tdd." with Undo; the connection test says exactly what
  happened ("Connection test passed · mock-model · 20 tokens in."); the AI panel shows what will be sent before it
  sends; Escape closes the AI panel and puts focus back on the button; no text failed WCAG AA contrast in the AI panel
  or the skill page (dark); load was 248 ms with CLS 0.

## Problems

| # | Problem | Where | Severity | Evidence | Proposed fix | Size | Found in | Decision | Status |
|---|---|---|---|---|---|---|---|---|---|
| 22 | A skill that can't be read can't be fixed in the app, and nothing says why. | Skill page of an unreadable copy; its "Show me how" dialog | Major | Open `broken-one` (its `SKILL.md` has no front matter). **Edit** and **Edit with AI** are disabled with no title or hidden reason. "Show me how" says "Replace it with a working copy, or repair the first lines by hand." and gives a path, but not what is wrong ("no `---` header") or what the lines should look like. The file's text is shown on the page. | Say why Edit is off ("This copy can't be read, so it can't be edited here") and show a three-line example header in "Show me how"; or let Edit open the raw text for an unreadable copy. | Small (wording) / medium (raw edit) | Pass 1 | fix now | checked |
| 23 | An unreadable copy says "No description yet." | Skill page, `broken-one` | Minor | The line under the title reads "No description yet." and the next line says "Claude Code's file can't be read". The description isn't missing, it's unknown (principle 1: say "unknown"). | Show "Description unknown: the file can't be read." when the copy is unreadable. | Small | Pass 2 (clarity) | fix now | checked |
| 24 | Opening the edit link of an unreadable skill gives a blank page. | `#/skills/broken-one/edit` (typed or bookmarked) | Minor | The page shows "Editing broken-one" and "Back to the skill" and nothing else. The UI never links there (Edit is disabled), so it needs a bookmark or a typed address. | Redirect to the skill page with the reason from 22, or show it inline. | Small | Pass 2 (failure) | fix now | checked |
| 25 | Shorten with AI opens with the skill chosen but its primary button disabled, and doesn't say why. | Skill page → Shorten with AI panel (probably every panel that asks for an exact copy) | Major | From `long-one`'s page the panel shows Scope "Claude Code" and Skill "long-one" already chosen, but **Physical copy** reads "Choose exact path…". **Check what will be sent** stays disabled (no title, no `aria-describedby`). Choosing the only path in the list enables it. "Physical copy", "Choose exact path" and "Disabled copies are included" are not words the user has. | Pre-select the copy the page is about (or the only candidate); when a choice is still needed, say so next to the disabled button; rename "Physical copy" to "Folder". | Small | Pass 1 | fix now | checked |
| 26 | When the AI answer can't be used, pressing Send looks like nothing happened. | Shorten with AI panel (with a connected service) | Major | The mock answers `{"ok": true}`. Press **Send and prepare proposal** twice: the screen does not change. The error (`role="alert"`, "model returned no proposed body") is 545px above the visible part of the panel, which is scrolled to the button; the network log shows two `502` answers. The wording is internal. | Put the message beside the Send button (or scroll it into view and move focus there) and say it in the app's voice: "The AI service answered, but not with a shorter skill. Nothing was changed. Try again, or choose a stronger model in Settings." | Small–medium | Pass 2 (failure and recovery) | fix now | checked |
| 27 | The tool sidebar still lists the 14 AI tool pages that Advanced says no longer need visiting. | "All tools" sidebar on Settings and every tool page | Minor | Advanced says "They sit next to what they help, so you don't have to come here" and has no AI group. The sidebar beside Settings still shows "AI assist (your own key)" with Connection, Ask your library, Draft a skill, Shorten a skill and ten more. | Hide that group in the sidebar, keeping the routes for bookmarks, or say once in Advanced that the pages still exist. | Small | Pass 2 (consistency) | fix now | checked |
| 28 | Advanced describes Settings as "Theme, text size, number format and index maintenance". | Advanced → Settings card | Minor | Settings now also holds the AI service (the only place to connect one) and the security scanner. A user looking for where to paste a key reads a card that doesn't mention it. | "Theme, text size, number format, your AI service, the security scanner and index maintenance." | Small | Pass 2 (clarity) | fix now | checked |
| 29 | The two version cards of a "Different" item don't say where each version is now. | Needs attention → a copy that differs from a shared majority | Minor | `tdd`: cards read "The shared version — Copies to replace in Codex." and "Codex's version — Copies to replace in Claude Code and Shared folder." Finding 21's "Now in …" line only appears for split items. "The shared version" can also be read as "the version in the Shared folder", which is a place with that name. | Add "Now in Claude Code and Shared folder." to the first card and "Now in Codex." to the second; title the first card "The version in Claude Code and Shared folder". | Small | Pass 1 | fix now | checked |
| 30 | The phone header's three icon buttons have three styles, and the theme button appears on every page but Skills. | Phone header, all pages | Minor | Search has a grey box, the theme button a light outline that looks like a focus ring, New skill none. The theme button is visible on Needs attention, Trash & backups, Advanced and Settings, and hidden on Skills. | One style for the three, and the same buttons on every page (or none of the secondary ones). | Small | Pass 2 (consistency) | fix now | checked |
| 31 | The Undo bar's dismiss button is a circled minus. | Undo bar (phone and desktop) | Minor | The second button shows ⊖; its name is "Dismiss message" and its target is 44×44. A minus in a circle reads as "remove", not "close". | Use ×. | Small | Pass 1 | fix now | checked |

## Measurements

| What | Result |
|---|---|
| Load on localhost (desktop, 1024px pane) | DOMContentLoaded 231 ms, load 248 ms |
| Layout shift | CLS 0.0000 |
| Requests / transfer | 48 requests, 1.2 MB |
| Contrast (WCAG AA, automated on rendered text) | 0 failures in the AI panel and the skill page, dark theme |
| Benchmark task at phone width (390px) | 5 taps: choose Codex, tap the square, "Turn off in Codex" (plus opening the table) |
| Keyboard | Escape closes the AI panel and focus returns to the button that opened it |

Not measured: a slowed connection, first paint and LCP (the browser pane doesn't report them), anything on a real phone.

## Left for later

Nothing carried over: findings 1–21 are fixed or decided. Still open from the build plan: S9 review, an Orca re-check of
finding 11, the five-task walkthrough and the physical-phone check.

## Not covered by this review

- **A real model.** The mock always answers `{"ok": true}`, so I saw the failure path of every AI action, not a
  successful proposal. Results screens (Shorten, Improve, Test which requests pick it) were not exercised.
- **Needs attention → Worth a look** (the fixture had no overlap or budget item) and Edit with AI inside the editor.
- **Screen readers**, other browsers, dark theme beyond the two pages checked for contrast, and a 200% zoom pass.

## Ideas for later

- A way to run an AI action from the editor's dialog without leaving it when no service is connected (from round 2).
- Let an unreadable copy be edited as plain text, so the app can repair what it reports (see finding 22).

## Test with real people

Run with 3–5 developers who use at least two coding agents (not people who know Jackfield). About 15 minutes each on
their own laptop; you watch and do not help.

- **Before:** (1) Which coding agents do you use? (2) How do you keep their skills or instructions in step today?
- **First look:** show the Skills page for five seconds, hide it, ask what it is and who it is for.
- **Tasks (situations, not instructions):**
  1. "You edited a skill in Claude Code last week and want Codex to have the same one. What would you do?"
     *Watch for:* hesitation on the squares; finding 29 (which version is which).
  2. "You get an error that a skill is broken in one agent. Fix it however you like."
     *Watch for:* Needs attention versus the Skill page; whether "Skip for now" reads as safe; finding 22 (a skill that can't be read).
  3. "You want to tighten a long skill description using AI. You have an API key." *Watch for:* where they look first;
     findings 25 and 26 (the AI panel); whether they find Settings.
  4. "You changed your mind about a skill you just removed." *Watch for:* Undo and Trash discovery.
- **After:** easiest, most confusing, would you use it, and why.
- **Notes:** one row per person.

| Person | Agents used | First-look guess | Task 1 | Task 2 | Task 3 | Task 4 | Most confusing | Would use? |
|---|---|---|---|---|---|---|---|---|
| 1 | | | | | | | | |
| 2 | | | | | | | | |
| 3 | | | | | | | | |

## What changed in the documents

No brief changed. All ten findings were fixed on 2026-12-09 (see `docs/06-progress-log.md`). The
design documents that name what changed: `docs/redesign-build/03-components.md` (the phone header
and the Undo bar's dismiss button) and `docs/redesign-build/05-screens.md` (the unreadable-copy
skill page, the Shorten panel's folder choice and the sidebar's AI group).
