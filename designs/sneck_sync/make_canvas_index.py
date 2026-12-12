#!/usr/bin/env python3
"""Update the prepared canvas index (designs/publish/canvas/project/canvas.json) for the Sneck name.

Idempotent: it edits the file in place and a second run changes nothing. It keeps every board, note and key it does
not name. It changes the title, points the design-system record at the Sneck design system, adds the Start here
board above the first row and one note saying the early rounds show the earlier name.
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
INDEX = ROOT / "designs/publish/canvas/project/canvas.json"

START = {"x": 0, "y": -2040, "w": 1440, "h": 1620, "title": "Start here", "is_interactive": False}
NOTE = {
    "x": 1520, "y": -2040, "w": 560,
    "text": ("Boards in the rows for Rounds 1, 2, 3, 5 and 6, the colour and type explorations and the first agent tracking "
             "rounds show the earlier name, Jackfield, and the old blue. They are history and keep their content. "
             "Build from the current boards listed in Start here."),
}


def main() -> int:
    d = json.loads(INDEX.read_text(encoding="utf-8"))
    d["title"] = "Sneck"
    d["boards"]["Start-here.dc.html"] = START
    if "Start-here.dc.html" not in d["order"]:
        d["order"].append("Start-here.dc.html")
    d["notes"]["earliername"] = NOTE
    old = d["designSystems"][0] if d["designSystems"] else {}
    d["designSystems"] = [{
        "title": "Sneck design system", "namespace": "sneck",
        "artifact": old.get("artifact", "https://claude.ai/artifact/27HHwcNGwDAZ2cne6xW4ei"),
        "version": None, "copiedAt": "2026-12-13T12:00:00Z",
    }]
    text = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    if INDEX.read_text(encoding="utf-8") != text:
        INDEX.write_text(text, encoding="utf-8")
        print("changed")
    else:
        print("unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
