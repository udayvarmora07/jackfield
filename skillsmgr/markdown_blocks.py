"""Which Markdown lines are code, so fenced headings and links are not read as prose."""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

HEADING = re.compile(r'^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$')
_FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')


def lines_with_fences(lines: Iterable[str]) -> Iterator[tuple[str, bool, bool]]:
    """Yield ``(line, in_code, opens_block)``; fence delimiter lines count as code."""
    fence = None
    for line in lines:
        match = _FENCE.match(line.rstrip('\r\n'))
        opens = False
        if match:
            marker, tail = match.groups()
            if fence is None:
                fence = marker
                opens = True
            elif marker[0] == fence[0] and len(marker) >= len(fence) and not tail.strip():
                fence = None
        yield line, bool(match) or fence is not None, opens


def lines_with_code_state(lines: Iterable[str]) -> Iterator[tuple[str, bool]]:
    """Yield ``(line, in_code)``; fence delimiter lines count as code."""
    for line, in_code, _opens in lines_with_fences(lines):
        yield line, in_code
