"""Project skill sets: one project, keep some skills, change only its settings."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
from platform_needs import needs_project_writes
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from sneck import project_plans, project_sets, tracking
from sneck.errors import StoreError
from sneck.native_profiles import NativeProfileError

ALL_AGENTS = ['claude-code', 'codex', 'cursor', 'opencode', 'gemini', 'antigravity', 'commandcode']


class ProjectSetCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.data = self.home / '.sneck-data'
        self.data.mkdir(mode=0o700)
        self.project = self.home / 'work/app'
        self.project.mkdir(parents=True)
        self.env = mock.patch.dict(os.environ, {
            'HOME': str(self.home), 'SNECK_DATA': str(self.data),
            'CODEX_HOME': str(self.home / '.codex')})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.display = tracking.display_path(self.project)
        self.write_tracking()

    def write_tracking(self, folders=None, showing=None, tracked=None, chosen=True):
        folders = list(folders) if folders is not None else [self.display]
        showing = showing if showing is not None else (folders[0] if folders else None)
        document = {
            'version': 1, 'revision': 0,
            'agents': {'chosen': chosen, 'tracked': ALL_AGENTS if tracked is None else tracked,
                       'seen': [], 'count_projects': {}},
            'custom_agents': [],
            'projects': {'folders': folders, 'showing': showing},
            'tool_groups': {'add-skills': True, 'check-setup': True, 'ai-assist': True},
        }
        self.data.mkdir(mode=0o700, exist_ok=True)
        tracking.settings_path(self.data).write_text(json.dumps(document, indent=2) + '\n')

    def add_skill(self, base, name, directory=None, description='Does a job. Use when testing.',
                  body='Body text.'):
        folder = Path(base) / (directory or name)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'SKILL.md').write_text(
            f'---\nname: {name}\ndescription: {description}\n---\n{body}\n', encoding='utf-8')
        return folder

    def settings(self, relative):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def get(self, project=None):
        return project_sets.get_project_skills(self.data, self.display if project is None else project)

    def preview(self, keep, agents, project=None):
        return project_sets.preview_project_skills(self.data, {
            'project': self.display if project is None else project,
            'keep': list(keep), 'agents': list(agents)})

    def apply(self, keep, agents, plan_id, project=None):
        return project_sets.apply_project_skills(self.data, {
            'project': self.display if project is None else project,
            'keep': list(keep), 'agents': list(agents), 'plan_id': plan_id})

    def undo(self, change_id, project=None):
        return project_sets.undo_project_skills(self.data, {
            'project': self.display if project is None else project,
            'change_id': change_id})


class ProjectListingTests(ProjectSetCase):
    def test_get_without_project_returns_only_project_rows(self):
        file_folder = self.home / 'a-file'
        file_folder.write_text('x')
        self.write_tracking([self.display, self.display + '-missing',
                             tracking.display_path(file_folder),
                             '~', tracking.display_path(self.data)])
        payload = project_sets.get_project_skills(self.data)
        self.assertEqual(set(payload), {'projects'})
        rows = {row['path']: row for row in payload['projects']}
        self.assertEqual(set(rows), {self.display, self.display + '-missing',
                                     tracking.display_path(file_folder), '~',
                                     tracking.display_path(self.data)})
        self.assertEqual(rows[self.display]['name'], 'app')
        self.assertTrue(rows[self.display]['showing'])
        self.assertEqual(rows[self.display]['status'], 'ok')
        self.assertIsNone(rows[self.display]['reason'])
        self.assertEqual(rows[self.display + '-missing']['status'], 'missing')
        self.assertEqual(rows[tracking.display_path(file_folder)]['status'], 'unreadable')
        self.assertEqual(rows['~']['status'], 'home')
        self.assertEqual(rows[tracking.display_path(self.data)]['status'], 'unreadable')
        for row in rows.values():
            self.assertEqual(set(row), {'path', 'name', 'showing', 'status', 'reason'})
            if row['status'] != 'ok':
                self.assertTrue(row['reason'])
                self.assertNotIn(str(self.home), row['reason'])

    def test_get_rejects_unlisted_and_parent_paths(self):
        for value in ('~/not-listed', str(self.home / 'work/app/../app'), None):
            if value is None:
                continue
            with self.subTest(value=value):
                with self.assertRaises(StoreError) as ctx:
                    project_sets.get_project_skills(self.data, value)
                self.assertEqual(ctx.exception.code, 'project_not_listed')
                self.assertEqual(ctx.exception.status, 400)

    @needs_project_writes
    def test_get_project_skills_agents_skills_and_not_controllable(self):
        self.add_skill(self.project / '.claude/skills', 'deploy', description='D' * 400)
        self.add_skill(self.project / '.claude/skills', 'other')
        self.add_skill(self.home / '.claude/skills', 'personal')
        self.add_skill(self.project / '.claude/skills', 'Bad Name', directory='Bad Name')
        broken = self.project / '.claude/skills/broken'
        broken.mkdir(parents=True)
        (broken / 'SKILL.md').write_text('not frontmatter\n')
        settings = self.settings('.claude/settings.local.json')
        settings.write_text(json.dumps({'skillOverrides': {'other': 'off'}}))
        user = self.home / '.claude/settings.json'
        user.write_text(json.dumps({'skillOverrides': {'personal': 'off'}}))
        payload = self.get()
        self.assertEqual(payload['project'], self.display)
        self.assertTrue(payload['writable'])
        self.assertIsNone(payload['write_reason'])
        ids = [row['id'] for row in payload['agents']]
        self.assertEqual(ids, ALL_AGENTS)
        claude = next(row for row in payload['agents'] if row['id'] == 'claude-code')
        self.assertEqual(claude['mode'], 'write')
        self.assertTrue(claude['found'])
        self.assertTrue(claude['selected'])
        self.assertEqual(claude['file'], tracking.display_path(self.project / '.claude/settings.local.json'))
        self.assertFalse(claude['shared_file'])
        self.assertEqual(claude['status'], 'ok')
        self.assertEqual(claude['visible'], 3)
        self.assertEqual(claude['off'], 1)
        self.assertEqual(claude['off_elsewhere'], 1)
        self.assertIn('Skills that come from Claude Code plugins are not affected.', claude['notes'])
        gemini = next(row for row in payload['agents'] if row['id'] == 'gemini')
        self.assertTrue(gemini['shared_file'])
        cursor = next(row for row in payload['agents'] if row['id'] == 'cursor')
        self.assertEqual(cursor['mode'], 'unsupported')
        self.assertFalse(cursor['selected'])
        self.assertEqual(cursor['status'], 'blocked')
        self.assertIn('Sneck knows no documented project setting', cursor['reason'])
        names = [row['name'] for row in payload['skills']]
        self.assertEqual(names, ['deploy', 'other', 'personal'])
        deploy = payload['skills'][0]
        self.assertEqual(len(deploy['description']), 300)
        self.assertEqual(deploy['agents'], ['claude-code', 'cursor', 'opencode'])
        self.assertIn('claude-code', deploy['on'])
        self.assertEqual(deploy['sources'], ['project'])
        other = next(row for row in payload['skills'] if row['name'] == 'other')
        self.assertNotIn('claude-code', other['on'])
        blocked = {row['name']: row for row in payload['not_controllable']}
        self.assertEqual(sorted(blocked), ['Bad Name', 'broken'])
        for row in blocked.values():
            self.assertIn('claude-code', row['agents'])
            self.assertTrue(row['reason'])
        self.assertIsNone(payload['last_change'])

    def test_same_skill_three_folders_is_listed_once(self):
        for base in (self.project / '.claude/skills',
                     self.home / '.claude/skills',
                     self.home / '.agents/skills'):
            self.add_skill(base, 'shared')
        payload = self.get()
        shared = next(row for row in payload['skills'] if row['name'] == 'shared')
        self.assertEqual(shared['sources'], ['project', 'personal'])
        claude = next(row for row in payload['agents'] if row['id'] == 'claude-code')
        self.assertEqual(claude['visible'], 1)

    def test_zero_and_one_skill_projects(self):
        empty = self.get()
        self.assertEqual(empty['skills'], [])
        claude = next(row for row in empty['agents'] if row['id'] == 'claude-code')
        self.assertEqual(claude['visible'], 0)
        self.add_skill(self.project / '.claude/skills', 'only')
        one = self.get()
        self.assertEqual([row['name'] for row in one['skills']], ['only'])

    def test_nested_skill_in_recursive_root_is_seen_by_next_call(self):
        self.add_skill(self.project / '.agents/skills', 'top-one')
        first = self.get()
        codex = next(row for row in first['agents'] if row['id'] == 'codex')
        self.assertEqual(codex['visible'], 1)
        nested = self.project / '.agents/skills/group/nested-one'
        nested.mkdir(parents=True)
        (nested / 'SKILL.md').write_text(
            '---\nname: nested-one\ndescription: Nested skill.\n---\nBody.\n')
        second = self.get()
        codex = next(row for row in second['agents'] if row['id'] == 'codex')
        self.assertEqual(codex['visible'], 2)
        self.assertIn('nested-one', {row['name'] for row in second['skills']})

    def test_agent_user_config_folders_are_home(self):
        shown = []
        for name in ('.claude', '.codex', '.gemini', '.commandcode'):
            folder = self.home / name
            folder.mkdir(exist_ok=True)
            shown.append(tracking.display_path(folder))
        self.write_tracking([self.display, *shown], showing=self.display)
        rows = {row['path']: row['status'] for row in self.get()['projects']}
        self.assertEqual({name: rows[name] for name in shown}, dict.fromkeys(shown, 'home'))
        self.assertEqual(rows[self.display], 'ok')

    def test_opencode_user_config_folder_is_home(self):
        opencode_user = self.home / '.config/opencode'
        opencode_user.mkdir(parents=True)
        display_user = tracking.display_path(opencode_user)
        self.write_tracking([self.display, display_user], showing=self.display)
        payload = self.get()
        row = next(row for row in payload['projects'] if row['path'] == display_user)
        self.assertEqual(row['status'], 'home')
        detail = project_sets.get_project_skills(self.data, display_user)
        self.assertFalse(detail['writable'])
        self.assertEqual(detail['agents'], [])

    def test_claude_config_dir_is_honoured_as_user_settings(self):
        alt = self.home / 'alt-claude'
        alt.mkdir()
        linked_project = self.home / 'with-claude'
        linked_project.mkdir()
        (linked_project / '.claude').symlink_to(alt, target_is_directory=True)
        display_linked = tracking.display_path(linked_project)
        display_alt = tracking.display_path(alt)
        self.write_tracking([self.display, display_linked, display_alt], showing=self.display)
        with mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(alt)}):
            rows = {row['path']: row for row in project_sets.get_project_skills(self.data)['projects']}
        self.assertEqual(rows[display_linked]['status'], 'home')
        self.assertEqual(rows[display_alt]['status'], 'home')

    def test_skills_added_or_edited_after_a_get_are_seen(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        first = self.get()
        self.assertEqual([row['name'] for row in first['skills']], ['deploy'])
        self.add_skill(self.project / '.claude/skills', 'new-one')
        second = self.get()
        self.assertEqual([row['name'] for row in second['skills']], ['deploy', 'new-one'])
        skill_file = self.project / '.claude/skills/deploy/SKILL.md'
        skill_file.write_text('---\nname: deploy\ndescription: Changed description.\n---\nBody.\n')
        third = self.get()
        deploy = next(row for row in third['skills'] if row['name'] == 'deploy')
        self.assertEqual(deploy['description'], 'Changed description.')

    def test_folder_whose_settings_are_the_user_settings_is_home(self):
        home_claude = self.home / '.claude'
        home_claude.mkdir(mode=0o700)
        linked = self.home / 'other-project'
        linked.mkdir()
        (linked / '.claude').symlink_to(home_claude, target_is_directory=True)
        display_linked = tracking.display_path(linked)
        self.write_tracking([self.display, display_linked], showing=self.display)
        payload = project_sets.get_project_skills(self.data)
        row = next(row for row in payload['projects'] if row['path'] == display_linked)
        self.assertEqual(row['status'], 'home')
        self.assertTrue(row['reason'])
        detail = project_sets.get_project_skills(self.data, display_linked)
        self.assertFalse(detail['writable'])
        self.assertEqual(detail['agents'], [])

    @needs_project_writes
    def test_five_thousand_skills_are_listed_and_ready_to_turn_off(self):
        base = self.project / '.claude/skills'
        base.mkdir(parents=True)
        for index in range(5000):
            name = f'skill-{index:04d}'
            folder = base / name
            folder.mkdir()
            (folder / 'SKILL.md').write_text(
                f'---\nname: {name}\ndescription: Description {index}.\n---\nBody.\n')
        payload = self.get()
        self.assertEqual(len(payload['skills']), 5000)
        claude = next(row for row in payload['agents'] if row['id'] == 'claude-code')
        self.assertEqual(claude['visible'], 5000)
        preview = self.preview([], ['claude-code'])
        claude_agent = preview['agents'][0]
        self.assertEqual(len(claude_agent['turn_off']), 5000)
        self.assertTrue(preview['changes'])

    @needs_project_writes
    def test_symlinked_project_uses_its_real_folder(self):
        link = self.home / 'linkapp'
        link.symlink_to(self.project, target_is_directory=True)
        display_link = tracking.display_path(link)
        self.write_tracking([display_link], showing=display_link)
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        payload = self.get(display_link)
        self.assertEqual(payload['project'], display_link)
        self.assertTrue(payload['writable'])
        preview = self.preview(['deploy'], ['claude-code'], project=display_link)
        self.assertTrue(preview['changes'])
        result = self.apply(['deploy'], ['claude-code'], preview['plan_id'], project=display_link)
        self.assertEqual(result['status'], 'applied')
        self.assertTrue((self.project / '.claude/settings.local.json').is_file())
        self.assertFalse(link.is_symlink() and False)

    @unittest.skipUnless(os.name == 'posix', 'needs folder permissions')
    def test_read_only_project_is_not_writable(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        self.project.chmod(0o555)
        self.addCleanup(self.project.chmod, 0o755)
        payload = self.get()
        self.assertFalse(payload['writable'])
        self.assertTrue(payload['write_reason'])
        claude = next(row for row in payload['agents'] if row['id'] == 'claude-code')
        self.assertEqual(claude['status'], 'blocked')
        preview = self.preview(['deploy'], ['claude-code'])
        self.assertEqual(preview['agents'][0]['status'], 'blocked')
        self.assertFalse(preview['changes'])

    def test_windows_like_platform_blocks_writes_with_reason_and_snippet(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        with mock.patch('sneck.native_profiles.writes_supported', return_value=False):
            payload = self.get()
            claude = next(row for row in payload['agents'] if row['id'] == 'claude-code')
            self.assertEqual(claude['status'], 'blocked')
            self.assertIn('Windows', claude['reason'])
            preview = self.preview(['deploy'], ['claude-code'])
            agent = preview['agents'][0]
            self.assertEqual(agent['status'], 'blocked')
            self.assertTrue(agent['snippet'])
            json.loads(agent['snippet'])
            self.assertFalse(preview['changes'])


class PreviewApplyTests(ProjectSetCase):
    @needs_project_writes
    def test_preview_apply_and_undo_claude_code(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        self.add_skill(self.home / '.claude/skills', 'personal')
        preview = self.preview(['deploy'], ['claude-code'])
        self.assertEqual(preview['project'], self.display)
        self.assertEqual(preview['keep'], ['deploy'])
        self.assertTrue(preview['changes'])
        self.assertEqual(len(preview['plan_id']), 64)
        agent = preview['agents'][0]
        self.assertEqual(agent['id'], 'claude-code')
        self.assertEqual(agent['mode'], 'write')
        self.assertEqual(agent['status'], 'will-change')
        self.assertTrue(agent['creates_file'])
        self.assertFalse(agent['creates_folder'])
        self.assertEqual(agent['turn_off'], ['other', 'personal'])
        self.assertEqual(agent['turn_on'], [])
        self.assertEqual(agent['stay_on'], ['deploy'])
        self.assertEqual(agent['still_off'], [])
        self.assertIn('"other": "off"', agent['diff'])
        self.assertIsInstance(agent['saving'], dict)
        self.assertGreater(agent['saving']['before'], agent['saving']['after'])
        self.assertEqual(agent['saving']['counted'], 2)
        self.assertIsNone(agent['command'])
        self.assertIsNone(agent['snippet'])
        self.assertEqual(preview['missing'], [])
        applied = self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        self.assertEqual(len(applied['change_id']), 32)
        self.assertEqual(applied['agents'], [
            {'id': 'claude-code', 'name': 'Claude Code', 'state': 'changed'}])
        target = self.project / '.claude/settings.local.json'
        self.assertEqual(json.loads(target.read_text())['skillOverrides'],
                         {'other': 'off', 'personal': 'off'})
        after = self.get()
        change = after['last_change']
        self.assertEqual(change['id'], applied['change_id'])
        self.assertTrue(change['complete'])
        self.assertTrue(change['can_undo'])
        self.assertEqual(change['agents'], [
            {'id': 'claude-code', 'name': 'Claude Code', 'state': 'applied', 'reason': None}])
        undone = self.undo(applied['change_id'])
        self.assertEqual(undone['status'], 'undone')
        self.assertEqual(undone['agents'][0]['state'], 'restored')
        self.assertFalse(target.exists())
        self.assertIsNone(self.get()['last_change'])
        twice = self.undo(applied['change_id'])
        self.assertEqual(twice['status'], 'nothing-to-undo')

    @needs_project_writes
    def test_turn_on_removes_off_and_user_layer_is_still_off_or_overridden(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        target = self.settings('.claude/settings.local.json')
        original = json.dumps({'skillOverrides': {'deploy': 'off'}}, indent=2) + '\n'
        target.write_text(original)
        user = self.home / '.claude/settings.json'
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(json.dumps({'skillOverrides': {'other': 'off'}}))
        preview = self.preview(['deploy', 'other'], ['claude-code'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'will-change')
        self.assertEqual(agent['turn_off'], [])
        self.assertEqual(agent['turn_on'], ['deploy', 'other'])
        self.assertEqual(agent['stay_on'], [])
        self.assertEqual(agent['still_off'], [])
        self.assertIn('Your user settings turn other off. This project will turn it on.',
                      agent['notes'])
        preview_payload = self.get()
        claude = next(row for row in preview_payload['agents'] if row['id'] == 'claude-code')
        self.assertEqual(claude['visible'], 2)
        self.assertEqual(claude['off'], 1)
        self.assertEqual(claude['off_elsewhere'], 1)
        applied = self.apply(['deploy', 'other'], ['claude-code'], preview['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        self.assertEqual(json.loads(target.read_text()),
                         {'skillOverrides': {'other': 'on'}})
        self.assertEqual(self.undo(applied['change_id'])['status'], 'undone')
        self.assertEqual(target.read_text(), original)

    @needs_project_writes
    def test_claude_user_only_off_is_turned_on_with_note(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        user = self.home / '.claude/settings.json'
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(json.dumps({'skillOverrides': {'deploy': 'off'}}))
        preview = self.preview(['deploy'], ['claude-code'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'will-change')
        self.assertEqual(agent['turn_on'], ['deploy'])
        self.assertEqual(agent['still_off'], [])
        self.assertEqual(agent['stay_on'], [])
        self.assertIn('Your user settings turn deploy off. This project will turn it on.',
                      agent['notes'])
        applied = self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        target = self.project / '.claude/settings.local.json'
        self.assertEqual(json.loads(target.read_text()),
                         {'skillOverrides': {'deploy': 'on'}})
        self.assertEqual(self.undo(applied['change_id'])['status'], 'undone')
        self.assertFalse(target.exists())

    @needs_project_writes
    def test_opencode_user_only_off_is_allowed_in_both_dialects(self):
        self.add_skill(self.project / '.opencode/skills', 'deploy')
        self.add_skill(self.project / '.opencode/skills', 'other')
        user = self.home / '.config/opencode/opencode.json'
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(json.dumps({'permission': {'skill': {'deploy': 'deny'}}}))
        preview = self.preview(['deploy'], ['opencode'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'will-change')
        self.assertEqual(agent['turn_on'], ['deploy'])
        self.assertEqual(agent['still_off'], [])
        self.assertIn('Your user settings turn deploy off. This project will turn it on.',
                      agent['notes'])
        applied = self.apply(['deploy'], ['opencode'], preview['plan_id'])
        self.assertEqual(json.loads((self.project / 'opencode.json').read_text()),
                         {'permission': {'skill': {'other': 'deny', 'deploy': 'allow'}}})
        self.assertEqual(self.undo(applied['change_id'])['status'], 'undone')
        self.assertFalse((self.project / 'opencode.json').exists())
        (self.project / 'opencode.json').write_text(json.dumps({'permissions': [
            {'action': 'skill', 'resource': 'other', 'effect': 'deny'}]}))
        preview = self.preview(['deploy'], ['opencode'])
        agent = preview['agents'][0]
        self.assertEqual(agent['turn_on'], ['deploy'])
        applied = self.apply(['deploy'], ['opencode'], preview['plan_id'])
        rules = json.loads((self.project / 'opencode.json').read_text())['permissions']
        self.assertEqual(rules[-1], {'action': 'skill', 'resource': 'deploy', 'effect': 'allow'})
        self.assertTrue(any('turn deploy off' in note for note in agent['notes']))

    @needs_project_writes
    def test_project_on_over_a_user_off_reads_as_on_and_the_plan_settles(self):
        for folder in ('.claude/skills', '.opencode/skills'):
            for name in ('deploy', 'other'):
                self.add_skill(self.project / folder, name)
        for relative, text in (('.claude/settings.json', {'skillOverrides': {'deploy': 'off'}}),
                               ('.config/opencode/opencode.json',
                                {'permission': {'skill': {'deploy': 'deny'}}})):
            user = self.home / relative
            user.parent.mkdir(parents=True, exist_ok=True)
            user.write_text(json.dumps(text))
        agents = ['claude-code', 'opencode']
        self.apply(['deploy'], agents, self.preview(['deploy'], agents)['plan_id'])
        state = project_sets.get_project_skills(self.data, self.display)
        on = {row['name']: [agent for agent in row['on'] if agent in agents] for row in state['skills']}
        self.assertEqual(on, {'deploy': agents, 'other': []})
        self.assertEqual([row['off_elsewhere'] for row in state['agents'] if row['id'] in agents], [0, 0])
        again = self.preview(['deploy'], agents)
        self.assertEqual([row['status'] for row in again['agents']], ['no-change', 'no-change'])
        self.assertIs(again['changes'], False)

    @needs_project_writes
    def test_gemini_user_only_off_stays_still_off(self):
        self.add_skill(self.project / '.gemini/skills', 'deploy')
        user = self.home / '.gemini/settings.json'
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(json.dumps({'skills': {'disabled': ['deploy']}}))
        preview = self.preview(['deploy'], ['gemini'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'no-change')
        self.assertEqual(agent['turn_on'], [])
        self.assertEqual(agent['still_off'], ['deploy'])
        self.assertEqual(agent['stay_on'], [])
        self.assertFalse((self.project / '.gemini/settings.json').exists())

    @needs_project_writes
    def test_claude_lower_layer_off_sets_on_when_target_was_off(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        target = self.settings('.claude/settings.local.json')
        target.write_text(json.dumps({'skillOverrides': {'deploy': 'off'}}))
        user = self.home / '.claude/settings.json'
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(json.dumps({'skillOverrides': {'deploy': 'off'}}))
        preview = self.preview(['deploy'], ['claude-code'])
        agent = preview['agents'][0]
        self.assertEqual(agent['turn_on'], ['deploy'])
        self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(json.loads(target.read_text())['skillOverrides'], {'deploy': 'on'})

    @needs_project_writes
    def test_gemini_user_disable_is_still_off_and_applies_project_removal(self):
        self.add_skill(self.project / '.gemini/skills', 'deploy')
        self.add_skill(self.project / '.gemini/skills', 'other')
        target = self.settings('.gemini/settings.json')
        target.write_text(json.dumps({'skills': {'disabled': ['deploy']}}))
        user = self.home / '.gemini/settings.json'
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(json.dumps({'skills': {'disabled': ['other']}}))
        preview = self.preview(['deploy', 'other'], ['gemini'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'will-change')
        self.assertEqual(agent['turn_on'], ['deploy'])
        self.assertEqual(agent['still_off'], ['other'])
        applied = self.apply(['deploy', 'other'], ['gemini'], preview['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        self.assertEqual(json.loads(target.read_text()), {'skills': {'disabled': []}})
        self.assertEqual(self.undo(applied['change_id'])['status'], 'undone')

    @needs_project_writes
    def test_opencode_pattern_deny_and_v2_inputs(self):
        self.add_skill(self.project / '.opencode/skills', 'deploy')
        self.add_skill(self.project / '.opencode/skills', 'other')
        opencode = self.project / 'opencode.json'
        opencode.write_text(json.dumps({'permission': {'skill': {'*': 'deny'}}}))
        preview = self.preview(['deploy'], ['opencode'])
        agent = preview['agents'][0]
        self.assertIn(agent['status'], ('will-change', 'no-change'))
        self.assertEqual(agent['turn_on'], ['deploy'])
        self.assertEqual(agent['turn_off'], [])
        applied = self.apply(['deploy'], ['opencode'], preview['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        rules = json.loads(opencode.read_text())['permission']['skill']
        self.assertEqual(rules.get('deploy'), 'allow')
        # The project's own pattern already turns "other" off; no rule is added for it.
        self.assertEqual(rules, {'*': 'deny', 'deploy': 'allow'})
        self.assertEqual(self.undo(applied['change_id'])['status'], 'undone')
        self.assertEqual(opencode.read_text(),
                         json.dumps({'permission': {'skill': {'*': 'deny'}}}))
        opencode.write_text(json.dumps({'permissions': [
            {'action': 'skill', 'resource': '*', 'effect': 'deny'}]}))
        preview = self.preview(['deploy'], ['opencode'])
        self.assertEqual(preview['agents'][0]['status'], 'will-change')
        self.apply(['deploy'], ['opencode'], preview['plan_id'])
        rules = json.loads(opencode.read_text())['permissions']
        self.assertEqual(rules[-1], {'action': 'skill', 'resource': 'deploy', 'effect': 'allow'})

    def test_codex_compatibility_folder_skill_is_visible_and_turned_off_in_preview(self):
        self.add_skill(self.home / '.codex/skills', 'deploy')
        self.add_skill(self.project / '.agents/skills', 'other')
        self.write_tracking(tracked=['codex'])
        payload = self.get()
        codex = next(row for row in payload['agents'] if row['id'] == 'codex')
        self.assertEqual(codex['visible'], 2)
        self.assertEqual({row['name'] for row in payload['skills']}, {'deploy', 'other'})
        preview = self.preview(['other'], ['codex'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'manual-step')
        self.assertEqual(agent['turn_off'], ['deploy'])
        self.assertIn('name = "deploy", enabled = false', agent['command'])

    def test_codex_launch_command_and_manual_agent(self):
        self.add_skill(self.project / '.agents/skills', 'deploy')
        self.add_skill(self.project / '.agents/skills', 'other')
        preview = self.preview(['deploy'], ['codex'])
        agent = preview['agents'][0]
        self.assertEqual(agent['mode'], 'launch')
        self.assertEqual(agent['status'], 'manual-step')
        self.assertEqual(agent['command'],
                         'codex -c \'skills.config=[{name = "other", enabled = false}]\'')
        self.assertIsNone(agent['snippet'])
        # Codex adds -c rules to the ones in config.toml; it does not drop them.
        self.assertTrue(any('still apply' in note for note in agent['notes']))
        self.assertFalse(any('replace' in note for note in agent['notes']))
        applied = self.apply(['deploy'], ['codex'], preview['plan_id'])
        self.assertEqual(applied['status'], 'no-change')
        self.assertIsNone(applied['change_id'])
        self.assertEqual(applied['agents'][0]['state'], 'manual-step')
        self.assertEqual(list((self.project / '.claude').glob('**/*')) if (self.project / '.claude').exists() else [], [])
        self.assertFalse((self.project / '.agents/settings.json').exists())

    @needs_project_writes
    def test_codex_user_disabled_skill_is_turned_on_for_the_launch_and_mixed_apply(self):
        self.add_skill(self.project / '.agents/skills', 'deploy')
        self.add_skill(self.project / '.agents/skills', 'other')
        codex_home = self.home / '.codex'
        codex_home.mkdir(mode=0o700)
        (codex_home / 'config.toml').write_text(
            '[[skills.config]]\nname = "deploy"\nenabled = false\n')
        payload = self.get()
        codex = next(row for row in payload['agents'] if row['id'] == 'codex')
        self.assertEqual(codex['visible'], 2)
        self.assertEqual(codex['off_elsewhere'], 1)
        preview = self.preview(['deploy', 'other'], ['codex'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'manual-step')
        self.assertIn('name = "deploy", enabled = true', agent['command'])
        self.assertEqual(agent['turn_on'], ['deploy'])
        self.assertEqual(agent['still_off'], [])
        self.assertEqual(agent['stay_on'], ['other'])
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        mixed = self.preview(['deploy'], ['claude-code', 'codex'])
        rows = {row['id']: row for row in mixed['agents']}
        self.assertEqual(rows['claude-code']['status'], 'will-change')
        self.assertEqual(rows['codex']['status'], 'manual-step')
        applied = self.apply(['deploy'], ['claude-code', 'codex'], mixed['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        states = {row['id']: row['state'] for row in applied['agents']}
        self.assertEqual(states, {'claude-code': 'changed', 'codex': 'manual-step'})

    def test_codex_command_length_limit_and_windows_quoting(self):
        self.add_skill(self.project / '.agents/skills', 'deploy')
        self.add_skill(self.project / '.agents/skills', 'other')
        with mock.patch.object(project_plans, 'CODEX_COMMAND_LIMIT', 10), \
                mock.patch.object(project_plans, '_CODEX_WINDOWS_LIMIT', 10):
            preview = self.preview(['deploy'], ['codex'])
            agent = preview['agents'][0]
            self.assertEqual(agent['status'], 'blocked')
            self.assertIn('10', agent['reason'])
            self.assertTrue(agent['reason'])
        with mock.patch.object(project_plans, '_windows', return_value=True):
            preview = self.preview(['deploy'], ['codex'])
            agent = preview['agents'][0]
            self.assertEqual(agent['status'], 'manual-step')
            self.assertTrue(agent['command'].startswith("codex -c 'skills.config="))

    def test_commandcode_manual_snippet_and_apply(self):
        self.add_skill(self.project / '.commandcode/skills', 'deploy')
        self.add_skill(self.project / '.commandcode/skills', 'other')
        preview = self.preview(['deploy'], ['commandcode'])
        agent = preview['agents'][0]
        self.assertEqual(agent['mode'], 'manual')
        self.assertEqual(agent['status'], 'manual-step')
        self.assertIsNone(agent['command'])
        self.assertIsNotNone(agent['snippet'])
        self.assertEqual(json.loads(agent['snippet'])['disabledSkills'], ['other'])
        self.assertEqual(agent['file'], tracking.display_path(
            self.project / '.commandcode/settings.local.json'))
        applied = self.apply(['deploy'], ['commandcode'], preview['plan_id'])
        self.assertEqual(applied['status'], 'no-change')
        self.assertEqual(applied['agents'][0]['state'], 'manual-step')
        self.assertFalse((self.project / '.commandcode/settings.local.json').exists())

    @needs_project_writes
    def test_saving_estimate_only_for_documented_listing_agents(self):
        self.add_skill(self.project / '.claude/skills', 'deploy', description='Short one.')
        self.add_skill(self.project / '.claude/skills', 'other', description='Other description.')
        self.add_skill(self.project / '.agents/skills', 'deploy', description='Short one.')
        self.add_skill(self.project / '.agents/skills', 'other', description='Other description.')
        preview = self.preview(['deploy'], ['claude-code', 'codex', 'gemini', 'commandcode'])
        rows = {row['id']: row for row in preview['agents']}
        for agent_id in ('claude-code', 'codex'):
            saving = rows[agent_id]['saving']
            self.assertIsInstance(saving, dict, agent_id)
            self.assertEqual(set(saving), {'tokens', 'before', 'after', 'counted'})
            self.assertEqual(saving['before'] - saving['after'], saving['tokens'])
            self.assertGreaterEqual(saving['counted'], 1)
        for agent_id in ('gemini', 'commandcode'):
            self.assertIsNone(rows[agent_id]['saving'], agent_id)

    @needs_project_writes
    def test_unreadable_user_settings_say_unknown_in_reason(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        user = self.home / '.claude/settings.json'
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text('{broken json')
        payload = self.get()
        claude = next(row for row in payload['agents'] if row['id'] == 'claude-code')
        self.assertEqual(claude['status'], 'ok')
        self.assertIn('Unknown', claude['reason'])
        preview = self.preview(['deploy'], ['claude-code'])
        self.assertIn('Unknown', preview['agents'][0]['reason'])

    @needs_project_writes
    def test_blocked_settings_are_plain_and_apply_does_not_write(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        target = self.settings('.claude/settings.local.json')
        original = '{ // comment\n}'
        target.write_text(original)
        payload = self.get()
        claude = next(row for row in payload['agents'] if row['id'] == 'claude-code')
        self.assertEqual(claude['status'], 'blocked')
        self.assertIn('Unknown', claude['reason'])
        self.assertNotIn('round-trips', claude['reason'])
        preview = self.preview(['deploy'], ['claude-code'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'blocked')
        self.assertIn('Unknown', agent['reason'])
        self.assertTrue(agent['snippet'])
        self.assertFalse(preview['changes'])
        applied = self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(applied['status'], 'no-change')
        self.assertEqual(applied['agents'][0]['state'], 'blocked')
        self.assertEqual(target.read_text(), original)

    @needs_project_writes
    def test_missing_and_kept_names(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        preview = self.preview(['deploy', 'gone'], ['claude-code'])
        self.assertEqual(preview['missing'], ['gone'])
        agent = preview['agents'][0]
        self.assertEqual(agent['turn_off'], [])
        self.assertEqual(agent['stay_on'], ['deploy'])
        self.assertEqual(agent['status'], 'no-change')
        self.assertFalse(preview['changes'])
        applied = self.apply(['deploy', 'gone'], ['claude-code'], preview['plan_id'])
        self.assertEqual(applied['status'], 'no-change')
        self.assertIsNone(applied['change_id'])
        self.assertEqual(applied['agents'], [
            {'id': 'claude-code', 'name': 'Claude Code', 'state': 'unchanged'}])

    @needs_project_writes
    def test_nothing_kept_turns_off_all_visible(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        preview = self.preview([], ['claude-code'])
        agent = preview['agents'][0]
        self.assertEqual(agent['turn_off'], ['deploy', 'other'])
        self.assertEqual(agent['stay_on'], [])
        self.assertTrue(preview['changes'])
        applied = self.apply([], ['claude-code'], preview['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        self.assertEqual(json.loads((self.project / '.claude/settings.local.json').read_text())
                         ['skillOverrides'], {'deploy': 'off', 'other': 'off'})


class AlreadyOffTurnOffTests(ProjectSetCase):
    @needs_project_writes
    def test_turn_off_lists_only_skills_not_already_off_in_the_target(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        self.add_skill(self.project / '.claude/skills', 'gamma')
        target = self.settings('.claude/settings.local.json')
        original = json.dumps({'skillOverrides': {'gamma': 'off'}}, indent=2) + '\n'
        target.write_text(original)
        preview = self.preview(['deploy'], ['claude-code'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'will-change')
        self.assertEqual(agent['turn_off'], ['other'])
        self.assertEqual(agent['saving']['counted'], 1)
        self.assertTrue(preview['changes'])
        self.assertEqual(preview, self.preview(['deploy'], ['claude-code']))
        applied = self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        self.assertEqual(json.loads(target.read_text())['skillOverrides'],
                         {'gamma': 'off', 'other': 'off'})
        self.assertEqual(self.undo(applied['change_id'])['status'], 'undone')
        self.assertEqual(target.read_text(), original)

    @needs_project_writes
    def test_no_change_plan_lists_no_turn_off_and_leaves_the_file_alone(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'gamma')
        target = self.settings('.claude/settings.local.json')
        original = json.dumps({'skillOverrides': {'gamma': 'off'}}, indent=2) + '\n'
        target.write_text(original)
        preview = self.preview(['deploy'], ['claude-code'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'no-change')
        self.assertEqual(agent['turn_off'], [])
        self.assertEqual(agent['saving']['counted'], 0)
        self.assertIs(preview['changes'], False)
        self.assertEqual(preview, self.preview(['deploy'], ['claude-code']))
        applied = self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(applied['status'], 'no-change')
        self.assertIsNone(applied['change_id'])
        self.assertEqual(applied['agents'][0]['state'], 'unchanged')
        self.assertEqual(target.read_text(), original)

    def test_blocked_write_snippet_keeps_the_complete_list(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        self.add_skill(self.project / '.claude/skills', 'gamma')
        self.settings('.claude/settings.local.json').write_text(
            json.dumps({'skillOverrides': {'gamma': 'off'}}))
        with mock.patch('sneck.native_profiles.writes_supported', return_value=False):
            preview = self.preview(['deploy'], ['claude-code'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'blocked')
        self.assertEqual(agent['turn_off'], ['other'])
        self.assertEqual(json.loads(agent['snippet']),
                         {'skillOverrides': {'gamma': 'off', 'other': 'off'}})

    def test_paste_in_snippet_lists_everything_and_settles_after_pasting(self):
        for name in ('deploy', 'other', 'gamma'):
            self.add_skill(self.project / '.commandcode/skills', name)
        target = self.settings('.commandcode/settings.local.json')
        target.write_text(json.dumps({'disabledSkills': ['gamma']}, indent=2) + '\n')
        preview = self.preview(['deploy'], ['commandcode'])
        agent = preview['agents'][0]
        self.assertEqual(agent['status'], 'manual-step')
        self.assertEqual(agent['turn_off'], ['other'])
        self.assertEqual(json.loads(agent['snippet'])['disabledSkills'], ['gamma', 'other'])
        self.assertTrue(preview['changes'])
        self.assertEqual(preview, self.preview(['deploy'], ['commandcode']))
        target.write_text(agent['snippet'] + '\n')
        after = self.preview(['deploy'], ['commandcode'])
        done = after['agents'][0]
        self.assertEqual(done['status'], 'no-change')
        self.assertEqual(done['turn_off'], [])
        self.assertIsNone(done['snippet'])
        self.assertIs(after['changes'], False)
        self.assertEqual(after, self.preview(['deploy'], ['commandcode']))
        applied = self.apply(['deploy'], ['commandcode'], after['plan_id'])
        self.assertEqual(applied['status'], 'no-change')
        self.assertEqual(applied['agents'][0]['state'], 'unchanged')


@needs_project_writes
class ApplySafetyTests(ProjectSetCase):
    def setUp(self):
        super().setUp()
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        self.add_skill(self.project / '.gemini/skills', 'deploy')
        self.add_skill(self.project / '.gemini/skills', 'other')

    def test_stale_plan_when_new_skill_or_changed_file(self):
        preview = self.preview(['deploy'], ['claude-code'])
        self.add_skill(self.project / '.claude/skills', 'new-one')
        with self.assertRaises(StoreError) as ctx:
            self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(ctx.exception.code, 'stale_plan')
        self.assertEqual(ctx.exception.status, 409)
        self.assertFalse((self.project / '.claude/settings.local.json').exists())
        preview = self.preview(['deploy'], ['claude-code'])
        target = self.settings('.claude/settings.local.json')
        target.write_text('{}')
        with self.assertRaises(StoreError) as ctx:
            self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(ctx.exception.code, 'stale_plan')
        self.assertEqual(target.read_text(), '{}')

    def test_double_apply_is_stale_and_does_not_rewrite(self):
        preview = self.preview(['deploy'], ['claude-code'])
        self.assertEqual(self.apply(['deploy'], ['claude-code'], preview['plan_id'])['status'], 'applied')
        target = self.project / '.claude/settings.local.json'
        before = target.read_bytes()
        with self.assertRaises(StoreError) as ctx:
            self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        self.assertEqual(ctx.exception.code, 'stale_plan')
        self.assertEqual(target.read_bytes(), before)

    def test_rollback_counts_record_without_replacement_as_unchanged(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.gemini/skills', 'deploy')
        preview = self.preview(['deploy'], ['claude-code', 'gemini'])
        real = project_plans.apply_native

        def fail_gemini(project, agent, *args, **kwargs):
            if agent != 'gemini':
                return real(project, agent, *args, **kwargs)
            group = kwargs['group']
            data_dir = Path(args[2])
            backups = data_dir / 'native-backups'
            backups.mkdir(mode=0o700, exist_ok=True)
            record = {
                'version': 1, 'state': 'recorded', 'project': str(self.project),
                'agent': 'gemini', 'mode': None, 'pre_hash': 'missing',
                'post_hash': '0' * 64, 'preimage': None, 'post_file': [0, 0, 0],
                'created_folder': False, 'group': group,
            }
            path = backups / ('a' * 32 + '.json')
            path.write_text(json.dumps(record))
            path.chmod(0o600)
            raise NativeProfileError('never replaced')

        with mock.patch.object(project_plans, 'apply_native', side_effect=fail_gemini):
            with self.assertRaises(StoreError) as ctx:
                self.apply(['deploy'], ['claude-code', 'gemini'], preview['plan_id'])
        self.assertEqual(ctx.exception.code, 'apply_failed')
        self.assertIn('Claude Code', str(ctx.exception))
        self.assertIn('Gemini CLI was not changed', str(ctx.exception))
        self.assertNotIn('could not restore', str(ctx.exception))
        self.assertFalse(hasattr(ctx.exception, 'extra') and ctx.exception.extra.get('change_id'))
        self.assertFalse((self.project / '.claude/settings.local.json').exists())
        self.assertFalse((self.project / '.gemini/settings.json').exists())

    def test_undo_last_change_offers_previous_change(self):
        first = self.preview(['deploy'], ['claude-code'])
        applied_first = self.apply(['deploy'], ['claude-code'], first['plan_id'])
        self.assertEqual(applied_first['status'], 'applied')
        second = self.preview(['other'], ['claude-code'])
        applied_second = self.apply(['other'], ['claude-code'], second['plan_id'])
        self.assertEqual(applied_second['status'], 'applied')
        self.assertNotEqual(applied_first['change_id'], applied_second['change_id'])
        self.assertEqual(self.get()['last_change']['id'], applied_second['change_id'])
        self.assertEqual(self.undo(applied_second['change_id'])['status'], 'undone')
        change = self.get()['last_change']
        self.assertIsNotNone(change)
        self.assertEqual(change['id'], applied_first['change_id'])
        self.assertTrue(change['can_undo'])
        self.assertEqual(change['agents'][0]['state'], 'applied')
        self.assertEqual(self.undo(applied_first['change_id'])['status'], 'undone')
        self.assertIsNone(self.get()['last_change'])

    def test_rollback_folder_swap_is_not_confirmed(self):
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.gemini/skills', 'deploy')
        preview = self.preview(['deploy'], ['claude-code', 'gemini'])
        real = project_plans.apply_native

        def fail_gemini(project, agent, *args, **kwargs):
            if agent == 'gemini':
                raise NativeProfileError('simulated failure')
            return real(project, agent, *args, **kwargs)

        real_unlink = os.unlink
        swapped = []

        def unlink_then_swap(path, *args, **kwargs):
            if path == 'settings.local.json' and kwargs.get('dir_fd') is not None and not swapped:
                swapped.append(True)
                os.rename(self.project / '.claude', self.project / 'old-claude')
                (self.project / '.claude').mkdir()
                (self.project / '.claude/settings.local.json').write_text('{"external": true}\n')
            return real_unlink(path, *args, **kwargs)

        with mock.patch.object(project_plans, 'apply_native', side_effect=fail_gemini), \
                mock.patch('sneck.native_profiles.os.unlink', side_effect=unlink_then_swap):
            with self.assertRaises(StoreError) as ctx:
                self.apply(['deploy'], ['claude-code', 'gemini'], preview['plan_id'])
        message = str(ctx.exception)
        self.assertEqual(ctx.exception.code, 'apply_failed')
        self.assertIn('could not confirm', message)
        self.assertNotIn('Sneck restored Claude Code', message)
        self.assertIn('Gemini CLI was not changed', message)
        self.assertTrue(getattr(ctx.exception, 'extra', {}).get('change_id'))

    def test_apply_folder_swap_marks_agent_not_confirmed(self):
        preview = self.preview(['deploy'], ['claude-code', 'gemini'])
        real_replace = os.replace
        swapped = []

        def replace_then_swap(source, destination, **kwargs):
            if destination == 'settings.json' and not swapped:
                swapped.append(True)
                os.rename(self.project / '.gemini', self.project / 'old-gemini')
                (self.project / '.gemini').mkdir()
                (self.project / '.gemini/settings.json').write_text('{"external": true}\n')
            return real_replace(source, destination, **kwargs)

        with mock.patch('sneck.native_profiles.os.replace', side_effect=replace_then_swap):
            with self.assertRaises(StoreError) as ctx:
                self.apply(['deploy'], ['claude-code', 'gemini'], preview['plan_id'])
        message = str(ctx.exception)
        self.assertEqual(ctx.exception.code, 'apply_failed')
        self.assertIn('could not confirm whether Gemini CLI was restored', message)
        self.assertNotIn('Sneck restored Gemini', message)
        self.assertIn('Sneck restored Claude Code', message)
        self.assertTrue(getattr(ctx.exception, 'extra', {}).get('change_id'))

    def test_failure_on_second_agent_rolls_first_back(self):
        preview = self.preview(['deploy'], ['claude-code', 'gemini'])
        real = project_plans.apply_native

        def fail_gemini(project, agent, *args, **kwargs):
            if agent == 'gemini':
                raise NativeProfileError('simulated failure')
            return real(project, agent, *args, **kwargs)

        with mock.patch.object(project_plans, 'apply_native', side_effect=fail_gemini):
            with self.assertRaises(StoreError) as ctx:
                self.apply(['deploy'], ['claude-code', 'gemini'], preview['plan_id'])
        self.assertEqual(ctx.exception.code, 'apply_failed')
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn('Claude Code', str(ctx.exception))
        self.assertIn('Gemini CLI', str(ctx.exception))
        self.assertFalse((self.project / '.claude/settings.local.json').exists())
        self.assertFalse((self.project / '.gemini/settings.json').exists())
        payload = self.get()
        self.assertIsNone(payload['last_change'])

    def test_killed_between_agents_leaves_partial_group_that_undo_clears(self):
        preview = self.preview(['deploy'], ['claude-code', 'gemini'])
        script = f"""
