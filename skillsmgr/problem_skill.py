"""Find the problem skill: turn skills off in one project, narrow it down by halves.

Two layers live here.

``replay`` is a pure function. A session stores the ordered ``names`` (skills
that were ON for one agent in one project at the start) and the ordered
``answers``; everything else is derived by replaying the answers, so "Go back
one step" is dropping the last answer.

The rest keeps one private session file and moves it through the existing
Project skills engine (``project_plans``). This module never writes agent
settings itself: every step is one preview and one apply of that engine, and
the previous step's change is undone first, so at most one change is open.

The search finds its own change by id and agent, never by clock order or as
"the newest change". Every state change saves a new ``rev`` and each action
must carry the ``rev`` it saw. When something else rewrote the settings file,
the exact undo is refused and ``skill_recovery`` turns the skills back on in
the file as it is now, keeping the other edit.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from . import native_profiles, project_plans, project_sets, skill_recovery
from .atomic_io import atomic_write_text, mutation_lock
from .clock import now_iso
from .errors import StoreError
from .file_reads import FileTooLarge, NotRegularFile, SymlinkNotAllowed, read_regular_file
from .names import validate_skill_name
from .report_text import bounded_text

ANSWERS = ('gone', 'still', 'unsure')
MAX_NAMES = 5000
MAX_ANSWERS = 400
MAX_FILE_BYTES = 512 * 1024
FILE_NAME = 'problem-skill.json'
SESSION_VERSION = 1
WRITE_AGENTS = tuple(agent for agent in project_sets.AGENT_ORDER
                     if project_sets.MODE.get(agent) == 'write')
HINT = 'Write down one exact request and try that same request each time.'
_ID_RE = re.compile(r'^[0-9a-f]{32}$')


class ProblemSkillError(project_sets.ProjectSetError):
    """A stable, user-facing error of the problem-skill search."""


# --------------------------------------------------------------------------
# Pure rules
# --------------------------------------------------------------------------

def _check_names(names: Sequence[str]) -> list[str]:
    if isinstance(names, (str, bytes)) or not isinstance(names, Sequence):
        raise ValueError('names must be a list of skill names')
    if not names:
        raise ValueError('there are no skills to search')
    if len(names) > MAX_NAMES:
        raise ValueError(f'a search covers at most {MAX_NAMES:,} skills')
    seen: set[str] = set()
    for name in names:
        validate_skill_name(name)
        if name in seen:
            raise ValueError('names must not repeat')
        seen.add(name)
    return list(names)


def _check_answers(answers: Sequence[str]) -> list[str]:
    if isinstance(answers, (str, bytes)) or not isinstance(answers, Sequence):
        raise ValueError('answers must be a list')
    if len(answers) > MAX_ANSWERS:
        raise ValueError(f'a search keeps at most {MAX_ANSWERS} answers')
    for answer in answers:
        if answer not in ANSWERS:
            raise ValueError('answers must be gone, still or unsure')
    return list(answers)


def _halves(suspects: list[str]) -> tuple[list[str], list[str]]:
    """The half that stays on and the half that is turned off (the second)."""
    middle = (len(suspects) + 1) // 2
    return suspects[:middle], suspects[middle:]


def _log2_up(count: int) -> int:
    return (count - 1).bit_length() if count > 1 else 0


class _Run:
    """The state of one search while answers are replayed."""

    def __init__(self, names: list[str]):
        self.names = names
        self.phase = 'all-off'
        self.suspects = list(names)
        self.tested: tuple[str, ...] = tuple(names)
        self.result: str | None = None
        self.culprit: str | None = None
        self.asked = 0
        self.unsure_run = 0

    def off(self) -> tuple[str, ...]:
        if self.phase == 'all-off':
            return tuple(self.names)
        if self.phase == 'confirm':
            return tuple(self.suspects)
        if self.phase == 'search':
            return tuple(_halves(self.suspects)[1])
        return self.tested

    def _done(self, result: str, culprit: str | None = None) -> None:
        self.phase = 'done'
        self.result = result
        self.culprit = culprit

    def _settle(self, answered_gone: bool) -> None:
        if len(self.suspects) != 1:
            self.phase = 'search'
        elif answered_gone and self.tested == (self.suspects[0],):
            self._done('found', self.suspects[0])
        else:
            self.phase = 'confirm'

    def _step(self, answer: str) -> None:
        gone = answer == 'gone'
        if self.phase == 'all-off':
            if gone:
                self.suspects = list(self.names)
                self._settle(True)
            else:
                self.suspects = []
                self._done('not-skills')
        elif self.phase == 'confirm':
            if gone:
                self._done('found', self.suspects[0])
            else:
                self._done('unclear')
        else:
            on_half, off_half = _halves(self.suspects)
            self.suspects = off_half if gone else on_half
            self._settle(gone)

    def answer(self, answer: str) -> None:
        if self.phase == 'done':
            raise ValueError('the search is already finished')
        self.asked += 1
        if answer == 'unsure':
            self.unsure_run += 1
            return
        self.unsure_run = 0
        self.tested = self.off()
        self._step(answer)

    def most_left(self) -> int:
        """Questions that can still be asked, counting the current one."""
        if self.phase == 'done':
            return 0
        if self.phase == 'confirm':
            return 1
        if self.phase == 'search':
            return _log2_up(len(self.suspects)) + 1
        return 1 if len(self.names) == 1 else _log2_up(len(self.names)) + 2

    def public(self) -> dict:
        suspects = set(self.suspects)
        return {
            'phase': self.phase, 'result': self.result, 'culprit': self.culprit,
            'off': list(self.off()), 'suspects': list(self.suspects),
            'cleared': [name for name in self.names if name not in suspects],
            'asked': self.asked, 'unsure_run': self.unsure_run,
            'hint': HINT if self.unsure_run >= 2 else None,
            'questions_left_at_most': self.most_left(),
        }


def replay(names: Sequence[str], answers: Sequence[str]) -> dict:
    """Replay ``answers`` over ``names``; no I/O.

    Returns ``phase`` (all-off, search, confirm, done), ``off`` (the names off
    in this step), ``suspects``, ``cleared``, ``asked``, ``result`` (found,
    not-skills, unclear or None), ``culprit``, ``questions_left_at_most``,
    ``unsure_run`` and ``hint``. Raises ValueError for names or answers that
    cannot belong to one search, including an answer after the result.
    """
    run = _Run(_check_names(names))
    for answer in _check_answers(answers):
        run.answer(answer)
    return run.public()


# --------------------------------------------------------------------------
# Session file
# --------------------------------------------------------------------------

_CORE_KEYS = frozenset((
    'version', 'id', 'project', 'agent', 'names', 'answers', 'change_id',
    'pending', 'started_at'))
_OPTIONAL_KEYS = frozenset(('next_id', 'rev', 'uncontrolled', 'pending_at'))
_REV_RE = re.compile(r'^[0-9a-f]{16}$')
MAX_BODY_BYTES = 64 * 1024


def session_path(data_dir: Path) -> Path:
    return Path(data_dir) / FILE_NAME


def has_session(data_dir: Path) -> bool:
    """True when a search file exists, even a damaged one that still needs discarding."""
    return os.path.lexists(session_path(data_dir))


def _damaged(reason: str) -> ProblemSkillError:
    return ProblemSkillError(
        'session_damaged',
        f'The saved search can’t be read ({reason}). Skills may still be off. '
        'Discarding it first tries to turn them back on and then says what is left.', status=409)


def _is_hex(value: object) -> bool:
    return isinstance(value, str) and bool(_ID_RE.fullmatch(value))


def _text_field(raw: dict, key: str, limit: int) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value or len(value) > limit:
        raise ValueError(f'{key} is not valid')
    return value


def _uncontrolled_field(value: object) -> dict:
    if value is None:
        return {'count': 0, 'names': []}
    if (not isinstance(value, dict) or set(value) != {'count', 'names'}
            or type(value['count']) is not int or not 0 <= value['count'] <= MAX_NAMES
            or not isinstance(value['names'], list) or len(value['names']) > skill_recovery.MAX_NAMED
            or any(not isinstance(name, str) or not name or len(name) > 128 for name in value['names'])):
        raise ValueError('uncontrolled is not valid')
    return {'count': value['count'], 'names': list(value['names'])}


def _validate_tokens(raw: dict) -> tuple[str | None, str | None]:
    """Check the change id, next id, pending flag and rev of a saved search."""
    if raw['change_id'] is not None and not _is_hex(raw['change_id']):
        raise ValueError('change id is not valid')
    next_id = raw.get('next_id')
    if next_id is not None and not _is_hex(next_id):
        raise ValueError('next id is not valid')
    if not isinstance(raw['pending'], bool):
        raise ValueError('pending is not valid')
    rev = raw.get('rev')
    if rev is not None and not (isinstance(rev, str) and _REV_RE.fullmatch(rev)):
        raise ValueError('rev is not valid')
    return next_id, rev


def _validate(raw: object) -> dict:
    if (not isinstance(raw, dict) or not _CORE_KEYS <= set(raw)
            or set(raw) - _CORE_KEYS - _OPTIONAL_KEYS):
        raise ValueError('it has unexpected fields')
    if raw['version'] != SESSION_VERSION:
        raise ValueError('it was written by another version')
    if not _is_hex(raw['id']):
        raise ValueError('id is not valid')
    _text_field(raw, 'project', 4096)
    _text_field(raw, 'started_at', 40)
    if raw['agent'] not in WRITE_AGENTS:
        raise ValueError('agent is not valid')
    next_id, rev = _validate_tokens(raw)
    replay(raw['names'], raw['answers'])
    return {**{key: raw[key] for key in _CORE_KEYS}, 'next_id': next_id,
            'rev': rev or secrets.token_hex(8),
            'uncontrolled': _uncontrolled_field(raw.get('uncontrolled'))}


def _read_session(data_dir: Path) -> dict | None:
    path = session_path(data_dir)
    try:
        raw = read_regular_file(path, MAX_FILE_BYTES, follow_symlinks=False)
    except FileNotFoundError:
        return None
    except FileTooLarge:
        raise _damaged('it is larger than a search can be') from None
    except (NotRegularFile, SymlinkNotAllowed):
        raise _damaged('it is not a regular file') from None
    except OSError as exc:
        raise _damaged(exc.strerror or 'it could not be opened') from None
    try:
        return _validate(json.loads(raw.decode('utf-8')))
    except (ValueError, RecursionError) as exc:
        raise _damaged(str(exc)[:120] or 'it is not valid') from None


def _save(data_dir: Path, session: dict) -> None:
    """Write the session under a new ``rev``: every state change gets its own token."""
    session['rev'] = secrets.token_hex(8)
    text = json.dumps(session, sort_keys=True, separators=(',', ':')) + '\n'
    atomic_write_text(session_path(data_dir), text)


def _delete(data_dir: Path) -> None:
    path = session_path(data_dir)
    try:
        path.unlink(missing_ok=True)
    except (IsADirectoryError, PermissionError):
        try:
            path.rmdir()
        except OSError:
            raise ProblemSkillError(
                'discard_failed', 'Sneck could not remove the saved search. Remove the file '
                f'“{FILE_NAME}” from Sneck’s data folder by hand.', status=409) from None


def _salvage(data_dir: Path) -> dict | None:
    """What a damaged file still says: project, agent, names and change ids, each only if valid."""
    try:
        raw = read_regular_file(session_path(data_dir), MAX_FILE_BYTES, follow_symlinks=False)
        value = json.loads(raw.decode('utf-8'))
    except (OSError, ValueError, RecursionError, FileTooLarge, NotRegularFile, SymlinkNotAllowed):
        return None
    if not isinstance(value, dict):
        return None
    project, agent = value.get('project'), value.get('agent')
    if not isinstance(project, str) or not project or len(project) > 4096 or agent not in WRITE_AGENTS:
        return None
    names = value.get('names')
    clean: list[str] | None = None
    if isinstance(names, list) and 0 < len(names) <= MAX_NAMES:
        try:
            clean = _check_names(names)
        except ValueError:
            clean = None
    ids = [value.get(key) for key in ('change_id', 'next_id')]
    return {'project': project, 'agent': agent, 'names': clean,
            'ids': [item for item in ids if _is_hex(item)]}


# --------------------------------------------------------------------------
# What the settings say now
# --------------------------------------------------------------------------

def _label(agent: str) -> str:
    return native_profiles.agent_label(agent)


_NOT_LISTED = ('This project is no longer in your project list. Add it back in What to track, '
               'then put everything back.')
_FILE_CHANGED = ('Something else changed this project’s settings file during the search. '
                 'Sneck keeps that change.')
_UNDONE = 'This step was undone in Project skills.'
_NO_RECORD = ('Sneck can’t find its record of this step, so it can’t undo it exactly. '
              'It can still turn your skills back on.')


def _resolve(data_dir: Path, session: dict) -> dict:
    try:
        resolved = project_sets.resolve_listed(data_dir, session['project'])
    except project_sets.ProjectSetError as exc:
        raise ProblemSkillError(exc.code, _NOT_LISTED if exc.code == 'project_not_listed'
                                else exc.message, status=409) from None
    if resolved['status'] not in ('ok', 'missing'):
        raise ProblemSkillError('project_unavailable',
                                resolved['reason'] or 'This project folder can’t be used.',
                                status=409)
    return resolved


def _group_state(data_dir: Path, real: Path, agent: str, change_id: str | None) -> str | None:
    """``applied``, ``undone``, ``changed`` or ``missing`` for one change; None without an id."""
    if change_id is None:
        return None
    group = project_plans.group_of(data_dir, real, change_id)
    row = None if group is None else next((item for item in group['rows'] if item['id'] == agent), None)
    if row is None:
        return 'missing'
    return {'applied': 'applied', 'not-applied': 'undone', 'changed-since': 'changed'}[row['state']]


def _decide(session: dict, current: str | None, step: str | None) -> tuple[str, str | None]:
    """``(kind, change id)`` from how this search's own two changes stand; no clock is read.

    ``current`` is the open step, ``step`` the one being set up (pending only).
    """
    if session['pending']:
        if step == 'applied':
            return 'adopt', session['next_id']
        if step == 'changed':
            return 'changed', session['next_id']
        if current == 'applied':
            return 'ours-pending', session['change_id']
        if current in ('changed', 'missing'):
            return 'changed', session['change_id']
        return 'none', None
    if current is None:
        return 'none', None
    if current == 'applied':
        return 'ours', session['change_id']
    if current == 'undone':
        return 'undone', session['change_id']
    return 'changed', session['change_id']


def _look(data_dir: Path, session: dict) -> dict:
    """How the search stands in the files now: ``kind``, ``change_id``, ``code``, ``reason``.

    Kinds: ``none`` (nothing applied), ``ours`` (the open step is exactly as written),
    ``adopt`` (a step was written but not saved), ``ours-pending``, ``undone`` (back as
    it was), ``changed`` (the file changed after our write) and ``unavailable``.
    Only this search's own change for its own agent is looked up, by id.
    """
    try:
        real = _resolve(data_dir, session)['real']
    except ProblemSkillError as exc:
        return {'kind': 'unavailable', 'change_id': None, 'code': exc.code, 'reason': exc.message,
                'real': None}
    agent = session['agent']
    if not Path(real).is_dir():
        return {'kind': 'unavailable', 'change_id': None, 'code': 'project_moved',
                'reason': 'The project folder has moved or was removed.', 'real': None}
    try:
        current = _group_state(data_dir, real, agent, session['change_id'])
        step = _group_state(data_dir, real, agent, session['next_id']) if session['pending'] else None
    except (OSError, StoreError) as exc:
        why_code, why = skill_recovery.cause(real, agent, exc)
        return {'kind': 'changed', 'change_id': session['change_id'], 'code': why_code, 'reason': why,
                'real': real}
    kind, change_id = _decide(session, current, step)
    code: str | None = None
    reason: str | None = None
    if kind == 'changed':
        code, reason = skill_recovery.cause(real, agent, None)
        if code == 'file_changed':
            missing = current == 'missing' and step != 'changed'
            code, reason = ('record_missing', _NO_RECORD) if missing else (code, _FILE_CHANGED)
    elif kind == 'undone':
        code, reason = 'undone', _UNDONE
    return {'kind': kind, 'change_id': change_id, 'code': code, 'reason': reason, 'real': real}


def _added(data_dir: Path, session: dict, real: Path | None) -> int:
    """Skills that are on now and were not part of the search: they stay on."""
    if real is None:
        return 0
    try:
        ctx = project_sets.build_context([session['agent']], real)
    except (OSError, ValueError, StoreError):
        return 0
    return len(_added_names(ctx, session))


def _added_names(ctx: dict, session: dict) -> set[str]:
    agent = session['agent']
    visible = set(ctx['visible'][agent])
    return {name for name in visible - set(session['names'])
            if name not in ctx['off_target'][agent] and name not in ctx['off_other'][agent]}


def _interruption(look: dict | None) -> dict:
    """What the page needs to know when the search cannot simply go on."""
    kind = look['kind'] if look else 'ours'
    interrupted = kind in ('changed', 'undone', 'unavailable')
    return {'interrupted': interrupted,
            'interrupted_reason': look['reason'] if interrupted and look else None,
            'interrupted_code': look['code'] if interrupted and look else None,
            'can_carry_on': kind in ('changed', 'undone')}


def _step_fields(session: dict, state: dict, full: bool) -> dict:
    return {
        'id': session['id'], 'rev': session['rev'], 'project': session['project'],
        'agent': {'id': session['agent'], 'name': _label(session['agent'])},
        'step': len(session['answers']), 'phase': state['phase'],
        'result': state['result'], 'off': state['off'] if full else [],
        'suspects': len(state['suspects']), 'total': len(session['names']),
        'questions_left_at_most': state['questions_left_at_most'],
        'culprit': state['culprit'], 'started_at': session['started_at'],
        'uncontrolled': session['uncontrolled'], 'hint': state['hint']}


def _public(session: dict, state: dict, look: dict | None, *, busy: bool = False,
            added: int = 0, full: bool = True) -> dict:
    return {**_step_fields(session, state, full), **_interruption(look),
            'off_count': _count_off(session, state, busy), 'pending': session['pending'],
            'busy': busy, 'added': added}


def _count_off(session: dict, state: dict, busy: bool) -> int | None:
    """How many skills are off, or None while a step is being written (the file is half-done)."""
    return None if session['pending'] or busy else len(state['off'])


def _state_of(session: dict) -> dict:
    return replay(session['names'], session['answers'])


def _view(data_dir: Path, session: dict, *, full: bool = True) -> dict:
    look = _look(data_dir, session)
    return _public(session, _state_of(session), look, added=_added_when(data_dir, session, look, full),
                   full=full)


def _added_when(data_dir: Path, session: dict, look: dict, full: bool) -> int:
    return _added(data_dir, session, look['real']) if full else 0


def get_state(data_dir: Path, *, notice: bool = False) -> dict:
    """``{"session": null | public state}``; a damaged file adds ``damaged`` and what it still says.

    ``notice`` leaves out the list of names and the scans that need the project. The read waits
    for no write: while a step is being set up it answers ``busy`` and says so.
    """
    data_dir = Path(data_dir)
    if not has_session(data_dir):
        return {'session': None}
    lock = mutation_lock(session_path(data_dir))
    if not lock.acquire(blocking=False):
        return _busy_state(data_dir)
    try:
        return _read_view(data_dir, notice)
    finally:
        lock.release()


def _read_view(data_dir: Path, notice: bool) -> dict:
    try:
        session = _read_session(data_dir)
    except ProblemSkillError as exc:
        return {'session': None, 'damaged': exc.message, 'salvage': _salvage_public(data_dir)}
    if session is None:
        return {'session': None}
    return {'session': _view(data_dir, session, full=not notice)}


def _busy_state(data_dir: Path) -> dict:
    try:
        session = _read_session(data_dir)
    except ProblemSkillError:
        return {'session': None, 'busy': True}
    if session is None:
        return {'session': None, 'busy': True}
    return {'session': _public(session, _state_of(session), None, busy=True), 'busy': True}


def _salvage_public(data_dir: Path) -> dict | None:
    found = _salvage(data_dir)
    if found is None:
        return None
    return {'project': found['project'], 'name': project_sets.project_name(found['project']),
            'agent': {'id': found['agent'], 'name': _label(found['agent'])},
            'count': None if found['names'] is None else len(found['names'])}


# --------------------------------------------------------------------------
# Writes through the Project skills engine
# --------------------------------------------------------------------------

def _keep_for(data_dir: Path, session: dict, off: Sequence[str]) -> list[str]:
    """Skills that stay on for one step: the searched ones not off now, plus any added since."""
    real = _resolve(data_dir, session)['real']
    ctx = project_sets.build_context([session['agent']], real)
    gone = set(off)
    return sorted((set(session['names']) - gone) | _added_names(ctx, session))


def _preview(data_dir: Path, session: dict, off: Sequence[str]) -> tuple[dict, dict, dict]:
    body = {'project': session['project'], 'agents': [session['agent']],
            'keep': _keep_for(data_dir, session, off)}
    preview = project_plans.preview_project_skills(data_dir, body)
    return body, preview, preview['agents'][0]


def _check_ready(data_dir: Path, session: dict, preview: dict, row: dict,
                 off: Sequence[str]) -> None:
    missing = sorted((set(preview['missing']) | _not_loadable(data_dir, session)) & set(off))
    if missing:
        raise ProblemSkillError(
            'skill_missing',
            f'The skill “{missing[0]}” is no longer in this project, so this step can’t test it. '
            'Stop the search and start again.', status=409)
    if row['status'] != 'will-change':
        reason = row.get('reason') or ('Sneck has nothing to change for this step.'
                                       if row['status'] == 'no-change'
                                       else f'Sneck can’t change {row["name"]} settings for you.')
        raise ProblemSkillError('step_blocked', reason, status=409)


def _not_loadable(data_dir: Path, session: dict) -> set[str]:
    """Searched names the agent no longer finds in this project."""
    real = _resolve(data_dir, session)['real']
    visible = project_sets.build_context([session['agent']], real)['visible'][session['agent']]
    return set(session['names']) - set(visible)


def _preflight(data_dir: Path, session: dict, off: Sequence[str]) -> None:
    _body, preview, row = _preview(data_dir, session, off)
    _check_ready(data_dir, session, preview, row, off)


def _apply_step(data_dir: Path, session: dict, off: Sequence[str]) -> str:
    body, preview, row = _preview(data_dir, session, off)
    _check_ready(data_dir, session, preview, row, off)
    group_id = session['next_id']
    result = project_plans.apply_project_skills(
        data_dir, {**body, 'plan_id': preview['plan_id']}, group_id=group_id)
    change_id = result.get('change_id')
    if result.get('status') != 'applied' or change_id != group_id:
        raise ProblemSkillError('step_blocked', 'Sneck did not change anything for this step.',
                                status=409)
    return str(change_id)


def _undo_exact(data_dir: Path, session: dict, change_id: str) -> bool:
    """True when the change was undone exactly; False when the file changed after it."""
    result = project_plans.undo_project_skills(
        data_dir, {'project': session['project'], 'change_id': change_id})
    return not any(row['state'] == 'changed-since' for row in result['agents'])


def _still_open(data_dir: Path, session: dict, change_id: str) -> bool:
    real = _resolve(data_dir, session)['real']
    return _group_state(data_dir, real, session['agent'], change_id) == 'applied'


def _put_back(data_dir: Path, session: dict, change_id: str) -> bool:
    """Undo one change exactly; True when done, False when the file changed after it."""
    done = _undo_exact(data_dir, session, change_id)
    _confirm_closed(data_dir, session, change_id, done)
    return done


def _confirm_closed(data_dir: Path, session: dict, change_id: str, done: bool) -> None:
    if done and _still_open(data_dir, session, change_id):
        raise ProblemSkillError('put_back_failed',
                                'Sneck could not confirm that the settings were put back.',
                                status=409)


def _run_pending(data_dir: Path, session: dict, state: dict) -> dict:
    """Apply the saved step (the previous change is already undone) and save it."""
    session['change_id'] = _apply_step(data_dir, session, state['off'])
    session['pending'] = False
    session['next_id'] = None
    _save(data_dir, session)
    return session


def _begin_step(data_dir: Path, session: dict) -> None:
    """Save the id of the change about to be written, so a crash can find it again."""
    session['pending'] = True
    session['next_id'] = secrets.token_hex(16)
    _save(data_dir, session)


def _advance(data_dir: Path, session: dict, answers: list[str], first: bool = False) -> dict:
    state = replay(session['names'], answers)
    changes = first or _state_of(session)['off'] != state['off']
    session = {**session, 'answers': answers}
    if not changes:
        _save(data_dir, session)
        return session
    _preflight(data_dir, session, state['off'])
    old = session['change_id']
    _begin_step(data_dir, session)
    _undo_or_stop(data_dir, session, old)
    return _run_pending(data_dir, session, state)


def _undo_or_stop(data_dir: Path, session: dict, old: str | None) -> None:
    """Undo the previous step exactly; if the file changed since, stop the step."""
    if old is not None and not _undo_exact(data_dir, session, old):
        raise ProblemSkillError('interrupted', _FILE_CHANGED, status=409)


def _recover_all(data_dir: Path, session: dict, *, off: set[str] | frozenset[str] = frozenset(), kind: str = skill_recovery.KIND,
                 count: int | None = None) -> dict:
    real = _resolve(data_dir, session)['real']
    return skill_recovery.recover(
        data_dir, session['project'], real, session['agent'], set(session['names']),
        off=off, count=len(session['names']) if count is None else count, kind=kind)


# --------------------------------------------------------------------------
# Actions
# --------------------------------------------------------------------------

def _fields(data: object, required: set[str], optional: set[str] | frozenset[str] = frozenset()) -> dict:
    if not isinstance(data, dict):
        raise StoreError('request body must be a JSON object')
    unknown = sorted(set(data) - required - set(optional) - {'action'})
    if unknown:
        raise StoreError(f'unknown field: {unknown[0]}')
    missing = sorted(required - set(data))
    if missing:
        raise StoreError(f'missing field: {missing[0]}')
    return data


def _agent_choice(resolved: dict, agent: object) -> str:
    if not isinstance(agent, str) or agent not in project_sets.AGENT_ORDER:
        raise StoreError('unknown agent')
    label = _label(agent)
    if agent not in resolved['tracked']:
        raise StoreError(f'{label} is not tracked. Track it in What to track first.')
    mode = project_sets.MODE.get(agent)
    if mode in ('launch', 'manual'):
        raise ProblemSkillError('agent_unsupported', f'Sneck can’t do this for {label} yet.')
    if mode != 'write':
        raise ProblemSkillError('agent_unsupported',
                                f'Sneck knows no project setting for {label}, so it can’t do this.')
    return agent


def _names_on(resolved: dict, agent: str) -> list[str]:
    ctx = project_sets.build_context([agent], resolved['real'])
    rows = project_sets.skill_rows(ctx, [agent])
    names = sorted(row['name'] for row in rows if agent in row['on'])
    if not names:
        raise ProblemSkillError(
            'no_skills', f'No skills are on for {_label(agent)} in this project, so there is '
            'nothing to search.')
    if len(names) > MAX_NAMES:
        raise ProblemSkillError(
            'too_many_skills', f'This project has more than {MAX_NAMES:,} skills on, '
            'which is more than a search can cover.')
    _within_engine_limit(agent, len(names))
    return names


def _within_engine_limit(agent: str, count: int) -> None:
    limit = native_profiles.name_limit(agent)
    if limit is not None and count > limit:
        raise ProblemSkillError(
            'too_many_for_agent',
            f'{_label(agent)} accepts at most {limit:,} skill names in one settings file, and '
            f'{count:,} skills are on here. Sneck can’t search that many at once, so it has '
            'changed nothing. Turn some off in Project skills first.', status=409)


def _uncontrolled(ctx: dict, agent: str) -> dict:
    invalid = sorted(ctx['invalid'][agent])
    return {'count': len(invalid),
            'names': [bounded_text(name, 128) for name in invalid[:skill_recovery.MAX_NAMED]]}


def start_check(data_dir: Path, project: object, agent: object) -> dict:
    """What a search would cover, before the start button: counts only, nothing is written."""
    resolved = project_sets.resolve_listed(Path(data_dir), project)
    project_sets.require_usable(resolved)
    chosen = _agent_choice(resolved, agent)
    ctx = project_sets.build_context([chosen], resolved['real'])
    on = [row for row in project_sets.skill_rows(ctx, [chosen]) if chosen in row['on']]
    limit = native_profiles.name_limit(chosen)
    over = limit is not None and len(on) > limit
    message = None
    if over:
        try:
            _within_engine_limit(chosen, len(on))
        except ProblemSkillError as exc:
            message = exc.message
    return {'start': {'count': len(on), 'limit': limit, 'over_limit': over, 'message': message,
                      'uncontrolled': _uncontrolled(ctx, chosen)}}


def _not_paused(data_dir: Path, resolved: dict) -> None:
    """A search needs skills that are on, so it never starts in a paused project."""
    if skill_recovery.live_pause(data_dir, resolved['real']) is not None:
        name = project_sets.project_name(resolved['project'])
        raise ProblemSkillError(
            'paused', f'Skills are paused in {name}, so a search would find nothing that is on. '
            'Resume them first.', status=409)


def _start(data_dir: Path, data: object) -> dict:
    body = _fields(data, {'project', 'agent'})
    if _read_session(data_dir) is not None:
        raise ProblemSkillError('session_open', 'A search is already open. Finish it first.',
                                status=409)
    resolved = project_sets.resolve_listed(data_dir, body['project'])
    project_sets.require_usable(resolved)
    _not_paused(data_dir, resolved)
    if not resolved['writable']:
        raise ProblemSkillError('project_unavailable', resolved['write_reason'])
    agent = _agent_choice(resolved, body['agent'])
    names = _names_on(resolved, agent)
    ctx = project_sets.build_context([agent], resolved['real'])
    session = {
        'version': SESSION_VERSION, 'id': secrets.token_hex(16), 'project': body['project'],
        'agent': agent, 'names': names, 'answers': [], 'change_id': None, 'next_id': None,
        'pending': False, 'started_at': now_iso(), 'rev': secrets.token_hex(8),
        'uncontrolled': _uncontrolled(ctx, agent)}
    try:
        session = _advance(data_dir, session, [], first=True)
    except Exception:
        _drop_if_nothing_open(data_dir)
        raise
    return {'session': _view(data_dir, session)}


def _drop_if_nothing_open(data_dir: Path) -> None:
    """A start that failed leaves no session unless a change may be open."""
    try:
        saved = _read_session(data_dir)
        if saved is None:
            return
        if _look(data_dir, saved)['kind'] in ('none', 'undone'):
            _delete(data_dir)
    except (ProblemSkillError, OSError, StoreError):
        return


def _check_ids(data: dict) -> None:
    if not _is_hex(data.get('session_id')):
        raise StoreError('session_id must be 32 lowercase hexadecimal characters')
    _check_rev_and_step(data)


def _check_rev_and_step(data: dict) -> None:
    rev = data.get('rev')
    if not isinstance(rev, str) or not _REV_RE.fullmatch(rev):
        raise StoreError('rev must be 16 lowercase hexadecimal characters')
    if 'step' in data and (type(data['step']) is not int or data['step'] < 0):
        raise StoreError('step must be a whole number')


def _current(data_dir: Path, data: dict) -> dict:
    """The open search for a request that carries its ``rev``; a stale one gets the current state."""
    _check_ids(data)
    session = _read_session(data_dir)
    if session is None:
        raise ProblemSkillError('no_session', 'No search is open.', status=409)
    _check_current(data_dir, data, session)
    return session


def _check_current(data_dir: Path, data: dict, session: dict) -> None:
    """Refuse a request for another search or a stale view, handing back the current state."""
    if data['session_id'] != session['id']:
        code, text = 'session_mismatch', 'This is not the open search.'
    elif data['rev'] != session['rev'] or ('step' in data and data['step'] != len(session['answers'])):
        code, text = 'step_mismatch', 'The search already moved on. Here is where it is now.'
    else:
        return
    raise ProblemSkillError(code, text, status=409, extra={'session': _view(data_dir, session)})


def _not_pending(session: dict) -> None:
    if session['pending']:
        raise ProblemSkillError(
            'pending', 'The last step was not set up. Try it again, or stop and put '
            'everything back.', status=409)


def _not_interrupted(data_dir: Path, session: dict) -> None:
    look = _look(data_dir, session)
    if look['kind'] not in ('ours', 'none'):
        raise _interrupted_error(session, look)


def _interrupted_error(session: dict, look: dict) -> ProblemSkillError:
    return ProblemSkillError('interrupted', look['reason'] or _FILE_CHANGED, status=409,
                             extra={'session': _public(session, _state_of(session), look)})


def _answer(data_dir: Path, data: object) -> dict:
    body = _fields(data, {'session_id', 'rev', 'answer'}, {'step'})
    if body['answer'] not in ANSWERS:
        raise StoreError('answer must be gone, still or unsure')
    session = _current(data_dir, body)
    _not_pending(session)
    if _state_of(session)['phase'] == 'done':
        raise ProblemSkillError('search_done', 'The search is finished.', status=409)
    if len(session['answers']) >= MAX_ANSWERS:
        raise ProblemSkillError('too_many_answers', 'This search has gone on too long. '
                                'Stop it and start again.', status=409)
    _not_interrupted(data_dir, session)
    session = _advance(data_dir, session, session['answers'] + [body['answer']])
    return {'session': _view(data_dir, session)}


def _back(data_dir: Path, data: object) -> dict:
    body = _fields(data, {'session_id', 'rev'}, {'step'})
    session = _current(data_dir, body)
    _not_pending(session)
    if not session['answers']:
        raise ProblemSkillError('first_step', 'This is the first step.', status=409)
    _not_interrupted(data_dir, session)
    session = _advance(data_dir, session, session['answers'][:-1])
    return {'session': _view(data_dir, session)}


def _resume(data_dir: Path, data: object) -> dict:
    """Try the saved step again, or carry on over a change someone else made, keeping it."""
    body = _fields(data, {'session_id', 'rev'}, {'step'})
    session = _current(data_dir, body)
    look = _look(data_dir, session)
    if look['kind'] == 'unavailable':
        raise ProblemSkillError('interrupted', look['reason'] or _NOT_LISTED, status=409)
    if not _carry_on(data_dir, session, look):
        return {'session': _view(data_dir, session)}
    session = _run_pending(data_dir, session, _state_of(session))
    return {'session': _view(data_dir, session)}


def _carry_on(data_dir: Path, session: dict, look: dict) -> bool:
    """Set the saved step up again; False when there is nothing to set up."""
    kind = look['kind']
    if kind == 'adopt':
        session.update(change_id=look['change_id'], pending=False, next_id=None)
        _save(data_dir, session)
        return False
    if kind in ('ours', 'none') and not session['pending']:
        return False
    if kind == 'changed':
        _recover_all(data_dir, session)
    elif kind == 'ours-pending':
        _undo_or_stop(data_dir, session, look['change_id'])
    _begin_step(data_dir, session)
    return True


def _left_off_text(names: list[str]) -> str:
    return (f'{len(names)} skill{"" if len(names) == 1 else "s"} may still be off.'
            if names else 'No skills are left off by this search.')


def _check_keepable(session: dict, state: dict) -> None:
    if state['result'] != 'found' or session['pending']:
        raise ProblemSkillError('cannot_keep', 'Only a found skill can be kept off.', status=409)


def _keep_off(data_dir: Path, session: dict) -> dict:
    state = _state_of(session)
    _check_keepable(session, state)
    look = _look(data_dir, session)
    if look['kind'] == 'changed':
        return _keep_off_over_edit(data_dir, session, state)
    _not_interrupted(data_dir, session)
    _delete(data_dir)
    return {'session': None, 'status': 'kept', 'change_id': session['change_id'],
            'left_off': state['off'],
            'message': 'The skill stays off in this project. Undo it in Project skills.'}


def _keep_off_over_edit(data_dir: Path, session: dict, state: dict) -> dict:
    """Keep the found skill off in a file someone else changed, and say what is true after it."""
    outcome = _recover_all(data_dir, session, off=set(state['off']))
    _keep_session_if_unchecked(outcome)
    _delete(data_dir)
    on = [name for name in state['off'] if name in set(outcome['not_off'])]
    return {'session': None, 'status': 'kept', 'change_id': None,
            'left_off': [name for name in state['off'] if name not in on],
            'still_off': outcome['still_off'], 'not_off': on, 'message': _kept_text(outcome)}


def _keep_session_if_unchecked(outcome: dict) -> None:
    """The write happened but could not be read back: say so and leave the search open to finish again."""
    if outcome['status'] == 'unchecked':
        raise ProblemSkillError('not_checked', skill_recovery.recovered_text(outcome), status=409,
                                extra={'may_be_off': outcome['where']})


def _kept_text(outcome: dict) -> str:
    """What is true after keeping the found skill off in a file someone else changed."""
    on = outcome['not_off']
    if on:
        text = (f'{skill_recovery.named(on)} could not be kept off, so '
                f'{"it is" if len(on) == 1 else "they are"} on. ')
    else:
        text = 'The skill stays off in this project. '
    if outcome['still_off']:
        text += (f'{len(outcome["still_off"])} other skill{"" if len(outcome["still_off"]) == 1 else "s"} '
                 f'could not be turned on: {skill_recovery.named(outcome["still_off"])}. ')
    else:
        text += 'Everything else is back on. '
    text += 'Something else changed the settings file, so Sneck kept that change.'
    if not on:
        text += ' Turn the skill back on in Project skills when you are done.'
    return text


def _needs_recovery(data_dir: Path, session: dict, look: dict) -> bool:
    """True when the exact undo is not possible and the skills must be turned on in the file as it is."""
    if look['kind'] in ('ours', 'adopt', 'ours-pending'):
        return not _put_back(data_dir, session, look['change_id'])
    return look['kind'] == 'changed'


def _put_everything_back(data_dir: Path, session: dict) -> dict:
    look = _look(data_dir, session)
    if look['kind'] == 'unavailable':
        raise ProblemSkillError('project_unavailable', look['reason'] or _NOT_LISTED, status=409,
                                extra={'may_be_off': _unreachable(session)})
    if _needs_recovery(data_dir, session, look):
        outcome = _recover_all(data_dir, session)
        _keep_session_if_unchecked(outcome)
        _delete(data_dir)
        return {'session': None, 'status': 'recovered', 'left_off': outcome['still_off'],
                'message': skill_recovery.recovered_text(outcome)}
    _delete(data_dir)
    return {'session': None, 'status': 'restored', 'left_off': [],
            'message': 'Everything is back as it was.'}


def _unreachable(session: dict) -> dict:
    state = _state_of(session)
    return {'project': session['project'], 'name': project_sets.project_name(session['project']),
            'agent': {'id': session['agent'], 'name': _label(session['agent'])},
            'count': len(state['off']), 'file': None}


def _finish(data_dir: Path, data: object) -> dict:
    body = _fields(data, {'session_id', 'rev'}, {'keep_off'})
    keep = body.get('keep_off', False)
    if not isinstance(keep, bool):
        raise StoreError('keep_off must be true or false')
    session = _current(data_dir, body)
    if keep:
        return _keep_off(data_dir, session)
    return _put_everything_back(data_dir, session)


def _where_text(where: dict) -> str:
    count = where['count']
    how = 'Some skills' if count is None else (f'{count} skill' if count == 1 else f'{count} skills')
    return f'{how} may still be off in {where["name"]} for {where["agent"]["name"]}.'


def _discard_damaged(data_dir: Path) -> dict:
    """Remove a file Sneck can't read, first putting back what the file still points to."""
    found = _salvage(data_dir)
    result: dict[str, Any] = {'session': None, 'status': 'discarded', 'left_off': [], 'may_be_off': None}
    if found is None:
        _delete(data_dir)
        result['message'] = ('The saved search was removed. Sneck could not read which project it '
                             'was in, so it can’t say whether skills are still off. Open Project '
                             'skills and check each project.')
        return result
    where = {'project': found['project'], 'name': project_sets.project_name(found['project']),
             'agent': {'id': found['agent'], 'name': _label(found['agent'])},
             'count': None if found['names'] is None else len(found['names']), 'file': None}
    try:
        done, text = _restore_salvaged(data_dir, found)
    except (ProblemSkillError, skill_recovery.RecoveryError, project_sets.ProjectSetError,
            OSError, StoreError):
        done, text = False, None
    _delete(data_dir)
    if done:
        return {**result, 'status': 'restored', 'message': text}
    result['may_be_off'] = where
    result['message'] = ('The saved search was removed. ' + (text + ' ' if text else '')
                         + _where_text(where) + ' Open Project skills to turn them on.')
    return result


