# Jackfield — UX review (round 2)

**Date:** 2026-12-09 · **Reviewed:** `main` at `a236179` (working tree: only `project-status.*` edited), served by
`python3 -m skillsmgr webui` on a throwaway home directory with fixture skills (Claude Code, Codex, shared folder;
one split skill, one unreadable skill, one skill present in three places). No real skill folder was touched. The
app's "This project" place pointed at this repository's own `.agents/skills`, and nothing was written there.

**Reviewed as:** a developer who keeps skills in more than one coding agent (the primary user in `ux-brief.md`).
**Jobs walked:** see what is on and where (Skills table, side panel); fix a split skill (Needs attention); edit a
skill (editor, Save, discard prompt); the AI entries that moved into context (Edit with AI, Shorten a skill panel,
Settings); first launch; Trash.

**Builds on** [the 30 Nov review](docs/redesign-build/ux-review.md) (findings 1–15). Numbering continues from 16.
Findings 9 and 10 of that review were re-checked and hold (see "Re-checked").

## Summary

- **0 blockers · 2 major · 4 minor.**
- **Most important:** the Edit with AI dialog in the editor tells a user with no AI service to go to
  "Tools → AI settings", a place that no longer exists since the 7 Dec move, and gives no way there. The Shorten
  panel handles the same state well (an inline Connect form), so the two AI entry points now disagree.
- **Working well, leave alone:** the focus ring is visible everywhere I walked (2px, every stop in view); the
  "Discard your changes?" prompt traps focus and keeps the draft; the phone layout has no sideways scroll on all ten
  routes checked and every row checkbox has a 44×44 hit area; no text failed the contrast check in either theme on six
  routes; the selected square survives a reload (`?sel=` in the URL); the Needs attention version cards now start at the
  lines that differ (finding 10 holds).

## Problems

