"""A bounded memo for results that depend only on a text.

Entries are keyed by the text's SHA-256, so a changed document can never be
answered from an older one, and no document text is kept in memory.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any

__all__ = ["ContentMemo"]


class ContentMemo:
    """Values must be immutable: callers share them."""

    def __init__(self, max_entries: int) -> None:
        self._max_entries = max_entries
        self._entries: OrderedDict[tuple, Any] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, text: str, compute: Callable[[], Any], *extra: Hashable) -> Any:
        key = (hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest(), *extra)
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
                return self._entries[key]
        value = compute()
        with self._lock:
            self._entries[key] = value
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
        return value

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)
