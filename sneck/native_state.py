"""Read-only observations of selected native agent settings; never evidence of effective loading."""
from __future__ import annotations

import json
import os
import stat
import sys
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .agents import AGENTS, config_root
from .file_reads import FileTooLarge, NotRegularFile, SymlinkNotAllowed, read_regular_file, unique_keys
from .hygiene_base import current_home_prefix, redacted_path
from .paths import home_dir
from .validator import MAX_COMBINED_DESCRIPTION

MAX_CONFIG_BYTES = 1024 * 1024
MAX_RULES = 10_000
MAX_OPENCODE_RULES = 256
MAX_PATTERN = 512
MAX_GEMINI_DISABLED = 1_000
_CLAUDE_VALUES = frozenset(('on', 'name-only', 'user-invocable-only', 'off'))
_OPENCODE_VALUES = frozenset(('allow', 'ask', 'deny'))

#: Defaults for the per-entry description cap and the context-window share of the skill
#: listing (docs/34); a settings file that declares one wins.
DEFAULT_LISTING_MAX_DESC_CHARS = MAX_COMBINED_DESCRIPTION
DEFAULT_LISTING_BUDGET_FRACTION = 0.01
MAX_LISTING_MAX_DESC_CHARS = 1_000_000
#: The environment variable Claude Code documents as a fixed character budget.
LISTING_BUDGET_ENV = 'SLASH_COMMAND_TOOL_CHAR_BUDGET'
_CLAUDE_LISTING_KEYS = ('skillListingMaxDescChars', 'skillListingBudgetFraction')
_CLAUDE_REASON = 'Managed, CLI, and plugin settings are not observed.'
#: Gemini CLI system settings files are documented for Linux only, so the other
#: platforms are reported ``unavailable`` rather than guessed at.
_GEMINI_SYSTEM_SOURCES = (
    ('system-defaults', '/etc/gemini-cli/system-defaults.json',
     'GEMINI_CLI_SYSTEM_DEFAULTS_PATH'),
    ('system', '/etc/gemini-cli/settings.json',
     'GEMINI_CLI_SYSTEM_SETTINGS_PATH'),
)
_GEMINI_REASON = (
    'Environment variables and CLI arguments rank above these settings files '
    'and are not observed. Gemini documents disabling by exact skill name; '
    'case sensitivity is not documented. Workspace settings may be ignored '
    'in untrusted workspaces.'
)
_GEMINI_NON_LINUX = 'Documented settings path is Linux-only; not observed here.'
#: Codex ``[[skills.config]]`` entries (docs/34, "Codex").  Only the user file
#: is read: CLI flags, profiles, managed requirements and project files are not.
MAX_CODEX_ENTRIES = 1_000
_CODEX_REASON = (
    'Only $CODEX_HOME/config.toml (default ~/.codex/config.toml) is read; CLI '
    'flags, profiles, managed requirements and project configuration are not '
    'observed. A path entry matches one SKILL.md; a name entry matches every '
    'skill with that name; the last matching entry wins.'
)
#: ``[skills.bundled] enabled = false`` turns off every bundled system skill
#: (learn.chatgpt.com/docs/build-skills: "To turn off all bundled system
#: skills for the current project, add this setting to its trusted
#: .codex/config.toml"; "Restart Codex after changing the configuration.").
_CODEX_BUNDLED_REASON = (
    'Only the project .codex/config.toml (when a project is supplied) and '
    '$CODEX_HOME/config.toml (default ~/.codex/config.toml) are checked, in '
    'that order. Project trust, CLI flags, profiles and managed requirements '
    'are not observed; Codex reads its effective settings at startup.'
)
#: OpenCode reads a top-level ``skills`` array in any opencode.json/jsonc
#: (opencode.ai/docs/skills: "Add more local directories or HTTP catalogs
#: with the skills array"; relative paths resolve from the working
#: directory, ``~/`` from home, ``http(s)://`` as an HTTP catalog).
_OPENCODE_SKILLS_REASON = (
    'Configured paths are listed as written (home paths shown as ~/...), '
    'never scanned or counted here; HTTP catalogs are never fetched, so '
    'their skills are not observed. Ancestor, environment, remote, '
    'per-agent and managed settings are not observed.'
)


unique_object = unique_keys(lambda: ValueError('duplicate key'))


def _load(path: Path | None) -> tuple[str, dict | None]:
    if path is None:
        return 'unobserved', None
    try:
        data = read_regular_file(path, MAX_CONFIG_BYTES)
        value = json.loads(data.decode('utf-8'), object_pairs_hook=unique_object)
        if not isinstance(value, dict):
            return 'unavailable', None
        return 'ok', value
    except FileNotFoundError:
        return 'missing', None
    except (OSError, UnicodeError, ValueError, RecursionError):
        return 'unavailable', None



