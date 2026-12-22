"""Reviewable, narrowly scoped native project settings writes.

Only strict JSON that round-trips exactly is writable. Foreign applications do
not share our lock. The tiny window between the last check and the rename or
unlink cannot be closed portably with the standard library, so an external
edit there can still be overwritten or lost. Undo's file removal has the same
window. A folder rename after the folder identity check and before the result
is reported also has a small remaining window.
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import secrets
import stat
from collections.abc import Sequence
from pathlib import Path

from .agents import AGENTS
from .atomic_io import mutation_lock
from .diagnostics import diagnose
from .file_reads import FileTooLarge, NotRegularFile, file_revision, read_child_file
from .native_state import (
    MAX_CONFIG_BYTES,
    MAX_GEMINI_DISABLED,
    MAX_OPENCODE_RULES,
    MAX_PATTERN,
    MAX_RULES,
    glob_match,
    unique_object,
)
from .project_config import open_project
from .names import validate_skill_name


def _target(agent: str) -> tuple[str | None, str]:
    folder, _, name = AGENTS[agent].settings.rpartition('/')
    return folder or None, name


_TARGETS = {agent: _target(agent) for agent in ('claude-code', 'gemini', 'opencode')}
_CLAUDE_VALUES = ('on', 'off', 'name-only', 'user-invocable-only')
_OPENCODE_VALUES = ('allow', 'ask', 'deny')
_NAME_LIMITS = {'claude-code': MAX_RULES, 'gemini': MAX_GEMINI_DISABLED,
                'opencode': MAX_OPENCODE_RULES}
_NOTES = {
    'claude-code': 'Plugin skills are not affected; declaration is not effective state.',
    'gemini': 'User-level disables cannot be undone here; untrusted workspaces may ignore settings.',
    'opencode': 'Other config layers and per-agent rules are not observed.',
}
MAX_BACKUP_BYTES = 2 * MAX_CONFIG_BYTES
MAX_CHANGE_RECORDS = 1000
MAX_CHANGE_READ_BYTES = 32 * 1024 * 1024
MAX_UNDO_CHAIN = 32
_MISSING_REVISION = 'missing'


def agent_label(agent: str) -> str:
    return AGENTS[agent].label if agent in AGENTS else agent


def target_parts(agent: str) -> tuple[str | None, str]:
    """The folder (None for the project root) and file name Sneck writes for one agent."""
    return _TARGETS[agent]


def name_limit(agent: str) -> int | None:
    """The most skill names one settings file of this agent can hold, or None."""
    return _NAME_LIMITS.get(agent)


def valid_change_id(value: object) -> bool:
    return _valid_group_id(value)


def valid_plan_id(value: object) -> bool:
    return _valid_hash(value)


class NativeProfileError(ValueError):
    """Unsafe or stale native settings request."""


class UncertainWriteError(NativeProfileError):
    """The write or removal ran, but the settings folder could not be confirmed."""


def writes_supported() -> bool:
    """True when the guarded directory operations needed for safe writes exist."""
    return os.name != 'nt' and all(
        hasattr(os, name) for name in ('O_NOFOLLOW', 'O_DIRECTORY', 'fchmod'))


def _canonical_project(project: Path | str) -> Path:
    value = os.fspath(project)
    if '\0' in value or not os.path.isabs(value) or os.path.normpath(value) != value:
        raise NativeProfileError('Project must be a normalized absolute path.')
    return Path(value)


def _on_items(on) -> dict[str, bool]:
    if isinstance(on, dict):
        items = list(on.items())
    elif isinstance(on, (list, tuple)):
        items = []
        for item in on:
            if isinstance(item, str):
                items.append((item, False))
            elif (isinstance(item, (list, tuple)) and len(item) == 2
                  and isinstance(item[0], str) and type(item[1]) is bool):
                items.append((item[0], item[1]))
            else:
                raise NativeProfileError('Expected skill names to turn on.')
    else:
        raise NativeProfileError('Expected skill names to turn on.')
    flags: dict[str, bool] = {}
    for name, lower in items:
        if type(lower) is not bool:
            raise NativeProfileError('Expected true or false for a lower layer.')
        validated = validate_skill_name(name)
        if validated in flags and flags[validated] != lower:
            raise NativeProfileError('Conflicting instructions for one skill.')
        flags[validated] = lower
    return flags


def _normalise_names(agent: str, off, on) -> tuple[list[str], dict[str, bool]]:
    if not isinstance(off, (list, tuple)):
        raise NativeProfileError('Expected a list of skill names to turn off.')
    raw_off = list(off)
    on_flags = _on_items(on)
    limit = _NAME_LIMITS.get(agent, MAX_RULES)
    if len(raw_off) + len(on_flags) > limit:
        raise NativeProfileError(
            f'{agent_label(agent)} accepts at most {limit:,} skill names in one request.')
    off_names = sorted({validate_skill_name(name) for name in raw_off})
    on_names = sorted(on_flags)
    if set(off_names) & set(on_names):
        raise NativeProfileError('A skill cannot be both turned off and turned on.')
    if not off_names and not on_names:
        raise NativeProfileError('At least one skill name is required.')
    return off_names, {name: on_flags[name] for name in on_names}


def _close_target(handle: dict) -> None:
    fd = handle.get('fd')
    parent = handle.get('parent_fd')
    if fd is not None:
        try:
            os.close(fd)
        except OSError:
            pass
    if parent is not None and parent != fd:
        try:
            os.close(parent)
        except OSError:
            pass


def _uncertain_write(backup_id: str) -> UncertainWriteError:
    return UncertainWriteError(
        f'Sneck could not confirm the settings folder at the project path. '
        f'The result is uncertain; check backup {backup_id}.')


def _confirm_folder(handle: dict, project: Path, backup_id: str) -> None:
    if not _verify_folder(handle, project):
        raise _uncertain_write(backup_id)


def _cleanup_failed_apply(handle: dict, exc: Exception) -> None:
    if not isinstance(exc, UncertainWriteError):
        _remove_folder_if_empty(handle)


def _verify_folder(handle: dict, project: Path) -> bool:
    fd = handle.get('fd')
    if fd is None:
        return False
    parent = handle.get('parent_fd')
    open_fd = fd if parent is None else parent
    try:
        target_info = os.fstat(fd)
        parent_info = os.fstat(open_fd)
        fresh_parent = open_project(_canonical_project(project))
    except (NativeProfileError, OSError):
        return False
    try:
        fresh_info = os.fstat(fresh_parent)
        if (fresh_info.st_dev, fresh_info.st_ino) != (parent_info.st_dev, parent_info.st_ino):
            return False
        folder = handle.get('folder')
        if folder is not None:
            try:
                fresh_folder = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                       dir_fd=fresh_parent)
            except OSError:
                return False
            try:
                fresh_info = os.fstat(fresh_folder)
            finally:
                os.close(fresh_folder)
        return (fresh_info.st_dev, fresh_info.st_ino) == (target_info.st_dev, target_info.st_ino)
    finally:
        os.close(fresh_parent)


def _check_opencode_layers(project_fd: int) -> None:
    try:
        os.stat('opencode.jsonc', dir_fd=project_fd, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        raise NativeProfileError('Additional OpenCode project settings require manual review.')
    try:
        dot_fd = os.open('.opencode', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                         dir_fd=project_fd)
    except FileNotFoundError:
        return
    except OSError:
        try:
            os.stat('.opencode', dir_fd=project_fd, follow_symlinks=False)
        except FileNotFoundError:
            return
        raise NativeProfileError('Additional OpenCode project settings require manual review.') from None
    try:
        for name in ('opencode.json', 'opencode.jsonc'):
            try:
                os.stat(name, dir_fd=dot_fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            raise NativeProfileError('Additional OpenCode project settings require manual review.')
    finally:
        os.close(dot_fd)


def _open_target(project: Path, agent: str, *, create: bool) -> dict:
    if agent not in _TARGETS:
        raise NativeProfileError('Native project writing is unsupported for this agent.')
    if not writes_supported():
        raise NativeProfileError('Safe native writes are unavailable on this platform.')
    project_fd = open_project(project)
    folder = _TARGETS[agent][0]
    try:
        if agent == 'opencode':
            _check_opencode_layers(project_fd)
        if folder is None:
            return {'fd': project_fd, 'parent_fd': None, 'folder': None,
                    'created_folder': False, 'folder_missing': False}
        try:
            fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=project_fd)
        except FileNotFoundError:
            return _create_target_folder(project_fd, folder, create)
        except OSError:
            raise NativeProfileError('Settings folder is a link or not a folder.') from None
        return {'fd': fd, 'parent_fd': project_fd, 'folder': folder,
                'created_folder': False, 'folder_missing': False}
    except BaseException:
        os.close(project_fd)
        raise


def _create_target_folder(project_fd: int, folder: str, create: bool) -> dict:
    if not create:
        return {'fd': None, 'parent_fd': project_fd, 'folder': folder,
                'created_folder': False, 'folder_missing': True}
    created = False
    try:
        os.mkdir(folder, 0o755, dir_fd=project_fd)
        created = True
        os.fsync(project_fd)
    except FileExistsError:
        pass
    try:
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=project_fd)
        if created:
            os.fchmod(fd, 0o755)  # nosec B103 - project settings folders are shared normally.
    except OSError:
        raise NativeProfileError('Settings folder is a link or not a folder.') from None
    return {'fd': fd, 'parent_fd': project_fd, 'folder': folder,
            'created_folder': created, 'folder_missing': False}


def _parent(project: Path, agent: str) -> int:
    """Compatibility helper: open an existing target folder for a caller that closes it."""
    handle = _open_target(_canonical_project(project), agent, create=False)
    if handle['fd'] is None:
        _close_target(handle)
        raise NativeProfileError('Project settings path is unavailable or unsafe.')
    fd = handle['fd']
    parent = handle['parent_fd']
    if parent is not None and parent != fd:
        os.close(parent)
    return fd


def _remove_folder_if_empty(handle: dict) -> bool:
    if not handle.get('created_folder'):
        return False
    folder, parent = handle.get('folder'), handle.get('parent_fd')
    if not folder or parent is None:
        return False
    fd = handle.get('fd')
    if fd is not None and fd != parent:
        handle['fd'] = None
        try:
            os.close(fd)
        except OSError:
            pass
    try:
        os.rmdir(folder, dir_fd=parent)
        os.fsync(parent)
        return True
    except OSError:
        return False


def _read_snapshot(fd: int, name: str) -> tuple[bytes | None, os.stat_result | None]:
    try:
        data, info = read_child_file(fd, name, MAX_CONFIG_BYTES, Path(name))
    except FileNotFoundError:
        return None, None
    except (NotRegularFile, FileTooLarge):
        raise NativeProfileError('Settings file is not regular or exceeds 1 MiB.') from None
    return data, info


def _read(fd: int, name: str) -> tuple[bytes | None, int | None]:
    data, info = _read_snapshot(fd, name)
    return data, None if info is None else stat.S_IMODE(info.st_mode)


def _read_preview(project: Path, agent: str) -> dict:
    handle = _open_target(project, agent, create=False)
    try:
        if handle['fd'] is None:
            return {'before': None, 'mode': None, 'folder_missing': True}
        try:
            before, mode = _read(handle['fd'], _TARGETS[agent][1])
        except OSError:
            raise NativeProfileError('Settings file is a link or cannot be read safely.') from None
        return {'before': before, 'mode': mode, 'folder_missing': False}
    finally:
        _close_target(handle)


def inspect_native(project: Path, agent: str) -> dict:
    """Read-only check of a write target and its strict JSON format."""
    project = _canonical_project(project)
    state = _read_preview(project, agent)
    config, style = _format(state['before'])
    return {**state, 'config': config, 'style': style,
            'creates_file': state['before'] is None,
            'creates_folder': state['folder_missing']}


def _format(data: bytes | None) -> tuple[dict, tuple]:
    if data is None:
        return {}, (2, False, False, True)
    try:
        text = data.decode('utf-8')
        value = json.loads(text, object_pairs_hook=unique_object, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(value, dict):
            raise ValueError()
        for indent in (None, 1, 2, 3, 4, 8, '\t'):
            for ascii_only in (False, True):
                for compact in (False, True):
                    for newline in (False, True, '\r\n'):
                        style = (indent, ascii_only, compact, newline)
                        if _encode(value, style) == data:
                            return value, style
    except (ValueError, UnicodeError, RecursionError):
        pass
    raise NativeProfileError('Settings are not strict JSON that round-trips byte for byte.')


def _encode(value: dict, style: tuple) -> bytes:
    indent, ascii_only, compact, newline = style
    text = json.dumps(value, indent=indent, ensure_ascii=ascii_only,
                      separators=(',', ':') if compact else None, allow_nan=False)
    return _finish_json(text, newline).encode('utf-8')


def _finish_json(text: str, newline) -> str:
    if newline == '\r\n':
        return text.replace('\n', '\r\n') + '\r\n'
    return text + ('\n' if newline else '')


def _validate_claude(config: dict) -> dict | None:
    if 'skillOverrides' not in config:
        return None
    rules = config['skillOverrides']
    if not isinstance(rules, dict):
        raise NativeProfileError('Unexpected skillOverrides value.')
    for key, value in rules.items():
        if (not isinstance(key, str) or len(key) > MAX_PATTERN
                or not isinstance(value, str) or value not in _CLAUDE_VALUES):
            raise NativeProfileError('Unexpected skillOverrides value.')
    return rules


def _check_claude_limit(config: dict) -> None:
    rules = config.get('skillOverrides')
    if rules is not None and len(rules) > MAX_RULES:
        raise NativeProfileError(
            f'Claude Code accepts at most {MAX_RULES:,} skillOverrides entries.')


def _change_claude(config: dict, off: list[str], on_flags: dict[str, bool]) -> dict:
    rules = _validate_claude(config)
    still_off: set[str] = set()
    turned_on: set[str] = set()
    if off:
        if rules is None:
            rules = {}
            config['skillOverrides'] = rules
        for name in off:
            rules[name] = 'off'
    for name, lower in on_flags.items():
        if rules is None:
            if lower:
                rules = {}
                config['skillOverrides'] = rules
                rules[name] = 'on'
                turned_on.add(name)
            continue
        value = rules.get(name)
        if value == 'off':
            if lower:
                rules[name] = 'on'
            else:
                del rules[name]
                if not rules:
                    del config['skillOverrides']
                    rules = None
            turned_on.add(name)
        elif value is None:
            if lower:
                rules[name] = 'on'
                turned_on.add(name)
        elif lower and value in ('name-only', 'user-invocable-only'):
            still_off.add(name)
    _check_claude_limit(config)
    return {'still_off': sorted(still_off), 'turned_on': sorted(turned_on)}


def _validate_gemini(config: dict) -> tuple[dict | None, list | None]:
    if 'skills' not in config:
        return None, None
    skills = config['skills']
    if not isinstance(skills, dict):
        raise NativeProfileError('Unexpected skills value.')
    if 'disabled' not in skills:
        return skills, None
    disabled = skills['disabled']
    if (not isinstance(disabled, list)
            or any(not isinstance(name, str) or not name or len(name) > MAX_PATTERN
                   for name in disabled)):
        raise NativeProfileError('Unexpected skills.disabled value.')
    return skills, disabled


def _add_gemini_names(disabled: list, off: list[str]) -> None:
    """Gemini CLI compares names without regard to case, so "ALPHA" covers "alpha"."""
    listed = {name.lower() for name in disabled}
    disabled.extend(name for name in off if name.lower() not in listed)


def _remove_gemini_names(disabled: list, on_flags: dict[str, bool]) -> set[str]:
    listed = {name.lower() for name in disabled}
    remove = {name for name in on_flags if name.lower() in listed}
    lowered = {name.lower() for name in remove}
    if remove:
        disabled[:] = [name for name in disabled if name.lower() not in lowered]
    return remove


def _change_gemini(config: dict, off: list[str], on_flags: dict[str, bool]) -> dict:
    skills, disabled = _validate_gemini(config)
    if off:
        if skills is None:
            skills = {}
            config['skills'] = skills
        if disabled is None:
            disabled = []
            skills['disabled'] = disabled
        _add_gemini_names(disabled, off)
    if on_flags and disabled is not None:
        remove = _remove_gemini_names(disabled, on_flags)
    else:
        remove = set()
    if disabled is not None and len(disabled) > MAX_GEMINI_DISABLED:
        raise NativeProfileError(
            f'Gemini CLI accepts at most {MAX_GEMINI_DISABLED:,} disabled skill entries.')
    return {'still_off': sorted(name for name, lower in on_flags.items() if lower),
            'turned_on': sorted(remove)}


def _validate_opencode_skill_dict(rules: object) -> dict:
    if not isinstance(rules, dict):
        raise NativeProfileError('Unknown OpenCode skill permission dialect.')
    if len(rules) > MAX_OPENCODE_RULES:
        raise NativeProfileError(
            f'OpenCode accepts at most {MAX_OPENCODE_RULES} skill rules in one file.')
    for key, value in rules.items():
        if (not isinstance(key, str) or len(key) > MAX_PATTERN
                or not isinstance(value, str) or value not in _OPENCODE_VALUES):
            raise NativeProfileError('Unexpected OpenCode skill rule.')
    return rules


def _v1_last_match(rules: dict, name: str) -> tuple[str, str] | None:
    last = None
    for pattern, value in rules.items():
        if glob_match(pattern, name):
            last = (pattern, value)
    return last


def _turn_on_v1(rules: dict, on_flags: dict[str, bool]) -> set[str]:
    turned: set[str] = set()
    for name, lower in on_flags.items():
        while True:
            last = _v1_last_match(rules, name)
            if last is None:
                if lower:
                    rules.pop(name, None)
                    rules[name] = 'allow'
                    turned.add(name)
                break
            if last[1] != 'deny':
                break
            if rules.get(name) == 'deny':
                del rules[name]
                turned.add(name)
                continue
            rules.pop(name, None)
            rules[name] = 'allow'
            turned.add(name)
            break
    return turned


def _validate_v2_rules(rules: object) -> list:
    if not isinstance(rules, list) or len(rules) > MAX_OPENCODE_RULES:
        raise NativeProfileError(
            f'OpenCode accepts at most {MAX_OPENCODE_RULES} rules.')
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get('action'), str):
            raise NativeProfileError('Unexpected permissions value.')
        if rule['action'] == 'skill':
            resource, effect = rule.get('resource'), rule.get('effect')
            if (not isinstance(resource, str) or len(resource) > MAX_PATTERN
                    or effect not in _OPENCODE_VALUES):
                raise NativeProfileError('Unexpected permissions value.')
    return rules


def _v2_matches(rules: list, name: str) -> list[int]:
    return [index for index, rule in enumerate(rules)
            if rule.get('action') == 'skill' and glob_match(str(rule.get('resource')), name)]


def _turn_off_v2(rules: list, off: list[str]) -> None:
    for name in off:
        matches = _v2_matches(rules, name)
        if not matches or rules[matches[-1]].get('effect') != 'deny':
            rules.append({'action': 'skill', 'resource': name, 'effect': 'deny'})


def _turn_on_v2(rules: list, on_flags: dict[str, bool]) -> set[str]:
    turned: set[str] = set()
    for name, lower in on_flags.items():
        while True:
            matches = _v2_matches(rules, name)
            if not matches:
                if lower:
                    rules.append({'action': 'skill', 'resource': name, 'effect': 'allow'})
                    turned.add(name)
                break
            if rules[matches[-1]].get('effect') != 'deny':
                break
            exact = [index for index in matches
                     if rules[index].get('resource') == name
                     and rules[index].get('effect') == 'deny']
            if exact:
                for index in reversed(exact):
                    del rules[index]
                turned.add(name)
                continue
            rules.append({'action': 'skill', 'resource': name, 'effect': 'allow'})
            turned.add(name)
            break
    return turned


def _opencode_skill_dict(config: dict) -> tuple[dict | None, dict | None]:
    has_permission = 'permission' in config
    permission = config.get('permission') if has_permission else None
    if has_permission and not isinstance(permission, dict):
        raise NativeProfileError('Unknown OpenCode skill permission dialect.')
    if permission is not None and 'skill' in permission:
        skill = permission['skill']
        if isinstance(skill, str) or not isinstance(skill, dict):
            raise NativeProfileError('Unknown OpenCode skill permission dialect.')
        return permission, _validate_opencode_skill_dict(skill)
    return permission, None


def _turn_off_v1(rules: dict, off: list[str]) -> None:
    for name in off:
        last = _v1_last_match(rules, name)
        if last is not None and last[1] == 'deny':
            continue
        rules.pop(name, None)
        rules[name] = 'deny'


def _check_opencode_rule_limit(rules: dict | list | None) -> None:
    if isinstance(rules, (dict, list)) and len(rules) > MAX_OPENCODE_RULES:
        raise NativeProfileError(
            f'OpenCode accepts at most {MAX_OPENCODE_RULES} skill rules in one file.')


def _change_opencode_v1(config: dict, off: list[str], on_flags: dict[str, bool]) -> dict:
    permission, skill = _opencode_skill_dict(config)
    if off:
        if permission is None:
            permission = {}
            config['permission'] = permission
        if skill is None:
            skill = {}
            permission['skill'] = skill
        _turn_off_v1(skill, off)
    turned: set[str] = set()
    if on_flags and skill is not None:
        turned = _turn_on_v1(skill, on_flags)
    elif on_flags:
        lower_names = [name for name, lower in on_flags.items() if lower]
        if lower_names:
            if permission is None:
                permission = {}
                config['permission'] = permission
            skill = {name: 'allow' for name in lower_names}
            permission['skill'] = skill
            turned.update(lower_names)
    _check_opencode_rule_limit(skill)
    return {'still_off': [], 'turned_on': sorted(turned)}


def _change_opencode_v2(config: dict, off: list[str], on_flags: dict[str, bool]) -> dict:
    rules = _validate_v2_rules(config['permissions'])
    _turn_off_v2(rules, off)
    turned = _turn_on_v2(rules, on_flags)
    _check_opencode_rule_limit(rules)
    return {'still_off': [], 'turned_on': sorted(turned)}


def _change_opencode(config: dict, off: list[str], on_flags: dict[str, bool]) -> dict:
    has_permission = 'permission' in config
    has_permissions = 'permissions' in config
    if has_permission and has_permissions:
        raise NativeProfileError('OpenCode settings mix two permission formats.')
    if has_permissions:
        return _change_opencode_v2(config, off, on_flags)
    return _change_opencode_v1(config, off, on_flags)


def _change(config: dict, agent: str, off: list[str], on_flags: dict[str, bool]) -> dict:
    if agent == 'claude-code':
        return _change_claude(config, off, on_flags)
    if agent == 'gemini':
        return _change_gemini(config, off, on_flags)
    return _change_opencode(config, off, on_flags)


def _digest(data: bytes | None) -> str:
    return 'missing' if data is None else hashlib.sha256(data).hexdigest()


def current_target(project: Path, agent: str) -> dict:
    """Read the current target file state without writing or creating anything."""
    project = _canonical_project(project)
    try:
        handle = _open_target(project, agent, create=False)
    except (NativeProfileError, OSError):
        return {'state': 'unsafe', 'digest': None, 'mode': None, 'revision': None}
    try:
        if handle['fd'] is None:
            return {'state': 'missing', 'digest': 'missing', 'mode': None, 'revision': None}
        try:
            data, info = _read_snapshot(handle['fd'], _TARGETS[agent][1])
        except (NativeProfileError, OSError):
            return {'state': 'unsafe', 'digest': None, 'mode': None, 'revision': None}
        return {'state': 'ok', 'digest': _digest(data),
                'mode': None if info is None else stat.S_IMODE(info.st_mode),
                'revision': file_revision(info)}
    finally:
        _close_target(handle)


def _open_change_dir(data_dir: Path) -> int | None:
    path = Path(data_dir) / 'native-backups'
    flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    try:
        return os.open(path, flags)
    except OSError:
        return None


def _is_change_name(name: object) -> bool:
    return (isinstance(name, str) and len(name) == 37 and name.endswith('.json')
            and all(char in '0123456789abcdef' for char in name[:32]))


def _recent_change_names(fd: int, limit: int) -> list[str]:
    if limit < 1:
        return []
    try:
        names = os.listdir(fd)
    except OSError:
        return []
    timed = []
    for name in names:
        if not _is_change_name(name):
            continue
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode):
            timed.append((info.st_mtime_ns, name))
    timed.sort(reverse=True)
    return [name for _mtime, name in timed[:limit]]


def _valid_hash_or_missing(value: object) -> bool:
    return value == 'missing' or _valid_hash(value)


def _valid_record_hashes(pre_hash: object, post_hash: object) -> bool:
    return _valid_hash_or_missing(pre_hash) and _valid_hash_or_missing(post_hash)


def _valid_change_post(state: str, post_file: object) -> bool:
    if state == 'recorded' and not isinstance(post_file, list):
        return False
    return _valid_post_file(post_file)


def _change_record_fields(record: object) -> dict | None:
    if not isinstance(record, dict):
        return None
    state, agent, project = record.get('state'), record.get('agent'), record.get('project')
    if record.get('version') != 1 or state not in ('applied', 'recorded'):
        return None
    if agent not in _TARGETS or not isinstance(project, str):
        return None
    pre_hash, post_hash = record.get('pre_hash'), record.get('post_hash')
    if not _valid_record_hashes(pre_hash, post_hash):
        return None
    mode, post_file = record.get('mode'), record.get('post_file')
    if not _valid_mode(mode) or not _valid_change_post(state, post_file):
        return None
    refs = _optional_file_refs(record)
    if refs is None:
        return None
    created = record.get('created_folder', False)
    if type(created) is not bool:
        return None
    group = None
    if 'group' in record:
        group = _group_fields(record['group'])
        if group is None:
            return None
    return {'project': project, 'agent': agent, 'state': state, 'mode': mode,
            'pre_hash': pre_hash, 'post_hash': post_hash, 'post_file': post_file,
            'pre_file': refs['pre_file'], 'undone_file': refs['undone_file'],
            'created_folder': created, 'group': group}


def _read_change_entry(fd: int, name: str) -> dict | None:
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    try:
        raw_fd = os.open(name, flags, dir_fd=fd)
    except OSError:
        return None
    try:
        try:
            info = os.fstat(raw_fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BACKUP_BYTES:
                return None
            with os.fdopen(raw_fd, 'rb', closefd=False) as stream:
                raw = stream.read(MAX_BACKUP_BYTES + 1)
        except OSError:
            return None
    finally:
        os.close(raw_fd)
    if len(raw) > MAX_BACKUP_BYTES:
        return None
    try:
        value = json.loads(raw, object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RecursionError):
        return None
    fields = _change_record_fields(value)
    if fields is None:
        return None
    return {**fields, 'backup_id': name[:-5], 'mtime_ns': info.st_mtime_ns, 'size': info.st_size}


def change_records(data_dir: Path, *, limit: int = MAX_CHANGE_RECORDS,
                   max_total_bytes: int = MAX_CHANGE_READ_BYTES) -> list[dict]:
    """List valid change records newest-first, bounded, never following links."""
    backups = _open_change_dir(data_dir)
    if backups is None:
        return []
    records: list[dict] = []
    total = 0
    try:
        for name in _recent_change_names(backups, limit):
            if total >= max_total_bytes:
                break
            entry = _read_change_entry(backups, name)
            if entry is None:
                continue
            total += entry['size']
            records.append(entry)
    finally:
        os.close(backups)
    return records


def _codex_rules(off: list[str], on_names: list[str]) -> str:
    rules = [f'{{name = {json.dumps(name)}, enabled = false}}' for name in off]
    rules += [f'{{name = {json.dumps(name)}, enabled = true}}' for name in on_names]
    return 'skills.config=[' + ', '.join(rules) + ']'


def _commandcode_handoff(project: Path, inputs: dict, plan_id: str, off: list[str],
                         on_names: list[str]) -> dict:
    patch = {'key': 'disabledSkills', 'operation': 'add names after reviewing existing layers',
             'names': off}
    if on_names:
        patch['enable_names'] = on_names
    return {**inputs, 'plan_id': plan_id, 'status': 'manual-patch',
            'path': str(project / AGENTS['commandcode'].settings), 'patch': patch,
            'note': 'Layer merge behavior is unverified; review existing user and project settings before editing.'}


def _plain_project_dir(project: Path) -> bool:
    try:
        return project.resolve(strict=True) == project and project.is_dir()
    except (OSError, RuntimeError):
        return False


def _handoff(project: Path, agent: str, off: list[str], on_flags: dict[str, bool]) -> dict:
    if not _plain_project_dir(project):
        raise NativeProfileError('Project path is unavailable or unsafe.')
    on_names = sorted(on_flags)
    inputs = {'project': str(project), 'agent': agent, 'off': off}
    if on_names:
        inputs['on'] = on_names
    plan_id = hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if agent == 'commandcode':
        return _commandcode_handoff(project, inputs, plan_id, off, on_names)
    argv = ['codex', '-c', _codex_rules(off, on_names)]
    return {**inputs, 'plan_id': plan_id, 'status': 'launch-only', 'argv': argv,
            'note': 'Use these arguments when launching Codex for this project; no settings file is written.'}


def _review_lines(before: bytes | None, after: bytes, allowed: set[str]) -> tuple[str, bool]:
    """Return a zero-context diff only if every changed line is allowed.

    A compact JSON line or a reordered container can carry arbitrary unrelated
    values. Fail closed when a line cannot be proven to contain just structure
    or the requested edit. Hashes still bind the full preimage and postimage.
    """
    old = '' if before is None else before.decode('utf-8')
    lines = list(difflib.unified_diff(old.splitlines(True), after.decode('utf-8').splitlines(True),
                                     fromfile='before', tofile='after', n=0))
    for index, line in enumerate(lines):
        if index < 2 or line.startswith('@@'):
            continue
        if line.startswith(('+', '-')) and line[1:].strip().removesuffix(',') in allowed:
            continue
        return '', True
    return ''.join(lines), False


def _review_diff(before: bytes | None, after: bytes, off: list[str],
                 on: list[str]) -> tuple[str, bool]:
    allowed = {'{', '}', '[', ']', '{}', '[]',
               '"skillOverrides": {', '"skills": {', '"disabled": [',
               '"permission": {', '"skill": {', '"permissions": [',
               '"action": "skill"', '"effect": "deny"',
               '"effect": "allow"', '"effect": "ask"',
               '"*": "on"', '"*": "off"', '"*": "name-only"',
               '"*": "user-invocable-only"', '"*": "allow"', '"*": "ask"', '"*": "deny"',
               '"skillOverrides": {}', '"skills": {}', '"disabled": []',
               '"permission": {}', '"skill": {}', '"permissions": []'}
    for name in [*off, *on]:
        quoted = json.dumps(name)
        allowed.update({quoted, '"resource": ' + quoted})
        allowed.update(quoted + ': ' + json.dumps(value) for value in
                       ('on', 'off', 'name-only', 'user-invocable-only', 'allow', 'ask', 'deny'))
    return _review_lines(before, after, allowed)


def _preview_inputs(agent: str, off_names: list[str], on_flags: dict[str, bool],
                    before: bytes | None, after: bytes | None, mode: int | None) -> dict:
    inputs = {'project': '', 'agent': agent, 'off': off_names,
              'pre_hash': _digest(before), 'post_hash': _digest(after), 'mode': mode}
    if on_flags:
        inputs['on'] = sorted(on_flags)
        lower = sorted(name for name, flag in on_flags.items() if flag)
        if lower:
            inputs['lower_off'] = lower
    return inputs


def _preview_changes(off_names: list[str], on_flags: dict[str, bool]) -> list[dict]:
    changes = [{'skill': name, 'operation': 'ensure off'} for name in off_names]
    changes += [{'skill': name, 'operation': 'ensure on'} for name in sorted(on_flags)]
    return changes


def _preview_result(agent: str, project: Path, inputs: dict, plan: str, before: bytes | None,
                    after: bytes | None, on_flags: dict[str, bool], extra: dict,
                    state: dict) -> dict:
    target = project.joinpath(*filter(None, _TARGETS[agent]))
    if after is None or before == after:
        diff, suppressed = '', False
    else:
        diff, suppressed = _review_diff(before, after, inputs['off'], sorted(on_flags))
    result = {**inputs, 'plan_id': plan, 'path': str(target),
              'status': 'no-op' if before == after else 'will-change',
              'note': _NOTES[agent], 'changes': _preview_changes(inputs['off'], on_flags),
              'diff': diff, 'diff_suppressed': suppressed,
              'diff_note': 'Full diff suppressed because changed lines may contain unrelated settings.' if suppressed else None,
              'creates_file': before is None, 'creates_folder': state['folder_missing']}
    if extra.get('still_off'):
        result['still_off'] = extra['still_off']
    if extra.get('turned_on'):
        result['turned_on'] = extra['turned_on']
    return result


def preview_native(project: Path, agent: str, off: list[str], on=()) -> dict:
    project = _canonical_project(project)
    if agent not in _TARGETS and agent not in ('codex', 'commandcode'):
        raise NativeProfileError('Native project writing is unsupported for this agent.')
    off_names, on_flags = _normalise_names(agent, off, on)
    if agent in ('codex', 'commandcode'):
        return _handoff(project, agent, off_names, on_flags)
    try:
        state = _read_preview(project, agent)
    except NativeProfileError:
        raise
    except OSError as exc:
        raise NativeProfileError('Project settings path is unavailable or unsafe.') from exc
    before = state['before']
    config, style = _format(before)
    info = _change(config, agent, off_names, on_flags)
    after = before if before is None and not config else _encode(config, style)
    if after is not None and len(after) > MAX_CONFIG_BYTES:
        raise NativeProfileError('Result exceeds 1 MiB.')
    inputs = _preview_inputs(agent, off_names, on_flags, before, after, state['mode'])
    inputs['project'] = str(project)
    plan = hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return _preview_result(agent, project, inputs, plan, before, after, on_flags, info, state)


def _backup_dir(data_dir: Path) -> int:
    root = open_project(_canonical_project(data_dir))
    try:
        try:
            os.mkdir('native-backups', 0o700, dir_fd=root)
        except FileExistsError:
            pass
        fd = os.open('native-backups', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root)
        info = os.fstat(fd)
        if info.st_mode & 0o077 or (hasattr(os, 'getuid') and info.st_uid != os.getuid()):
            os.close(fd)
            raise NativeProfileError('Native backup directory is not private.')
        return fd
    finally:
        os.close(root)


def _write_new(fd: int, name: str, data: bytes, mode: int) -> os.stat_result:
    file_fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=fd)
    try:
        with os.fdopen(file_fd, 'wb', closefd=False) as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(file_fd, mode)  # after the write, which clears set-id bits
            os.fsync(file_fd)
            return os.fstat(file_fd)
    finally:
        os.close(file_fd)


def _replace(fd: int, name: str, data: bytes, mode: int, expected: str,
             expected_mode: int | None, *, record_staged=None, expected_file=None) -> None:
    temporary = '.skills-manager-' + secrets.token_hex(16)
    try:
        staged = _write_new(fd, temporary, data, mode)
        if record_staged is not None:
            revision = file_revision(staged)
            if revision is None:
                raise NativeProfileError('Could not identify the staged settings file.')
            record_staged(revision)
        current, info = _read_snapshot(fd, name)
        current_mode = None if info is None else stat.S_IMODE(info.st_mode)
        if _digest(current) != expected or current_mode != expected_mode:
            raise NativeProfileError('Settings changed since preview; nothing replaced.')
        if expected_file is not None and file_revision(info) != expected_file:
            raise NativeProfileError('Settings file was replaced; undo refused.')
        os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(temporary, dir_fd=fd)
        except FileNotFoundError:
            pass


def _record_payload(record: dict) -> bytes:
    payload = json.dumps(record, sort_keys=True, separators=(',', ':')).encode()
    if len(payload) > MAX_BACKUP_BYTES:
        raise NativeProfileError('Backup record exceeds the size limit.')
    return payload


def _record_replacement(data_dir, backup_id, record, revision):
    record['post_file'] = revision
    payload = _record_payload(record)
    backups = _backup_dir(data_dir)
    try:
        _write_new(backups, backup_id + '.json', payload, 0o600)
        os.fsync(backups)
    finally:
        os.close(backups)


def _valid_group_id(value: object) -> bool:
    return (isinstance(value, str) and len(value) == 32
            and all(char in '0123456789abcdef' for char in value))


def _valid_group_agents(agents: object) -> bool:
    return (isinstance(agents, list) and 1 <= len(agents) <= 64
            and all(isinstance(agent, str) and 0 < len(agent) <= 64 for agent in agents)
            and len(set(agents)) == len(agents))


def _valid_group_kind(kind: object) -> bool:
    return (isinstance(kind, str) and 0 < len(kind) <= 32 and kind[0].isalpha()
            and all(char in 'abcdefghijklmnopqrstuvwxyz0123456789-' for char in kind))


def _group_base(group: object) -> dict | None:
    if not isinstance(group, dict):
        return None
    gid, agents, at = group.get('id'), group.get('agents'), group.get('at')
    if not (_valid_group_id(gid) and _valid_group_agents(agents) and isinstance(agents, list)
            and isinstance(at, str) and 0 < len(at) <= 64):
        return None
    return {'id': gid, 'agents': list(agents), 'at': at}


def _group_fields(group: object) -> dict | None:
    """The fields of a change group; ``kind`` is optional and older records omit it."""
    fields = _group_base(group)
    if fields is None or not isinstance(group, dict) or 'kind' not in group:
        return fields
    return {**fields, 'kind': group['kind']} if _valid_group_kind(group['kind']) else None


def _validated_group(group) -> dict | None:
    if group is None:
        return None
    fields = _group_fields(group)
    if fields is None:
        raise NativeProfileError('Invalid group metadata.')
    return fields


def _snapshot_mode(info: os.stat_result | None) -> int | None:
    return None if info is None else stat.S_IMODE(info.st_mode)


def _pre_file_reference(before: bytes | None, info: os.stat_result | None) -> object:
    if before is None:
        return _MISSING_REVISION
    revision = file_revision(info)
    if revision is None:
        raise NativeProfileError('Could not identify the settings file.')
    return revision


def _verify_before(plan: dict, fd: int, name: str) -> tuple[bytes | None, int | None, object]:
    before, info = _read_snapshot(fd, name)
    mode = _snapshot_mode(info)
    if _digest(before) != plan['pre_hash'] or mode != plan['mode']:
        raise NativeProfileError('Settings changed since preview.')
    return before, mode, _pre_file_reference(before, info)


def _after_for_plan(plan: dict, before: bytes | None, agent: str, off_names: list[str],
                    on_flags: dict[str, bool]) -> bytes | None:
    config, style = _format(before)
    _change(config, agent, off_names, on_flags)
    after = before if before is None and not config else _encode(config, style)
    if _digest(after) != plan['post_hash']:
        raise NativeProfileError('Native settings plan is stale.')
    return after


def _new_record(plan: dict, agent: str, mode: int | None, before: bytes | None,
                pre_file: object, created_folder: bool, group: dict | None) -> dict:
    record = {'version': 1, 'state': 'recorded', 'project': plan['project'], 'agent': agent,
              'mode': mode, 'pre_hash': plan['pre_hash'], 'post_hash': plan['post_hash'],
              'pre_file': pre_file,
              'preimage': None if before is None else base64.b64encode(before).decode('ascii'),
              'created_folder': bool(created_folder)}
    if group is not None:
        record['group'] = group
    return record


def _apply_record(fd: int, name: str, plan: dict, data_dir: Path, record: dict,
                  backup_id: str, after: bytes | None, mode: int | None) -> None:
    if after is None:
        raise NativeProfileError('Native settings plan is stale.')
    try:
        _replace(fd, name, after, mode if mode is not None else 0o600,
                 plan['pre_hash'], mode,
                 record_staged=lambda revision: _record_replacement(data_dir, backup_id, record, revision))
        current, info = _read_snapshot(fd, name)
    except (OSError, NativeProfileError) as exc:
        raise NativeProfileError(f'Apply failed. Check for backup {backup_id} before retrying.') from exc
    except KeyboardInterrupt:
        diagnose(f'Native apply interrupted. Check for backup {backup_id}.')
        raise
    if _digest(current) != plan['post_hash'] or file_revision(info) != record['post_file']:
        raise NativeProfileError(f'Post-write verification failed; backup {backup_id} was retained.')


def apply_native(project: Path, agent: str, off: list[str], plan_id: str, data_dir: Path,
                 on=(), group=None) -> dict:
    if agent in ('codex', 'commandcode'):
        raise NativeProfileError('This agent supports a read-only handoff only; apply is unavailable.')
    data_dir = _canonical_project(data_dir)
    checked_group = _validated_group(group)
    with mutation_lock(data_dir / 'native-profiles'):
        plan = preview_native(project, agent, off, on)
        if not isinstance(plan_id, str) or not secrets.compare_digest(plan['plan_id'], plan_id):
            raise NativeProfileError('Native settings plan is stale.')
        if plan['status'] == 'no-op':
            return {'status': 'no-op', 'plan_id': plan_id}
        off_names, on_flags = _normalise_names(agent, off, on)
        handle = _open_target(Path(plan['project']), agent, create=True)
        try:
            fd, name = handle['fd'], _TARGETS[agent][1]
            before, mode, pre_file = _verify_before(plan, fd, name)
            after = _after_for_plan(plan, before, agent, off_names, on_flags)
            backup_id = secrets.token_hex(16)
            record = _new_record(plan, agent, mode, before, pre_file,
                                 handle['created_folder'], checked_group)
            _apply_record(fd, name, plan, data_dir, record, backup_id, after, mode)
            _confirm_folder(handle, Path(plan['project']), backup_id)
            return {'status': 'applied', 'backup_id': backup_id, 'plan_id': plan_id}
        except Exception as exc:
            _cleanup_failed_apply(handle, exc)
            raise
        finally:
            _close_target(handle)


def _read_backup_bytes(backup_id: str, data_dir: Path) -> tuple[bytes, int]:
    backups = _backup_dir(data_dir)
    try:
        raw_fd = os.open(backup_id + '.json',
                         os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0), dir_fd=backups)
        try:
            info = os.fstat(raw_fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                    or info.st_size > MAX_BACKUP_BYTES):
                raise NativeProfileError('Unsafe backup record.')
            with os.fdopen(raw_fd, 'rb', closefd=False) as stream:
                raw = stream.read(MAX_BACKUP_BYTES + 1)
        finally:
            os.close(raw_fd)
    finally:
        os.close(backups)
    if len(raw) > MAX_BACKUP_BYTES:
        raise NativeProfileError('Unsafe backup record.')
    return raw, info.st_mtime_ns


def _update_record(data_dir: Path, backup_id: str, record: dict) -> None:
    payload = _record_payload(record)
    backups = _backup_dir(data_dir)
    temporary = '.record-' + secrets.token_hex(16)
    try:
        _write_new(backups, temporary, payload, 0o600)
        os.replace(temporary, backup_id + '.json', src_dir_fd=backups, dst_dir_fd=backups)
        os.fsync(backups)
    finally:
        try:
            os.unlink(temporary, dir_fd=backups)
        except FileNotFoundError:
            pass
        os.close(backups)


def _valid_hash(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(char in '0123456789abcdef' for char in value)


def _valid_mode(value: object) -> bool:
    return value is None or (type(value) is int and 0 <= value <= 0o7777)


def _valid_revision(value: object) -> bool:
    return (isinstance(value, list) and len(value) == 3
            and all(type(part) is int for part in value))


def _valid_post_file(value: object) -> bool:
    return value is None or (isinstance(value, list) and len(value) == 3
                             and all(type(part) is int for part in value))


def _valid_file_ref(value: object) -> bool:
    return value == _MISSING_REVISION or _valid_revision(value)


def _optional_file_refs(record: dict) -> dict | None:
    refs = {}
    for key in ('pre_file', 'undone_file'):
        if key in record:
            if not _valid_file_ref(record[key]):
                return None
            refs[key] = record[key]
        else:
            refs[key] = None
    return refs


def _revision_key(value: object) -> object:
    if isinstance(value, list):
        return tuple(value)
    return value


def _later_transitions(record: dict, records: Sequence[dict]) -> list[tuple[object, object]]:
    project, agent = str(record.get('project')), record.get('agent')
    own_id, own_mtime = record.get('backup_id'), record.get('mtime_ns', 0)
    transitions = []
    for other in records:
        if not isinstance(other, dict) or other.get('backup_id') == own_id:
            continue
        if other.get('project') != project or other.get('agent') != agent:
            continue
        pre, undone = other.get('pre_file'), other.get('undone_file')
        if pre is None or undone is None or other.get('mtime_ns', 0) < own_mtime:
            continue
        transitions.append((_revision_key(pre), _revision_key(undone)))
    return transitions


def _revision_chain_reaches(record: dict, records: Sequence[dict], current_revision: object) -> bool:
    start, goal = _revision_key(record.get('post_file')), _revision_key(current_revision)
    if start == goal:
        return True
    transitions = _later_transitions(record, records)
    frontier, seen = {start}, {start}
    for _step in range(MAX_UNDO_CHAIN):
        following = set()
        for pre, undone in transitions:
            if pre in frontier and undone not in seen:
                if undone == goal:
                    return True
                seen.add(undone)
                following.add(undone)
        if not following:
            return False
        frontier = following
    return False


def matches_current_file(record: dict, records: Sequence[dict], current_revision: object) -> bool:
    """True when the current revision is the record's post file or an undone chain."""
    expected = record.get('post_file')
    if expected is None:
        return True
    if current_revision == expected:
        return True
    if current_revision is None:
        return False
    return _revision_chain_reaches(record, records, current_revision)


