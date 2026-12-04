"""Usage ledger and day-cap reservations for AI calls.

Owns ``<data>/ai/usage.jsonl`` (counts and hashes, never content) and
``<data>/ai/reservations.json`` (in-flight calls of any process), so the
per-day input-token cap holds across concurrent runs.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

from .ai_errors import AiError
from .atomic_io import atomic_write_text, mutation_lock
from .path_safety import mkdir_private

#: A day-cap reservation older than this belongs to a crashed process.
RESERVATION_TTL = 900.0


def ai_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "ai"


def _usage_path(data_dir: Path) -> Path:
    return ai_dir(data_dir) / "usage.jsonl"


def _retention_cutoff(today: str) -> str:
    return (date.fromisoformat(today) - timedelta(days=90)).isoformat()


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _ledger_row(line: str) -> dict | None:
    try:
        row = json.loads(line)
        return row if isinstance(row, dict) else None
    except ValueError:
        return None


def _old_usage_row(row: dict | None, cutoff: str) -> bool:
    if row is None or not isinstance(row.get("at"), str):
        return False
    stamp = row["at"][:10]
    try:
        return date.fromisoformat(stamp).isoformat() == stamp and stamp < cutoff
    except ValueError:
        return False


def _compact_usage(path: Path, cutoff: str) -> None:
    """Stream an oversized ledger to an atomic replacement under its lock."""
    fd, temporary = tempfile.mkstemp(prefix=".usage-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out, path.open("rb") as src:
            for line in src:
                row = _ledger_row(line.decode("utf-8", errors="replace"))
                if not _old_usage_row(row, cutoff):
                    out.write(line)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _usage_counts(path: Path, today: str, cutoff: str) -> tuple[int, int, int, bool]:
    calls = input_tokens = output_tokens = 0
    has_old = False
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            row = _ledger_row(line)
            has_old = has_old or _old_usage_row(row, cutoff)
            if row is None or str(row.get("at", ""))[:10] != today:
                continue
            try:
                incoming = max(0, int(row.get("input_tokens") or 0))
                outgoing = max(0, int(row.get("output_tokens") or 0))
            except (ValueError, TypeError, OverflowError):
                continue
            calls += 1
            input_tokens += incoming
            output_tokens += outgoing
    return calls, input_tokens, output_tokens, has_old


def _prune_usage(path: Path, cutoff: str) -> None:
    try:
        with mutation_lock(path):
            if path.stat().st_size > 1024 * 1024:
                _compact_usage(path, cutoff)
    except OSError:
        pass  # The existing ledger remains usable if compaction fails.


def usage_summary(data_dir: Path) -> dict:
    """Today's recorded calls and tokens (UTC day), from the ledger."""
    today = _today()
    cutoff = _retention_cutoff(today)
    path = _usage_path(data_dir)
    calls = input_tokens = output_tokens = 0
    try:
        calls, input_tokens, output_tokens, has_old = _usage_counts(path, today, cutoff)
        if has_old and path.stat().st_size > 1024 * 1024:
            _prune_usage(path, cutoff)
    except OSError:
        pass
    return {"day": today, "calls": calls, "input_tokens": input_tokens,
            "output_tokens": output_tokens}


def record_usage(data_dir: Path, row: dict) -> None:
    mkdir_private(ai_dir(data_dir))
    path = _usage_path(data_dir)
    with mutation_lock(path):
        _append_usage(path, row)


def _append_usage(path: Path, row: dict) -> None:
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a+b") as handle:
        if handle.seek(0, os.SEEK_END):
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                handle.write(b"\n")
        handle.write((json.dumps(row, sort_keys=True) + "\n").encode("utf-8"))


def _reservations_path(data_dir: Path) -> Path:
    return ai_dir(data_dir) / "reservations.json"


def _load_reservations(data_dir: Path, now: float) -> dict:
    """Live in-flight reservations; unreadable or expired entries are ignored."""
    try:
        data = json.loads(_reservations_path(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    live = {}
    for key, entry in (data.items() if isinstance(data, dict) else ()):
        tokens = entry.get("tokens") if isinstance(entry, dict) else None
        stamp = entry.get("at") if isinstance(entry, dict) else None
        if (isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0
                and isinstance(stamp, (int, float)) and 0 <= now - stamp < RESERVATION_TTL):
            live[key] = {"tokens": tokens, "at": stamp}
    return live


def _store_reservations(data_dir: Path, held: dict) -> None:
    mkdir_private(ai_dir(data_dir))
    atomic_write_text(_reservations_path(data_dir), json.dumps(held, sort_keys=True) + "\n")


def active_reservations(data_dir: Path) -> int:
    """Tokens currently reserved by in-flight calls of any process."""
    return sum(e["tokens"] for e in _load_reservations(Path(data_dir), time.time()).values())


def _today_input_tokens(data_dir: Path) -> int:
    today = _today()
    cutoff = _retention_cutoff(today)
    try:
        return _usage_counts(_usage_path(data_dir), today, cutoff)[1]
    except OSError:
        return 0


def committed_day_tokens(data_dir: Path) -> int:
    """Today's recorded input tokens plus every live in-flight reservation."""
    with mutation_lock(_usage_path(data_dir)):
        return _today_input_tokens(Path(data_dir)) + active_reservations(Path(data_dir))


def reserve_day_tokens(data_dir: Path, estimate: int, cap: int) -> str:
    """Admit one call against today's cap, counting other runs' in-flight calls.

    Recorded usage and live reservations are read under the ledger lock, so
    two concurrent runs can no longer each spend up to the cap they observed.
    """
    key = os.urandom(8).hex()
    with mutation_lock(_usage_path(data_dir)):
        now = time.time()
        held = _load_reservations(data_dir, now)
        committed = _today_input_tokens(data_dir) + sum(e["tokens"] for e in held.values())
        if committed + estimate > cap:
            raise AiError(f"today's {cap:,}-token AI cap is reached (recorded and in-flight "
                          "calls included)", "ai-budget", 409)
        held[key] = {"tokens": estimate, "at": now}
        try:
            _store_reservations(data_dir, held)
        except OSError as exc:
            # Fail closed: an unrecorded reservation would let other runs overspend.
            raise AiError(f"cannot record the AI token reservation: {exc.strerror or exc}",
                          "ai-settings") from None
    return key


def release_day_tokens(data_dir: Path, key: str) -> None:
    try:
        with mutation_lock(_usage_path(data_dir)):
            held = _load_reservations(data_dir, time.time())
            if held.pop(key, None) is not None or _reservations_path(data_dir).exists():
                _store_reservations(data_dir, held)
    except OSError:
        pass  # An unreleased reservation expires after RESERVATION_TTL.
