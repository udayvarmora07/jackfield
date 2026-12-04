"""The text bound every JSON report applies to untrusted strings."""

from __future__ import annotations

MAX_STRING = 512


def bounded_text(value: object, limit: int = MAX_STRING) -> str:
    """Untrusted text as a bounded, NUL-free string for a JSON report."""
    text = value if isinstance(value, str) else str(value)
    text = text.replace("\x00", "�")
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"
