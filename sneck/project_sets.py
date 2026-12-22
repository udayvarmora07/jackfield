"""Project skill sets: project discovery, observations and listing.

Plan, apply and undo live in ``project_plans.py``. This module validates that a
project is in ``tracking.json``, observes what each tracked agent would load and
reports the current project skill set without writing anything.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

from . import effective, native_profiles, native_state, paths, tracking
from .agents import AGENTS, config_root
from .errors import StoreError
from .native_profiles import NativeProfileError, inspect_native
from .names import validate_skill_name
from .report_text import bounded_text

AGENT_ORDER = tuple(agent for agent in AGENTS if agent != 'shared-agent-skills')
MODE = {'claude-code': 'write', 'gemini': 'write', 'opencode': 'write',
        'codex': 'launch', 'commandcode': 'manual',
        'cursor': 'unsupported', 'antigravity': 'unsupported'}
TARGET_SOURCE = {'claude-code': 'project-local', 'gemini': 'project',
                 'opencode': 'project', 'commandcode': 'project-local'}
SHARED_FILE = {'gemini': True, 'opencode': True}
SKILL_NAME_RULE = 'Sneck can only change names made of lowercase letters, digits and single hyphens.'
INVALID_NAME_REASON = SKILL_NAME_RULE + ' It cannot control this skill.'
MISMATCH_REASON = ('The folder is “{folder}” but the file says “{name}”. '
                   'Agents don’t agree on which name counts, so make the two match first.')
MISMATCH_OTHERS_REASON = ('The folder is “{folder}” but the file says “{name}”. '
                          'Other copies have other names. '
                          'Agents don’t agree on which name counts, so make the two match first.')
MISSING_FIELD_REASON = ('Its file has no {field}, so agents don’t agree on whether they read it. '
                        'Add one first.')
MISSING_BOTH_REASON = ('Sneck can’t read a name or a description in its file, so agents don’t agree '
                       'on whether they read it. Check the lines at the top of the file first.')


class ProjectSetError(StoreError):
    """A stable, user-facing project-skills error."""

    def __init__(self, code: str, message: str, *, status: int = 400, extra: dict | None = None):
        self.code = code
        self.message = message
        self.status = status
        self.extra = dict(extra or {})
        super().__init__(message)

    def as_dict(self) -> dict:
        return {'code': self.code, 'error': self.message, **self.extra}


def tracking_state(data_dir: Path) -> tuple[dict, str, set[str]]:
    document, state, _reason = tracking.load(Path(data_dir))
    view = tracking.TrackingView(document, state)
    return document, state, set(view.tracked)


def _project_name(folder: str) -> str:
    if folder == '~':
        return 'Home'
    try:
        name = tracking.expand_path(folder).name
    except (OSError, ValueError):
        name = ''
    return bounded_text(name or folder, 128)


def project_name(folder: str) -> str:
    """The short name of a listed project folder."""
    return _project_name(folder)


def _child_real(real: Path, name: str) -> Path:
    return tracking._real(real / name)


def shares_user_settings(real: Path, home: Path) -> bool:
    home_real = tracking._real(home)
    if real == home_real:
        return True
    claude_root = tracking._real(config_root('claude-code', home, blank_is_unset=True))
    gemini_root = tracking._real(home / '.gemini')
    if _child_real(real, '.claude') == claude_root or _child_real(real, '.gemini') == gemini_root:
        return True
    user_roots = {claude_root, gemini_root, tracking._real(home / '.commandcode'),
                  tracking._real(config_root('codex', home, blank_is_unset=True)),
                  tracking._real(home / '.config/opencode')}
    xdg = os.environ.get('XDG_CONFIG_HOME')
    if xdg:
        user_roots.add(tracking._real(Path(xdg).expanduser() / 'opencode'))
    return real in user_roots


def project_status(folder: str, data_dir: Path) -> tuple[str, str | None, Path]:
    path = tracking.expand_path(folder)
    real = tracking._real(path)
    home = tracking._home()
    data_real = tracking._real(Path(data_dir))
    if real == data_real or real.is_relative_to(data_real):
        return 'unreadable', "This is Sneck’s own data folder, so its settings can’t be changed here.", real
    try:
        info = real.stat()
    except FileNotFoundError:
        return 'missing', "This folder doesn’t exist.", real
    except OSError:
        return 'unreadable', "This folder can’t be read.", real
    if not stat.S_ISDIR(info.st_mode):
        return 'unreadable', 'This is not a folder.', real
    if shares_user_settings(real, home):
        return 'home', 'This folder holds your own user settings, so it can’t be set up as one project.', real
    if not os.access(real, os.R_OK | os.X_OK):
        return 'unreadable', "This folder can’t be read.", real
    try:
        with os.scandir(real):
            pass
    except OSError:
        return 'unreadable', "This folder can’t be read.", real
    return 'ok', None, real


def project_rows(data_dir: Path, folders: list[str], showing: str | None) -> list[dict]:
    rows = []
    for folder in folders:
        status, reason, _real = project_status(folder, data_dir)
        rows.append({'path': folder, 'name': _project_name(folder),
                     'showing': folder == showing, 'status': status, 'reason': reason})
    return rows


def project_writable(real: Path) -> bool:
    return os.access(real, os.W_OK | os.X_OK)


def resolve_listed(data_dir: Path, project: object) -> dict:
    if not isinstance(project, str) or not project:
        raise StoreError('project must be a non-empty string')
    document, state, tracked = tracking_state(data_dir)
    folders = document['projects']['folders']
    showing = document['projects']['showing']
    if project not in folders:
        raise ProjectSetError('project_not_listed', 'This folder is not in your project list.')
    status, reason, real = project_status(project, data_dir)
    writable = status == 'ok' and project_writable(real)
    write_reason = None
    if status != 'ok':
        write_reason = reason or "This project folder can’t be used."
    elif not writable:
        write_reason = "This folder is read-only. Sneck can’t change settings in it."
    return {'document': document, 'state': state, 'tracked': tracked, 'folders': folders,
            'showing': showing, 'project': project, 'status': status, 'reason': reason,
            'real': real, 'writable': writable, 'write_reason': write_reason}


def require_usable(resolved: dict) -> None:
    if resolved['status'] != 'ok':
        raise ProjectSetError('project_unavailable',
                              resolved['reason'] or "This project folder can’t be used.")


def _source_of(value: object, project_real: Path, home_real: Path, cache: dict) -> str:
    if not value:
        return 'other'
    key = str(value)
    if key in cache:
        return cache[key]
    try:
        resolved = Path(os.path.realpath(key))
    except (OSError, ValueError):
        source = 'other'
    else:
        if resolved == project_real or resolved.is_relative_to(project_real):
            source = 'project'
        elif resolved == home_real or resolved.is_relative_to(home_real):
            source = 'personal'
        else:
            source = 'other'
    cache[key] = source
    return source


def _add_instance(visible: dict, invalid: dict, instance: object,
                  project_real: Path, home_real: Path, source_cache: dict) -> None:
    if not isinstance(instance, dict):
        return
    raw = instance.get('name')
    if not isinstance(raw, str) or not raw:
        return
    described = instance.get('description')
    description = described if isinstance(described, str) else ''
    try:
        validate_skill_name(raw)
    except ValueError:
        invalid.setdefault(raw, INVALID_NAME_REASON)
        return
    entry = visible.setdefault(raw, {'description': '', 'sources': set(), 'path': ''})
    if not entry['description'] and description.strip():
        entry['description'] = description
    if not entry['path']:
        entry['path'] = str(instance.get('path') or instance.get('root') or '')
    entry['sources'].add(_source_of(instance.get('root') or instance.get('path'),
                                    project_real, home_real, source_cache))


def _missing_fields(instance: dict) -> set[str]:
    """Header fields missing from a copy skipped for that reason alone."""
    if instance.get('disabled') or instance.get('state') != 'invalid':
        return set()
    if instance.get('decode_error') or instance.get('link_escape'):
        return set()
    return {field for field in instance.get('missing_required') or ()
            if field in ('name', 'description')}


def _scan_sweep(sweep: dict, project_real: Path, home_real: Path,
                source_cache: dict) -> dict:
    visible: dict[str, dict] = {}
    invalid: dict[str, str] = {}
    mismatch: dict[str, set[str]] = {}
    missing: dict[str, set[str]] = {}
    for instance in sweep.get('loadable', ()):
        if not isinstance(instance, dict):
            continue
        _add_instance(visible, invalid, instance, project_real, home_real, source_cache)
        raw = instance.get('name')
        declared = instance.get('declared_name')
        if isinstance(raw, str) and raw in visible and isinstance(declared, str) and declared:
            mismatch.setdefault(raw, set()).add(declared)
    for instance in sweep.get('skipped', ()):
        if not isinstance(instance, dict):
            continue
        raw = instance.get('name')
        if not isinstance(raw, str) or not raw:
            continue
        fields = _missing_fields(instance)
        if not fields:
            continue
        if raw in invalid:
            continue
        try:
            validate_skill_name(raw)
        except ValueError:
            invalid.setdefault(raw, INVALID_NAME_REASON)
            continue
        missing.setdefault(raw, set()).update(fields)
    return {'visible': visible, 'invalid': invalid,
            'mismatch': mismatch, 'missing': missing}


def extract_visible(sweep: dict, project_real: Path, home_real: Path,
                    source_cache: dict) -> tuple[dict, dict]:
    visible: dict[str, dict] = {}
    invalid: dict[str, dict] = {}
    for instance in sweep.get('loadable', ()):
        _add_instance(visible, invalid, instance, project_real, home_real, source_cache)
    return visible, invalid


def agent_settings_candidates(agent: str, home: Path, project: Path) -> list[Path]:
    if agent == 'claude-code':
        return [home / '.claude/settings.json', project / '.claude/settings.json',
                project / '.claude/settings.local.json']
    if agent == 'gemini':
        paths_out = [home / '.gemini/settings.json', project / '.gemini/settings.json',
                     Path('/etc/gemini-cli/system-defaults.json'),
                     Path('/etc/gemini-cli/settings.json')]
        for env_name in ('GEMINI_CLI_SYSTEM_DEFAULTS_PATH', 'GEMINI_CLI_SYSTEM_SETTINGS_PATH'):
            value = os.environ.get(env_name)
            if value:
                paths_out.append(Path(value))
        return paths_out
    if agent == 'opencode':
        return [home / '.config/opencode/opencode.json', project / 'opencode.json',
                home / '.config/opencode/opencode.jsonc', project / 'opencode.jsonc',
                project / '.opencode/opencode.json', project / '.opencode/opencode.jsonc']
    if agent == 'commandcode':
        return [home / '.commandcode/settings.json', project / '.commandcode/settings.json',
                project / '.commandcode/settings.local.json']
    if agent == 'codex':
        return [config_root('codex', home, blank_is_unset=True) / 'config.toml']
    return []


def _target_turns_on(sources: list[dict], target_source: str | None, off_value: str) -> bool:
    return any(entry.get('source') == target_source and entry.get('status') == 'ok'
               and entry.get('declared') not in (None, off_value) for entry in sources)


def _claude_off_flags(sources: list[dict], target_source: str | None) -> tuple[bool, bool]:
    target_off = any(
        entry.get('source') == target_source and entry.get('status') == 'ok'
        and entry.get('declared') == 'off' for entry in sources)
    declarations = [entry.get('declared') for entry in sources
                    if entry.get('source') in ('user', 'project')
                    and entry.get('status') == 'ok' and 'declared' in entry]
    # The project-local file outranks both, so its own "on" settles the question.
    return target_off, (bool(declarations) and declarations[-1] == 'off'
                        and not _target_turns_on(sources, target_source, 'off'))


def _gemini_off_flags(sources: list[dict], target_source: str | None) -> tuple[bool, bool]:
    target_off = other_off = False
    for entry in sources:
        off = (entry.get('declared') == 'disabled'
               or entry.get('skills_enabled') is False
               or entry.get('admin_skills_enabled') is False)
        if entry.get('source') == target_source:
            target_off = off
        elif off:
            other_off = True
    return target_off, other_off


def _opencode_off_flags(sources: list[dict], target_source: str | None) -> tuple[bool, bool]:
    target_off = other_off = False
    for entry in sources:
        declared = entry.get('status') == 'ok' and entry.get('declared') == 'deny'
        if entry.get('source') == target_source:
            target_off = declared
        elif declared:
            other_off = True
    return target_off, other_off and not _target_turns_on(sources, target_source, 'deny')


def _commandcode_off_flags(sources: list[dict], target_source: str | None) -> tuple[bool, bool]:
    target_off = other_off = False
    for entry in sources:
        declared = entry.get('declared') == 'disabled'
        if entry.get('source') == target_source:
            target_off = declared
        elif declared:
            other_off = True
    return target_off, other_off


def off_sources(agent: str, observation: dict) -> tuple[bool, bool, bool]:
    sources = [entry for entry in observation.get('sources', ()) if isinstance(entry, dict)]
    unknown = any(entry.get('status') in ('invalid', 'unavailable') for entry in sources)
    target_source = TARGET_SOURCE.get(agent)
    if agent == 'claude-code':
        target_off, other_off = _claude_off_flags(sources, target_source)
    elif agent == 'gemini':
        target_off, other_off = _gemini_off_flags(sources, target_source)
    elif agent == 'opencode':
        target_off, other_off = _opencode_off_flags(sources, target_source)
    elif agent == 'commandcode':
        target_off, other_off = _commandcode_off_flags(sources, target_source)
    else:
        target_off = False
        other_off = any(entry.get('declared') == 'disabled' for entry in sources)
    return target_off, other_off, unknown


def observe_off(agent: str, names: set[str], home: Path, project: Path) -> tuple[set, set, str | None]:
    if not names or agent not in ('claude-code', 'gemini', 'opencode', 'commandcode', 'codex'):
        return set(), set(), None
    candidates = agent_settings_candidates(agent, home, project)
    if not any(os.path.lexists(path) for path in candidates):
        return set(), set(), None
    observations = native_state.observe_native_states(agent, sorted(names), home=home, project=project)
    target: set[str] = set()
    other: set[str] = set()
    unknown = False
    for name, observation in observations.items():
        target_off, other_off, source_unknown = off_sources(agent, observation)
        if target_off:
            target.add(name)
        if other_off:
            other.add(name)
        unknown = unknown or source_unknown
    reason = ("Some settings Sneck reads can’t be read, so which skills they turn off is Unknown."
              if unknown else None)
    return target, other, reason


def _quoted_names(names: list[str]) -> str:
    return ' and '.join(f'“{bounded_text(name, 128)}”' for name in names)


def _mismatch_reason(folder: str, declared: set[str]) -> str:
    names = sorted(declared)
    template = MISMATCH_OTHERS_REASON if len(names) > 1 else MISMATCH_REASON
    return template.format(folder=bounded_text(folder, 128),
                           name=bounded_text(names[0], 128))


def _missing_reason(fields: set[str]) -> str:
    if {'name', 'description'} <= fields:
        return MISSING_BOTH_REASON
    return MISSING_FIELD_REASON.format(
        field='name' if 'name' in fields else 'description')


def _collision_note(folder: str, others: list[str]) -> str:
    shown = _quoted_names(others)
    return bounded_text(
        f'Turning off {shown} could also turn off the skill in the folder '
        f'“{bounded_text(folder, 128)}”.', 300)


def _blocked_for(data: dict) -> set[str]:
    """Names one agent's own copies make unsafe to switch for that agent."""
    return set(data['mismatch']) | set(data['missing'])