def _undo_state(record: object) -> str | None:
    if not isinstance(record, dict):
        return None
    if record.get('version') != 1:
        return None
    state = record.get('state')
    if state not in ('applied', 'recorded'):
        return None
    if record.get('agent') not in _TARGETS:
        return None
    return state


def _decode_preimage(record: dict) -> bytes | None:
    preimage = record['preimage']
    if preimage is not None and not isinstance(preimage, str):
        raise ValueError()
    before = None if preimage is None else base64.b64decode(preimage, validate=True)
    if _digest(before) != record.get('pre_hash'):
        raise ValueError()
    if before is not None and len(before) > MAX_CONFIG_BYTES:
        raise ValueError()
    return before


def _valid_undo_mode(before: bytes | None, mode: object) -> bool:
    if before is None:
        return mode is None
    return type(mode) is int and 0 <= mode <= 0o7777


def _valid_undo_post(state: str, post_file: object) -> bool:
    if state == 'recorded' and not isinstance(post_file, list):
        return False
    return _valid_post_file(post_file)


def _valid_post_meta(post_hash: object, project: object) -> bool:
    return _valid_hash(post_hash) and isinstance(project, str)


def _validated_undo(record: object) -> dict:
    state = _undo_state(record)
    if state is None or not isinstance(record, dict):
        raise ValueError()
    before = _decode_preimage(record)
    if not _valid_undo_mode(before, record.get('mode')):
        raise ValueError()
    created_folder = record.get('created_folder', False)
    if type(created_folder) is not bool or (created_folder and before is not None):
        raise ValueError()
    if 'group' in record and _validated_group(record['group']) is None:
        raise ValueError()
    post_hash, project = record.get('post_hash'), record.get('project')
    if not _valid_post_meta(post_hash, project):
        raise ValueError()
    post_file = record.get('post_file') if state == 'recorded' else None
    if not _valid_undo_post(state, post_file):
        raise ValueError()
    refs = _optional_file_refs(record)
    if refs is None:
        raise ValueError()
    return {'agent': record['agent'], 'before': before, 'mode': record.get('mode'),
            'created_folder': created_folder, 'project': _canonical_project(str(project)),
            'post_hash': post_hash, 'post_file': post_file,
            'pre_file': refs['pre_file'], 'undone_file': refs['undone_file']}


