"""Pause all skills: the engine, the change-group record and the HTTP contract.

Fixtures are synthetic skills in temporary projects; nothing here reads a real
skill, a real home folder or a real settings file.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
from platform_needs import needs_project_writes
import errno
import http.client
import json
import os
import threading
import unittest
from pathlib import Path
from unittest import mock

from sneck import (
    native_profiles, pause_all, problem_skill, project_plans, project_sets, skill_recovery)
from sneck.store import Store
from sneck.webapp import WebAppServer
from tests.test_problem_skill import Crash, ProblemCase

SETTINGS = {'claude-code': '.claude/settings.local.json', 'gemini': '.gemini/settings.json',
            'opencode': 'opencode.json'}
WRITE = ['claude-code', 'opencode', 'gemini']


class PauseCase(ProblemCase):
    def body(self, agents=None, **extra):
        return {'project': self.display, 'agents': agents or ['claude-code'], **extra}

    def preview(self, agents=None):
        return pause_all.preview(self.data, self.body(agents))

    def pause(self, agents=None):
        agents = agents or ['claude-code']
        plan = self.preview(agents)
        self.assertTrue(plan['pause']['ready'], plan['pause'])
        return pause_all.apply(self.data, self.body(agents, plan_id=plan['plan_id']))

    def resume(self, change_id):
        return pause_all.resume(self.data, {'project': self.display, 'change_id': change_id})

    def refused(self, call, code):
        with self.assertRaises(project_sets.ProjectSetError) as caught:
            call()
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(caught.exception.status, 409)
        return caught.exception

    def paused(self):
        return pause_all.get_state(self.data)['paused']

    def choose(self, keep, agents=None):
        body = {'project': self.display, 'keep': keep, 'agents': agents or ['claude-code']}
        plan = project_plans.preview_project_skills(self.data, body)
        return project_plans.apply_project_skills(self.data, {**body, 'plan_id': plan['plan_id']})


@needs_project_writes
class PauseRoundTripTests(PauseCase):
    def test_the_preview_says_what_will_happen_and_writes_nothing(self):
        before = self.snapshot()
        plan = self.preview()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.open_changes(), 0)
        pause = plan['pause']
        self.assertTrue(pause['ready'])
        self.assertIsNone(pause['code'])
        self.assertEqual(pause['count'], 6)
        self.assertEqual(pause['agents'], [{'id': 'claude-code', 'name': 'Claude Code'}])
        self.assertEqual(pause['not_paused'], [])
        self.assertEqual(
            pause['message'],
            'Turns off 6 skills in app for Claude Code until you resume. '
            'Plugin skills are not affected.')
        self.assertEqual(plan['keep'], [])
        self.assertTrue(plan['changes'])
        self.assertEqual([row['status'] for row in plan['agents']], ['will-change'])

    def test_one_skill_is_singular(self):
        for name in self.names[1:]:
            folder = self.project / '.claude/skills' / name
            (folder / 'SKILL.md').unlink()
            folder.rmdir()
        plan = self.preview()
        self.assertEqual(plan['pause']['count'], 1)
        self.assertTrue(plan['pause']['message'].startswith('Turns off 1 skill in app for'))

    def test_the_count_is_the_distinct_skills_across_agents(self):
        plan = self.preview(WRITE)
        self.assertEqual(plan['pause']['count'], 6)
        self.assertEqual(
            plan['pause']['message'],
            'Turns off 6 skills in app for Claude Code, OpenCode and Gemini CLI until you resume. '
            'Plugin skills are not affected.')

    def check_round_trip(self, agent, existing=False):
        target = self.project / SETTINGS[agent]
        if existing:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps({'theme': 'dark', 'keep': [1, 2]}, indent=2) + '\n')
            os.chmod(target, 0o640)
        before = self.snapshot()
        self.agent = agent
        result = self.pause([agent])
        self.assertEqual(result['status'], 'paused')
        self.assertEqual(self.loaded(), set())
        self.assertEqual(self.open_changes(), 1)
        self.assertNotEqual(self.snapshot(), before)
        outcome = self.resume(result['change_id'])
        self.assertEqual(outcome['status'], 'resumed')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.loaded(), set(self.names))
        self.assertEqual(self.paused(), [])
        self.assertEqual(self.open_changes(), 0)

    def test_claude_code_comes_back_byte_for_byte(self):
        self.check_round_trip('claude-code')

    def test_gemini_cli_comes_back_byte_for_byte(self):
        self.check_round_trip('gemini')

    def test_opencode_comes_back_byte_for_byte(self):
        self.check_round_trip('opencode')

    def test_existing_settings_come_back_byte_for_byte_with_their_mode(self):
        for agent in WRITE:
            with self.subTest(agent=agent):
                self.check_round_trip(agent, existing=True)
                (self.project / SETTINGS[agent]).unlink()

    def test_a_file_that_did_not_exist_is_gone_again(self):
        for agent in WRITE:
            with self.subTest(agent=agent):
                self.assertFalse((self.project / SETTINGS[agent]).exists())
                self.agent = agent
                result = self.pause([agent])
                self.assertTrue((self.project / SETTINGS[agent]).is_file())
                self.resume(result['change_id'])
                self.assertFalse((self.project / SETTINGS[agent]).exists())

    def test_all_three_agents_pause_as_one_ordinary_change_group(self):
        before = self.snapshot()
        result = self.pause(WRITE)
        self.assertEqual(result['status'], 'paused')
        self.assertEqual({row['id']: row['state'] for row in result['agents']},
                         {agent: 'changed' for agent in WRITE})
        change = project_plans.last_change(self.data, self.real())
        self.assertEqual(change['id'], result['change_id'])
        self.assertEqual(change['kind'], 'pause')
        self.assertEqual(self.open_changes(), 1)
        for agent in WRITE:
            self.agent = agent
            self.assertEqual(self.loaded(), set())
        self.assertEqual(self.resume(result['change_id'])['status'], 'resumed')
        self.assertEqual(self.snapshot(), before)

    def test_skills_that_were_already_off_stay_off_after_resume(self):
        target = self.project / SETTINGS['claude-code']
        target.write_text(json.dumps({'skillOverrides': {'bravo': 'off'}}, indent=2) + '\n')
        before = self.snapshot()
        plan = self.preview()
        self.assertEqual(plan['pause']['count'], 5)
        result = self.pause()
        self.resume(result['change_id'])
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn('bravo', self.loaded())

    def test_the_ordinary_undo_also_ends_the_pause(self):
        before = self.snapshot()
        result = self.pause()
        undone = project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': result['change_id']})
        self.assertEqual(undone['status'], 'undone')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.paused(), [])

    def test_resume_twice_changes_nothing_the_second_time(self):
        result = self.pause()
        self.resume(result['change_id'])
        after = self.snapshot()
        self.refused(lambda: self.resume(result['change_id']), 'not_paused')
        self.assertEqual(self.snapshot(), after)

    def test_a_change_that_is_not_a_pause_cannot_be_resumed(self):
        body = {'project': self.display, 'keep': ['alpha'], 'agents': ['claude-code']}
        plan = project_plans.preview_project_skills(self.data, body)
        applied = project_plans.apply_project_skills(self.data, {**body, 'plan_id': plan['plan_id']})
        after = self.snapshot()
        self.refused(lambda: self.resume(applied['change_id']), 'not_paused')
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(self.open_changes(), 1)



class PauseRefusalTests(PauseCase):
    def test_a_system_that_cannot_write_safely_is_told_so_and_nothing_changes(self):
        before = self.snapshot()
        with mock.patch('sneck.native_profiles.writes_supported', return_value=False):
            plan = self.preview()
            self.assertFalse(plan['pause']['ready'])
            self.assertIn('on this platform, such as Windows', json.dumps(plan, ensure_ascii=False))
            with self.assertRaises(project_sets.ProjectSetError):
                pause_all.apply(self.data, self.body(plan_id=plan['plan_id']))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.paused(), [])

    @needs_project_writes
    def test_nothing_on_gives_an_answer_and_writes_nothing(self):
        target = self.project / SETTINGS['claude-code']
        target.write_text(json.dumps({'skillOverrides': {name: 'off' for name in self.names}},
                                     indent=2) + '\n')
        before = self.snapshot()
        plan = self.preview()
        self.assertFalse(plan['pause']['ready'])
        self.assertEqual(plan['pause']['code'], 'nothing_on')
        self.assertEqual(plan['pause']['message'],
                         'Nothing is on for Claude Code in app, so there is nothing to pause.')
        self.assertFalse(plan['changes'])
        error = self.refused(lambda: pause_all.apply(
            self.data, self.body(plan_id=plan['plan_id'])), 'nothing_on')
        self.assertIn('nothing to pause', error.message)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.open_changes(), 0)

    @needs_project_writes
    def test_a_project_with_no_skills_has_nothing_to_pause(self):
        for base in SETTINGS.values():
            self.assertFalse((self.project / base).exists())
        import shutil
        for folder in ('.claude', '.gemini', '.opencode'):
            shutil.rmtree(self.project / folder)
        before = self.snapshot()
        plan = self.preview(WRITE)
        self.assertEqual(plan['pause']['code'], 'nothing_on')
        self.assertIn('Claude Code, OpenCode and Gemini CLI', plan['pause']['message'])
        self.refused(lambda: pause_all.apply(
            self.data, self.body(WRITE, plan_id=plan['plan_id'])), 'nothing_on')
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_pausing_twice_says_so_and_writes_nothing(self):
        first = self.pause()
        after = self.snapshot()
        plan = self.preview()
        self.assertEqual(plan['pause']['code'], 'already_paused')
        self.assertFalse(plan['pause']['ready'])
        self.assertEqual(plan['pause']['message'],
                         'Skills are already paused in app. Resume them first.')
        self.refused(lambda: pause_all.apply(
            self.data, self.body(plan_id='a' * 64)), 'already_paused')
        self.refused(lambda: pause_all.apply(
            self.data, self.body(['gemini'], plan_id='a' * 64)), 'already_paused')
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(self.open_changes(), 1)
        self.assertEqual(self.paused()[0]['change_id'], first['change_id'])

    @needs_project_writes
    def test_an_open_problem_skill_search_blocks_a_pause(self):
        session = self.start()
        after = self.snapshot()
        plan = self.preview()
        self.assertEqual(plan['pause']['code'], 'search_open')
        self.assertFalse(plan['pause']['ready'])
        self.assertEqual(
            plan['pause']['message'],
            'A search for a problem skill is open. Stop it and put everything back first.')
        self.refused(lambda: pause_all.apply(
            self.data, self.body(plan_id=plan['plan_id'] or 'a' * 64)), 'search_open')
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(self.open_changes(), 1)
        self.finish(session)
        self.assertTrue(self.preview()['pause']['ready'])

    def test_a_damaged_search_file_also_blocks_a_pause(self):
        problem_skill.session_path(self.data).write_text('{broken')
        before = self.snapshot()
        self.assertEqual(self.preview()['pause']['code'], 'search_open')
        self.refused(lambda: pause_all.apply(
            self.data, self.body(plan_id='a' * 64)), 'search_open')
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_a_pause_sits_on_top_of_a_choice_and_leaves_its_undo_working(self):
        original = self.snapshot()
        choice = self.choose(['alpha', 'bravo'])
        chosen = self.snapshot()
        self.assertEqual(self.loaded(), {'alpha', 'bravo'})
        shown = self.preview()
        self.assertTrue(shown['pause']['ready'], shown['pause'])
        self.assertEqual(shown['pause']['count'], 2)
        result = self.pause()
        self.assertEqual(self.loaded(), set())
        self.assertEqual(project_plans.last_change(self.data, self.real())['id'], result['change_id'])
        self.resume(result['change_id'])
        self.assertEqual(self.snapshot(), chosen)
        self.assertEqual(self.loaded(), {'alpha', 'bravo'})
        last = project_plans.last_change(self.data, self.real())
        self.assertEqual((last['id'], last['can_undo']), (choice['change_id'], True))
        undone = project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': choice['change_id']})
        self.assertEqual(undone['status'], 'undone')
        self.assertEqual(self.snapshot(), original)

    @needs_project_writes
    def test_a_pause_on_top_of_a_choice_for_another_agent_is_allowed_too(self):
        self.choose(['alpha'], ['gemini'])
        self.assertTrue(self.preview(['claude-code'])['pause']['ready'])
        self.assertTrue(self.preview(['gemini'])['pause']['ready'])

    @needs_project_writes
    def test_a_change_that_was_undone_does_not_block(self):
        body = {'project': self.display, 'keep': ['alpha'], 'agents': ['claude-code']}
        plan = project_plans.preview_project_skills(self.data, body)
        applied = project_plans.apply_project_skills(self.data, {**body, 'plan_id': plan['plan_id']})
        project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': applied['change_id']})
        self.assertTrue(self.preview()['pause']['ready'])

    def test_a_stale_plan_is_refused_and_writes_nothing(self):
        plan = self.preview()
        (self.project / SETTINGS['claude-code']).write_text(
            json.dumps({'skillOverrides': {'alpha': 'off'}}, indent=2) + '\n')
        before = self.snapshot()
        self.refused(lambda: pause_all.apply(
            self.data, self.body(plan_id=plan['plan_id'])), 'stale_plan')
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_agents_sneck_cannot_write_for_are_named_as_not_paused(self):
        before = self.snapshot()
        plan = self.preview(['claude-code', 'codex', 'commandcode', 'cursor'])
        pause = plan['pause']
        self.assertTrue(pause['ready'])
        self.assertEqual([item['id'] for item in pause['agents']], ['claude-code'])
        self.assertEqual([item['id'] for item in pause['not_paused']],
                         ['codex', 'cursor', 'commandcode'])
        for item in pause['not_paused']:
            self.assertTrue(item['reason'].endswith('.'), item)
            self.assertIn(item['name'], item['reason'])
        self.assertEqual([row['id'] for row in plan['agents']], ['claude-code'])
        self.assertEqual(self.snapshot(), before)
        result = pause_all.apply(
            self.data, self.body(['claude-code', 'codex', 'commandcode', 'cursor'],
                                 plan_id=plan['plan_id']))
        self.assertEqual(result['status'], 'paused')
        self.assertEqual([row['id'] for row in result['agents']], ['claude-code'])
        self.assertEqual(self.open_changes(), 1)

    def test_no_agent_sneck_can_write_for_is_a_clear_answer(self):
        before = self.snapshot()
        plan = self.preview(['codex', 'cursor'])
        self.assertFalse(plan['pause']['ready'])
        self.assertEqual(plan['pause']['code'], 'no_agent')
        self.assertIsNone(plan['plan_id'])
        self.assertEqual(plan['agents'], [])
        self.assertEqual([item['id'] for item in plan['pause']['not_paused']], ['codex', 'cursor'])
        self.refused(lambda: pause_all.apply(
            self.data, self.body(['codex'], plan_id='a' * 64)), 'no_agent')
        self.assertEqual(self.snapshot(), before)

    def test_bad_requests_are_400_and_write_nothing(self):
        before = self.snapshot()
        bad = [
            ('preview', {}), ('preview', {'project': self.display}),
            ('preview', {'agents': ['claude-code']}),
            ('preview', {'project': self.display, 'agents': []}),
            ('preview', {'project': self.display, 'agents': 'claude-code'}),
            ('preview', {'project': self.display, 'agents': ['nobody']}),
            ('preview', {'project': self.display, 'agents': ['claude-code', 'claude-code']}),
            ('preview', {'project': 7, 'agents': ['claude-code']}),
            ('preview', {'project': self.display, 'agents': ['claude-code'], 'keep': []}),
            ('apply', {'project': self.display, 'agents': ['claude-code']}),
            ('apply', {'project': self.display, 'agents': ['claude-code'], 'plan_id': 'short'}),
            ('resume', {'project': self.display}),
            ('resume', {'project': self.display, 'change_id': 'nope'}),
            ('resume', {'project': self.display, 'change_id': 'a' * 32, 'agents': []}),
        ]
        for name, body in bad:
            with self.subTest(name=name, body=body):
                with self.assertRaises(project_sets.StoreError) as caught:
                    getattr(pause_all, name)(self.data, body)
                self.assertNotIsInstance(caught.exception, project_sets.ProjectSetError)
        with self.assertRaises(project_sets.StoreError):
            pause_all.preview(self.data, [1])
        self.assertEqual(self.snapshot(), before)

    def test_a_project_that_is_not_listed_is_refused(self):
        with self.assertRaises(project_sets.ProjectSetError) as caught:
            pause_all.preview(self.data, {'project': '~/elsewhere', 'agents': ['claude-code']})
        self.assertEqual(caught.exception.code, 'project_not_listed')

    def test_an_untracked_agent_is_refused(self):
        self.write_tracking(tracked=['gemini'])
        with self.assertRaises(project_sets.StoreError) as caught:
            self.preview(['claude-code'])
        self.assertIn('not tracked', str(caught.exception))

    def test_a_read_only_project_is_refused_and_writes_nothing(self):
        before = self.snapshot()
        os.chmod(self.project, 0o500)
        self.addCleanup(os.chmod, self.project, 0o700)
        if os.access(self.project, os.W_OK):
            self.skipTest('this user can write to a read-only folder')
        plan = self.preview()
        self.assertFalse(plan['pause']['ready'])
        self.assertIn(plan['pause']['code'], ('cannot_pause', 'project_unavailable'))
        os.chmod(self.project, 0o700)
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_problem_skill_cannot_start_while_paused(self):
        result = self.pause()
        after = self.snapshot()
        error = self.refused(lambda: self.act(
            action='start', project=self.display, agent='claude-code'), 'paused')
        self.assertEqual(
            error.message,
            'Skills are paused in app, so a search would find nothing that is on. '
            'Resume them first.')
        self.assertFalse(problem_skill.session_path(self.data).exists())
        self.assertEqual(self.snapshot(), after)
        self.resume(result['change_id'])
        self.assertEqual(self.start()['phase'], 'all-off')

    @needs_project_writes
    def test_problem_skill_start_on_another_project_is_not_blocked(self):
        other = self.home / 'work/other'
        other.mkdir(parents=True)
        for base in SKILL_DIRS_FOR_OTHER:
            self.add_skill(other / base, 'zulu')
        self.write_tracking(folders=[self.display, str(other).replace(str(self.home), '~')])
        self.pause()
        session = self.act(action='start', project=str(other).replace(str(self.home), '~'),
                           agent='claude-code')['session']
        self.assertEqual(session['total'], 1)


SKILL_DIRS_FOR_OTHER = ('.claude/skills',)


class PauseStateTests(PauseCase):
    def test_nothing_is_paused_by_default(self):
        self.assertEqual(pause_all.get_state(self.data), {'paused': []})

    @needs_project_writes
    def test_state_comes_from_the_settings_not_from_a_flag(self):
        result = self.pause(['claude-code', 'gemini'])
        entry, = self.paused()
        self.assertEqual(entry['project'], self.display)
        self.assertEqual(entry['name'], 'app')
        self.assertEqual(entry['change_id'], result['change_id'])
        self.assertTrue(entry['can_resume'])
        self.assertIsNone(entry['reason'])
        self.assertEqual(entry['since'], project_plans.last_change(self.data, self.real())['at'])
        self.assertEqual(
            [(row['id'], row['name'], row['state'], row['off']) for row in entry['agents']],
            [('claude-code', 'Claude Code', 'applied', 6), ('gemini', 'Gemini CLI', 'applied', 6)])
        self.assertEqual(set(entry), {'project', 'name', 'change_id', 'since', 'agents',
                                      'can_resume', 'reason', 'note'})
        # Put the files back by hand: the label goes away with the state.
        for agent in ('claude-code', 'gemini'):
            (self.project / SETTINGS[agent]).unlink()
        self.assertEqual(self.paused(), [])

    @needs_project_writes
    def test_a_pause_that_was_resumed_is_gone_from_the_state(self):
        result = self.pause()
        self.resume(result['change_id'])
        self.assertEqual(self.paused(), [])
        self.assertEqual(pause_all.get_state(self.data), {'paused': []})

    @needs_project_writes
    def test_state_of_two_projects(self):
        other = self.home / 'work/other'
        for name in ('zulu', 'yankee'):
            self.add_skill(other / '.claude/skills', name)
        shown = '~/work/other'
        self.write_tracking(folders=[self.display, shown])
        self.pause()
        plan = pause_all.preview(self.data, {'project': shown, 'agents': ['claude-code']})
        self.assertEqual(plan['pause']['count'], 2)
        pause_all.apply(self.data, {'project': shown, 'agents': ['claude-code'],
                                    'plan_id': plan['plan_id']})
        self.assertEqual(sorted(entry['project'] for entry in self.paused()),
                         sorted([self.display, shown]))

    def edit_like_claude_code(self, agent='claude-code'):
        target = self.project / SETTINGS[agent]
        document = json.loads(target.read_text())
        document.setdefault('permissions', {}).setdefault('allow', []).append('Bash(ls:*)')
        target.write_text(json.dumps(document, indent=2) + '\n')

    def permissions(self, agent='claude-code'):
        return json.loads((self.project / SETTINGS[agent]).read_text()).get('permissions')

    @needs_project_writes
    def test_a_pause_whose_file_changed_keeps_its_banner_and_resume_keeps_the_edit(self):
        result = self.pause()
        self.edit_like_claude_code()
        entry, = self.paused()
        self.assertTrue(entry['can_resume'])
        self.assertEqual(entry['note'], pause_all.KEPT_NOTE)
        self.assertEqual([(row['state'], row['off']) for row in entry['agents']],
                         [('changed-since', 6)])
        self.assertEqual(self.loaded(), set())
        done = self.resume(result['change_id'])
        self.assertEqual(done['message'], skill_recovery.RECOVERED)
        self.assertEqual(self.loaded(), set(self.names))
        self.assertEqual(self.permissions(), {'allow': ['Bash(ls:*)']})
        self.assertEqual(self.paused(), [])

    @needs_project_writes
    def test_a_pause_edited_by_hand_still_off_keeps_its_banner(self):
        result = self.pause()
        target = self.project / SETTINGS['claude-code']
        edited = json.loads(target.read_text())
        edited['skillOverrides']['alpha'] = 'on'
        target.write_text(json.dumps(edited, indent=2) + '\n')
        entry, = self.paused()
        self.assertEqual([row['off'] for row in entry['agents']], [5])
        self.assertEqual(self.loaded(), {'alpha'})
        self.resume(result['change_id'])
        self.assertEqual(self.loaded(), set(self.names))

    @needs_project_writes
    def test_a_pause_clears_itself_when_the_skills_were_turned_on_another_way(self):
        self.pause()
        self.edit_like_claude_code()
        self.assertEqual(len(self.paused()), 1)
        self.choose(list(self.names))
        self.assertEqual(self.loaded(), set(self.names))
        self.assertEqual(self.paused(), [])
        self.assertEqual(self.permissions(), {'allow': ['Bash(ls:*)']})

    @needs_project_writes
    def test_a_pause_with_one_agent_changed_resumes_one_exactly_and_one_kept(self):
        before = self.snapshot()
        result = self.pause(['claude-code', 'gemini'])
        target = self.project / SETTINGS['gemini']
        edited = json.loads(target.read_text())
        edited['theme'] = 'dark'
        target.write_text(json.dumps(edited) + '\n')
        entry, = self.paused()
        self.assertTrue(entry['can_resume'])
        self.assertEqual({row['id']: row['state'] for row in entry['agents']},
                         {'claude-code': 'applied', 'gemini': 'changed-since'})
        self.assertEqual(next(row for row in entry['agents'] if row['id'] == 'gemini')['off'], 6)
        done = self.resume(result['change_id'])
        self.assertEqual(done['message'], skill_recovery.RECOVERED)
        self.assertEqual(sorted(row['id'] for row in done['agents']), ['claude-code', 'gemini'])
        self.assertEqual(self.paused(), [])
        self.assertEqual(json.loads(target.read_text())['theme'], 'dark')
        self.assertEqual(self.snapshot().get(SETTINGS['claude-code']),
                         before.get(SETTINGS['claude-code']))

    @needs_project_writes
    def test_a_rewritten_settings_file_with_the_skills_on_ends_the_pause(self):
        result = self.pause()
        (self.project / SETTINGS['claude-code']).write_text('{"skillOverrides": {}}\n')
        self.assertEqual(self.paused(), [])
        self.refused(lambda: self.resume(result['change_id']), 'not_paused')

    @needs_project_writes
    def test_names_that_cannot_be_known_are_said_and_nothing_is_written(self):
        result = self.pause()
        self.edit_like_claude_code()
        before = self.snapshot()
        with mock.patch.object(skill_recovery, 'started_on', return_value=None):
            entry, = self.paused()
            self.assertFalse(entry['can_resume'])
            self.assertIn('Project skills', entry['reason'])
            error = self.refused(lambda: self.resume(result['change_id']), 'resume_unknown')
        self.assertIn('Project skills', error.message)
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_an_unreadable_file_says_the_names_cannot_be_known_and_writes_nothing(self):
        result = self.pause()
        target = self.project / SETTINGS['claude-code']
        target.write_text('{ not json')
        before = self.snapshot()
        entry, = self.paused()
        self.assertEqual(entry['agents'][0]['state'], 'changed-since')
        self.assertFalse(entry['can_resume'])
        error = self.refused(lambda: self.resume(result['change_id']), 'resume_unknown')
        self.assertIn('Project skills', error.message)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(len(self.paused()), 1)

    @needs_project_writes
    def test_a_read_only_settings_folder_deletes_nothing_and_says_what_may_be_off(self):
        result = self.pause()
        self.edit_like_claude_code()
        folder = self.project / '.claude'
        before = self.snapshot()
        folder.chmod(0o500)
        self.addCleanup(folder.chmod, 0o700)
        with self.assertRaises(skill_recovery.RecoveryError) as raised:
            self.resume(result['change_id'])
        where = raised.exception.extra['may_be_off']
        self.assertEqual((where['name'], where['agent']['name'], where['count']), ('app', 'Claude Code', 6))
        self.assertIn('may still be off', raised.exception.message)
        self.assertEqual(raised.exception.code, 'read_only')
        folder.chmod(0o700)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(len(self.paused()), 1)
        self.assertEqual(self.resume(result['change_id'])['message'], skill_recovery.RECOVERED)

    @needs_project_writes
    def test_a_full_disk_is_said_in_plain_words(self):
        result = self.pause()
        self.edit_like_claude_code()
        full = OSError(errno.ENOSPC, 'No space left on device', str(self.project))
        with mock.patch.object(project_plans, 'apply_project_skills', side_effect=full):
            with self.assertRaises(skill_recovery.RecoveryError) as raised:
                self.resume(result['change_id'])
        self.assertEqual(raised.exception.code, 'disk_full')
        self.assertIn('disk is full', raised.exception.message)
        self.assertNotIn(str(self.home), raised.exception.message)
        self.assertNotIn('Errno', raised.exception.message)

    @needs_project_writes
    def test_an_unreadable_project_has_an_unknown_count(self):
        self.pause()
        with mock.patch.object(project_sets, 'build_context', side_effect=OSError('nope')):
            entry, = self.paused()
        self.assertTrue(entry['can_resume'])
        self.assertEqual([row['off'] for row in entry['agents']], [None])


@needs_project_writes
class PauseVerifyTests(PauseCase):
    def test_resume_checks_the_bytes_and_refuses_to_claim_success(self):
        result = self.pause()
        real_undo = project_plans.undo_project_skills

        def undo_that_lies(data_dir, body):
            outcome = real_undo(data_dir, body)
            target = self.project / SETTINGS['claude-code']
            target.write_text('{"skillOverrides": {"alpha": "off"}}\n')
            return outcome

        with mock.patch.object(project_plans, 'undo_project_skills', undo_that_lies):
            error = self.refused(lambda: self.resume(result['change_id']), 'resume_unconfirmed')
        self.assertIn('could not confirm', error.message)

    def test_resume_when_the_undo_reports_changed_since_recovers_instead_of_claiming_an_undo(self):
        result = self.pause()
        changed = {'status': 'partly-undone', 'agents': [
            {'id': 'claude-code', 'name': 'Claude Code', 'state': 'changed-since', 'reason': 'x'}]}
        with mock.patch.object(project_plans, 'undo_project_skills', return_value=changed):
            done = self.resume(result['change_id'])
        self.assertEqual(done['message'], skill_recovery.RECOVERED)
        self.assertEqual(self.loaded(), set(self.names))

@needs_project_writes
class PauseCrashTests(PauseCase):
    def crash_on_second_agent(self):
        calls = {'count': 0}
        real = project_plans.apply_native

        def wrapper(*args, **kwargs):
            calls['count'] += 1
            if calls['count'] == 2:
                raise Crash()
            return real(*args, **kwargs)
        return mock.patch.object(project_plans, 'apply_native', wrapper)

    def test_a_crash_between_agents_leaves_one_ordinary_undo(self):
        before = self.snapshot()
        plan = self.preview(WRITE)
        with self.crash_on_second_agent(), self.assertRaises(Crash):
            pause_all.apply(self.data, self.body(WRITE, plan_id=plan['plan_id']))
        self.assertEqual(self.open_changes(), 1)
        entry, = self.paused()
        self.assertEqual([(row['id'], row['state']) for row in entry['agents']],
                         [('claude-code', 'applied'), ('opencode', 'not-applied'),
                          ('gemini', 'not-applied')])
        self.assertTrue(entry['can_resume'])
        change = project_plans.last_change(self.data, self.real())
        self.assertEqual(change['kind'], 'pause')
        self.assertFalse(change['complete'])
        # It cannot be paused again on top of itself, and it can be resumed.
        self.assertEqual(self.preview(WRITE)['pause']['code'], 'already_paused')
        self.assertEqual(self.resume(entry['change_id'])['status'], 'resumed')
        self.assertEqual(self.snapshot(), before)

    def test_the_ordinary_undo_restores_a_half_finished_pause(self):
        before = self.snapshot()
        plan = self.preview(WRITE)
        with self.crash_on_second_agent(), self.assertRaises(Crash):
            pause_all.apply(self.data, self.body(WRITE, plan_id=plan['plan_id']))
        change = project_plans.last_change(self.data, self.real())
        undone = project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': change['id']})
        self.assertEqual(undone['status'], 'undone')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.paused(), [])

    def test_a_failure_between_agents_restores_the_first_one(self):
        before = self.snapshot()
        plan = self.preview(WRITE)
        calls = {'count': 0}
        real = project_plans.apply_native

        def wrapper(*args, **kwargs):
            calls['count'] += 1
            if calls['count'] == 2:
                raise native_profiles.NativeProfileError('disk said no')
            return real(*args, **kwargs)

        with mock.patch.object(project_plans, 'apply_native', wrapper):
            with self.assertRaises(project_sets.ProjectSetError) as caught:
                pause_all.apply(self.data, self.body(WRITE, plan_id=plan['plan_id']))
        self.assertEqual(caught.exception.code, 'apply_failed')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.paused(), [])
        self.assertEqual(self.open_changes(), 0)

    def test_a_crash_after_the_last_write_is_a_whole_pause(self):
        plan = self.preview()
        real = project_plans.apply_native

        def wrapper(*args, **kwargs):
            real(*args, **kwargs)
            raise Crash()

        with mock.patch.object(project_plans, 'apply_native', wrapper), self.assertRaises(Crash):
            pause_all.apply(self.data, self.body(plan_id=plan['plan_id']))
        entry, = self.paused()
        self.assertEqual(self.resume(entry['change_id'])['status'], 'resumed')
        self.assertEqual(self.loaded(), set(self.names))


@needs_project_writes
class GroupRecordTests(PauseCase):
    def record_files(self):
        folder = self.data / 'native-backups'
        return sorted(folder.glob('*.json'))

    def test_the_record_carries_the_kind_and_stays_a_valid_ordinary_record(self):
        result = self.pause(WRITE)
        files = self.record_files()
        self.assertEqual(len(files), 3)
        for path in files:
            group = json.loads(path.read_text())['group']
            self.assertEqual(group['kind'], 'pause')
            self.assertEqual(group['id'], result['change_id'])
            self.assertEqual(group['agents'], WRITE)
        records = native_profiles.change_records(self.data)
        self.assertEqual({record['group']['kind'] for record in records}, {'pause'})

    def test_an_ordinary_change_has_no_kind_and_old_records_still_read(self):
        body = {'project': self.display, 'keep': ['alpha'], 'agents': ['claude-code']}
        plan = project_plans.preview_project_skills(self.data, body)
        applied = project_plans.apply_project_skills(self.data, {**body, 'plan_id': plan['plan_id']})
        path, = self.record_files()
        raw = json.loads(path.read_text())
        self.assertEqual(set(raw['group']), {'id', 'agents', 'at'})
        records = native_profiles.change_records(self.data)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['group'], raw['group'])
        change = project_plans.last_change(self.data, self.real())
        self.assertEqual((change['id'], change['kind']), (applied['change_id'], None))
        self.assertEqual(self.paused(), [])

    def test_a_kind_that_is_not_pause_is_read_and_ignored(self):
        self.pause()
        path, = self.record_files()
        raw = json.loads(path.read_text())
        raw['group']['kind'] = 'tidy-up'
        path.write_text(json.dumps(raw, sort_keys=True, separators=(',', ':')))
        records = native_profiles.change_records(self.data)
        self.assertEqual(records[0]['group']['kind'], 'tidy-up')
        self.assertEqual(self.paused(), [])
        self.assertIsNotNone(project_plans.last_change(self.data, self.real()))

    def test_a_kind_that_is_not_text_makes_the_record_unreadable_like_any_bad_group(self):
        self.pause()
        path, = self.record_files()
        for bad in (7, ['pause'], '', 'x' * 40, 'Pause now', None):
            with self.subTest(kind=bad):
                raw = json.loads(path.read_text())
                raw['group']['kind'] = bad
                path.write_text(json.dumps(raw, sort_keys=True, separators=(',', ':')))
                self.assertEqual(native_profiles.change_records(self.data), [])
                self.assertEqual(self.paused(), [])

    def test_the_kind_survives_an_undo_rewrite_of_the_record(self):
        result = self.pause()
        self.resume(result['change_id'])
        path, = self.record_files()
        self.assertEqual(json.loads(path.read_text())['group']['kind'], 'pause')


class PauseWebTests(PauseCase):
    def setUp(self):
        super().setUp()
        self.store = Store(self.data)
        self.store.init_db()
        self.server = WebAppServer(self.store, host='127.0.0.1', port=0)
        self.port = self.server.httpd.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.httpd.server_close)
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None, raw=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        request_headers = {'Host': f'127.0.0.1:{self.port}'}
        request_headers.update(headers or {})
        data = raw
        if raw is None and body is not None:
            data = json.dumps(body).encode('utf-8')
            request_headers.setdefault('Content-Type', 'application/json')
        elif raw is None and method == 'POST':
            request_headers.setdefault('Content-Type', 'application/json')
        try:
            connection.request(method, path, body=data, headers=request_headers)
            response = connection.getresponse()
            text = response.read().decode('utf-8')
            return response.status, json.loads(text), text, dict(response.getheaders())
        finally:
            connection.close()

    def test_get_with_nothing_paused_is_empty_and_never_cached(self):
        status, payload, _text, headers = self.request('GET', '/api/pause')
        self.assertEqual((status, payload), (200, {'paused': []}))
        self.assertEqual(headers.get('Cache-Control'), 'no-store')

    @needs_project_writes
    def test_pause_and_resume_over_http_with_no_home_paths(self):
        before = self.snapshot()
        status, plan, text, _ = self.request('POST', '/api/pause/preview', self.body(WRITE))
        self.assertEqual(status, 200)
        self.assertNotIn(str(self.home), text)
        self.assertTrue(plan['pause']['ready'])
        status, result, text, _ = self.request(
            'POST', '/api/pause/apply', self.body(WRITE, plan_id=plan['plan_id']))
        self.assertEqual((status, result['status']), (200, 'paused'))
        self.assertNotIn(str(self.home), text)
        self.assertEqual(result['message'],
                         'Paused. Skills are off in app for Claude Code, OpenCode and Gemini CLI. '
                         'Start a new session in each agent to see the change.')
        status, shown, text, _ = self.request('GET', '/api/pause')
        self.assertEqual(status, 200)
        self.assertNotIn(str(self.home), text)
        entry, = shown['paused']
        self.assertEqual(entry['change_id'], result['change_id'])
        self.assertTrue(entry['can_resume'])
        status, outcome, text, _ = self.request(
            'POST', '/api/pause/resume',
            {'project': self.display, 'change_id': result['change_id']})
        self.assertEqual((status, outcome['status']), (200, 'resumed'))
        self.assertEqual(outcome['message'],
                         'Skills are back on in app for Claude Code, OpenCode and Gemini CLI.')
        self.assertNotIn(str(self.home), text)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.request('GET', '/api/pause')[1], {'paused': []})

    @needs_project_writes
    def test_the_project_skills_page_data_shows_the_kind(self):
        status, plan, _text, _ = self.request('POST', '/api/pause/preview', self.body())
        self.request('POST', '/api/pause/apply', self.body(plan_id=plan['plan_id']))
        status, payload, _text, _ = self.request(
            'GET', '/api/project-skills?project=' + self.display.replace('~', '%7E'))
        self.assertEqual(status, 200)
        self.assertEqual(payload['last_change']['kind'], 'pause')

    @needs_project_writes
    def test_refusals_are_409_with_a_code_and_a_message(self):
        self.pause()
        before = self.snapshot()
        status, payload, _text, _ = self.request(
            'POST', '/api/pause/apply', self.body(plan_id='a' * 64))
        self.assertEqual((status, payload['code']), (409, 'already_paused'))
        self.assertIn('already paused', payload['error'])
        status, payload, _text, _ = self.request(
            'POST', '/api/pause/resume', {'project': self.display, 'change_id': 'b' * 32})
        self.assertEqual((status, payload['code']), (409, 'not_paused'))
        self.assertEqual(self.snapshot(), before)

    def test_bad_bodies_are_400(self):
        before = self.snapshot()
        cases = [
            ('/api/pause/preview', {}), ('/api/pause/preview', {'project': self.display}),
            ('/api/pause/preview', {'project': self.display, 'agents': ['nobody']}),
            ('/api/pause/preview', {'project': self.display, 'agents': ['claude-code'], 'x': 1}),
            ('/api/pause/apply', {'project': self.display, 'agents': ['claude-code']}),
            ('/api/pause/resume', {'project': self.display, 'change_id': 'bad'}),
            ('/api/pause/resume', {'project': self.display}),
        ]
        for path, body in cases:
            with self.subTest(path=path, body=body):
                status, payload, _text, _ = self.request('POST', path, body)
                self.assertEqual(status, 400)
                self.assertEqual(payload['code'], 'bad_request')
        for raw in (b'[1]', b'{nope'):
            status, _payload, _text, _ = self.request(
                'POST', '/api/pause/preview', raw=raw, headers={'Content-Type': 'application/json'})
            self.assertEqual(status, 400)
        status, _payload, _text, _ = self.request(
            'POST', '/api/pause/preview', raw=b'{}',
            headers={'Content-Type': 'application/x-www-form-urlencoded'})
        self.assertEqual(status, 415)
        self.assertEqual(self.snapshot(), before)

    def test_cross_origin_requests_are_refused_and_write_nothing(self):
        plan = self.preview()
        before = self.snapshot()
        for headers in ({'Origin': 'http://attacker.example'}, {'Sec-Fetch-Site': 'cross-site'},
                        {'Host': f'attacker.example:{self.port}'}):
            with self.subTest(headers=headers):
                status, payload, _text, _ = self.request('GET', '/api/pause', headers=headers)
                self.assertEqual((status, payload['code']), (403, 'forbidden'))
                for path, body in (
                        ('/api/pause/preview', self.body()),
                        ('/api/pause/apply', self.body(plan_id=plan['plan_id']))):
                    status, _payload, _text, _ = self.request('POST', path, body, headers=headers)
                    self.assertEqual(status, 403)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.open_changes(), 0)

    @needs_project_writes
    def test_two_pauses_at_once_write_one_change(self):
        plan = self.preview()
        results = []

        def run():
            try:
                results.append(self.request('POST', '/api/pause/apply',
                                            self.body(plan_id=plan['plan_id']))[0])
            except Exception as exc:  # pragma: no cover - reported by the assertion
                results.append(repr(exc))

        threads = [threading.Thread(target=run) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(sorted(results), [200, 409, 409, 409])
        self.assertEqual(self.open_changes(), 1)
        self.assertEqual(len(self.paused()), 1)


class ModuleBoundaryTests(unittest.TestCase):
    def test_the_module_adds_no_store_method_or_cli_command(self):
        self.assertTrue(hasattr(pause_all, 'get_state'))
        self.assertFalse(hasattr(Store, 'pause_all'))
        from sneck import cli_parser
        source = Path(cli_parser.__file__).read_text(encoding='utf-8')
        self.assertNotIn('pause', source.lower())


if __name__ == '__main__':
    unittest.main()