def _match_key(agent: str, name: str) -> str:
    """How the agent compares names in its off list; Gemini CLI ignores case there."""
    return name.lower() if agent == 'gemini' else name


def _name_collisions(agent: str, data: dict) -> dict[str, list[str]]:
    """Switchable names of one agent that a differently named folder also declares."""
    switchable = set(data['visible']) - _blocked_for(data)
    by_key: dict[str, list[str]] = {}
    for name in switchable:
        by_key.setdefault(_match_key(agent, name), []).append(name)
    found: dict[str, list[str]] = {}
    for name, declared in data['mismatch'].items():
        others = sorted({other for value in declared
                         for other in by_key.get(_match_key(agent, value), ())})
        if others:
            found[name] = others
    return found


def _also_missing(fields: set[str] | None) -> str:
    if not fields:
        return ''
    return f" A copy also has no {' or '.join(sorted(fields, reverse=True))}; add that too."


def _agent_blocked_reasons(data: dict, collisions: dict[str, list[str]]) -> dict[str, str]:
    reasons = {name: _missing_reason(fields)
               for name, fields in data['missing'].items()}
    for name, declared in data['mismatch'].items():
        others = collisions.get(name, ())
        extra = f' Turning off {_quoted_names(others)} could also turn off this one.' if others else ''
        reasons[name] = _mismatch_reason(name, declared) + extra + _also_missing(data['missing'].get(name))
    return {name: bounded_text(reason, 512) for name, reason in reasons.items()}


