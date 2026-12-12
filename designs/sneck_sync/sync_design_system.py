#!/usr/bin/env python3
"""Bring the prepared design-system component CSS up to the Sneck look.

Reads and rewrites designs/publish/design-system/project/components/bundle.css. Run it again at any time: a second
run changes nothing. It reuses the icon and mark helpers of sync_boards.py, so a board and the design system draw
the same icon from the same Tabler file.

What it does
  - the agent marks become the nine Tabler marks of branding/sneck/icons/agent-marks.css (no company logos)
  - the drawn masks (themes, templates, ticks, chevron) become Tabler icons
  - the lockup rule .jf-logo becomes .sk-logo (the Sneck word, one colour)
  - four selectors gain the aliases the app already has, so a shared rule reads the same on both sides
"""
from __future__ import annotations

import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sync_boards as sb  # noqa: E402

ROOT = sb.ROOT
BUNDLE = ROOT / "designs/publish/design-system/project/components/bundle.css"

MASKS = {
    '[data-i="Light"]': "sun", '[data-i="Dark"]': "moon", '[data-i="Match my computer"]': "device-desktop",
    '[data-i="Blank"]': "file", '[data-i="Step by step"]': "list-numbers", '[data-i="Checklist"]': "list-check",
    "details>summary::before": "chevron-right",
    ".sm-chk.is-ok .sm-chk__ic": "check", ".sm-chk.is-fail .sm-chk__ic": "x",
}

ALIASES = [
    ('.sm-square[aria-pressed="true"]{', '.sm-square[aria-pressed="true"],.sm-square[aria-expanded="true"]{'),
    (".sm-checkbox{", ".sm-checkbox,.sm-check{"),
]


def edit(css: str) -> str:
    css = css.replace("/* Jackfield — component classes.", "/* Sneck — component classes.")
    css = css.replace("the Jackfield lockup in Navigation", "the Sneck word in Navigation")

    # agent marks: drop every company-logo rule, add the nine neutral ones once, where the first used to be
    css = css.replace("span.ag[data-a],span.sm-ag[data-a]{align-content:center}\n", "")
    pat = re.compile(r'^\[data-a="[^"\n]+"\](?:,\[data-a="[^"\n]+"\])*\{--agi:url\(.*?\)\}\n', re.M)
    first = pat.search(css)
    if first:
        css = css[:first.start()] + sb.agent_marks_css() + "\n" + css[first.start():]
        marks_end = first.start() + len(sb.agent_marks_css()) + 1
        css = css[:marks_end] + pat.sub("", css[marks_end:])
    css = css.replace("color:var(--ink-2,var(--ink2))", "color:var(--ink-2)")

    # drawn masks -> Tabler
    def mask_rule(m):
        sel = m.group(1).strip()
        for key, icon in MASKS.items():
            if sel == key:
                return re.sub(r'url\("data:image/svg\+xml,[^"]*"\)', lambda _: sb.mask_url(icon), m.group(0))
        return m.group(0)
    css = re.sub(r'([^\n{}]+)\{[^{}]*url\("data:image/svg\+xml,[^{}]*\}', mask_rule, css)
    css = css.replace('details>summary::before{content:"";width:14px', 'details>summary::before{content:"";flex:none;width:14px')

    # selector aliases the app already has
    for old, new in ALIASES:
        css = css.replace(old, new)
    css = css.replace(".sm-root.dark .sm-preview__cell.is-leaving{", '.sm-root.dark .sm-preview__cell.is-leaving,:root[data-theme="dark"] .sm-preview__cell.is-leaving{')
    css = css.replace(".sm-root.dark .sm-sheet-scrim{", '.sm-root.dark .sm-sheet-scrim,:root[data-theme="dark"] .sm-sheet-scrim{')

    # the word: one rule, one colour
    css = re.sub(r"\.jf-logo\{display:block;flex:none\}[^\n]*\n?", sb.LOGO_CSS + "\n", css)
    return css


def main() -> int:
    old = BUNDLE.read_text()
    new = edit(old)
    if "--check" in sys.argv:
        print("would change" if new != old else "unchanged")
        return 1 if new != old else 0
    if new != old:
        BUNDLE.write_text(new)
    print("changed" if new != old else "unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
