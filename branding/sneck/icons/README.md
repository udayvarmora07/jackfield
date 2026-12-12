# Icons

**Rule from the maintainer, 2026-12-13: always use real icons.** Every icon comes from one library, Tabler Icons
(outline, MIT, version 3.57.0), copied exactly. Do not draw, trace or edit an icon, and do not mix libraries. If an
icon is missing, pick another one from Tabler.

Why Tabler: it has every icon this product needs, and at 12 px, the size of the agent marks, it is clearly sharper
than Lucide (52% soft pixels against 76%). At larger sizes the two are equal.

## Agent marks

These replace the logos of Claude Code, OpenCode, Cursor and Gemini, because permission to use those logos was never
confirmed (question Q6). Each one shows the ordinary meaning of the name.

| Place | Tabler icon | Why |
|---|---|---|
| Claude Code | `terminal` | it runs in a terminal |
| Codex | `book` | a codex is an old word for a bound book |
| OpenCode | `code` | code |
| Cursor | `cursor-text` | a cursor |
| Gemini | `zodiac-gemini` | gemini means twins |
| Command Code | `command` | command |
| Shared folder | `folder` | it is a folder |
| This project, project folders | `git-branch` | a project under version control |
| Custom agent | `square-dashed` | a place you name yourself |

- One colour from the theme (`--ink-2`), always beside the agent's name, hidden from screen readers.
- The status marks in the Skills table (dot, ring, diamond, dash, cross) are shapes of the design system and stay.
- The Sneck logo is our own drawing and is not an icon.

## Files

`icons.json` says which icon is used where. `build.py` checks the files in `tabler/` against `SHA256SUMS` and writes
`agent-marks.css` and `app-icons.json`. Keep `tabler/LICENSE` with any copy that ships.