def _apply_blocked(collected: dict) -> tuple[dict, dict, dict]:
    """Split each agent's names on its own copies, so agents never affect each other."""
    collisions = {agent: _name_collisions(agent, data) for agent, data in collected.items()}
    visible: dict[str, dict] = {}
    invalid: dict[str, dict] = {}
    notes: dict[str, list[str]] = {}
    for agent, data in collected.items():
        blocked = _blocked_for(data)
        own_reasons = _agent_blocked_reasons(data, collisions[agent])
        visible[agent] = {name: entry for name, entry in data['visible'].items()
                          if name not in blocked}
        invalid[agent] = {**data['invalid'], **{name: own_reasons[name] for name in blocked}}
        notes[agent] = [_collision_note(name, others)
                        for name, others in collisions[agent].items()]
    return visible, invalid, notes


def build_context(agents: list[str], project_real: Path) -> dict:
    """Observe visibility and current offs for one request; scans stay inside it."""
    home = paths.home_dir()
    home_real = tracking._real(home)
    source_cache: dict = {}
    scans: dict = {}
    collected: dict[str, dict] = {}
    for agent in agents:
        sweep = effective.visible_instances(agent, str(project_real), scans=scans)
        collected[agent] = _scan_sweep(sweep, project_real, home_real, source_cache)
    visible, invalid, notes = _apply_blocked(collected)
    off_target: dict[str, set] = {}
    off_other: dict[str, set] = {}
    unknown: dict[str, str | None] = {}
    for agent in agents:
        if MODE.get(agent) == 'unsupported':
            off_target[agent], off_other[agent], unknown[agent] = set(), set(), None
            continue
        target, other, reason = observe_off(agent, set(visible[agent]), home, project_real)
        off_target[agent], off_other[agent], unknown[agent] = target, other, reason
    return {'visible': visible, 'invalid': invalid,
            'notes': notes, 'off_target': off_target,
            'off_other': off_other, 'unknown': unknown}


