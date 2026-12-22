"""Project skill-set preview, apply, undo and last-change state.

Settings observation and project validation live in ``project_sets.py``.
Nothing here writes skill files or user-level settings; native writes go
through ``native_profiles`` and keep group metadata in backup records.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import shlex
from collections.abc import Callable, Sequence
from pathlib import Path

from . import native_profiles, native_state, project_sets as settings
from .atomic_io import mutation_lock
from .clock import now_iso
from .errors import StoreError
from .names import validate_skill_name
from .native_profiles import NativeProfileError, apply_native, preview_native, undo_native
from .report_text import bounded_text
from .tokens import estimate

ProjectSetError = settings.ProjectSetError
MAX_KEEP = 10_000
MAX_AGENTS = 32
PAUSE_KIND = 'pause'
CODEX_COMMAND_LIMIT = 100_000
_CODEX_WINDOWS_LIMIT = 30_000
_CODEX_DESCRIPTION_CAP = 1024
_SAFE_COMMAND_CHARS = frozenset('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-./\\:')


def _label(agent: str) -> str:
    return native_profiles.agent_label(agent)


def _windows() -> bool:
    return os.name == 'nt'


def _shell_command(argv: list[str]) -> str:
    if not _windows():
        return shlex.join(argv)
    return ' '.join(_powershell_quote(part) for part in argv)


def _powershell_quote(part: str) -> str:
    safe = bool(part) and all(char in _SAFE_COMMAND_CHARS for char in part)
    return part if safe else "'" + part.replace("'", "''") + "'"


def _codex_command_limit() -> int:
    return _CODEX_WINDOWS_LIMIT if _windows() else CODEX_COMMAND_LIMIT


def _write_snippet(agent: str, turn_off: list[str], on_names: list[str]) -> str:
    fragment: dict[str, dict]
    if agent == 'claude-code':
        overrides = {name: 'off' for name in turn_off}
        overrides.update({name: 'on' for name in on_names})
        fragment = {'skillOverrides': overrides}
    elif agent == 'gemini':
        fragment = {'skills': {'disabled': sorted(turn_off)}}
    else:
        skill = {name: 'deny' for name in turn_off}
        skill.update({name: 'allow' for name in on_names})
        fragment = {'permission': {'skill': skill}}
    return json.dumps(fragment, indent=2, sort_keys=True)


def _entry_text(agent: str, name: str, entry: dict, codex_descriptions: bool) -> str:
    description = bounded_text(entry.get('description', ''), 100_000)
    if agent == 'claude-code':
        cap = native_state.DEFAULT_LISTING_MAX_DESC_CHARS
        text = description[:cap]
        return f'{bounded_text(name, 128)}: {text}' if text else bounded_text(name, 128)
    if codex_descriptions:
        text = description[:_CODEX_DESCRIPTION_CAP]
        return f'- {bounded_text(name, 128)}: {text}' if text else f'- {bounded_text(name, 128)}'
    return f'- {bounded_text(name, 128)}'


def _codex_descriptions_listed(home: Path) -> bool:
    try:
        observation = native_state.observe_codex_listing(home=home)
    except (OSError, ValueError):
        return False
    omit = observation.get('omit_skill_descriptions') if isinstance(observation, dict) else None
    if isinstance(omit, dict) and omit.get('status') == 'ok' and omit.get('value') is False:
        return True
    return False


def _saving_estimate(agent: str, ctx: dict, keep_set: set, still_off: set,
                     home: Path) -> dict | None:
    if agent not in ('claude-code', 'codex'):
        return None
    visible = ctx['visible'][agent]
    before_names = {name for name in visible
                    if name not in ctx['off_target'][agent]
                    and name not in ctx['off_other'][agent]}
    after_names = {name for name in visible if name in keep_set and name not in still_off}
    codex_descriptions = _codex_descriptions_listed(home) if agent == 'codex' else False
    tokens = {name: estimate(_entry_text(agent, name, visible[name], codex_descriptions))['tokens']
              for name in before_names | after_names}
    before = sum(tokens[name] for name in before_names)
    after = sum(tokens[name] for name in after_names)
    removed = before_names - after_names
    return {'tokens': sum(tokens[name] for name in removed), 'before': before,
            'after': after, 'counted': len(removed)}


def _reason_with_unknown(reason: str | None, ctx: dict, agent: str) -> str | None:
    if reason is None:
        return ctx['unknown'].get(agent)
    return reason


def _user_off_notes(agent: str, turn_on: list[str], other_off: set[str]) -> list[str]:
    if agent not in ('claude-code', 'opencode'):
        return []
    return [f'Your user settings turn {name} off. This project will turn it on.'
            for name in sorted(set(turn_on) & other_off)]


def _codex_row_details(agent: str, ctx: dict, keep_set: set, real_project: Path) -> dict:
    visible = ctx['visible'][agent]
    visible_names = set(visible)
    kept = visible_names & keep_set
    # Codex reads -c rules after config.toml rules, so the last one wins. Naming every
    # off skill keeps the command right even if config.toml changes later.
    complete_turn_off = sorted(visible_names - keep_set)
    other_off = ctx['off_other'][agent] & visible_names
    turn_off = sorted(set(complete_turn_off) - other_off)
    lower_kept = sorted(kept & other_off)
    notes = settings.agent_row_notes(agent, ctx)
    status = 'no-change'
    reason = None
    command = None
    still_off: list[str] = []
    turn_on: list[str] = []
    engine_args: dict = {'off': [], 'on': [], 'plan_id': None}
    if turn_off or lower_kept:
        try:
            plan = preview_native(real_project, agent, complete_turn_off, lower_kept)
        except NativeProfileError as exc:
            status, reason = 'blocked', settings.plain_blocked_reason(exc)
        else:
            command = _shell_command(plan['argv'])
            limit = _codex_command_limit()
            size = len(command.encode('utf-8'))
            if size > limit:
                status = 'blocked'
                reason = (f'The launch command needs {size:,} bytes, over the '
                          f'{limit:,} byte limit. Keep fewer skills or use the manual steps.')
                command = None
                still_off = lower_kept
            else:
                status = 'manual-step'
                turn_on = lower_kept
                engine_args = {'off': complete_turn_off, 'on': lower_kept, 'plan_id': plan['plan_id']}
    reason = _reason_with_unknown(reason, ctx, agent)
    stay_on = sorted(kept - set(turn_on) - set(still_off))
    public = {
        'id': agent, 'name': _label(agent), 'mode': 'launch', 'status': status,
        'reason': reason, 'file': None, 'creates_file': False, 'creates_folder': False,
        'turn_off': turn_off, 'turn_on': turn_on, 'stay_on': stay_on, 'still_off': still_off,
        'diff': '', 'diff_note': None, 'command': command, 'snippet': None,
        'saving': None if status == 'blocked' else _saving_estimate(
            agent, ctx, keep_set, set(still_off), settings.paths.home_dir()),
        'notes': notes,
    }
    return {'public': public, 'engine': engine_args}


def _manual_row_details(agent: str, ctx: dict, keep_set: set, real_project: Path) -> dict:
    visible = ctx['visible'][agent]
    visible_names = set(visible)
    kept = visible_names & keep_set
    complete_turn_off = sorted(visible_names - keep_set)
    target_off = ctx['off_target'][agent] & visible_names
    other_off = ctx['off_other'][agent] & visible_names
    turn_off = sorted(set(complete_turn_off) - target_off)
    still_off = sorted(kept & other_off)
    turn_on = sorted((kept & target_off) - set(still_off))
    stay_on = sorted(kept - set(turn_on) - set(still_off))
    needed = bool(turn_off or (kept & target_off))
    status = 'manual-step' if needed else 'no-change'
    snippet = json.dumps({'disabledSkills': complete_turn_off},
                         indent=2, sort_keys=True) if needed else None
    public = {
        'id': agent, 'name': _label(agent), 'mode': 'manual', 'status': status,
        'reason': ctx['unknown'].get(agent), 'file': settings.agent_file(agent, real_project),
        'creates_file': False, 'creates_folder': False, 'turn_off': turn_off,
        'turn_on': turn_on, 'stay_on': stay_on, 'still_off': still_off,
        'diff': '', 'diff_note': None, 'command': None, 'snippet': snippet,
        'saving': None, 'notes': settings.agent_row_notes(agent, ctx),
    }
    return {'public': public, 'engine': {'off': [], 'on': [], 'plan_id': None}}


def _write_blocked(agent: str, real_project: Path, writable: bool,
                   write_reason: str | None) -> tuple[str, str | None, bool]:
    if not writable:
        return 'blocked', write_reason or "This folder can’t be changed.", True
    if not native_profiles.writes_supported():
        return ('blocked', "Sneck can’t change project settings safely on this platform, such as "
                           "Windows. Use the snippet by hand.", True)
    try:
        native_profiles.inspect_native(real_project, agent)
    except NativeProfileError as exc:
        return 'blocked', settings.plain_blocked_reason(exc), True
    return 'ok', None, False


def _write_engine_plan(agent: str, real_project: Path, turn_off: list[str],
                       on_spec: list[tuple[str, bool]]) -> tuple[dict | None, str | None, bool]:
    if not turn_off and not on_spec:
        return None, None, False
    try:
        return preview_native(real_project, agent, turn_off, on_spec), None, False
    except NativeProfileError as exc:
        return None, settings.plain_blocked_reason(exc), True


def _write_outcome_sets(agent: str, kept: set[str], other_off: set[str],
                        target_off: set[str], engine_plan: dict | None,
                        blocked: bool) -> tuple[set[str], list[str], list[str]]:
    kept_target_off = kept & target_off
    if blocked or engine_plan is None:
        still = set(kept & other_off)
        stay_on = sorted(kept - still - kept_target_off)
        return still, [], stay_on
    engine_still = set(engine_plan.get('still_off', [])) & kept
    engine_turned = set(engine_plan.get('turned_on', [])) & kept
    if agent == 'gemini':
        still = set(kept & other_off)
        turn_on = sorted((engine_turned - still) & kept)
        stay_on = sorted(kept - set(turn_on) - still - kept_target_off)
    else:
        still = engine_still
        turn_on = sorted(engine_turned - still)
        stay_on = sorted(kept - set(turn_on) - still - (kept_target_off - engine_turned))
    return still, turn_on, stay_on


def _write_plan_status(agent: str, real_project: Path, turn_off: list[str],
                       on_spec: list[tuple[str, bool]], writable: bool,
                       write_reason: str | None) -> tuple[str, str | None, bool, dict | None]:
    status, reason, blocked = _write_blocked(agent, real_project, writable, write_reason)
    if blocked:
        return status, reason, True, None
    engine_plan, reason, blocked = _write_engine_plan(agent, real_project, turn_off, on_spec)
    if blocked:
        return 'blocked', reason, True, None
    if engine_plan is not None and engine_plan['status'] == 'will-change':
        return 'will-change', reason, False, engine_plan
    return 'no-change', reason, False, engine_plan


def _write_row_details(agent: str, ctx: dict, keep_set: set, real_project: Path,
                       writable: bool, write_reason: str | None) -> dict:
    visible = ctx['visible'][agent]
    visible_names = set(visible)
    kept = visible_names & keep_set
    complete_turn_off = sorted(visible_names - keep_set)
    target_off = ctx['off_target'][agent] & visible_names
    other_off = ctx['off_other'][agent] & visible_names
    turn_off = sorted(set(complete_turn_off) - target_off)
    on_names = sorted((kept & target_off) | (kept & other_off))
    on_spec = [(name, name in other_off) for name in on_names]
    status, reason, blocked, engine_plan = _write_plan_status(
        agent, real_project, complete_turn_off, on_spec, writable, write_reason)
    reason = _reason_with_unknown(reason, ctx, agent)
    still, turn_on, stay_on = _write_outcome_sets(
        agent, kept, other_off, target_off, engine_plan, blocked)
    snippet = _write_snippet(agent, complete_turn_off, on_names) if blocked else None
    saving = None if blocked else _saving_estimate(agent, ctx, keep_set, still,
                                                   settings.paths.home_dir())
    diff = engine_plan.get('diff', '') if engine_plan else ''
    diff_note = engine_plan.get('diff_note') if engine_plan else None
    notes = settings.agent_row_notes(agent, ctx) + _user_off_notes(agent, turn_on, other_off)
    public = {
        'id': agent, 'name': _label(agent), 'mode': 'write', 'status': status,
        'reason': reason, 'file': settings.agent_file(agent, real_project),
        'creates_file': bool(engine_plan.get('creates_file')) if engine_plan else False,
        'creates_folder': bool(engine_plan.get('creates_folder')) if engine_plan else False,
        'turn_off': turn_off, 'turn_on': turn_on, 'stay_on': stay_on,
        'still_off': sorted(still), 'diff': diff if not blocked else '',
        'diff_note': diff_note if not blocked else None,
        'command': None, 'snippet': snippet, 'saving': saving, 'notes': notes,
    }
    engine_args = {'off': complete_turn_off if engine_plan is not None else [],
                   'on': on_spec if engine_plan is not None else [],
                   'plan_id': engine_plan['plan_id'] if engine_plan is not None else None}
    return {'public': public, 'engine': engine_args}


def _unsupported_row_details(agent: str) -> dict:
    public: dict = {
        'id': agent, 'name': _label(agent), 'mode': 'unsupported', 'status': 'blocked',
        'reason': f'Sneck knows no documented project setting for {_label(agent)}.',
        'file': None, 'creates_file': False, 'creates_folder': False,
        'turn_off': [], 'turn_on': [], 'stay_on': [], 'still_off': [],
        'diff': '', 'diff_note': None, 'command': None, 'snippet': None,
        'saving': None, 'notes': [],
    }
    return {'public': public, 'engine': {'off': [], 'on': [], 'plan_id': None}}


def _preview_agent(agent: str, ctx: dict, keep_set: set, real_project: Path,
                   writable: bool, write_reason: str | None) -> dict:
    mode = settings.MODE.get(agent, 'unsupported')
    if mode == 'unsupported':
        return _unsupported_row_details(agent)
    if mode == 'launch':
        return _codex_row_details(agent, ctx, keep_set, real_project)
    if mode == 'manual':
        return _manual_row_details(agent, ctx, keep_set, real_project)
    return _write_row_details(agent, ctx, keep_set, real_project, writable, write_reason)


def _fingerprint(agent: str, public: dict, engine: dict) -> str:
    payload = {'agent': agent, 'status': public['status'],
               'engine_plan': engine.get('plan_id'), 'public': public}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'),
                                     default=str).encode()).hexdigest()


def _combined_plan_id(real_project: Path, keep: list[str], agent_entries: list[dict]) -> str:
    payload = {'project': str(real_project), 'keep': sorted(keep),
               'agents': [{'id': entry['id'], 'plan_id': entry['plan_id'],
                           'status': entry['status']} for entry in agent_entries]}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _parse_body(data: object, expected: set[str]) -> dict:
    if not isinstance(data, dict):
        raise StoreError('request body must be a JSON object')
    unknown = sorted(set(data) - expected)
    if unknown:
        raise StoreError(f'unknown field: {unknown[0]}')
    missing = sorted(expected - set(data))
    if missing:
        raise StoreError(f'missing field: {missing[0]}')
    return data


def _parse_keep(value: object) -> list[str]:
    if not isinstance(value, list):
        raise StoreError('keep must be a list of skill names')
    if len(value) > MAX_KEEP:
        raise StoreError(f'keep lists too many names (limit {MAX_KEEP:,}).')
    names = set()
    for item in value:
        if not isinstance(item, str):
            raise StoreError('keep names must be text')
        try:
            names.add(validate_skill_name(item))
        except ValueError:
            raise StoreError('keep names must be lowercase letters, digits and single hyphens') from None
    return sorted(names)


def _parse_agents(value: object, tracked: set[str]) -> list[str]:
    if not isinstance(value, list) or not value:
        raise StoreError('Choose at least one agent.')
    if len(value) > MAX_AGENTS:
        raise StoreError(f'agents lists too many agents (limit {MAX_AGENTS}).')
    if any(not isinstance(agent, str) for agent in value):
        raise StoreError('agent ids must be text')
    if len(set(value)) != len(value):
        raise StoreError('agents lists an agent twice')
    for agent in value:
        if agent not in settings.AGENT_ORDER:
            raise StoreError('unknown agent')
        if agent not in tracked:
            raise StoreError(f'{_label(agent)} is not tracked. Track it in What to track first.')
    wanted = set(value)
    return [agent for agent in settings.AGENT_ORDER if agent in wanted]


def parse_agents(value: object, tracked: set[str]) -> list[str]:
    """The chosen agents in the engine's order; raises ``StoreError`` for a bad list."""
    return _parse_agents(value, tracked)


