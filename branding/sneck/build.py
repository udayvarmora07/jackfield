#!/usr/bin/env python3
"""Build the Sneck logo kit from one drawing.

Usage: python3 build.py [OUT_DIR]      (default: kit/ beside this file)
SVG files need only the standard library. PNG and ICO files also need
`resvg-py` and `pillow`; without them the script says so and skips them.

Drawing units: x-height 150, baseline at y = 0, up is negative. The n is the
face: its own gap is the nose, and the eyes are real holes.
"""
import io
import json
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
LETTERS = json.loads((HERE / "letters.json").read_text())
INK, PAPER, BLUE, GREY, WHITE, BLACK = "#191917", "#EDEDEA", "#7BA7C9", "#C9C9C6", "#FFFFFF", "#000000"
TOP, XH, WIDE, STEM = 154, 150, 168, 44  # round tops overshoot the x-height by 4
GAPS = (14, 14, 10, 13)  # s-n, n-e, e-c, c-k; the two round letters sit closer


def num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") or "0"


def outline(middle, slot, top):
    """The n: square corner, notch, round shoulder, and an opening for the nose."""
    r, s = WIDE * .465, slot / 2
    m = WIDE - r
    d, y = m - STEM, -XH + 17
    q = y + TOP
    return (f"M0 0V{-XH}H{STEM}V{num(y)}C{num(STEM + d * .28)} {num(y - q * .68)} {num(STEM + d * .62)} {-TOP} {num(m)} {-TOP}"
            f"C{num(m + r * .56)} {-TOP} {WIDE} {num(-TOP + r * .46)} {WIDE} {num(-TOP + r * 1.08)}V0"
            f"H{num(middle + s)}V{num(-top + s)}A{num(s)} {num(s)} 0 0 0 {num(middle - s)} {num(-top + s)}V0Z")


def circle(x, y, r):
    return f"M{num(x - r)} {num(y)}A{num(r)} {num(r)} 0 1 0 {num(x + r)} {num(y)}A{num(r)} {num(r)} 0 1 0 {num(x - r)} {num(y)}Z"


def lid(x, y, r):
    """A closed eye: a thick curve with round ends, drawn as an outline."""
    q, t = r * 1.12, r * .36  # half width, half thickness
    dx, dy = q, q + 2
    n = math.hypot(dx, dy)
    ox, oy = t * dy / n, t * dx / n  # offset along the normal at the ends
    drop = t * n / dx  # the same offset measured on the axis
    a, b = y - 2, y + q
    return (f"M{num(x - q + ox)} {num(a - oy)}Q{num(x)} {num(b - drop)} {num(x + q - ox)} {num(a - oy)}"
            f"A{num(t)} {num(t)} 0 0 1 {num(x + q + ox)} {num(a + oy)}Q{num(x)} {num(b + drop)} {num(x - q - ox)} {num(a + oy)}A{num(t)} {num(t)} 0 0 1 {num(x - q + ox)} {num(a - oy)}Z")


def face(awake=True, small=False):
    """(body with eye holes, the eyes alone). The small cut is drawn on 12 units to a pixel."""
    middle, slot, top, half, ey, r = (84, 48, 72, 42, 102, 19.5) if small else (85, 48, 84, 44, 100, 17)
    eye = circle if awake else lid
    eyes = eye(middle - half, -ey, r) + eye(middle + half, -ey, r)
    return outline(middle, slot, top) + eyes, eyes


def path(d, fill, extra=""):
    return f'<path fill="{fill}"{extra} d="{d}"/>'


def word(ink, eye=None, awake=True):
    """The whole word; eye=None leaves the eyes as holes."""
    body, eyes = face(awake)
    out, x = "", 0
    for ch, gap in zip("sneck", (*GAPS, 0)):
        if ch == "n":
            part = (path(eyes, eye, f' stroke="{eye}" stroke-width="2"') if eye else "") + path(body, ink, ' fill-rule="evenodd"')
            w = WIDE
        else:
            part, w = path(LETTERS[ch]["d"], ink), LETTERS[ch]["w"]
        out += f'<g transform="translate({num(x)} 0)">{part}</g>'
        x += w + gap
    return out, x


def svg(box, body, title="Sneck", head=""):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" role="img" aria-label="{title}">\n{head}{body}\n</svg>\n'


def wordmark(ink, eye=None, awake=True, pad=0, head=""):
    body, w = word(ink, eye, awake)
    return svg(f"{-pad} {num(-198.86 - pad)} {num(w + 2 * pad)} {num(198.86 + 4 + 2 * pad)}", body, head=head)


def symbol(ink, eye=None, awake=True, small=False):
    body, eyes = face(awake, small)
    s = 240 / WIDE
    art = (path(eyes, eye, f' stroke="{eye}" stroke-width="2"') if eye else "") + path(body, ink, ' fill-rule="evenodd"')
    return svg("0 0 256 256", f'<g transform="translate(8 {num(128 + TOP * s / 2)}) scale({num(s)})">{art}</g>')