def _parse_undo_record(raw: bytes) -> tuple[dict, dict]:
    try:
        raw_record = json.loads(raw, object_pairs_hook=unique_object)
        return raw_record, _validated_undo(raw_record)
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise NativeProfileError('Invalid backup record.') from exc


def change_preimage(data_dir: Path, backup_id: str) -> tuple[bytes | None, int | None]:
    """The settings file as it was before one change: its bytes (None when it did not exist) and mode.

    Raises ``NativeProfileError`` when the change record is missing or unreadable.
    """
    try:
        raw, _mtime = _read_backup_bytes(backup_id, data_dir)
    except OSError as exc:
        raise NativeProfileError('The change record can’t be read.') from exc
    _raw_record, parsed = _parse_undo_record(raw)
    return parsed['before'], parsed['mode']


def _later_change_pending(record: dict, records: Sequence[dict]) -> bool:
    expected = _revision_key(record.get('post_file'))
    project, agent = str(record.get('project')), record.get('agent')
    own_id, own_mtime = record.get('backup_id'), record.get('mtime_ns', 0)
    for other in records:
        if not isinstance(other, dict) or other.get('backup_id') == own_id:
            continue
        if other.get('project') != project or other.get('agent') != agent:
            continue
        if other.get('mtime_ns', 0) < own_mtime:
            continue
        if other.get('undone_file') is None and _revision_key(other.get('pre_file')) == expected:
            return True
    return False


