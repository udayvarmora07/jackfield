"""The saved-run store: finished AI runs as JSON files under ``<data>/ai/runs``.

Run files are local evidence, never SQLite, and only the newest ``KEEP_RUNS``
are kept.  Every AI feature saves through here; reads are bounded and refuse
linked files or linked AI directories.
"""
from __future__ import annotations

import json
import re
import secrets
import time
from collections.abc import Iterator
from pathlib import Path

from .ai_errors import AiError
from .ai_ledger import ai_dir
from .atomic_io import atomic_write_text
from .file_reads import read_regular_file
from .path_safety import mkdir_private

__all__ = ["KEEP_RUNS", "MAX_AI_ARTIFACT_BYTES", "evidence", "list_runs", "read_ai_json",
           "read_run", "recent_ids", "save_run"]

KEEP_RUNS = 50
MAX_AI_ARTIFACT_BYTES = 16 * 1024 * 1024
_RUN_ID = re.compile(r"[a-z-]+-\d{8}T\d{6}Z-[0-9a-f]{8}")


def _new_run_id(kind: str) -> str:
    """``<kind>-<UTC stamp>-<8 hex>``; ``_RUN_ID`` and ``recent_ids`` (``<kind>-*``) read it back."""
    return f"{kind}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{secrets.token_hex(4)}"


def read_ai_json(path: Path) -> dict:
    """Bound private AI artifacts and refuse linked files or AI subdirectories."""
    if path.parent.is_symlink() or path.parent.parent.is_symlink():
        raise AiError("AI artifact directories must not be symlinks", "ai-input")
    # ASCII-escaped JSON for 600 full descriptions can exceed 11 MiB.
    if path.lstat().st_size > MAX_AI_ARTIFACT_BYTES:
        raise AiError("AI artifact exceeds the 16 MiB limit", "ai-input")
    raw = read_regular_file(path, MAX_AI_ARTIFACT_BYTES, follow_symlinks=False)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise AiError("AI artifact must be a JSON object", "ai-input")
    return data


def runs_dir(data_dir: Path) -> Path:
    return ai_dir(data_dir) / "runs"


def evidence(result: dict, *omit: str) -> dict:
    return {key: value for key, value in result.items()
            if key not in ("plan", "destination") and key not in omit}


def save_run(data_dir: Path, result: dict) -> str:
    directory = mkdir_private(runs_dir(data_dir))
    run_id = _new_run_id(result['kind'])
    atomic_write_text(directory / f"{run_id}.json", json.dumps(evidence(result), indent=1, sort_keys=True))
    try:
        files = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[KEEP_RUNS:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass
    return run_id


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def _summary(path: Path) -> dict | None:
    try:
        data = read_ai_json(path)
    except (OSError, ValueError, RecursionError, AiError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("run", {}), dict):
        return None
    return {"run_id": path.stem, "kind": data.get("kind"), "scope": data.get("scope"),
            "name": data.get("name"), "started": (data.get("run") or {}).get("started"),
            "model": (data.get("run") or {}).get("model"), "status": data.get("status")}


def list_runs(data_dir: Path, limit: int = 20) -> list[dict]:
    try:
        files = sorted(runs_dir(data_dir).glob("*.json"), key=_mtime, reverse=True)
    except OSError:
        return []
    out = []
    for path in files:
        summary = _summary(path)
        if summary is not None:
            out.append(summary)
        if len(out) >= limit:
            break
    return out


def recent_ids(data_dir: Path, kind: str) -> Iterator[str]:
    """Run ids of one kind, newest first, at most ``KEEP_RUNS``.

    Callers read each with ``read_run`` and decide what an unreadable file means.
    """
    files = sorted(runs_dir(data_dir).glob(f"{kind}-*.json"),
                   key=lambda path: (_mtime(path), path.name), reverse=True)
    for path in files[:KEEP_RUNS]:
        yield path.stem


def read_run(data_dir: Path, run_id: str) -> dict:
    if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
        raise AiError("unknown run id", "ai-input")
    path = runs_dir(data_dir) / f"{run_id}.json"
    try:
        return read_ai_json(path)
    except FileNotFoundError:
        raise AiError("that run no longer exists", "ai-not-found", 404) from None
    except (OSError, ValueError, RecursionError):
        raise AiError("that run file cannot be read", "ai-input") from None