def clear_sources(sources: set) -> list[str]:
    return [name for name in ('project', 'personal', 'other') if name in sources]


def skill_rows(ctx: dict, agents: list[str]) -> list[dict]:
    names = sorted({name for agent in agents for name in ctx['visible'][agent]})
    rows = []
    for name in names:
        found = [agent for agent in agents if name in ctx['visible'][agent]]
        on = [agent for agent in found
              if name not in ctx['off_target'][agent]
              and name not in ctx['off_other'][agent]]
        description = ''
        sources: set = set()
        for agent in found:
            entry = ctx['visible'][agent][name]
            if not description and entry['description'].strip():
                description = entry['description']
            sources.update(entry['sources'])
        rows.append({'name': name, 'description': bounded_text(description.strip(), 300),
                     'agents': found, 'on': on, 'sources': clear_sources(sources)})
    return rows


def not_controllable_rows(ctx: dict, agents: list[str]) -> list[dict]:
    """One row per skill and reason, listing only the agents that reason is true for."""
    grouped: dict[tuple[str, str], list[str]] = {}
    for agent in agents:
        for name in sorted(ctx['invalid'][agent]):
            reason = str(ctx['invalid'][agent][name])
            grouped.setdefault((name, reason), []).append(agent)
    return [{'name': bounded_text(name, 300), 'agents': found, 'reason': bounded_text(reason, 512)}
            for (name, reason), found in sorted(grouped.items())]


