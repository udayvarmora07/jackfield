"""Exception hierarchy for the skill store. A leaf module, so it cannot cause cycles."""

from __future__ import annotations

__all__ = [
    "StoreError",
    "SkillNotFound",
    "LockTimeoutError",
    "StoreLayoutError",
    "RequestError",
]


class StoreError(Exception):
    """Raised for any store-level failure (validation, I/O, conflicts)."""


class SkillNotFound(StoreError):
    """Raised when an operation targets a skill that does not exist."""


class LockTimeoutError(StoreError):
    """Another process held a mutation lock past ``MUTATION_LOCK_TIMEOUT`` (R5).

    The web layer answers ``409`` through ``status``.
    """

    status = 409


class StoreLayoutError(StoreError):
    """The managed data layout exists but cannot be used (docs/24 §D3-4)."""

    # The web layer answers with this status.
    status = 404


class RequestError(StoreError):
    """A clean HTTP error raised while validating an incoming request."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