def _resolve_action(data_dir: Path, data: object, *, apply: bool) -> dict:
    expected = {'project', 'keep', 'agents'} | ({'plan_id'} if apply else set())
    body = _parse_body(data, expected)
    resolved = settings.resolve_listed(data_dir, body['project'])
    settings.require_usable(resolved)
    keep = _parse_keep(body['keep'])
    agents = _parse_agents(body['agents'], resolved['tracked'])
    plan_id = None
    if apply:
        plan_id = body['plan_id']
        if not native_profiles.valid_plan_id(plan_id):
            raise StoreError('plan_id must be a 64-character hexadecimal hash')
    resolved.update({'body': body, 'keep': keep, 'agents': agents,
                     'requested_plan_id': plan_id})
    return resolved


def _compute_preview(resolved: dict) -> dict:
    agents = resolved['agents']
    ctx = settings.build_context(agents, resolved['real'])
    keep_set = set(resolved['keep'])
    public_agents = []
    engine_map = {}
    entries = []
    found_names: set[str] = set()
    for agent in agents:
        found_names.update(ctx['visible'][agent])
        details = _preview_agent(agent, ctx, keep_set, resolved['real'],
                                 resolved['writable'], resolved['write_reason'])
        public_agents.append(details['public'])
        engine_map[agent] = details['engine']
        entries.append({'id': agent, 'plan_id': _fingerprint(agent, details['public'], details['engine']),
                        'status': details['public']['status']})
    changes = any(row['status'] in ('will-change', 'manual-step') for row in public_agents)
    plan_id = _combined_plan_id(resolved['real'], resolved['keep'], entries)
    return {'project': resolved['project'], 'keep': list(resolved['keep']), 'plan_id': plan_id,
            'changes': changes, 'agents': public_agents,
            'missing': sorted(set(resolved['keep']) - found_names),
            '_engines': engine_map}


