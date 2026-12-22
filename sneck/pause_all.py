"""Pause all skills in one project, and resume them exactly as they were.

Pausing is the Project skills engine (``project_plans``) with nothing kept: one
preview, one apply, one ordinary change group. The group record carries the
optional marker ``kind: "pause"``. Whether a project is paused is always read
from that record and the settings files as they are now; nothing here keeps a
flag that could go stale. Resume is the ordinary undo of the group, checked byte
for byte afterwards. When a settings file changed since (Claude Code rewrites it
when someone clicks "always allow"), Resume turns the skills back on in the file
as it is now through ``skill_recovery`` and keeps the other edit. A pause stays
listed while its skills are still off, even when every row changed.

This module never writes agent settings itself.
"""
from __future__ import annotations

from pathlib import Path

from . import native_profiles, problem_skill, project_plans, project_sets, skill_recovery
from .atomic_io import mutation_lock
from .errors import StoreError

ProjectSetError = project_sets.ProjectSetError
MAX_BODY_BYTES = problem_skill.MAX_BODY_BYTES
PLUGIN_NOTE = 'Plugin skills are not affected.'
SESSION_NOTE = 'Start a new session in each agent to see the change.'
_WRITE = tuple(agent for agent in project_sets.AGENT_ORDER if project_sets.MODE.get(agent) == 'write')


def _label(agent: str) -> str:
    return native_profiles.agent_label(agent)


def _join(agents: list[str]) -> str:
    labels = [_label(agent) for agent in agents]
    if len(labels) <= 1:
        return ''.join(labels)
    return ', '.join(labels[:-1]) + ' and ' + labels[-1]


def _skills(count: int) -> str:
    return f'{count} skill' if count == 1 else f'{count} skills'


def _refuse(code: str, message: str) -> ProjectSetError:
    return ProjectSetError(code, message, status=409)


def _fields(data: object, required: set[str]) -> dict:
    if not isinstance(data, dict):
        raise StoreError('request body must be a JSON object')
    unknown = sorted(set(data) - required)
    if unknown:
        raise StoreError(f'unknown field: {unknown[0]}')
    missing = sorted(required - set(data))
    if missing:
        raise StoreError(f'missing field: {missing[0]}')
    return data


# --------------------------------------------------------------------------
# What stands in the way
# --------------------------------------------------------------------------

def _blocker(data_dir: Path, real: Path, name: str) -> tuple[str, str] | None:
    """``(code, message)`` when a pause must not start now, else None.

    An open change from Project skills does not stand in the way: Resume undoes only
    the pause group, so the earlier choice and its own Undo are left as they were.
    """
    if problem_skill.has_session(data_dir):
        return ('search_open', 'A search for a problem skill is open. '
                'Stop it and put everything back first.')
    if skill_recovery.live_pause(data_dir, real) is not None:
        return 'already_paused', f'Skills are already paused in {name}. Resume them first.'
    return None


def _not_paused_reason(agent: str) -> str:
    label = _label(agent)
    mode = project_sets.MODE.get(agent, 'unsupported')
    if mode == 'launch':
        return f'{label} starts from a command you run yourself, so Sneck can’t pause it for you.'
    if mode == 'manual':
        return f'{label} needs a setting you paste by hand, so Sneck can’t pause it for you.'
    return f'Sneck knows no project setting for {label}, so it can’t pause it.'


def _split(agents: list[str]) -> tuple[list[str], list[dict]]:
    """The agents Sneck can write for, and the others named as not paused."""
    writable = [agent for agent in agents if agent in _WRITE]
    others = [{'id': agent, 'name': _label(agent), 'reason': _not_paused_reason(agent)}
              for agent in agents if agent not in _WRITE]
    return writable, others


def _no_agent_text() -> str:
    return (f'Sneck can’t pause any of the chosen agents for you. '
            f'It can pause {_join(list(_WRITE))}.')


def _verdict(ready: bool, code: str | None, message: str, count: int = 0,
             paused: list[dict] | None = None, not_paused: list[dict] | None = None) -> dict:
    return {'ready': ready, 'code': code, 'message': message, 'count': count,
            'agents': paused or [], 'not_paused': not_paused or []}


def _empty_preview(project: str, verdict: dict) -> dict:
    return {'project': project, 'keep': [], 'plan_id': None, 'changes': False,
            'agents': [], 'missing': [], 'pause': verdict}


