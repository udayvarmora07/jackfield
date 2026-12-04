"""Bounded reuse of derived skills after the loader has read their bytes."""

from __future__ import annotations

import copy
import hashlib
import os
import threading
from collections import OrderedDict
from pathlib import Path

from .clock import now_iso


def document_reuse_worthwhile(document_count: int) -> bool:
    """Stable sequential scans can evict every entry before a second pass.

    Merged views visit scopes in order, so account for entries retained by
    earlier scopes. An oversized combined working set can still be slower
    than disabling reuse. See the measurements in docs/02-modules.md.
    """
    return document_cache_size() + document_count <= MAX_DOCUMENT_CACHE


# Around 14 MiB at the measured record size and room for two 2,000-skill libraries.
MAX_DOCUMENT_CACHE = 4096

# Add new mutable loader fields here to keep callers and cache entries isolated.
MUTABLE_RECORD_KEYS = (
    "portable_frontmatter",
    "frontmatter_extensions",
    "missing_required",
    "provenance",
    "registry_provenance",
)

#: Beyond this nesting depth the value is handed to ``copy.deepcopy``, which is
#: both cycle-safe and exact.  Frontmatter cannot reach it; the constant exists
#: so an unexpectedly deep or self-referential value is copied *correctly*
#: rather than by a recursion this module would have to get right forever.
_COPY_MAX_DEPTH = 12
_COPY_SCALARS = (str, bytes, int, float, bool, type(None))


_document_cache: "OrderedDict[tuple, dict]" = OrderedDict()
_document_cache_lock = threading.Lock()


def copy_value(value, depth: int = 0):
    """Return a copy of *value* sharing no mutable object with it.

    Equivalent to ``copy.deepcopy`` for the values a loader record can hold --
    JSON-shaped data from the frontmatter parser and from ``json.loads`` -- and
    measured at roughly a third of its cost, which matters because this runs on
    every load.  Anything it does not recognise, and anything deeper than
    :data:`_COPY_MAX_DEPTH`, is handed straight to ``copy.deepcopy``.
    """
    if value.__class__ in _COPY_SCALARS:
        return value
    if depth >= _COPY_MAX_DEPTH:
        return copy.deepcopy(value)
    if isinstance(value, dict):
        return {key: copy_value(item, depth + 1) for key, item in value.items()}
    if isinstance(value, list):
        return [copy_value(item, depth + 1) for item in value]
    if isinstance(value, tuple):
        return tuple(copy_value(item, depth + 1) for item in value)
    return copy.deepcopy(value)


def isolated_record(record: dict) -> dict:
    """Return a copy of *record* sharing no mutable object with it.

    Callers annotate what they are handed -- ``scopes.scan_scope`` writes
    ``record["provenance"]["scope"]``, the store writes ``"global"`` -- so
    neither the cache nor one caller may ever reach another's object.
    """
    out = dict(record)
    for key in MUTABLE_RECORD_KEYS:
        value = out.get(key)
        if isinstance(value, (dict, list, tuple)):
            out[key] = copy_value(value)
    return out


def document_cache_key(
    skill_dir: Path, document: str, text: str, disabled: int, conflict: bool, decode_error
) -> tuple:
    """Keep each caller's path spelling in the key for provenance.

    Content hashing detects same-size edits within filesystem timestamp
    granularity. Decode errors distinguish bytes that decode to the same
    replacement text. Both document names can exist with identical bytes.
    """
    return (
        str(skill_dir) + os.sep + document,
        hashlib.sha256(text.encode("utf-8")).hexdigest(),
        disabled,
        conflict,
        decode_error,
    )


def document_cache_lookup(key: tuple) -> dict | None:
    """Return an independent record dated to the loader's latest observation."""
    with _document_cache_lock:
        record = _document_cache.get(key)
        if record is not None:
            _document_cache.move_to_end(key)
    if record is None:
        return None
    out = isolated_record(record)
    out["observed_at"] = now_iso()
    return out


def document_cache_store(key: tuple, record: dict) -> None:
    """The caller hands off the derived record for the cache to own."""
    with _document_cache_lock:
        _document_cache[key] = record
        _document_cache.move_to_end(key)
        while len(_document_cache) > MAX_DOCUMENT_CACHE:
            _document_cache.popitem(last=False)


def document_cache_size() -> int:
    with _document_cache_lock:
        return len(_document_cache)


def clear_document_cache() -> None:
    with _document_cache_lock:
        _document_cache.clear()
