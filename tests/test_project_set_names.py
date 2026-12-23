"""Project skills whose folder name and header name disagree, or lack required header fields."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
from platform_needs import needs_project_writes
import contextlib
import itertools
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from sneck import project_sets, tracking

AGENTS = ('claude-code', 'codex', 'opencode', 'gemini', 'commandcode')
WRITE_AGENTS = ('claude-code', 'gemini', 'opencode')
PROJECT_ROOTS = {
    'claude-code': '.claude/skills',
    'codex': '.agents/skills',
    'opencode': '.opencode/skills',
    'gemini': '.gemini/skills',
    'commandcode': '.commandcode/skills',
}
HOME_ROOTS = {
    'claude-code': '.claude/skills',
    'codex': '.agents/skills',
    'opencode': '.config/opencode/skills',
    'gemini': '.gemini/skills',
    'commandcode': '.commandcode/skills',
}
MISMATCH_REASON = (
    'The folder is “alpha” but the file says “beta”. '
    'Agents don’t agree on which name counts, so make the two match first.'
)


class ProjectCase:
    def __init__(self, home: Path, data: Path, project: Path):
        self.home = home
        self.data = data
        self.project = project
        self.display = tracking.display_path(project)

    def project_root(self, agent: str) -> Path:
        return self.project / PROJECT_ROOTS[agent]

    def home_root(self, agent: str) -> Path:
        return self.home / HOME_ROOTS[agent]

    def add(self, base: Path, folder: str, name: object = 'same',
            description: object = 'Does a job. Use when testing.', raw: str | None = None) -> Path:
        directory = Path(base) / folder
        directory.mkdir(parents=True, exist_ok=True)
        if raw is None:
            shown = folder if name == 'same' else name
            lines = ['---']
            if shown is not None:
                lines.append(f'name: {shown}')
            if description is not None:
                lines.append(f'description: {description}')
            lines.append('---')
            raw = '\n'.join(lines) + '\nBody text.\n'
        (directory / 'SKILL.md').write_text(raw, encoding='utf-8')
        return directory

    def get(self) -> dict:
        return project_sets.get_project_skills(self.data, self.display)

    def preview(self, keep: list[str], agents: list[str]) -> dict:
        return project_sets.preview_project_skills(self.data, {
            'project': self.display, 'keep': list(keep), 'agents': list(agents)})

    def apply(self, keep: list[str], agents: list[str], plan_id: str) -> dict:
        return project_sets.apply_project_skills(self.data, {
            'project': self.display, 'keep': list(keep), 'agents': list(agents),
            'plan_id': plan_id})

    def undo(self, change_id: str) -> dict:
        return project_sets.undo_project_skills(self.data, {
            'project': self.display, 'change_id': change_id})


@contextlib.contextmanager
def project_case(agents: list[str] | tuple[str, ...] = AGENTS):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        home = root / 'home'
        home.mkdir(mode=0o700)
        data = home / 'sneck-data'
        data.mkdir(mode=0o700)
        project = home / 'work/app'
        project.mkdir(parents=True)
        env = mock.patch.dict(os.environ, {
            'HOME': str(home),
            'SNECK_DATA': str(data),
            'XDG_DATA_HOME': str(home / '.local/share'),
            'XDG_CONFIG_HOME': str(home / '.config'),
            'CODEX_HOME': str(home / '.codex'),
        })
        with env:
            display = tracking.display_path(project)
            document = {
                'version': 1, 'revision': 0,
                'agents': {'chosen': True, 'tracked': list(agents), 'seen': [],
                           'count_projects': {}},
                'custom_agents': [],
                'projects': {'folders': [display], 'showing': display},
                'tool_groups': {'add-skills': True, 'check-setup': True, 'ai-assist': True},
            }
            tracking.settings_path(data).write_text(json.dumps(document, indent=2) + '\n')
            yield ProjectCase(home, data, project)


class ProjectSkillNameTests(unittest.TestCase):
    def test_mismatched_folder_is_not_controllable_for_each_agent(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'alpha', name='beta')
                case.add(case.project_root(agent), 'good')
                payload = case.get()
                self.assertEqual([row['name'] for row in payload['skills']], ['good'])
                self.assertEqual(len(payload['not_controllable']), 1)
                row = payload['not_controllable'][0]
                self.assertEqual(row['name'], 'alpha')
                self.assertEqual(row['agents'], [agent])
                self.assertEqual(row['reason'], MISMATCH_REASON)
                agent_row = next(item for item in payload['agents'] if item['id'] == agent)
                self.assertEqual(agent_row['visible'], 1)

    def test_case_only_folder_and_header_difference_is_a_mismatch(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'alpha', name='Alpha')
                payload = case.get()
                self.assertEqual(payload['skills'], [])
                self.assertEqual(len(payload['not_controllable']), 1)
                row = payload['not_controllable'][0]
                self.assertEqual(row['name'], 'alpha')
                self.assertEqual(
                    row['reason'],
                    'The folder is “alpha” but the file says “Alpha”. '
                    'Agents don’t agree on which name counts, so make the two match first.')

    def test_missing_required_header_field_is_not_controllable(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'nodesc', description=None)
                case.add(case.project_root(agent), 'noname', name=None)
                case.add(case.project_root(agent), 'good')
                plain = case.project_root(agent) / 'plain'
                plain.mkdir(parents=True)
                (plain / 'SKILL.md').write_text('---\nname: [broken\n---\nx\n')
                payload = case.get()
                self.assertEqual([row['name'] for row in payload['skills']], ['good'])
                rows = {row['name']: row for row in payload['not_controllable']}
                self.assertEqual(set(rows), {'nodesc', 'noname', 'plain'})
                self.assertIn('can’t read a name or a description', rows['plain']['reason'])
                self.assertEqual(rows['nodesc']['agents'], [agent])
                self.assertEqual(
                    rows['nodesc']['reason'],
                    'Its file has no description, so agents don’t agree on whether they read it. '
                    'Add one first.')
                self.assertEqual(
                    rows['noname']['reason'],
                    'Its file has no name, so agents don’t agree on whether they read it. '
                    'Add one first.')

    def test_unreadable_and_disabled_copies_stay_ignored(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'good')
                off = case.project_root(agent) / 'off'
                off.mkdir(parents=True)
                (off / 'SKILL.md.disabled').write_text(
                    '---\nname: beta\ndescription: Off.\n---\nBody.\n', encoding='utf-8')
                bad = case.project_root(agent) / 'unreadable'
                bad.mkdir(parents=True)
                (bad / 'SKILL.md').write_bytes(b'---\nname: bad\ndescription: \xff\n---\n')
                payload = case.get()
                self.assertEqual([row['name'] for row in payload['skills']], ['good'])
                self.assertEqual(payload['not_controllable'], [])

    def test_two_copies_where_only_one_mismatches(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'alpha')
                case.add(case.home_root(agent), 'alpha', name='beta')
                payload = case.get()
                self.assertEqual(payload['skills'], [])
                self.assertEqual(len(payload['not_controllable']), 1)
                row = payload['not_controllable'][0]
                self.assertEqual(row['name'], 'alpha')
                self.assertEqual(row['agents'], [agent])
                self.assertEqual(row['reason'], MISMATCH_REASON)

    def test_mismatch_blocks_only_the_agents_that_read_that_copy(self):
        with project_case(list(AGENTS)) as case:
            case.add(case.project_root('claude-code'), 'keepme')
            case.add(case.project_root('claude-code'), 'alpha')
            case.add(case.project_root('gemini'), 'alpha', name='beta')
            payload = case.get()
            rows = {row['name']: row for row in payload['skills']}
            self.assertEqual(sorted(rows), ['alpha', 'keepme'])
            self.assertIn('claude-code', rows['alpha']['agents'])
            self.assertNotIn('gemini', rows['alpha']['agents'])
            blocked = next(item for item in payload['not_controllable'] if item['name'] == 'alpha')
            self.assertEqual(blocked['agents'], ['gemini'])
            self.assertEqual(blocked['reason'], MISMATCH_REASON)

    def test_list_and_preview_agree_for_every_choice_of_agents(self):
        with project_case(list(AGENTS)) as case:
            for agent in AGENTS:
                case.add(case.project_root(agent), 'keepme')
                case.add(case.project_root(agent), 'plain-' + agent)
            case.add(case.project_root('claude-code'), 'alpha')
            case.add(case.project_root('gemini'), 'alpha', name='beta')
            case.add(case.project_root('codex'), 'gamma', description=None)
            case.add(case.project_root('opencode'), 'gamma')
            rows = case.get()['skills']
            for size in range(1, len(AGENTS) + 1):
                for chosen in itertools.combinations(AGENTS, size):
                    preview = case.preview(['keepme'], list(chosen))
                    for row in preview['agents']:
                        listed = sorted(item['name'] for item in rows
                                        if row['id'] in item['agents'] and item['name'] != 'keepme')
                        self.assertEqual(row['turn_off'], listed, (chosen, row['id']))

    def test_several_header_names_names_the_first_and_says_there_are_others(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'alpha', name='beta')
                case.add(case.home_root(agent), 'alpha', name='gamma')
                payload = case.get()
                row = payload['not_controllable'][0]
                self.assertEqual(row['name'], 'alpha')
                self.assertEqual(
                    row['reason'],
                    'The folder is “alpha” but the file says “beta”. '
                    'Other copies have other names. '
                    'Agents don’t agree on which name counts, so make the two match first.')

    def test_header_name_matching_a_choosable_folder_is_a_named_danger(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'beta')
                case.add(case.project_root(agent), 'alpha', name='beta')
                payload = case.get()
                self.assertEqual([row['name'] for row in payload['skills']], ['beta'])
                row = payload['not_controllable'][0]
                self.assertEqual(row['name'], 'alpha')
                self.assertEqual(
                    row['reason'],
                    MISMATCH_REASON + ' Turning off “beta” could also turn off this one.')
                agent_row = next(item for item in payload['agents'] if item['id'] == agent)
                warning = 'Turning off “beta” could also turn off the skill in the folder “alpha”.'
                self.assertIn(warning, agent_row['notes'])
                self.assertIn(warning, case.preview([], [agent])['agents'][0]['notes'])

    def test_gemini_collision_warning_ignores_case(self):
        with project_case(['gemini']) as exact:
            exact.add(exact.project_root('gemini'), 'beta')
            exact.add(exact.project_root('gemini'), 'alpha', name='beta')
            exact_preview = exact.preview([], ['gemini'])
        with project_case(['gemini']) as folded:
            folded.add(folded.project_root('gemini'), 'beta')
            folded.add(folded.project_root('gemini'), 'alpha', name='Beta')
            payload = folded.get()
            row = payload['not_controllable'][0]
            self.assertEqual(
                row['reason'],
                'The folder is “alpha” but the file says “Beta”. '
                'Agents don’t agree on which name counts, so make the two match first. '
                'Turning off “beta” could also turn off this one.')
            agent_row = next(item for item in payload['agents'] if item['id'] == 'gemini')
            warning = 'Turning off “beta” could also turn off the skill in the folder “alpha”.'
            self.assertIn(warning, agent_row['notes'])
            preview = folded.preview([], ['gemini'])
            self.assertEqual(preview['agents'][0]['notes'], exact_preview['agents'][0]['notes'])

    def test_case_folding_collision_warning_is_gemini_only(self):
        for agent in AGENTS:
            if agent == 'gemini':
                continue
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'beta')
                case.add(case.project_root(agent), 'alpha', name='Beta')
                payload = case.get()
                row = payload['not_controllable'][0]
                self.assertEqual(
                    row['reason'],
                    'The folder is “alpha” but the file says “Beta”. '
                    'Agents don’t agree on which name counts, so make the two match first.')
                self.assertNotIn('Turning off', row['reason'])
                agent_row = next(item for item in payload['agents'] if item['id'] == agent)
                self.assertNotIn('Turning off', ' '.join(agent_row['notes']))

    def test_not_controllable_rows_keep_each_agents_own_reason(self):
        with project_case(['claude-code', 'gemini']) as case:
            case.add(case.project_root('claude-code'), 'alpha', description=None)
            case.add(case.project_root('gemini'), 'alpha', name='beta')
            payload = case.get()
            rows = payload['not_controllable']
            self.assertEqual(len(rows), 2)
            self.assertEqual([row['name'] for row in rows], ['alpha', 'alpha'])
            reasons = {row['agents'][0]: row['reason'] for row in rows}
            self.assertEqual(
                reasons['claude-code'],
                'Its file has no description, so agents don’t agree on whether they read it. '
                'Add one first.')
            self.assertEqual(reasons['gemini'], MISMATCH_REASON)
            self.assertEqual(case.get()['not_controllable'], rows)

    def test_second_problem_of_one_agent_is_named_too(self):
        with project_case(['claude-code']) as case:
            case.add(case.project_root('claude-code'), 'alpha', name='beta')
            case.add(case.home_root('claude-code'), 'alpha', description=None)
            rows = case.get()['not_controllable']
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['reason'],
                             MISMATCH_REASON + ' A copy also has no description; add that too.')

    def test_same_reason_agents_share_one_not_controllable_row(self):
        with project_case(['claude-code', 'gemini']) as case:
            for agent in ('claude-code', 'gemini'):
                case.add(case.project_root(agent), 'alpha', name='beta')
            rows = case.get()['not_controllable']
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['name'], 'alpha')
            self.assertEqual(rows[0]['agents'], ['claude-code', 'gemini'])
            self.assertEqual(rows[0]['reason'], MISMATCH_REASON)

    def test_reason_is_bounded_for_a_long_header_name(self):
        with project_case(['claude-code']) as case:
            case.add(case.project_root('claude-code'), 'alpha', name='x' * 2000)
            payload = case.get()
            row = payload['not_controllable'][0]
            self.assertLessEqual(len(row['reason']), 512)
            self.assertIn('…', row['reason'])
            self.assertNotIn('\x00', row['reason'])


class ProjectSkillNamePlanTests(unittest.TestCase):
    def test_preview_apply_and_undo_never_write_an_uncontrollable_name(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'deploy')
                case.add(case.project_root(agent), 'alpha', name='beta')
                case.add(case.project_root(agent), 'gamma', name='delta')
                payload = case.get()
                self.assertEqual([row['name'] for row in payload['skills']], ['deploy'])
                preview = case.preview(['deploy', 'alpha'], [agent])
                self.assertEqual(preview['missing'], ['alpha'])
                self.assertFalse(preview['changes'])
                agent_row = preview['agents'][0]
                self.assertEqual(agent_row['turn_off'], [])
                self.assertEqual(agent_row['stay_on'], ['deploy'])
                self.assertEqual(agent_row['turn_on'], [])
                applied = case.apply(['deploy', 'alpha'], [agent], preview['plan_id'])
                self.assertEqual(applied['status'], 'no-change')
                self.assertIsNone(applied['change_id'])

                kept_only_bad = case.preview(['alpha'], [agent])
                self.assertEqual(kept_only_bad['missing'], ['alpha'])
                bad_row = kept_only_bad['agents'][0]
                self.assertEqual(bad_row['turn_off'], ['deploy'])
                self.assertNotIn('alpha', bad_row['turn_off'])
                self.assertNotIn('gamma', bad_row['turn_off'])

    def test_missing_field_name_in_keep_is_reported_missing(self):
        for agent in AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'deploy')
                case.add(case.project_root(agent), 'nodesc', description=None)
                preview = case.preview(['deploy', 'nodesc'], [agent])
                self.assertEqual(preview['missing'], ['nodesc'])
                self.assertFalse(preview['changes'])
                self.assertEqual(preview['agents'][0]['turn_off'], [])

    @needs_project_writes
    def test_apply_and_undo_leave_uncontrollable_names_out_of_settings(self):
        for agent in WRITE_AGENTS:
            with self.subTest(agent=agent), project_case([agent]) as case:
                case.add(case.project_root(agent), 'keepme')
                case.add(case.project_root(agent), 'dropme')
                case.add(case.project_root(agent), 'alpha', name='beta')
                case.add(case.project_root(agent), 'nodesc', description=None)
                preview = case.preview(['keepme', 'alpha', 'nodesc'], [agent])
                self.assertEqual(preview['missing'], ['alpha', 'nodesc'])
                self.assertTrue(preview['changes'])
                self.assertEqual(preview['agents'][0]['turn_off'], ['dropme'])
                applied = case.apply(
                    ['keepme', 'alpha', 'nodesc'], [agent], preview['plan_id'])
                self.assertEqual(applied['status'], 'applied')
                settings_file = Path(tracking.expand_path(preview['agents'][0]['file']))
                text = settings_file.read_text(encoding='utf-8')
                self.assertIn('dropme', text)
                self.assertNotIn('alpha', text)
                self.assertNotIn('nodesc', text)
                undone = case.undo(applied['change_id'])
                self.assertEqual(undone['status'], 'undone')
                after = settings_file.read_text(encoding='utf-8') if settings_file.exists() else ''
                self.assertNotIn('dropme', after)
                self.assertNotIn('alpha', after)
                self.assertNotIn('nodesc', after)

    @needs_project_writes
    def test_gemini_disabled_names_ignore_case(self):
        with project_case(['gemini']) as case:
            for name in ('alpha', 'beta'):
                case.add(case.project_root('gemini'), name)
            path = case.project / '.gemini/settings.json'
            path.parent.mkdir(parents=True, exist_ok=True)
            before = json.dumps({'skills': {'disabled': ['ALPHA', 'Other']}})
            path.write_text(before)
            on = {row['name']: row['on'] for row in case.get()['skills']}
            self.assertEqual(on, {'alpha': [], 'beta': ['gemini']})
            row = case.preview(['beta'], ['gemini'])['agents'][0]
            self.assertEqual((row['status'], row['turn_off']), ('no-change', []))
            row = case.preview(['alpha'], ['gemini'])['agents'][0]
            self.assertEqual((row['turn_on'], row['turn_off']), (['alpha'], ['beta']))
            preview = case.preview(['alpha'], ['gemini'])
            applied = case.apply(['alpha'], ['gemini'], preview['plan_id'])
            self.assertEqual(json.loads(path.read_text())['skills']['disabled'], ['Other', 'beta'])
            case.undo(applied['change_id'])
            self.assertEqual(path.read_text(), before)

    def test_codex_preview_counts_only_real_changes(self):
        with project_case(['codex']) as case:
            for name in ('alpha', 'beta', 'gamma'):
                case.add(case.project_root('codex'), name)
            config = case.home / '.codex/config.toml'
            config.parent.mkdir(parents=True, exist_ok=True)
            config.write_text('[[skills.config]]\nname = "alpha"\nenabled = false\n')
            row = case.preview(['beta', 'gamma'], ['codex'])['agents'][0]
            self.assertEqual((row['status'], row['turn_off'], row['command']),
                             ('no-change', [], None))
            row = case.preview(['beta'], ['codex'])['agents'][0]
            self.assertEqual((row['status'], row['turn_off']), ('manual-step', ['gamma']))
            # The command names every off skill, so it holds if config.toml changes later.
            self.assertIn('alpha', row['command'])

    def test_thousand_skills_timing(self):
        with project_case(['claude-code']) as case:
            base = case.project_root('claude-code')
            for index in range(1000):
                case.add(base, f'skill-{index:04d}')
            started = time.perf_counter()
            payload = case.get()
            elapsed = time.perf_counter() - started
            self.assertEqual(len(payload['skills']), 1000)
            self.assertEqual(payload['not_controllable'], [])
            self.assertLess(elapsed, 10.0)


if __name__ == '__main__':
    unittest.main()
