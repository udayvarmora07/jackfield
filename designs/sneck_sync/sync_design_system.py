#!/usr/bin/env python3
"""Bring the prepared design-system component CSS up to the Sneck look.

Reads and rewrites designs/publish/design-system/project/components/bundle.css. Run it again at any time: a second
run changes nothing. It reuses the icon and mark helpers of sync_boards.py, so a board and the design system draw
the same icon from the same Lucide file.

What it does
  - the agents show their makers' own icons, whole and in their own colours (branding/sneck/icons/agent-marks.css);
    the three places (shared folder, this project, custom agent) keep the small tile with a Lucide icon
  - the drawn masks (themes, templates, ticks, chevron) become Lucide 1.91.0 icons, and so does every inline icon
    in a component preview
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
    '[data-i="Light"]': "sun", '[data-i="Dark"]': "moon", '[data-i="Match my computer"]': "monitor",
    '[data-i="Blank"]': "file", '[data-i="Step by step"]': "list-ordered", '[data-i="Checklist"]': "list-checks",
    "details>summary::before": "chevron-right",
    ".sm-chk.is-ok .sm-chk__ic": "check", ".sm-chk.is-fail .sm-chk__ic": "x",
}
PREVIEWS = ROOT / "designs/publish/design-system/project/components"

ALIASES = [
    ('.sm-square[aria-pressed="true"]{', '.sm-square[aria-pressed="true"],.sm-square[aria-expanded="true"]{'),
    (".sm-checkbox{", ".sm-checkbox,.sm-check{"),
]


def edit(css: str) -> str:
    css = css.replace("/* Jackfield — component classes.", "/* Sneck — component classes.")
    css = css.replace("the Jackfield lockup in Navigation", "the Sneck word in Navigation")

    # agent icons: the makers' own, in one block after the last older agent rule so that it wins
    css = re.sub(re.escape(sb.BLOCK_START) + r".*?" + re.escape(sb.BLOCK_END), "", css, flags=re.S)
    css = css.replace("span.ag[data-a],span.sm-ag[data-a]{align-content:center}\n", "")
    css = re.sub(r'^\[data-a="[^"\n]+"\](?:,\[data-a="[^"\n]+"\])*\{--agi:url\(.*?\)\}\n', "", css, flags=re.M)
    marks = sb.BLOCK_START + " and Lucide 1.91.0, built by branding/sneck/icons/build.py. */\n" + sb.agent_marks_css() + "\n" + sb.BLOCK_END
    last = list(re.finditer(r"^span\.agm\[data-a\]\{[^\n]*\}\n", css, re.M))
    css = css[:last[-1].end()] + marks + css[last[-1].end():]
    css = css.replace("color:var(--ink-2,var(--ink2))", "color:var(--ink-2)")

    # drawn masks -> Lucide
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


def previews(check: bool) -> int:
    """Inline icons in the component previews become the exact Lucide files."""
    n = 0
    for f in sorted(PREVIEWS.glob("*/preview.html")):
        old = f.read_text()
        new = sb.inline_icons(old)
        if re.search(r'^\[data-a="CC"\]', new, re.M) or sb.BLOCK_START in new:
            # a preview that carries its own agent rules gets the same block as the bundle, last in its style sheet
            new = re.sub(re.escape(sb.BLOCK_START) + r".*?" + re.escape(sb.BLOCK_END), "", new, flags=re.S)
            new = re.sub(r'^\[data-a="[^"\n]+"\](?:,\[data-a="[^"\n]+"\])*\{--agi:url\(.*?\)\}\n', "", new, flags=re.M)
            new = new.replace("span.ag[data-a],span.sm-ag[data-a]{align-content:center}\n", "")
            i = new.rfind("</style>")
            marks = sb.BLOCK_START + " and Lucide 1.91.0, built by branding/sneck/icons/build.py. */\n" + sb.agent_marks_css() + "\n" + sb.BLOCK_END
            new = new[:i] + marks + new[i:]
        if new != old:
            n += 1
            if not check:
                f.write_text(new)
    return n


def main() -> int:
    old = BUNDLE.read_text()
    new = edit(old)
    check = "--check" in sys.argv
    n = previews(check)
    if check:
        print("would change" if (new != old or n) else "unchanged")
        return 1 if (new != old or n) else 0
    if new != old:
        BUNDLE.write_text(new)
    print("changed" if new != old or n else "unchanged", f"(bundle.css {'edited' if new != old else 'same'}, {n} previews)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