def _public_preview(internal: dict) -> dict:
    return {key: value for key, value in internal.items() if not key.startswith('_')}


def preview_project_skills(data_dir: Path, data: dict) -> dict:
    resolved = _resolve_action(Path(data_dir), data, apply=False)
    return _public_preview(_compute_preview(resolved))


def _records_or_read(data_dir: Path, records: list[dict] | None) -> list[dict]:
    return native_profiles.change_records(data_dir) if records is None else records


def _new_group(group_record: dict) -> dict:
    return {'id': group_record['id'], 'at': group_record['at'], 'kind': group_record.get('kind'),
            'planned': group_record['agents'], 'records': {}}


def _project_groups(data_dir: Path, project_real: Path,
                    records: list[dict] | None = None) -> tuple[dict[str, dict], list[dict]]:
    records = _records_or_read(data_dir, records)
    groups: dict[str, dict] = {}
    for record in records:
        group_record = record.get('group')
        if group_record is None or record['project'] != str(project_real):
            continue
        group = groups.setdefault(group_record['id'], _new_group(group_record))
        existing = group['records'].get(record['agent'])
        if existing is None or record['mtime_ns'] >= existing['mtime_ns']:
            group['records'][record['agent']] = record
    return groups, records


def _cached_target(agent: str, project_real: Path, cache: dict | None) -> dict:
    if cache is not None and agent in cache:
        return cache[agent]
    current = native_profiles.current_target(project_real, agent)
    if cache is not None:
        cache[agent] = current
    return current


