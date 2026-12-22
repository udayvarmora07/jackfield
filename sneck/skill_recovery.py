"""Turn skills back on after something else changed the settings file.

Pausing and the problem-skill search both turn skills off through one ordinary
change group and take them back with its exact undo. That undo refuses when the
file changed afterwards, which is what Claude Code does when someone clicks
"always allow". This module is the other way back: an ordinary preview and apply
on the file as it is now, keeping everything else in it.

It never writes agent settings itself. The write is ``project_plans`` with a
``keep`` list that is the skills that were on at the start plus everything on
now, and the answer is checked by observing the file again.
"""
from __future__ import annotations

import errno
import tempfile
from pathlib import Path

from . import native_profiles, project_plans, project_sets
from .errors import StoreError
from .native_profiles import NativeProfileError

ProjectSetError = project_sets.ProjectSetError
KIND = 'recover'
RECOVERED = 'The skills are back on. Something else changed the settings file, so Sneck kept that change.'
MAX_NAMED = 5
_DISK_FULL = {errno.ENOSPC, getattr(errno, 'EDQUOT', errno.ENOSPC)}
_NO_WRITE = {errno.EACCES, errno.EPERM, errno.EROFS}


class RecoveryError(ProjectSetError):
    """The skills could not be put back on; ``extra`` says which may still be off and where."""


# --------------------------------------------------------------------------
# Saying why a write did not happen
# --------------------------------------------------------------------------

def _os_error(exc: BaseException | None) -> OSError | None:
    """The first ``OSError`` in an exception and its causes, or None."""
    seen = 0
    while exc is not None and seen < 8:
        if isinstance(exc, OSError):
            return exc
        exc = exc.__cause__ or exc.__context__
        seen += 1
    return None


def cause(real: Path, agent: str, exc: BaseException | None = None) -> tuple[str, str]:
    """``(code, plain sentence)`` for why Sneck could not write this agent's settings now."""
    os_error = _os_error(exc)
    if os_error is not None and os_error.errno in _DISK_FULL:
        return 'disk_full', 'The disk is full, so Sneck could not save the settings. Free some space and try again.'
    if os_error is not None and os_error.errno in _NO_WRITE:
        return 'read_only', 'The settings folder is read-only, so Sneck can’t change it. Make it writable and try again.'
    if not Path(real).is_dir():
        return 'project_moved', 'The project folder has moved or was removed.'
    if not project_sets.project_writable(Path(real)):
        return 'read_only', 'The project folder is read-only, so Sneck can’t change its settings. Make it writable and try again.'
    if isinstance(exc, NativeProfileError):
        return 'file_unreadable', project_sets.plain_blocked_reason(exc)
    if native_profiles.current_target(Path(real), agent)['state'] == 'unsafe':
        return 'file_unreadable', ('A settings folder or file is a link or can’t be opened safely, so Sneck '
                                   'left it alone.')
    return 'file_changed', 'Something else changed this project’s settings.'


def plain_os_error(exc: OSError) -> tuple[str, str]:
    """``(code, plain sentence)`` for a failed write; no path or errno text reaches the page."""
    if exc.errno in _DISK_FULL:
        return 'disk_full', 'The disk is full, so Sneck could not save the change. Free some space and try again.'
    if exc.errno in _NO_WRITE:
        return 'read_only', 'A settings folder is read-only, so Sneck could not save the change.'
    return 'save_failed', 'Sneck could not save the change. Check that the folder can be written and try again.'


def file_display(real: Path, agent: str) -> str | None:
    return project_sets.agent_file(agent, Path(real))


def _where(project: str, real: Path, agent: str, count: int | None) -> dict:
    return {'project': project, 'name': project_sets.project_name(project),
            'agent': {'id': agent, 'name': native_profiles.agent_label(agent)},
            'count': count, 'file': file_display(real, agent)}


def stuck(project: str, real: Path, agent: str, count: int | None, why: str, code: str) -> RecoveryError:
    """The error for a recovery that is impossible: nothing is deleted and the page says where."""
    where = _where(project, real, agent, count)
    how = 'Some skills' if count is None else (f'{count} skill' if count == 1 else f'{count} skills')
    place = f' in {where["file"]}' if where['file'] else ''
    text = (f'{why} {how} may still be off in {where["name"]} for {where["agent"]["name"]}{place}. '
            'Fix that, then try again, or open Project skills to turn them on by hand.')
    return RecoveryError(code, text, status=409, extra={'may_be_off': where})


# --------------------------------------------------------------------------
# What was on before
# --------------------------------------------------------------------------

def _observe_bytes(agent: str, data: bytes | None, names: set[str]) -> set[str] | None:
    """The names a project settings file with these bytes turns off, or None when unknown."""
    if data is None or not names:
        return set()
    folder, name = native_profiles.target_parts(agent)
    try:
        with tempfile.TemporaryDirectory(prefix='sneck-recover-') as temporary:
            project = Path(temporary).resolve()
            target = project / folder if folder else project
            target.mkdir(parents=True, exist_ok=True)
            (target / name).write_bytes(data)
            off, _other, unknown = project_sets.observe_off(agent, names, project_sets.paths.home_dir(), project)
    except (OSError, ValueError, StoreError):
        return None
    return None if unknown else off