def _jsonc_text(text: str) -> str:
    result = []
    i = 0
    quoted = False
    while i < len(text):
        char = text[i]
        if quoted:
            result.append(char)
            if char == '\\' and i + 1 < len(text):
                i += 1
                result.append(text[i])
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
            result.append(char)
        elif text.startswith('//', i):
            i = text.find('\n', i)
            if i < 0:
                break
            result.append('\n')
        elif text.startswith('/*', i):
            end = text.find('*/', i + 2)
            if end < 0:
                raise ValueError('unterminated comment')
            result.append(' ')
            i = end + 1
        else:
            result.append(char)
        i += 1
    text = ''.join(result)
    result = []
    i = 0
    quoted = False
    while i < len(text):
        char = text[i]
        if quoted:
            result.append(char)
            if char == '\\' and i + 1 < len(text):
                i += 1
                result.append(text[i])
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
            result.append(char)
        elif char == ',':
            j = i + 1
            while j < len(text) and text[j] in ' \t\r\n':
                j += 1
            if j == len(text) or text[j] not in '}]':
                result.append(char)
        else:
            result.append(char)
        i += 1
    return ''.join(result)


def _load_jsonc(path: Path | None) -> tuple[str, dict | None]:
    if path is None:
        return 'unobserved', None
    try:
        data = read_regular_file(path, MAX_CONFIG_BYTES)
        value = json.loads(_jsonc_text(data.decode('utf-8')), object_pairs_hook=unique_object)
        return ('ok', value) if isinstance(value, dict) else ('unavailable', None)
    except FileNotFoundError:
        return 'missing', None
    except (OSError, UnicodeError, ValueError, RecursionError):
        return 'unavailable', None


def _prepare_opencode(config: dict) -> tuple[str, object]:
    status, legacy = _prepare_rules('opencode', config)
    if status != 'ok':
        return status, None
    if 'permissions' not in config:
        return 'ok', ('legacy', legacy)
    rules = config['permissions']
    if not isinstance(rules, list):
        return 'invalid', None
    if len(rules) > MAX_OPENCODE_RULES:
        return 'unavailable', None
    selected = []
    for item in rules:
        if not isinstance(item, dict) or not isinstance(item.get('action'), str):
            return 'invalid', None
        if item['action'] != 'skill':
            continue
        resource, effect = item.get('resource'), item.get('effect')
        if (not isinstance(resource, str) or len(resource) > MAX_PATTERN
                or not isinstance(effect, str) or effect not in _OPENCODE_VALUES):
            return 'invalid', None
        selected.append((resource, effect))
    return 'ok', ('v2', (legacy, selected))


def _match_opencode(rules: tuple, name: str) -> dict:
    dialect, value = rules
    if dialect == 'legacy':
        return _match_rules('opencode', value, name)
    legacy, selected = value
    result = _match_rules('opencode', legacy, name)
    for pattern, effect in selected:
        if glob_match(pattern, name):
            result = {'declared': effect, 'matched_pattern': json.dumps(pattern, ensure_ascii=True)[1:-1]}
    return result


def _prepare_commandcode(config: dict) -> tuple[str, object]:
    names = config.get('disabledSkills', [])
    if isinstance(names, list) and len(names) > MAX_GEMINI_DISABLED:
        return 'unavailable', None
    names = _gemini_names(names)
    return ('ok', names) if names is not None else ('invalid', None)

def glob_match(pattern: str, text: str) -> bool:
    """Match only * and ?; bracket syntax is literal."""
    p = t = 0
    star = -1
    retry = 0
    while t < len(text):
        if p < len(pattern) and (pattern[p] == '?' or pattern[p] == text[t]):
            p += 1
            t += 1
        elif p < len(pattern) and pattern[p] == '*':
            star = p
            p += 1
            retry = t
        elif star >= 0:
            retry += 1
            t = retry
            p = star + 1
        else:
            return False
    return all(char == '*' for char in pattern[p:])


def _prepare_rules(consumer: str | None, config: dict) -> tuple[str, object]:
    if consumer == 'claude-code':
        rules = config.get('skillOverrides', {})
        allowed = _CLAUDE_VALUES
    else:
        permission = config.get('permission', {})
        if not isinstance(permission, dict):
            return 'invalid', None
        if 'skill' not in permission:
            return 'ok', None
        rules = permission['skill']
        allowed = _OPENCODE_VALUES
        if isinstance(rules, str):
            return ('ok', rules) if rules in allowed else ('invalid', None)
    if not isinstance(rules, dict):
        return 'invalid', None
    limit = MAX_OPENCODE_RULES if consumer == 'opencode' else MAX_RULES
    if len(rules) > limit:
        return 'unavailable', None
    if any(len(key) > MAX_PATTERN or not isinstance(value, str) or value not in allowed for key, value in rules.items()):
        return 'invalid', None
    return 'ok', rules