def _was_undone_elsewhere(record: dict, current: dict) -> bool:
    return record.get('undone_file') is not None and current['digest'] != record['post_hash']


def _record_state(record: dict, project_real: Path, records: Sequence[dict] = (),
                  cache: dict | None = None) -> str:
    current = _cached_target(record['agent'], project_real, cache)
    if current['state'] == 'unsafe':
        return 'changed-since'
    post_mode = record['mode'] if record['mode'] is not None else 0o600
    if (current['digest'] == record['post_hash'] and current['mode'] == post_mode
            and native_profiles.matches_current_file(record, records, current['revision'])):
        return 'applied'
    if current['digest'] == record['pre_hash'] and current['mode'] == record['mode']:
        return 'not-applied'
    if _was_undone_elsewhere(record, current):
        return 'not-applied'
    return 'changed-since'


def _state_reason(state: str) -> str | None:
    if state == 'changed-since':
        return 'The settings file changed after Sneck wrote it.'
    return None


def _undo_failure_reason(exc: BaseException) -> str:
    if isinstance(exc, native_profiles.UncertainWriteError):
        return 'Sneck could not confirm the settings folder. The result is uncertain.'
    return 'The settings file changed after Sneck wrote it.'


def _group_rows(group: dict, project_real: Path, records: Sequence[dict] = (),
                cache: dict | None = None) -> tuple[list[dict], bool]:
    rows = []
    reason: str | None
    complete = True
    for agent in group['planned']:
        record = group['records'].get(agent)
        if record is None:
            complete = False
            state = 'not-applied'
            reason = "Sneck didn’t record a change for this agent."
        else:
            state = _record_state(record, project_real, records, cache)
            reason = _state_reason(state) or ("Sneck didn’t change this agent."
                                              if state == 'not-applied' else None)
        rows.append({'id': agent, 'name': _label(agent), 'state': state,
                     'reason': reason, '_record': record})
    return rows, complete