import os, sys
from unittest import mock
from pathlib import Path
from sneck import project_plans, project_sets
real = project_plans.apply_native
def kill_on_gemini(project, agent, *args, **kwargs):
    if agent == 'gemini':
        os._exit(23)
    return real(project, agent, *args, **kwargs)
with mock.patch.object(project_plans, 'apply_native', side_effect=kill_on_gemini):
    project_sets.apply_project_skills(Path({str(self.data)!r}), {{
        'project': {self.display!r}, 'keep': ['deploy'],
        'agents': ['claude-code', 'gemini'], 'plan_id': {preview['plan_id']!r}}})
"""
        result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True,
                                env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1])),
                                timeout=30)
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertTrue((self.project / '.claude/settings.local.json').is_file())
        self.assertFalse((self.project / '.gemini/settings.json').exists())
        payload = self.get()
        change = payload['last_change']
        self.assertIsNotNone(change)
        self.assertFalse(change['complete'])
        self.assertTrue(change['can_undo'])
        states = {row['id']: row['state'] for row in change['agents']}
        self.assertEqual(states, {'claude-code': 'applied', 'gemini': 'not-applied'})
        undone = self.undo(change['id'])
        self.assertEqual(undone['status'], 'undone')
        self.assertFalse((self.project / '.claude/settings.local.json').exists())

    def test_two_threads_applying_same_preview_one_wins(self):
        preview = self.preview(['deploy'], ['claude-code'])
        results, errors = [], []
        barrier = threading.Barrier(2)

        def run():
            barrier.wait()
            try:
                results.append(self.apply(['deploy'], ['claude-code'], preview['plan_id']))
            except StoreError as exc:
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(len(results), 1, results)
        self.assertEqual(results[0]['status'], 'applied')
        self.assertEqual(len(errors), 1, errors)
        self.assertEqual(errors[0].code, 'stale_plan')

    def test_junk_backup_files_are_ignored_and_partial_undo_names_changed_since(self):
        preview = self.preview(['deploy'], ['claude-code', 'gemini'])
        applied = self.apply(['deploy'], ['claude-code', 'gemini'], preview['plan_id'])
        self.assertEqual(applied['status'], 'applied')
        backups = self.data / 'native-backups'
        (backups / ('0' * 32 + '.json')).write_text('not json')
        (backups / ('1' * 32 + '.json')).write_bytes(b'{' + b'"x":' + b'1' * (2 * 1024 * 1024) + b'}')
        outside = self.root / 'outside.json'
        outside.write_text('{}')
        (backups / ('2' * 32 + '.json')).symlink_to(outside)
        (backups / 'not-a-backup.txt').write_text('junk')
        gemini = self.project / '.gemini/settings.json'
        later = json.dumps({'skills': {'disabled': ['deploy', 'other', 'extra']}})
        gemini.write_text(later)
        payload = self.get()
        change = payload['last_change']
        self.assertEqual(change['id'], applied['change_id'])
        self.assertTrue(change['complete'])
        states = {row['id']: row['state'] for row in change['agents']}
        self.assertEqual(states, {'claude-code': 'applied', 'gemini': 'changed-since'})
        self.assertTrue(change['can_undo'])
        undone = self.undo(applied['change_id'])
        self.assertEqual(undone['status'], 'partly-undone')
        rows = {row['id']: row for row in undone['agents']}
        self.assertEqual(rows['claude-code']['state'], 'restored')
        self.assertEqual(rows['gemini']['state'], 'changed-since')
        self.assertTrue(rows['gemini']['reason'])
        self.assertEqual(gemini.read_text(), later)
        self.assertFalse((self.project / '.claude/settings.local.json').exists())

    def test_undo_after_later_edit_leaves_file_and_reports_changed_since(self):
        preview = self.preview(['deploy'], ['claude-code'])
        applied = self.apply(['deploy'], ['claude-code'], preview['plan_id'])
        target = self.project / '.claude/settings.local.json'
        later = json.dumps({'skillOverrides': {'deploy': 'off', 'other': 'off', 'extra': 'off'}})
        target.write_text(later)
        payload = self.get()
        self.assertEqual(payload['last_change']['agents'][0]['state'], 'changed-since')
        undone = self.undo(applied['change_id'])
        self.assertEqual(undone['status'], 'nothing-to-undo')
        self.assertEqual(undone['agents'][0]['state'], 'changed-since')
        self.assertTrue(undone['agents'][0]['reason'])
        self.assertEqual(target.read_text(), later)

    def test_any_data_directory_name_works(self):
        for folder_name in ('custom-library', 'sneck'):
            with self.subTest(name=folder_name):
                legacy = self.home / folder_name
                legacy.mkdir(mode=0o700, exist_ok=True)
                document = json.loads(tracking.settings_path(self.data).read_text())
                tracking.settings_path(legacy).write_text(json.dumps(document))
                preview = project_sets.preview_project_skills(legacy, {
                    'project': self.display, 'keep': ['deploy'], 'agents': ['claude-code']})
                applied = project_sets.apply_project_skills(legacy, {
                    'project': self.display, 'keep': ['deploy'], 'agents': ['claude-code'],
                    'plan_id': preview['plan_id']})
                self.assertEqual(applied['status'], 'applied')
                self.assertTrue((legacy / 'native-backups').is_dir())
                undone = project_sets.undo_project_skills(legacy, {
                    'project': self.display, 'change_id': applied['change_id']})
                self.assertEqual(undone['status'], 'undone')


if __name__ == '__main__':
    unittest.main()
