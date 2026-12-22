"""The skill-name rule every path, record and request must satisfy."""

from __future__ import annotations

import re

from .errors import StoreError

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME = 64
#: Windows device names are never valid skill names.
_RESERVED_DEVICE_NAMES = frozenset(
    {
        "con",
        "nul",
        "aux",
        "prn",
        *(f"com{number}" for number in range(1, 10)),
        *(f"lpt{number}" for number in range(1, 10)),
    }
)


def validate_skill_name(name: object) -> str:
    """Every caller turning a user-controlled name into a path must use this first."""
    if not isinstance(name, str):
        raise ValueError("skill name must be a string")
    if not NAME_RE.fullmatch(name) or len(name) > MAX_NAME:
        raise ValueError(
            f"invalid skill name {name!r}: must match {NAME_RE.pattern} "
            f"(1-{MAX_NAME} chars)"
        )
    if name.casefold() in _RESERVED_DEVICE_NAMES:
        raise ValueError(f"invalid skill name {name!r}: reserved Windows device name")
    return name


def require_skill_name(name: str) -> str:
    """:func:`validate_skill_name`, refusing with :class:`StoreError` for callers that answer a user."""
    try:
        return validate_skill_name(name)
    except ValueError as exc:
        raise StoreError(str(exc)) from exc
