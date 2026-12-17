"""Shared mechanics for private, expiring, single-use review artifacts.

``registry``, ``backup_sync`` and ``source_update`` deliberately keep their own
storage shape, ids, statuses, expiry rules, size limits, JSON framing, errors
and locks: do not unify them. REST callers branch on their messages and codes.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
from pathlib import Path
from typing import Any, Callable, TypeGuard

from .atomic_io import fsync_directory
from .file_reads import FileTooLarge, NotRegularFile, SymlinkNotAllowed, read_regular_file
from .path_safety import fchmod_private


REVIEW_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
PLAN_TOKEN_PATTERN = re.compile(r"[0-9a-f]{32}\.[0-9a-f]{64}\Z")

CREDENTIAL_KEYS = frozenset({"authorization", "bearer", "credential", "password", "secret", "token"})

#: ``raise fail(message)``.
Fail = Callable[[str], BaseException]


def new_review_id() -> str:
    return secrets.token_hex(16)


def is_valid_review_id(review_id: object) -> TypeGuard[str]:
    return isinstance(review_id, str) and REVIEW_ID_PATTERN.fullmatch(review_id) is not None


def _plan_token(nonce: str, binding: str) -> str:
    digest = hashlib.sha256((nonce + binding).encode("ascii")).hexdigest()
    return f"{nonce}.{digest}"


def issue_plan_token(binding: str) -> str:
    """Distinguish separate previews even when undo restores the same inputs."""
    return _plan_token(new_review_id(), binding)


def is_plan_token(token: object) -> bool:
    return isinstance(token, str) and PLAN_TOKEN_PATTERN.fullmatch(token) is not None


def matches_plan_token(token: str, binding: str) -> bool:
    return is_plan_token(token) and hmac.compare_digest(token, _plan_token(token[:32], binding))


def has_review_header(value: object) -> TypeGuard[dict]:
    return isinstance(value, dict) and value.get("version") == 1


def ensure_private_directory(directory: str | Path) -> None:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)


def reject_symlink_ancestors(
    path: str | Path,
    fail: Fail,
    *,
    symlink_message: str,
    inspect_message: str | None,
    normalize: bool = True,
) -> None:
    """``inspect_message=None`` lets the ``OSError`` for an unreadable component propagate."""
    current = Path(os.path.abspath(path)) if normalize else Path(path)
    while True:
        try:
            is_link = current.is_symlink()
        except OSError as exc:
            if inspect_message is None:
                raise
            raise fail(inspect_message.format(exc=exc)) from exc
        if is_link:
            raise fail(symlink_message)
        if current.parent == current:
            return
        current = current.parent


def reject_credential_keys(
    value: object,
    fail: Fail,
    *,
    message: str,
    allowed: frozenset[str] = frozenset(),
    keys: frozenset[str] = CREDENTIAL_KEYS,
) -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = key.lower().replace("-", "_") if isinstance(key, str) else ""
            if normalized not in allowed and (
                normalized in keys or any(part in keys for part in normalized.split("_"))
            ):
                raise fail(message)
            reject_credential_keys(nested, fail, message=message, allowed=allowed, keys=keys)
    elif isinstance(value, list):
        for nested in value:
            reject_credential_keys(nested, fail, message=message, allowed=allowed, keys=keys)


def review_expiry(record: object, *, numeric_strings: bool = False):
    """Only ``source_update`` accepts ``numeric_strings``."""
    if not isinstance(record, dict):
        return None
    value: Any = record.get("expires_epoch")
    if isinstance(value, (int, float)):
        return value
    if numeric_strings:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    return None


def encode_review(
    record: object,
    *,
    separators: tuple[str, str] | None = None,
    fail: Fail | None = None,
    json_error: str | None = None,
) -> bytes:
    """Without ``fail``, ``TypeError``/``ValueError`` propagates."""
    try:
        return json.dumps(
            record, ensure_ascii=False, sort_keys=True, separators=separators
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        if fail is None or json_error is None:
            raise
        raise fail(json_error.format(exc=exc)) from exc


def enforce_review_size(encoded: bytes, limit: int, fail: Fail, message: str) -> None:
    if len(encoded) > limit:
        raise fail(message)


def write_private_bytes(path: str | Path, payload: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".review-tmp", dir=path.parent
    )
    temporary_path = Path(temporary)
    try:
        try:
            fchmod_private(fd)
        except BaseException:
            os.close(fd)
            raise
        try:
            stream = os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)
            raise
        with stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
        fsync_directory(path.parent)
    finally:
        temporary_path.unlink(missing_ok=True)


def read_bounded_json(
    path: str | Path,
    limit: int,
    fail: Fail,
    *,
    missing_message: str,
    size_message: str,
    unreadable_message: str,
) -> object:
    path = Path(path)
    try:
        raw = read_regular_file(path, limit, follow_symlinks=False)
    except FileTooLarge:
        raise fail(size_message) from None
    except (SymlinkNotAllowed, NotRegularFile, FileNotFoundError, NotADirectoryError):
        raise fail(missing_message) from None
    except (OSError, ValueError) as exc:
        raise fail(unreadable_message.format(exc=exc)) from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise fail(unreadable_message.format(exc=exc)) from exc


def require_status(record: object, expected: str, fail: Fail, message: str) -> None:
    if not isinstance(record, dict) or record.get("status") != expected:
        raise fail(message)
