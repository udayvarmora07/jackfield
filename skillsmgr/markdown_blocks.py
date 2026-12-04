"""Markdown line classification shared by every Markdown reader: which lines are code.

One scanner for fenced code blocks (open and close by marker character and
length), so headings and links inside a fence are never mistaken for prose.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

HEADING = re.compile(r'^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$')
_FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')


def lines_with_code_state(lines: Iterable[str]) -> Iterator[tuple[str, bool]]:
    """Yield ``(line, in_code)``; fence delimiter lines count as code."""
    fence = None
    for line in lines:
        match = _FENCE.match(line.rstrip('\r\n'))
        if match:
            marker, tail = match.groups()
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence) and not tail.strip():
                fence = None
        yield line, bool(match) or fence is not None