def _match_rules(consumer: str | None, rules: str | dict | None, name: str) -> dict:
    if rules is None:
        return {}
    if isinstance(rules, str):
        return {'declared': rules}
    if consumer == 'claude-code':
        return {'declared': rules[name]} if name in rules else {}
    result = {}
    for pattern, value in rules.items():
        if glob_match(pattern, name):
            result['declared'] = value
            result['matched_pattern'] = json.dumps(pattern, ensure_ascii=True)[1:-1]
    return result


def _gemini_system_entry(source: str, default: str, env_name: str) -> tuple:
    configured = os.environ.get(env_name)
    if configured:
        return source, Path(configured), None
    if sys.platform.startswith('linux'):
        return source, Path(default), None
    return source, None, _GEMINI_NON_LINUX


def _gemini_files(home: Path, project: Path | None) -> list[tuple]:
    """Lowest to highest precedence."""
    return [
        _gemini_system_entry(*_GEMINI_SYSTEM_SOURCES[0]),
        ('user', home / '.gemini/settings.json', None),
        ('project', project / AGENTS['gemini'].settings if project else None, None),
        _gemini_system_entry(*_GEMINI_SYSTEM_SOURCES[1]),
    ]


def _gemini_names(value: object) -> frozenset | None:
    if not isinstance(value, list):
        return None
    names = set()
    for item in value:
        if not isinstance(item, str) or not item or len(item) > MAX_PATTERN:
            return None
        names.add(item)
    return frozenset(names)


def _lowered(names: frozenset) -> frozenset:
    return frozenset(name.lower() for name in names)


def _gemini_flags(config: dict) -> tuple:
    """Never raises."""
    invalid: list = []
    disabled: frozenset = frozenset()
    skills_enabled = None
    admin_enabled = None
    skills = config.get('skills')
    if skills is not None:
        if not isinstance(skills, dict):
            invalid.append('skills')
        else:
            if 'disabled' in skills:
                names = _gemini_names(skills['disabled'])
                if names is None:
                    invalid.append('skills.disabled')
                else:
                    disabled = _lowered(names)
            if 'enabled' in skills:
                if isinstance(skills['enabled'], bool):
                    skills_enabled = skills['enabled']
                else:
                    invalid.append('skills.enabled')
    admin = config.get('admin')
    if admin is not None:
        if not isinstance(admin, dict):
            invalid.append('admin')
        else:
            admin_skills = admin.get('skills')
            if admin_skills is not None:
                if not isinstance(admin_skills, dict):
                    invalid.append('admin.skills')
                elif 'enabled' in admin_skills:
                    if isinstance(admin_skills['enabled'], bool):
                        admin_enabled = admin_skills['enabled']
                    else:
                        invalid.append('admin.skills.enabled')
    return invalid, disabled, skills_enabled, admin_enabled


def _prepare_gemini_source(source: str, status: str, config: dict | None) -> dict:
    if config is None:
        return {'source': source, 'status': status}
    skills = config.get('skills')
    raw_names = skills.get('disabled') if isinstance(skills, dict) else None
    if isinstance(raw_names, list) and len(raw_names) > MAX_GEMINI_DISABLED:
        return {'source': source, 'status': 'unavailable'}
    invalid, disabled, skills_enabled, admin_enabled = _gemini_flags(config)
    if invalid:
        return {'source': source, 'status': 'invalid', 'invalid_keys': invalid}
    entry = {'source': source, 'status': 'ok'}
    if disabled:
        entry['disabled_names'] = disabled
    if skills_enabled is not None:
        entry['skills_enabled'] = skills_enabled
    if admin_enabled is not None:
        entry['admin_skills_enabled'] = admin_enabled
    return entry


def _prepare_gemini_batch(home: Path, project: Path | None) -> list[dict]:
    prepared = []
    for source, path, unavailable in _gemini_files(home, project):
        if unavailable is not None:
            prepared.append({'source': source, 'status': 'unavailable', 'reason': unavailable})
            continue
        status, config = _load(path)
        prepared.append(_prepare_gemini_source(source, status, config))
    return prepared


def _gemini_evidence(name: str, entry: dict) -> dict:
    evidence = {'source': entry['source'], 'status': entry['status']}
    if entry['status'] == 'ok':
        # Gemini CLI lower-cases both sides (skillManager.ts, setDisabledSkills).
        if name.lower() in entry.get('disabled_names', ()):
            evidence['declared'] = 'disabled'
        for key in ('skills_enabled', 'admin_skills_enabled'):
            if key in entry:
                evidence[key] = entry[key]
    elif entry.get('invalid_keys'):
        evidence['invalid_keys'] = list(entry['invalid_keys'])
    elif entry.get('reason'):
        evidence['reason'] = entry['reason']
    return evidence


def _last_boolean(sources: list[dict], key: str) -> bool | None:
    value = None
    for entry in sources:
        if key in entry:
            value = entry[key]
    return value


