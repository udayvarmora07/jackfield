"""UTC timestamps for records, reviews and filesystem artifact names."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from secrets import randbelow
from pathlib import Path
from time import monotonic_ns

from .names import validate_skill_name

ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
#: The filename-safe form used in trash names, snapshot ids and backups.
STAMP_FORMAT = "%Y-%m-%d_%H-%M-%SZ"

#: :data:`STAMP_FORMAT` without the ``Z``.
_STAMP_DIGITS = r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}"
#: New removals add a numeric serial after ``Z``; bare stamps and historical
#: collision counters on either side of ``Z`` still match.
TRASH_SUFFIX_RE = re.compile(rf"-{_STAMP_DIGITS}(?:-\d+)?Z?(?:-\d+)?$")
#: For ordering only, never validity.
TRASH_ORDER_RE = re.compile(rf"-(?P<stamp>{_STAMP_DIGITS})(?:-(?P<early>\d+))?Z?(?:-(?P<late>\d+))?$")
#: An agent-scope trash entry's name after its ``<scope>__`` prefix: ``<name>-<stamp>Z[-<copy>]``.
_SCOPE_TRASH_TAIL_RE = re.compile(rf"^(?P<name>.+)-(?P<stamp>{_STAMP_DIGITS}Z)(?:-(?P<copy>\d+))?$")
SNAPSHOT_ID_RE = re.compile(rf"^{_STAMP_DIGITS}Z?(?:-\d+)?$")


def trash_entry_name(path: Path) -> str | None:
    if path.is_symlink() or not path.is_dir():
        return None
    match = TRASH_SUFFIX_RE.search(path.name)
    if match is None or match.end() != len(path.name):
        return None
    try:
        return validate_skill_name(path.name[: match.start()])
    except ValueError:
        return None


def scope_trash_base(scope_id: str, name: str) -> str:
    return f"{scope_id}__{name}"


def parse_scope_trash_name(scope_id: str, entry_name: str) -> re.Match | None:
    prefix = scope_trash_base(scope_id, "")
    if not entry_name.startswith(prefix):
        return None
    return _SCOPE_TRASH_TAIL_RE.match(entry_name[len(prefix):])


_ISO_CACHE: tuple[tuple[int, int, int, int, int, int], str] | None = None


def _iso_now() -> str:
    global _ISO_CACHE
    now = datetime.now(timezone.utc)
    key = (now.year, now.month, now.day, now.hour, now.minute, now.second)
    cached = _ISO_CACHE
    if cached is not None and cached[0] == key:
        return cached[1]
    value = now.strftime(ISO_FORMAT)
    _ISO_CACHE = (key, value)
    return value


def iso(moment: datetime | float | None = None) -> str:
    """UTC ``YYYY-MM-DDTHH:MM:SSZ`` for a datetime, a POSIX timestamp, or now."""
    if moment is None:
        return _iso_now()
    if not isinstance(moment, datetime):
        moment = datetime.fromtimestamp(moment, timezone.utc)
    return moment.strftime(ISO_FORMAT)


def now_iso() -> str:
    return iso()


def stamp() -> str:
    return datetime.now(timezone.utc).strftime(STAMP_FORMAT)


def trash_stamp() -> str:
    """Keep same-second entries ordered using the host's monotonic clock."""
    return f"{stamp()}-{monotonic_ns():019d}{randbelow(1_000_000):06d}"