def _newest_first(groups: dict[str, dict]) -> list[dict]:
    return sorted(groups.values(), key=lambda group: (
        group['at'], max((record['mtime_ns'] for record in group['records'].values()), default=0),
        group['id']), reverse=True)


def last_change(data_dir: Path, project_real: Path) -> dict | None:
    """Newest group with a row still applied or changed since.

    Reads at most MAX_CHANGE_RECORDS backup records (32 MiB total) and each
    agent's current settings at most once.
    """
    groups, records = _project_groups(data_dir, project_real)
    cache: dict = {}
    for group in _newest_first(groups):
        rows, complete = _group_rows(group, project_real, records, cache)
        states = [row['state'] for row in rows]
        if not states or all(state == 'not-applied' for state in states):
            continue
        return {'id': group['id'], 'at': group['at'], 'kind': group['kind'],
                'agents': [{'id': row['id'], 'name': row['name'],
                            'state': row['state'], 'reason': row['reason']} for row in rows],
                'complete': complete,
                'can_undo': any(state == 'applied' for state in states)}
    return None


def live_pause(data_dir: Path, project_real: Path,
               records: list[dict] | None = None) -> dict | None:
    """The newest pause group of one project that still has a row applied.

    The answer comes from the settings files as they are now, never from a
    saved flag. ``rows`` keep the change record under ``_record``.
    """
    groups, records = _project_groups(data_dir, project_real, records)
    cache: dict = {}
    for group in _newest_first(groups):
        if group['kind'] != PAUSE_KIND:
            continue
        rows, complete = _group_rows(group, project_real, records, cache)
        if any(row['state'] == 'applied' for row in rows):
            return {'id': group['id'], 'at': group['at'], 'rows': rows, 'complete': complete}
    return None