def _gemini_observation(name: str, prepared: list[dict]) -> dict:
    sources = [_gemini_evidence(name, entry) for entry in prepared]
    skills_enabled = _last_boolean(sources, 'skills_enabled')
    admin_enabled = _last_boolean(sources, 'admin_skills_enabled')
    disabled = (any(entry.get('declared') == 'disabled' for entry in sources)
                or skills_enabled is False or admin_enabled is False)
    result = {
        'consumer': 'gemini',
        'effective_state': 'unknown',
        # Environment variables and CLI arguments outrank every file and are not observed.
        'partial': True,
        'sources': sources,
        'observed_setting': 'disabled' if disabled else 'not disabled by the files read',
        'reason': _GEMINI_REASON,
    }
    if skills_enabled is not None:
        result['skills_enabled'] = skills_enabled
    if admin_enabled is not None:
        result['admin_skills_enabled'] = admin_enabled
    return result


def observe_native_states(consumer: str | None, names: list[str], *, home: Path | None = None,
                          project: Path | None = None) -> dict:
    if not names:
        return {}
    home = home_dir() if home is None else Path(home)
    project = Path(project) if project is not None else None
    if consumer == 'gemini':
        prepared = _prepare_gemini_batch(home, project)
        return {name: _gemini_observation(name, prepared) for name in names}
    files: list[tuple[str, Path | None]] = []
    if consumer == 'claude-code':
        files = [('user', home / '.claude/settings.json'),
                 ('project', project / '.claude/settings.json' if project else None),
                 ('project-local', project / AGENTS['claude-code'].settings if project else None)]
        reason = _CLAUDE_REASON
    elif consumer == 'opencode':
        files = [('user', home / '.config/opencode/opencode.json'),
                 ('project', project / AGENTS['opencode'].settings if project else None),
                 ('user-jsonc', home / '.config/opencode/opencode.jsonc'),
                 ('project-jsonc', project / 'opencode.jsonc' if project else None),
                 ('project-dotdir', project / '.opencode/opencode.json' if project else None),
                 ('project-dotdir-jsonc', project / '.opencode/opencode.jsonc' if project else None)]
        reason = 'Ancestor, environment, remote, per-agent, and managed settings are not observed; cross-file rule merging is not inferred.'
    elif consumer == 'commandcode':
        files = [('user', home / '.commandcode/settings.json'),
                 ('project', project / '.commandcode/settings.json' if project else None),
                 ('project-local', project / AGENTS['commandcode'].settings if project else None)]
        reason = 'Layer merging and other settings sources are not verified; declarations are not effective state.'
    elif consumer == 'codex':
        states = observe_codex_states([(name, None) for name in names], home=home)
        return dict(zip(names, states))
    else:
        reason = 'native settings observation is unsupported for this consumer'
    prepared_sources = []
    for source, path in files:
        status, config = (_load_jsonc(path) if consumer == 'opencode' else _load(path))
        rules = None
        if config is not None:
            if consumer == 'opencode':
                status, rules = _prepare_opencode(config)
            elif consumer == 'commandcode':
                status, rules = _prepare_commandcode(config)
            else:
                status, rules = _prepare_rules(consumer, config)
        prepared_sources.append((source, status, rules))
    return {name: _observation(consumer, name, reason, prepared_sources) for name in names}


def _observation(consumer: str | None, name: str, reason: str, prepared: list) -> dict:
    result: dict = {'consumer': consumer, 'effective_state': 'unknown', 'partial': True,
                    'sources': [], 'reason': reason}
    for source, status, rules in prepared:
        entry = {'source': source, 'status': status}
        if status == 'ok':
            if consumer == 'opencode':
                entry.update(_match_opencode(rules, name))
            elif consumer == 'commandcode':
                if name in rules:
                    entry['declared'] = 'disabled'
            else:
                entry.update(_match_rules(consumer, rules, name))
        result['sources'].append(entry)
    # ``unobserved`` must not suppress an observed declaration; an unread project
    # file could still override it, so ``partial`` stays true.
    if consumer == 'claude-code' and all(
        e['status'] in ('ok', 'missing', 'unobserved') for e in result['sources']
    ):
        declarations = [e['declared'] for e in result['sources'] if 'declared' in e]
        if declarations:
            result['observed_setting'] = declarations[-1]
    return result


def observe_native_state(consumer: str, name: str, *, home: Path | None = None,
                         project: Path | None = None) -> dict:
    return observe_native_states(consumer, [name], home=home, project=project)[name]