def agent_notes(agent: str) -> list[str]:
    if agent == 'claude-code':
        return ['Skills that come from Claude Code plugins are not affected.',
                'Start a new Claude Code session to see the change.']
    if agent == 'codex':
        return ['Your own Codex skill rules still apply. Where they disagree with this command, '
                'the command wins for that run.',
                'Start Codex with the command for this project.']
    if agent == 'gemini':
        return ['Skills disabled in your user settings stay off here.',
                'Untrusted workspaces may ignore project settings.',
                'Start a new Gemini CLI session to see the change.']
    if agent == 'opencode':
        return ['Other OpenCode config layers and per-agent rules are not checked here.']
    if agent == 'commandcode':
        return ['Whether this setting merges with other layers is unverified; review the file before editing.']
    return []


def agent_row_notes(agent: str, ctx: dict) -> list[str]:
    """The agent's fixed notes plus the name warnings found in this project."""
    return [*agent_notes(agent), *ctx.get('notes', {}).get(agent, ())]


def agent_home_folders(agent: str, home: Path) -> list[Path]:
    if agent == 'claude-code':
        return [config_root('claude-code', home, blank_is_unset=True)]
    if agent == 'codex':
        return [config_root('codex', home, blank_is_unset=True)]
    if agent == 'cursor':
        return [home / '.cursor']
    if agent == 'opencode':
        return [home / '.config/opencode']
    if agent == 'gemini':
        return [home / '.gemini']
    if agent == 'antigravity':
        return [home / '.gemini/config', home / '.gemini/antigravity-cli']
    if agent == 'commandcode':
        return [home / '.commandcode']
    return []