def _accepted_revision(record: dict, current_info: os.stat_result | None,
                       data_dir: Path, backup_id: str, mtime_ns: int) -> list[int] | None:
    current = file_revision(current_info)
    if current is None:
        raise NativeProfileError('Settings file was replaced; undo refused.')
    lookup = {**record, 'backup_id': backup_id, 'mtime_ns': mtime_ns}
    records = change_records(data_dir)
    if _revision_chain_reaches(lookup, records, current):
        return current
    if _later_change_pending(lookup, records):
        raise NativeProfileError('A later change is still on record; undo refused. Undo the later change first.')
    raise NativeProfileError('Settings file was replaced; undo refused.')


def _current_undo_state(handle: dict, record: dict, data_dir: Path,
                        backup_id: str, mtime_ns: int) -> tuple[os.stat_result | None, list[int] | None]:
    fd = handle['fd']
    name = _TARGETS[record['agent']][1]
    if fd is None:
        current, current_info = None, None
    else:
        current, current_info = _read_snapshot(fd, name)
    current_mode = None if current_info is None else stat.S_IMODE(current_info.st_mode)
    expected_mode = record['mode'] if record['mode'] is not None else 0o600
    if _digest(current) != record['post_hash'] or current_mode != expected_mode:
        raise NativeProfileError('Settings changed after apply; undo refused.')
    if record['post_file'] is None:
        accepted = None
    elif file_revision(current_info) == record['post_file']:
        accepted = record['post_file']
    else:
        accepted = _accepted_revision(record, current_info, data_dir, backup_id, mtime_ns)
    return current_info, accepted


