#!/usr/bin/env python3
"""Bring the exported boards (designs/final/light and dark) up to the Sneck design.

Standard library only. Safe to run twice: every edit looks for the old form and does nothing when it is gone.

  python3 designs/sneck_sync/sync_boards.py            edit the boards in place
  python3 designs/sneck_sync/sync_boards.py --check    list what would change, edit nothing

What it applies (decided 2026-12-12 and 13, see designs/SYNC-2026-12-13.md):
  colours      the old blue accent set becomes the Cottage-blue set of design/tokens.json
  name         Jackfield becomes Sneck, also in paths
  logo         the Sneck word from branding/sneck/kit, in the header; the awake face on the first-launch
               card and the asleep face beside an empty Trash
  icons        agent marks and every drawn icon become Tabler Icons (branding/sneck/icons)
  boxes        a note or error box is a plain tinted box, never a thick line down one side
"""
import pathlib
import re
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
ICONS = ROOT / "branding/sneck/icons"
KIT = ROOT / "branding/sneck/kit/svg"
BOARDS = [ROOT / "designs/final/light", ROOT / "designs/final/dark", ROOT / "designs/final/rounds"]

COLOURS = {"#2D58D0": "#205684", "#EDF1FC": "#E9F1F9", "#8CAEFF": "#98C3EC", "#0C1430": "#0A1F2E", "#1C2540": "#1F2D3A"}


# --- Tabler -----------------------------------------------------------------------------------------------
def tabler_inner(name):
    text = re.sub(r"<!--.*?-->", "", (ICONS / f"tabler/{name}.svg").read_text(), flags=re.S)
    inner = re.sub(r"\s*\n\s*", "", re.search(r"<svg[^>]*>(.*)</svg>", text, re.S).group(1)).replace(" />", "/>")
    return inner.replace('<path stroke="none" d="M0 0h24v24H0z" fill="none"/>', "")


def mask_url(name):
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' "
           f"stroke-linecap='round' stroke-linejoin='round'>{tabler_inner(name).replace(chr(34), chr(39))}</svg>")
    return 'url("data:image/svg+xml,' + urllib.parse.quote(svg, safe="/:=' ,.-") + '")'


def flat_d(name):
    """The path data of a one-colour icon as a single d string (for the few icons a script switches)."""
    return " ".join(re.findall(r'\bd="([^"]+)"', tabler_inner(name)))


# Each drawn icon in the old boards (its shapes, whitespace squeezed) and the Tabler icon that replaces it.
# Tabler has no chevron-left, so the back arrow is chevron-right turned half a circle.
INLINE = {
    '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>': "search",
    '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>': "moon",
    '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.4a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.1-2.4 3.6"/><path d="M12 17.3h.01"/>': "help-circle",
    '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/>': "alert-triangle",
    '<path d="M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>': "alert-triangle",
    '<path d="M6 6l12 12M18 6L6 18"/>': "x",
    '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>': "trash",
    '<path d="M4 6h16M4 12h16M4 18h10"/>': "menu-2",
    '<path d="M4 6h16M4 12h10M4 18h6"/>': "menu-2",
    '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>': "layout-grid",
    '<circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5h.01"/>': "info-circle",
    '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>': "info-circle",
    '<path d="m15 6-6 6 6 6"/>': ("chevron-right", "transform:rotate(180deg)"),
    '<path d="M5 12h14M13 6l6 6-6 6"/>': "arrow-right",
    '<path d="M12 5v14M5 12h14"/>': "plus",
    '<path d="M8 12h8M12 8v8"/><circle cx="12" cy="12" r="9"/>': "plus",
    '<path d="M12 3 4 6v6c0 4.4 3.4 8.2 8 9 4.6-.8 8-4.6 8-9V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>': "circle-check",
    '<path d="m6 9 6 6 6-6"/>': "chevron-down",
    '<path d="m9 6 6 6-6 6"/>': "chevron-right",
    '<path d="M5 12.5l4.5 4.5L19 7.5"/>': "check",
    '<path d="m5 12.5 4.5 4.5L19 7.5"/>': "check",
    '<path d="M4 12l5 5L20 6"/>': "check",
    '<path d="M4 20h4L19 9l-4-4L4 16v4z"/>': "pencil",
    '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>': "refresh",
    '<path d="M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5"/>': "refresh",
    '<path d="M21 12a9 9 0 1 1-6.2-8.6"/>': "refresh",
    '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>': "restore",
    '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>': "download",
    '<path d="M12 4v11m-5-5 5 5 5-5M5 20h14"/>': "download",
    '<path d="M12 15V4M7 9l5-5 5 5M5 20h14"/>': "upload",
    '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 10h16M10 10v10"/>': "layout-grid",
    '<path d="M3 7h6l2 2h10v10H3z"/>': "folder",
    '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>': "restore",
    '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>': "list-check",
    '<circle cx="8" cy="12" r="4"/><circle cx="16" cy="12" r="4"/>': "copy",
    '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>': "adjustments-horizontal",
    '<path d="m3 7 2 2 4-4M3 15l2 2 4-4M13 7h8M13 15h8"/>': "list-check",
    '<path d="M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0zM12 17v5"/>': "terminal",
    '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>': "copy",
    '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M9 4v16M15 4v16" stroke-dasharray="2 2.4"/>': "square-dashed",
    '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>': "file-text",
    '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5"/><path d="m10 12-2 2.5 2 2.5M14 12l2 2.5-2 2.5"/>': "file-code",
    '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M12 11v6M9 14h6"/>': "file",
}
# CSS masks (the rule's selector fragment) and the Tabler icon that replaces its picture.
CSS_MASKS = {
    '[data-i="Light"]': "sun", '[data-i="Dark"]': "moon", '[data-i="Match my computer"]': "device-desktop",
    '[data-i="Blank"]': "file", '[data-i="Step by step"]': "list-numbers", '[data-i="Checklist"]': "list-check",
    ".conn.failed": "circle-x", ".conn.ok": "circle-check", ".conn.untested": "info-circle",
    "details>summary::before": "chevron-right",
    ".pill.ok": "check", ".pill.warn": "alert-triangle", ".pill.bad": "circle-x", ".pill.info": "info-circle", ".pill.unk": "help-circle",
    ".chk.ok .ic": "check", ".chk.no .ic": "x",
}
SCRIPT_PATHS = {"M4 12l5 5L20 6": "check", "M6 6l12 12M18 6L6 18": "x", "M8 12h8": "minus"}