def _row_not_paused(row: dict) -> dict:
    reason = row.get('reason')
    if reason is None and row['status'] == 'no-change':
        reason = f'Nothing is on for {row["name"]}.'
    return {'id': row['id'], 'name': row['name'],
            'reason': reason or f'Sneck can’t change {row["name"]} settings for you.'}


def _nothing_text(agents: list[str], name: str) -> str:
    return f'Nothing is on for {_join(agents)} in {name}, so there is nothing to pause.'


def _plan_verdict(plan: dict, writable: list[str], others: list[dict], name: str) -> dict:
    rows = plan['agents']
    going = [row for row in rows if row['status'] == 'will-change']
    held = [_row_not_paused(row) for row in rows if row['status'] != 'will-change']
    not_paused = others + held
    if not going:
        blocked = [row for row in rows if row['status'] == 'blocked']
        if blocked:
            return _verdict(False, 'cannot_pause', ' '.join(
                f'{row["name"]}: {row["reason"] or "Sneck can’t change its settings."}'
                for row in blocked), not_paused=not_paused)
        return _verdict(False, 'nothing_on', _nothing_text(writable, name), not_paused=not_paused)
    names = sorted({skill for row in going for skill in row['turn_off']})
    paused = [{'id': row['id'], 'name': row['name']} for row in going]
    message = (f'Turns off {_skills(len(names))} in {name} for '
               f'{_join([row["id"] for row in going])} until you resume. {PLUGIN_NOTE}')
    return _verdict(True, None, message, len(names), paused, not_paused)


def _request(data_dir: Path, data: object, extra: set[str]) -> tuple[dict, dict, list[str]]:
    body = _fields(data, {'project', 'agents'} | extra)
    resolved = project_sets.resolve_listed(data_dir, body['project'])
    project_sets.require_usable(resolved)
    agents = project_plans.parse_agents(body['agents'], resolved['tracked'])
    return body, resolved, agents


def preview(data_dir: Path, data: object) -> dict:
    """The ordinary preview with nothing kept, plus what a pause says about it."""
    data_dir = Path(data_dir)
    body, resolved, agents = _request(data_dir, data, set())
    name = project_sets.project_name(body['project'])
    writable, others = _split(agents)
    if not writable:
        return _empty_preview(body['project'], _verdict(
            False, 'no_agent', _no_agent_text(), not_paused=others))
    found = _blocker(data_dir, resolved['real'], name)
    if found is not None:
        return _empty_preview(body['project'], _verdict(False, found[0], found[1], not_paused=others))
    plan = project_plans.preview_project_skills(
        data_dir, {'project': body['project'], 'keep': [], 'agents': writable})
    return {**plan, 'pause': _plan_verdict(plan, writable, others, name)}


# --------------------------------------------------------------------------
# Pause
# --------------------------------------------------------------------------

def _guard(data_dir: Path, name: str):
    def check(real: Path) -> None:
        found = _blocker(data_dir, real, name)
        if found is not None:
            raise _refuse(*found)
    return check


def _paused_text(result: dict, name: str, writable: list[str]) -> str:
    changed = [row['id'] for row in result['agents'] if row['state'] == 'changed']
    return f'Paused. Skills are off in {name} for {_join(changed or writable)}. {SESSION_NOTE}'


def _write_pause(data_dir: Path, request: dict, name: str) -> dict:
    try:
        return project_plans.apply_project_skills(
            data_dir, request, kind=project_plans.PAUSE_KIND, guard=_guard(data_dir, name))
    except OSError as exc:
        code, text = skill_recovery.plain_os_error(exc)
        raise _refuse(code, text) from None


def apply(data_dir: Path, data: object) -> dict:
    """Apply a matching pause preview as one ordinary change group tagged ``pause``."""
    data_dir = Path(data_dir)
    body, _resolved, agents = _request(data_dir, data, {'plan_id'})
    name = project_sets.project_name(body['project'])
    writable, _others = _split(agents)
    if not writable:
        raise _refuse('no_agent', _no_agent_text())
    request = {'project': body['project'], 'keep': [], 'agents': writable,
               'plan_id': body['plan_id']}
    # The same lock order as the problem-skill search: its file, then the settings.
    with mutation_lock(problem_skill.session_path(data_dir)):
        result = _write_pause(data_dir, request, name)
    if result['status'] != 'applied':
        raise _refuse('nothing_on', _nothing_text(writable, name))
    return {'status': 'paused', 'change_id': result['change_id'], 'agents': result['agents'],
            'message': _paused_text(result, name, writable)}