def started_on(data_dir: Path, real: Path, agent: str, record: dict | None) -> set[str] | None:
    """Skills that were on when a change group began for one agent, or None when Sneck can't tell.

    It is every skill the agent sees now, minus those the settings file turned
    off before the change (read from the change record) and those other settings
    turn off. Nothing is guessed: an unreadable record or file gives None.
    """
    if record is None:
        return None
    try:
        before, _mode = native_profiles.change_preimage(Path(data_dir), record['backup_id'])
        ctx = project_sets.build_context([agent], Path(real))
    except (OSError, ValueError, StoreError):
        return None
    if ctx['unknown'].get(agent):
        return None
    visible = set(ctx['visible'][agent])
    before_off = _observe_bytes(agent, before, visible)
    if before_off is None:
        return None
    return visible - before_off - ctx['off_other'][agent]


def off_now(real: Path, agent: str, names: set[str]) -> set[str] | None:
    """Which of ``names`` the project settings of this agent turn off now, or None when unknown."""
    try:
        ctx = project_sets.build_context([agent], Path(real))
    except (OSError, ValueError, StoreError):
        return None
    if ctx['unknown'].get(agent):
        return None
    return {name for name in names if name in ctx['off_target'][agent]}


# --------------------------------------------------------------------------
# The write
# --------------------------------------------------------------------------