def agent_marks_css():
    lines = (ICONS / "agent-marks.css").read_text().splitlines()
    return "\n".join(l for l in lines if not l.startswith("/*"))


# --- the Sneck word and faces from the kit --------------------------------------------------------------
def wordmark_paths():
    svg = (KIT / "sneck-wordmark.svg").read_text()
    groups = re.findall(r'<g transform="([^"]+)"><path fill="#191917"( fill-rule="evenodd")? d="([^"]+)"/></g>', svg)
    return "".join(f'<g transform="{t}"><path fill="currentColor"{r} d="{d}"/></g>' for t, r, d in groups)


def lockup(width, height):
    return (f'<svg class="sk-logo" width="{width}" height="{height}" viewBox="0 -198.86 778.78 202.86" role="img" '
            f'aria-label="Sneck">{wordmark_paths()}</svg>')


def face(name, size, style):
    svg = (KIT / name).read_text()
    body = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1).strip().replace("\n", "")
    body = body.replace('id="t"', 'id="sk-face"').replace("url(#t)", "url(#sk-face)")
    return f'<svg class="sk-face" width="{size}" height="{size}" viewBox="0 0 256 256" aria-hidden="true" style="{style}">{body}</svg>'


LOGO_CSS = ".sk-logo{display:block;flex:none;color:var(--ink)}"


# --- one file ---------------------------------------------------------------------------------------------
def squeeze(s):
    return re.sub(r"\s+", " ", s).strip()