def _undo_remove(handle: dict, record: dict, current_info: os.stat_result | None,
                 accepted_revision: list[int] | None) -> None:
    fd = handle['fd']
    name = _TARGETS[record['agent']][1]
    if fd is None:
        raise NativeProfileError('Settings changed after apply; undo refused.')
    check, checked_info = _read_snapshot(fd, name)
    checked_mode = None if checked_info is None else stat.S_IMODE(checked_info.st_mode)
    current_mode = None if current_info is None else stat.S_IMODE(current_info.st_mode)
    if _digest(check) != record['post_hash'] or checked_mode != current_mode:
        raise NativeProfileError('Settings changed after apply; undo refused.')
    if accepted_revision is not None and file_revision(checked_info) != accepted_revision:
        raise NativeProfileError('Settings file was replaced; undo refused.')
    os.unlink(name, dir_fd=fd)
    os.fsync(fd)
    handle['created_folder'] = record['created_folder']


def _undo_restore(handle: dict, record: dict, current_info: os.stat_result | None,
                  accepted_revision: list[int] | None) -> None:
    fd = handle['fd']
    if fd is None:
        raise NativeProfileError('Settings changed after apply; undo refused.')
    current_mode = None if current_info is None else stat.S_IMODE(current_info.st_mode)
    _replace(fd, _TARGETS[record['agent']][1], record['before'], record['mode'],
             record['post_hash'], current_mode, expected_file=accepted_revision)


