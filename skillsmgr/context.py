"""The Store that ``global`` means for the current thread of work.

SCOPE-10: a ``ContextVar``, not a module global, so a second in-process server
cannot redirect the first one's reads and snapshot writes.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar

ACTIVE_STORE: ContextVar = ContextVar("skillsmgr_active_store", default=None)


def active_store():
    """The bound Store, or ``None`` when nothing has bound one."""
    return ACTIVE_STORE.get()


def set_active_store(store) -> None:
    ACTIVE_STORE.set(store)


@contextlib.contextmanager
def bound_store(store):
    """Bind ``store`` for the block, restoring the prior binding after."""
    token = ACTIVE_STORE.set(store)
    try:
        yield store
    finally:
        ACTIVE_STORE.reset(token)


# Web UI only (B1): the CLI never binds this, so it keeps seeing every scope.
# The overlay is duck-typed with a ``view()`` method (``skillsmgr.tracking``).
SCOPE_OVERLAY: ContextVar = ContextVar("skillsmgr_scope_overlay", default=None)


def active_scope_overlay():
    return SCOPE_OVERLAY.get()


def set_scope_overlay(overlay) -> None:
    SCOPE_OVERLAY.set(overlay)


@contextlib.contextmanager
def bound_scope_overlay(overlay):
    token = SCOPE_OVERLAY.set(overlay)
    try:
        yield overlay
    finally:
        SCOPE_OVERLAY.reset(token)