def group_of(data_dir: Path, project_real: Path, change_id: str) -> dict | None:
    """One change group with its rows, or None when the project has no such group."""
    groups, records = _project_groups(data_dir, project_real)
    group = groups.get(change_id)
    if group is None:
        return None
    rows, complete = _group_rows(group, project_real, records, {})
    return {'id': group['id'], 'at': group['at'], 'kind': group['kind'], 'rows': rows,
            'complete': complete}


def _ordered_attempts(planned: list[str], failed_agent: str | None) -> list[str]:
    if failed_agent is None or failed_agent not in planned:
        return list(planned)
    index = planned.index(failed_agent)
    return planned[:index + 1]


def _join_names(agents: list[str]) -> str:
    labels = [_label(agent) for agent in agents]
    if len(labels) <= 1:
        return ''.join(labels)
    return ', '.join(labels[:-1]) + ' and ' + labels[-1]


def _unchanged_text(agents: list[str]) -> str:
    names = _join_names(agents)
    return f'{names} was not changed.' if len(agents) == 1 else f'{names} were not changed.'


def _not_confirmed_text(agents: list[str]) -> str:
    names = _join_names(agents)
    return (f'Sneck could not confirm whether {names} was restored.' if len(agents) == 1
            else f'Sneck could not confirm whether {names} were restored.')


def _apply_failure_message(restored: list[str], unchanged: list[str],
                           not_confirmed: list[str], not_restored: list[str]) -> str:
    parts = ['The change failed.']
    if restored:
        parts.append(f'Sneck restored {_join_names(restored)}.')
    if unchanged:
        parts.append(_unchanged_text(unchanged))
    if not_confirmed:
        parts.append(_not_confirmed_text(not_confirmed))
    if not_restored:
        parts.append(f'Sneck could not restore {_join_names(not_restored)}.')
    return ' '.join(parts)


