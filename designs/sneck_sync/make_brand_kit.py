#!/usr/bin/env python3
"""Write the Sneck brand kit page (designs/publish/brand-kit/index.html) from branding/sneck/kit.

The page is one self-contained HTML file for the "Brand Kit" artifact. It inlines the kit's SVG files and the Lucide
icons of the three places, so it needs nothing from the repository when it is opened. Run it again after the kit
changes; it rewrites the whole file.
"""
from __future__ import annotations

import html
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
KIT = ROOT / "branding/sneck/kit"
ICONS = ROOT / "branding/sneck/icons"
OUT = ROOT / "designs/publish/brand-kit/index.html"

_n = 0


def svg(name: str, width: int | None = None, label: str | None = None) -> str:
    """A kit svg inlined, with its clip id made unique so several can sit on one page."""
    global _n
    _n += 1
    s = (KIT / "svg" / name).read_text(encoding="utf-8").strip()
    s = re.sub(r"<\?xml[^>]*\?>\s*", "", s)
    s = s.replace('id="t"', f'id="t{_n}"').replace("url(#t)", f"url(#t{_n})")
    if width:
        s = re.sub(r"<svg ", f'<svg width="{width}" ', s, count=1)
    if label is not None:
        s = re.sub(r'aria-label="[^"]*"', f'aria-label="{html.escape(label)}"', s, count=1)
    return s


def lucide(name: str, size: int = 20) -> str:
    t = re.sub(r"<!--.*?-->", "", (ICONS / "lucide" / f"{name}.svg").read_text(encoding="utf-8"), flags=re.S)
    inner = re.sub(r"\s*\n\s*", "", re.search(r"<svg[^>]*>(.*)</svg>", t, re.S).group(1))
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{inner}</svg>')


PLACES = [("Shared folder", "folder"), ("This project", "folder-git-2"), ("A custom agent", "square-dashed")]

FILES = [
    ("White or pale page", "svg/sneck-wordmark.svg"), ("Dark page", "svg/sneck-wordmark-dark.svg"),
    ("On Cottage blue", "svg/sneck-wordmark-on-blue.svg"), ("README, follows the reader’s theme", "svg/sneck-wordmark-adaptive.svg"),
    ("App icon, avatar", "svg/sneck-icon.svg, png/sneck-avatar-512.png"), ("Anything under 40 px", "the -small files, web/favicon.svg"),
    ("Off, empty, nothing to do", "the -asleep files"), ("One-colour print", "the -black and -white files"),
    ("GitHub social preview", "png/sneck-social-1280x640.png"), ("Browser and phone icons", "everything in web/"),
]

DONT = [
    "Change the face. It has two states, awake and asleep.",
    "Recolour the letters. They are ink, off-white, black or white.",
    "Use Cottage blue for text or thin lines. It is too pale to read on white.",
    "Put the face on the status squares in the app. Every status needs its word.",
    "Add shadows, gradients, outlines or a tilt.",
    "Retype the word in a font. Use the files.",
]


