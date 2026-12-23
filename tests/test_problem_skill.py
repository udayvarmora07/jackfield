"""Find the problem skill: the pure rules, the engine round trip and the HTTP contract.

Fixtures are synthetic skills in temporary projects; nothing here reads a real
skill, a real home folder or a real settings file.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
from platform_needs import needs_project_writes
import http.client
import json
import math
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from sneck import problem_skill, project_plans, project_sets, skill_recovery, tracking
from sneck.store import Store
from sneck.webapp import WebAppServer

ALL_AGENTS = ['claude-code', 'codex', 'cursor', 'opencode', 'gemini', 'antigravity', 'commandcode']
WRITE_AGENTS = ('claude-code', 'gemini', 'opencode')
SKILL_DIRS = ('.claude/skills', '.gemini/skills', '.opencode/skills')
NAMES = ['alpha', 'bravo', 'charlie', 'delta', 'echo', 'foxtrot']


# --------------------------------------------------------------------------
# The pure rules
# --------------------------------------------------------------------------

def run_honest(names, culprits, limit=200):
    """Answer like a person: the problem is gone when every culprit is off."""
    answers = []
    for _ in range(limit):
        state = problem_skill.replay(names, answers)
        if state['phase'] == 'done':
            return answers, state
        gone = bool(culprits) and set(culprits) <= set(state['off'])
        answers.append('gone' if gone else 'still')
    raise AssertionError('the search did not end')


def run_either(names, culprits):
    """Answer gone when any culprit is off (the problem needs both to appear)."""
    answers = []
    for _ in range(200):
        state = problem_skill.replay(names, answers)
        if state['phase'] == 'done':
            return answers, state
        answers.append('gone' if set(culprits) & set(state['off']) else 'still')
    raise AssertionError('the search did not end')


class ReplayTests(unittest.TestCase):
    def test_every_culprit_position_is_found_within_the_bound(self):
        for count in range(1, 41):
            names = [f'skill-{index:02d}' for index in range(count)]
            bound = math.ceil(math.log2(count)) + 2 if count > 1 else 1
            for culprit in names:
                with self.subTest(count=count, culprit=culprit):
                    answers, state = run_honest(names, [culprit])
                    self.assertEqual(state['result'], 'found')
                    self.assertEqual(state['culprit'], culprit)
                    self.assertEqual(state['off'], [culprit])
                    self.assertLessEqual(len(answers), bound)

    def test_questions_left_never_understates_the_real_count(self):
        for count in (1, 2, 3, 7, 8, 40):
            names = [f'skill-{index:02d}' for index in range(count)]
            for culprit in names:
                answers = []
                total = len(run_honest(names, [culprit])[0])
                for index in range(total):
                    state = problem_skill.replay(names, answers)
                    self.assertGreaterEqual(state['questions_left_at_most'], total - index)
                    answers.append(run_honest(names, [culprit])[0][index])
                self.assertEqual(problem_skill.replay(names, answers)['questions_left_at_most'], 0)

    def test_sixty_skills_take_seven_or_eight_questions(self):
        names = [f'skill-{index:02d}' for index in range(60)]
        start = problem_skill.replay(names, [])
        self.assertEqual(start['questions_left_at_most'], 8)
        lengths = {len(run_honest(names, [culprit])[0]) for culprit in names}
        self.assertLessEqual(max(lengths), 8)
        self.assertGreaterEqual(min(lengths), 6)
        self.assertIn(8, lengths)

    def test_no_culprit_means_the_skills_are_not_the_cause(self):
        for count in (1, 2, 9, 40):
            names = [f'skill-{index:02d}' for index in range(count)]
            answers, state = run_honest(names, [])
            self.assertEqual(answers, ['still'])
            self.assertEqual(state['result'], 'not-skills')
            self.assertIsNone(state['culprit'])

    def test_pairs_that_only_fail_together_never_crash(self):
        names = [f'skill-{index:02d}' for index in range(12)]
        for first in range(len(names)):
            for second in range(first + 1, len(names)):
                pair = [names[first], names[second]]
                for runner in (run_honest, run_either):
                    with self.subTest(pair=pair, runner=runner.__name__):
                        _answers, state = runner(names, pair)
                        self.assertIn(state['result'], ('found', 'unclear'))
                        if state['result'] == 'found':
                            self.assertIn(state['culprit'], pair)

    def test_the_first_step_turns_every_name_off(self):
        state = problem_skill.replay(['a', 'b', 'c'], [])
        self.assertEqual((state['phase'], state['off']), ('all-off', ['a', 'b', 'c']))
        self.assertEqual(state['suspects'], ['a', 'b', 'c'])
        self.assertEqual(state['cleared'], [])

    def test_search_turns_off_the_second_half_and_keeps_the_rest_on(self):
        state = problem_skill.replay(['a', 'b', 'c', 'd', 'e'], ['gone'])
        self.assertEqual((state['phase'], state['off']), ('search', ['d', 'e']))
        after_gone = problem_skill.replay(['a', 'b', 'c', 'd', 'e'], ['gone', 'gone'])
        self.assertEqual(after_gone['suspects'], ['d', 'e'])
        after_still = problem_skill.replay(['a', 'b', 'c', 'd', 'e'], ['gone', 'still'])
        self.assertEqual(after_still['suspects'], ['a', 'b', 'c'])
        self.assertEqual(after_still['cleared'], ['d', 'e'])

    def test_one_suspect_left_by_still_is_confirmed_alone(self):
        state = problem_skill.replay(['a', 'b'], ['gone', 'still'])
        self.assertEqual((state['phase'], state['off']), ('confirm', ['a']))
        unclear = problem_skill.replay(['a', 'b'], ['gone', 'still', 'still'])
        self.assertEqual((unclear['result'], unclear['culprit']), ('unclear', None))
        found = problem_skill.replay(['a', 'b'], ['gone', 'still', 'gone'])
        self.assertEqual((found['result'], found['culprit']), ('found', 'a'))

    def test_one_skill_is_found_after_one_answer(self):
        self.assertEqual(problem_skill.replay(['only'], [])['questions_left_at_most'], 1)
        self.assertEqual(problem_skill.replay(['only'], ['gone'])['culprit'], 'only')
        self.assertEqual(problem_skill.replay(['only'], ['still'])['result'], 'not-skills')

    def test_not_sure_repeats_the_step_and_is_counted(self):
        base = problem_skill.replay(['a', 'b', 'c', 'd'], ['gone'])
        once = problem_skill.replay(['a', 'b', 'c', 'd'], ['gone', 'unsure'])
        self.assertEqual(once['off'], base['off'])
        self.assertEqual(once['asked'], 2)
        self.assertIsNone(once['hint'])
        twice = problem_skill.replay(['a', 'b', 'c', 'd'], ['gone', 'unsure', 'unsure'])
        self.assertEqual(twice['asked'], 3)
        self.assertIn('one exact request', twice['hint'])
        self.assertEqual(twice['questions_left_at_most'], base['questions_left_at_most'])
        cleared = problem_skill.replay(['a', 'b', 'c', 'd'], ['gone', 'unsure', 'unsure', 'still'])
        self.assertIsNone(cleared['hint'])

    def test_not_sure_does_not_split_by_itself(self):
        state = problem_skill.replay(['a', 'b', 'c', 'd'], ['unsure'] * 5)
        self.assertEqual(state['phase'], 'all-off')
        self.assertEqual(state['off'], ['a', 'b', 'c', 'd'])

    def test_bad_input_is_a_value_error(self):
        bad = [([], []), (['A'], []), (['a', 'a'], []), (['a'], ['maybe']), (['a'], ['gone', 'gone']),
               ('abc', []), (['a'] * 2, []), ([f's{i}' for i in range(5001)], [])]
        for names, answers in bad:
            with self.subTest(names=str(names)[:20], answers=answers):
                with self.assertRaises(ValueError):
                    problem_skill.replay(names, answers)
        with self.assertRaises(ValueError):
            problem_skill.replay(['a', 'b'], ['unsure'] * 401)

    def test_large_searches_stay_fast_and_bounded(self):
        names = [f'skill-{index:04d}' for index in range(5000)]
        answers, state = run_honest(names, ['skill-3777'])
        self.assertEqual(state['culprit'], 'skill-3777')
        self.assertLessEqual(len(answers), math.ceil(math.log2(5000)) + 2)


# --------------------------------------------------------------------------
# The engine round trip
# --------------------------------------------------------------------------

class Crash(BaseException):
    """A process dying: nothing may catch it."""


class ProblemCase(unittest.TestCase):
    agent = 'claude-code'
    names = NAMES

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.data = self.root / 'data'
        env = mock.patch.dict(os.environ, {
            'HOME': str(self.home), 'SNECK_DATA': str(self.data)})
        env.start()
        self.addCleanup(env.stop)
        self.project = self.home / 'work/app'
        self.project.mkdir(parents=True)
        self.display = tracking.display_path(self.project)
        self.write_tracking()
        for base in SKILL_DIRS:
            for name in self.names:
                self.add_skill(self.project / base, name)

    def write_tracking(self, folders=None, tracked=None):
        folders = [self.display] if folders is None else folders
        document = {
            'version': 1, 'revision': 0,
            'agents': {'chosen': True, 'tracked': ALL_AGENTS if tracked is None else tracked,
                       'seen': [], 'count_projects': {}},
            'custom_agents': [],
            'projects': {'folders': folders, 'showing': folders[0] if folders else None},
            'tool_groups': {'add-skills': True, 'check-setup': True, 'ai-assist': True},
        }
        self.data.mkdir(mode=0o700, parents=True, exist_ok=True)
        tracking.settings_path(self.data).write_text(json.dumps(document, indent=2) + '\n')

    @staticmethod
    def add_skill(base, name):
        folder = base / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'SKILL.md').write_text(
            f'---\nname: {name}\ndescription: Does {name}. Use when testing.\n---\nBody.\n')

    def snapshot(self):
        found = {}
        for path in sorted(self.project.rglob('*')):
            if path.is_file():
                found[str(path.relative_to(self.project))] = (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
            elif path.is_dir():
                found[str(path.relative_to(self.project)) + '/'] = None
        return found

    def act(self, **body):
        return problem_skill.act(self.data, body)

    def start(self, agent=None):
        return self.act(action='start', project=self.display, agent=agent or self.agent)['session']

    def answer(self, session, answer):
        return self.act(action='answer', session_id=session['id'], rev=session['rev'],
                        answer=answer)['session']

    def loaded(self):
        rows = project_sets.get_project_skills(self.data, self.display)['skills']
        return {row['name'] for row in rows if self.agent in row['on']}

    def real(self):
        return project_sets.resolve_listed(self.data, self.display)['real']

    def open_changes(self):
        groups, records = project_plans._project_groups(self.data, self.real())
        count = 0
        for group in groups.values():
            rows, _complete = project_plans._group_rows(group, self.real(), records)
            count += any(row['state'] == 'applied' for row in rows)
        return count

    def honest(self, session, culprits):
        """Answer for the current step like a person watching the agent."""
        gone = not (set(culprits) & self.loaded())
        return self.answer(session, 'gone' if gone else 'still')

    def search(self, culprits, stop_after=None):
        session = self.start()
        taken = 0
        while session['phase'] != 'done' and (stop_after is None or taken < stop_after):
            self.assertEqual(self.open_changes(), 1)
            self.assertEqual(self.loaded(), set(self.names) - set(session['off']))
            session = self.honest(session, culprits)
            taken += 1
        return session

    def finish(self, session, keep_off=False):
        return self.act(action='finish', session_id=session['id'], rev=session['rev'],
                        keep_off=keep_off)


class UnsupportedSystemTests(ProblemCase):
    def test_a_system_that_cannot_write_safely_is_told_so_and_nothing_changes(self):
        before = self.snapshot()
        with mock.patch('sneck.native_profiles.writes_supported', return_value=False):
            with self.assertRaises(project_sets.ProjectSetError) as caught:
                self.start()
        self.assertIn('on this platform, such as Windows', caught.exception.message)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(problem_skill.session_path(self.data).exists())


class EngineRoundTripTests(ProblemCase):
    def check_round_trip(self):
        before = self.snapshot()
        culprit = 'delta'
        steps = len(self.search_path(culprit))
        for stop in range(steps + 1):
            with self.subTest(agent=self.agent, stop=stop):
                session = self.search([culprit], stop_after=stop)
                self.assertEqual(self.open_changes(), 1)
                outcome = self.finish(session)
                self.assertEqual(outcome['status'], 'restored')
                self.assertIsNone(outcome['session'])
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.open_changes(), 0)
                self.assertFalse(problem_skill.session_path(self.data).exists())

    def search_path(self, culprit):
        before = self.snapshot()
        session = self.search([culprit])
        self.assertEqual((session['result'], session['culprit']), ('found', culprit))
        self.assertEqual(session['off'], [culprit])
        self.assertEqual(self.loaded(), set(self.names) - {culprit})
        answers = problem_skill._read_session(self.data)['answers']
        self.finish(session)
        self.assertEqual(self.snapshot(), before)
        return answers

    @needs_project_writes
    def test_claude_code_restores_bytes_at_every_stopping_point(self):
        self.agent = 'claude-code'
        self.check_round_trip()

    @needs_project_writes
    def test_gemini_cli_restores_bytes_at_every_stopping_point(self):
        self.agent = 'gemini'
        self.check_round_trip()

    @needs_project_writes
    def test_opencode_restores_bytes_at_every_stopping_point(self):
        self.agent = 'opencode'
        self.check_round_trip()

    @needs_project_writes
    def test_existing_settings_with_other_keys_come_back_byte_for_byte(self):
        for agent, relative in (('claude-code', '.claude/settings.local.json'),
                                ('gemini', '.gemini/settings.json'),
                                ('opencode', 'opencode.json')):
            with self.subTest(agent=agent):
                self.agent = agent
                target = self.project / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps({'theme': 'dark', 'keep': [1, 2]}, indent=2) + '\n')
                os.chmod(target, 0o640)
                before = self.snapshot()
                session = self.search(['echo'], stop_after=2)
                self.assertNotEqual(self.snapshot(), before)
                self.finish(session)
                self.assertEqual(self.snapshot(), before)
                target.unlink()

    @needs_project_writes
    def test_skills_that_were_already_off_are_never_turned_on(self):
        target = self.project / '.claude/settings.local.json'
        target.write_text(json.dumps({'skillOverrides': {'bravo': 'off'}}, indent=2) + '\n')
        before = self.snapshot()
        session = self.start()
        self.assertEqual(session['total'], len(self.names) - 1)
        self.assertNotIn('bravo', session['off'])
        while session['phase'] != 'done':
            self.assertNotIn('bravo', self.loaded())
            session = self.honest(session, ['foxtrot'])
        self.assertEqual(session['culprit'], 'foxtrot')
        self.assertNotIn('bravo', self.loaded())
        self.finish(session)
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_keeping_the_found_skill_off_leaves_one_ordinary_change(self):
        before = self.snapshot()
        session = self.search(['charlie'])
        outcome = self.finish(session, keep_off=True)
        self.assertEqual(outcome['status'], 'kept')
        self.assertEqual(outcome['left_off'], ['charlie'])
        self.assertFalse(problem_skill.session_path(self.data).exists())
        self.assertEqual(self.loaded(), set(self.names) - {'charlie'})
        change = project_plans.last_change(self.data, self.real())
        self.assertTrue(change['can_undo'])
        self.assertEqual(change['id'], outcome['change_id'])
        project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': change['id']})
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_keep_off_is_only_valid_on_found(self):
        session = self.start()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.finish(session, keep_off=True)
        self.assertEqual(raised.exception.code, 'cannot_keep')
        self.assertEqual(self.open_changes(), 1)
        self.assertTrue(problem_skill.session_path(self.data).exists())

    @needs_project_writes
    def test_not_skills_and_unclear_end_with_the_change_still_open_until_finish(self):
        session = self.start()
        session = self.answer(session, 'still')
        self.assertEqual(session['result'], 'not-skills')
        self.assertEqual(self.open_changes(), 1)
        self.assertEqual(self.finish(session)['status'], 'restored')
        session = self.start()
        for answer in ('gone', 'still', 'still', 'still', 'still'):
            if session['phase'] == 'done':
                break
            session = self.answer(session, answer)
        self.assertEqual(session['result'], 'unclear')
        self.finish(session)
        self.assertEqual(self.open_changes(), 0)

    @needs_project_writes
    def test_two_skills_that_only_fail_together_end_clearly(self):
        before = self.snapshot()
        session = self.start()
        while session['phase'] != 'done':
            gone = {'bravo', 'echo'} <= set(session['off'])
            session = self.answer(session, 'gone' if gone else 'still')
        self.assertIn(session['result'], ('found', 'unclear'))
        self.finish(session)
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_go_back_one_step_returns_to_the_earlier_settings(self):
        session = self.start()
        start_bytes = self.snapshot()
        second = self.answer(session, 'gone')
        self.assertEqual(self.loaded(), set(self.names) - set(second['off']))
        third = self.answer(second, 'still')
        back = self.act(action='back', session_id=third['id'], rev=third['rev'])['session']
        self.assertEqual((back['step'], back['off']), (second['step'], second['off']))
        self.assertEqual(self.loaded(), set(self.names) - set(second['off']))
        self.assertEqual(self.open_changes(), 1)
        first = self.act(action='back', session_id=back['id'], rev=back['rev'])['session']
        self.assertEqual(first['step'], 0)
        self.assertEqual(self.snapshot(), start_bytes)
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act(action='back', session_id=first['id'], rev=first['rev'])
        self.assertEqual(raised.exception.code, 'first_step')
        self.finish(first)

    @needs_project_writes
    def test_back_from_a_result_reopens_the_last_question(self):
        session = self.search(['alpha'])
        self.assertEqual(session['phase'], 'done')
        back = self.act(action='back', session_id=session['id'], rev=session['rev'])['session']
        self.assertIsNone(back['result'])
        self.assertEqual(self.loaded(), set(self.names) - set(back['off']))
        self.finish(back)

    @needs_project_writes
    def test_not_sure_writes_nothing_but_is_counted(self):
        session = self.start()
        before = self.snapshot()
        session = self.answer(session, 'unsure')
        self.assertEqual(self.snapshot(), before)
        session = self.answer(session, 'unsure')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(session['step'], 2)
        self.assertIn('one exact request', session['hint'])
        self.assertEqual(self.open_changes(), 1)
        self.finish(session)

    @needs_project_writes
    def test_a_double_answer_is_refused_and_changes_nothing(self):
        session = self.start()
        moved = self.answer(session, 'gone')
        before = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act(action='answer', session_id=session['id'], rev=session['rev'],
                     answer='gone')
        self.assertEqual((raised.exception.code, raised.exception.status), ('step_mismatch', 409))
        self.assertEqual(raised.exception.extra['session']['step'], moved['step'])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(problem_skill.get_state(self.data)['session']['step'], 1)
        self.finish(moved)

    @needs_project_writes
    def test_a_wrong_session_id_is_refused(self):
        self.start()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act(action='answer', session_id='0' * 32, rev='0' * 16, answer='gone')
        self.assertEqual((raised.exception.code, raised.exception.status), ('session_mismatch', 409))
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act(action='finish', session_id='1' * 32, rev='0' * 16)
        self.assertEqual(raised.exception.code, 'session_mismatch')

    def test_no_session_is_a_clean_conflict(self):
        for body in ({'action': 'answer', 'session_id': '0' * 32, 'rev': '0' * 16, 'answer': 'gone'},
                     {'action': 'back', 'session_id': '0' * 32, 'rev': '0' * 16},
                     {'action': 'resume', 'session_id': '0' * 32, 'rev': '0' * 16},
                     {'action': 'finish', 'session_id': '0' * 32, 'rev': '0' * 16}):
            with self.subTest(action=body['action']):
                with self.assertRaises(problem_skill.ProblemSkillError) as raised:
                    problem_skill.act(self.data, body)
                self.assertEqual((raised.exception.code, raised.exception.status), ('no_session', 409))

    @needs_project_writes
    def test_only_one_search_at_a_time(self):
        session = self.start()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.start()
        self.assertEqual(raised.exception.code, 'session_open')
        self.finish(session)

    @needs_project_writes
    def test_the_session_file_is_private_small_and_has_no_skill_text(self):
        session = self.start()
        path = problem_skill.session_path(self.data)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        text = path.read_text()
        self.assertNotIn('Does alpha', text)
        self.assertNotIn(str(self.home), text)
        self.assertLess(len(text), 4096)
        self.finish(session)

    @needs_project_writes
    def test_reload_in_the_middle_returns_to_the_same_step(self):
        session = self.start()
        session = self.answer(session, 'gone')
        state = problem_skill.get_state(self.data)['session']
        self.assertEqual({key: state[key] for key in ('id', 'step', 'off', 'phase')},
                         {key: session[key] for key in ('id', 'step', 'off', 'phase')})
        self.assertFalse(state['interrupted'])
        self.finish(state)


class EngineEdgeTests(ProblemCase):
    def test_no_skills_on_is_a_clean_refusal(self):
        for base in SKILL_DIRS:
            for name in self.names:
                (self.project / base / name / 'SKILL.md').unlink()
        before = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.start()
        self.assertEqual(raised.exception.code, 'no_skills')
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(problem_skill.session_path(self.data).exists())

    @needs_project_writes
    def test_one_skill_is_one_question(self):
        for base in SKILL_DIRS:
            for name in self.names[1:]:
                (self.project / base / name / 'SKILL.md').unlink()
        before = self.snapshot()
        session = self.start()
        self.assertEqual((session['total'], session['questions_left_at_most']), (1, 1))
        done = self.answer(session, 'gone')
        self.assertEqual((done['result'], done['culprit']), ('found', 'alpha'))
        self.finish(done)
        self.assertEqual(self.snapshot(), before)

    def test_agents_sneck_cannot_write_for_are_refused_in_plain_words(self):
        before = self.snapshot()
        cases = {'codex': 'Sneck can’t do this for Codex yet.',
                 'commandcode': 'Sneck can’t do this for Command Code yet.'}
        for agent, message in cases.items():
            with self.subTest(agent=agent):
                with self.assertRaises(problem_skill.ProblemSkillError) as raised:
                    self.start(agent)
                self.assertEqual(raised.exception.code, 'agent_unsupported')
                self.assertEqual(raised.exception.message, message)
        for agent in ('cursor', 'antigravity'):
            with self.subTest(agent=agent):
                with self.assertRaises(problem_skill.ProblemSkillError):
                    self.start(agent)
        with self.assertRaises(Exception):
            self.start('nope')
        self.assertEqual(self.snapshot(), before)

    def test_an_untracked_agent_or_project_is_refused(self):
        self.write_tracking(tracked=['codex'])
        with self.assertRaises(Exception) as raised:
            self.start()
        self.assertIn('not tracked', str(raised.exception))
        with self.assertRaises(project_sets.ProjectSetError) as raised:
            problem_skill.act(self.data, {'action': 'start', 'project': '~/other', 'agent': 'claude-code'})
        self.assertEqual(raised.exception.code, 'project_not_listed')

    @needs_project_writes
    def test_a_blocked_step_fails_with_the_engines_reason_and_changes_nothing(self):
        target = self.project / '.claude/settings.local.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('{not json')
        before = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.start()
        self.assertEqual(raised.exception.code, 'step_blocked')
        self.assertIn('Sneck left it alone', raised.exception.message)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(problem_skill.session_path(self.data).exists())
        self.assertNotIn(str(self.home), raised.exception.message)

    @needs_project_writes
    def test_a_blocked_later_step_leaves_the_earlier_one_in_place(self):
        session = self.start()
        before = self.snapshot()
        row = {'status': 'blocked', 'reason': 'Settings are locked.', 'name': 'Claude Code'}
        with mock.patch.object(project_plans, 'preview_project_skills',
                               return_value={'missing': [], 'changes': False, 'agents': [row],
                                             'plan_id': 'x'}):
            with self.assertRaises(problem_skill.ProblemSkillError) as raised:
                self.answer(session, 'gone')
        self.assertEqual((raised.exception.code, raised.exception.message), ('step_blocked', 'Settings are locked.'))
        self.assertEqual(self.snapshot(), before)
        state = problem_skill.get_state(self.data)['session']
        self.assertEqual((state['step'], state['pending'], state['interrupted']), (0, False, False))
        self.finish(state)

    def test_a_read_only_project_is_refused(self):
        os.chmod(self.project, 0o500)
        self.addCleanup(os.chmod, self.project, 0o700)
        if os.access(self.project, os.W_OK):
            self.skipTest('this account ignores folder permissions')
        with self.assertRaises(problem_skill.ProblemSkillError):
            self.start()

    @needs_project_writes
    def test_a_skill_deleted_mid_search_stops_that_step_cleanly(self):
        before = self.snapshot()
        session = self.start()
        for base in SKILL_DIRS:
            for name in self.names[3:]:
                (self.project / base / name / 'SKILL.md').unlink()
        mid = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.answer(session, 'gone')
        self.assertEqual(raised.exception.code, 'skill_missing')
        self.assertEqual(self.snapshot(), mid)
        state = problem_skill.get_state(self.data)['session']
        self.assertEqual((state['step'], state['pending']), (0, False))
        outcome = self.finish(state)
        self.assertEqual(outcome['status'], 'restored')
        for base in SKILL_DIRS:
            self.assertFalse(any((self.project / base / name / 'SKILL.md').exists() for name in self.names[3:]))
        settings = self.project / '.claude/settings.local.json'
        self.assertFalse(settings.exists(), before)

    def edit_like_claude_code(self, key='allow'):
        """Add a permission entry the way Claude Code does when someone clicks "always allow"."""
        target = self.project / '.claude/settings.local.json'
        document = json.loads(target.read_text())
        document.setdefault('permissions', {}).setdefault(key, []).append('Bash(ls:*)')
        target.write_text(json.dumps(document, indent=2) + '\n')
        return json.loads(target.read_text())

    def permissions_kept(self):
        document = json.loads((self.project / '.claude/settings.local.json').read_text())
        return document.get('permissions', {}).get('allow')

    @needs_project_writes
    def test_a_foreign_edit_stops_writing_and_finish_turns_the_skills_back_on(self):
        session = self.start()
        session = self.answer(session, 'gone')
        self.edit_like_claude_code()
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['interrupted'])
        self.assertEqual(state['interrupted_code'], 'file_changed')
        self.assertTrue(state['can_carry_on'])
        self.assertIn('changed', state['interrupted_reason'])
        self.assertEqual(state['off'], session['off'])
        edited = self.snapshot()
        for body in ({'action': 'answer', 'session_id': state['id'], 'rev': state['rev'], 'answer': 'gone'},
                     {'action': 'back', 'session_id': state['id'], 'rev': state['rev']}):
            with self.subTest(action=body['action']):
                with self.assertRaises(problem_skill.ProblemSkillError) as raised:
                    problem_skill.act(self.data, body)
                self.assertEqual((raised.exception.code, raised.exception.status), ('interrupted', 409))
                self.assertEqual(self.snapshot(), edited)
        outcome = self.finish(state)
        self.assertEqual(outcome['status'], 'recovered')
        self.assertEqual(outcome['message'], skill_recovery.RECOVERED)
        self.assertEqual(self.loaded(), set(self.names))
        self.assertEqual(self.permissions_kept(), ['Bash(ls:*)'])
        self.assertFalse(problem_skill.session_path(self.data).exists())

    @needs_project_writes
    def test_an_interrupted_search_can_carry_on_and_keeps_the_other_edit(self):
        session = self.start()
        session = self.answer(session, 'gone')
        off = session['off']
        self.edit_like_claude_code()
        state = problem_skill.get_state(self.data)['session']
        carried = self.act(action='resume', session_id=state['id'], rev=state['rev'])['session']
        self.assertFalse(carried['interrupted'])
        self.assertEqual(carried['off'], off)
        self.assertEqual(self.loaded(), set(self.names) - set(off))
        self.assertEqual(self.permissions_kept(), ['Bash(ls:*)'])
        carried = self.honest(carried, ['delta'])
        self.assertEqual(self.loaded(), set(self.names) - set(carried['off']))
        outcome = self.finish(carried)
        self.assertEqual(outcome['status'], 'restored')
        self.assertEqual(self.loaded(), set(self.names))
        self.assertEqual(self.permissions_kept(), ['Bash(ls:*)'])

    @needs_project_writes
    def test_a_found_skill_kept_off_after_a_foreign_edit_stays_the_only_one_off_and_undoable(self):
        session = self.search(['charlie'])
        self.edit_like_claude_code()
        outcome = self.finish(session, keep_off=True)
        self.assertEqual((outcome['status'], outcome['left_off']), ('kept', ['charlie']))
        self.assertEqual(self.loaded(), set(self.names) - {'charlie'})
        self.assertEqual(self.permissions_kept(), ['Bash(ls:*)'])
        body = {'project': self.display, 'keep': list(self.names), 'agents': ['claude-code']}
        preview = project_plans.preview_project_skills(self.data, body)
        project_plans.apply_project_skills(self.data, {**body, 'plan_id': preview['plan_id']})
        self.assertEqual(self.loaded(), set(self.names))
        self.assertEqual(self.permissions_kept(), ['Bash(ls:*)'])



    @needs_project_writes
    def test_a_newer_change_in_project_skills_is_kept_and_the_skills_come_back(self):
        session = self.start()
        preview = project_plans.preview_project_skills(self.data, {
            'project': self.display, 'keep': ['alpha', 'bravo'], 'agents': ['claude-code']})
        project_plans.apply_project_skills(self.data, {
            'project': self.display, 'keep': ['alpha', 'bravo'], 'agents': ['claude-code'],
            'plan_id': preview['plan_id']})
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['interrupted'])
        edited = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError):
            self.answer(session, 'gone')
        self.assertEqual(self.snapshot(), edited)
        self.assertEqual(self.finish(state)['status'], 'recovered')
        self.assertEqual(self.loaded(), set(self.names))

    @needs_project_writes
    def test_removing_the_project_from_tracking_blocks_writes_until_it_is_back(self):
        before = self.snapshot()
        session = self.start()
        started = self.snapshot()
        self.write_tracking(folders=[])
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['interrupted'])
        self.assertIn('project list', state['interrupted_reason'])
        self.assertNotIn(str(self.home), json.dumps(state))
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.answer(session, 'gone')
        self.assertEqual(raised.exception.code, 'interrupted')
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.finish(state)
        self.assertEqual(raised.exception.code, 'project_unavailable')
        self.assertIn('project list', raised.exception.message)
        self.assertTrue(problem_skill.session_path(self.data).exists())
        self.assertEqual(self.snapshot(), started)
        self.write_tracking()
        self.assertFalse(problem_skill.get_state(self.data)['session']['interrupted'])
        self.assertEqual(self.finish(state)['status'], 'restored')
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_a_search_whose_project_never_returns_can_be_discarded(self):
        session = self.start()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act(action='discard', session_id=session['id'])
        self.assertEqual(raised.exception.code, 'session_ok')
        self.write_tracking(folders=[])
        self.assertEqual(self.act(action='discard', session_id=session['id'])['status'], 'discarded')
        self.assertFalse(problem_skill.session_path(self.data).exists())

    @needs_project_writes
    def test_a_deleted_project_folder_is_reported_not_crashed(self):
        session = self.start()
        for path in sorted(self.project.rglob('*'), reverse=True):
            path.unlink() if path.is_file() or path.is_symlink() else path.rmdir()
        self.project.rmdir()
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['interrupted'])
        self.assertEqual(state['interrupted_code'], 'project_moved')
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.finish(state)
        self.assertEqual(raised.exception.code, 'project_unavailable')
        self.assertIsNotNone(raised.exception.extra['may_be_off'])
        self.assertTrue(problem_skill.session_path(self.data).exists())
        done = self.act(action='discard', session_id=state['id'])
        self.assertEqual(done['status'], 'discarded')
        self.assertEqual(done['may_be_off']['count'], len(state['off']))
        self.assertIsNone(problem_skill.get_state(self.data)['session'])
        self.assertIsNone(session['result'])

class DamagedFileTests(ProblemCase):
    def damage(self, content):
        path = problem_skill.session_path(self.data)
        if path.is_dir() and not path.is_symlink():
            path.rmdir()
        elif path.is_symlink() or path.exists():
            path.unlink()
        if callable(content):
            content(path)
        else:
            path.write_bytes(content)

    def assert_clear_error(self):
        state = problem_skill.get_state(self.data)
        self.assertIsNone(state['session'])
        self.assertIn('Discard', state['damaged'])
        for body in ({'action': 'start', 'project': self.display, 'agent': 'claude-code'},
                     {'action': 'answer', 'session_id': '0' * 32, 'rev': '0' * 16, 'answer': 'gone'},
                     {'action': 'finish', 'session_id': '0' * 32, 'rev': '0' * 16}):
            with self.assertRaises(problem_skill.ProblemSkillError) as raised:
                problem_skill.act(self.data, body)
            self.assertEqual((raised.exception.code, raised.exception.status), ('session_damaged', 409))

    def test_every_kind_of_damage_gives_a_clear_error_and_can_be_discarded(self):
        good = {'version': 1, 'id': 'a' * 32, 'project': '~/x', 'agent': 'claude-code',
                'names': ['a', 'b'], 'answers': [], 'change_id': None, 'pending': False,
                'started_at': '2026-01-01T00:00:00Z'}
        broken = {
            'not json': b'{nope',
            'binary': b'\xff\xfe\x00',
            'empty': b'',
            'a list': b'[]',
            'deep': b'[' * 50000,
            'extra key': json.dumps({**good, 'extra': 1}).encode(),
            'missing key': json.dumps({k: v for k, v in good.items() if k != 'names'}).encode(),
            'bad version': json.dumps({**good, 'version': 2}).encode(),
            'bad id': json.dumps({**good, 'id': 'xyz'}).encode(),
            'bad agent': json.dumps({**good, 'agent': 'codex'}).encode(),
            'bad names': json.dumps({**good, 'names': ['A']}).encode(),
            'repeated names': json.dumps({**good, 'names': ['a', 'a']}).encode(),
            'bad answers': json.dumps({**good, 'answers': ['maybe']}).encode(),
            'answer after result': json.dumps({**good, 'names': ['a'], 'answers': ['gone', 'gone']}).encode(),
            'bad next id': json.dumps({**good, 'next_id': 'q'}).encode(),
            'bad rev': json.dumps({**good, 'rev': 'zz'}).encode(),
            'bad uncontrolled': json.dumps({**good, 'uncontrolled': {'count': -1, 'names': []}}).encode(),
            'bad change id': json.dumps({**good, 'change_id': 'q'}).encode(),
            'oversized': b'{"names": "' + b'a' * (problem_skill.MAX_FILE_BYTES + 10) + b'"}',
            'a folder': lambda path: path.mkdir(),
            'a link': lambda path: path.symlink_to(self.root / 'elsewhere.json'),
        }
        for label, content in broken.items():
            with self.subTest(label):
                self.damage(content)
                self.assert_clear_error()
                self.assertEqual(self.act(action='discard')['status'], 'discarded')
                self.assertFalse(os.path.lexists(problem_skill.session_path(self.data)))
                self.assertEqual(problem_skill.get_state(self.data), {'session': None})

    def test_discarding_a_damaged_search_changes_no_settings(self):
        before = self.snapshot()
        self.damage(b'garbage')
        self.act(action='discard')
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_a_good_valid_file_is_accepted(self):
        session = self.start()
        self.assertEqual(problem_skill.get_state(self.data)['session']['id'], session['id'])
        self.finish(session)


@needs_project_writes
class CrashTests(ProblemCase):
    """A process death between each save, undo and apply."""

    def crash_at(self, target, when, nth=1):
        calls = {'count': 0}
        real = getattr(target[0], target[1])

        def wrapper(*args, **kwargs):
            calls['count'] += 1
            hit = calls['count'] == nth
            if hit and when == 'before':
                raise Crash()
            result = real(*args, **kwargs)
            if hit and when == 'after':
                raise Crash()
            return result
        return mock.patch.object(target[0], target[1], wrapper)

    POINTS = (
        ('save pending (before)', (problem_skill, '_save'), 'before', 1),
        ('save pending (after)', (problem_skill, '_save'), 'after', 1),
        ('undo (before)', (project_plans, 'undo_project_skills'), 'before', 1),
        ('undo (after)', (project_plans, 'undo_project_skills'), 'after', 1),
        ('apply (before)', (project_plans, 'apply_project_skills'), 'before', 1),
        ('apply (after)', (project_plans, 'apply_project_skills'), 'after', 1),
        ('save done (before)', (problem_skill, '_save'), 'before', 2),
        ('save done (after)', (problem_skill, '_save'), 'after', 2),
    )

    def test_a_crash_while_moving_to_the_next_step_can_be_resumed(self):
        for label, target, when, nth in self.POINTS:
            with self.subTest(label):
                before = self.snapshot()
                session = self.start()
                first = self.snapshot()
                with self.crash_at(target, when, nth), self.assertRaises(Crash):
                    self.answer(session, 'gone')
                state = problem_skill.get_state(self.data)['session']
                self.assertIsNotNone(state)
                self.assertFalse(state['interrupted'], state)
                if state['pending']:
                    resumed = self.act(action='resume', session_id=state['id'],
                                       rev=state['rev'])['session']
                else:
                    resumed = state
                self.assertFalse(resumed['pending'])
                self.assertFalse(resumed['interrupted'])
                self.assertEqual(self.open_changes(), 1)
                expected = set(self.names) - set(resumed['off'])
                self.assertEqual(self.loaded(), expected)
                if resumed['step'] == 0:
                    self.assertEqual(self.snapshot(), first)
                self.assertEqual(self.finish(resumed)['status'], 'restored')
                self.assertEqual(self.snapshot(), before)

    def test_a_crash_while_moving_can_be_finished_without_resuming(self):
        for label, target, when, nth in self.POINTS:
            with self.subTest(label):
                before = self.snapshot()
                session = self.start()
                with self.crash_at(target, when, nth), self.assertRaises(Crash):
                    self.answer(session, 'gone')
                state = problem_skill.get_state(self.data)['session']
                self.assertEqual(self.finish(state)['status'], 'restored')
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.open_changes(), 0)

    def test_a_crash_while_starting_can_be_resumed_or_finished(self):
        points = (('apply (before)', (project_plans, 'apply_project_skills'), 'before'),
                  ('apply (after)', (project_plans, 'apply_project_skills'), 'after'),
                  ('save done (before)', (problem_skill, '_save'), 'before', 2))
        for label, target, when, *rest in points:
            for how in ('resume', 'finish'):
                with self.subTest(label=label, how=how):
                    before = self.snapshot()
                    with self.crash_at(target, when, rest[0] if rest else 1), self.assertRaises(Crash):
                        self.start()
                    state = problem_skill.get_state(self.data)['session']
                    self.assertTrue(state['pending'])
                    if how == 'resume':
                        state = self.act(action='resume', session_id=state['id'], rev=state['rev'])['session']
                        self.assertFalse(state['pending'])
                        self.assertEqual(self.open_changes(), 1)
                        self.assertEqual(self.loaded(), set())
                    self.assertEqual(self.finish(state)['status'], 'restored')
                    self.assertEqual(self.snapshot(), before)
                    self.assertFalse(problem_skill.session_path(self.data).exists())

    def test_resuming_after_someone_else_changed_things_keeps_their_edit(self):
        session = self.start()
        with self.crash_at((project_plans, 'undo_project_skills'), 'before'), self.assertRaises(Crash):
            self.answer(session, 'gone')
        target = self.project / '.claude/settings.local.json'
        document = json.loads(target.read_text())
        document['theme'] = 'mine'
        target.write_text(json.dumps(document) + '\n')
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['interrupted'])
        self.assertTrue(state['pending'])
        resumed = self.act(action='resume', session_id=state['id'], rev=state['rev'])['session']
        self.assertFalse(resumed['interrupted'])
        self.assertFalse(resumed['pending'])
        self.assertEqual(self.loaded(), set(self.names) - set(resumed['off']))
        self.assertEqual(json.loads(target.read_text())['theme'], 'mine')
        self.assertEqual(self.finish(resumed)['status'], 'restored')
        self.assertEqual(self.loaded(), set(self.names))
        self.assertEqual(json.loads(target.read_text())['theme'], 'mine')

    def test_a_failed_apply_after_the_undo_can_be_tried_again(self):
        before = self.snapshot()
        session = self.start()
        failing = project_sets.ProjectSetError('apply_failed', 'The change failed.', status=409)
        with mock.patch.object(project_plans, 'apply_project_skills', side_effect=failing):
            with self.assertRaises(project_sets.ProjectSetError):
                self.answer(session, 'gone')
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['pending'])
        self.assertFalse(state['interrupted'])
        self.assertEqual(self.open_changes(), 0)
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.answer(state, 'gone')
        self.assertEqual(raised.exception.code, 'pending')
        resumed = self.act(action='resume', session_id=state['id'], rev=state['rev'])['session']
        self.assertFalse(resumed['pending'])
        self.assertEqual(self.open_changes(), 1)
        self.assertEqual(self.finish(resumed)['status'], 'restored')
        self.assertEqual(self.snapshot(), before)

    def test_resume_without_a_pending_step_changes_nothing(self):
        session = self.start()
        before = self.snapshot()
        again = self.act(action='resume', session_id=session['id'], rev=session['rev'])['session']
        self.assertEqual(again['id'], session['id'])
        self.assertEqual(self.snapshot(), before)
        self.finish(again)

    def test_two_threads_cannot_both_answer_the_same_step(self):
        session = self.start()
        results = []

        def worker():
            try:
                self.answer(session, 'gone')
                results.append('ok')
            except problem_skill.ProblemSkillError as exc:
                results.append(exc.code)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(sorted(results), ['ok', 'step_mismatch', 'step_mismatch', 'step_mismatch'])
        self.assertEqual(self.open_changes(), 1)
        state = problem_skill.get_state(self.data)['session']
        self.assertEqual(state['step'], 1)
        self.finish(state)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

class ProblemSkillWebTests(ProblemCase):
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

    def post(self, **body):
        return self.request('POST', '/api/problem-skill', body)

    def test_get_with_no_search_is_null(self):
        status, payload, _text, headers = self.request('GET', '/api/problem-skill')
        self.assertEqual((status, payload), (200, {'session': None}))
        self.assertEqual(headers.get('Cache-Control'), 'no-store')

    @needs_project_writes
    def test_a_whole_search_over_http_with_no_home_paths(self):
        before = self.snapshot()
        status, payload, text, _ = self.post(action='start', project=self.display, agent='claude-code')
        self.assertEqual(status, 200)
        session = payload['session']
        self.assertEqual(set(session), {
            'id', 'rev', 'project', 'agent', 'step', 'phase', 'result', 'off', 'off_count',
            'suspects', 'total', 'questions_left_at_most', 'culprit', 'started_at', 'pending',
            'busy', 'interrupted', 'interrupted_reason', 'interrupted_code', 'can_carry_on',
            'added', 'uncontrolled', 'hint'})
        self.assertEqual(session['agent'], {'id': 'claude-code', 'name': 'Claude Code'})
        self.assertEqual(session['project'], self.display)
        self.assertNotIn(str(self.home), text)
        while session['phase'] != 'done':
            answer = 'gone' if 'delta' in session['off'] or 'delta' not in self.loaded() else 'still'
            status, payload, text, _ = self.post(action='answer', session_id=session['id'],
                                                 rev=session['rev'], answer=answer)
            self.assertEqual(status, 200)
            self.assertNotIn(str(self.home), text)
            session = payload['session']
        self.assertEqual(session['culprit'], 'delta')
        status, got, _text, _ = self.request('GET', '/api/problem-skill')
        self.assertEqual(got['session']['id'], session['id'])
        status, payload, _text, _ = self.post(action='finish', session_id=session['id'],
                                              rev=session['rev'], keep_off=False)
        self.assertEqual((status, payload['status']), (200, 'restored'))
        self.assertEqual(self.snapshot(), before)

    @needs_project_writes
    def test_a_step_that_does_not_match_is_409_and_changes_nothing(self):
        session = self.post(action='start', project=self.display, agent='claude-code')[1]['session']
        status, payload, _text, _ = self.post(action='answer', session_id=session['id'], rev='f' * 16, answer='gone')
        self.assertEqual((status, payload['code']), (409, 'step_mismatch'))
        self.assertEqual(payload['session']['step'], 0)
        status, payload, _text, _ = self.post(action='back', session_id=session['id'], rev=session['rev'])
        self.assertEqual((status, payload['code']), (409, 'first_step'))

    def test_bad_bodies_are_400(self):
        good = {'session_id': 'a' * 32, 'rev': 'a' * 16}
        cases = [
            {}, {'action': 'dance'}, {'action': 7}, {'action': 'start'},
            {'action': 'start', 'project': self.display},
            {'action': 'start', 'project': 7, 'agent': 'claude-code'},
            {'action': 'start', 'project': self.display, 'agent': 7},
            {'action': 'start', 'project': self.display, 'agent': 'claude-code', 'extra': 1},
            {'action': 'answer', **good, 'answer': 'maybe'},
            {'action': 'answer', **good},
            {'action': 'answer', 'session_id': 'short', 'rev': '0' * 16, 'answer': 'gone'},
            {'action': 'answer', 'session_id': 7, 'rev': '0' * 16, 'answer': 'gone'},
            {'action': 'answer', 'session_id': 'a' * 32, 'step': '0', 'answer': 'gone'},
            {'action': 'answer', 'session_id': 'a' * 32, 'step': True, 'answer': 'gone'},
            {'action': 'answer', 'session_id': 'a' * 32, 'step': -1, 'answer': 'gone'},
            {'action': 'back', 'session_id': 'a' * 32},
            {'action': 'resume', **good, 'answer': 'gone'},
            {'action': 'finish', 'session_id': 'a' * 32, 'keep_off': 'yes'},
            {'action': 'finish'},
            {'action': 'finish', 'session_id': 'a' * 32, 'step': 0},
        ]
        for body in cases:
            with self.subTest(body=body):
                status, payload, _text, _ = self.request('POST', '/api/problem-skill', body)
                self.assertEqual(status, 400)
                self.assertEqual(payload['code'], 'bad_request')
        status, payload, _text, _ = self.request('POST', '/api/problem-skill', raw=b'[1]',
                                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(status, 400)
        status, payload, _text, _ = self.request('POST', '/api/problem-skill', raw=b'{nope',
                                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(status, 400)
        self.assertFalse(problem_skill.session_path(self.data).exists())

    def test_the_body_limit_and_content_type_follow_the_other_routes(self):
        status, _payload, _text, _ = self.request(
            'POST', '/api/problem-skill', raw=b'{"action": "start"}',
            headers={'Content-Type': 'application/x-www-form-urlencoded'})
        self.assertEqual(status, 415)

    def test_cross_origin_requests_are_refused_and_write_nothing(self):
        before = self.snapshot()
        for headers in ({'Origin': 'http://attacker.example'}, {'Sec-Fetch-Site': 'cross-site'},
                        {'Host': f'attacker.example:{self.port}'}):
            with self.subTest(headers=headers):
                status, payload, _text, _ = self.request('GET', '/api/problem-skill', headers=headers)
                self.assertEqual((status, payload['code']), (403, 'forbidden'))
                status, payload, _text, _ = self.request(
                    'POST', '/api/problem-skill',
                    {'action': 'start', 'project': self.display, 'agent': 'claude-code'}, headers=headers)
                self.assertEqual(status, 403)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(problem_skill.session_path(self.data).exists())

    def test_a_damaged_file_is_reported_by_get_and_discarded_by_post(self):
        problem_skill.session_path(self.data).write_text('{broken')
        status, payload, _text, _ = self.request('GET', '/api/problem-skill')
        self.assertEqual(status, 200)
        self.assertIsNone(payload['session'])
        self.assertIn('Discard', payload['damaged'])
        status, payload, _text, _ = self.post(action='start', project=self.display, agent='claude-code')
        self.assertEqual((status, payload['code']), (409, 'session_damaged'))
        status, payload, _text, _ = self.post(action='discard')
        self.assertEqual((status, payload['status']), (200, 'discarded'))

    def test_unsupported_agent_is_a_clean_400(self):
        status, payload, _text, _ = self.post(action='start', project=self.display, agent='codex')
        self.assertEqual((status, payload['code']), (400, 'agent_unsupported'))
        self.assertIn('Codex', payload['error'])


if __name__ == '__main__':
    unittest.main()