def _record_backup_id(record: dict | None) -> str | None:
    return record['backup_id'] if record else None


def _rollback_failed_apply(data_dir: Path, project_real: Path, group_id: str,
                           attempted: list[str], saved: dict[str, str]) -> tuple[list[str], list[str], list[str], list[str]]:
    groups, records = _project_groups(data_dir, project_real)
    group = groups.get(group_id)
    restored: list[str] = []
    unchanged: list[str] = []
    not_confirmed: list[str] = []
    not_restored: list[str] = []
    cache: dict = {}
    for agent in reversed(attempted):
        record = group['records'].get(agent) if group is not None else None
        backup_id = saved.get(agent) or _record_backup_id(record)
        if record is not None:
            state = _record_state(record, project_real, records, cache)
            if state == 'not-applied':
                unchanged.append(agent)
                continue
            if state == 'changed-since':
                not_restored.append(agent)
                continue
        if backup_id is None:
            unchanged.append(agent)
            continue
        try:
            undo_native(backup_id, data_dir)
        except native_profiles.UncertainWriteError:
            not_confirmed.append(agent)
        except (NativeProfileError, OSError):
            not_restored.append(agent)
        else:
            restored.append(agent)
    return restored, unchanged, not_confirmed, not_restored


def _initial_apply_states(public_agents: list[dict]) -> dict[str, str]:
    states: dict[str, str] = {}
    for row in public_agents:
        if row['status'] == 'no-change':
            states[row['id']] = 'unchanged'
        elif row['status'] == 'manual-step':
            states[row['id']] = 'manual-step'
        elif row['status'] == 'blocked':
            states[row['id']] = 'blocked'
        else:
            states[row['id']] = 'unchanged'
    return states


def _response_agents(public_agents: list[dict], states: dict[str, str]) -> list[dict]:
    return [{'id': row['id'], 'name': row['name'], 'state': states.get(row['id'], 'blocked')}
            for row in public_agents]


def _mark_uncertain(restored: list[str], unchanged: list[str], not_confirmed: list[str],
                    not_restored: list[str], exc: Exception, failed_agent: str | None) -> None:
    if not isinstance(exc, native_profiles.UncertainWriteError) or failed_agent is None:
        return
    for bucket in (unchanged, not_restored):
        if failed_agent in bucket:
            bucket.remove(failed_agent)
    if failed_agent not in restored and failed_agent not in not_confirmed:
        not_confirmed.append(failed_agent)


def _fail_apply(data_dir: Path, project_real: Path, group_id: str, planned: list[str],
                failed_agent: str | None, saved: dict[str, str], exc: Exception) -> None:
    attempted = _ordered_attempts(planned, failed_agent)
    restored, unchanged, not_confirmed, not_restored = _rollback_failed_apply(
        data_dir, project_real, group_id, attempted, saved)
    _mark_uncertain(restored, unchanged, not_confirmed, not_restored, exc, failed_agent)
    message = _apply_failure_message(restored, unchanged, not_confirmed, not_restored)
    unresolved = not_confirmed + not_restored
    extra = {'change_id': group_id} if unresolved else None
    raise ProjectSetError('apply_failed', message, status=409, extra=extra) from exc


def _apply_planned(data_dir: Path, project_real: Path, planned: list[str],
                   engines: dict[str, dict], group: dict, states: dict[str, str]) -> dict[str, str]:
    saved: dict[str, str] = {}
    failed_agent = None
    try:
        for agent in planned:
            failed_agent = agent
            engine = engines[agent]
            result = apply_native(project_real, agent, engine['off'], engine['plan_id'],
                                  data_dir, on=engine['on'], group=group)
            if result.get('status') == 'applied':
                saved[agent] = result['backup_id']
                states[agent] = 'changed'
            else:
                states[agent] = 'unchanged'
    except Exception as exc:
        _fail_apply(data_dir, project_real, group['id'], planned, failed_agent, saved, exc)
    return saved


def _run_guard(guard: Callable[[Path], None] | None, real: Path) -> None:
    if guard is not None:
        guard(real)


def _group_metadata(group_id: str, planned: list[str], kind: str | None) -> dict:
    group = {'id': group_id, 'agents': planned, 'at': now_iso()}
    if kind is not None:
        group['kind'] = kind
    return group


