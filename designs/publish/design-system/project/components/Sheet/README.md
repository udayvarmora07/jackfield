# Sheet

The side panel's content on phones: a sheet that rises from the bottom over a dimmed page.

Below 900px the side panel (SidePanel) is not shown beside the page; anything that would appear there opens as a sheet instead, with the same content in the same order: the answer to a square on Skills, a confirm or an agent's Details on What to track. `sm-sheet-scrim` dims the page (`rgba(25,25,23,.34)` light, `rgba(0,0,0,.6)` dark); `sm-sheet` sits at the bottom, full width, `surface`, top corners `radius-xl`, `shadow-toast`, at most 86% of the screen tall and scrolls inside. A grab bar (`sm-sheet__grab`) sits on top.

It is a dialog: `role="dialog"`, `aria-modal="true"`, labelled by its heading. Opening it moves focus to the heading; Esc closes it (same as its Cancel / Keep / Done button); closing returns focus to what opened it. Buttons inside are full width and at least `touch` tall.