def icon(ground=BLUE, ink=INK, eye=WHITE, awake=True, small=False, radius=56):
    """The n stands on the bottom edge of the tile, like a door on its step."""
    body, eyes = face(awake, small)
    share = 224 if small else 196
    s, r = share / WIDE, 48 if small and radius else radius
    clip = f'<defs><clipPath id="t"><rect width="256" height="256" rx="{r}"/></clipPath></defs>\n' if r else ""
    art = f'<rect width="256" height="256" fill="{ground}"/><g transform="translate({num(128 - share / 2)} 256) scale({s:.5f})">{path(eyes, eye, f""" stroke="{eye}" stroke-width="2" """.rstrip())}{path(body, ink, """ fill-rule="evenodd" """.rstrip())}</g>'
    return svg("0 0 256 256", f'<g clip-path="url(#t)">{art}</g>' if r else art, head=clip)


def card(w, h, height, ground=BLUE):
    body, width = word(INK, WHITE)
    s = height / 202.86
    return svg(f"0 0 {w} {h}", f'<rect width="{w}" height="{h}" fill="{ground}"/><g transform="translate({num((w - width * s) / 2)} {num(h / 2 + height * .44 - 4 * s)}) scale({num(s)})">{body}</g>')


ADAPT = f"<style>.i{{fill:{INK}}}@media (prefers-color-scheme:dark){{.i{{fill:{PAPER}}}}}</style>\n"


def files():
    out = {"svg/sneck-wordmark.svg": wordmark(INK), "svg/sneck-wordmark-dark.svg": wordmark(PAPER), "svg/sneck-wordmark-on-blue.svg": wordmark(INK, WHITE),
           "svg/sneck-wordmark-black.svg": wordmark(BLACK), "svg/sneck-wordmark-white.svg": wordmark(WHITE), "svg/sneck-wordmark-adaptive.svg": wordmark("IN", head=ADAPT).replace('fill="IN"', 'class="i"')}
    for awake in (True, False):
        a = "" if awake else "-asleep"
        out |= {f"svg/sneck-symbol{a}.svg": symbol(INK, awake=awake), f"svg/sneck-symbol{a}-dark.svg": symbol(PAPER, awake=awake), f"svg/sneck-symbol{a}-small.svg": symbol(INK, awake=awake, small=True), f"svg/sneck-symbol{a}-small-dark.svg": symbol(PAPER, awake=awake, small=True),
                f"svg/sneck-icon{a}.svg": icon(BLUE if awake else GREY, awake=awake), f"svg/sneck-icon{a}-small.svg": icon(BLUE if awake else GREY, awake=awake, small=True)}
    out |= {"svg/sneck-symbol-black.svg": symbol(BLACK), "svg/sneck-symbol-white.svg": symbol(WHITE), "svg/sneck-icon-square.svg": icon(radius=0), "web/favicon.svg": icon(small=True), "svg/sneck-social.svg": card(1280, 640, 300)}
    return out


def raster(made, out):
    try:
        import resvg_py
        from PIL import Image
    except ImportError:
        print("resvg-py or pillow is missing: PNG and ICO files skipped")
        return []

    def draw(name, width):
        png = resvg_py.svg_to_bytes(svg_string=made[name], width=width, skip_system_fonts=True)
        return Image.open(io.BytesIO(bytes(png))).convert("RGBA")
    jobs = {"web/favicon-16.png": ("web/favicon.svg", 16), "web/favicon-32.png": ("web/favicon.svg", 32), "web/favicon-48.png": ("web/favicon.svg", 48), "web/apple-touch-icon.png": ("svg/sneck-icon-square.svg", 180),
            "web/icon-192.png": ("svg/sneck-icon.svg", 192), "web/icon-512.png": ("svg/sneck-icon.svg", 512), "web/maskable-512.png": ("svg/sneck-icon-square.svg", 512), "png/sneck-icon-1024.png": ("svg/sneck-icon.svg", 1024),
            "png/sneck-avatar-512.png": ("svg/sneck-icon-square.svg", 512), "png/sneck-social-1280x640.png": ("svg/sneck-social.svg", 1280)}
    for n in ("wordmark", "wordmark-dark", "wordmark-on-blue", "wordmark-black", "wordmark-white"):
        jobs[f"png/sneck-{n}-1600.png"] = (f"svg/sneck-{n}.svg", 1600)
    for n in ("symbol", "symbol-dark", "symbol-asleep", "symbol-asleep-dark", "icon-asleep"):
        jobs[f"png/sneck-{n}-1024.png"] = (f"svg/sneck-{n}.svg", 1024)
    for target, (source, width) in jobs.items():
        image = draw(source, width)
        if source.endswith(("square.svg", "social.svg")):
            image = image.convert("RGB")
        image.save(out / target, optimize=True)
    sizes = [draw("web/favicon.svg", n) for n in (16, 32, 48)]
    sizes[-1].save(out / "web/favicon.ico", format="ICO", append_images=sizes[:-1], sizes=[(n, n) for n in (16, 32, 48)])
    return [*jobs, "web/favicon.ico"]


def main():
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "kit"
    for d in ("svg", "png", "web"):
        (out / d).mkdir(parents=True, exist_ok=True)
    made = files()
    for name, text in made.items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    print(len(made), "SVG files,", len(raster(made, out)), "PNG and ICO files in", out)


if __name__ == "__main__":
    main()
