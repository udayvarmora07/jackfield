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
  is tracked in [the build record](build-progress.md).
- Q3 settled the token decision. The gate reads `design/tokens.json` and
  `DESIGN.md` explains how to use the system. Q5 records the browser-local
  backup date. Q2 approves the Advanced tool mapping for Phase 5.
  See the [decision register](docs/redesign-build/09-open-questions-and-risks.md).
- The local handoff package predates Jackfield branding, design system v13 and
  the final boards. The approved sources and build spec take precedence.

## Last check

2026-11-29 · Step 8, Build in progress. Phases 0–6 landed and passed hosted
CI, most recently at `b250c41` (17 of 17 jobs, including macOS and Windows).
The Phase 6 review follow-up landed in `509613b`, `148f661` and `b250c41`:
the breakpoint test, more phone e2e coverage, a large-text check and a
faster local test runner. A real phone, screen readers and headed zoom are
still unchecked (Q13). Phase 7 can start.

The maintainer asked the project manager to research the Phase 7 scope and
choose. The choice is strict removal. Phase 7 removes the Home, Sync map and
classic shelf code and the 52 token aliases. Rules still in use stay in
`styles.css` and `tools.css`. Moving S3/S4/S14–S19 and the `app.js` mixins
into separate files is a later task. Phase 7 records this decision as Q14.

## Next

Run Phase 7 in a Codex session. Its handoff prompt was removed with the
other stale handoff files (see git history). The maintainer's review of Advanced and Doctor (S9) is still open.
[Build progress](build-progress.md) ·
[Status board](project-status.html)
