"""Preview, install, remove, report and test the local skill picker hook.

The picker program is copied into the manager data directory so the agent
settings point at a stable path. Settings writes follow the same guarded rules
as native profile writes: a plan token, a private backup, a staged replace and
a post-write check. Every function here is CLI-only; there is no web route.
"""
from __future__ import annotations

import base64
import copy as copy_module
import errno
import hashlib
import json
import math
import os
import re
import secrets
import shlex
import stat
import subprocess  # nosec B404 - list argv only; the one shell probe quotes every part.
import sys
import sysconfig
import tempfile
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from . import atomic_io
from . import native_profiles as native
from . import paths
from .agents import config_root
from .atomic_io import fsync_directory, mutation_lock, register_lock_root
from .cli_output import sanitize_text
from .file_reads import (
    FileTooLarge,
    NotRegularFile,
    SymlinkNotAllowed,
    file_revision,
    open_directory,
    read_regular_file,
    read_regular_file_with_stat,
)
from .path_safety import is_link, mkdir_private
from .picker_agents import AGENTS

PROGRAM_MISSING = "This install has no picker program for this system."
VERSION_TIMEOUT = 2.0
EXPLAIN_TIMEOUT = 5.0
HOOK_TIMEOUT = 5
SESSION_RETENTION_DAYS = 30
BACKUP_RETENTION = 10
MAX_PROGRAM_BYTES = 64 * 1024 * 1024
MAX_PROMPT_BYTES = 4 * 1024 * 1024
INDEX_INFO_TIMEOUT = 5.0
BUILD_TIMEOUT = 60.0
SKILL_LIMIT = 5000
EVENT = "UserPromptSubmit"
SILENT_REASON_TEXT = {
    "off": "the picker is switched off",
    "empty": "the prompt is empty",
    "slash": "the prompt starts with /, $ or !",
    "named_skill": "the prompt already names an installed skill",
    "no_skills_request": "the prompt asks for no skills",
    "approval": "the prompt is only an approval or acknowledgement",
    "host_message": "the prompt is a host message",
    "building": "the skill index is still being built",
    "too_many_skills": (
        f"too many skills for the picker (limit {SKILL_LIMIT}); the hook stays silent; "
        "reduce candidate skills and retry"
    ),
    "index_too_large": (
        "the skill index is too large; the hook stays silent; "
        "reduce candidate skills and retry"
    ),
    "below_threshold": "no skill scored above the cut-off",
    "no_skills": "no personal skills are indexed",
}
COVERAGE_NOTE = (
    "Only personal skills are covered; project skills are not covered because "
    "a cloned repository can ship skills written to win every prompt and "
    "Claude Code lets a project skill approve its own tools, and plugin skills "
    "are not covered yet."
)
TRUST_NOTE = "Codex skips a new or changed hook until you trust it once in /hooks."
MANUAL_REMOVE_PATH = "hooks.UserPromptSubmit"
_DIFF_BASE = {'{', '}', '[', ']', '{}', '[]', '"hooks": {', '"UserPromptSubmit": ['}


class PickerError(ValueError):
    """Unsafe, missing or stale picker request."""


def _validate_agent(agent) -> None:
    if agent not in AGENTS:
        raise PickerError("Unsupported agent; choose claude-code or codex.")


def silent_reason_text(reason) -> str:
    if isinstance(reason, str):
        return SILENT_REASON_TEXT.get(
            reason, f"the picker stayed silent ({sanitize_text(reason)})"
        )
    return "the picker stayed silent"


def _is_windows(windows=None) -> bool:
    return os.name == "nt" if windows is None else bool(windows)


def _abs_path(value) -> Path:
    return Path(os.path.abspath(os.path.expanduser(os.fspath(value))))


def _program_filename(windows=None) -> str:
    return "sneck-pick.exe" if _is_windows(windows) else "sneck-pick"


def _copy_path(data_dir, windows=None) -> Path:
    return Path(data_dir) / "picker" / "bin" / _program_filename(windows)