def _listing_cap(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 < value <= MAX_LISTING_MAX_DESC_CHARS else None


def _listing_fraction(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if 0.0 < value <= 1.0 else None


def _listing_entry(source: str, path: Path | None) -> dict:
    status, config = _load(path)
    entry: dict = {'source': source, 'status': status}
    if config is None:
        return entry
    declared: dict = {}
    cap = _listing_cap(config.get('skillListingMaxDescChars'))
    if cap is not None:
        declared['skillListingMaxDescChars'] = cap
    fraction = _listing_fraction(config.get('skillListingBudgetFraction'))
    if fraction is not None:
        declared['skillListingBudgetFraction'] = fraction
    if declared:
        entry['declared'] = declared
    invalid = sorted(key for key in _CLAUDE_LISTING_KEYS if key in config and key not in declared)
    if invalid:
        entry['invalid_keys'] = invalid
    return entry


def _last_declared(sources: list[dict], key: str):
    value = None
    for entry in sources:
        declared = entry.get('declared')
        if isinstance(declared, dict) and key in declared:
            value = declared[key]
    return value


def _env_budget() -> dict:
    raw = os.environ.get(LISTING_BUDGET_ENV)
    if raw is None:
        return {'status': 'unset', 'value': None}
    text = raw.strip()
    if not (text.isascii() and text.isdigit()) or int(text) <= 0:
        # The value is never echoed: this report is rendered in a terminal.
        return {'status': 'invalid', 'value': None, 'reason': 'not a positive integer'}
    return {'status': 'set', 'value': int(text)}


def observe_claude_listing(*, home: Path | None = None,
                           project: Path | None = None) -> dict:
    home = home_dir() if home is None else Path(home)
    project = Path(project) if project is not None else None
    files = [('user', home / '.claude/settings.json'),
             ('project', project / '.claude/settings.json' if project else None),
             ('project-local', project / AGENTS['claude-code'].settings if project else None)]
    sources = [_listing_entry(source, path) for source, path in files]
    return {
        'consumer': 'claude-code',
        'effective_state': 'unknown',
        'partial': any(entry['status'] in ('unavailable', 'invalid') for entry in sources),
        'sources': sources,
        'max_desc_chars': _last_declared(sources, 'skillListingMaxDescChars'),
        'budget_fraction': _last_declared(sources, 'skillListingBudgetFraction'),
        'env_budget': _env_budget(),
        'reason': _CLAUDE_REASON,
    }


def _load_toml(path: Path) -> tuple[str, dict | None]:
    try:
        data = read_regular_file(path, MAX_CONFIG_BYTES)
        return 'ok', tomllib.loads(data.decode('utf-8'))
    except FileNotFoundError:
        return 'missing', None
    except (OSError, UnicodeError, ValueError, RecursionError):
        return 'unavailable', None


def _codex_config_path(home: Path) -> Path:
    return config_root('codex', home, blank_is_unset=True) / 'config.toml'


def _codex_omit_descriptions(config: dict) -> dict | None:
    if 'features' not in config:
        return None
    features = config.get('features')
    if not isinstance(features, dict):
        return {'status': 'invalid', 'value': None}
    if 'omit_skill_descriptions' not in features:
        return None
    value = features.get('omit_skill_descriptions')
    if type(value) is not bool:
        return {'status': 'invalid', 'value': None}
    return {'status': 'ok', 'value': value}


def _codex_plugin_config(plugins: dict) -> dict | None:
    default_enabled = True
    default = plugins.get('_default')
    if default is not None:
        if not isinstance(default, dict) or type(default.get('enabled')) is not bool:
            return None
        default_enabled = default['enabled']
    effective: dict = {}
    for key, value in plugins.items():
        if key == '_default':
            continue
        if not isinstance(key, str) or not key or not isinstance(value, dict):
            return None
        enabled = value.get('enabled')
        if enabled is None:
            effective[key] = default_enabled
        elif type(enabled) is bool:
            effective[key] = enabled
        else:
            return None
    return effective


def _codex_source_config(config: dict, result: dict) -> None:
    skills = config.get('skills', {})
    if 'bundled' in skills:
        bundled = skills.get('bundled')
        if isinstance(bundled, dict) and type(bundled.get('enabled')) is bool:
            result['bundled_skills_enabled'] = bundled['enabled']
        else:
            result['bundled_skills_status'] = 'invalid'
    if 'plugins' not in config:
        return
    plugins = config.get('plugins')
    effective = _codex_plugin_config(plugins) if isinstance(plugins, dict) else None
    if effective is None:
        result['plugins_status'] = 'invalid'
    else:
        result['plugins'] = effective


def _codex_listing_observation(status: str, config: dict | None) -> dict:
    result: dict[str, Any] = {'status': status, 'max_context_tokens': None}
    if config is None:
        return result
    omit = _codex_omit_descriptions(config)
    if omit is not None:
        result['omit_skill_descriptions'] = omit
    skills = config.get('skills', {})
    if not isinstance(skills, dict):
        return {**result, 'status': 'invalid'}
    _codex_source_config(config, result)
    value = skills.get('max_context_tokens')
    if 'max_context_tokens' not in skills:
        return result
    if type(value) is not int or not 0 < value <= 2 * sys.maxsize + 1:
        return {**result, 'status': 'invalid'}
    return {**result, 'max_context_tokens': min(value, 10_000)}


def observe_codex_listing(*, home: Path | None = None) -> dict:
    """A positive ``skills.max_context_tokens`` replaces the 2% default and is capped at
    10,000 by Codex (docs/46); bad or unreadable settings leave the budget unknown.
    """
    status, config = _load_toml(_codex_config_path(home_dir() if home is None else Path(home)))
    return _codex_listing_observation(status, config)


def _read_config(path: Path, *, jsonc: bool) -> tuple[str, dict | None]:
    """Bounded config read distinguishing bad content from a refused read.

    Returns ``ok``/``missing``/``invalid``/``unavailable``: malformed,
    undecodable or non-object content is ``invalid``; an oversized,
    non-regular or otherwise unreadable file is ``unavailable``. Like the
    other native readers here, a final symlink to a regular file is
    followed within the same byte bound.
    """
    try:
        data = read_regular_file(path, MAX_CONFIG_BYTES)
    except FileNotFoundError:
        return 'missing', None
    except (FileTooLarge, NotRegularFile, SymlinkNotAllowed, OSError):
        return 'unavailable', None
    try:
        text = data.decode('utf-8')
        value = json.loads(_jsonc_text(text), object_pairs_hook=unique_object) if jsonc else tomllib.loads(text)
    except (UnicodeError, ValueError, RecursionError):
        return 'invalid', None
    return ('ok', value) if isinstance(value, dict) else ('invalid', None)


def _codex_bundled_entry(source: str, path: Path) -> dict | None:
    """One file's ``[skills.bundled]`` declaration, or ``None`` when it makes none."""
    status, config = _read_config(path, jsonc=False)
    if status == 'missing':
        return None
    if config is None:
        return {'source': source, 'status': status}
    if not isinstance(config.get('skills', {}), dict):
        return {'source': source, 'status': 'invalid'}
    declared: dict = {}
    _codex_source_config(config, declared)
    if 'bundled_skills_enabled' in declared:
        return {'source': source, 'status': 'ok', 'enabled': declared['bundled_skills_enabled']}
    if declared.get('bundled_skills_status') == 'invalid':
        return {'source': source, 'status': 'invalid'}
    return None


def observe_codex_bundled(*, home: Path | None = None,
                           project: Path | None = None) -> dict | None:
    """Read-only ``[skills.bundled] enabled`` observation (G6).

    ``None`` when no read file declares the setting, so a user without it
    sees no change. The project declaration is reported first if present;
    a present-but-unreadable or invalid file makes the state ``unknown``
    rather than falling back to the other file.
    """
    entries = []
    if project is not None:
        entry = _codex_bundled_entry('project', Path(project) / '.codex' / 'config.toml')
        if entry is not None:
            entries.append(entry)
    entry = _codex_bundled_entry('user', _codex_config_path(home_dir() if home is None else Path(home)))
    if entry is not None:
        entries.append(entry)
    if not entries:
        return None
    enabled = entries[0].get('enabled')
    state = 'unknown' if enabled is None else ('enabled' if enabled else 'disabled')
    return {'consumer': 'codex', 'effective_state': 'unknown', 'partial': True,
            'state': state, 'enabled': enabled, 'sources': entries,
            'reason': _CODEX_BUNDLED_REASON}


def _catalog_url(value: str) -> str:
    """Scheme, host and path only: userinfo, query and fragment never reported."""
    try:
        parts = urlsplit(value)
        port = f':{parts.port}' if parts.port else ''
        host = parts.hostname or ''
    except ValueError:
        return '<redacted catalog url>'
    return f'{parts.scheme}://{host}{port}{parts.path}'


def _opencode_skill_value(value: object, home_prefix: str) -> dict | None:
    if not isinstance(value, str) or not value or len(value) > MAX_PATTERN or '\x00' in value:
        return None
    if value.lower().startswith(('http://', 'https://')):
        return {'kind': 'http-catalog', 'url': _catalog_url(value), 'observed': False}
    return {'kind': 'local', 'path': redacted_path(value, home_prefix)}


def _opencode_skills_source(source: str, path: Path, home_prefix: str) -> dict | None:
    """One config file's ``skills`` array, or ``None`` when it declares none."""
    status, config = _read_config(path, jsonc=True)
    if status == 'missing':
        return None
    if config is None:
        return {'source': source, 'status': status, 'skills': []}
    if 'skills' not in config:
        return None
    values = config['skills']
    if not isinstance(values, list):
        return {'source': source, 'status': 'invalid', 'skills': []}
    if len(values) > MAX_OPENCODE_RULES:
        return {'source': source, 'status': 'unavailable', 'skills': []}
    listed = [_opencode_skill_value(item, home_prefix) for item in values]
    if any(item is None for item in listed):
        return {'source': source, 'status': 'invalid', 'skills': []}
    return {'source': source, 'status': 'ok', 'skills': listed}


def _opencode_config_files(home_path: Path, project: Path | None) -> list[tuple[str, Path | None]]:
    """The same six files ``observe_native_states`` reads rules from."""
    return [('user', home_path / '.config/opencode/opencode.json'),
            ('project', project / AGENTS['opencode'].settings if project else None),
            ('user-jsonc', home_path / '.config/opencode/opencode.jsonc'),
            ('project-jsonc', project / 'opencode.jsonc' if project else None),
            ('project-dotdir', project / '.opencode/opencode.json' if project else None),
            ('project-dotdir-jsonc', project / '.opencode/opencode.jsonc' if project else None)]


def observe_opencode_skills(*, home: Path | None = None,
                            project: Path | None = None) -> dict | None:
    """Read-only listing of OpenCode ``skills`` array entries (G7).

    ``None`` when no read file declares ``skills``, so a user without it
    sees no change. Entries are listed, never scanned, counted or
    fetched; HTTP catalogs are marked unobserved.
    """
    home_path = home_dir() if home is None else Path(home)
    project_path = Path(project) if project is not None else None
    home_prefix = current_home_prefix(home_path)
    sources = []
    for source, path in _opencode_config_files(home_path, project_path):
        if path is None:
            continue
        entry = _opencode_skills_source(source, path, home_prefix)
        if entry is not None:
            sources.append(entry)
    if not sources:
        return None
    return {'consumer': 'opencode', 'effective_state': 'unknown', 'partial': True,
            'scanned': False, 'sources': sources, 'reason': _OPENCODE_SKILLS_REASON}


def _codex_rule(entry: object) -> tuple | None:
    if not isinstance(entry, dict) or not isinstance(entry.get('enabled'), bool):
        return None
    selectors = [key for key in ('path', 'name') if key in entry]
    if len(selectors) != 1 or not isinstance(entry[selectors[0]], str):
        return None
    value = entry[selectors[0]]
    if not value or len(value) > MAX_PATTERN or '\x00' in value:
        return None
    if selectors[0] == 'path':
        expanded = os.path.expanduser(value)
        if not os.path.isabs(expanded):
            return None
        value = os.path.realpath(expanded)
    return selectors[0], value, entry['enabled']


def _prepare_codex(home: Path) -> dict:
    status, config = _load_toml(_codex_config_path(home))
    prepared: dict = {'status': status, 'rules': [], 'invalid_entries': 0}
    if config is None:
        return prepared
    skills = config.get('skills', {})
    entries = skills.get('config', []) if isinstance(skills, dict) else None
    if not isinstance(entries, list):
        prepared['status'] = 'invalid'
        return prepared
    if len(entries) > MAX_CODEX_ENTRIES:
        prepared['status'] = 'unavailable'
        return prepared
    for entry in entries:
        rule = _codex_rule(entry)
        if rule is None:
            prepared['invalid_entries'] += 1
        else:
            prepared['rules'].append(rule)
    return prepared


MAX_DEAD_ENTRIES = 50


def _dead_entry_problem(value: str) -> tuple[str | None, str | None]:
    target = Path(os.path.realpath(os.path.expanduser(value)))
    try:
        mode = target.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return 'missing', None
    except OSError:
        return None, None  # unreadable: Codex may still match it, so say nothing
    if stat.S_ISDIR(mode):
        document = target / 'SKILL.md'
        return 'folder', str(document) if document.is_file() else None
    return (None, None) if target.name == 'SKILL.md' else ('not-skill-document', None)


def _dead_entries(entries: list) -> list[dict]:
    dead = []
    for index, entry in enumerate(entries):
        rule = _codex_rule(entry)
        if rule is None or rule[0] != 'path':
            continue
        problem, suggested = _dead_entry_problem(entry['path'])
        if problem:
            dead.append({'index': index, 'path': entry['path'], 'enabled': rule[2],
                         'problem': problem, 'suggested_path': suggested})
    return dead


def codex_config_dead_entries(*, home: Path | None = None) -> dict:
    """Codex matches ``path`` only against a ``SKILL.md`` file; other entries
    silently do nothing (openai/codex#51044).
    """
    path = _codex_config_path(home_dir() if home is None else Path(home))
    status, config = _load_toml(path)
    report = {'state': status, 'config_path': str(path), 'entries': [], 'total': 0, 'omitted': 0}
    if config is None:
        return report
    skills = config.get('skills', {})
    entries = skills.get('config', []) if isinstance(skills, dict) else None
    if not isinstance(entries, list) or len(entries) > MAX_CODEX_ENTRIES:
        report['state'] = 'invalid' if not isinstance(entries, list) else 'unavailable'
        return report
    dead = _dead_entries(entries)
    report.update(state='observed', entries=dead[:MAX_DEAD_ENTRIES], total=len(dead),
                  omitted=max(0, len(dead) - MAX_DEAD_ENTRIES))
    return report


# Codex reads ``agents/openai.yaml`` beside SKILL.md; ``policy.allow_implicit_invocation:
# false`` marks the skill ``hidden_from_prompt`` (codex-rs/skills/src/metadata.rs and
# codex-rs/ext/skills/src/provider/host.rs, read 2026-11-13), so the model never sees
# it in the listing and only ``$name`` reaches it (openai/codex#23454).
MAX_CODEX_METADATA_BYTES = 64 * 1024
_YAML_BOOLEANS = {'true': True, 'True': True, 'TRUE': True,
                  'false': False, 'False': False, 'FALSE': False}


def _strip_yaml_comment(line: str) -> str:
    for index, char in enumerate(line):
        if char == '#' and (index == 0 or line[index - 1] in ' \t'):
            return line[:index].rstrip()
    return line.rstrip()


def _flow_policy_value(rest: str) -> str | None:
    if not (rest.startswith('{') and rest.endswith('}')):
        return None
    for item in rest[1:-1].split(','):
        key, sep, value = item.partition(':')
        if sep and key.strip() == 'allow_implicit_invocation':
            return value.strip()
    return None


def _block_policy_value(lines: list[str]) -> str | None:
    child_indent = None
    for line in lines:
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(' '))
        if indent == 0:
            return None
        child_indent = indent if child_indent is None else child_indent
        key, sep, value = line.strip().partition(':')
        if indent == child_indent and sep and key == 'allow_implicit_invocation':
            return value.strip()
    return None


def _policy_value(text: str) -> str | None:
    lines = [_strip_yaml_comment(line) for line in text.splitlines()]
    for index, line in enumerate(lines):
        key, sep, rest = line.partition(':')
        if sep and key == 'policy' and not line.startswith((' ', '\t')):
            rest = rest.strip()
            return _flow_policy_value(rest) if rest else _block_policy_value(lines[index + 1:])
    return None


def codex_implicit_invocation(skill_dir: Path) -> dict:
    """Whether Codex offers this skill to the model, from ``agents/openai.yaml``.

    ``state``: ``allowed``, ``explicit_only`` or ``unread``. Never follows a
    link.
    """
    folder = Path(skill_dir) / 'agents'
    path = folder / 'openai.yaml'
    try:
        if folder.is_symlink():
            return {'state': 'unread', 'reason': 'agents folder is a link'}
        if not os.path.lexists(path):
            return {'state': 'allowed'}
        data = read_regular_file(path, MAX_CODEX_METADATA_BYTES, follow_symlinks=False)
        text = data.decode('utf-8')
    except (OSError, ValueError) as exc:
        return {'state': 'unread', 'reason': type(exc).__name__}
    raw = _policy_value(text)
    if raw is None:
        return {'state': 'allowed'}
    value = _YAML_BOOLEANS.get(raw)  # a quoted value is a string, not Codex's bool
    if value is None:
        return {'state': 'unread', 'reason': 'unrecognised allow_implicit_invocation value'}
    return {'state': 'allowed' if value else 'explicit_only'}


def _codex_match(name: str, document: Path | None, rules: list, resolved: dict) -> tuple | None:
    match = None
    for selector, value, enabled in rules:
        if selector == 'name':
            hit = value == name
        elif document is None:
            hit = False
        else:
            if 'path' not in resolved:
                resolved['path'] = os.path.realpath(document)
            hit = resolved['path'] == value
        if hit:
            match = (selector, enabled)
    return match


def _codex_observation(name: str, document: Path | None, prepared: dict) -> dict:
    evidence = {'source': 'user', 'status': prepared['status']}
    if prepared['invalid_entries']:
        evidence['invalid_entries'] = prepared['invalid_entries']
    result = {'consumer': 'codex', 'effective_state': 'unknown', 'partial': True,
              'sources': [evidence], 'reason': _CODEX_REASON}
    if prepared['status'] not in ('ok', 'missing'):
        return result
    match = _codex_match(name, document, prepared['rules'], {})
    if match is None:
        result['observed_setting'] = 'not disabled by the files read'
        return result
    evidence['declared'] = 'enabled' if match[1] else 'disabled'
    evidence['matched_selector'] = match[0]
    result['observed_setting'] = evidence['declared']
    return result


def observe_codex_states(entries: list[tuple[str, Path | None]], *,
                         home: Path | None = None) -> list[dict]:
    """A ``None`` document can still be matched by a ``name`` entry, never by a ``path`` entry."""
    if not entries:
        return []
    prepared = _prepare_codex(home_dir() if home is None else Path(home))
    return [_codex_observation(name, document, prepared) for name, document in entries]


def observe_native_entries(consumer: str | None, entries: list[tuple[str, Path | None]], *,
                           home: Path | None = None, project: Path | None = None) -> list[dict]:
    """Rows align with *entries*."""
    if consumer == 'codex':
        return observe_codex_states(entries, home=home)
    states = observe_native_states(consumer, [name for name, _ in entries], home=home, project=project)
    return [states[name] for name, _ in entries]
