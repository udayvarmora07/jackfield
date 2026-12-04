"""Diagnostics for recoverable fallbacks and repairs.

Stderr only, so return values, REST schemas and CLI output stay unchanged.
"""

from __future__ import annotations

import sys


def diagnose(context: str, error: BaseException | None = None) -> None:
    """Emit a concise, non-sensitive diagnostic without changing control flow."""
    if error is None:
        print(f"skillsmgr diagnostic: {context}", file=sys.stderr)
        return
    print(f"skillsmgr diagnostic: {context}: {error!r}", file=sys.stderr)