def _run_version(path):
    try:
        if not path or not os.path.isfile(path):
            return None
        result = subprocess.run(  # nosec B603 - picker binary path, fixed argv, no shell.
            [os.fspath(path), "--version"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=VERSION_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if result.returncode != 0:
        return None
    try:
        text = result.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None
    lines = text.strip().splitlines()
    if len(lines) != 1:
        return None
    match = re.fullmatch(r"sneck-pick\s+(\S+)", lines[0].strip())
    if not match:
        return None
    version = match.group(1)
    if not all(32 <= ord(char) < 127 for char in version):
        return None
    return version


def _source_candidates(windows=None):
    override = os.environ.get("SNECK_PICK_BIN")
    if override:
        return [_abs_path(override)]
    folders = []
    try:
        scripts = sysconfig.get_path("scripts")
    except (KeyError, OSError, ValueError):
        scripts = None
    if scripts:
        folders.append(Path(scripts))
    if sys.executable:
        folders.append(Path(sys.executable).parent)
    if sys.argv and sys.argv[0]:
        folders.append(Path(os.path.abspath(sys.argv[0])).parent)
    name = _program_filename(windows)
    seen = set()
    candidates = []
    for folder in folders:
        key = os.path.normcase(os.path.abspath(os.fspath(folder)))
        if key in seen:
            continue
        seen.add(key)
        candidates.append(folder / name)
    return candidates


def _program_bytes(path) -> bytes:
    try:
        with open(path, "rb") as stream:
            data = stream.read(MAX_PROGRAM_BYTES + 1)
    except OSError as exc:
        raise PickerError("Picker program could not be read.") from exc
    if len(data) > MAX_PROGRAM_BYTES:
        raise PickerError("Picker program is too large.")
    return data


def resolve_program(windows=None) -> dict:
    windows = _is_windows(windows)
    problem = PROGRAM_MISSING
    problem_path = None
    problem_version = None
    for candidate in _source_candidates(windows):
        version = _run_version(candidate)
        if version is None:
            continue
        try:
            data = _program_bytes(candidate)
        except PickerError as exc:
            if problem == PROGRAM_MISSING:
                problem = str(exc)
                problem_path = str(candidate)
                problem_version = version
            continue
        return {
            "present": True,
            "path": str(candidate),
            "version": version,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
            "problem": None,
        }
    return {
        "present": False,
        "path": problem_path,
        "version": problem_version,
        "sha256": None,
        "size": None,
        "problem": problem,
    }


def _version_tuple(text):
    parts = re.findall(r"\d+", text or "")
    return tuple(int(part) for part in parts) if parts else None


def _compare_versions(left, right) -> str:
    left_parts = _version_tuple(left)
    right_parts = _version_tuple(right)
    if left_parts is None or right_parts is None:
        return "unknown"
    width = max(len(left_parts), len(right_parts))
    left_parts = left_parts + (0,) * (width - len(left_parts))
    right_parts = right_parts + (0,) * (width - len(right_parts))
    if left_parts == right_parts:
        return "same"
    return "older" if left_parts < right_parts else "newer"


def _config_dir(agent) -> Path:
    return config_root(
        agent, paths.home_dir(), blank_is_unset=True, absolute_only=True
    )


def settings_path(agent, windows=None) -> Path:
    _validate_agent(agent)
    name = "settings.json" if agent == "claude-code" else "hooks.json"
    return _config_dir(agent) / name


def _guarded_paths() -> bool:
    return (
        os.name == "posix"
        and all(hasattr(os, name) for name in ("O_NOFOLLOW", "O_DIRECTORY", "fchmod"))
    )


def _open_settings_dir(path: Path) -> int:
    try:
        return open_directory(path.parent)
    except FileNotFoundError:
        raise PickerError(f"Settings directory does not exist: {path.parent}") from None
    except OSError as exc:
        raise PickerError("Settings path is unavailable or unsafe.") from exc


def _read_snapshot_fd(fd: int, name: str):
    try:
        return native._read_snapshot(fd, name)
    except FileNotFoundError:
        return None, None
    except native.NativeProfileError as exc:
        raise PickerError(str(exc)) from None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise PickerError("Settings file is a symbolic link; refused.") from None
        raise PickerError("Settings file is unavailable or unsafe.") from exc


def _read_snapshot_path(path: Path):
    if is_link(path.parent) or not path.parent.is_dir():
        if not path.parent.exists() and not is_link(path.parent):
            raise PickerError(f"Settings directory does not exist: {path.parent}")
        raise PickerError("Settings path is unavailable or unsafe.")
    if is_link(path):
        raise PickerError("Settings file is a symbolic link; refused.")
    try:
        data, info = read_regular_file_with_stat(path, native.MAX_CONFIG_BYTES, follow_symlinks=False)
    except FileNotFoundError:
        return None, None
    except SymlinkNotAllowed:
        raise PickerError("Settings file is a symbolic link; refused.") from None
    except (NotRegularFile, FileTooLarge):
        raise PickerError("Settings file is not regular or exceeds 1 MiB.") from None
    except OSError as exc:
        raise PickerError("Settings file is unavailable or unsafe.") from exc
    return data, info


def _read_settings(path: Path):
    if not path.parent.exists() and not is_link(path.parent):
        return None, None, None
    if _guarded_paths():
        fd = _open_settings_dir(path)
        try:
            data, info = _read_snapshot_fd(fd, path.name)
        finally:
            os.close(fd)
    else:
        data, info = _read_snapshot_path(path)
    return data, None if info is None else stat.S_IMODE(info.st_mode), info


def _read_optional(path: Path):
    try:
        data, _, _ = _read_settings(path)
        return data, None
    except PickerError as exc:
        return None, str(exc)


def _format_config(data):
    if data is None:
        return {}, (2, False, False, True), True, None
    try:
        config, style = native._format(data)
        return config, style, True, None
    except (native.NativeProfileError, ValueError, UnicodeError, RecursionError):
        return None, None, False, "Settings are not strict JSON that round-trips byte for byte."


def _validate_shape(config) -> str | None:
    hooks = config.get("hooks")
    if hooks is not None and not isinstance(hooks, dict):
        return "Unexpected hooks value in settings."
    if not isinstance(hooks, dict):
        return None
    event = hooks.get(EVENT)
    if event is not None and not isinstance(event, list):
        return "Unexpected UserPromptSubmit value in settings."
    if not isinstance(event, list):
        return None
    for group in event:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            return "Unexpected hook group in settings."
        if any(not isinstance(handler, dict) for handler in group["hooks"]):
            return "Unexpected hook handler in settings."
    return None


def _win_quote(arg: str) -> str:
    if arg and all(char.isalnum() or char in "_-.:/\\" for char in arg):
        return arg
    body = re.sub(r"(\\+)$", r"\1\1", arg)
    return '"' + body + '"'


def _codex_shell_command(binary, agent, data_dir, windows=None) -> str:
    windows = _is_windows(windows)
    parts = [str(binary), "hook", "--agent", agent, "--data", str(data_dir)]
    if not windows:
        return " ".join(shlex.quote(part) for part in parts)
    for part in parts:
        bad_char = any(ord(char) < 32 or ord(char) == 127 for char in part)
        if bad_char or any(char in part for char in '"%!'):
            raise PickerError("The picker path cannot be quoted safely for Codex on Windows.")
    return " ".join(_win_quote(part) for part in parts)


def _hook_entry(agent, copy_path, data_dir, windows=None) -> dict:
    if agent == "claude-code":
        return {
            "type": "command",
            "command": str(copy_path),
            "args": ["hook", "--agent", "claude-code", "--data", str(data_dir)],
            "timeout": HOOK_TIMEOUT,
        }
    return {
        "type": "command",
        "command": _codex_shell_command(copy_path, agent, data_dir, windows),
        "timeout": HOOK_TIMEOUT,
    }


def _basename(path_text: str) -> str:
    return re.split(r"[/\\]", path_text)[-1].lower()


def _is_sneck_name(path_text: str) -> bool:
    return _basename(path_text) in {"sneck-pick", "sneck-pick.exe"}


def _shell_words(text: str):
    words = []
    buffer: list[str] = []
    quote = None
    for char in text:
        if quote:
            if char == quote:
                quote = None
            else:
                buffer.append(char)
        elif char in "'\"":
            quote = char
        elif char.isspace():
            if buffer:
                words.append("".join(buffer))
                buffer = []
        else:
            buffer.append(char)
    if quote is not None:
        return []
    if buffer:
        words.append("".join(buffer))
    return words


def _join_shell_words(words, windows) -> str:
    if windows:
        return " ".join(_win_quote(word) for word in words)
    return " ".join(shlex.quote(word) for word in words)


def _entry_match(handler, agent, windows=None):
    if not isinstance(handler, dict) or handler.get("type") != "command":
        return None
    if agent == "claude-code":
        command = handler.get("command")
        args = handler.get("args")
        if not isinstance(command, str) or not isinstance(args, list) or len(args) != 5:
            return None
        if not all(isinstance(part, str) for part in args):
            return None
        if args[:4] != ["hook", "--agent", agent, "--data"] or not _is_sneck_name(command):
            return None
        return {"path": command, "data": args[4]}
    command = handler.get("command")
    if not isinstance(command, str):
        return None
    words = _shell_words(command)
    if len(words) != 6 or words[1:5] != ["hook", "--agent", agent, "--data"]:
        return None
    if not _is_sneck_name(words[0]):
        return None
    return {"path": words[0], "data": words[5]}


def _match_target(match, copy_path, data_dir) -> bool:
    return (
        _same_path_key(match["path"]) == _same_path_key(copy_path)
        and _same_path_key(match["data"]) == _same_path_key(data_dir)
    )


def _entry_matches_target(handler, agent, copy_path, data_dir, windows=None) -> bool:
    match = _entry_match(handler, agent, windows)
    return match is not None and _match_target(match, copy_path, data_dir)


def _scan_event(event, agent, windows=None, copy_path=None, data_dir=None):
    records = []
    if not isinstance(event, list):
        return records
    for group_index, group in enumerate(event):
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            continue
        matcher = group.get("matcher") if isinstance(group.get("matcher"), str) else None
        for handler_index, handler in enumerate(group["hooks"]):
            match = _entry_match(handler, agent, windows)
            if match is None:
                continue
            if copy_path is not None and not _match_target(match, copy_path, data_dir):
                continue
            records.append({
                **match,
                "entry": handler,
                "group": group,
                "group_index": group_index,
                "handler_index": handler_index,
                "matcher": matcher,
            })
    return records


def _find_entries(config, agent, windows=None, copy_path=None, data_dir=None):
    if not isinstance(config, dict):
        return []
    hooks = config.get("hooks")
    if not isinstance(hooks, dict):
        return []
    return _scan_event(hooks.get(EVENT), agent, windows, copy_path, data_dir)


def _foreign_entries(config, agent, copy_path, data_dir, windows=None,
                     file_path=None, source="user"):
    result = []
    for record in _find_entries(config, agent, windows):
        if _match_target(record, copy_path, data_dir):
            continue
        result.append({
            "file": str(file_path) if file_path is not None else "",
            "source": source,
            "path": record["path"],
            "data_dir": record["data"],
        })
    return result


def _foreign_entries_from_bytes(before, agent, copy_path, data_dir, windows, path):
    if before is None:
        return []
    config, _style, ok, _reason = _format_config(before)
    if not ok:
        return []
    return _foreign_entries(config, agent, copy_path, data_dir, windows, path, "user")


def _install_config(config, agent, entry, copy_path, data_dir, windows=None) -> bool:
    hooks = config.get("hooks")
    event = hooks.get(EVENT) if isinstance(hooks, dict) else None
    records = _scan_event(event, agent, windows, copy_path, data_dir)
    if len(records) == 1 and records[0]["entry"] == entry:
        return False
    if hooks is None:
        hooks = {}
        config["hooks"] = hooks
    if event is None:
        event = []
        hooks[EVENT] = event
    if not records:
        event.append({"hooks": [entry]})
        return True
    new_event = []
    replaced = False
    for group in event:
        if isinstance(group, dict) and isinstance(group.get("hooks"), list):
            out = []
            changed = False
            for handler in group["hooks"]:
                if _entry_matches_target(handler, agent, copy_path, data_dir, windows):
                    changed = True
                    if not replaced:
                        out.append(entry)
                        replaced = True
                else:
                    out.append(handler)
            if changed:
                if out:
                    group["hooks"] = out
                    new_event.append(group)
                continue
        new_event.append(group)
    event[:] = new_event
    return True


def _remove_config(config, agent, copy_path, data_dir, windows=None) -> int:
    hooks = config.get("hooks")
    if not isinstance(hooks, dict):
        return 0
    event = hooks.get(EVENT)
    if not isinstance(event, list):
        return 0
    removed = 0
    new_event = []
    for group in event:
        if isinstance(group, dict) and isinstance(group.get("hooks"), list):
            out = []
            for handler in group["hooks"]:
                if _entry_matches_target(handler, agent, copy_path, data_dir, windows):
                    removed += 1
                else:
                    out.append(handler)
            if len(out) != len(group["hooks"]):
                if out:
                    group["hooks"] = out
                    new_event.append(group)
                continue
        new_event.append(group)
    if removed:
        event[:] = new_event
        if not event:
            hooks.pop(EVENT, None)
        if not hooks:
            config.pop("hooks", None)
    return removed


def _serialized_lines(value, style=None, prefix_depth=0):
    if style is None:
        indent, ascii_only, compact = 2, False, False
    else:
        indent, ascii_only, compact, _newline = style
    text = json.dumps(
        value, indent=indent, ensure_ascii=ascii_only,
        separators=(",", ":") if compact else None, allow_nan=False,
    )
    lines = text.splitlines()
    if prefix_depth and isinstance(indent, int):
        prefix = " " * (indent * prefix_depth)
        lines = [prefix + line if line else line for line in lines]
    elif prefix_depth and indent == "\t":
        prefix = "\t" * prefix_depth
        lines = [prefix + line if line else line for line in lines]
    return lines


def _manual_add_lines(entry) -> list[str]:
    return _serialized_lines({"hooks": {EVENT: [{"hooks": [entry]}]}})


def _manual_remove_lines(entry, style=None) -> list[str]:
    return _serialized_lines({"hooks": [entry]}, style, prefix_depth=3)


def _diff_for(before, after, entry, style):
    allowed = set(_DIFF_BASE)
    for line in _serialized_lines({"hooks": [entry]}, style):
        stripped = line.strip()
        if stripped:
            allowed.add(stripped.removesuffix(","))
    return native._review_lines(before, after, allowed)


def _file_sha256(path) -> str:
    digest = hashlib.sha256()
    total = 0
    try:
        with open(path, "rb") as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_PROGRAM_BYTES:
                    raise PickerError("Picker program is too large.")
                digest.update(chunk)
    except OSError as exc:
        raise PickerError("Picker program could not be read.") from exc
    return digest.hexdigest()


def _inspect_copy(copy_path: Path, source: dict) -> dict:
    if is_link(copy_path):
        raise PickerError("Program copy path is a symbolic link; refused.")
    if not copy_path.exists():
        return {
            "path": str(copy_path), "exists": False, "version": None,
            "sha256": None, "action": "create",
        }
    if not copy_path.is_file():
        raise PickerError("Program copy path is not a regular file.")
    version = _run_version(copy_path)
    try:
        digest = _file_sha256(copy_path)
    except PickerError:
        digest = "unreadable"
    action = "none" if digest == source["sha256"] and version == source["version"] else "replace"
    return {
        "path": str(copy_path), "exists": True, "version": version,
        "sha256": digest, "action": action,
    }


def _plan_token(inputs) -> str:
    payload = json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _storage_info(data_dir: Path, copy_path: Path) -> dict:
    return {
        "picker_dir": str(Path(data_dir) / "picker"),
        "program_copy": str(copy_path),
        "index_dir": str(Path(data_dir) / "picker" / "index"),
        "sessions_dir": str(Path(data_dir) / "picker" / "sessions"),
        "backups_dir": str(Path(data_dir) / "picker-backups"),
        "backup_retention": BACKUP_RETENTION,
        "backups_note": (
            "Backups under picker-backups keep the last 10 per agent and "
            "contain the old settings, which may include secrets."
        ),
        "session_retention_days": SESSION_RETENTION_DAYS,
        "prompt_text_stored": False,
        "sessions_note": (
            "Repeat records stay under picker/sessions for 30 days and hold "
            "only epoch and skill name, never prompt text."
        ),
    }


def _plan_inputs(agent, path, pre_hash, post_hash, mode, copy_path, data_dir,
                 source, entry, copy, windows):
    return {
        "schema": 1,
        "agent": agent,
        "path": str(path),
        "pre_hash": pre_hash,
        "post_hash": post_hash,
        "mode": mode,
        "copy_path": str(copy_path),
        "data_dir": str(data_dir),
        "source_sha256": source["sha256"],
        "source_version": source["version"],
        "copy_sha256": copy.get("sha256"),
        "entry": entry,
        "windows": windows,
    }


def _preview_base(agent, path, status, plan_id, entry, copy, source, data_dir,
                  preview_warnings, manual_reason=None):
    result = {
        "agent": agent,
        "path": str(path),
        "status": status,
        "plan": plan_id,
        "plan_id": plan_id,
        "entry": entry,
        "manual_remove_path": MANUAL_REMOVE_PATH,
        "manual_remove_lines": _manual_remove_lines(entry),
        "program": {
            "source": source["path"],
            "source_sha256": source["sha256"],
            "version": source["version"],
            "copy": copy["path"],
            "source_problem": source["problem"],
            "copy_action": copy["action"],
            "copy_version": copy.get("version"),
        },
        "storage": _storage_info(data_dir, Path(copy["path"])),
        "coverage_note": COVERAGE_NOTE,
        "not_covered": ["project skills", "plugin skills"],
        "warnings": preview_warnings,
        "foreign_entries": [],
    }
    if agent == "codex":
        result["trust_note"] = TRUST_NOTE
    if manual_reason:
        result["manual_reason"] = manual_reason
    return result


def _preview_warnings(agent, path, config, windows=None) -> list[str]:
    warnings = []
    if isinstance(config, dict):
        for row in _stopped_by_config(agent, path, config, windows):
            warnings.append(f"{row['setting']} is set in {row['file']}; the hook will not run.")
    warnings.extend(_policy_warnings(agent, windows))
    return warnings


def _manual_preview(agent, path, before, mode, copy_path, data_dir,
                    source, entry, copy, windows, reason, warnings,
                    index, index_action):
    pre_hash = native._digest(before)
    inputs = _plan_inputs(
        agent, path, pre_hash, None, mode, copy_path, data_dir,
        source, entry, copy, windows,
    )
    result = _preview_base(
        agent, path, "manual-patch", _plan_token(inputs), entry, copy,
        source, data_dir, warnings, manual_reason=reason,
    )
    result.update({
        "diff": "",
        "diff_suppressed": False,
        "diff_note": None,
        "changes": [{"operation": "add hook by hand", "event": EVENT, "agent": agent}],
        "manual_add_lines": _manual_add_lines(entry),
        "manual_remove_lines": _manual_remove_lines(entry),
        "index": index,
        "index_action": index_action,
    })
    return result


def _preview_status(before, after, copy_action, index_action):
    if index_action == "manual":
        return "manual-index"
    if before == after and copy_action == "none" and index_action != "build":
        return "no-op"
    return "will-change"


def _roundtrip_preview(agent, path, before, mode, config, style, copy_path,
                       data_dir, source, entry, copy, windows, warnings,
                       index, index_action):
    after_config = copy_module.deepcopy(config)
    _install_config(after_config, agent, entry, copy_path, data_dir, windows)
    after = before if after_config == config else native._encode(after_config, style)
    if len(after) > native.MAX_CONFIG_BYTES:
        raise PickerError("Result exceeds 1 MiB.")
    pre_hash = native._digest(before)
    post_hash = native._digest(after)
    diff, suppressed = ("", False) if before == after else _diff_for(before, after, entry, style)
    status = _preview_status(before, after, copy["action"], index_action)
    inputs = _plan_inputs(
        agent, path, pre_hash, post_hash, mode, copy_path, data_dir,
        source, entry, copy, windows,
    )
    changes = []
    if before != after:
        existing = _find_entries(config, agent, windows, copy_path, data_dir)
        operation = "add hook" if before is None or not existing else "update hook"
        changes.append({"operation": operation, "event": EVENT, "agent": agent})
    if copy["action"] != "none":
        changes.append({"operation": "copy program", "path": copy["path"]})
    if index_action == "build":
        changes.append({"operation": "rebuild index", "path": index["path"]})
    elif index_action == "manual":
        changes.append({"operation": "remove oversized index by hand", "path": index["path"]})
    result = _preview_base(
        agent, path, status, _plan_token(inputs), entry, copy, source,
        data_dir, warnings,
    )
    result["manual_remove_lines"] = _manual_remove_lines(entry, style)
    result["foreign_entries"] = _foreign_entries(
        config, agent, copy_path, data_dir, windows, path, "user"
    )
    result.update({
        "pre_hash": pre_hash,
        "post_hash": post_hash,
        "mode": mode,
        "diff": diff,
        "diff_suppressed": suppressed,
        "diff_note": ("Full diff suppressed because changed lines may contain unrelated settings."
                      if suppressed else None),
        "changes": changes,
        "manual_add_lines": _manual_add_lines(entry),
        "index": index,
        "index_action": index_action,
    })
    return result


def _preview_repair_only(result: dict) -> bool:
    return (
        result["status"] == "will-change"
        and result.get("index_action") == "build"
        and result.get("pre_hash") is not None
        and result.get("pre_hash") == result.get("post_hash")
        and result["program"]["copy_action"] == "none"
    )


def _preview_index_action(index: dict) -> str:
    if _index_oversized(index):
        return "manual"
    if index.get("needs_build"):
        return "build"
    return "none"


def preview_picker(agent, data_dir, *, windows=None) -> dict:
    _validate_agent(agent)
    data_dir = Path(data_dir)
    windows = _is_windows(windows)
    source = resolve_program(windows)
    if not source["present"]:
        raise PickerError(source["problem"] or PROGRAM_MISSING)
    path = settings_path(agent, windows)
    before, mode, _info = _read_settings(path)
    config, style, roundtrip, reason = _format_config(before)
    if roundtrip:
        shape = _validate_shape(config)
        if shape:
            roundtrip, reason, config, style = False, shape, None, None
    copy_path = _copy_path(data_dir, windows)
    entry = _hook_entry(agent, copy_path, data_dir, windows)
    copy = _inspect_copy(copy_path, source)
    index = _index_info(source["path"], agent, data_dir)
    index_action = _preview_index_action(index)
    warnings = _preview_warnings(agent, path, config if roundtrip else None, windows)
    if not roundtrip:
        result = _manual_preview(
            agent, path, before, mode, copy_path, data_dir,
            source, entry, copy, windows, reason, warnings, index, index_action,
        )
    else:
        result = _roundtrip_preview(
            agent, path, before, mode, config, style, copy_path,
            data_dir, source, entry, copy, windows, warnings, index, index_action,
        )
    repair_only = _preview_repair_only(result)
    if mode is not None and not mode & 0o222 and not repair_only:
        result["warnings"].append("Settings file is read-only; install will refuse.")
    result["policy"] = _claude_policy(windows) if agent == "claude-code" else None
    return result


def _manual_error(plan) -> str:
    reason = plan.get("manual_reason") or "Settings cannot be edited safely."
    lines = "\n".join(plan.get("manual_add_lines") or [])
    return f"{reason} Nothing changed. Add this entry to {MANUAL_REMOVE_PATH} by hand:\n{lines}"


def _manual_index_error(plan) -> str:
    index = plan.get("index") or {}
    advice = index.get("advice") or _manual_index_advice(index)
    return f"{advice} Nothing changed."


def _nearest_existing(path: Path, error: str) -> Path:
    current = Path(path)
    while not current.exists():
        if is_link(current):
            raise PickerError(error)
        parent = current.parent
        if parent == current:
            break
        current = parent
    if is_link(current) or not current.is_dir():
        raise PickerError(error)
    return current


def _check_writable_dir(directory: Path) -> None:
    if is_link(directory) or not directory.is_dir():
        raise PickerError(f"Picker data directory is not writable: {directory}")
    info = directory.stat()
    if not info.st_mode & 0o222 or not os.access(directory, os.W_OK | os.X_OK):
        raise PickerError(f"Picker data directory is not writable: {directory}")


def _check_data_writable(data_dir: Path) -> None:
    for candidate in (data_dir, data_dir / "picker", data_dir / "picker" / "bin"):
        if is_link(candidate):
            raise PickerError("Picker data path is unavailable or unsafe.")
        if candidate.exists():
            if not candidate.is_dir():
                raise PickerError(f"Picker data directory is not writable: {candidate}")
            _check_writable_dir(candidate)
    if not data_dir.exists():
        _check_writable_dir(
            _nearest_existing(data_dir, "Picker data path is unavailable or unsafe.")
        )


def _prepare_picker_dirs(data_dir: Path) -> None:
    try:
        mkdir_private(data_dir)
        picker_dir = data_dir / "picker"
        bin_dir = picker_dir / "bin"
        mkdir_private(picker_dir)
        mkdir_private(bin_dir)
        os.chmod(picker_dir, 0o700)
        os.chmod(bin_dir, 0o700)
    except (OSError, ValueError) as exc:
        raise PickerError(f"Picker data directory is not writable: {data_dir}") from exc
    for folder in (data_dir, data_dir / "picker", data_dir / "picker" / "bin"):
        if is_link(folder) or not folder.is_dir():
            raise PickerError("Picker data path is unavailable or unsafe.")
        _check_writable_dir(folder)


def _backup_dir(data_dir: Path) -> Path:
    folder = Path(data_dir) / "picker-backups"
    try:
        mkdir_private(folder)
    except (OSError, ValueError) as exc:
        raise PickerError("Picker backup directory could not be created.") from exc
    if is_link(folder) or not folder.is_dir():
        raise PickerError("Picker backup directory is unavailable or unsafe.")
    info = folder.stat()
    if os.name == "posix" and (
        info.st_mode & 0o077
        or (hasattr(os, "getuid") and info.st_uid != os.getuid())
    ):
        raise PickerError("Picker backup directory is not private.")
    return folder


def _write_new_file(path: Path, data: bytes, mode: int) -> None:
    flags = (
        os.O_WRONLY | os.O_CREAT | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    )
    try:
        fd = os.open(path, flags, mode)
    except OSError as exc:
        raise PickerError("Could not create a private file.") from exc
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, mode)
        else:
            os.chmod(path, mode)
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(data)
            stream.flush()
            os.fsync(fd)
    finally:
        os.close(fd)


def _write_receipt(backups: Path, backup_id: str, record: dict) -> None:
    payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")
    _write_new_file(backups / (backup_id + ".json"), payload, 0o600)


def _write_settings_path(path, after, mode, pre_hash, backups, backup_id, record,
                         expected_file=None):
    temporary = path.with_name(".skills-manager-" + secrets.token_hex(16))
    try:
        _write_new_file(temporary, after, mode if mode is not None else 0o600)
        _data, staged_info = read_regular_file_with_stat(
            temporary, native.MAX_CONFIG_BYTES, follow_symlinks=False
        )
        revision = file_revision(staged_info)
        if revision is None:
            raise PickerError("Could not identify the staged settings file.")
        record["post_file"] = revision
        _write_receipt(backups, backup_id, record)
        current, current_info = _read_snapshot_path(path)
        current_mode = None if current_info is None else stat.S_IMODE(current_info.st_mode)
        if native._digest(current) != pre_hash or current_mode != mode:
            raise PickerError("Settings changed since preview; nothing replaced.")
        if expected_file is not None and file_revision(current_info) != expected_file:
            raise PickerError("Settings file was replaced since preview; nothing replaced.")
        atomic_io._replace(temporary, path)
        fsync_directory(path.parent)
        return _read_snapshot_path(path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        except OSError:
            pass


def _discard_receipt(backups: Path, backup_id: str) -> None:
    try:
        (backups / (backup_id + ".json")).unlink()
    except OSError:
        pass


def _write_settings(path, agent, data_dir, before, after, mode, post_hash,
                    expected_file=None) -> str:
    backups = _backup_dir(data_dir)
    backup_id = secrets.token_hex(16)
    record = {
        "version": 1, "state": "recorded", "kind": "picker-hook", "agent": agent,
        "path": str(path), "mode": mode, "created_file": before is None,
        "created_at": time.time(),
        "pre_hash": native._digest(before), "post_hash": post_hash,
        "preimage": None if before is None else base64.b64encode(before).decode("ascii"),
    }
    try:
        if _guarded_paths():
            fd = _open_settings_dir(path)
            try:
                def record_staged(revision):
                    record["post_file"] = revision
                    _write_receipt(backups, backup_id, record)
                try:
                    native._replace(
                        fd, path.name, after, mode if mode is not None else 0o600,
                        record["pre_hash"], mode, record_staged=record_staged,
                        expected_file=expected_file,
                    )
                except (OSError, native.NativeProfileError) as exc:
                    raise PickerError(f"Apply failed: {exc}") from exc
                current, info = _read_snapshot_fd(fd, path.name)
            finally:
                os.close(fd)
        else:
            current, info = _write_settings_path(
                path, after, mode, record["pre_hash"], backups, backup_id, record,
                expected_file=expected_file,
            )
        if native._digest(current) != post_hash or file_revision(info) != record.get("post_file"):
            raise PickerError("Post-write verification failed.")
    except BaseException:
        _discard_receipt(backups, backup_id)
        raise
    _prune_backups(backups, agent, backup_id)
    return backup_id


def _receipt_recency(item) -> tuple:
    entry, record = item
    created = record.get("created_at")
    stamp = (
        created if type(created) in (int, float) and math.isfinite(created)
        else 0.0
    )
    try:
        mtime = entry.stat().st_mtime_ns
    except OSError:
        mtime = 0
    return (stamp, mtime, entry.name)


def _prune_backups(backups: Path, agent, protect=None) -> None:
    records = [
        (entry, record) for entry, record in _load_receipts(backups)
        if record.get("agent") == agent
        and record.get("kind") in ("picker-hook", "picker-hook-remove")
    ]
    protected = next(
        (item for item in records if protect and item[0].stem == protect), None
    )
    rest = [item for item in records if item is not protected]
    rest.sort(key=_receipt_recency, reverse=True)
    allowed = max(0, BACKUP_RETENTION - (1 if protected is not None else 0))
    for entry, _record in rest[allowed:]:
        try:
            entry.unlink()
        except OSError:
            pass


def _delete_settings(path, agent, data_dir, before, mode) -> str:
    backups = _backup_dir(data_dir)
    backup_id = secrets.token_hex(16)
    record = {
        "version": 1, "state": "recorded", "kind": "picker-hook-remove", "agent": agent,
        "path": str(path), "mode": mode, "created_at": time.time(),
        "pre_hash": native._digest(before), "post_hash": "missing",
        "preimage": base64.b64encode(before).decode("ascii"),
    }
    _write_receipt(backups, backup_id, record)
    deleted_revision = None
    try:
        if _guarded_paths():
            fd = _open_settings_dir(path)
            try:
                current, info = _read_snapshot_fd(fd, path.name)
                current_mode = None if info is None else stat.S_IMODE(info.st_mode)
                if native._digest(current) != record["pre_hash"] or current_mode != mode:
                    raise PickerError("Settings changed since preview; remove refused.")
                deleted_revision = file_revision(info)
                os.unlink(path.name, dir_fd=fd)
                os.fsync(fd)
            finally:
                os.close(fd)
        else:
            current, info = _read_snapshot_path(path)
            current_mode = None if info is None else stat.S_IMODE(info.st_mode)
            if native._digest(current) != record["pre_hash"] or current_mode != mode:
                raise PickerError("Settings changed since preview; remove refused.")
            deleted_revision = file_revision(info)
            os.unlink(path)
            fsync_directory(path.parent)
    except OSError as exc:
        _discard_receipt(backups, backup_id)
        raise PickerError(f"Remove failed. Check for backup {backup_id} before retrying.") from exc
    except BaseException:
        _discard_receipt(backups, backup_id)
        raise
    check, _, _ = _read_settings(path)
    if check is not None:
        raise PickerError(f"Post-remove verification failed; backup {backup_id} was retained.")
    if deleted_revision is not None:
        _consume_creation_receipts(data_dir, agent, path, deleted_revision, backup_id)
    _prune_backups(backups, agent, backup_id)
    return backup_id


def _copy_temp_path(copy_path: Path) -> Path:
    return copy_path.with_name(
        "." + copy_path.stem + "." + secrets.token_hex(8) + copy_path.suffix
    )


def _apply_program_copy(copy_path: Path, data: bytes, version: str, *, windows=None):
    copy_path = Path(copy_path)
    windows = _is_windows(windows)
    if is_link(copy_path):
        raise PickerError("Program copy path is a symbolic link; refused.")
    if copy_path.exists() and not copy_path.is_file():
        raise PickerError("Program copy path is not a regular file.")
    temporary = _copy_temp_path(copy_path)
    try:
        _write_new_file(temporary, data, 0o700)
        if _run_version(temporary) != version:
            raise PickerError("The copied picker program did not run correctly.")
        if windows:
            return _swap_program_copy_windows(temporary, copy_path, version)
        return _swap_program_copy_posix(temporary, copy_path, version)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


class _CopyChange:
    def __init__(self, copy_path: Path, previous: bytes | None, previous_mode: int | None,
                 aside: Path | None = None):
        self.copy_path = copy_path
        self.previous = previous
        self.previous_mode = previous_mode
        self.aside = aside
        self.committed = False

    def commit(self):
        self.committed = True
        if self.aside is not None:
            try:
                os.unlink(self.aside)
            except OSError:
                pass

    def rollback(self):
        if self.committed:
            return
        if self.aside is not None:
            try:
                if self.copy_path.exists() or is_link(self.copy_path):
                    os.unlink(self.copy_path)
                os.replace(self.aside, self.copy_path)
                return
            except OSError:
                pass
        try:
            if self.previous is not None:
                temp = _copy_temp_path(self.copy_path)
                try:
                    _write_new_file(temp, self.previous, self.previous_mode or 0o700)
                    os.replace(temp, self.copy_path)
                finally:
                    try:
                        os.unlink(temp)
                    except OSError:
                        pass
            elif self.copy_path.exists() or is_link(self.copy_path):
                os.unlink(self.copy_path)
        except OSError:
            pass


def _swap_program_copy_posix(temporary: Path, copy_path: Path, version: str):
    previous = None
    previous_mode = None
    if copy_path.exists():
        try:
            previous = read_regular_file(
                copy_path, MAX_PROGRAM_BYTES, follow_symlinks=False
            )
            previous_mode = stat.S_IMODE(copy_path.stat().st_mode)
        except FileTooLarge as exc:
            raise PickerError("Previous program copy is too large.") from exc
        except (NotRegularFile, SymlinkNotAllowed, OSError) as exc:
            raise PickerError("Previous program copy could not be read.") from exc
    try:
        os.replace(temporary, copy_path)
    except OSError as exc:
        raise PickerError("Could not replace the picker program copy.") from exc
    change = _CopyChange(copy_path, previous, previous_mode)
    if _run_version(copy_path) != version:
        change.rollback()
        raise PickerError("The installed picker program did not run correctly.")
    return change


def _swap_program_copy_windows(temporary: Path, copy_path: Path, version: str):
    aside = None
    if copy_path.exists():
        aside = copy_path.with_name(copy_path.name + ".old-" + secrets.token_hex(8))
        try:
            os.replace(copy_path, aside)
        except OSError as exc:
            raise PickerError(
                f"Could not replace the running picker program copy at {copy_path}; "
                "close any running picker processes and try again."
            ) from exc
    try:
        os.replace(temporary, copy_path)
    except OSError as exc:
        if aside is not None:
            try:
                os.replace(aside, copy_path)
            except OSError:
                pass
        raise PickerError(
            f"Could not replace the running picker program copy at {copy_path}; "
            "close any running picker processes and try again."
        ) from exc
    change = _CopyChange(copy_path, None, None, aside=aside)
    if _run_version(copy_path) != version:
        change.rollback()
        raise PickerError(
            f"Could not replace the running picker program copy at {copy_path}; "
            "the copied program did not run correctly."
        )
    return change


def _noop_install(agent, plan, plan_id) -> dict:
    return {
        "status": "no-op", "agent": agent, "path": plan["path"],
        "plan": plan_id, "plan_id": plan_id, "backup_id": None,
        "settings_changed": False, "program_changed": False,
        "program_copy": plan["program"]["copy"],
        "program_version": plan["program"]["version"],
        "build": None, "index_rebuilt": False,
        "settings_file_removed": False,
    }


def _checked_install_plan(agent, data_dir, plan_id, windows):
    plan = preview_picker(agent, data_dir, windows=windows)
    if plan["status"] == "manual-patch":
        raise PickerError(_manual_error(plan))
    if not secrets.compare_digest(plan["plan_id"], plan_id):
        raise PickerError("Picker settings plan is stale.")
    if plan["status"] == "manual-index":
        raise PickerError(_manual_index_error(plan))
    if plan["status"] != "no-op" and plan["mode"] is not None and not plan["mode"] & 0o222:
        repair_only = (
            plan.get("index_action") == "build"
            and plan.get("pre_hash") == plan.get("post_hash")
            and plan["program"]["copy_action"] == "none"
        )
        if not repair_only:
            raise PickerError("Settings file is read-only; nothing changed.")
    return plan


def _recompute_install_after(agent, plan, windows, data_dir):
    path = Path(plan["path"])
    before, mode, info = _read_settings(path)
    if native._digest(before) != plan["pre_hash"] or mode != plan["mode"]:
        raise PickerError("Settings changed since preview.")
    config, style, ok, reason = _format_config(before)
    if not ok:
        raise PickerError(reason)
    shape = _validate_shape(config)
    if shape:
        raise PickerError(shape)
    after_config = copy_module.deepcopy(config)
    _install_config(
        after_config, agent, plan["entry"], Path(plan["program"]["copy"]),
        Path(data_dir), windows,
    )
    after = before if after_config == config else native._encode(after_config, style)
    if len(after) > native.MAX_CONFIG_BYTES:
        raise PickerError("Result exceeds 1 MiB.")
    if native._digest(after) != plan["post_hash"]:
        raise PickerError("Picker settings plan is stale.")
    return path, before, mode, after, file_revision(info)


def _copy_for_plan(plan, source, data_dir, windows):
    if plan["program"]["copy_action"] == "none":
        return None
    _prepare_picker_dirs(data_dir)
    source_bytes = _program_bytes(source["path"])
    if hashlib.sha256(source_bytes).hexdigest() != plan["program"]["source_sha256"]:
        raise PickerError("Picker program changed since preview.")
    return _apply_program_copy(
        Path(plan["program"]["copy"]), source_bytes, source["version"], windows=windows
    )


def _ensure_settings_parent(path: Path) -> None:
    parent = Path(path).parent
    if parent.exists():
        if is_link(parent) or not parent.is_dir():
            raise PickerError("Settings directory is unavailable or unsafe.")
        return
    _nearest_existing(parent, "Settings directory is unavailable or unsafe.")
    try:
        mkdir_private(parent)
    except (OSError, ValueError) as exc:
        raise PickerError("Settings directory could not be created.") from exc
    if is_link(parent) or not parent.is_dir():
        raise PickerError("Settings directory is unavailable or unsafe.")
    if os.name == "posix":
        try:
            os.chmod(parent, 0o700)
        except OSError as exc:
            raise PickerError("Settings directory could not be made private.") from exc


MAX_INDEX_SNAPSHOT_BYTES = 128 * 1024 * 1024


def _install_state_snapshot(data_dir: Path, agent) -> dict:
    dirs = {}
    for path in (
        data_dir, data_dir / "picker", data_dir / "picker" / "bin",
        data_dir / "picker" / "index", data_dir / "picker" / "sessions",
        data_dir / "picker-backups",
    ):
        dirs[str(path)] = path.exists() or is_link(path)
    index_path = data_dir / "picker" / "index" / f"{agent}.bin"
    index_present = False
    index_bytes = None
    index_mode = None
    index_mtime_ns = None
    index_atime_ns = None
    if index_path.exists() or is_link(index_path):
        if is_link(index_path) or not index_path.is_file():
            raise PickerError("Picker index path is unavailable or unsafe.")
        try:
            index_bytes, info = read_regular_file_with_stat(
                index_path, MAX_INDEX_SNAPSHOT_BYTES, follow_symlinks=False
            )
        except (FileTooLarge, NotRegularFile, SymlinkNotAllowed, OSError) as exc:
            raise PickerError("Could not snapshot the picker index.") from exc
        index_present = True
        index_mode = stat.S_IMODE(info.st_mode)
        index_mtime_ns = info.st_mtime_ns
        index_atime_ns = info.st_atime_ns
    return {
        "dirs": dirs, "index_present": index_present,
        "index_bytes": index_bytes, "index_mode": index_mode,
        "index_mtime_ns": index_mtime_ns, "index_atime_ns": index_atime_ns,
    }


def _index_matches_snapshot(index_path: Path, state: dict) -> bool:
    if not state["index_present"]:
        return not (index_path.exists() or is_link(index_path))
    try:
        current_stat = os.lstat(index_path)
    except OSError:
        return False
    if stat.S_ISLNK(current_stat.st_mode) or not stat.S_ISREG(current_stat.st_mode):
        return False
    if (
        stat.S_IMODE(current_stat.st_mode) != state["index_mode"]
        or current_stat.st_size != len(state["index_bytes"])
        or current_stat.st_mtime_ns != state["index_mtime_ns"]
    ):
        return False
    try:
        current, info = read_regular_file_with_stat(
            index_path, MAX_INDEX_SNAPSHOT_BYTES, follow_symlinks=False
        )
    except (FileTooLarge, NotRegularFile, SymlinkNotAllowed, OSError):
        return False
    return (
        current == state["index_bytes"]
        and stat.S_IMODE(info.st_mode) == state["index_mode"]
        and info.st_mtime_ns == state["index_mtime_ns"]
    )


def _replace_index_from_snapshot(index_path: Path, state: dict) -> None:
    temporary = index_path.with_name(".picker-restore-" + secrets.token_hex(8))
    try:
        _write_new_file(temporary, state["index_bytes"], state["index_mode"] or 0o600)
        os.utime(
            temporary,
            ns=(state["index_atime_ns"], state["index_mtime_ns"]),
        )
        atomic_io._replace(temporary, index_path)
        fsync_directory(index_path.parent)
    except (OSError, PickerError):
        pass
    finally:
        try:
            os.unlink(temporary)
        except OSError:
            pass


def _restore_install_state(data_dir: Path, agent, state: dict) -> None:
    index_path = data_dir / "picker" / "index" / f"{agent}.bin"
    if state["index_present"]:
        if not _index_matches_snapshot(index_path, state):
            _replace_index_from_snapshot(index_path, state)
    else:
        try:
            if index_path.is_file() and not is_link(index_path):
                index_path.unlink()
        except OSError:
            pass
    for path_str in sorted(state["dirs"], key=lambda text: len(Path(text).parts), reverse=True):
        if state["dirs"][path_str]:
            continue
        try:
            Path(path_str).rmdir()
        except OSError:
            pass


_BUILD_KEYS = frozenset({"builtSkills", "totalSkills", "complete"})


def _valid_build_result(value) -> bool:
    if not isinstance(value, dict) or not _BUILD_KEYS <= set(value):
        return False
    if type(value["builtSkills"]) is not int or value["builtSkills"] < 0:
        return False
    if type(value["totalSkills"]) is not int or value["totalSkills"] < 0:
        return False
    return type(value["complete"]) is bool


def _build_index(copy_path: Path, agent, data_dir: Path) -> dict:
    try:
        result = subprocess.run(  # nosec B603 - Sneck's own picker copy, fixed argv, no shell.
            [os.fspath(copy_path), "build", "--agent", agent, "--data", str(data_dir)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=BUILD_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise PickerError(
            f"Picker index build timed out after {BUILD_TIMEOUT:g} seconds."
        ) from None
    except (OSError, ValueError) as exc:
        raise PickerError("Picker index build could not be run.") from exc
    if result.returncode != 0:
        lines = result.stderr.decode("utf-8", "replace").strip().splitlines()
        detail = sanitize_text(lines[-1]) if lines else "unknown error"
        raise PickerError(f"Picker index build failed: {detail}")
    try:
        value = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        raise PickerError("Picker index build returned invalid output.") from None
    if not _valid_build_result(value):
        raise PickerError("Picker index build returned invalid output.")
    if not value["complete"]:
        raise PickerError(
            f"Picker index build is incomplete "
            f"({value['builtSkills']} of {value['totalSkills']} skills built)."
        )
    return {
        "builtSkills": value["builtSkills"],
        "totalSkills": value["totalSkills"],
        "complete": value["complete"],
    }


def _finalize_install(agent, plan, plan_id, source, data_dir, path, before,
                      mode, after, copy_handle, state, expected_file, windows):
    backup_id = None
    settings_changed = before != after
    build_result = None
    rebuild_index = plan.get("index_action") == "build"
    try:
        if copy_handle is not None or settings_changed or rebuild_index:
            build_result = _build_index(Path(plan["program"]["copy"]), agent, data_dir)
        if settings_changed:
            _ensure_settings_parent(path)
            backup_id = _write_settings(
                path, agent, data_dir, before, after, mode, plan["post_hash"],
                expected_file=expected_file,
            )
        if copy_handle is not None:
            copy_handle.commit()
    except BaseException as exc:
        if copy_handle is not None:
            copy_handle.rollback()
        _restore_install_state(data_dir, agent, state)
        if isinstance(exc, PickerError):
            raise
        if isinstance(exc, native.NativeProfileError):
            raise PickerError(str(exc)) from exc
        if isinstance(exc, OSError):
            raise PickerError("Settings write failed; the previous state was restored.") from exc
        raise
    return {
        "status": "applied", "agent": agent, "path": str(path),
        "plan": plan_id, "plan_id": plan_id, "backup_id": backup_id,
        "settings_changed": settings_changed,
        "program_changed": copy_handle is not None,
        "program_copy": plan["program"]["copy"],
        "program_version": source["version"],
        "build": build_result,
        "index_rebuilt": build_result is not None,
        "foreign_entries": _foreign_entries_from_bytes(
            before, agent, Path(plan["program"]["copy"]), data_dir, windows, path
        ),
        "settings_file_removed": False,
    }


def install_picker(agent, plan_id, data_dir, *, windows=None) -> dict:
    _validate_agent(agent)
    data_dir = Path(data_dir)
    windows = _is_windows(windows)
    if agent == "claude-code" and _claude_policy(windows)["hook_blocked"]:
        raise PickerError(
            "Claude Code managed settings strictPluginOnlyCustomization blocks "
            "hooks; the picker hook would not run under this policy."
        )
    source = resolve_program(windows)
    if not source["present"]:
        raise PickerError(source["problem"] or PROGRAM_MISSING)
    if not isinstance(plan_id, str) or not plan_id:
        raise PickerError("A picker plan token is required.")
    _check_data_writable(data_dir)
    plan = _checked_install_plan(agent, data_dir, plan_id, windows)
    if plan["status"] == "no-op":
        return _noop_install(agent, plan, plan_id)
    register_lock_root(data_dir)
    with mutation_lock(data_dir / "picker"):
        plan = _checked_install_plan(agent, data_dir, plan_id, windows)
        if plan["status"] == "no-op":
            return _noop_install(agent, plan, plan_id)
        path, before, mode, after, expected_file = _recompute_install_after(
            agent, plan, windows, data_dir
        )
        state = _install_state_snapshot(data_dir, agent)
        copy_handle = None
        try:
            copy_handle = _copy_for_plan(plan, source, data_dir, windows)
            return _finalize_install(
                agent, plan, plan_id, source, data_dir, path, before, mode, after,
                copy_handle, state, expected_file, windows,
            )
        except BaseException:
            if copy_handle is None:
                _restore_install_state(data_dir, agent, state)
            raise


def _same_path_key(value) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(os.fspath(value))))


def _string_references_path(value: str, target_key: str) -> bool:
    try:
        if _same_path_key(value) == target_key:
            return True
    except (OSError, ValueError):
        pass
    for word in _shell_words(value):
        if not word:
            continue
        try:
            if _same_path_key(word) == target_key:
                return True
        except (OSError, ValueError):
            continue
    normalized = os.path.normcase(value.replace("/", os.sep))
    return target_key in normalized


def _value_references_path(value, target_key: str) -> bool:
    stack = [value]
    seen = 0
    try:
        while stack:
            current = stack.pop()
            seen += 1
            if seen > 1_000_000:
                return True
            if isinstance(current, str):
                if _string_references_path(current, target_key):
                    return True
            elif isinstance(current, dict):
                stack.extend(current.values())
            elif isinstance(current, (list, tuple)):
                stack.extend(current)
    except Exception:
        return True
    return False


def _settings_reference_copy(agent, windows, target_key: str) -> bool:
    for _label, path in _settings_sources(agent, windows):
        data, error = _read_optional(path)
        if error:
            return True
        if data is None:
            continue
        config, reason = _parse_safe(data)
        if reason:
            return True
        if _value_references_path(config, target_key):
            return True
    return False


def _codex_config_references_copy(windows, target_key: str) -> bool:
    warnings: list[str] = []
    entries = _codex_toml_entries(windows, warnings)
    if warnings:
        return True
    if any(_value_references_path(entry.get("entry"), target_key) for entry in entries):
        return True
    parsed, error = _read_toml(_config_dir("codex") / "config.toml")
    if error:
        return True
    return isinstance(parsed, dict) and _value_references_path(parsed, target_key)


def _copy_in_use(copy_path: Path, windows) -> bool:
    target_key = _same_path_key(copy_path)
    for agent in AGENTS:
        if _settings_reference_copy(agent, windows, target_key):
            return True
    return _codex_config_references_copy(windows, target_key)


def _remove_result(agent, path, backup_id, removed, file_removed, copy_removed,
                   copy_kept, copy_path, picker_dir, foreign_entries=None):
    changed = bool(removed or copy_removed)
    return {
        "status": "removed" if changed else "no-op",
        "agent": agent,
        "path": str(path),
        "backup_id": backup_id,
        "settings_file_removed": file_removed,
        "program_removed": copy_removed,
        "program_kept": copy_kept,
        "program_copy": str(copy_path),
        "picker_dir": str(picker_dir),
        "foreign_entries": list(foreign_entries or []),
        "data_note": (
            f"Picker index and sessions remain at {picker_dir}; "
            "delete that folder yourself to remove them."
        ),
    }


def _remove_config_or_raise(agent, data_dir, windows, before):
    if before is None:
        return None, None, 0
    config, style, roundtrip, reason = _format_config(before)
    if roundtrip:
        shape = _validate_shape(config)
        if shape:
            roundtrip, reason, config, style = False, shape, None, None
    if not roundtrip:
        entry = _hook_entry(agent, _copy_path(data_dir, windows), data_dir, windows)
        lines = "\n".join(_manual_remove_lines(entry))
        raise PickerError(
            f"{reason} Nothing changed. Remove this entry from {MANUAL_REMOVE_PATH} "
            f"by hand:\n{lines}"
        )
    new_config = copy_module.deepcopy(config)
    removed = _remove_config(
        new_config, agent, _copy_path(data_dir, windows), data_dir, windows
    )
    return new_config, style, removed


def _remove_copy_if_unused(copy_path: Path, windows):
    if not (copy_path.exists() or is_link(copy_path)):
        return False, False
    if is_link(copy_path):
        raise PickerError("Program copy path is a symbolic link; refused.")
    if _copy_in_use(copy_path, windows):
        return False, True
    try:
        copy_path.unlink()
    except OSError as exc:
        raise PickerError(
            f"Settings entry was removed, but the program copy could not be "
            f"removed: {copy_path}"
        ) from exc
    try:
        copy_path.parent.rmdir()
    except OSError:
        pass
    return True, False


def _read_receipt(entry):
    if entry.suffix != ".json" or is_link(entry):
        return None
    try:
        raw = read_regular_file(
            entry, native.MAX_CONFIG_BYTES * 2, follow_symlinks=False
        )
        record = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError):
        return None
    return record if isinstance(record, dict) else None


def _load_receipts(folder: Path):
    result: list[tuple[Path, dict]] = []
    if is_link(folder) or not folder.is_dir():
        return result
    try:
        entries = list(folder.iterdir())
    except OSError:
        return result
    for count, entry in enumerate(entries):
        if count >= 4096:
            break
        record = _read_receipt(entry)
        if record is not None:
            result.append((entry, record))
    return result


def _receipt_records_created_file(record, agent, target, current_revision) -> bool:
    if record.get("consumed") is True:
        return False
    if record.get("kind") != "picker-hook" or record.get("agent") != agent:
        return False
    if not isinstance(record.get("path"), str) or _same_path_key(record["path"]) != target:
        return False
    if record.get("created_file") is not True:
        return False
    return record.get("post_file") == current_revision


def _settings_file_created_by_sneck(data_dir, agent, path) -> bool:
    try:
        info = os.lstat(path)
    except OSError:
        return False
    if is_link(path) or not stat.S_ISREG(info.st_mode):
        return False
    current_revision = file_revision(info)
    if current_revision is None:
        return False
    target = _same_path_key(path)
    folder = Path(data_dir) / "picker-backups"
    for _entry, record in _load_receipts(folder):
        if _receipt_records_created_file(record, agent, target, current_revision):
            return True
    return False


def _update_receipt(entry: Path, record: dict) -> None:
    temporary = entry.with_name("." + entry.name + "." + secrets.token_hex(8))
    payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")
    try:
        _write_new_file(temporary, payload, 0o600)
        atomic_io._replace(temporary, entry)
        fsync_directory(entry.parent)
    finally:
        try:
            os.unlink(temporary)
        except OSError:
            pass


def _consume_creation_receipts(data_dir, agent, path, deleted_revision, removal_id) -> None:
    target = _same_path_key(path)
    folder = Path(data_dir) / "picker-backups"
    for entry, record in _load_receipts(folder):
        if not _receipt_records_created_file(record, agent, target, deleted_revision):
            continue
        updated = dict(record)
        updated["consumed"] = True
        updated["consumed_by"] = removal_id
        try:
            _update_receipt(entry, updated)
        except (OSError, PickerError):
            try:
                entry.unlink()
            except OSError:
                pass


def _remove_settings_locked(agent, data_dir, windows, path, before, mode):
    new_config, style, removed = _remove_config_or_raise(
        agent, data_dir, windows, before
    )
    if not removed:
        return 0, None, False
    if mode is not None and (not mode & 0o222 or not os.access(path, os.W_OK)):
        raise PickerError("Settings file is read-only; nothing changed.")
    if new_config == {} and _settings_file_created_by_sneck(data_dir, agent, path):
        backup_id = _delete_settings(path, agent, data_dir, before, mode)
        return removed, backup_id, True
    after = native._encode(new_config, style)
    if len(after) > native.MAX_CONFIG_BYTES:
        raise PickerError("Result exceeds 1 MiB.")
    backup_id = _write_settings(
        path, agent, data_dir, before, after, mode, native._digest(after)
    )
    return removed, backup_id, False


def remove_picker(agent, data_dir, *, windows=None) -> dict:
    _validate_agent(agent)
    data_dir = Path(data_dir)
    windows = _is_windows(windows)
    path = settings_path(agent, windows)
    copy_path = _copy_path(data_dir, windows)
    picker_dir = data_dir / "picker"
    before, mode, _info = _read_settings(path)
    _new_config, _style, would_remove = _remove_config_or_raise(
        agent, data_dir, windows, before
    )
    foreign = _foreign_entries_from_bytes(
        before, agent, copy_path, data_dir, windows, path
    )
    copy_exists = copy_path.exists() or is_link(copy_path)
    if not would_remove and not copy_exists:
        return _remove_result(
            agent, path, None, 0, False, False, False, copy_path, picker_dir,
            foreign_entries=foreign,
        )
    register_lock_root(data_dir)
    with mutation_lock(data_dir / "picker"):
        before, mode, _info = _read_settings(path)
        foreign = _foreign_entries_from_bytes(
            before, agent, copy_path, data_dir, windows, path
        )
        removed, backup_id, file_removed = _remove_settings_locked(
            agent, data_dir, windows, path, before, mode
        )
        copy_removed, copy_kept = _remove_copy_if_unused(copy_path, windows)
        return _remove_result(
            agent, path, backup_id, removed, file_removed, copy_removed,
            copy_kept, copy_path, picker_dir, foreign_entries=foreign,
        )


def _read_toml(path: Path):
    try:
        raw = read_regular_file(path, native.MAX_CONFIG_BYTES, follow_symlinks=False)
    except FileNotFoundError:
        return None, None
    except (FileTooLarge, NotRegularFile, SymlinkNotAllowed, OSError):
        return None, f"could not read {path}"
    try:
        return tomllib.loads(raw.decode("utf-8")), None
    except (UnicodeError, ValueError, RecursionError):
        return None, f"could not parse {path}"


# Claude Code managed settings docs (https://code.claude.com/docs/en/managed-settings,
# checked 2026-12-18): "File-based: managed-settings.json, an optional
# managed-settings.d/ directory, and managed-mcp.json in the system directory:
# /Library/Application Support/ClaudeCode/ on macOS, /etc/claude-code/ on Linux
# and WSL, and C:\Program Files\ClaudeCode\ on Windows. Claude Code doesn't read
# the legacy Windows path C:\ProgramData\ClaudeCode\managed-settings.json."
# "Claude Code merges managed-settings.json first, then every *.json file in the
# directory in alphabetical order." Hidden files and non-.json files are ignored.
def _claude_managed_dir(windows=None) -> Path:
    if _is_windows(windows):
        base = os.environ.get("ProgramFiles") or r"C:\Program Files"
        return Path(base) / "ClaudeCode"
    if sys.platform == "darwin":
        return Path("/Library/Application Support/ClaudeCode")
    return Path("/etc/claude-code")


def _claude_managed_paths(windows=None):
    folder = _claude_managed_dir(windows)
    paths = [folder / "managed-settings.json"]
    dropin = folder / "managed-settings.d"
    try:
        entries = sorted(dropin.iterdir(), key=lambda item: item.name)
    except OSError:
        entries = []
    for entry in entries:
        if entry.name.startswith(".") or not entry.name.endswith(".json"):
            continue
        if entry.is_file():
            paths.append(entry)
    return paths


def _merge_managed_value(existing, incoming):
    if isinstance(existing, dict) and isinstance(incoming, dict):
        merged = dict(existing)
        for key, value in incoming.items():
            if key in merged:
                merged[key] = _merge_managed_value(merged[key], value)
            else:
                merged[key] = value
        return merged
    if isinstance(existing, list) and isinstance(incoming, list):
        merged = list(existing)
        seen = {json.dumps(item, sort_keys=True, default=str) for item in merged}
        for item in incoming:
            marker = json.dumps(item, sort_keys=True, default=str)
            if marker not in seen:
                seen.add(marker)
                merged.append(item)
        return merged
    return incoming


def _merge_managed_values(target: dict, source: dict) -> None:
    for key, value in source.items():
        if key in target:
            target[key] = _merge_managed_value(target[key], value)
        else:
            target[key] = value


def _read_claude_managed_settings(windows=None) -> dict:
    merged: dict = {}
    for path in _claude_managed_paths(windows):
        try:
            raw = read_regular_file(path, native.MAX_CONFIG_BYTES)
        except (FileNotFoundError, FileTooLarge, NotRegularFile, SymlinkNotAllowed, OSError):
            continue
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            continue
        if not isinstance(value, dict):
            continue
        _merge_managed_values(merged, value)
    return merged


# Claude Code settings reference
# (https://code.claude.com/docs/en/settings-reference#strictpluginonlycustomization,
# checked 2026-12-18): "strictPluginOnlyCustomization Block skills, agents, hooks,
# and MCP servers from user and project sources ... Type: true to lock all of
# them, or an array naming the ones to lock, from \"skills\", \"agents\",
# \"hooks\", and \"mcp\"." The managed settings table says: "Treated as true,
# locking all four surfaces, when the value is neither a boolean nor an array.
# An array entry that this version doesn't recognize as a surface locks
# nothing." The hooks sub-key "Stops running: Hooks from user, project, and
# local settings.json"; the skills sub-key stops loading skills from
# ~/.claude/skills/ and .claude/skills/.
_POLICY_SURFACES = ("skills", "agents", "hooks", "mcp")


def _locked_customization(managed: dict) -> set[str]:
    value = managed.get("strictPluginOnlyCustomization")
    if value is None or value is False:
        return set()
    if value is True:
        return set(_POLICY_SURFACES)
    if isinstance(value, list):
        locked = set()
        for entry in value:
            if isinstance(entry, str) and entry in _POLICY_SURFACES:
                locked.add(entry)
        return locked
    return set(_POLICY_SURFACES)


def _claude_policy(windows=None) -> dict:
    locked = _locked_customization(_read_claude_managed_settings(windows))
    return {
        "locked": sorted(locked),
        "hook_blocked": "hooks" in locked,
        "skills_blocked": "skills" in locked,
        "file": (
            str(_claude_managed_dir(windows) / "managed-settings.json")
            if locked else None
        ),
    }


def _policy_warnings(agent, windows=None) -> list[str]:
    if agent != "claude-code":
        return []
    policy = _claude_policy(windows)
    warnings = []
    if policy["hook_blocked"]:
        warnings.append(
            "Claude Code managed settings strictPluginOnlyCustomization blocks "
            "hooks; the picker hook would not run under this policy."
        )
    if policy["skills_blocked"]:
        warnings.append(
            "Claude Code managed settings strictPluginOnlyCustomization blocks "
            "skills; personal skills are not loaded and the picker has nothing "
            "to suggest under this policy."
        )
    return warnings


def _codex_system_hooks_path() -> Path:
    if os.name == "nt":
        base = os.environ.get("ProgramData") or r"C:\ProgramData"
        return Path(base) / "OpenAI" / "Codex" / "hooks.json"
    return Path("/etc/codex/hooks.json")


def _codex_requirements_paths() -> list[Path]:
    if os.name == "nt":
        base = os.environ.get("ProgramData") or r"C:\ProgramData"
        return [Path(base) / "OpenAI" / "Codex" / "requirements.toml"]
    return [Path("/etc/codex/requirements.toml")]


def _stop_rows_from_config(file_path: Path, config: dict) -> list[dict]:
    rows = []
    for key in ("disableAllHooks", "allowManagedHooksOnly"):
        if config.get(key) is True:
            rows.append({"setting": key, "file": str(file_path), "value": True})
    return rows


def _stopped_by_config(agent, path: Path, config: dict, windows=None) -> list[dict]:
    rows = []
    if agent == "claude-code":
        if isinstance(config, dict):
            rows.extend(_stop_rows_from_config(path, config))
        managed = _read_claude_managed_settings(windows)
        if managed:
            label = _claude_managed_dir(windows) / "managed-settings.json"
            rows.extend(_stop_rows_from_config(label, managed))
        return rows
    config_path = _config_dir("codex") / "config.toml"
    parsed, _error = _read_toml(config_path)
    if isinstance(parsed, dict):
        features = parsed.get("features")
        if isinstance(features, dict) and features.get("hooks") is False:
            rows.append({"setting": "features.hooks", "file": str(config_path), "value": False})
    for requirement_path in _codex_requirements_paths():
        requirements, _error = _read_toml(requirement_path)
        if isinstance(requirements, dict) and requirements.get("allow_managed_hooks_only") is True:
            rows.append({
                "setting": "allow_managed_hooks_only",
                "file": str(requirement_path), "value": True,
            })
    return rows


def _stopped_by(agent, path: Path, config, windows=None) -> list[dict]:
    return _stopped_by_config(
        agent, path, config if isinstance(config, dict) else {}, windows
    )


def _built_age(value):
    if type(value) in (int, float):
        if not math.isfinite(value):
            return None
        try:
            return max(0, int(time.time() - value))
        except (OverflowError, ValueError):
            return None
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (ValueError, OverflowError):
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        try:
            return max(0, int(time.time() - moment.timestamp()))
        except (OSError, OverflowError, ValueError):
            return None
    return None


_INDEX_KEYS = frozenset({
    "exists", "formatVersion", "skills", "builtSkills", "totalSkills",
    "builtAt", "fresh",
})
INDEX_RECOVERY_ADVICE = (
    "Run sneck picker preview then sneck picker install to rebuild the index."
)


def _index_file_size(path: Path):
    try:
        info = os.lstat(path)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    return info.st_size


def _index_oversized(info: dict) -> bool:
    size = info.get("size_bytes")
    return type(size) is int and size > MAX_INDEX_SNAPSHOT_BYTES


def _manual_index_advice(info: dict) -> str:
    limit_mib = MAX_INDEX_SNAPSHOT_BYTES // (1024 * 1024)
    path = sanitize_text(str(info.get("path") or "the picker index file"))
    return (
        f"Automatic repair cannot snapshot an index over {limit_mib} MiB. "
        f"Remove the derived index file at {path} by hand, then run sneck picker "
        "preview then sneck picker install."
    )


def _valid_index_optional(value) -> bool:
    problem = value.get("problem")
    limit = value.get("skillLimit")
    if problem is not None and not isinstance(problem, str):
        return False
    return limit is None or (type(limit) is int and limit >= 0)


def _valid_index_info(value) -> bool:
    if not isinstance(value, dict) or not _INDEX_KEYS <= set(value):
        return False
    if type(value["exists"]) is not bool:
        return False
    for key in ("formatVersion", "skills", "builtSkills", "totalSkills"):
        if value[key] is not None and type(value[key]) is not int:
            return False
    if value["fresh"] is not None and type(value["fresh"]) is not bool:
        return False
    built = value["builtAt"]
    return _valid_index_optional(value) and (
        built is None
        or (not isinstance(built, bool) and isinstance(built, (int, float, str)))
    )


def _index_problem_health(info: dict, problem: str) -> dict:
    if problem == "building":
        built, total = info.get("builtSkills"), info.get("totalSkills")
        if type(built) is int and type(total) is int:
            summary = (
                f"Index is still being built ({built} of {total} "
                "skills built; incomplete)."
            )
        else:
            summary = "Index is incomplete (still being built, unreadable or missing)."
        return {
            "state": "building",
            "needs_build": True,
            "summary": summary,
            "advice": (
                "Wait for the build to finish, or run sneck picker preview "
                "then sneck picker install to rebuild the index."
            ),
        }
    if problem == "too_many_skills":
        limit = info.get("skillLimit")
        cap = limit if type(limit) is int else SKILL_LIMIT
        return {
            "state": "too_many_skills",
            "needs_build": True,
            "summary": (
                f"Index has too many skills (limit {cap}); "
                "the hook stays silent over the cap."
            ),
            "advice": (
                "To fix: reduce candidate skills and retry, then run sneck "
                "picker preview then sneck picker install to rebuild the index."
            ),
        }
    if problem == "index_too_large":
        return {
            "state": "index_too_large",
            "needs_build": True,
            "summary": "Index is too large; the hook stays silent over the cap.",
            "advice": (
                "To fix: reduce candidate skills and retry, then run sneck "
                "picker preview then sneck picker install to rebuild the index."
            ),
        }
    return {
        "state": "problem",
        "needs_build": True,
        "summary": f"Index reported a problem: {problem}.",
        "advice": INDEX_RECOVERY_ADVICE,
    }


def _ready_index_health() -> dict:
    return {
        "state": "ready",
        "needs_build": False,
        "summary": None,
        "advice": None,
    }


def _readable_index_health(info: dict) -> dict:
    problem = info.get("problem")
    if isinstance(problem, str) and problem:
        return _index_problem_health(info, problem)
    if not info.get("exists"):
        return {
            "state": "missing",
            "needs_build": True,
            "summary": "Index not built yet.",
            "advice": INDEX_RECOVERY_ADVICE,
        }
    if not _index_metadata_complete(info):
        return {
            "state": "corrupt",
            "needs_build": True,
            "summary": "Index is unreadable or incomplete.",
            "advice": INDEX_RECOVERY_ADVICE,
        }
    if info["builtSkills"] < info["totalSkills"]:
        return {
            "state": "partial",
            "needs_build": True,
            "summary": (
                f"Index is incomplete ({info['builtSkills']} of "
                f"{info['totalSkills']} skills built)."
            ),
            "advice": INDEX_RECOVERY_ADVICE,
        }
    if info.get("fresh") is not True:
        return {
            "state": "stale",
            "needs_build": True,
            "summary": "Index is stale.",
            "advice": INDEX_RECOVERY_ADVICE,
        }
    return _ready_index_health()


def _oversized_index_health(info: dict, health: dict) -> dict:
    limit_mib = MAX_INDEX_SNAPSHOT_BYTES // (1024 * 1024)
    advice = _manual_index_advice(info)
    if health["state"] == "too_many_skills":
        advice = "Reduce candidate skills and retry. " + advice
    if health["state"] in ("index_too_large", "ready"):
        return {
            "state": "index_too_large",
            "needs_build": True,
            "summary": (
                f"Index is too large (over {limit_mib} MiB); automatic repair "
                "cannot snapshot it and the hook stays silent over the cap."
            ),
            "advice": advice,
        }
    updated = dict(health)
    updated["advice"] = advice
    return updated


def _index_health(info: dict) -> dict:
    if not info.get("readable"):
        error = sanitize_text(str(info.get("error") or "index-info unavailable"))
        health = {
            "state": "unreadable",
            "needs_build": True,
            "summary": f"Index could not be read: {error}.",
            "advice": INDEX_RECOVERY_ADVICE,
        }
    else:
        health = _readable_index_health(info)
    if _index_oversized(info):
        health = _oversized_index_health(info, health)
    info.update(health)
    return info


def _index_metadata_complete(info) -> bool:
    return (
        type(info.get("formatVersion")) is int
        and type(info.get("skills")) is int
        and type(info.get("builtSkills")) is int
        and type(info.get("totalSkills")) is int
        and 0 <= info["builtSkills"] <= info["totalSkills"]
    )


def _index_info(binary, agent, data_dir) -> dict:
    path = Path(data_dir) / "picker" / "index" / f"{agent}.bin"

    def failed(error):
        return _index_health({
            "path": str(path), "exists": False, "formatVersion": None,
            "skills": None, "builtSkills": None, "totalSkills": None,
            "builtAt": None, "fresh": None, "problem": None, "skillLimit": None,
            "age_seconds": None, "size_bytes": _index_file_size(path),
            "readable": False, "error": error,
        })

    if binary is None:
        return failed("picker program is unavailable")
    try:
        result = subprocess.run(  # nosec B603 - Sneck's own picker binary, fixed argv, no shell.
            [os.fspath(binary), "index-info", "--agent", agent, "--data", str(data_dir)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=INDEX_INFO_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return failed("index-info timed out")
    except (OSError, ValueError):
        return failed("index-info could not be run")
    if result.returncode != 0:
        return failed("index-info failed")
    try:
        value = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        return failed("index-info returned invalid JSON")
    if not _valid_index_info(value):
        return failed("index-info returned an invalid shape")
    problem = value.get("problem")
    limit = value.get("skillLimit")
    return _index_health({
        "path": str(path),
        "exists": value["exists"],
        "formatVersion": value["formatVersion"],
        "skills": value["skills"],
        "builtSkills": value["builtSkills"],
        "totalSkills": value["totalSkills"],
        "builtAt": value["builtAt"],
        "fresh": value["fresh"],
        "problem": sanitize_text(problem) if isinstance(problem, str) else None,
        "skillLimit": limit if type(limit) is int else None,
        "age_seconds": _built_age(value["builtAt"]) if value["exists"] else None,
        "size_bytes": _index_file_size(path),
        "readable": True,
        "error": None,
    })


def _settings_sources(agent, windows):
    sources = [("user", settings_path(agent, windows))]
    cwd = Path.cwd()
    if agent == "claude-code":
        sources.extend([
            ("project", cwd / ".claude" / "settings.json"),
            ("project", cwd / ".claude" / "settings.local.json"),
        ])
    else:
        sources.append(("project", cwd / ".codex" / "hooks.json"))
        sources.append(("system", _codex_system_hooks_path()))
    return sources


def _parse_safe(data):
    if data is None:
        return {}, None
    config, _style, ok, reason = _format_config(data)
    if not ok:
        return None, reason
    shape = _validate_shape(config)
    if shape:
        return None, shape
    return config, None


def _scan_source_entries(agent, windows, warnings):
    entries = []
    seen = set()
    seen_warnings = set()
    for label, path in _settings_sources(agent, windows):
        key = _same_path_key(path)
        if key in seen:
            continue
        seen.add(key)
        data, error = _read_optional(path)
        if error:
            if error not in seen_warnings and error not in warnings:
                warnings.append(error)
                seen_warnings.add(error)
            continue
        if data is None:
            continue
        config, reason = _parse_safe(data)
        if reason:
            if reason not in seen_warnings and reason not in warnings:
                warnings.append(reason)
                seen_warnings.add(reason)
            continue
        for record in _find_entries(config, agent, windows):
            entries.append({**record, "file": str(path), "source": label})
    return entries


def _codex_toml_entries(windows, warnings):
    config_path = _config_dir("codex") / "config.toml"
    parsed, error = _read_toml(config_path)
    if error and not any(config_path.name in text for text in warnings):
        warnings.append(f"Codex config could not be read: {error}")
    if not isinstance(parsed, dict):
        return []
    hooks = parsed.get("hooks")
    if not isinstance(hooks, dict):
        return []
    return [
        {**record, "file": str(config_path), "source": "config"}
        for record in _scan_event(hooks.get(EVENT), "codex", windows)
    ]


def _collect_entries(agent, windows, warnings):
    entries = _scan_source_entries(agent, windows, warnings)
    if agent == "codex":
        entries.extend(_codex_toml_entries(windows, warnings))
    return entries


def _codex_trust_hash(command, timeout=None, *, matcher=None, loop=False, status_message=None):
    if timeout is None:
        normalized = 600
    elif type(timeout) is int:
        normalized = max(1, timeout)
    else:
        return None
    handler = {
        "type": "command", "command": command, "timeout": normalized,
        "async": bool(loop),
    }
    if status_message is not None:
        handler["statusMessage"] = status_message
    identity = {"event_name": "user_prompt_submit", "hooks": [handler]}
    if matcher is not None:
        identity["matcher"] = matcher
    serialized = json.dumps(
        identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(serialized).hexdigest()


def _trust_hash_from_entry(entry, matcher=None):
    if not isinstance(entry, dict) or entry.get("type") != "command":
        return None
    if not isinstance(entry.get("command"), str):
        return None
    unsupported = set(entry) - {"type", "command", "timeout", "async", "statusMessage"}
    if unsupported:
        return None
    loop = entry.get("async", False)
    if type(loop) is not bool:
        return None
    status_message = entry.get("statusMessage")
    if status_message is not None and not isinstance(status_message, str):
        return None
    timeout = entry.get("timeout")
    if timeout is not None and type(timeout) is not int:
        return None
    return _codex_trust_hash(
        entry["command"], timeout=timeout, matcher=matcher,
        loop=loop, status_message=status_message,
    )


def _codex_trust_status(entries, windows):
    if not entries:
        return {"status": "not installed", "key": None, "reason": None}
    user_path = settings_path("codex", windows)
    user_key = _same_path_key(user_path)
    chosen = next(
        (record for record in entries if _same_path_key(record["file"]) == user_key),
        entries[0],
    )
    key = (
        f"{os.path.abspath(chosen['file'])}:user_prompt_submit:"
        f"{chosen['group_index']}:{chosen['handler_index']}"
    )
    current_hash = _trust_hash_from_entry(chosen["entry"], chosen.get("matcher"))
    config_path = _config_dir("codex") / "config.toml"
    parsed, error = _read_toml(config_path)
    if error:
        return {"status": "unknown, check /hooks", "key": key, "reason": error}
    state = {}
    if isinstance(parsed, dict):
        hooks = parsed.get("hooks")
        if hooks is not None:
            if not isinstance(hooks, dict):
                return {"status": "unknown, check /hooks", "key": key, "reason": "unexpected hooks state"}
            state = hooks.get("state") or {}
            if not isinstance(state, dict):
                return {"status": "unknown, check /hooks", "key": key, "reason": "unexpected hooks state"}
    trusted_hash = None
    state_entry = state.get(key)
    if isinstance(state_entry, dict):
        trusted_hash = state_entry.get("trusted_hash")
    if not isinstance(trusted_hash, str) or not trusted_hash:
        return {"status": "untrusted", "key": key, "reason": "no trusted hash recorded"}
    if current_hash is None:
        return {"status": "unknown, check /hooks", "key": key, "reason": "could not hash this hook"}
    if trusted_hash == current_hash:
        return {"status": "trusted", "key": key, "reason": None}
    return {"status": "modified", "key": key, "reason": "hook changed since it was trusted"}


def _hook_timeout(entry) -> float:
    value = entry.get("timeout") if isinstance(entry, dict) else None
    # ``type`` keeps bools out; ``isinstance`` lets mypy see a number.
    if isinstance(value, (int, float)) and type(value) in (int, float) and 0 < value <= 30:
        return float(value)
    return float(HOOK_TIMEOUT)


def _probe(ran, valid, exit_code, result, reason):
    return {
        "ran": ran, "valid": valid, "exit_code": exit_code,
        "result": result, "reason": reason,
    }


def _probe_result(result):
    if result.returncode != 0:
        return _probe(
            True, False, result.returncode, "invalid",
            f"hook exited with code {result.returncode}",
        )
    if result.stderr:
        return _probe(True, False, 0, "invalid", "hook wrote to stderr")
    if result.stdout == b"":
        return _probe(True, True, 0, "silent", None)
    try:
        text = result.stdout.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or not text.endswith("\n"):
        return _probe(True, False, 0, "invalid", "hook output is not one JSON line")
    body = text[:-1]
    if "\n" in body:
        return _probe(True, False, 0, "invalid", "hook output is not one JSON line")
    try:
        value = json.loads(body)
    except (ValueError, RecursionError):
        value = None
    output = value.get("hookSpecificOutput") if isinstance(value, dict) else None
    if (
        not isinstance(value, dict) or set(value) != {"hookSpecificOutput"}
        or not isinstance(output, dict)
        or output.get("hookEventName") != EVENT
        or not isinstance(output.get("additionalContext"), str)
    ):
        return _probe(
            True, False, 0, "invalid", "hook output does not match the hook contract"
        )
    return _probe(True, True, 0, "suggestion", None)


def _probe_argv(agent, record, temp_data, windows):
    path = record.get("path")
    if not isinstance(path, str) or not os.path.isabs(path):
        return None, "hook program path is not absolute"
    if agent == "claude-code":
        return [path, "hook", "--agent", agent, "--data", temp_data], None
    try:
        shell_command = _codex_shell_command(
            Path(path), agent, temp_data, _is_windows(windows)
        )
    except PickerError as exc:
        return None, str(exc)
    if _is_windows(windows):
        return [os.environ.get("COMSPEC", "cmd.exe"), "/C", shell_command], None
    return [os.environ.get("SHELL") or "/bin/sh", "-lc", shell_command], None


def _run_probe(agent, record, payload, temp_data, windows):
    argv, reason = _probe_argv(agent, record, temp_data, windows)
    if argv is None:
        return _probe(True, False, None, "invalid", reason)
    try:
        result = subprocess.run(  # nosec B603 - _probe_argv: absolute hook path; Codex's shell form is shlex-quoted.
            argv, input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=_hook_timeout(record.get("entry")),
        )
        return _probe_result(result)
    except subprocess.TimeoutExpired:
        return _probe(True, False, None, "timeout", "hook timed out")
    except (OSError, ValueError):
        return _probe(True, False, None, "invalid", "hook could not be run")


def _probe_hook(agent, record, windows) -> dict:
    if record is None:
        return _probe(False, None, None, "not-run", "picker hook is not installed")
    payload = json.dumps({
        "hook_event_name": EVENT,
        "session_id": "sneck-picker-status-check",
        "cwd": str(Path.cwd()),
        "prompt": "sneck picker status probe",
    }).encode("utf-8")
    temp = tempfile.TemporaryDirectory(prefix="sneck-picker-status-")
    try:
        return _run_probe(agent, record, payload, temp.name, windows)
    finally:
        try:
            temp.cleanup()
        except OSError:
            pass


def _status_user_config(path, warnings):
    data, error = _read_optional(path)
    if error:
        warnings.append(error)
        return None
    if data is None:
        return {}
    config, reason = _parse_safe(data)
    if reason:
        warnings.append(reason)
        return None
    return config


def _canonical_key(value) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(os.fspath(value))))


def _untrusted_reason(record, agent, data_dir, windows) -> str | None:
    if record.get("source") != "user":
        return f"source is {record.get('source')} settings, not user settings"
    if _same_path_key(record.get("file")) != _same_path_key(settings_path(agent, windows)):
        return "entry is not in the user settings file"
    if _same_path_key(record.get("data")) != _same_path_key(data_dir):
        return "entry is for another data folder"
    path = record.get("path")
    if not isinstance(path, str) or not os.path.isabs(path):
        return "program path is not absolute"
    copy_path = _copy_path(data_dir, windows)
    if is_link(copy_path):
        return "installed copy is a symbolic link"
    if copy_path.exists() and not copy_path.is_file():
        return "installed copy is not a regular file"
    try:
        if _canonical_key(path) != _canonical_key(copy_path):
            return "program path is not the installed copy"
    except (OSError, ValueError):
        return "program path is unavailable"
    return None


def _trusted_execution_record(record, agent, data_dir, windows) -> bool:
    return _untrusted_reason(record, agent, data_dir, windows) is None


def _not_run_entry(record, agent, data_dir, windows):
    return {
        "file": record["file"],
        "source": record["source"],
        "path": record["path"],
        "data_dir": record["data"],
        "reason": _untrusted_reason(record, agent, data_dir, windows),
    }


def _select_configured(entries, agent, data_dir, windows):
    trusted = [
        record for record in entries
        if _trusted_execution_record(record, agent, data_dir, windows)
    ]
    return (trusted[0] if trusted else None), trusted


def _other_data_entries(entries, data_dir):
    data_key = _same_path_key(data_dir)
    other_data = []
    seen = set()
    for record in entries:
        if _same_path_key(record["data"]) == data_key:
            continue
        key = (record["data"], record["path"], record["file"])
        if key in seen:
            continue
        seen.add(key)
        other_data.append({
            "data_dir": record["data"], "path": record["path"], "file": record["file"],
        })
    return other_data


def _duplicate_entries(entries):
    if len(entries) <= 1:
        return []
    return [
        {
            "file": record["file"], "source": record["source"],
            "path": record["path"], "data_dir": record["data"],
            "group_index": record["group_index"],
            "handler_index": record["handler_index"],
        }
        for record in entries
    ]


def _agent_status(agent, data_dir: Path, windows, index_binary) -> dict:
    path = settings_path(agent, windows)
    warnings: list[str] = []
    config = _status_user_config(path, warnings)
    entries = _collect_entries(agent, windows, warnings)
    configured, trusted = _select_configured(entries, agent, data_dir, windows)
    configured_path = configured["path"] if configured else None
    configured_version = _run_version(configured_path) if configured else None
    not_run = [
        _not_run_entry(record, agent, data_dir, windows)
        for record in entries if record not in trusted
    ]
    policy = _claude_policy(windows) if agent == "claude-code" else None
    warnings.extend(_policy_warnings(agent, windows))
    stopped_by = _stopped_by(agent, path, config, windows)
    if policy and policy["hook_blocked"]:
        stopped_by.append({
            "setting": "strictPluginOnlyCustomization.hooks",
            "file": policy["file"], "value": "hooks",
        })
    if policy and policy["hook_blocked"]:
        probe = _probe(
            False, None, None, "not-run", "strictPluginOnlyCustomization blocks hooks"
        )
    else:
        probe = _probe_hook(agent, configured, windows)
    result = {
        "installed": bool(entries),
        "installed_for_this_data": bool(trusted),
        "settings_path": str(path),
        "configured_path": configured_path,
        "configured_path_works": configured_version is not None,
        "configured_version": configured_version,
        "other_data_entries": _other_data_entries(entries, data_dir),
        "duplicate": len(entries) > 1,
        "duplicate_entries": _duplicate_entries(entries),
        "not_run_entries": not_run,
        "policy": policy,
        "index": _index_info(index_binary, agent, data_dir),
        "probe": probe,
        "stopped_by": stopped_by,
        "warnings": warnings,
        "not_covered": ["project skills", "plugin skills"],
        "coverage_note": COVERAGE_NOTE,
    }
    if agent == "codex":
        result["trust"] = _codex_trust_status(entries, windows)
    return result


def _switched_off(data_dir: Path) -> dict:
    reasons = []
    if os.environ.get("SNECK_PICK_OFF") == "1":
        reasons.append("SNECK_PICK_OFF=1")
    off_file = Path(data_dir) / "picker" / "off"
    if os.path.lexists(off_file):
        reasons.append(f"file {off_file}")
    return {"off": bool(reasons), "reasons": reasons}


def _copy_status(copy_path: Path):
    copy_is_link = is_link(copy_path)
    copy_exists = copy_path.exists() or copy_is_link
    copy_regular = copy_path.is_file() and not copy_is_link
    copy_version = _run_version(copy_path) if copy_regular else None
    copy_problem = None
    if copy_is_link:
        copy_problem = "program copy is a symbolic link"
    elif copy_exists and not copy_path.is_file():
        copy_problem = "program copy is not a regular file"
    elif copy_exists and copy_version is None:
        copy_problem = "program copy did not run correctly"
    info = {
        "path": str(copy_path), "exists": copy_exists, "regular": copy_regular,
        "version": copy_version, "works": copy_version is not None,
        "problem": copy_problem,
    }
    return info, copy_version


def status_picker(data_dir, agent=None, *, windows=None) -> dict:
    data_dir = Path(data_dir)
    windows = _is_windows(windows)
    if agent is not None:
        _validate_agent(agent)
    source = resolve_program(windows)
    copy_path = _copy_path(data_dir, windows)
    copy_info, copy_version = _copy_status(copy_path)
    source_version = source["version"] if source["present"] else None
    if copy_version is not None and source_version is not None:
        copy_relation = _compare_versions(copy_version, source_version)
    else:
        copy_relation = "unknown"
    index_binary: str | None
    if copy_version is not None:
        index_binary = str(copy_path)
    else:
        index_binary = source["path"] if source["present"] else None
    program = {
        "source": {
            "present": source["present"], "path": source["path"],
            "version": source["version"], "problem": source["problem"],
        },
        "copy": copy_info,
        "sneck_version": __version__,
        "copy_relation": copy_relation,
    }
    agents = [agent] if agent else list(AGENTS)
    return {
        "data_dir": str(data_dir),
        "picker_dir": str(data_dir / "picker"),
        "program": program,
        "coverage": {
            "personal_skills": True,
            "project_skills": False,
            "plugin_skills": False,
            "note": COVERAGE_NOTE,
        },
        "switched_off": _switched_off(data_dir),
        "agents": {
            name: _agent_status(name, data_dir, windows, index_binary)
            for name in agents
        },
    }


def _configured_binary(agent, data_dir, windows):
    path = settings_path(agent, windows)
    data, error = _read_optional(path)
    if data is None or error:
        return None
    config, reason = _parse_safe(data)
    if reason:
        return None
    for record in _find_entries(config, agent, windows):
        full = {**record, "file": str(path), "source": "user"}
        if not _trusted_execution_record(full, agent, data_dir, windows):
            continue
        if _run_version(record["path"]) is not None:
            return record["path"]
    return None


_EXPLAIN_KEYS = frozenset({
    "pick", "silentReason", "results", "skills", "blockedReasons",
})


def _explain_result_item(item):
    score = item.get("score") if isinstance(item, dict) else None
    if (
        not isinstance(item, dict)
        or not isinstance(item.get("skill"), str)
        or type(score) not in (int, float)
        or not math.isfinite(score)
    ):
        raise PickerError("Picker returned invalid explain output.")
    return {"skill": sanitize_text(item["skill"]), "score": score}


def _valid_explain_output(value) -> bool:
    if not isinstance(value, dict) or not _EXPLAIN_KEYS <= set(value):
        return False
    if value["pick"] is not None and not isinstance(value["pick"], str):
        return False
    if value["silentReason"] is not None and not isinstance(value["silentReason"], str):
        return False
    results_raw = value["results"]
    blocked_raw = value["blockedReasons"]
    if not isinstance(results_raw, list) or len(results_raw) > 10000:
        return False
    if not isinstance(blocked_raw, list) or len(blocked_raw) > 10000:
        return False
    if any(not isinstance(reason, str) for reason in blocked_raw):
        return False
    return type(value["skills"]) is int


def _parse_explain_output(raw):
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        raise PickerError("Picker returned invalid explain output.") from None
    if not _valid_explain_output(value):
        raise PickerError("Picker returned invalid explain output.")
    pick = value["pick"]
    silent_reason = value["silentReason"]
    results = [_explain_result_item(item) for item in value["results"]]
    return {
        "pick": sanitize_text(pick) if pick is not None else None,
        "silent_reason": sanitize_text(silent_reason) if silent_reason is not None else None,
        "results": results,
        "skills": value["skills"],
        "blocked_reasons": [sanitize_text(reason) for reason in value["blockedReasons"]],
    }


def _explain(binary, agent, data_dir, prompt):
    try:
        result = subprocess.run(  # nosec B603 - Sneck's own picker binary, fixed argv, no shell.
            [os.fspath(binary), "explain", "--agent", agent, "--data", str(data_dir)],
            input=prompt.encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=EXPLAIN_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise PickerError("Picker explain timed out.") from None
    except (OSError, ValueError) as exc:
        raise PickerError("Picker program could not be run.") from exc
    if result.returncode != 0:
        raise PickerError("Picker explain failed.")
    return _parse_explain_output(result.stdout)


_HIDDEN_RESULT_REASONS = frozenset({
    "off", "building", "too_many_skills", "index_too_large",
})


def _visible_explain_results(reason, results):
    if reason in _HIDDEN_RESULT_REASONS:
        return []
    return list(results)


def test_picker(agent, prompt, data_dir, *, windows=None) -> dict:
    _validate_agent(agent)
    if not isinstance(prompt, str):
        raise PickerError("Prompt must be text.")
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise PickerError("Prompt exceeds 4 MiB.")
    data_dir = Path(data_dir)
    windows = _is_windows(windows)
    if agent == "claude-code" and _claude_policy(windows)["skills_blocked"]:
        policy = _claude_policy(windows)
        return {
            "agent": agent,
            "program": None,
            "pick": None,
            "silent": True,
            "silent_reason": "policy",
            "silent_reason_text": (
                "Claude Code managed settings strictPluginOnlyCustomization "
                "blocks skills; the picker has nothing to suggest under this policy."
            ),
            "next": [],
            "results": [],
            "skills": 0,
            "built_skills": None,
            "total_skills": None,
            "blocked_reasons": [],
            "policy": policy,
        }
    configured = _configured_binary(agent, data_dir, windows)
    binary = configured
    if binary is None:
        source = resolve_program(windows)
        if not source["present"]:
            raise PickerError(source["problem"] or PROGRAM_MISSING)
        binary = source["path"]
    parsed = _explain(binary, agent, data_dir, prompt)
    pick = parsed["pick"]
    parsed_results = _visible_explain_results(
        parsed["silent_reason"], parsed["results"]
    )
    next_items = [row for row in parsed_results if row["skill"] != pick][:4]
    built_skills = None
    total_skills = None
    if pick is None and parsed["silent_reason"] == "building":
        index = _index_info(binary, agent, data_dir)
        built_skills = index.get("builtSkills")
        total_skills = index.get("totalSkills")
        if built_skills is None and total_skills is None and parsed["skills"] > 0:
            built_skills, total_skills = 0, parsed["skills"]
    return {
        "agent": agent,
        "program": str(binary),
        "pick": pick,
        "silent": pick is None,
        "silent_reason": parsed["silent_reason"],
        "silent_reason_text": (
            silent_reason_text(parsed["silent_reason"]) if pick is None else None
        ),
        "next": next_items,
        "results": parsed_results[:5],
        "skills": parsed["skills"],
        "built_skills": built_skills,
        "total_skills": total_skills,
        "blocked_reasons": parsed["blocked_reasons"],
    }