| # | Problem | Where | Severity | Evidence | Proposed fix | Size | Found in | Decision | Status |
|---|---|---|---|---|---|---|---|---|---|
| 16 | The error for "no AI service connected" names a page that no longer exists and offers no way there. | Editor → Edit with AI (also Improve with AI and any action that reaches `resolve_config`) | Major | Open a skill → Edit → Edit with AI → type "Make it shorter" → Preview AI request. Red note: "AI features are off. Choose a provider and model in Tools → AI settings first." There is no "Tools" area; the service settings are in Advanced → Settings. No link. The Shorten panel in the same state shows an inline "Connect an AI service" form. Source: `skillsmgr/ai_settings.py:322`. | Reword to "Settings → AI service" and, in the dialog, link to Settings (or reuse the panel's inline Connect form) without losing the typed request. | Small (wording) / medium (link) | Pass 2 (failure and recovery) | | fixed |
| 17 | A lost connection while saving shows only "Failed to fetch". | Editor, Save | Major | Edit the description, cut the network (fetch rejected), press Save to 1 place. A red banner and a toast both say "Failed to fetch". The page does not say whether anything was written. The draft is kept and Save stays enabled, which is right. | Use the three-way wording What to track already has (rejected / not confirmed / saved) and say "Nothing was written" or "Check the skill before saving again". Retrying is safe: Save checks file hashes. | Small–medium | Pass 2 | | fixed |
| 18 | In Edit with AI, a long folder path pushes the fields wider than the dialog. | Editor → Edit with AI dialog | Minor | The dialog is 480px; its content is 496px, so a horizontal scrollbar appears and both text areas and the buttons run to the dialog's edge. Cause: the folder path in `<code>` cannot wrap. My fixture path is about 90 characters; a typical home path (~55) fits, a deeper project path will not. | `overflow-wrap: anywhere` on code in dialogs. | Small | Pass 1 | | fixed |
| 19 | First launch says "1 skills". | Skills, welcome card | Minor | The shared folder line reads "1 skills"; the heading is built as `{{ rows.length }} skills` and `{{ agents.length }} agents` with no plural rule (`screen-skills.js:316,318`). A user with one agent sees "Found 1 agents and 1 skills" on the first screen. | Plural helper already used elsewhere in the app. | Small | Pass 1 | | fixed |
| 20 | At tablet width with the side panel open, one agent column is cut off. | Skills table, 1024px | Minor | 1024×768, open a Codex square: the "This project" column is clipped under the panel, agent names truncate ("Claude …", "Shared f…"), and "Not here" / "Can't read" wrap to two lines. The panel's "Other places" list still shows every status, so nothing is lost, but the table loses the comparison the user is making. | At ≤1100px open the panel as an overlay (as the phone does) or shrink the panel. | Medium | Pass 2 (responsive) | | fixed |
| 21 | The version cards do not say which agent holds each version. | Needs attention → Two versions | Minor | Card "Version 1" says "Copies to replace in Codex." The reader must infer that Version 1 is Claude Code's. The side panel states it ("Claude Code · 1 copy"). One pass; judgment call. | Add "Now in Claude Code" under each version title. | Small | Pass 1 | | fixed |

## Re-checked (no change needed)

- **Finding 9 (switched-off tool page):** not re-driven (needs the AI group switched off); covered by the browser suite.
- **Finding 10 (version cards):** confirmed. Both cards start at the differing line with a leading "…".
- **AI entries with no service:** Skills table, Advanced and Needs attention show no AI controls until relevant; the
  Skill page shows Edit with AI, Shorten with AI, Test which requests pick it and Second opinion on risk with the
  line "Each test shows what will be sent before anything is."

## Measurements

| What | Result |
|---|---|
| Load on localhost (desktop) | DOMContentLoaded 127 ms, load 151 ms |
| Layout shift | CLS 0.0004 |
| Requests / transfer | 49 requests, 1.2 MB, largest `vue.global.prod.js` 154 kB, then `ai-center.js` 118 kB and `tool-center.js` 113 kB |
| Contrast (WCAG AA, automated on rendered text) | 0 failures on Skills, Needs attention, Settings, Advanced, Skill page, Trash in light; Skills in dark |
| Phone width 390px | No sideways scroll on 10 routes; smallest control is the 13px checkbox inside a 44×44 label |
| Focus | Every stop shows a 2px outline and stays in view across 46 Tab presses (Skills page, discard dialog) |

Not measured: a slowed connection (the app runs on localhost, so network speed rarely applies), first paint and LCP
(the browser pane returned 0 for both), and anything on a real phone.

## Left for later

Findings 16–21 are fixed. From the 30 Nov review these stay open: 1 (What to track preview), 11 (square's
spoken pressed state), 12 (first-scan progress detail), plus S9 and S11 review and physical-device checks.

## Not covered by this review

- **AI flows with a connected service:** I did not connect a service, so the dock, the dialog drawer, the inline
  Connect form submitting, Worth a look in Needs attention (the fixture had no overlap) and Improve with AI results
  were not exercised.
- **Screen readers.** The 30 Nov review recorded two Orca checks only.
- **Other browsers.** Chromium in the desktop app only.
- **Dark theme on screens other than Skills** for the contrast check.
- **Offline simulated by rejecting `fetch`**, not by stopping the server.

## Ideas for later

- A way to run an AI action from the editor's dialog without leaving it when no service is connected (the inline Connect
  form already exists in the panel). This is a feature, not a fix; finding 16's small fix does not depend on it.

## Test with real people

Run with 3–5 developers who use at least two coding agents (not people who know Jackfield). About 15 minutes each on
their own laptop; you watch and do not help.

- **Before:** (1) Which coding agents do you use? (2) How do you keep their skills or instructions in step today?
- **First look:** show the Skills page for five seconds, hide it, ask what it is and who it is for.
- **Tasks (situations, not instructions):**
  1. "You edited a skill in Claude Code last week and want Codex to have the same one. What would you do?"
     *Watch for:* hesitation on the squares; finding 21 (which version is which).
  2. "You get an error that a skill is broken in one agent. Fix it however you like."
     *Watch for:* Needs attention versus the Skill page; whether "Skip for now" reads as safe.
  3. "You want to tighten a long skill description using AI. You have an API key." *Watch for:* where they look first;
     findings 16 and 18; whether they find Settings.
  4. "You changed your mind about a skill you just removed." *Watch for:* Undo and Trash discovery.
- **After:** easiest, most confusing, would you use it, and why.
- **Notes:** one row per person.

| Person | Agents used | First-look guess | Task 1 | Task 2 | Task 3 | Task 4 | Most confusing | Would use? |
|---|---|---|---|---|---|---|---|---|
| 1 | | | | | | | | |
| 2 | | | | | | | | |
| 3 | | | | | | | | |

## What changed in the documents

No brief changed. Findings 16–21 are fixed in code (see `docs/06-progress-log.md`, 2026-12-09). Finding 20 was fixed differently from the proposal: instead of an overlay below 1100px, the grid is tightened beside the panel below 1360px (see the log for the measurements and why a wider sheet cut-over was rejected), with a sticky skill column, soft scroll edges and the chosen square kept in view.
