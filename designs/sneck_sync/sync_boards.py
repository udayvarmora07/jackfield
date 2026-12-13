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
  icons        the agents show their makers' own icons (branding/sneck/icons/agents); every other drawn icon
               becomes the exact Lucide 1.91.0 file (branding/sneck/icons/lucide)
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


# --- Lucide and the agents' own icons ---------------------------------------------------------------------
def lucide_inner(name):
    """The shapes inside a Lucide file, exactly as shipped (same reading as branding/sneck/icons/build.py)."""
    text = re.sub(r"<!--.*?-->", "", (ICONS / f"lucide/{name}.svg").read_text(), flags=re.S)
    return re.sub(r"\s*\n\s*", "", re.search(r"<svg[^>]*>(.*)</svg>", text, re.S).group(1)).replace(" />", "/>")


def lucide_paths(name):
    return re.findall(r'\bd="([^"]+)"', lucide_inner(name))


def mask_url(name):
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' "
           f"stroke-linecap='round' stroke-linejoin='round'>{lucide_inner(name).replace(chr(34), chr(39))}</svg>")
    return 'url("data:image/svg+xml,' + urllib.parse.quote(svg, safe="/:=' ,.-") + '")'


# Each drawn icon in the old boards (its shapes, whitespace squeezed) and the Lucide icon that replaces it.
INLINE = {
    '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>': "search",
    '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>': "moon",
    '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.4a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.1-2.4 3.6"/><path d="M12 17.3h.01"/>': "circle-question-mark",
    '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/>': "triangle-alert",
    '<path d="M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>': "triangle-alert",
    '<path d="M6 6l12 12M18 6L6 18"/>': "x",
    '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>': "trash-2",
    '<path d="M4 6h16M4 12h16M4 18h10"/>': "menu",
    '<path d="M4 6h16M4 12h10M4 18h6"/>': "menu",
    '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>': "layout-grid",
    '<circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5h.01"/>': "info",
    '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>': "info",
    '<path d="m15 6-6 6 6 6"/>': "chevron-left",
    '<path d="M5 12h14M13 6l6 6-6 6"/>': "arrow-right",
    '<path d="M12 5v14M5 12h14"/>': "plus",
    '<path d="M8 12h8M12 8v8"/><circle cx="12" cy="12" r="9"/>': "circle-plus",
    '<path d="M12 3 4 6v6c0 4.4 3.4 8.2 8 9 4.6-.8 8-4.6 8-9V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>': "shield-check",
    '<path d="m6 9 6 6 6-6"/>': "chevron-down",
    '<path d="m9 6 6 6-6 6"/>': "chevron-right",
    '<path d="M5 12.5l4.5 4.5L19 7.5"/>': "check",
    '<path d="m5 12.5 4.5 4.5L19 7.5"/>': "check",
    '<path d="M4 12l5 5L20 6"/>': "check",
    '<path d="M4 20h4L19 9l-4-4L4 16v4z"/>': "pencil",
    '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>': "refresh-cw",
    '<path d="M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5"/>': "refresh-cw",
    '<path d="M21 12a9 9 0 1 1-6.2-8.6"/>': "loader-circle",
    '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>': "history",
    '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>': "download",
    '<path d="M12 4v11m-5-5 5 5 5-5M5 20h14"/>': "download",
    '<path d="M12 15V4M7 9l5-5 5 5M5 20h14"/>': "upload",
    '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 10h16M10 10v10"/>': "table",
    '<path d="M3 7h6l2 2h10v10H3z"/>': "folder",
    '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>': "clock",
    '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>': "flask-conical",
    '<circle cx="8" cy="12" r="4"/><circle cx="16" cy="12" r="4"/>': "copy",
    '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>': "sliders-horizontal",
    '<path d="m3 7 2 2 4-4M3 15l2 2 4-4M13 7h8M13 15h8"/>': "list-checks",
    '<path d="M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0zM12 17v5"/>': "plug",
    '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>': "copy",
    '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M9 4v16M15 4v16" stroke-dasharray="2 2.4"/>': "square-dashed",
    '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>': "file-text",
    '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5"/><path d="m10 12-2 2.5 2 2.5M14 12l2 2.5-2 2.5"/>': "file-code",
    '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M12 11v6M9 14h6"/>': "file",
    # boards of the later rounds already carried Tabler shapes; they become the Lucide file as well
    '<path d="M12 3c.132 0 .263 0 .393 0a7.5 7.5 0 0 0 7.92 12.446a9 9 0 1 1 -8.313 -12.454l0 .008"/>': "moon",
    '<path d="M12 9v4"/><path d="M10.363 3.591l-8.106 13.534a1.914 1.914 0 0 0 1.636 2.871h16.214a1.914 1.914 0 0 0 1.636 -2.87l-8.106 -13.536a1.914 1.914 0 0 0 -3.274 0"/><path d="M12 16h.01"/>': "triangle-alert",
    '<path d="M18 6l-12 12"/><path d="M6 6l12 12"/>': "x",
    '<path d="M3 10a7 7 0 1 0 14 0a7 7 0 1 0 -14 0"/><path d="M21 21l-6 -6"/>': "search",
    '<path d="M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0"/><path d="M12 16v.01"/><path d="M12 13a2 2 0 0 0 .914 -3.782a1.98 1.98 0 0 0 -2.414 .483"/>': "circle-question-mark",
    '<path d="M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0"/><path d="M12 9h.01"/><path d="M11 12h1v4h1"/>': "info",
    '<path d="M4 5a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -4"/><path d="M14 5a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -4"/><path d="M4 15a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -4"/><path d="M14 15a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v4a1 1 0 0 1 -1 1h-4a1 1 0 0 1 -1 -1l0 -4"/>': "layout-grid",
    '<path d="M4 6l16 0"/><path d="M4 12l16 0"/><path d="M4 18l16 0"/>': "menu",
    '<path d="M4 7l16 0"/><path d="M10 11l0 6"/><path d="M14 11l0 6"/><path d="M5 7l1 12a2 2 0 0 0 2 2h8a2 2 0 0 0 2 -2l1 -12"/><path d="M9 7v-3a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v3"/>': "trash-2",
    '<path d="M9 6l6 6l-6 6"/>': "chevron-right",
    '<path d="M3.06 13a9 9 0 1 0 .49 -4.087"/><path d="M3 4.001v5h5"/><path d="M11 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>': "history",
    '<path d="M5 12l5 5l10 -10"/>': "check",
    '<path d="M12 5l0 14"/><path d="M5 12l14 0"/>': "plus",
    '<path d="M5 12l14 0"/><path d="M13 18l6 -6"/><path d="M13 6l6 6"/>': "arrow-right",
}
# CSS masks (the rule's selector fragment) and the Lucide icon that replaces its picture.
CSS_MASKS = {
    '[data-i="Light"]': "sun", '[data-i="Dark"]': "moon", '[data-i="Match my computer"]': "monitor",
    '[data-i="Blank"]': "file", '[data-i="Step by step"]': "list-ordered", '[data-i="Checklist"]': "list-checks",
    ".conn.failed": "circle-x", ".conn.ok": "circle-check", ".conn.untested": "info",
    "details>summary::before": "chevron-right",
    ".pill.ok": "check", ".pill.warn": "triangle-alert", ".pill.bad": "circle-x", ".pill.info": "info", ".pill.unk": "circle-question-mark",
    ".chk.ok .ic": "check", ".chk.no .ic": "x",
}
STROKE = "1.5"
BLOCK_START, BLOCK_END = "/* Official agent icons", "/* end agent icons */\n"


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