# --------------------------------------------------------------------------
# What is paused now
# --------------------------------------------------------------------------

def _changed_agents(rows: list[dict]) -> list[str]:
    return [row['name'] for row in rows if row['state'] == 'changed-since']


def _counts(agents: list[str], real: Path) -> dict[str, int | None]:
    """Skills this project turns off per agent; None when Sneck can't tell."""
    if not agents:
        return {}
    try:
        ctx = project_sets.build_context(agents, real)
    except (OSError, ValueError, StoreError):
        return {agent: None for agent in agents}
    return {agent: None if ctx['unknown'].get(agent)
            else len(ctx['off_target'][agent] & set(ctx['visible'][agent]))
            for agent in agents}


KEPT_NOTE = ('Something else changed the settings file. Resume turns your skills back on '
             'and keeps that change.')


def _unknown_text(name: str) -> str:
    return (f'Sneck can’t tell which skills it turned off in {name}. '
            'Open Project skills to turn them on.')


def _agent_row(row: dict, counts: dict, status: dict) -> dict:
    if row['state'] == 'changed-since':
        off = (status['agents'].get(row['id']) or {}).get('off')
        return {'id': row['id'], 'name': row['name'], 'state': row['state'],
                'off': None if off is None else len(off)}
    return {'id': row['id'], 'name': row['name'], 'state': row['state'],
            'off': counts.get(row['id'])}


def _shown_rows(live: dict) -> list[dict]:
    """The rows of a live pause that still own skills (a superseded row is over and not listed)."""
    agents = live['status']['agents']
    return [row for row in live['rows'] if not (agents.get(row['id']) or {}).get('over')]


def _resume_facts(rows: list[dict], status: dict, name: str) -> dict:
    """Whether Resume works, why not, and the note about a file someone else changed."""
    changed = [row for row in rows if row['state'] == 'changed-since']
    unknown = [row for row in changed if (status['agents'].get(row['id']) or {}).get('start') is None]
    return {'can_resume': not unknown,
            'reason': _unknown_text(name) if unknown else None,
            'note': KEPT_NOTE if changed and not unknown else None}


def _entry(folder: str, real: Path, live: dict) -> dict:
    rows = _shown_rows(live)
    counts = _counts([row['id'] for row in rows if row['state'] == 'applied'], real)
    name = project_sets.project_name(folder)
    return {
        'project': folder, 'name': name, 'change_id': live['id'], 'since': live['at'],
        'agents': [_agent_row(row, counts, live['status']) for row in rows],
        **_resume_facts(rows, live['status'], name)}


def _pause_projects(records: list[dict]) -> set[str]:
    return {record['project'] for record in records
            if (record.get('group') or {}).get('kind') == project_plans.PAUSE_KIND}


def get_state(data_dir: Path) -> dict:
    """``{"paused": [...]}`` for every listed project that is paused right now.

    A project stays listed while its skills are still off, even when every settings
    file changed since. While a write is in flight the answer is ``busy`` instead of
    a half-done pause.
    """
    data_dir = Path(data_dir)
    records = native_profiles.change_records(data_dir)
    candidates = _pause_projects(records)
    if not candidates:
        return {'paused': []}
    lock = mutation_lock(data_dir / 'native-profiles')
    if not lock.acquire(blocking=False):
        return {'paused': [], 'busy': True}
    try:
        return {'paused': _paused_entries(data_dir, records, candidates)}
    finally:
        lock.release()


def _paused_entries(data_dir: Path, records: list[dict], candidates: set[str]) -> list[dict]:
    document, _state, _tracked = project_sets.tracking_state(data_dir)
    paused = []
    for folder in document['projects']['folders']:
        status, _reason, real = project_sets.project_status(folder, data_dir)
        live = None
        if status in ('ok', 'missing') and str(real) in candidates:
            live = skill_recovery.live_pause(data_dir, real, records)
        if live is not None:
            paused.append(_entry(folder, real, live))
    return paused


# --------------------------------------------------------------------------
# Resume
# --------------------------------------------------------------------------

def _unconfirmed() -> ProjectSetError:
    return _refuse('resume_unconfirmed', 'Sneck could not confirm that the settings are back '
                   'as they were. Review them in Project skills.')


def _put_back(real: Path, rows: list[dict]) -> bool:
    """True when every settings file Sneck changed is byte for byte what it was."""
    for row in rows:
        record = row['_record']
        now = native_profiles.current_target(real, row['id'])
        if (now['state'] == 'unsafe' or now['digest'] != record['pre_hash']
                or now['mode'] != record['mode']):
            return False
    return True