def _restored_reference(handle: dict, record: dict, backup_id: str) -> object:
    if record['before'] is None:
        return _MISSING_REVISION
    _, info = _read_snapshot(handle['fd'], _TARGETS[record['agent']][1])
    reference = file_revision(info)
    if reference is None:
        raise _uncertain_write(backup_id)
    return reference


def _save_undo_record(data_dir: Path, backup_id: str, raw_record: dict,
                      restored_ref: object) -> None:
    try:
        _update_record(data_dir, backup_id, {**raw_record, 'undone_file': restored_ref})
    except (OSError, NativeProfileError) as exc:
        raise NativeProfileError(
            f'Sneck changed the settings file, but could not update backup {backup_id}. '
            'Check it before undoing earlier changes.') from exc


def _remove_undo_folder(handle: dict, record: dict) -> None:
    if record['before'] is None:
        _remove_folder_if_empty(handle)


def undo_native(backup_id: str, data_dir: Path) -> dict:
    if not isinstance(backup_id, str) or len(backup_id) != 32 or any(c not in '0123456789abcdef' for c in backup_id):
        raise NativeProfileError('Invalid backup id.')
    data_dir = _canonical_project(data_dir)
    with mutation_lock(data_dir / 'native-profiles'):
        raw, mtime_ns = _read_backup_bytes(backup_id, data_dir)
        raw_record, record = _parse_undo_record(raw)
        handle = _open_target(record['project'], record['agent'], create=False)
        try:
            current_info, accepted = _current_undo_state(
                handle, record, data_dir, backup_id, mtime_ns)
            if record['before'] is None:
                _undo_remove(handle, record, current_info, accepted)
            else:
                _undo_restore(handle, record, current_info, accepted)
            _confirm_folder(handle, record['project'], backup_id)
            restored_ref = _restored_reference(handle, record, backup_id)
            _save_undo_record(data_dir, backup_id, raw_record, restored_ref)
            _remove_undo_folder(handle, record)
            return {'status': 'undone', 'backup_id': backup_id}
        finally:
            _close_target(handle)
