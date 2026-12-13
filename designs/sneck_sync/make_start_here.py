#!/usr/bin/env python3
"""Write the "Start here" board of the Sneck canvas from designs/current-boards.json.

Output: designs/publish/canvas/project/Start-here.dc.html. Run it again after the manifest changes; it rewrites the
whole file. The board is plain markup (no script logic), light only, in the Sneck tokens.
"""
from __future__ import annotations

import html
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sync_boards as sb  # noqa: E402

ROOT = sb.ROOT
MANIFEST = ROOT / "designs/current-boards.json"
OUT = ROOT / "designs/publish/canvas/project/Start-here.dc.html"

W, H = 1440, 1620

# Which group each current board belongs to (by id prefix / number).
def group(i: str) -> str:
    if i.startswith("ATA-"):
        return "Agent tracking"
    if i.startswith("A"):
        return "Main screens"
    n = int(re.match(r"TA-(\d+)", i).group(1))
    if n <= 8:
        return "Advanced tools"
    if n <= 33:
        return "Backups and dialogs"
    return "AI beside the thing it helps"


ORDER = ["Main screens", "Agent tracking", "Advanced tools", "Backups and dialogs", "AI beside the thing it helps"]
TITLES = {  # short, plain names; the canvas titles carry numbers and tweak notes
    "TA-46C": "Add to agent: a drawer on the dialog",
    "TA-47C": "Add to agent: one object",
    "TA-48": "Why didn’t it run: drawer",
    "TA-49": "Profiles: suggest from a project",
    "TA-50": "Add project: two AI steps",
    "TA-51": "Install review: explain, second opinion",
}


def short(i: str, title: str) -> str:
    if i in TITLES:
        return TITLES[i]
    t = re.sub(r"^\S+ · ", "", title)
    t = re.sub(r"^S\d+\+? ", "", t)
    t = re.sub(r" \(tweak.*$", "", t)
    return t[0].upper() + t[1:]


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def build() -> str:
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    groups: dict[str, list[tuple[str, str]]] = {g: [] for g in ORDER}
    for e in m["current"]:
        groups[group(e["id"])].append((e["id"], short(e["id"], e["title"])))
    cols = [ORDER[0:3], ORDER[3:5]]
    sup = "; ".join(f'<span class="id">{esc(e["id"])}</span> → <span class="id">{esc(e["replacedBy"])}</span>' for e in m["superseded"])

    def block(g: str) -> str:
        rows = "".join(f'<li><span class="id">{esc(i)}</span><span>{esc(t)}</span></li>' for i, t in groups[g])
        return f'<section><h3>{esc(g)}</h3><ul>{rows}</ul></section>'

    boards = "".join(f'<div class="col">{"".join(block(g) for g in c)}</div>' for c in cols)
    css = """
body{margin:0}
.sh{--bg:#F6F6F3;--surface:#FFFFFF;--line:#ECECE9;--ink:#191917;--ink-2:#3B3B37;--mute:#666660;--accent:#205684;--accent-soft:#E9F1F9;--warn:#8A4700;--warn-soft:#FFF7EC;--font-sans:"IBM Plex Sans",system-ui,sans-serif;--font-mono:"IBM Plex Mono",ui-monospace,monospace;box-sizing:border-box;width:%dpx;min-height:%dpx;background:var(--bg);color:var(--ink);font:400 14px/1.5 var(--font-sans);padding:56px 64px 64px}
.sh *{box-sizing:border-box}
.sk-logo{display:block;flex:none;color:var(--ink)}
.sh h1{margin:28px 0 0;font:600 30px/1.2 var(--font-sans);letter-spacing:-.01em}
.sh h2{margin:0 0 12px;font:600 19px/1.3 var(--font-sans)}
.sh h3{margin:0 0 8px;font:600 15px/1.3 var(--font-sans)}
.sh p{margin:0 0 10px;max-width:620px;color:var(--ink-2)}
.rule{margin:24px 0 0;max-width:1312px;padding:22px 26px;border-radius:12px;background:var(--accent-soft);font:600 21px/1.4 var(--font-sans);color:var(--ink)}
.grid{display:grid;grid-template-columns:400px 1fr 1fr;gap:56px;margin-top:40px;align-items:start}
.col>section{margin:0 0 28px}.col>section:last-child{margin-bottom:0}
.sh ul{margin:0;padding:0;list-style:none}
.sh li{display:grid;grid-template-columns:62px 1fr;gap:8px;padding:4px 0;color:var(--ink-2)}
.id{font:500 12.5px/1.7 var(--font-mono);color:var(--ink)}
.sh dl{margin:0}.sh dt{margin:14px 0 2px;font:600 14px/1.4 var(--font-sans);color:var(--ink)}.sh dd{margin:0;color:var(--ink-2);max-width:380px}
.sh code{font:500 12.5px/1.4 var(--font-mono);color:var(--ink)}
.behind{margin-top:30px;padding:16px 18px;border-radius:10px;background:var(--warn-soft)}
.behind h3{color:var(--warn)}
.behind li{grid-template-columns:1fr;padding:3px 0}
.old{margin-top:40px;max-width:1312px}
.old p{max-width:1312px;line-height:1.9}
""" % (W, H)
    body = f"""
<div class="sh">
{sb.lockup(115, 30)}
<h1>Start here</h1>
<div class="rule">Build only from the current boards and the design system. If the app and a board disagree, the board wins until the board is changed.</div>
<div class="grid">
<div class="col">
<h2>Where each thing lives</h2>
<dl>
<dt>Screens</dt><dd>This canvas. The current boards are listed here. Each has a dark twin with the same number (D, ATD or TD instead of A, ATA or TA).</dd>
<dt>Look and parts</dt><dd>The Sneck design system: colours, type, spacing and every component. Its values equal <code>design/tokens.json</code>.</dd>
<dt>Name and logo</dt><dd><code>branding/sneck/kit</code>. The n is a door with a face. Awake on the first-launch card, asleep beside an empty Trash, never on a status square.</dd>
<dt>Icons</dt><dd><code>branding/sneck/icons</code>: each agent shows its maker’s own icon, whole; every other icon is Lucide 1.91.0, copied exactly. Nobody draws an icon.</dd>
<dt>Colour and type</dt><dd>Accent #205684 on light, #98C3EC on dark. IBM Plex Sans and IBM Plex Mono only.</dd>
<dt>Differences from the app</dt><dd><code>designs/SYNC-2026-12-13.md</code> lists every one, with which side is right.</dd>
</dl>
<div class="behind">
<h3>The app is behind on these</h3>
<ul>
<li><span>Agent icons are still the old drawn company logos.</span></li>
<li><span>Icons are still drawn by hand, not Lucide.</span></li>
<li><span>The phone header shows only the symbol; the boards show the word.</span></li>
</ul>
</div>
</div>
{boards}
</div>
<div class="old">
<h2>Still on the canvas, but a later board replaces them</h2>
<p>{sup}.</p>
<p>Open the board on the right of the arrow. The boards in the rows for earlier rounds, and the colour and type explorations, are history. Do not build from them.</p>
</div>
</div>
"""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Start here</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&amp;family=IBM+Plex+Mono:wght@400;500;600&amp;display=swap" rel="stylesheet">
<style>{css}</style>
</helmet>
{body}
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{{"$preview":{{"width":{W},"height":{H}}}}}'>
class Component extends DCLogic {{
renderVals() {{
return {{}};
}}
}}
</script>
</body>
</html>
"""


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(), encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
