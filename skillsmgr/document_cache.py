"""Bounded, process-local reuse of the record derived from a skill document.

Nothing here reads a skill: the loader derives a record, publishes it under a
key built from the document's bytes, and asks :func:`document_reuse_worthwhile`
before using the table at all.  The table is module state and dies with the
interpreter.
"""

from __future__ import annotations

import copy
import hashlib
import os
import threading
from collections import OrderedDict
from pathlib import Path

from .clock import now_iso


def document_reuse_worthwhile(document_count: int) -> bool:
    """Whether reuse can pay for itself across *document_count* documents.

    **[SPEC]** A bounded LRU cannot beat a sequential scan larger than its own
    bound.  The scan visits documents in a stable order, so by the time a second
    pass reaches a document the first pass published, that entry has long since
    been evicted: the hit rate collapses to *zero* and the reader pays the
    bookkeeping for no reuse at all.  Measured at 5,000 documents through a
    1,000-entry bound, the second pass re-derived 5,001 documents.

    Above the bound the honest answer is therefore to skip reuse rather than
    thrash -- the caller keeps exactly the behaviour it had before the reuse
    existed, with none of its cost.

    **[SPEC] The bound is compared against what is *already retained*, not
    against this scan alone.**  The cache is process-global module state while
    every caller measures one batch, and the merged Library view
    (``scopes.list_all()``) walks the scopes in sequence.  Judging each scope on
    its own made eight 700-skill scopes each read "700 <= 4096, reuse is on"
    against a 5,600-document aggregate: measured 0% reuse and +9.6% over running
    with reuse off, which is the failure this function exists to prevent.
    Counting occupancy turns the aggregate case into a partial win -- the early
    scopes still hit, the later ones are skipped rather than thrashing.

    **[?] This mitigates the aggregate case; it does not solve it.** Measured
    on a merged sweep of 8 scopes x 700 documents against the 4,096 bound, warm:
    reuse off 821.4 ms, per-scan judgement 892.0 ms (+8.6%), occupancy-aware
    872.3 ms (+6.2%). Once the *working set* exceeds the bound an LRU cannot hit
    above its own size no matter how the decision is sliced, so a net loss over
    running with reuse off is structural, not a bug in the slicing. The correct
    fix is an aggregate decision made once by ``scopes.list_all()`` and threaded
    down through ``scan_scope``/``scan_dir``; it needs the merged candidate
    count, which for a recursive scope is the walk itself. Recorded rather than
    half-built: the real library measured on this machine is ~1,965 documents,
    well under the bound, where reuse wins ~30%.

    Taking the lock here is safe: every caller decides *outside*
    ``_document_cache_lookup``/``_document_cache_store``.
    """
    return document_cache_size() + document_count <= MAX_DOCUMENT_CACHE


#: Bounded, process-local reuse of a derived document record.
#:
#: **Why the key is the content hash and not ``(mtime_ns, size)``.**  The audit
#: recommended the latter; measurement rejected it on this repository's
#: supported platforms.  An ``(mtime_ns, size)`` key is blind by construction to
#: an edit that keeps the byte count identical and lands inside the filesystem's
#: mtime granularity, which is one second on HFS+ and two on FAT and is
#: routinely one on network mounts.  A content hash has no granularity at all:
#: different bytes are always a different key, so the reused record is provably
#: the record those exact bytes produce.  Reading the document is required to
#: learn the hash, so the guarantee is exact rather than statistical, and the
#: read is the cheapest part of the work.
#:
#: **What the key must also carry, because it is not a fact about the bytes.**
#: ``disabled`` and ``document_conflict`` describe which of the two document
#: names exists and whether the *other* one does too -- ``SKILL.md`` and
#: ``SKILL.md.disabled`` may hold byte-identical content, and a second document
#: dropped in beside an unchanged one is exactly the state a toggle would
#: destroy (STORE-3/SCOPE-13).  The document path is therefore part of the key,
#: which carries the name, and ``decode_error`` is carried because two different
#: undecodable byte sequences can produce the same U+FFFD replacement text.
#:
#: **Why 4,096.**  One request derives every document in every scope, so the
#: bound has to exceed a full library or :func:`document_reuse_worthwhile`
#: switches reuse off.  4,096 covers roughly twice the largest library measured
#: here (2,000 rows) and retains about 3.5 KiB per entry (measured: 3.6x its own
#: document), so the ceiling is about 14 MiB.
MAX_DOCUMENT_CACHE = 4096

