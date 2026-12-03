"""Transcript record parsers for usage counting: one function per agent.

Transcript formats are private vendor details and differ per agent, so each
agent keeps its own ``_<agent>_event``; ``_PARSERS`` dispatches by agent id.
Consent, the cache and the report stay in ``usage``.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shlex
from pathlib import Path

from . import paths as _paths
from .agents import config_root

MAX_NAME_LEN = 64
_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*(?::[a-z0-9]+(?:-[a-z0-9]+)*)?$")
_ISO = re.compile(r"^\d{4}-\d\d-\d\d(?:T|$)")
_WINDOWS = os.name == "nt"
_SKILL_PATH_HEAD = re.compile(
    r"^\s*<skill>\s*<name>([a-z0-9]+(?:-[a-z0-9]+)*)</name>\s*<path>([^<\r\n]{1,2048})</path>")

Event = tuple[str, str, str, str]


def utc_day(value: object) -> str | None:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return None
    try:
        if isinstance(value, str):
            if not _ISO.match(value):
                return None
            parsed = _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_dt.timezone.utc)
        else:
            parsed = _dt.datetime.fromtimestamp(float(value) / (1000 if value > 10**11 else 1), _dt.timezone.utc)
        return parsed.astimezone(_dt.timezone.utc).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def valid_name(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > MAX_NAME_LEN + 7 or not _NAME.fullmatch(value):
        return None
    return value


def _known_skill_roots(home: Path | None = None) -> tuple[Path, ...]:
    base = home or _paths.home_dir()
    claude = config_root("claude-code", base)
    codex = config_root("codex", base)
    return (base / ".agents" / "skills", claude / "skills", codex / "skills",
            base / ".gemini" / "skills", base / ".commandcode" / "skills",
            base / ".cursor" / "skills", base / ".opencode" / "skills")


def _tool_use_event(row: dict, day: str, tool: str, key: str) -> Event | None:
    """Claude Code and Command Code both log a ``tool_use`` part naming the skill."""
    message = row.get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant":
        return None
    content = message.get("content")
    if not isinstance(content, list):
        return None
    for part in content:
        if not isinstance(part, dict) or part.get("type") != "tool_use" or part.get("name") != tool:
            continue
        inp = part.get("input")
        name = valid_name(inp.get(key) if isinstance(inp, dict) else None)
        ident = part.get("id")
        if name and isinstance(ident, str) and ident:
            return name, day, "explicit", ident[:256]
    return None


def _claude_event(row: dict, day: str, home: Path | None) -> Event | None:
    return _tool_use_event(row, day, "Skill", "skill")


def _commandcode_event(row: dict, day: str, home: Path | None) -> Event | None:
    return _tool_use_event(row, day, "activate_skill", "name")


def _codex_event(row: dict, day: str, home: Path | None) -> Event | None:
    message = row.get("message")
    items = message.get("content") if isinstance(message, dict) else row.get("content")
    if not isinstance(items, list):
        return None
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("type") in ("text", "input_text") and isinstance(message, dict) and message.get("role") == "user":
            fragment = item.get("text")
            if not isinstance(fragment, str):
                continue
            match = _SKILL_PATH_HEAD.search(fragment)
            if match:
                name = valid_name(match.group(1))
                candidate = Path(match.group(2))
                known_roots = _known_skill_roots(home)
                ident = item.get("call_id") or item.get("id") or message.get("id") or row.get("id")
                if (name and candidate.is_absolute()
                        and _known_skill_path(candidate, known_roots)
                        and isinstance(ident, str) and ident):
                    return name, day, "explicit", ident[:256]
        if item.get("type") == "exec" or item.get("kind") == "exec_command":
            path = item.get("path")
            if isinstance(path, str) and path.endswith("/SKILL.md"):
                # Count only structured paths inside conventional skill roots.
                candidate = Path(path)
                known_roots = _known_skill_roots(home)
                if not _known_skill_path(candidate, known_roots):
                    continue
                match = re.search(r"/([a-z0-9]+(?:-[a-z0-9]+)*)/SKILL\.md$", path)
                name = valid_name(match.group(1)) if match else None
                ident = item.get("call_id") or item.get("id")
                if name and isinstance(ident, str) and ident:
                    return name, day, "inferred", ident[:256]
    return None


def _gemini_event(row: dict, day: str, home: Path | None) -> Event | None:
    message = row.get("message")
    record = message if isinstance(message, dict) else row
    if record.get("type") != "gemini":
        return None
    calls = record.get("toolCalls")
    if isinstance(calls, list):
        for call in calls:
            if not isinstance(call, dict) or call.get("name") != "activate_skill":
                continue
            args = call.get("args") or call.get("input")
            name = valid_name(args.get("name") if isinstance(args, dict) else None)
            ident = call.get("id") or call.get("callId")
            if name and isinstance(ident, str) and ident:
                return name, day, "explicit", ident[:256]
    return None


_PARSERS = {
    "claude-code": _claude_event,
    "commandcode": _commandcode_event,
    "codex": _codex_event,
    "gemini": _gemini_event,
}
# Where each agent's records carry the list that holds one event per element.
_PART_LISTS = {"claude-code": "content", "commandcode": "content",
               "codex": "content", "gemini": "toolCalls"}


def _event(agent: str, row: dict, *, home: Path | None = None) -> Event | None:
    """Extract a single event from known structured record shapes."""
    message = row.get("message")
    timestamp = (row.get("timestamp") or row.get("created_at") or row.get("time")
                 or (message.get("timestamp") if isinstance(message, dict) else None))
    day = utc_day(timestamp)
    parser = _PARSERS.get(agent)
    if day is None or parser is None:
        return None
    return parser(row, day, home)


def events(agent: str, row: dict, *, home: Path | None = None) -> list[Event]:
    """Extract all known structured skill calls in a transcript record."""
    if isinstance(row, list):
        return [event for item in row if isinstance(item, dict) for event in events(agent, item, home=home)]
    if agent == "gemini" and isinstance(row, dict) and isinstance(row.get("messages"), list):
        return [event for item in row["messages"] if isinstance(item, dict)
                for event in events(agent, item, home=home)]
    if agent == "codex" and isinstance(row, dict) and row.get("type") == "response_item":
        payload = row.get("payload")
        if not isinstance(payload, dict):
            return []
        if payload.get("type") == "message":
            normalized = dict(row, message=payload)
            normalized.pop("type", None)
            return events(agent, normalized, home=home)
        if payload.get("type") == "function_call" and payload.get("name") == "exec_command":
            return _codex_exec_events(row, payload, home=home)
        return []
    message = row.get("message")
    key = _PART_LISTS.get(agent)
    parts = None
    if key == "content":
        parts = message.get("content") if isinstance(message, dict) else None
    elif key:
        parts = message.get(key) if isinstance(message, dict) else row.get(key)
    if isinstance(parts, list):
        found_events = []
        for part in parts:
            if isinstance(part, dict):
                reduced = dict(row)
                reduced["message"] = dict(message if isinstance(message, dict) else row, **{key: [part]})
                found = _event(agent, reduced, home=home)
                if found:
                    found_events.append(found)
        return found_events
    found = _event(agent, row, home=home)
    return [found] if found else []


def _codex_command_words(command, *, windows: bool) -> list[str]:
    if isinstance(command, list):
        return [word for word in command if isinstance(word, str)]
    if not isinstance(command, str):
        return []
    try:
        words = shlex.split(command, posix=not windows)
    except ValueError:
        return []
    if windows:
        # Keep path separators. shlex's non-POSIX mode leaves outer quotes intact.
        return [word[1:-1] if word[:1] in {"'", '"'} and word[-1:] == word[:1] else word
                for word in words]
    return words


def _known_skill_path(candidate, roots):
    return (candidate.is_absolute() and candidate.name == "SKILL.md"
            and ".." not in candidate.parts
            and any(candidate.is_relative_to(root) for root in roots))


def _codex_exec_events(row: dict, payload: dict, *, home: Path | None = None) -> list[Event]:
    """Count only structured Codex exec calls that read a known skill file."""
    raw_args = payload.get("arguments")
    if not isinstance(raw_args, str):
        return []
    try:
        args = json.loads(raw_args)
    except (ValueError, RecursionError):
        return []
    command = (args.get("command") or args.get("cmd")) if isinstance(args, dict) else None
    words = _codex_command_words(command, windows=_WINDOWS)
    if not words or Path(words[0]).name not in {"cat", "head", "tail", "less", "more"}:
        return []
    call_id = payload.get("call_id")
    day = utc_day(row.get("timestamp"))
    if not isinstance(call_id, str) or not call_id or day is None:
        return []
    roots = _known_skill_roots(home)
    events = []
    names = set()
    for word in words[1:]:
        candidate = Path(word)
        if not _known_skill_path(candidate, roots):
            continue
        name = valid_name(candidate.parent.name)
        if name and name not in names:
            # Keep the first call's existing cache identity when replaying
            # older transcripts. Additional names share the call, not its ID.
            identity = call_id[:256] if not names else f"{call_id[:256]}\0{name}"
            events.append((name, day, "inferred", identity))
            names.add(name)
    return events
