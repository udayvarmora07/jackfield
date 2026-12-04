"""Private CLI output helpers."""

from __future__ import annotations

import json
import re
import sys
import unicodedata

from .colors import COLORS
from .paths import home_dir

#: C0 controls, DEL, and C1 controls -- the range a terminal interprets as commands. ``\t``
#: and ``\n`` are replaced too: a table cell carrying one would break the column layout.
_CONTROL_RANGES = ((0x00, 0x1F), (0x7F, 0x9F))
_LINE_SEPARATORS = "\u2028\u2029\u0085"
_REPLACEMENT = "?"


def print_json(obj, stream=None) -> None:
    (stream or sys.stdout).write(json.dumps(obj, indent=2, default=str) + "\n")


def err(message: str, stream=None) -> None:
    (stream or sys.stderr).write(f"{COLORS.red('error:')} {message}\n")


def sanitize_text(text: str) -> str:
    """Skill descriptions and categories come from imported archives and other tools' files,
    so they are attacker-influenced (CLI-3). A raw ``ESC`` payload could spoof ``list``/``view``
    output and corrupts column widths, since escapes count towards ``len()``; colors are added
    separately by this tool.
    """
    if not isinstance(text, str):
        text = str(text)
    out = []
    for char in text:
        code = ord(char)
        if any(low <= code <= high for low, high in _CONTROL_RANGES):
            out.append(_REPLACEMENT)
        elif char in _LINE_SEPARATORS:
            out.append(_REPLACEMENT)
        elif unicodedata.category(char) in ("Cf", "Cs"):
            # Format characters (a bidi override can reorder a whole line) and
            # lone surrogates have no business in terminal output.
            out.append(_REPLACEMENT)
        else:
            out.append(char)
    return "".join(out)


def truncate(text: str, limit: int) -> str:
    text = sanitize_text(text)
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def home_display(text: str) -> str:
    home = str(home_dir()).rstrip("/\\")
    if home:
        text = re.sub(r"(?<![\w/\\])" + re.escape(home) + r"(?=$|[/\\\s'\"`,;)])",
                      "~", str(text))
    return sanitize_text(text)


def render_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    rows = [[sanitize_text(cell) for cell in row] for row in rows]
    widths = [0] * len(rows[0])
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    lines = []
    for index, row in enumerate(rows):
        cells = []
        for i, cell in enumerate(row):
            if i < len(row) - 1:
                cells.append(cell.ljust(widths[i]))
            else:
                cells.append(cell)
        line = "   ".join(cells)
        if index == 0:
            line = COLORS.bold(line)
        lines.append(line)
    return "\n".join(lines)