def agent_project_folders(agent: str, project: Path) -> list[Path]:
    if agent == 'claude-code':
        return [project / '.claude']
    if agent == 'codex':
        return [project / '.codex', project / '.agents']
    if agent == 'cursor':
        return [project / '.cursor']
    if agent == 'opencode':
        return [project / '.opencode', project / 'opencode.json']
    if agent == 'gemini':
        return [project / '.gemini']
    if agent == 'antigravity':
        return [project / '.agents', project / '.gemini']
    if agent == 'commandcode':
        return [project / '.commandcode']
    return []


def agent_found(agent: str, project: Path, home: Path) -> bool:
    candidates = agent_home_folders(agent, home) + agent_project_folders(agent, project)
    return any(path.is_dir() or path.is_file() for path in candidates)


def agent_file(agent: str, real_project: Path) -> str | None:
    if MODE.get(agent) not in ('write', 'manual'):
        return None
    relative = AGENTS[agent].settings
    if not relative:
        return None
    return tracking.display_path(real_project / relative)


def plain_blocked_reason(exc: NativeProfileError) -> str:
    text = str(exc).lower()
    if 'accepts at most' in text:
        return str(exc).replace("'", '’')
    if 'unavailable on this platform' in text:
        return ("Sneck can’t change project settings safely on this platform, such as Windows. "
                "Use the snippet by hand.")
    if 'not strict json' in text:
        return ("The settings file can’t be read as plain JSON, so which skills it turns off is "
                "Unknown. Sneck left it alone.")
    if 'not regular or exceeds' in text:
        return ("The settings file is not a regular file or is over 1 MiB, so which skills it turns "
                "off is Unknown. Sneck left it alone.")
    if 'additional opencode' in text:
        return ("This project has another OpenCode settings file, so which skills apply is Unknown. "
                "Merge this change by hand.")
    if 'link' in text or 'folder' in text:
        return ("A settings folder or file is a link or can’t be opened safely, so which skills it "
                "turns off is Unknown. Sneck left it alone.")
    if any(word in text for word in ('unexpected', 'dialect', 'format', 'permission', 'skill')):
        return ("The settings file uses a format Sneck doesn’t change, so which skills it turns off "
                "is Unknown. Sneck left it alone.")
    return ("Sneck can’t change this settings file safely, so which skills it turns off is Unknown. "
            "Use the snippet by hand.")