def _restore_salvaged(data_dir: Path, found: dict) -> tuple[bool, str | None]:
    """Put back what a damaged file points to: ``(everything proven back, text to show)``.

    "Back as it was" is only said when at least one change was found and every one found
    is undone. A change whose record is gone, or a file someone else changed, is put right
    from the saved names when there are any; with none, nothing is claimed.
    """
    stub = {'project': found['project'], 'agent': found['agent'], 'names': found['names'] or [],
            'change_id': None, 'next_id': None, 'pending': False}
    real = _resolve(data_dir, stub)['real']
    needs_names = False
    for change_id in found['ids']:
        state = _group_state(data_dir, real, found['agent'], change_id)
        if state == 'applied' and not _put_back(data_dir, {**stub, 'change_id': change_id}, change_id):
            state = 'changed'
        if state in ('changed', 'missing'):
            needs_names = True
    if not found['ids']:
        return False, None
    if not needs_names:
        return True, 'Everything is back as it was.'
    if not found['names']:
        return False, None
    outcome = skill_recovery.recover(data_dir, found['project'], real, found['agent'],
                                     set(found['names']), count=len(found['names']))
    text = skill_recovery.recovered_text(outcome)
    clean = outcome['status'] == 'recovered'
    return clean, text


def _discard(data_dir: Path, data: object) -> dict:
    """Drop a damaged file, or a search whose project can no longer be reached."""
    body = _fields(data, set(), {'session_id'})
    try:
        session = _read_session(data_dir)
    except ProblemSkillError:
        return _discard_damaged(data_dir)
    if session is None:
        return {'session': None, 'status': 'discarded', 'left_off': [], 'may_be_off': None,
                'message': 'There was no saved search.'}
    if body.get('session_id') != session['id']:
        raise ProblemSkillError('session_mismatch', 'This is not the open search.', status=409)
    if _look(data_dir, session)['kind'] != 'unavailable':
        raise ProblemSkillError('session_ok', 'The saved search can be stopped normally. '
                                'Use Stop and put everything back.', status=409)
    where = _unreachable(session)
    _delete(data_dir)
    return {'session': None, 'status': 'discarded', 'left_off': [], 'may_be_off': where,
            'message': 'The saved search was removed. ' + _where_text(where)
                       + ' Add the folder back in What to track, then open Project skills.'}


_ACTIONS = {'start': _start, 'answer': _answer, 'back': _back, 'resume': _resume,
            'finish': _finish, 'discard': _discard}


def act(data_dir: Path, data: object) -> dict:
    """Run one action under the search's mutation lock."""
    if not isinstance(data, dict):
        raise StoreError('request body must be a JSON object')
    action = data.get('action')
    handler = _ACTIONS.get(action) if isinstance(action, str) else None
    if handler is None:
        raise StoreError('action must be start, answer, back, resume, finish or discard')
    data_dir = Path(data_dir)
    with mutation_lock(session_path(data_dir)):
        return _plainly(handler, data_dir, data)


def _plainly(handler: Callable[[Path, object], dict], data_dir: Path, data: object) -> dict:
    """Run one action; a failed write answers in plain words, never a raw error."""
    try:
        return handler(data_dir, data)
    except OSError as exc:
        code, text = skill_recovery.plain_os_error(exc)
        raise ProblemSkillError(code, text, status=409) from None
