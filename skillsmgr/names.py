"""The skill-name rule every path, record and request must satisfy."""

from __future__ import annotations

import re

from .errors import StoreError

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME = 64
#: Windows device names that are never valid skill names.  A module constant:
#: the set used to be rebuilt (19 members, two generator passes) on every call,
#: and a merged list validates a name once per row.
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


def validate_skill_name(name: str) -> str:
    """Validate and return a canonical skill name.

    Every caller that turns a user-controlled skill name into a filesystem
    path must use this primitive first.  Keeping the rule beside ``NAME_RE``
    prevents Store, scope, CLI, and REST entry points from drifting apart.
    """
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
