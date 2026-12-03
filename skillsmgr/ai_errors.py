"""The error every AI layer raises, importable without pulling in the transport."""
from __future__ import annotations

from .errors import StoreError

__all__ = ["AiError"]


class AiError(StoreError):
    """A clean, user-facing AI failure with a stable ``code``."""

    def __init__(self, message: str, code: str = "ai-error", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status