def _check_group_id(group_id: str | None) -> None:
    if group_id is not None and not native_profiles.valid_change_id(group_id):
        raise StoreError('group_id must be 32 lowercase hexadecimal characters')


def _unused_group_id(data_dir: Path, real: Path, group_id: str | None) -> str:
    """A fresh group id, or the caller's own when it was never used."""
    if group_id is None:
        return secrets.token_hex(16)
    if group_id in _project_groups(data_dir, real)[0]:
        raise ProjectSetError('group_in_use', 'That change id was used before.', status=409)
    return group_id


def apply_project_skills(data_dir: Path, data: dict, *, kind: str | None = None,
                         guard: Callable[[Path], None] | None = None,
                         group_id: str | None = None) -> dict:
    """Apply a matching preview as one change group.

    ``kind`` tags the group record (for example ``pause``). ``guard`` runs inside
    the mutation lock, before the plan is compared, and refuses by raising.
    ``group_id`` lets a caller that saved the id first find its own change again
    after a crash; it must be 32 lowercase hexadecimal characters and unused.
    """
    _check_group_id(group_id)
    data_dir = Path(data_dir)
    first = _resolve_action(data_dir, data, apply=True)
    with mutation_lock(data_dir / 'native-profiles'):
        resolved = _resolve_action(data_dir, data, apply=True)
        _run_guard(guard, resolved['real'])
        internal = _compute_preview(resolved)
        if not secrets.compare_digest(internal['plan_id'], first['requested_plan_id']):
            raise ProjectSetError('stale_plan',
                                  'Something changed since the preview. Review the new preview and try again.',
                                  status=409)
        public_agents = internal['agents']
        planned = [row['id'] for row in public_agents if row['status'] == 'will-change']
        states = _initial_apply_states(public_agents)
        if not planned:
            return {'status': 'no-change', 'change_id': None,
                    'agents': _response_agents(public_agents, states)}
        group_id = _unused_group_id(data_dir, resolved['real'], group_id)
        group = _group_metadata(group_id, planned, kind)
        saved = _apply_planned(data_dir, resolved['real'], planned, internal['_engines'],
                               group, states)
        succeeded = bool(saved)
        return {'status': 'applied' if succeeded else 'no-change',
                'change_id': group_id if succeeded else None,
                'agents': _response_agents(public_agents, states)}


def undo_project_skills(data_dir: Path, data: dict) -> dict:
    data_dir = Path(data_dir)
    body = _parse_body(data, {'project', 'change_id'})
    change_id = body['change_id']
    if not native_profiles.valid_change_id(change_id):
        raise StoreError('change_id must be 32 lowercase hexadecimal characters')
    resolved = settings.resolve_listed(data_dir, body['project'])
    if resolved['status'] not in ('ok', 'missing'):
        raise ProjectSetError('project_unavailable',
                              resolved['reason'] or "This project folder can’t be used.")
    real = resolved['real']
    with mutation_lock(data_dir / 'native-profiles'):
        groups, records = _project_groups(data_dir, real)
        group = groups.get(change_id)
        if group is None:
            return {'status': 'nothing-to-undo', 'agents': []}
        rows = []
        restored = changed = 0
        cache: dict = {}
        for agent in group['planned']:
            record = group['records'].get(agent)
            if record is None:
                rows.append({'id': agent, 'name': _label(agent), 'state': 'not-applied',
                             'reason': "Sneck didn’t record a change for this agent."})
                continue
            state = _record_state(record, real, records, cache)
            if state == 'not-applied':
                rows.append({'id': agent, 'name': _label(agent), 'state': 'not-applied',
                             'reason': None})
            elif state == 'changed-since':
                changed += 1
                rows.append({'id': agent, 'name': _label(agent), 'state': 'changed-since',
                             'reason': _state_reason(state)})
            else:
                try:
                    undo_native(record['backup_id'], data_dir)
                except (NativeProfileError, OSError) as exc:
                    changed += 1
                    rows.append({'id': agent, 'name': _label(agent), 'state': 'changed-since',
                                 'reason': _undo_failure_reason(exc)})
                else:
                    restored += 1
                    rows.append({'id': agent, 'name': _label(agent), 'state': 'restored',
                                 'reason': None})
        if restored == 0:
            status = 'nothing-to-undo'
        elif changed:
            status = 'partly-undone'
        else:
            status = 'undone'
        return {'status': status, 'agents': rows}
