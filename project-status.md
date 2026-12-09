# Jackfield UI — Project status

## Path

The recorded work follows requirements → UX discovery → UI and design system →
approved screens → build. The build spec puts UX review and launch after
acceptance. The maintainer has yet to confirm the overall path.

## Skipped steps

| Step | Recorded on | Why |
| --- | --- | --- |
| 11 Native app | 2026-11-27 (inferred) | The redesign covers the local web UI, including phone-width layouts. |

Brainstorm and the standalone journey map have no recorded skip decision. The
approved UX brief contains the journey maps for the redesign and Agent tracking.

## Notes

- Paper, design system v13 and canvas v58 are approved. The 50 final boards are
  in `designs/final/`. Phase 0 imports the approved tokens and component
  stylesheet into the web UI.
- Agent tracking shipped in the current UI (`78cc21b`). Paper implementation
  is tracked in [the build record](docs/redesign-build/build-progress.md).
- Q3 settled the token decision. The gate reads `design/tokens.json` and
  `DESIGN.md` explains how to use the system. Q5 records the browser-local
  backup date. Q2 approves the Advanced tool mapping for Phase 5.
  See the [decision register](docs/redesign-build/09-open-questions-and-risks.md).
- The handoff package predates Jackfield branding, design system v13 and the
  final boards. Phase 5 committed it in `3c67c42` after the maintainer
  included it in the November 28 push request. The refresh awaits Q9 review.

## Last check

2026-12-09 · Step 8, Build, Phase 8 acceptance still in progress. Since the
30 Nov check: the AI-in-context design (Round 9) is built (side panel, dock,
dialog drawer, inline Connect, Worth a look, Advanced AI group removed, AI
settings in Settings); UX review findings 9 and 10 are fixed (`a236179`,
`dee3032`); the codebase untangling merged. Canvas is at version 68; the
"Jackfield" Design artifact was last updated 2026-12-07.

Open: UX review findings 1, 11 and 12 are design decisions; S9 and S11
(Settings, after the AI move) await the maintainer's review; Rounds 7–9 boards
are only partly built or checked against the running app; physical-device
checks (Q13) and the five-task walkthrough remain. Recommended next: the
`/ux-review` re-run on the current tree, then close the three open decisions.
Step 10 (Launch) has no plan; `docs/64` offers a 30-day plan awaiting a decision.

2026-12-09 (later) · Re-checked on request. The round 2 UX review is done and
its findings 16–21 are fixed (`934b7cc`), so the re-run step is complete.
Finding 1 is now fixed (What to track shows each agent's counts and a Skills
table preview) and Settings follows board TA-39 (the AI service stays visible
with a Show AI actions switch). Finding 11 is fixed too (squares say expanded, not pressed). Finding 12 is fixed too (the first-scan wait names the agents it reads). The round 3 UX review (`5c9341d`) found ten more problems (findings 22–31) and all ten are fixed: unreadable skills explain
why they can't be edited, Shorten with AI opens with its folder chosen and says an unusable answer in plain words, and the
sidebar, Advanced card, version cards, phone header and Undo bar are consistent. Remaining before Phase 8 closes: S9 review
and an Orca re-check of finding 11, the five-task walkthrough and the physical-device check.

2026-12-09 (confirmed) · The maintainer confirmed the round 3 fixes ("Looks good"), so findings 22–31 are marked
checked in `ux-review.md`. Step 9 (UX review) is complete. Next on the path is step 10, `/launch`; it has no plan yet
(`docs/64` offers a 30-day plan awaiting a decision). The physical-phone check (Q13) is still open: the confirmation did
not say which device it was made on.

## Next

No design questions from the UX review are open. Finish the
[Phase 8 acceptance checks](docs/redesign-build/07-build-plan.md#phase-8--acceptance).
Release review includes the [Jackfield name and agent marks](branding/jackfield/release-brand-check.md).
[Build progress](docs/redesign-build/build-progress.md) ·
[Status board](project-status.html)