def agent_get_row(agent: str, ctx: dict, real_project: Path, home: Path,
                  writable: bool, write_reason: str | None) -> dict:
    mode = MODE.get(agent, 'unsupported')
    found = agent_found(agent, real_project, home)
    status = 'ok'
    reason = None
    if mode == 'unsupported':
        status = 'blocked'
        reason = f'Sneck knows no documented project setting for {native_profiles.agent_label(agent)}.'
    elif mode == 'write' and not writable:
        status = 'blocked'
        reason = write_reason or "This folder can’t be changed."
    elif mode == 'write':
        try:
            inspect_native(real_project, agent)
        except NativeProfileError as exc:
            status = 'blocked'
            reason = plain_blocked_reason(exc)
    unknown = ctx['unknown'].get(agent)
    if unknown and status == 'ok':
        reason = unknown
    visible = set(ctx['visible'][agent])
    off = len(ctx['off_target'][agent] & visible)
    elsewhere = len(ctx['off_other'][agent] & visible)
    notes = agent_row_notes(agent, ctx)
    return {
        'id': agent, 'name': native_profiles.agent_label(agent), 'mode': mode,
        'found': found, 'selected': found and mode != 'unsupported',
        'file': agent_file(agent, real_project), 'shared_file': SHARED_FILE.get(agent, False),
        'status': status, 'reason': reason, 'visible': len(visible),
        'off': off, 'off_elsewhere': elsewhere, 'notes': notes,
    }


def get_project_skills(data_dir: Path, project: str | None = None) -> dict:
    data_dir = Path(data_dir)
    document, _state, tracked = tracking_state(data_dir)
    folders = document['projects']['folders']
    showing = document['projects']['showing']
    rows = project_rows(data_dir, folders, showing)
    if project is None:
        return {'projects': rows}
    if not isinstance(project, str) or project not in folders:
        raise ProjectSetError('project_not_listed', 'This folder is not in your project list.')
    row = next(item for item in rows if item['path'] == project)
    if row['status'] != 'ok':
        return {'projects': rows, 'project': project, 'writable': False,
                'write_reason': row['reason'], 'agents': [], 'skills': [],
                'not_controllable': [], 'last_change': None}
    _status, _reason, real = project_status(project, data_dir)
    writable = project_writable(real)
    write_reason = None if writable else "This folder is read-only. Sneck can’t change settings in it."
    agents = [agent for agent in AGENT_ORDER if agent in tracked]
    ctx = build_context(agents, real)
    home = paths.home_dir()
    agent_rows = [agent_get_row(agent, ctx, real, home, writable, write_reason)
                  for agent in agents]
    from . import project_plans
    return {
        'projects': rows, 'project': project, 'writable': writable,
        'write_reason': write_reason, 'agents': agent_rows,
        'skills': skill_rows(ctx, agents),
        'not_controllable': not_controllable_rows(ctx, agents),
        'last_change': project_plans.last_change(data_dir, real),
    }


def preview_project_skills(data_dir: Path, data: dict) -> dict:
    from . import project_plans
    return project_plans.preview_project_skills(data_dir, data)


def apply_project_skills(data_dir: Path, data: dict) -> dict:
    from . import project_plans
    return project_plans.apply_project_skills(data_dir, data)


def undo_project_skills(data_dir: Path, data: dict) -> dict:
    from . import project_plans
    return project_plans.undo_project_skills(data_dir, data)
