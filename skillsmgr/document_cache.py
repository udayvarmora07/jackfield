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
    """Sequential scans larger than the bound evict every entry before reuse.

    Count entries retained by earlier scopes. See docs/02-modules.md.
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

#: Deeper (or cyclic) values go to ``copy.deepcopy``.
_COPY_MAX_DEPTH = 12
_COPY_SCALARS = (str, bytes, int, float, bool, type(None))


_document_cache: "OrderedDict[tuple, dict]" = OrderedDict()
_document_cache_lock = threading.Lock()


def copy_value(value, depth: int = 0):
    """``copy.deepcopy`` for JSON-shaped records, at about a third of the cost."""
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
    """Callers annotate what they are handed, so nothing may be shared."""
    out = dict(record)
    for key in MUTABLE_RECORD_KEYS:
        value = out.get(key)
        if isinstance(value, (dict, list, tuple)):
            out[key] = copy_value(value)
    return out


def document_cache_key(
    skill_dir: Path, document: str, text: str, disabled: int, conflict: bool, decode_error
) -> tuple:
    """The key keeps the caller's path spelling for provenance.

    Content hashing catches same-size edits within timestamp granularity;
    ``decode_error`` separates bytes that decode alike.
    """
    return (
        str(skill_dir) + os.sep + document,
        hashlib.sha256(text.encode("utf-8")).hexdigest(),
        disabled,
        conflict,
        decode_error,
    )


def document_cache_lookup(key: tuple) -> dict | None:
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
    """The cache takes ownership of *record*."""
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