def _plan_resume(data_dir: Path, real: Path, group: dict | None, name: str) -> tuple[list, list, dict]:
    """``(rows to undo exactly, rows that need the file kept, status)``; refuses before any write."""
    if group is None or group['kind'] != project_plans.PAUSE_KIND:
        raise _refuse('not_paused', 'Skills are not paused by this change.')
    status = skill_recovery.pause_status(data_dir, real, group)
    exact = [row for row in group['rows'] if row['state'] == 'applied']
    kept = [row for row in group['rows'] if row['state'] == 'changed-since'
            and (status['agents'][row['id']]['off'] is None or status['agents'][row['id']]['off'])]
    if not exact and not kept:
        raise _refuse('not_paused', 'Skills are not paused by this change.')
    if any(status['agents'][row['id']]['start'] is None for row in kept):
        raise _refuse('resume_unknown', _unknown_text(name))
    return exact, kept, status


def _recover_rows(data_dir: Path, project: str, real: Path, rows: list[dict], status: dict) -> list[dict]:
    """Recover each row in turn; a failure on one leaves the earlier ones done and this one still listed."""
    outcomes: list[dict] = []
    for row in rows:
        info = status['agents'][row['id']]
        start = info['start']
        count = len(info['off']) if info['off'] is not None else len(start)
        outcomes.append(skill_recovery.recover(data_dir, project, real, row['id'], start, count=count))
    return outcomes


def _resume_text(name: str, agents: list[str], outcomes: list[dict]) -> str:
    if not outcomes:
        return f'Skills are back on in {name} for {_join(agents)}.'
    unchecked = [item for item in outcomes if item['status'] == 'unchecked']
    if unchecked:
        return ' '.join(skill_recovery.recovered_text(item) for item in unchecked)
    still = sorted({skill for item in outcomes for skill in item['still_off']})
    return skill_recovery.recovered_text({**outcomes[0], 'still_off': still, 'changed': True})


def resume(data_dir: Path, data: object) -> dict:
    """Undo one pause group exactly, or turn the skills back on in a file that changed since."""
    data_dir = Path(data_dir)
    body = _fields(data, {'project', 'change_id'})
    if not native_profiles.valid_change_id(body['change_id']):
        raise StoreError('change_id must be 32 lowercase hexadecimal characters')
    resolved = project_sets.resolve_listed(data_dir, body['project'])
    if resolved['status'] not in ('ok', 'missing'):
        raise ProjectSetError('project_unavailable',
                              resolved['reason'] or 'This project folder can’t be used.')
    real = resolved['real']
    name = project_sets.project_name(body['project'])
    try:
        with mutation_lock(data_dir / 'native-profiles'):
            group = project_plans.group_of(data_dir, real, body['change_id'])
            exact, kept, status = _plan_resume(data_dir, real, group, name)
            restored = _undo_exact_rows(data_dir, body, real, exact, kept, status)
            outcomes = _recover_rows(data_dir, body['project'], real, kept, status)
    except OSError as exc:
        code, text = skill_recovery.plain_os_error(exc)
        raise _refuse(code, text) from None
    agents = [row['id'] for row in restored + kept]
    return {'status': 'resumed', 'agents': [{'id': agent, 'name': _label(agent)} for agent in agents],
            'message': _resume_text(name, agents, outcomes)}


def _undo_exact_rows(data_dir: Path, body: dict, real: Path, exact: list[dict],
                     kept: list[dict], status: dict) -> list[dict]:
    """Undo the rows still exactly as written; a row that changed meanwhile joins ``kept``."""
    if not exact:
        return []
    outcome = project_plans.undo_project_skills(
        data_dir, {'project': body['project'], 'change_id': body['change_id']})
    late = {row['id'] for row in outcome['agents'] if row['state'] == 'changed-since'}
    done = [row for row in exact if row['id'] not in late]
    for row in exact:
        if row['id'] in late:
            start = skill_recovery.started_on(data_dir, real, row['id'], row['_record'])
            if start is None:
                raise _refuse('resume_unknown', _unknown_text(project_sets.project_name(body['project'])))
            status['agents'][row['id']] = {'start': start, 'off': skill_recovery.off_now(real, row['id'], start)}
            kept.append(row)
    if not _put_back(real, done):
        raise _unconfirmed()
    return done