def edit(s):
    for old, new in COLOURS.items():
        s = re.sub(old, new, s, flags=re.I)

    # logo: the word in the header
    def logo(m):
        w, h = (111, 29) if m.group(1) == "121" else (115, 30)
        return lockup(w, h)
    s = re.sub(r'<svg class="jf-logo" width="(\d+)" height="\d+" viewBox="0 0 1070 256" role="img" aria-label="Jackfield">.*?</svg>', logo, s, flags=re.S)
    s = re.sub(r"/\* Jackfield lockup[^*]*\*/\s*\.jf-logo\{[^\n]*\}", "/* Sneck word (kit: branding/sneck/kit). */\n" + LOGO_CSS, s)

    # one spelling of the body-text token (some boards said --ink2, which is not declared where --ink-2 is)
    s = re.sub(r"--ink2\b", "--ink-2", s).replace("var(--ink-2,var(--ink-2))", "var(--ink-2)")

    # name
    s = s.replace("Jackfield", "Sneck").replace("~/.local/share/jackfield", "~/.local/share/sneck")
    s = s.replace("jackfield-backup", "sneck-backup").replace("Jackfield", "Sneck")

    # faces: awake on the first-launch card, asleep beside an empty Trash
    if "Welcome to Sneck" in s and "sk-face" not in s:
        s = re.sub(r'(<div style="font-size: 13px; color: var\(--mute\); margin-bottom: 8px">Welcome to Sneck</div>)',
                   lambda m: face("sneck-icon.svg", 48, "display:block;margin:0 0 12px") + m.group(1), s)
    s = s.replace('<p style="margin: 0; padding: 28px 22px; font-size: 14px; color: var(--ink-2)">Trash is empty.',
                  '<p style="margin: 0; padding: 28px 22px; font-size: 14px; color: var(--ink-2); display: flex; align-items: center; gap: 12px">'
                  + face("sneck-icon-asleep-small.svg", 32, "flex:none") + '<span>Trash is empty.')
    s = re.sub(r"(<span>Trash is empty\. Removed skills and copies replaced by a fix appear here\.)</p>", r"\1</span></p>", s)

    # agent marks: Tabler, one colour
    s = re.sub(r'^\[data-a="[^"\n]+"\](?:,\[data-a="[^"\n]+"\])*\{--agi:url\(.*?\)\}\n', "", s, flags=re.M)
    s = s.replace("span.ag[data-a],span.sm-ag[data-a]{align-content:center}\n", "")
    marks = agent_marks_css() + "\n"
    anchor = "span.agm[data-a]{"
    s = s.replace(anchor, marks + anchor, 1) if anchor in s else s.replace("</style>", marks + "</style>", 1)

    # CSS masks
    def mask_rule(m):
        block = m.group(0)
        for sel, icon in CSS_MASKS.items():
            if sel in m.group(1):
                return re.sub(r'url\("data:image/svg\+xml,[^"]*"\)', lambda _: mask_url(icon), block)
        return block
    s = re.sub(r"([^\n{}]+)\{[^{}]*url\(\"data:image/svg\+xml,[^{}]*\}", mask_rule, s)

    # drawn inline icons
    def inline(m):
        attrs, inner = m.group(1), squeeze(m.group(2))
        hit = INLINE.get(inner)
        if not hit:
            return m.group(0)
        name, extra = (hit, "") if isinstance(hit, str) else hit
        attrs = re.sub(r'\s(?:fill|stroke|stroke-width|stroke-linecap|stroke-linejoin|viewBox)="[^"]*"', "", attrs)
        if extra:
            attrs = re.sub(r'\sstyle="([^"]*)"', lambda k: f' style="{extra};{k.group(1)}"', attrs) if ' style="' in attrs else attrs + f' style="{extra}"'
        return (f'<svg{attrs} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
                f'stroke-linejoin="round">{tabler_inner(name)}</svg>')
    s = re.sub(r"<svg\b([^>]*)>(.*?)</svg>", lambda m: m.group(0) if "sk-logo" in m.group(1) or "sk-face" in m.group(1) else inline(m), s, flags=re.S)
    for old, name in SCRIPT_PATHS.items():
        s = re.sub(rf"\b(OK|NO|WAIT) = '{re.escape(old)}'", lambda m: f"{m.group(1)} = '{flat_d(name)}'", s)

    # the search board names its three icons in one line
    s = re.sub(r"const SKILL = '[^']*', ACT = '[^']*', PAGE = '[^']*';",
               lambda _: f"const SKILL = '{flat_d('layout-grid')}', ACT = '{flat_d('adjustments-horizontal')}', PAGE = '{flat_d('file')}';", s)

    # plain boxes: no thick line down one side
    s = s.replace("border: 1px solid var(--line); border-left: 3px solid var(--warn); background: var(--raise)",
                  "border: 0; background: var(--warn-soft)")
    s = s.replace("border-left: 3px solid var(--warn); background: var(--raise)", "background: var(--warn-soft)")
    s = s.replace("border:1px solid var(--line);border-left:3px solid var(--warn);background:var(--raise)", "border:0;background:var(--warn-soft)")
    s = s.replace(' style="border-left: 3px solid var(--bad)"', "")
    if "var(--warn-soft)" in s:
        if "--warn-soft:" not in s:
            s = s.replace("--warn:#8A4700", "--warn:#8A4700;--warn-soft:#FFF7EC", 1).replace("--warn:#F2B866", "--warn:#F2B866;--warn-soft:#241B10", 1)
    return s


def main():
    check = "--check" in sys.argv
    changed = 0
    for d in BOARDS:
        for f in sorted(d.glob("*.dc.html")):
            old = f.read_text()
            new = edit(old)
            if new != old:
                changed += 1
                if not check:
                    f.write_text(new)
    print(("would change " if check else "changed ") + f"{changed} boards")


if __name__ == "__main__":
    main()
