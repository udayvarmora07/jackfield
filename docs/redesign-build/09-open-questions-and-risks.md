# Open Questions and Risks

**Version 1.0.0**

**AI manifest**: Questions the redesign build still needs answered, each with a
recommended answer, its owner and the phase it blocks; and the main risks with
their mitigations. Until a question is answered, build the recommended option
in a way that is cheap to change. Settled decisions are in
@docs/redesign-build/01-sources-and-decisions.md; do not reopen them here.

## Decided

**[SPEC]** The maintainer chose the recommended answers for Q1, Q3, Q4 and
Q8 on 2026-11-27. Q2 and Q5 record decisions made on 2026-11-28.

| # | Decision |
|---|---|
| Q1 | Cursor and custom-agent squares say **On** when the file is found, readable and switched on. The side panel's details say "Cursor's own settings aren't checked", and S6 shows "Settings allow it" as Unknown for them |
| Q2 | Advanced uses the S9 mapping. Add skills controls Update from folder. Check my setup includes a standalone Doctor report with hygiene checks. The AI assist tools appear under Write, Test, Shorten and Find conflicts. |
| Q2 follow-up | On 2026-11-28 the maintainer chose Advanced → Add skills → Skill copies for bulk tags, assigning selected skills to profiles and operations on individual folders. |
| Q3 | `check_design_tokens.py` reads `design/tokens.json` (the only source of values); `DESIGN.md` is rewritten as a short guide (voice, statuses, rules) **with no colour values** |
| Q4 | "Off in settings" does **not** count in Needs attention; it shows on its square and is listed among the things checked in S7's empty state |
| Q5 | Backups show the most recent download start and its size after browser handoff. The line is omitted until a download is observed. This is stored per browser. Decided 2026-11-28. |
| Q8 | `requirements.md`, `ui-progress.md` and `designs/final/` are committed, after the sample home path in ATA-07/08 and ATD-07/08 was changed to `/home/you/`. On 2026-11-28 the maintainer requested that all current work, including `handoff/`, be pushed to main. |

## Open questions

**[?]** Answer each in this table (keep the question, add the decision and date).