def page() -> str:
    rows_colour = [
        ("#7BA7C9", "Cottage blue", "Icon tile and large fields. 2.6 to 1 on white, so never text or thin lines."),
        ("#191917", "Ink", "The logo and text. 6.9 to 1 on Cottage blue."),
        ("#FFFFFF", "White", "The eyes when the logo sits on blue."),
        ("#C9C9C6", "Asleep grey", "The tile when it is off."),
    ]
    rows_app = [
        ("#205684", "On, light pages", "Marks, links and buttons. White text on it is 7.7 to 1."),
        ("#98C3EC", "On, dark pages", "Marks, links and buttons. #0A1F2E text on it is 9.1 to 1."),
        ("#E9F1F9", "Selected, light", "The selected square and soft panels."),
        ("#1F2D3A", "Selected, dark", "The selected square and soft panels."),
    ]

    def sw(rows):
        return "".join(
            f'<tr><td><span class="sw" style="background:{h}"></span><code>{h}</code></td><th scope="row">{html.escape(n)}</th><td>{html.escape(u)}</td></tr>'
            for h, n, u in rows)

    sizes = "".join(f'<div class="sz">{svg("sneck-icon.svg", s, "Sneck icon")}<small>{s} px</small></div>' for s in (128, 64, 48)) + \
            "".join(f'<div class="sz">{svg("sneck-icon-small.svg", s, "Sneck icon, small drawing")}<small>{s} px</small></div>' for s in (32, 24, 16))
    marks = "".join(f'<li>{lucide(i)}<span>{html.escape(n)}</span><code>{i}</code></li>' for n, i in PLACES)
    files = "".join(f"<tr><th scope=\"row\">{html.escape(w)}</th><td><code>{html.escape(f)}</code></td></tr>" for w, f in FILES)
    dont = "".join(f"<li>{html.escape(d)}</li>" for d in DONT)

    css = """
:root{--bg:#F6F6F3;--surface:#FFFFFF;--raise:#F5F5F3;--ink:#191917;--ink-2:#3B3B37;--mute:#666660;--line:#ECECE9;--accent:#205684;--accent-soft:#E9F1F9;
--sans:"IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif;--mono:"IBM Plex Mono",ui-monospace,Menlo,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#121211;--surface:#1A1A19;--raise:#222220;--ink:#EDEDEA;--ink-2:#CFCFCA;--mute:#B0B0A9;--line:#2C2C2A;--accent:#98C3EC;--accent-soft:#1F2D3A;color-scheme:dark}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:400 16px/1.6 var(--sans);-webkit-font-smoothing:antialiased}
.wrap{max-width:1040px;margin:0 auto;padding:56px 24px 88px}
h1{margin:28px 0 12px;font:600 36px/1.15 var(--sans);letter-spacing:-.02em}
h2{margin:0 0 12px;font:600 22px/1.3 var(--sans);letter-spacing:-.01em}
p{margin:0 0 12px;max-width:66ch;color:var(--ink-2)}
code{font:500 13px/1.4 var(--mono);color:var(--ink)}
section{padding:44px 0 0}
.lead{font-size:18px;max-width:62ch}
.logo{color:var(--ink)}
.logo svg{display:block;height:auto}
.grounds{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}
.ground{display:grid;place-items:center;min-height:170px;border-radius:12px;padding:24px;border:1px solid var(--line)}
.ground svg{width:100%;max-width:230px;height:auto}
.g-light{background:#FFFFFF}.g-dark{background:#121211}.g-blue{background:#7BA7C9}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.exhibit{display:flex;align-items:center;gap:20px;background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:22px}
.exhibit p{margin:0;color:var(--ink-2)}.exhibit strong{display:block;color:var(--ink);font-weight:600}
.sizes{display:flex;flex-wrap:wrap;align-items:flex-end;gap:26px;background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:24px}
.sz{display:grid;justify-items:center;gap:8px}.sz small{font:400 12px/1 var(--mono);color:var(--mute)}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600}tbody tr:last-child th,tbody tr:last-child td{border-bottom:0}
.tbl{background:var(--surface);border:1px solid var(--line);border-radius:12px;overflow-x:auto}
.sw{display:inline-block;width:18px;height:18px;border-radius:4px;vertical-align:-4px;margin-right:8px;box-shadow:inset 0 0 0 1px rgba(127,127,127,.4)}
ul.plain{margin:0;padding:0;list-style:none;display:grid;gap:8px;max-width:66ch;color:var(--ink-2)}
ul.marks{margin:0;padding:0;list-style:none;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px 24px}
ul.marks li{display:grid;grid-template-columns:20px 1fr auto;gap:10px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line);color:var(--ink-2)}
ul.marks svg{color:var(--ink-2)}
.note{background:var(--accent-soft);border-radius:10px;padding:14px 18px;max-width:66ch;color:var(--ink)}
a{color:var(--accent);text-underline-offset:3px}
@media (max-width:760px){.grounds,.pair,ul.marks{grid-template-columns:1fr}}
"""
    logo = svg("sneck-wordmark-adaptive.svg", 190, "Sneck")
    body = f"""
<div class="wrap">
<div class="logo">{logo}</div>
<h1>Sneck brand kit</h1>
<p class="lead">A sneck is a door latch in the north of England and Scotland. The word also means a nose. The n is a door with a face, and the gap you would walk through is its nose. It is awake when something is on and asleep when it is off.</p>
<p>The maintainer chose the name, the drawing (1A, the n is the face) and Cottage blue on 12 December 2026. The files are in <code>branding/sneck/kit</code> in the repository; this page shows them. It replaces the Jackfield brand kit.</p>

<section><h2>The logo on any ground</h2>
<div class="grounds">
<div class="ground g-light">{svg("sneck-wordmark.svg", None, "Sneck")}</div>
<div class="ground g-dark">{svg("sneck-wordmark-dark.svg", None, "Sneck")}</div>
<div class="ground g-blue">{svg("sneck-wordmark-on-blue.svg", None, "Sneck")}</div>
</div></section>

<section><h2>Awake when it is on, asleep when it is off</h2>
<div class="pair">
<div class="exhibit">{svg("sneck-icon.svg", 96, "Sneck icon, awake")}<p><strong>Awake</strong>On the first-launch card and as the app icon.</p></div>
<div class="exhibit">{svg("sneck-icon-asleep.svg", 96, "Sneck icon, asleep")}<p><strong>Asleep</strong>Beside an empty Trash, and wherever there is nothing to do.</p></div>
</div></section>

<section><h2>Small sizes</h2>
<p>Below 40 px the icon switches to a drawing made for few pixels, with its edges on whole pixels at 16 and 32 px. The icon is never smaller than 16 px.</p>
<div class="sizes">{sizes}</div></section>

<section><h2>Size and clear space</h2>
<p>Keep clear space on every side of half the height of the letter s. The word is at least 80 px wide; below that, use the icon.</p></section>

<section><h2>Colour</h2>
<div class="tbl"><table><tbody>{sw(rows_colour)}</tbody></table></div>
<p style="margin-top:16px">In the app, On marks, links and buttons use a deeper shade of the same blue, because Cottage blue is too pale for text.</p>
<div class="tbl"><table><tbody>{sw(rows_app)}</tbody></table></div>
<p style="margin-top:16px">Cottage blue was sampled from a photo of the door of Blue Door Cottage, Lower Lelant, Cornwall (Mutney, Wikimedia Commons, CC BY-SA 4.0). All values are in <code>colours.json</code> and <code>design/tokens.json</code>.</p></section>

<section><h2>Type</h2>
<p>The s, e, c and k are Bricolage Grotesque ExtraBold (SIL Open Font License 1.1), turned into outlines. The n is drawn. The word is a drawing, not a font, so never retype it. The app uses IBM Plex Sans for words and IBM Plex Mono for paths and file text, and nothing else.</p></section>

<section><h2>Icons</h2>
<p>Every icon in the app that is not an agent's is a Lucide icon (version 1.91.0, ISC licence), copied exactly and drawn with a 1.5 px line in the text colour. The files and the list the app uses are in <code>branding/sneck/icons</code>. Nobody draws, traces, recolours or edits an icon, and no other library is mixed in. The Sneck logo and the status marks in the Skills table (dot, ring, diamond, dash, cross) are shapes of the design system, not icons.</p>
<p>Shared folder, This project and a custom agent are places, not products, so each is a Lucide icon in a small tile:</p>
<ul class="marks">{marks}</ul></section>

<section><h2>Agents</h2>
<p>Each agent shows its maker’s own current icon, whole and in its own colours, at 20 px or larger, always beside the agent’s name. No tint, no tile, no border, no shadow. OpenCode and Cursor have a light and a dark file. The files are in <code>branding/sneck/icons/agents</code>, with where each came from. Wherever the app names an agent, it also says: “Agent names and logos belong to their owners. Sneck is not made or endorsed by them.” Permission from the makers is still to be asked before the public release, so this page does not show their icons.</p></section>

<section><h2>In the app</h2>
<div class="note">The face appears on the first-launch card (awake) and beside an empty Trash (asleep). It never appears on a status square, because every status needs its word.</div></section>

<section><h2>Which file to use</h2>
<div class="tbl"><table><tbody>{files}</tbody></table></div></section>

<section><h2>Please don’t</h2>
<ul class="plain">{dont}</ul></section>

<section><h2>Names before this one</h2>
<p>Skills Manager was the first name. Jackfield replaced it in November 2026, with the Field J logo; that work is kept on the Name and Logo page. Sneck replaced Jackfield on 12 December 2026.</p></section>

<section><h2>Not done</h2>
<p>The name and the drawing have had a basic search, not a legal trademark check.</p></section>
</div>
"""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sneck Brand Kit</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600&display=swap">
<style>{css}</style></head>
<body>{body}</body></html>
"""


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page(), encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT), OUT.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
