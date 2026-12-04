"""OpenCode hygiene analyses: document size and the auto-invoke conflict."""

from __future__ import annotations

import os
from pathlib import Path

from . import file_reads
from .hygiene_base import make_finding, frontmatter_value, record_scopes


# OpenCode keeps only the head of a tool result: 2,000 lines / 50 KiB by
# default (sst/opencode#62718), so the end of a larger SKILL.md is lost.
_OPENCODE_SCOPES = frozenset({"opencode", "agents", "claude-code"})
_OPENCODE_MAX_LINES = 2000
_OPENCODE_MAX_BYTES = 50 * 1024
_OPENCODE_READ_LIMIT = 8 * 1024 * 1024


def _document_size(document: Path) -> tuple[int, int | None] | None:
    """``(bytes, lines)`` of a regular document, or ``None`` when unreadable.

    A FIFO or device is never opened for a blocking read, and a document over
    the read bound reports its size with ``lines`` unknown.
    """
    try:
        data = file_reads.read_regular_file(document, _OPENCODE_READ_LIMIT)
    except file_reads.FileTooLarge:
        try:
            return os.stat(document).st_size, None
        except OSError:
            return None
    except (OSError, ValueError):
        return None
    return len(data), data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1)


def _opencode_size_finding(record: dict) -> dict | None:
    """One warning when OpenCode would cut this enabled document short."""
    if not (record_scopes(record) & _OPENCODE_SCOPES) or record.get("disabled") or record.get("decode_error"):
        return None
    body = record.get("body") if isinstance(record.get("body"), str) else ""
    if len(body.encode("utf-8")) <= _OPENCODE_MAX_BYTES - 4096 and body.count("\n") < _OPENCODE_MAX_LINES - 100:
        return None
    size = _document_size(Path(str(record.get("path") or "")) / "SKILL.md")
    if size is None or (size[0] <= _OPENCODE_MAX_BYTES and (size[1] or 0) <= _OPENCODE_MAX_LINES):
        return None
    return make_finding(
        "opencode-output-truncation", "warning", "observed",
        f"OpenCode reads only the first part of {record.get('name', '')}",
        ("OpenCode keeps the first 2,000 lines / 50 KiB of a tool result by default, so "
         "the end of this SKILL.md (often its final rules) never reaches the model "
         "(sst/opencode#62718)."),
        [record], {"document_bytes": size[0], "document_lines": size[1],
                   "max_bytes": _OPENCODE_MAX_BYTES, "max_lines": _OPENCODE_MAX_LINES},
        "Move reference material into files the skill links to, or put essential rules near the top.",
    )


def opencode_size_findings(prepared: list[dict]) -> list[dict]:
    return [f for f in (_opencode_size_finding(r) for r in prepared) if f]


# OpenCode maps ``disable-model-invocation`` onto ``autoinvoke`` and lets an
# explicit ``metadata.opencode/autoinvoke`` win (sst/opencode#52747, merged
# 2026-10-02), accepting the spellings Claude Code accepts.
_LOOSE_TRUE = frozenset({"true", "yes", "on", "1"})
_LOOSE_FALSE = frozenset({"false", "no", "off", "0"})


def _loose_bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        word = value.strip().lower()
        if word in _LOOSE_TRUE:
            return True
        if word in _LOOSE_FALSE:
            return False
    return None


def _autoinvoke_conflict_finding(record: dict) -> dict | None:
    """Warn when Claude Code's and OpenCode's invocation switches disagree."""
    if not (record_scopes(record) & _OPENCODE_SCOPES) or record.get("disabled"):
        return None
    hidden = _loose_bool(frontmatter_value(record, "disable-model-invocation"))
    metadata = frontmatter_value(record, "metadata")
    offered = _loose_bool(metadata.get("opencode/autoinvoke")) if isinstance(metadata, dict) else None
    if hidden is None or offered is None or hidden != offered:
        return None
    claude = "hides it from" if hidden else "offers it to"
    opencode = "offers it to" if offered else "hides it from"
    return make_finding(
        "opencode-autoinvoke-conflict", "warning", "documented",
        f"{record.get('name', '')} is offered to the model by one agent and hidden by another",
        (f"disable-model-invocation {claude} Claude Code's model, but metadata.opencode/autoinvoke "
         f"{opencode} OpenCode's, and OpenCode lets opencode/autoinvoke win when both are set "
         "(sst/opencode#52747)."),
        [record], {"disable_model_invocation": hidden, "opencode_autoinvoke": offered},
        "Make the two switches agree, or remove opencode/autoinvoke: since OpenCode v2.0.23 "
        "disable-model-invocation alone is honoured.",
    )


def autoinvoke_conflict_findings(prepared: list[dict]) -> list[dict]:
    return [f for f in (_autoinvoke_conflict_finding(r) for r in prepared) if f]
