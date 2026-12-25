# Approved screens (Sneck UI)

**Build only from the current boards and the design system. If the app and a board disagree, the board wins until
the board is changed.** `designs/current-boards.json` lists which boards are current, which a later board replaces
and which belong to an earlier round. The difference list between these boards and the running app is
`designs/SYNC-2026-12-13.md`.

Copies of the boards on the Design canvas (titled "Sneck";
https://claude.ai/artifact/2bRpEoQ192WY2Tp7dYsXdq), for `/build`. Each file is a canvas artboard source
(`.dc.html`); it renders on the canvas (Play), not as a plain web page, because it loads the canvas runtime
(`support.js`). Read them for layout, copy, states and behaviour; the look comes from the Sneck design system
(https://claude.ai/artifact/27HHwcNGwDAZ2cne6xW4ei) and `design/tokens.json`.

**Sneck update (2026-12-13).** Every file here was brought to the
Sneck look by `designs/sneck_sync/sync_boards.py` (run it again at any time; a second run changes nothing):
the Cottage-blue accent set (`#205684`, `#E9F1F9`; dark `#98C3EC`, `#0A1F2E`, `#1F2D3A`), the name, the Sneck word
in the header, the awake face on the first-launch card and the asleep face beside an empty Trash, each agent's own icon
(no tint, no tile), Lucide 1.91.0 for every other icon, and plain tinted boxes in place of boxes with a
thick coloured side line. The layout, order and wording of each board are unchanged. The live canvas still shows
the earlier name until the files in `designs/publish/` are sent (`designs/publish/SEND.md`); these files are what
will be sent, so they are ahead of the canvas. `TA`/`TD`-46A…51 are new here: they came from the canvas, which
already had them (Rounds 10 and 11). 46A, 46B, 47A and 47B are earlier options; 46C, 47C and 48–51 are current.

`light/` and `dark/` hold the same screens in the same journey order:

| # | Light | Dark | Screen |
|---|---|---|---|
| 1 | A01 | D01 | S1 Skills table + S2 side panel (hero) |
| 2 | A02 | D02 | Skills table, phone |
| 3 | A03 | D03 | Skills table states (first launch summary, loading, no agents, files changed) |
| 4 | A04 | D04 | S3 Skill page |
| 5 | A05 | D05 | S4 Editor |
| 6 | A06 | D06 | S5 New skill |
| 7 | A07 | D07 | S6 Why isn't it running? |
| 8 | A08 | D08 | S7 Needs attention |
| 9 | A09 | D09 | S8 Trash & backups |
| 10 | A10 | D10 | S9 Advanced |
| 11 | A11 | D11 | S10 Tool page template |
| 12 | A12 | D12 | S11 Settings |
| 13 | A13 | D13 | S12 Search |
| 14 | A14 | D14 | S13 Not found |
| 15 | A15 | D15 | S2 side panel: Evenly split, Unknown, Working, Failed |
| 16 | A16 | D16 | S1 first launch: Looking for your agents… |
| AT 1–9 | ATA-01…09 | ATD-01…09 | Agent tracking: S1+, phone, S9+, S11+, S14/S15/S17, phone, S16, S18, S10+ |

Where an Agent tracking screen (ATA/ATD) changes a main screen (S1, S9, S10, S11), the Agent
tracking version is the current one.

**Edited after export (2026-11-27):** in ATA-07, ATA-08, ATD-07 and ATD-08 the sample home path
in the `norm()` helper was changed to `/home/you/` (and its prefix length from 11 to 10) before
these files were committed to the public repository. Nothing visible changed; those four files
no longer match the canvas byte for byte.

The build spec that uses these boards is `docs/61-redesign-build-spec-2026-11-27.md`.

## Wireframe

`designs/wireframe/sneck-wireframe.html` (built, not committed) is a clickable walk-through of every current screen
on this list, with guided tours. It is built from these files (`node designs/wireframe/build.mjs`):
each screen runs its board's own markup, styles and logic, so it looks exactly as on the canvas; a
"Lo-fi" switch shows the same boards greyscale. Open it in a browser; it needs no server. See `designs/wireframe/README.md`.

## Data sources (2026-11-30, canvas version 68)

`TA-34`/`TD-34` and `TA-38`/`TD-38` redrawn so every fact they show has a source in the code;
see `designs/ai-in-context.md` → "What this needs in code".

## Review fixes (2026-11-30, canvas version 66)

A review of every board against the code; the fixes are listed in `ui-progress.md` → "Review
fixes". Each edit was applied to the light board and its
dark twin. A10, A11, A12,
ATA-04 and ATA-09, and the Round 7 boards TA-00 and TA-09…TA-22, now say inside the board that
a later board replaces them. `TD-05P` is new. These files match canvas version 66, except
ATA-07/08 and ATD-07/08 as noted above.

## Round 9 additions (2026-11-30, canvas version 65)

`TA-34`…`TA-45` (light) and `TD-34`…`TD-45` (dark): AI in context. Every AI feature sits next
to the feature it helps and opens one side panel; Advanced loses its AI group (`TA-40`).
The plan is `designs/ai-in-context.md` and the table is in
`ui-progress.md` → "Round 9".

## Round 8 additions (2026-11-30, canvas version 63)

`TA-26`…`TA-33` (light) and `TD-26`…`TD-33` (dark): the skill-level dialogs (add to another
agent, move to trash, delete permanently, restore, make these match, Edit with AI, why didn’t this
skill run, broken copy help). `TA-25` / `TD-25` now empty only the library trash, as the code
does. The table is in
`ui-progress.md` → "Round 8".

## Round 7 additions (2026-11-30, canvas version 62)

`TA-00`…`TA-25` (light) and `TD-00`…`TD-25` (dark): the full Advanced directory, every Advanced
tool page, Help and shortcuts, Backups and Empty trash. The table is in `ui-progress.md` →
"Round 7". `TA-05P` / `TA-06P` / `TD-06P` are phone frames of the same files. `rounds/T7-*` are
the three Install variations (A picked). `ATA-03` / `ATD-03` were updated to link each tool.
The scripts that first drew the boards of Rounds 7 to 11 (`designs/generator-round-7/`) were removed on 2026-12-25: the
boards were edited afterwards, so the scripts could only write outdated copies. Git history keeps them (`6df4715f`).
