"""Reading what the AI features are given and what a model answers.

One home for the request flags, bounded numbers, defensive answer parsing and
quote checks every feature used to write for itself.  Model answers are data:
everything here tolerates a wrong shape and answers with an empty value.
"""
from __future__ import annotations

import re

from .ai_errors import AiError

__all__ = ["OPINIONS", "answer_field", "bounded_int", "clip", "estimate_flag", "items",
           "opinion_row", "quote_in", "squash"]

#: What a model may say about a scanner finding.
OPINIONS = ("likely-real", "likely-false-positive", "unclear")


def estimate_flag(payload: dict) -> bool:
    """Is this a free estimate?  Any truthy ``estimate`` is, so a value like ``1`` never becomes a paid send."""
    return bool(payload.get("estimate"))


def bounded_int(value, low: int, high: int, message: str, code: str = "ai-input") -> int:
    """``value`` when it is a whole number (not a bool) from ``low`` to ``high``, else ``AiError``."""
    if type(value) is not int or not low <= value <= high:
        raise AiError(message, code)
    return value


def answer_field(answer, key: str, default=None):
    """``answer[key]`` when the model answered with an object, else ``default``."""
    return answer.get(key, default) if isinstance(answer, dict) else default


def items(answer, key: str) -> list[dict]:
    """The dict items of one list field of a model answer; anything else is dropped."""
    values = answer_field(answer, key)
    return [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []


def clip(value, limit: int) -> str:
    """``value`` as text, at most ``limit`` characters; empty for ``None``."""
    return str(value or "")[:limit]


def squash(text, *, diff_marks: bool = False) -> str:
    """Lower-case text with whitespace collapsed, for matching a quote; ``diff_marks`` drops leading ``+``/``-``."""
    text = str(text or "")
    if diff_marks:
        text = re.sub(r"(?m)^[+\- ]", "", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in(quote: str, haystack: str, minimum: int) -> bool:
    """Does a squashed ``quote`` of at least ``minimum`` characters occur in a squashed ``haystack``?"""
    return len(quote) >= minimum and quote in haystack


def opinion_row(index: int, finding: dict, opinion: str, why) -> dict:
    """One opinion on a scanner finding, as shown beside it."""
    return {"index": index, "finding_kind": finding.get("kind"),
            "finding_severity": finding.get("severity"), "opinion": opinion, "why": clip(why, 300)}
