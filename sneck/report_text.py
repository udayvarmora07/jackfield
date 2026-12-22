"""The text bound every JSON report applies to untrusted strings."""

from __future__ import annotations

MAX_STRING = 512


def is_printable_ascii_token(value: object) -> bool:
    """True for a non-empty string of printable ASCII without spaces (0x21-0x7e).

    Such a value is safe as one HTTP header value: it contains no line break
    and encodes as ASCII. It says nothing about the value's shape or length.
    """
    return isinstance(value, str) and bool(value) and all("!" <= char <= "~" for char in value)


def bounded_text(value: object, limit: int = MAX_STRING) -> str:
    """Untrusted text as a bounded, NUL-free string."""
    text = value if isinstance(value, str) else str(value)
    text = text.replace("\x00", "�")
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"