def keep_names(ctx: dict, agent: str, start_on: set[str], off: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """Skills that stay on: the ones on at the start, plus everything on now, minus ``off``."""
    visible = set(ctx['visible'][agent])
    user_off = ctx['off_other'][agent]
    on_now = {name for name in visible
              if name not in ctx['off_target'][agent] and name not in user_off}
    keep = ((set(start_on) & visible) - user_off) | on_now
    return sorted(keep - set(off))


def _plan(data_dir: Path, body: dict, real: Path, agent: str, count: int | None,
          project: str) -> tuple[dict, dict]:
    try:
        plan = project_plans.preview_project_skills(data_dir, body)
    except (OSError, NativeProfileError) as exc:
        code, why = cause(real, agent, exc)
        raise stuck(project, real, agent, count, why, code) from None
    row = plan['agents'][0]
    if row['status'] == 'blocked':
        code, why = cause(real, agent, None)
        if code == 'file_changed':
            code, why = 'file_unreadable', row.get('reason') or 'Sneck can’t change this settings file safely.'
        raise stuck(project, real, agent, count, row.get('reason') or why, code)
    return plan, row


def _apply(data_dir: Path, body: dict, plan: dict, real: Path, agent: str, count: int | None,
           project: str, kind: str) -> None:
    try:
        project_plans.apply_project_skills(
            data_dir, {**body, 'plan_id': plan['plan_id']}, kind=kind)
    except ProjectSetError as exc:
        if exc.code == 'stale_plan':
            raise stuck(project, real, agent, count, 'The settings changed again while Sneck worked.',
                        'file_changed') from None
        code, why = cause(real, agent, exc)
        raise stuck(project, real, agent, count, why if code != 'file_changed' else exc.message, code) from None
    except OSError as exc:
        code, why = cause(real, agent, exc)
        raise stuck(project, real, agent, count, why, code) from None


def recover(data_dir: Path, project: str, real: Path, agent: str, start_on: set[str], *,
            off: set[str] | frozenset[str] = frozenset(), count: int | None = None, kind: str = KIND) -> dict:
    """Turn ``start_on`` skills back on in the file as it is now, keep ``off`` off, and verify.

    Returns ``{"status", "turned_on", "still_off", "changed"}``. ``still_off`` names skills
    that were asked to be on and are not, because a setting Sneck can't change holds them
    off. Raises ``RecoveryError`` (nothing deleted) when the file can't be changed.
    """
    data_dir = Path(data_dir)
    try:
        ctx = project_sets.build_context([agent], Path(real))
    except (OSError, ValueError, StoreError):
        raise stuck(project, real, agent, count, 'Sneck can’t read this project’s skills.',
                    'file_unreadable') from None
    keep = keep_names(ctx, agent, start_on, set(off))
    body = {'project': project, 'agents': [agent], 'keep': keep}
    plan, row = _plan(data_dir, body, Path(real), agent, count, project)
    changed = row['status'] == 'will-change'
    if changed:
        _apply(data_dir, body, plan, Path(real), agent, count, project, kind)
    outcome = {**_verify(real, agent, keep, set(off), row), 'changed': changed}
    outcome['where'] = _where(project, real, agent, count)
    return outcome


def _verify(real: Path, agent: str, keep: list[str], off: set[str], row: dict) -> dict:
    """Read the file again. ``status`` is ``unchecked`` when that read fails: nothing is then claimed."""
    unchecked = {'status': 'unchecked', 'turned_on': len(row.get('turn_on') or ()), 'still_off': [],
                 'not_off': []}
    try:
        after = project_sets.build_context([agent], Path(real))
    except (OSError, ValueError, StoreError):
        return unchecked
    if after['unknown'].get(agent):
        return unchecked
    visible = set(after['visible'][agent])
    expected = (set(keep) & visible) - set(row.get('still_off') or ())
    held = sorted(name for name in expected
                  if name in after['off_target'][agent] or name in after['off_other'][agent])
    stay_off = sorted(name for name in off if name in visible and name not in after['off_target'][agent]
                      and name not in after['off_other'][agent])
    still = sorted(set(held) | set(row.get('still_off') or ()))
    return {'status': 'recovered' if not still and not stay_off else 'partly',
            'turned_on': len(row.get('turn_on') or ()), 'still_off': still,
            'not_off': stay_off}


def recovered_text(outcome: dict) -> str:
    """One true sentence for a ``recover`` outcome; it never says "back on" for what was not checked."""
    where = outcome['where']
    place = f' ({where["file"]})' if where.get('file') else ''
    if outcome['status'] == 'unchecked':
        return (f'Sneck saved the change in {where["name"]} for {where["agent"]["name"]}{place}, but '
                'could not read the settings back to check it. Open Project skills to see which skills are on.')
    text = RECOVERED if outcome['changed'] else 'The skills are back on.'
    if outcome['still_off']:
        count = len(outcome['still_off'])
        text += (f' {count} could not be turned on: {named(outcome["still_off"])}. '
                 'Open Project skills to check them.')
    return text


def named(names: list[str]) -> str:
    """Up to five names, then how many more, for one plain sentence."""
    shown = ', '.join(names[:MAX_NAMED])
    return shown if len(names) <= MAX_NAMED else f'{shown} and {len(names) - MAX_NAMED} more'


# --------------------------------------------------------------------------
# Is this pause still on?
# --------------------------------------------------------------------------

def _order(record: dict) -> tuple[int, str, str]:
    return record['mtime_ns'], (record.get('group') or {}).get('at') or '', record['backup_id']


def newer_records(record: dict, records: list[dict]) -> list[dict]:
    """Sneck changes to the same project and agent that came after ``record``.

    This relies on the order the records already use: the record file's modification
    time, then its saved time. File hashes can't decide it, because the same bytes come
    back: pause, choose, turn all on and pause again, and the old choice looks as if it
    started from the second pause.
    """
    return [other for other in records
            if other['project'] == record['project'] and other['agent'] == record['agent']
            and _order(other) > _order(record)]


def superseded(real: Path, row: dict, records: list[dict], cache: dict | None = None) -> bool:
    """True when a newer Sneck change for this agent is still in effect over ``row``'s file.

    "In effect" means that change was not undone: its state is ``applied`` or
    ``changed-since`` (someone edited the file on top of it). An edit with no Sneck
    change behind it never supersedes anything, so an outside "always allow" keeps the
    pause. Undoing the newer change makes this False again.
    """
    record = row.get('_record')
    if record is None:
        return False
    for other in newer_records(record, records):
        if project_plans._record_state(other, Path(real), records, cache) != 'not-applied':
            return True
    return False


def _still_off(data_dir: Path, real: Path, row: dict) -> tuple[set[str] | None, set[str] | None]:
    """``(skills the pause turned off, those still off)`` for one changed row; None when unknown."""
    start = started_on(data_dir, real, row['id'], row['_record'])
    if start is None:
        return None, None
    return start, off_now(real, row['id'], start)


def pause_status(data_dir: Path, real: Path, group: dict, records: list[dict] | None = None) -> dict:
    """What is still off for one pause group, read from the files as they are now.

    ``{"agents": {agent: {"start", "off", "over"}}, "live": bool}``. A group is live
    while one row is still applied, or a changed row still holds skills off. A changed
    row is ``over`` once a newer Sneck change for that agent is in effect (see
    ``superseded``): the person chose again, so the pause no longer owns those skills.
    A row that can't be read counts as live: Sneck never hides a pause it can't prove is over.
    """
    records = native_profiles.change_records(Path(data_dir)) if records is None else records
    agents: dict[str, dict] = {}
    live = False
    cache: dict = {}
    for row in group['rows']:
        if row['state'] == 'applied':
            live = True
        elif row['state'] == 'changed-since':
            if superseded(real, row, records, cache):
                agents[row['id']] = {'start': set(), 'off': set(), 'over': True}
                continue
            start, off = _still_off(data_dir, real, row)
            agents[row['id']] = {'start': start, 'off': off, 'over': False}
            if off is None or off:
                live = True
    return {'agents': agents, 'live': live}


def live_pause(data_dir: Path, real: Path, records: list[dict] | None = None) -> dict | None:
    """The newest pause group of one project that is still holding skills off, or None."""
    groups, records = project_plans._project_groups(Path(data_dir), Path(real), records)
    cache: dict = {}
    for group in project_plans._newest_first(groups):
        if group['kind'] != project_plans.PAUSE_KIND:
            continue
        rows, complete = project_plans._group_rows(group, Path(real), records, cache)
        found = {'id': group['id'], 'at': group['at'], 'rows': rows, 'complete': complete}
        status = pause_status(Path(data_dir), Path(real), found, records)
        if status['live']:
            return {**found, 'status': status}
    return None
