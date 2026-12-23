"""Wildcard-aware search ranking.

``*`` matches any run and ``?`` one character; all else is literal.
"""

from __future__ import annotations

import re

from .errors import StoreError

__all__ = ["compile_wildcard", "score_match", "rank_results"]

MAX_SEARCH_LENGTH = 200
MAX_WILDCARD_STARS = 10
# The non-ASCII characters that ignoring case can match with an ASCII letter:
# dotted capital I, dotless i, long s and the Kelvin sign.
_MATCH_ASCII_LETTERS = "\u0130\u0131\u017f\u212a"


class WildcardPattern:
    """Never backtracks across stars: each ``(?>.*?segment)`` is atomic.

    ``search`` tries from line starts only (``*`` does not cross newlines), so a
    line is not rescanned from each character.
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
        return self._search.search(text) is not None

    def fullmatch(self, text: str) -> bool:
        return self._full.fullmatch(text) is not None

    def lowercase_only(self, text: str, term: str) -> bool:
        """Whether lowercasing finds *term* in a *text* that ``search`` missed."""
        return term in text.lower()


class PlainWord(WildcardPattern):
    """An ASCII term without wildcards: one lowercase check gives the answer.

    The pattern still decides texts with a character that matches an ASCII
    letter in only one of the two ways.
    """

    def __init__(self, word: str) -> None:
        super().__init__([word])
        self._word = word.lower()

    @staticmethod
    def _needs_pattern(text: str) -> bool:
        return not text.isascii() and any(char in text for char in _MATCH_ASCII_LETTERS)

    def search(self, text: str) -> bool:
        if self._needs_pattern(text):
            return super().search(text)
        return self._word in text.lower()

    def lowercase_only(self, text: str, term: str) -> bool:
        return self._needs_pattern(text) and super().lowercase_only(text, term)


def _matcher(pattern: str) -> WildcardPattern:
    if pattern.isascii() and "*" not in pattern and "?" not in pattern:
        return PlainWord(pattern)
    return WildcardPattern(pattern.split("*"))


class SearchLimitError(StoreError, ValueError):
    """A query past the matcher's bounds."""


def compile_wildcard(pattern: str) -> WildcardPattern:
    if len(pattern) > MAX_SEARCH_LENGTH:
        raise SearchLimitError(f"search query too long (max {MAX_SEARCH_LENGTH} characters)")
    # Repeated stars mean the same as one; collapse before applying the cap.
    pattern = re.sub(r"\*+", "*", pattern)
    if pattern.count("*") > MAX_WILDCARD_STARS:
        raise SearchLimitError(
            f"wildcard pattern has too many '*' (max {MAX_WILDCARD_STARS})"
        )
    return _matcher(pattern)


def score_match(record: dict, rx: WildcardPattern, term: str) -> int:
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
    if rx.lowercase_only(description, term_l):
        return 25
    if rx.lowercase_only(body, term_l):
        return 25
    return 0


def rank_results(records: list[dict], term: str) -> list[tuple[dict, int]]:
    rx = compile_wildcard(term)
    scored = [(rec, score_match(rec, rx, term)) for rec in records]
    scored = [(rec, s) for rec, s in scored if s > 0]
    scored.sort(key=lambda pair: (-pair[1], pair[0].get("name", "").lower()))
    return scored