| # | Question | Recommended | Owner | Blocks |
|---|---|---|---|---|
| Q1 | Cursor and custom agents have no settings reader. May their squares say **On**, or must they say **Unknown** (principle 1: no On unless checked)? | **On**, with the side panel's details saying "Cursor's own settings aren't checked", and "Settings allow it" as Unknown in S6. Unknown on every Cursor square would make a whole column grey and train people to ignore Unknown | **Decided 2026-11-27: recommended** | — |
| Q2 | How should Advanced keep all 21 existing tools available alongside Doctor, and where should the additional AI tools appear? | The S9 mapping, with each AI category as a heading and its individual tools as rows | **Decided 2026-11-28: recommended** | — |
| Q3 | `DESIGN.md`: rewrite it from v13, or retire it and let the gate read `design/tokens.json` only? | **Both**: the gate reads `design/tokens.json` (one source of values); `DESIGN.md` is rewritten as the short human and agent guide (voice, statuses, rules) with no colour values of its own | **Decided 2026-11-27: recommended** | — |
| Q4 | Should "Off in settings" count in Needs attention? A01 counts 3 (Different + Can't read only), while A08's empty state says it also checks settings | Not counted; listed as checked in the empty state (matches the hero board) | **Decided 2026-11-27: recommended** | — |
| Q6 | Brand guidelines for the Claude, OpenCode, Cursor and Gemini logos (simple-icons) before release | The [2026-11-30 terms review](../../branding/jackfield/release-brand-check.md#agent-icons-q6) records the issues with the shipped marks. Approve neutral marks or document brand permission and approved artwork. | Maintainer | Release |
| Q7 | The DS artifact's `tokens.json` says `"name": "Skills Manager"` and the index `namespace` is `SkillsManager` | Rename both in the DS artifact. The repo copy already uses "Jackfield". | Maintainer (DS owner). **Deferred on 2026-12-11.** | None |
| Q8 | Which design source files belong in the public repository? | Version the requirements, UI progress and final boards with `/home/you/` as the sample path. The original 2026-11-27 decision excluded `handoff/`. | **Decided 2026-11-28:** the maintainer included `handoff/` in the request to push all current work. Commit `3c67c42` added it. | — |
| Q9 | The handoff package is stale (DS v11, "Skills Manager", 14 screens) | Regenerate it from the approved design system v13 and canvas v58. The verified sources and a local offline preview of all 50 v58 boards are ready. The archived runtime mounted every default state and showed limits in interactive checks. The full v13 design-system export, runtime from the approved export, and final handoff assembly remain open. Confirm the inclusion of later Round 7 boards separately. 2026-12-11: the app is built, so the package now opens with a "historical record" notice; rebuilding or retiring it is still the maintainer's choice. | Maintainer | None |
| Q10 | Phone cut-over width | 600px (DS fixes only 900 for Sheet and 640 for ListGrid). **Decided 2026-11-28**: Skills table mode, shell, Paper layouts and Advanced phone controls switch at 600px inclusive. The Sheet still activates below 900px and ListGrid still folds at 640px. That DS rule only enlarges `sm-btn--icon` (the header buttons already take their size from `layout.css`); `sm-chip` and `sm-list` are unused. | Developer | — |
| Q12 | Skill copies uses a centred confirmation dialog rather than the Paper side panel | Review its confirmation surface in the Phase 8 `/ux-review` | **Closed 2026-12-11:** approved board TA-05 draws a centred confirmation, and the maintainer asked for the app to match the boards. Its content was compared and Undo added. | — |
| Q11 | "Fix all…" batch on Needs attention (option C) | Not in this build; revisit after real use | Maintainer | None |
| Q13 | Phase 6 phone checks that Chromium emulation cannot give: a real phone's on-screen keyboard over the sticky Save, VoiceOver and TalkBack reading of the sheets and tab bar, headed browser zoom and Dynamic Type | Check on one iOS and one Android device with the Phase 8 accessibility pass; fix anything found before release | Maintainer | Phase 8 |
| Q14 | BD-6 / 04 target layout vs build plan 7.1 | Phase 7 is strict removal. Live rules stay in `styles.css` and `tools.css` on canonical tokens. Extracting S3/S4/S14–S19 and the mixins into `screen-*.js` is a separate post-acceptance task. **Decided 2026-11-29** (maintainer delegated the choice). | Developer | — |

## Risks

**[SPEC]**

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| A square shows On when it is not (the product promise breaks) | Medium | High | One `squareStatus` function, a shared case table run in the browser, precedence pairs tested, confirm-on-disk before any new word |
| The 92 KB in-DOM template and 124 KB `app.js` rewrite collides with other work | High | High | Strangler phases (BD-1), one owner for shared files, phases merged green to `main`, no long-lived branch |
| 12 contract test files (≈ 186 tests) break as markup moves; the temptation is to delete them | High | Medium | Rewrite each assertion's intent in the same commit (rule 3 of the build plan); never skip a test to get green |
| Undeclared CSS tokens render transparent and pass every gate | Medium | Medium | `tests/test_css_token_references.py` in phase 0 (memory: css-token-reference-blind-spot) |
| An AI tool loses its "What will be sent" step while moving into the S10 shell | Medium | High | `test_ai_preview_inputs.py` and `test_ai_local_ui.py` kept; S10 makes step 2 mandatory for AI tools |
| Copy drifts from the approved boards (engineer words come back) | Medium | Medium | `tests/test_copy_rules.py`; quote board copy verbatim; visual check per screen |
| Performance regresses with 8 columns × 1,000 rows | Low | Medium | 50-row paging, no per-square watchers, P-1000 e2e budget |
| Complexity ratchet blocks big template computeds | Medium | Low | Small computed properties per row and square; never raise the budget |
| Design and code diverge after launch (two sources of truth) | Medium | Medium | Tokens only from `design/tokens.json`; DS artifact changes come back through phase-0's pipeline, never by hand-editing `tokens.css` |
| Brand use of third-party logos | Low | Medium | Q6 before release; neutral fallbacks already designed |
