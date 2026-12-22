"""Bounded reuse of derived skills after the loader has read their bytes."""

from __future__ import annotations

import copy
import hashlib
import os
import sys
import threading
from collections import OrderedDict
from collections.abc import Iterable
from pathlib import Path

from .clock import now_iso


def _retained_outside(root: str | os.PathLike | None) -> int:
    """Entries currently cached outside *root* (all entries when *root* is None)."""
    if root is None:
        return len(_document_cache)
    prefix = os.fspath(root)
    if not prefix.endswith(os.sep):
        prefix += os.sep
    return sum(1 for key in _document_cache if not key[0].startswith(prefix))


def document_reuse_worthwhile(
    document_count: int, root: str | os.PathLike | None = None
) -> bool:
    """Whether a scan of *document_count* documents under *root* can reuse.

    Entries under *root* are re-observed by this scan, so only entries retained
    outside *root* count against the bound. Counting those same-root entries
    double disabled reuse for the global scan after a merged request had
    filled the cache (2,372 retained + 2,000 scanned > 4,096 although the
    2,000 scanned were already cached hits). Without *root* every retained entry
    counts, as before. See docs/02-modules.md.
    """
    with _document_cache_lock:
        retained = _retained_outside(root)
    return retained + document_count <= MAX_DOCUMENT_CACHE


# Use both limits so unusually large documents cannot fill the cache by bytes
# while staying below the entry count. The byte charge covers Python data,
# rather than promising a bound on process RSS.
MAX_DOCUMENT_CACHE = 8192
_MAX_DOCUMENT_CACHE_BYTES = 64 * 1024 * 1024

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
_COPY_SCALAR_TYPES = frozenset(_COPY_SCALARS)
_CACHE_CONTAINERS = frozenset({dict, list, tuple})


_document_cache: OrderedDict[tuple, tuple[dict, int]] = OrderedDict()
_document_cache_bytes = 0
_document_cache_lock = threading.Lock()


def _copy_value_item(item, depth: int):
    if item.__class__ in _COPY_SCALAR_TYPES:
        return item
    return copy_value(item, depth)


def copy_value(value, depth: int = 0):
    """``copy.deepcopy`` for JSON-shaped records, at about a third of the cost."""
    value_type = value.__class__
    if value_type in _COPY_SCALAR_TYPES:
        return value
    if depth >= _COPY_MAX_DEPTH:
        return copy.deepcopy(value)
    if value_type is dict:
        next_depth = depth + 1
        return {
            key: _copy_value_item(item, next_depth) for key, item in value.items()
        }
    if value_type is list:
        next_depth = depth + 1
        return [_copy_value_item(item, next_depth) for item in value]
    if value_type is tuple:
        next_depth = depth + 1
        return tuple(_copy_value_item(item, next_depth) for item in value)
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
    skill_dir: Path | str, document: str, text: str, disabled: int, conflict: bool, decode_error,
    *, content_hash: str | None = None,
) -> tuple:
    """The key keeps the caller's path spelling for provenance.

    Content hashing catches same-size edits within timestamp granularity;
    ``decode_error`` separates bytes that decode alike. Callers that already
    hashed *text* pass ``content_hash`` so it is not hashed twice.
    """
    digest = content_hash or hashlib.sha256(text.encode("utf-8")).hexdigest()
    return (
        str(skill_dir) + os.sep + document,
        digest,
        disabled,
        conflict,
        decode_error,
    )


def document_cache_lookup(key: tuple) -> dict | None:
    with _document_cache_lock:
        entry = _document_cache.get(key)
        if entry is not None:
            _document_cache.move_to_end(key)
    if entry is None:
        return None
    out = isolated_record(entry[0])
    out["observed_at"] = now_iso()
    return out


def _entry_size(key: tuple, record: dict) -> int:
    """Charge JSON-shaped data in batches; only containers need traversal."""
    seen: set[int] = set()
    pending: list[dict | list | tuple] = [record]
    values: Iterable
    size_of = sys.getsizeof
    try:
        size = size_of(key) + size_of(record) + sum(map(size_of, key))
        while pending and size <= _MAX_DOCUMENT_CACHE_BYTES:
            container = pending.pop()
            identity = id(container)
            if identity in seen:
                continue
            seen.add(identity)
            if isinstance(container, dict):
                size += sum(map(size_of, container))
                values = container.values()
            else:
                values = container
            # Charge overlapping references conservatively. Only count a
            # shared container's children once, so a cycle also terminates.
            size += sum(map(size_of, values))
            pending.extend(value for value in values if type(value) in _CACHE_CONTAINERS)
        return size
    except TypeError:
        # Some Python implementations do not report object sizes.
        return _MAX_DOCUMENT_CACHE_BYTES + 1


def _store_entry(key: tuple, record: dict, size: int) -> None:
    global _document_cache_bytes
    previous = _document_cache.pop(key, None)
    _document_cache[key] = record, size
    _document_cache_bytes += size - (previous[1] if previous is not None else 0)
    while len(_document_cache) > MAX_DOCUMENT_CACHE or _document_cache_bytes > _MAX_DOCUMENT_CACHE_BYTES:
        _, (_, removed_size) = _document_cache.popitem(last=False)
        _document_cache_bytes -= removed_size


def document_cache_store(key: tuple, record: dict) -> None:
    """Take ownership of *record* if it fits; oversized records stay uncached."""
    size = _entry_size(key, record)
    if size <= _MAX_DOCUMENT_CACHE_BYTES:
        with _document_cache_lock:
            _store_entry(key, record, size)


def document_cache_size() -> int:
    with _document_cache_lock:
        return len(_document_cache)


def clear_document_cache() -> None:
    global _document_cache_bytes
    with _document_cache_lock:
        _document_cache.clear()
        _document_cache_bytes = 0