def inline_icons(s):
    """Every drawn (or Tabler) inline icon whose shapes are in INLINE becomes the exact Lucide file."""
    def inline(m):
        attrs, inner = m.group(1), squeeze(m.group(2))
        hit = INLINE.get(inner)
        if not hit:
            return m.group(0)
        attrs = re.sub(r'\s(?:fill|stroke|stroke-width|stroke-linecap|stroke-linejoin|viewBox)="[^"]*"', "", attrs)
        return (f'<svg{attrs} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="{STROKE}" stroke-linecap="round" '
                f'stroke-linejoin="round">{lucide_inner(hit)}</svg>')
    return re.sub(r"<svg\b([^>]*)>(.*?)</svg>", lambda m: m.group(0) if "sk-logo" in m.group(1) or "sk-face" in m.group(1) else inline(m), s, flags=re.S)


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

    # agent icons: the makers' own, whole (branding/sneck/icons/agent-marks.css), then the places in the small tile
    s = re.sub(re.escape(BLOCK_START) + r".*?" + re.escape(BLOCK_END), "", s, flags=re.S)
    s = re.sub(r'^\[data-a="[^"\n]+"\](?:,\[data-a="[^"\n]+"\])*\{--agi:url\(.*?\)\}\n', "", s, flags=re.M)
    s = s.replace("span.ag[data-a],span.sm-ag[data-a]{align-content:center}\n", "")
    marks = BLOCK_START + " and Lucide 1.91.0, built by branding/sneck/icons/build.py. */\n" + agent_marks_css() + "\n" + BLOCK_END
    # last in the page's own style sheet, so that it wins over the board's older agent rules
    i = s.rfind("</style>")
    s = s[:i] + "\x00MARKS\x00" + s[i:] if i >= 0 else s

    # CSS masks
    def mask_rule(m):
        block = m.group(0)
        for sel, icon in CSS_MASKS.items():
            if sel in m.group(1):
                return re.sub(r'url\("data:image/svg\+xml,[^"]*"\)', lambda _: mask_url(icon), block)
        return block
    s = re.sub(r"([^\n{}]+)\{[^{}]*url\(\"data:image/svg\+xml,[^{}]*\}", mask_rule, s)

    s = inline_icons(s)

    # icons a script switches (the rule ticks, the search results): the exact Lucide paths
    ok, no, wait = lucide_paths("check")[0], lucide_paths("x"), lucide_paths("minus")[0]
    s = re.sub(r"const OK = '[^']*', NO = '[^']*', WAIT = '[^']*';",
               lambda _: f"const OK = '{ok}', NO = '{no[0]}', NO2 = '{no[1]}', WAIT = '{wait}';", s)
    s = re.sub(r"(icon2: [^,]+, )\1+", r"\1", s)
    if "icon2:" not in s:
        s = s.replace("icon: empty ? WAIT : (pass ? OK : NO),", "icon: empty ? WAIT : (pass ? OK : NO), icon2: (!empty && !pass) ? NO2 : '',")
        s = s.replace("icon: kind === 'ok' ? OK : (kind === 'no' ? NO : WAIT),", "icon: kind === 'ok' ? OK : (kind === 'no' ? NO : WAIT), icon2: kind === 'no' ? NO2 : '',")
    s = re.sub(r'<path d="\{\{ (\w+)\.icon \}\}"/>(?!<path d="\{\{ \1\.icon2)', r'<path d="{{ \1.icon }}"/><path d="{{ \1.icon2 }}"/>', s) if "NO2" in s else s

    # the search board names its three icons in one line and draws one svg for all of them
    def search_icons(m):
        return "const SKILL = 'skill', ACT = 'act', PAGE = 'page';"
    if "const SKILL = '" in s and "ACT = '" in s:
        s = re.sub(r"const SKILL = '[^']*', ACT = '[^']*', PAGE = '[^']*';", search_icons, s)
        s = s.replace("icon, sel: k === sel", "icon, isSkill: icon === SKILL, isAct: icon === ACT, isPage: icon === PAGE, sel: k === sel")
        one = lambda k: ('<sc-if value="{{ r.%s }}" hint-placeholder-val="{{ false }}"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                         'stroke-width="%s" stroke-linecap="round" stroke-linejoin="round">%s</svg></sc-if>')
        s = re.sub(r'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="\{\{ r\.icon \}\}"/></svg>',
                   lambda _: (one("isSkill") % ("isSkill", STROKE, lucide_inner("layout-grid"))) + (one("isAct") % ("isAct", STROKE, lucide_inner("zap")))
                   + (one("isPage") % ("isPage", STROKE, lucide_inner("file"))), s)

    # plain boxes: no thick line down one side
    s = s.replace("border: 1px solid var(--line); border-left: 3px solid var(--warn); background: var(--raise)",
                  "border: 0; background: var(--warn-soft)")
    s = s.replace("border-left: 3px solid var(--warn); background: var(--raise)", "background: var(--warn-soft)")
    s = s.replace("border:1px solid var(--line);border-left:3px solid var(--warn);background:var(--raise)", "border:0;background:var(--warn-soft)")
    s = s.replace(' style="border-left: 3px solid var(--bad)"', "")
    if "var(--warn-soft)" in s:
        if "--warn-soft:" not in s:
            s = s.replace("--warn:#8A4700", "--warn:#8A4700;--warn-soft:#FFF7EC", 1).replace("--warn:#F2B866", "--warn:#F2B866;--warn-soft:#241B10", 1)
    return s.replace("\x00MARKS\x00", marks)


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
