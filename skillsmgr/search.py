"""Wildcard-aware search ranking over skill records.

``*`` matches any run of characters and ``?`` matches a single character;
all other characters are matched literally. Repeated stars are collapsed and
queries are bounded to 200 characters and 10 effective stars. Records are scored 0-100 by
where the match lands (exact name, name prefix, name substring, then
description/category), so users can type ``k8s-*`` or ``terraform?``.
"""

from __future__ import annotations

import re

__all__ = ["compile_wildcard", "score_match", "rank_results"]

MAX_SEARCH_LENGTH = 200
MAX_WILDCARD_STARS = 10


class WildcardPattern:
    """A case-insensitive wildcard pattern that never backtracks across stars.

    Joining the literal segments with ``.*`` makes a failing match retry every
    split of the text between the stars. Here each ``(?>.*?segment)`` is atomic,
    so a segment stays at its first position, which leaves the most room for
    the ones after it. ``search`` also tries from line starts only (``*`` does
    not cross newlines), so a line is not rescanned from each of its characters.
    """

    def __init__(self, segments: list[str]) -> None:
        sources = [
            "".join("." if ch == "?" else re.escape(ch) for ch in segment)
            for segment in segments
        ]
        first, rest = sources[0], sources[1:]
        search = first
        full = first
        if rest:
            search = f"^(?>.*?{first})" + "".join(f"(?>.*?{s})" for s in rest)
            full += "".join(f"(?>.*?{s})" for s in rest[:-1]) + f".*{rest[-1]}"
        self._search = re.compile(search, re.IGNORECASE | re.MULTILINE)
        self._full = re.compile(full, re.IGNORECASE)

    def search(self, text: str) -> bool:
        """True when the pattern matches somewhere in *text*."""
        return self._search.search(text) is not None

    def fullmatch(self, text: str) -> bool:
        """True when the pattern matches the whole of *text*."""
        return self._full.fullmatch(text) is not None


def compile_wildcard(pattern: str) -> WildcardPattern:
    """Compile a wildcard pattern into a case-insensitive matcher."""
    if len(pattern) > MAX_SEARCH_LENGTH:
        raise ValueError(f"search query too long (max {MAX_SEARCH_LENGTH} characters)")
    # Repeated stars mean the same as one; collapse before applying the cap.
    pattern = re.sub(r"\*+", "*", pattern)
    if pattern.count("*") > MAX_WILDCARD_STARS:
        raise ValueError(
            f"wildcard pattern has too many '*' (max {MAX_WILDCARD_STARS})"
        )
    return WildcardPattern(pattern.split("*"))


def score_match(record: dict, rx: WildcardPattern, term: str) -> int:
    """Return a 0-100 relevance score for *record* against *rx*."""
    name = record.get("name", "")
    description = record.get("description", "")
    category = record.get("category", "")
    body = record.get("body", "")
    term_l = term.lower()
    name_l = name.lower()
    if name_l == term_l:
        return 100
    if rx.fullmatch(name):
        return 90
    if name_l.startswith(term_l):
        return 80
    if rx.search(name):
        return 70
    if term_l in name_l:
        return 60
    if rx.search(description):
        return 40
    if rx.search(category):
        return 30
    if rx.search(body):
        return 40
    if term_l in description.lower():
        return 25
    if term_l in body.lower():
        return 25
    return 0


def rank_results(records: list[dict], term: str) -> list[tuple[dict, int]]:
    """Filter and sort *records* by relevance to *term* (best first)."""
    rx = compile_wildcard(term)
    scored = [(rec, score_match(rec, rx, term)) for rec in records]
    scored = [(rec, s) for rec, s in scored if s > 0]
    scored.sort(key=lambda pair: (-pair[1], pair[0].get("name", "").lower()))
    return scored
