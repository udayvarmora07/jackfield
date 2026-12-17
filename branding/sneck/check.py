#!/usr/bin/env python3
"""Check the built kit. Usage: python3 check.py   (needs resvg-py and pillow)"""
import hashlib
import io
import pathlib
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import resvg_py
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE / "kit"
bad = []


def say(ok, text):
    print("ok  " if ok else "FAIL", text)
    if not ok:
        bad.append(text)


def light(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c)
    return .2126 * r + .7152 * g + .0722 * b


def ratio(a, b):
    x, y = sorted((light(a), light(b)))
    return (y + .05) / (x + .05)


def shot(f, w):
    return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=f.read_text(), width=w)))).convert("RGBA")


svgs = sorted(KIT.rglob("*.svg"))
text = {f: f.read_text() for f in svgs}
say(all(ET.fromstring(t) is not None for t in text.values()), f"{len(svgs)} SVG files parse")
say(not any(w in t for t in text.values() for w in ("<text", "<image", "filter", "gradient", "http://www.w3.org/1999/xlink")), "outlines only: no live text, pictures, filters or gradients")
say(max(map(len, text.values())) < 8000, f"largest SVG is {max(map(len, text.values()))} bytes")
q = shot(KIT / "svg/sneck-symbol.svg", 256)
s = 240 / 168
y = 128 + 154 * s / 2
say(all(q.getpixel((round(8 + x * s), round(y - 100 * s)))[3] == 0 for x in (41, 129)), "the eyes are real holes")
say(q.getpixel((round(8 + 85 * s), round(y - 30 * s)))[3] == 0, "the nose is a real opening")
for n, size in (("favicon-16", 16), ("favicon-32", 32), ("favicon-48", 48), ("apple-touch-icon", 180), ("icon-192", 192), ("icon-512", 512), ("maskable-512", 512)):
    say(Image.open(KIT / f"web/{n}.png").size == (size, size), f"{n}.png is {size} px")
say(Image.open(KIT / "web/favicon.ico").info["sizes"] == {(16, 16), (32, 32), (48, 48)}, "favicon.ico holds 16, 32 and 48 px")
say(all(Image.open(KIT / f).mode == "RGB" for f in ("web/apple-touch-icon.png", "web/maskable-512.png")), "Apple and maskable icons have no transparency")
for a, b, need, what in (("#191917", "#7BA7C9", 4.5, "black on Cottage blue"), ("#FFFFFF", "#191917", 4.5, "white eyes on the black face"), ("#205684", "#F6F6F3", 4.5, "deep blue text on the page"), ("#98C3EC", "#121211", 4.5, "light blue text on the dark page"), ("#FFFFFF", "#205684", 4.5, "white text on the main button"), ("#0A1F2E", "#98C3EC", 4.5, "dark text on the dark-theme button")):
    say(ratio(a, b) >= need, f"{what}: {ratio(a, b):.1f} to 1")
with tempfile.TemporaryDirectory() as t:
    subprocess.run([sys.executable, str(HERE / "build.py"), t], check=True, capture_output=True)
    same = all(hashlib.sha256((KIT / f.relative_to(t)).read_bytes()).digest() == hashlib.sha256(f.read_bytes()).digest() for f in pathlib.Path(t).rglob("*") if f.is_file())
say(same, "building again gives the same bytes")
sys.exit(bool(bad))