#: The only record values that are containers rather than immutable scalars.
#: Everything else a loader record holds is a ``str``/``int``/``float``/``bool``/
#: ``None``, so copying the mapping and copying these is equivalent to a
#: whole-record ``copy.deepcopy`` -- pinned against ``copy.deepcopy`` on real
#: records by ``test_the_isolated_copy_equals_a_whole_record_deepcopy`` -- and it
#: is paid on *every* load, hit or miss, so its cost lands on both.
#:
#: ``missing_required`` was missing from this list and is a ``list``.  Because
#: ``dict(record)`` copies only the mapping, the cached entry, every hit and
#: every caller all shared one list object: a caller appending to it wrote
#: straight through into the cache and into every later read in the process.
#: Nothing mutated it at the time, so the promise was false rather than the
#: behaviour being wrong -- which is the harder defect to notice.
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
        # Deliberately NOT ``return value``. Returning the value itself would
        # hand the caller and the cache the same object, which is strictly
        # worse than the sharing ``deepcopy`` would have avoided -- the docstring
        # above promised a copy and this branch was not one.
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
    """Identity of one *derivation*, from the bytes and the filesystem facts.

    The document's own path leads the key because the derived record reports it
    verbatim as ``provenance.path``: two callers reach the same physical file
    through different spellings -- ``scan_dir`` addresses a skill below the
    *resolved* scope root, ``hygiene`` through a recursive record's ``path``
    below the unresolved base -- and each has always reported the spelling it
    was given.  ``os.path.realpath`` was the obvious identity here and was
    measured: it costs one ``lstat`` per path component and buys nothing this
    spelling does not already buy, because ``scan_dir`` hands every scope the
    same resolved root.  So does ``skill_dir / document``: building a second
    ``Path`` re-parsed every component and cost 17 microseconds per load against
    1 for the concatenation below.

    The path already carries the document's *name*, so it and ``disabled`` are
    each redundant with the other; both are kept because neither is the kind of
    thing to infer later, and each costs nothing.
    """
    return (
        str(skill_dir) + os.sep + document,
        hashlib.sha256(text.encode("utf-8")).hexdigest(),
        disabled,
        conflict,
        decode_error,
    )


def document_cache_lookup(key: tuple) -> dict | None:
    """Return an independent copy of a cached record, or ``None``.

    The copy is re-stamped on the way out.  A hit is still a genuine
    observation: the document was re-read and re-hashed to *prove* these are
    the same bytes, so ``observed_at`` must say when this read happened rather
    than when this process first derived them -- otherwise a refresh button
    reports an observation from before the session started, and the field stops
    meaning what ``document_observations`` says it means.  It reaches the
    global Store too (``observed_at`` is in ``Store._OBSERVED_KEYS``).

    The stamp lands on the copy, never on the stored entry: an entry whose
    stamp crept forward on every hit would describe nothing at all.  One
    ``datetime.now()`` per hit is noise against the work a hit avoids.
    """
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
    """Publish a derived record, evicting the least recently used entries.

    A bounded table, because the web UI is a long-lived process and an
    unbounded one would grow for the life of the session.  Nothing is
    persisted: the table is module state and dies with the interpreter.
    """
    with _document_cache_lock:
        _document_cache[key] = record
        _document_cache.move_to_end(key)
        while len(_document_cache) > MAX_DOCUMENT_CACHE:
            _document_cache.popitem(last=False)


def document_cache_size() -> int:
    """Number of derived records currently held (read-only introspection)."""
    with _document_cache_lock:
        return len(_document_cache)


def clear_document_cache() -> None:
    """Drop every derived record.  Nothing on disk is affected.  Used by tests only."""
    with _document_cache_lock:
        _document_cache.clear()
