"""Recovery when the settings file changed, and the other findings of the review.

Covers ``skill_recovery`` through the problem-skill search and the pause. Every
fixture is a synthetic skill in a temporary project and a temporary home.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
from platform_needs import needs_project_writes
import contextlib
import errno
import itertools
import json
import threading
import unittest
from unittest import mock

from sneck import native_profiles, pause_all, problem_skill, project_plans, project_sets, skill_recovery
from sneck.atomic_io import mutation_lock
from sneck.store import Store
from sneck.webapp import WebAppServer
from tests import test_problem_skill
from tests.test_pause_all import PauseCase
from tests.test_problem_skill import Crash, ProblemCase

ALLOW = ['Bash(ls:*)']


class RecoveryCase(ProblemCase):
    def edit_like_claude_code(self):
        target = self.project / '.claude/settings.local.json'
        document = json.loads(target.read_text())
        document.setdefault('permissions', {}).setdefault('allow', []).append(ALLOW[0])
        target.write_text(json.dumps(document, indent=2) + '\n')

    def allow(self):
        document = json.loads((self.project / '.claude/settings.local.json').read_text())
        return document.get('permissions', {}).get('allow')

    crash_at = test_problem_skill.CrashTests.crash_at

    def act_with(self, session, action, **extra):
        return self.act(action=action, session_id=session['id'], rev=session['rev'], **extra)

    def choose(self, keep):
        body = {'project': self.display, 'keep': keep, 'agents': ['claude-code']}
        plan = project_plans.preview_project_skills(self.data, body)
        return project_plans.apply_project_skills(self.data, {**body, 'plan_id': plan['plan_id']})


@needs_project_writes
class FinishAfterAnotherEditTests(RecoveryCase):
    def test_finish_turns_the_skills_back_on_at_every_stopping_point(self):
        for stop in range(0, 5):
            with self.subTest(stop=stop):
                session = self.search(['delta'], stop_after=stop)
                self.edit_like_claude_code()
                outcome = self.finish(session)
                self.assertEqual(outcome['status'], 'recovered')
                self.assertEqual(outcome['message'], skill_recovery.RECOVERED)
                self.assertEqual(self.loaded(), set(self.names))
                self.assertEqual(self.allow(), ALLOW * 1)
                (self.project / '.claude/settings.local.json').unlink()

    def test_skills_that_were_off_at_the_start_stay_off(self):
        target = self.project / '.claude/settings.local.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({'skillOverrides': {'alpha': 'off'}}, indent=2) + '\n')
        session = self.start()
        self.assertNotIn('alpha', session['off'])
        session = self.answer(session, 'gone')
        self.edit_like_claude_code()
        self.finish(session)
        self.assertEqual(self.loaded(), set(self.names) - {'alpha'})
        self.assertEqual(self.allow(), ALLOW)
        document = json.loads(target.read_text())
        self.assertEqual(document['skillOverrides'], {'alpha': 'off'})

    def test_a_skill_that_stays_off_is_named_and_not_called_back_on(self):
        session = self.start()
        self.edit_like_claude_code()
        real = skill_recovery._verify

        def held(*args, **kwargs):
            return {**real(*args, **kwargs), 'status': 'partly', 'still_off': ['echo']}

        with mock.patch.object(skill_recovery, '_verify', held):
            outcome = self.finish(session)
        self.assertEqual(outcome['status'], 'recovered')
        self.assertIn('1 could not be turned on: echo', outcome['message'])
        self.assertEqual(outcome['left_off'], ['echo'])

    def test_the_result_is_verified_by_looking_at_the_file_again(self):
        session = self.start()
        self.edit_like_claude_code()
        outcome = self.finish(session)
        self.assertEqual(outcome['left_off'], [])
        self.assertEqual(self.loaded(), set(self.names))

    def test_a_change_to_another_agent_does_not_interrupt_the_search(self):
        session = self.start()
        body = {'project': self.display, 'keep': ['alpha'], 'agents': ['gemini']}
        plan = project_plans.preview_project_skills(self.data, body)
        project_plans.apply_project_skills(self.data, {**body, 'plan_id': plan['plan_id']})
        state = problem_skill.get_state(self.data)['session']
        self.assertFalse(state['interrupted'])
        session = self.answer(state, 'gone')
        self.assertFalse(session['interrupted'])
        self.assertEqual(self.finish(session)['status'], 'restored')

    def test_a_search_over_an_open_choice_leaves_the_choice_undoable(self):
        original = self.snapshot()
        choice = self.choose(['alpha', 'bravo', 'charlie', 'delta'])
        chosen = self.snapshot()
        names = {'alpha', 'bravo', 'charlie', 'delta'}
        session = self.start()
        self.assertEqual(sorted(session['off']), sorted(names))
        session = self.honest(session, ['bravo'])
        self.assertEqual(self.finish(session)['status'], 'restored')
        self.assertEqual(self.snapshot(), chosen)
        self.assertEqual(self.loaded(), names)
        undone = project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': choice['change_id']})
        self.assertEqual(undone['status'], 'undone')
        self.assertEqual(self.snapshot(), original)

    def test_keeping_a_found_skill_off_over_an_open_choice_stays_undoable(self):
        original = self.snapshot()
        choice = self.choose(['alpha', 'bravo', 'charlie', 'delta'])
        session = self.start()
        while session['phase'] != 'done':
            session = self.honest(session, ['charlie'])
        self.assertEqual(session['culprit'], 'charlie')
        outcome = self.finish(session, keep_off=True)
        self.assertEqual(outcome['status'], 'kept')
        self.assertEqual(self.loaded(), {'alpha', 'bravo', 'delta'})
        last = project_plans.last_change(self.data, self.real())
        self.assertTrue(last['can_undo'])
        project_plans.undo_project_skills(self.data, {'project': self.display, 'change_id': last['id']})
        self.assertEqual(self.loaded(), {'alpha', 'bravo', 'charlie', 'delta'})
        project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': choice['change_id']})
        self.assertEqual(self.snapshot(), original)

@needs_project_writes
class CarryOnTests(RecoveryCase):
    def test_carry_on_applies_the_current_step_on_the_current_file(self):
        session = self.start()
        session = self.answer(session, 'gone')
        off = session['off']
        self.edit_like_claude_code()
        interrupted = problem_skill.get_state(self.data)['session']
        self.assertTrue(interrupted['can_carry_on'])
        carried = self.act_with(interrupted, 'resume')['session']
        self.assertEqual((carried['interrupted'], carried['off']), (False, off))
        self.assertEqual(self.loaded(), set(self.names) - set(off))
        self.assertEqual(self.allow(), ALLOW)

    def test_carry_on_after_an_undo_in_project_skills(self):
        session = self.start()
        last = project_plans.last_change(self.data, self.real())
        project_plans.undo_project_skills(self.data, {'project': self.display, 'change_id': last['id']})
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['interrupted'])
        self.assertEqual(state['interrupted_code'], 'undone')
        carried = self.act_with(state, 'resume')['session']
        self.assertEqual(self.loaded(), set(self.names) - set(carried['off']))
        self.assertEqual(self.finish(carried)['status'], 'restored')
        self.assertEqual(session['step'], 0)


@needs_project_writes
class AlreadyBackTests(RecoveryCase):
    def test_finish_says_back_as_it_was_when_the_settings_are_already_original(self):
        before = self.snapshot()
        session = self.start()
        last = project_plans.last_change(self.data, self.real())
        project_plans.undo_project_skills(self.data, {'project': self.display, 'change_id': last['id']})
        outcome = self.finish(session)
        self.assertEqual((outcome['status'], outcome['message']),
                         ('restored', 'Everything is back as it was.'))
        self.assertEqual(outcome['left_off'], [])
        self.assertEqual(self.snapshot(), before)

    def test_a_crash_between_the_undo_and_the_delete_still_ends_as_back_as_it_was(self):
        before = self.snapshot()
        session = self.start()
        with self.crash_at((problem_skill, '_delete'), 'before'), self.assertRaises(Crash):
            self.finish(session)
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['interrupted'])
        outcome = self.finish(state)
        self.assertEqual((outcome['status'], outcome['message']),
                         ('restored', 'Everything is back as it was.'))
        self.assertEqual(self.snapshot(), before)


@needs_project_writes
class AddedSkillTests(RecoveryCase):
    def test_a_skill_added_mid_search_stays_on_and_is_counted(self):
        session = self.start()
        for base in ('.claude/skills',):
            self.add_skill(self.project / base, 'zulu')
        state = problem_skill.get_state(self.data)['session']
        self.assertEqual(state['added'], 1)
        session = self.answer(state, 'still')
        self.assertEqual(self.loaded(), {'zulu'} | (set(self.names) - set(session['off'])))
        self.assertIn('zulu', self.loaded())
        self.assertEqual(self.finish(session)['status'], 'restored')
        self.assertIn('zulu', self.loaded())

    def test_a_skill_added_mid_search_is_not_turned_off_by_a_carry_on_or_recovery(self):
        session = self.start()
        self.add_skill(self.project / '.claude/skills', 'zulu')
        self.edit_like_claude_code()
        state = problem_skill.get_state(self.data)['session']
        carried = self.act_with(state, 'resume')['session']
        self.assertIn('zulu', self.loaded())
        self.edit_like_claude_code()
        self.assertEqual(self.finish(carried)['status'], 'recovered')
        self.assertEqual(self.loaded(), set(self.names) | {'zulu'})
        self.assertIsNotNone(session)


@needs_project_writes
class RevTests(RecoveryCase):
    def test_a_stale_answer_after_back_and_a_different_answer_is_refused(self):
        session = self.start()
        first = self.answer(session, 'gone')
        stale = first
        back = self.act_with(first, 'back')['session']
        again = self.answer(back, 'still')
        self.assertEqual(again['step'], stale['step'])
        self.assertNotEqual(again['rev'], stale['rev'])
        before = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act_with(stale, 'answer', answer='gone')
        self.assertEqual((raised.exception.code, raised.exception.status), ('step_mismatch', 409))
        self.assertEqual(raised.exception.extra['session']['rev'], again['rev'])
        self.assertEqual(self.snapshot(), before)

    def test_every_state_change_gets_a_new_rev(self):
        session = self.start()
        seen = {session['rev']}
        for answer in ('unsure', 'gone', 'still'):
            session = self.answer(session, answer)
            self.assertNotIn(session['rev'], seen)
            seen.add(session['rev'])

    def test_rev_is_required_and_a_stale_one_is_refused_for_every_action(self):
        session = self.start()
        for body in ({'action': 'answer', 'answer': 'gone'}, {'action': 'back'},
                     {'action': 'resume'}, {'action': 'finish'}, {'action': 'finish', 'keep_off': True}):
            with self.subTest(body=body):
                with self.assertRaises(Exception) as raised:
                    self.act(session_id=session['id'], **body)
                self.assertIn('rev', str(raised.exception))
                self.assertEqual(raised.exception.__class__.__name__, 'StoreError')
        fresh = self.answer(session, 'still')
        for body in ({'action': 'answer', 'answer': 'gone'}, {'action': 'resume'},
                     {'action': 'finish'}, {'action': 'finish', 'keep_off': True}):
            with self.subTest(stale=body):
                with self.assertRaises(problem_skill.ProblemSkillError) as raised:
                    self.act_with(session, **body)
                self.assertEqual(raised.exception.code, 'step_mismatch')
        self.assertEqual(problem_skill.get_state(self.data)['session']['rev'], fresh['rev'])

    def test_a_stale_back_is_refused(self):
        session = self.start()
        first = self.answer(session, 'gone')
        self.answer(first, 'still')
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act_with(first, 'back')
        self.assertEqual(raised.exception.code, 'step_mismatch')

    def test_a_second_click_while_saving_is_refused_and_writes_nothing(self):
        session = self.start()
        self.answer(session, 'still')
        before = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act_with(session, 'answer', answer='still')
        self.assertEqual(raised.exception.code, 'step_mismatch')
        self.assertEqual(self.snapshot(), before)

    def test_a_stale_finish_does_not_put_anything_back(self):
        session = self.start()
        moved = self.answer(session, 'still')
        before = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError):
            self.act_with(session, 'finish')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(problem_skill.get_state(self.data)['session']['rev'], moved['rev'])


@needs_project_writes
class NoClockTests(RecoveryCase):
    def clocks(self):
        yield 'same second', lambda: '2026-01-01T00:00:00Z'
        ticks = itertools.count(100, -1)
        yield 'backwards', lambda: f'2026-01-01T00:{next(ticks) % 60:02d}:00Z'

    def test_no_decision_depends_on_the_clock(self):
        for label, clock in self.clocks():
            with self.subTest(clock=label), \
                    mock.patch.object(problem_skill, 'now_iso', clock), \
                    mock.patch.object(project_plans, 'now_iso', clock):
                before = self.snapshot()
                session = self.start()
                with self.crash_at((project_plans, 'apply_project_skills'), 'after'), \
                        self.assertRaises(Crash):
                    self.answer(session, 'gone')
                state = problem_skill.get_state(self.data)['session']
                self.assertTrue(state['pending'])
                self.assertFalse(state['interrupted'])
                resumed = self.act_with(state, 'resume')['session']
                self.assertFalse(resumed['pending'])
                self.assertEqual(self.loaded(), set(self.names) - set(resumed['off']))
                self.assertEqual(self.finish(resumed)['status'], 'restored')
                self.assertEqual(self.snapshot(), before)

    def test_a_foreign_change_is_found_by_id_even_with_a_backwards_clock(self):
        with mock.patch.object(project_plans, 'now_iso', lambda: '2020-01-01T00:00:00Z'):
            session = self.start()
            self.edit_like_claude_code()
            state = problem_skill.get_state(self.data)['session']
            self.assertTrue(state['interrupted'])
            self.assertEqual(self.finish(session)['status'], 'recovered')


@needs_project_writes
class CauseTests(RecoveryCase):
    def test_a_read_only_folder_is_said_not_blamed_on_another_change(self):
        session = self.start()
        self.edit_like_claude_code()
        folder = self.project / '.claude'
        folder.chmod(0o500)
        self.addCleanup(folder.chmod, 0o700)
        self.project.chmod(0o500)
        self.addCleanup(self.project.chmod, 0o700)
        state = problem_skill.get_state(self.data)['session']
        self.assertEqual(state['interrupted_code'], 'read_only')
        self.assertIn('read-only', state['interrupted_reason'])
        self.assertNotIn('Something else changed', state['interrupted_reason'])
        before = self.snapshot()
        with self.assertRaises(skill_recovery.RecoveryError) as raised:
            self.finish(session)
        self.assertEqual(raised.exception.extra['may_be_off']['count'], len(self.names))
        self.assertTrue(problem_skill.session_path(self.data).exists())
        self.assertEqual(self.snapshot(), before)

    def test_a_full_disk_while_reading_the_record_is_said_plainly(self):
        session = self.start()
        full = OSError(errno.ENOSPC, 'No space left on device')
        with mock.patch.object(project_plans, 'group_of', side_effect=full):
            state = problem_skill.get_state(self.data)['session']
        self.assertEqual(state['interrupted_code'], 'disk_full')
        self.assertIn('disk is full', state['interrupted_reason'])
        self.assertIsNotNone(session)

    def test_a_full_disk_on_a_step_answers_in_plain_words(self):
        session = self.start()
        full = OSError(errno.ENOSPC, 'No space left on device', str(self.data))
        with mock.patch.object(problem_skill, '_save', side_effect=full), \
                self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.answer(session, 'gone')
        self.assertEqual(raised.exception.code, 'disk_full')
        self.assertIn('disk is full', raised.exception.message)
        self.assertNotIn('Errno', raised.exception.message)
        self.assertNotIn(str(self.home), raised.exception.message)


class NotControllableTests(RecoveryCase):
    def setUp(self):
        super().setUp()
        for count in range(7):
            folder = self.project / '.claude/skills' / f'folder{count}'
            folder.mkdir(parents=True)
            (folder / 'SKILL.md').write_text(
                f'---\nname: other{count}\ndescription: Does it.\n---\nBody.\n')

    def test_they_are_counted_and_up_to_five_are_named_at_the_start(self):
        check = problem_skill.start_check(self.data, self.display, 'claude-code')['start']
        self.assertEqual(check['uncontrolled']['count'], 7)
        self.assertEqual(len(check['uncontrolled']['names']), 5)
        self.assertEqual(check['count'], len(self.names))

    @needs_project_writes
    def test_they_stay_on_the_session_for_the_result(self):
        done = self.start()
        while done['phase'] != 'done':
            done = self.answer(done, 'still')
        self.assertEqual(done['result'], 'not-skills')
        self.assertEqual(done['uncontrolled']['count'], 7)
        self.assertEqual(len(done['uncontrolled']['names']), 5)

class EngineLimitTests(RecoveryCase):
    def test_too_many_skills_for_one_agent_is_said_before_the_start_and_on_refusal(self):
        for count in range(260):
            self.add_skill(self.project / '.opencode/skills', f'extra{count:03d}')
        check = problem_skill.start_check(self.data, self.display, 'opencode')['start']
        self.assertTrue(check['over_limit'])
        self.assertEqual(check['limit'], 256)
        self.assertIn('256', check['message'])
        before = self.snapshot()
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.start('opencode')
        self.assertEqual((raised.exception.code, raised.exception.status), ('too_many_for_agent', 409))
        self.assertIn('OpenCode accepts at most 256', raised.exception.message)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(problem_skill.session_path(self.data).exists())

    def test_a_small_project_is_within_the_limit(self):
        check = problem_skill.start_check(self.data, self.display, 'opencode')['start']
        self.assertFalse(check['over_limit'])
        self.assertIsNone(check['message'])


@needs_project_writes
class DamagedSalvageTests(RecoveryCase):
    def test_discarding_a_damaged_file_still_puts_back_what_it_points_to(self):
        before = self.snapshot()
        session = self.start()
        path = problem_skill.session_path(self.data)
        document = json.loads(path.read_text())
        document['junk'] = 1
        path.write_text(json.dumps(document))
        state = problem_skill.get_state(self.data)
        self.assertIn('damaged', state)
        self.assertEqual(state['salvage']['name'], 'app')
        self.assertEqual(state['salvage']['count'], len(self.names))
        outcome = self.act(action='discard')
        self.assertEqual(outcome['status'], 'restored')
        self.assertNotIn('No settings were changed', outcome['message'])
        self.assertEqual(self.snapshot(), before)
        self.assertIsNotNone(session)

    def test_a_damaged_file_after_a_foreign_edit_recovers_from_the_saved_names(self):
        self.start()
        self.edit_like_claude_code()
        path = problem_skill.session_path(self.data)
        document = json.loads(path.read_text())
        document['answers'] = ['maybe']
        path.write_text(json.dumps(document))
        outcome = self.act(action='discard')
        self.assertEqual(outcome['status'], 'restored')
        self.assertEqual(self.loaded(), set(self.names))
        self.assertEqual(self.allow(), ALLOW)

    def test_a_file_that_says_nothing_is_removed_with_an_honest_message(self):
        self.start()
        problem_skill.session_path(self.data).write_bytes(b'{nope')
        outcome = self.act(action='discard')
        self.assertEqual(outcome['status'], 'discarded')
        self.assertIn('can’t say whether skills are still off', outcome['message'])
        self.assertNotIn('No settings were changed', outcome['message'])

    def test_a_damaged_file_for_a_project_that_is_gone_says_where_and_how_many(self):
        self.start()
        path = problem_skill.session_path(self.data)
        document = json.loads(path.read_text())
        document['junk'] = 1
        path.write_text(json.dumps(document))
        self.write_tracking(folders=[])
        outcome = self.act(action='discard')
        self.assertEqual(outcome['status'], 'discarded')
        where = outcome['may_be_off']
        self.assertEqual((where['name'], where['count']), ('app', len(self.names)))
        self.assertIn(f'{len(self.names)} skills may still be off in app', outcome['message'])


class FinishCrashTests(RecoveryCase):
    @needs_project_writes
    def test_a_crash_inside_a_recovering_finish_can_be_finished_again(self):
        session = self.start()
        self.edit_like_claude_code()
        with self.crash_at((problem_skill, '_delete'), 'before'), self.assertRaises(Crash):
            self.finish(session)
        self.assertEqual(self.loaded(), set(self.names))
        state = problem_skill.get_state(self.data)['session']
        outcome = self.finish(state)
        self.assertEqual(self.loaded(), set(self.names))
        self.assertIn(outcome['status'], ('recovered', 'restored'))
        self.assertEqual(self.allow(), ALLOW)
        self.assertFalse(problem_skill.session_path(self.data).exists())

    @needs_project_writes
    def test_an_undo_that_does_nothing_is_not_claimed_as_put_back(self):
        session = self.start()
        quiet = {'status': 'nothing-to-undo', 'agents': [
            {'id': 'claude-code', 'name': 'Claude Code', 'state': 'restored', 'reason': None}]}
        before = self.snapshot()
        with mock.patch.object(project_plans, 'undo_project_skills', return_value=quiet), \
                self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.finish(session)
        self.assertEqual(raised.exception.code, 'put_back_failed')
        self.assertTrue(problem_skill.session_path(self.data).exists())
        self.assertEqual(self.snapshot(), before)

    def test_a_start_that_fails_before_anything_is_written_leaves_no_session(self):
        failing = project_sets.ProjectSetError('apply_failed', 'The change failed.', status=409)
        with mock.patch.object(project_plans, 'apply_project_skills', side_effect=failing), \
                self.assertRaises(project_sets.ProjectSetError):
            self.start()
        self.assertFalse(problem_skill.session_path(self.data).exists())

    @needs_project_writes
    def test_a_start_that_fails_after_a_change_may_be_open_keeps_the_session(self):
        real = project_plans.apply_project_skills

        def applies_then_fails(*args, **kwargs):
            real(*args, **kwargs)
            raise project_sets.ProjectSetError('apply_failed', 'The change failed.', status=409)

        with mock.patch.object(project_plans, 'apply_project_skills', applies_then_fails), \
                self.assertRaises(project_sets.ProjectSetError):
            self.start()
        state = problem_skill.get_state(self.data)['session']
        self.assertIsNotNone(state)
        self.assertEqual(self.finish(state)['status'], 'restored')

    @needs_project_writes
    def test_a_pending_step_cannot_be_kept_off(self):
        session = self.search(['charlie'])
        self.assertEqual(session['result'], 'found')
        path = problem_skill.session_path(self.data)
        document = json.loads(path.read_text())
        document.update(pending=True, next_id='a' * 32)
        path.write_text(json.dumps(document))
        state = problem_skill.get_state(self.data)['session']
        with self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.act_with(state, 'finish', keep_off=True)
        self.assertEqual(raised.exception.code, 'cannot_keep')

@needs_project_writes
class BusyTests(RecoveryCase):
    def test_a_read_while_a_step_is_being_written_reports_busy(self):
        self.start()
        lock = mutation_lock(problem_skill.session_path(self.data))
        released = threading.Event()
        taken = threading.Event()

        def hold():
            with lock:
                taken.set()
                released.wait(10)

        thread = threading.Thread(target=hold)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(released.set)
        self.assertTrue(taken.wait(5))
        payload = problem_skill.get_state(self.data)
        released.set()
        self.assertTrue(payload['busy'])
        self.assertTrue(payload['session']['busy'])
        self.assertIsNone(payload['session']['off_count'])

    def test_a_pending_step_has_no_count_of_skills_that_are_off(self):
        session = self.start()
        with self.crash_at((project_plans, 'apply_project_skills'), 'before'), self.assertRaises(Crash):
            self.answer(session, 'gone')
        state = problem_skill.get_state(self.data)['session']
        self.assertTrue(state['pending'])
        self.assertIsNone(state['off_count'])

    def test_the_notice_view_leaves_out_the_names(self):
        session = self.start()
        notice = problem_skill.get_state(self.data, notice=True)['session']
        self.assertEqual(notice['off'], [])
        self.assertEqual(notice['off_count'], len(session['off']))
        full = problem_skill.get_state(self.data)['session']
        self.assertEqual(full['off'], session['off'])


class WebTests(RecoveryCase):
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

    request = test_problem_skill.ProblemSkillWebTests.request
    post = test_problem_skill.ProblemSkillWebTests.post

    @needs_project_writes
    def test_the_notice_view_and_the_start_check_over_http(self):
        session = self.post(action='start', project=self.display, agent='claude-code')[1]['session']
        status, payload, _text, headers = self.request('GET', '/api/problem-skill?view=notice')
        self.assertEqual((status, payload['session']['off'], payload['session']['off_count']),
                         (200, [], len(session['off'])))
        self.assertEqual(headers.get('Cache-Control'), 'no-store')
        status, payload, _text, _ = self.request('GET', '/api/problem-skill?view=nope')
        self.assertEqual(status, 400)
        self.post(action='finish', session_id=session['id'], rev=session['rev'])
        query = f'/api/problem-skill?project={self.display}&agent=claude-code'.replace('~', '%7E')
        status, payload, _text, _ = self.request('GET', query)
        self.assertEqual(status, 200)
        self.assertEqual(payload['start']['count'], len(self.names))
        status, payload, _text, _ = self.request('GET', '/api/problem-skill?agent=claude-code')
        self.assertEqual(status, 400)

    @needs_project_writes
    def test_a_body_over_64_kib_is_refused_on_both_routes_and_writes_nothing(self):
        before = self.snapshot()
        big = b'{"action":"start","project":"' + b'a' * (65 * 1024) + b'"}'
        for path in ('/api/problem-skill', '/api/pause/preview', '/api/pause/apply', '/api/pause/resume'):
            with self.subTest(path=path):
                status, payload, _text, _ = self.request(
                    'POST', path, raw=big, headers={'Content-Type': 'application/json'})
                self.assertEqual(status, 413)
        self.assertEqual(self.snapshot(), before)
        ok = {'action': 'start', 'project': self.display, 'agent': 'claude-code'}
        self.assertEqual(self.request('POST', '/api/problem-skill', ok)[0], 200)

    @needs_project_writes
    def test_a_full_disk_is_409_with_plain_words_not_internal_error(self):
        full = OSError(errno.ENOSPC, 'No space left on device', str(self.data))
        with mock.patch.object(problem_skill, '_save', side_effect=full):
            status, payload, text, _ = self.post(action='start', project=self.display, agent='claude-code')
        self.assertEqual((status, payload['code']), (409, 'disk_full'))
        self.assertIn('disk is full', payload['error'])
        self.assertNotIn('internal error', text)
        self.assertNotIn(str(self.home), text)

    def test_the_pause_route_says_a_full_disk_in_plain_words(self):
        full = OSError(errno.ENOSPC, 'No space left on device', str(self.data))
        plan = self.request('POST', '/api/pause/preview',
                            {'project': self.display, 'agents': ['claude-code']})[1]
        with mock.patch.object(project_plans, 'apply_project_skills', side_effect=full):
            status, payload, text, _ = self.request(
                'POST', '/api/pause/apply',
                {'project': self.display, 'agents': ['claude-code'], 'plan_id': plan['plan_id']})
        self.assertEqual((status, payload['code']), (409, 'disk_full'))
        self.assertNotIn('internal error', text)


@needs_project_writes
class SupersededPauseTests(PauseCase):
    def edit_like_claude_code(self, agent='claude-code'):
        target = self.project / ('.claude/settings.local.json' if agent == 'claude-code' else '.gemini/settings.json')
        document = json.loads(target.read_text())
        if agent == 'claude-code':
            document.setdefault('permissions', {}).setdefault('allow', []).append(ALLOW[0])
        else:
            document['theme'] = 'dark'
        target.write_text(json.dumps(document, indent=2) + '\n')

    def test_one_skill_turned_off_after_a_recovered_resume_does_not_bring_the_pause_back(self):
        result = self.pause()
        self.edit_like_claude_code()
        self.assertTrue(self.paused())
        self.resume(result['change_id'])
        self.assertEqual(self.paused(), [])
        self.choose([name for name in self.names if name != 'alpha'])
        self.assertEqual(self.paused(), [])
        self.refused(lambda: self.resume(result['change_id']), 'not_paused')
        self.assertEqual(self.loaded(), set(self.names) - {'alpha'})

    def test_a_choice_made_during_a_pause_ends_the_pause_and_a_stale_resume_is_refused(self):
        result = self.pause()
        self.edit_like_claude_code()
        choice = self.choose(['alpha', 'bravo'])
        self.assertEqual(self.paused(), [])
        before = self.snapshot()
        self.refused(lambda: self.resume(result['change_id']), 'not_paused')
        self.assertEqual(self.snapshot(), before)
        self.assertIsNotNone(choice)

    def test_a_choice_over_a_changed_pause_with_a_backwards_clock_still_ends_it(self):
        result = self.pause()
        self.edit_like_claude_code()
        with mock.patch.object(project_plans, 'now_iso', lambda: '2001-01-01T00:00:00Z'):
            self.choose(['alpha'])
        self.assertEqual(self.paused(), [])
        self.refused(lambda: self.resume(result['change_id']), 'not_paused')

    def test_every_agent_sneck_writes_for_recovers_and_keeps_the_other_edit(self):
        for agent in ('claude-code', 'gemini', 'opencode'):
            with self.subTest(agent=agent):
                real = self.project.resolve()
                everything = skill_recovery.off_now(real, agent, set(self.names))
                self.assertEqual(everything, set())
                result = self.pause([agent])
                visible = set(project_sets.build_context([agent], real)['visible'][agent])
                self.assertTrue(visible)
                self.assertEqual(skill_recovery.off_now(real, agent, visible), visible)
                folder, name = native_profiles.target_parts(agent)
                target = (self.project / folder if folder else self.project) / name
                document = json.loads(target.read_text())
                document['theme'] = 'dark'
                target.write_text(json.dumps(document, indent=2) + '\n')
                self.resume(result['change_id'])
                self.assertEqual(skill_recovery.off_now(real, agent, visible), set())
                self.assertEqual(json.loads(target.read_text())['theme'], 'dark')
                self.assertEqual(self.paused(), [])

    def test_a_second_pause_with_the_same_bytes_is_not_ended_by_an_older_choice(self):
        target = self.project / '.claude/settings.local.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('{\n  "theme": "dark"\n}\n')
        self.pause()
        paused_bytes = target.read_bytes()
        self.choose(['alpha', 'bravo'])
        self.choose(self.names)
        second = self.pause()
        self.assertEqual(target.read_bytes(), paused_bytes, 'the case needs the same bytes twice')
        self.edit_like_claude_code()
        self.assertEqual(self.loaded(), set())
        entry, = self.paused()
        self.assertEqual(entry['change_id'], second['change_id'])
        self.resume(second['change_id'])
        self.assertEqual(self.loaded(), set(self.names))

    def test_undoing_the_newer_choice_brings_the_pause_back_when_the_bytes_are_exact(self):
        result = self.pause()
        choice = self.choose(['alpha', 'bravo'])
        self.assertEqual(self.paused(), [])
        project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': choice['change_id']})
        entry, = self.paused()
        self.assertEqual({row['id']: row['state'] for row in entry['agents']}, {'claude-code': 'applied'})
        self.resume(result['change_id'])
        self.assertEqual(self.loaded(), set(self.names))

    def test_undoing_the_newer_choice_brings_back_a_pause_that_had_an_outside_edit_under_it(self):
        result = self.pause()
        self.edit_like_claude_code()
        choice = self.choose(['alpha', 'bravo'])
        self.assertEqual(self.paused(), [])
        project_plans.undo_project_skills(
            self.data, {'project': self.display, 'change_id': choice['change_id']})
        entry, = self.paused()
        self.assertEqual([row['state'] for row in entry['agents']], ['changed-since'])
        self.assertEqual(entry['agents'][0]['off'], len(self.names))
        self.resume(result['change_id'])
        self.assertEqual(self.loaded(), set(self.names))

    def test_an_outside_edit_alone_keeps_the_banner(self):
        self.pause()
        self.edit_like_claude_code()
        entry, = self.paused()
        self.assertEqual([row['state'] for row in entry['agents']], ['changed-since'])

    def test_a_newer_change_for_another_agent_does_not_end_the_pause(self):
        self.pause()
        self.edit_like_claude_code()
        self.choose(['alpha'], ['gemini'])
        self.assertTrue(self.paused())

    def test_when_one_of_two_agents_fails_to_recover_the_other_stays_listed_and_resumable(self):
        result = self.pause(['claude-code', 'gemini'])
        self.edit_like_claude_code('claude-code')
        self.edit_like_claude_code('gemini')
        real = skill_recovery.recover
        calls = []

        def second_fails(data_dir, project, root, agent, *args, **kwargs):
            calls.append(agent)
            if len(calls) == 2:
                raise skill_recovery.stuck(project, root, agent, 6, 'Something else changed this project’s settings.',
                                           'file_changed')
            return real(data_dir, project, root, agent, *args, **kwargs)

        with mock.patch.object(skill_recovery, 'recover', second_fails):
            self.refused(lambda: self.resume(result['change_id']), 'file_changed')
        entry, = self.paused()
        self.assertEqual([row['id'] for row in entry['agents']], [calls[1]])
        self.assertTrue(entry['can_resume'])
        done = self.resume(result['change_id'])
        self.assertEqual([row['id'] for row in done['agents']], [calls[1]])
        self.assertEqual(self.paused(), [])

    def test_a_write_that_cannot_be_read_back_is_not_called_back_on(self):
        result = self.pause()
        self.edit_like_claude_code()
        real = project_sets.build_context
        state = {'writes': 0}

        def unreadable(*args, **kwargs):
            ctx = real(*args, **kwargs)
            if state['writes']:
                return {**ctx, 'unknown': {**ctx['unknown'], 'claude-code': 'broken'}}
            return ctx

        real_apply = project_plans.apply_project_skills

        def counted(*args, **kwargs):
            out = real_apply(*args, **kwargs)
            state['writes'] += 1
            return out

        with mock.patch.object(project_plans, 'apply_project_skills', counted), \
                mock.patch.object(project_sets, 'build_context', unreadable):
            done = self.resume(result['change_id'])
        self.assertNotIn('back on', done['message'])
        self.assertIn('could not read the settings back to check it', done['message'])
        self.assertIn(' in app for Claude Code', done['message'])
        self.assertIn('Claude Code', done['message'])
        self.assertIn('.claude/settings.local.json', done['message'])


@needs_project_writes
class UncheckedAndPartialTests(RecoveryCase):
    def unreadable_after_write(self):
        real = project_sets.build_context
        real_apply = project_plans.apply_project_skills
        state = {'writes': 0}

        def counted(*args, **kwargs):
            out = real_apply(*args, **kwargs)
            state['writes'] += 1
            return out

        def unreadable(*args, **kwargs):
            ctx = real(*args, **kwargs)
            if state['writes']:
                return {**ctx, 'unknown': {**ctx['unknown'], 'claude-code': 'broken'}}
            return ctx

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(project_plans, 'apply_project_skills', counted))
        stack.enter_context(mock.patch.object(project_sets, 'build_context', unreadable))
        return stack

    def test_a_finish_that_cannot_check_its_write_keeps_the_search_and_says_so(self):
        session = self.start()
        self.edit_like_claude_code()
        with self.unreadable_after_write(), self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.finish(session)
        self.assertEqual((raised.exception.code, raised.exception.status), ('not_checked', 409))
        self.assertNotIn('back on', raised.exception.message)
        self.assertIn('could not read the settings back', raised.exception.message)
        self.assertTrue(problem_skill.session_path(self.data).exists())
        outcome = self.finish(problem_skill.get_state(self.data)['session'])
        self.assertEqual(outcome['status'], 'recovered')
        self.assertEqual(self.loaded(), set(self.names))

    def test_keeping_off_after_an_edit_that_cannot_be_checked_keeps_the_search(self):
        session = self.search(['charlie'])
        self.edit_like_claude_code()
        real = skill_recovery._verify

        def unchecked(*args, **kwargs):
            return {**real(*args, **kwargs), 'status': 'unchecked', 'still_off': [], 'not_off': []}

        with mock.patch.object(skill_recovery, '_verify', unchecked), \
                self.assertRaises(problem_skill.ProblemSkillError) as raised:
            self.finish(session, keep_off=True)
        self.assertEqual(raised.exception.code, 'not_checked')
        self.assertTrue(problem_skill.session_path(self.data).exists())

    def test_no_notice_comes_back_after_a_recovered_finish_when_a_skill_is_turned_off_later(self):
        session = self.start()
        self.edit_like_claude_code()
        self.assertEqual(self.finish(session)['status'], 'recovered')
        self.choose([name for name in self.names if name != 'alpha'])
        self.assertIsNone(problem_skill.get_state(self.data, notice=True)['session'])
        self.assertIsNone(problem_skill.get_state(self.data)['session'])

    def test_keeping_off_says_which_skills_could_not_be_turned_on(self):
        session = self.search(['charlie'])
        self.edit_like_claude_code()
        real = skill_recovery._verify

        def held(*args, **kwargs):
            return {**real(*args, **kwargs), 'status': 'partly', 'still_off': ['echo', 'foxtrot']}

        with mock.patch.object(skill_recovery, '_verify', held):
            outcome = self.finish(session, keep_off=True)
        self.assertEqual(outcome['status'], 'kept')
        self.assertIn('2 other skills could not be turned on: echo, foxtrot.', outcome['message'])
        self.assertNotIn('Everything else is back on', outcome['message'])
        self.assertEqual(outcome['left_off'], ['charlie'])

    def test_keeping_off_says_when_the_found_skill_is_on(self):
        session = self.search(['charlie'])
        self.edit_like_claude_code()
        real = skill_recovery._verify

        def on(*args, **kwargs):
            return {**real(*args, **kwargs), 'status': 'partly', 'not_off': ['charlie']}

        with mock.patch.object(skill_recovery, '_verify', on):
            outcome = self.finish(session, keep_off=True)
        self.assertIn('charlie could not be kept off, so it is on.', outcome['message'])
        self.assertNotIn('The skill stays off', outcome['message'])
        self.assertNotIn('Turn the skill back on', outcome['message'])
        self.assertEqual((outcome['left_off'], outcome['not_off']), ([], ['charlie']))

    def test_keeping_off_after_an_edit_is_still_plain_when_all_is_well(self):
        session = self.search(['charlie'])
        self.edit_like_claude_code()
        outcome = self.finish(session, keep_off=True)
        self.assertTrue(outcome['message'].startswith('The skill stays off in this project. Everything else is back on.'))
        self.assertEqual(outcome['not_off'], [])


@needs_project_writes
class SalvageTests(RecoveryCase):
    def damage(self):
        path = problem_skill.session_path(self.data)
        document = json.loads(path.read_text())
        document['junk'] = 1
        path.write_text(json.dumps(document))
        return document

    def delete_change_records(self):
        folder = self.data / 'native-backups'
        for record in folder.glob('*.json'):
            record.unlink()

    def test_missing_change_records_with_saved_names_turn_the_skills_on_from_the_names(self):
        self.start()
        self.damage()
        self.delete_change_records()
        outcome = self.act(action='discard')
        self.assertEqual(outcome['status'], 'restored')
        self.assertNotIn('Everything is back as it was', outcome['message'])
        self.assertEqual(self.loaded(), set(self.names))

    def test_missing_change_records_without_names_do_not_claim_anything(self):
        self.start()
        document = self.damage()
        document['names'] = 'broken'
        problem_skill.session_path(self.data).write_text(json.dumps(document))
        self.delete_change_records()
        outcome = self.act(action='discard')
        self.assertEqual(outcome['status'], 'discarded')
        self.assertNotIn('Everything is back as it was', outcome['message'])
        self.assertIsNotNone(outcome['may_be_off'])
        self.assertIn('may still be off', outcome['message'])

    def test_a_change_that_is_already_undone_is_back_as_it_was(self):
        before = self.snapshot()
        self.start()
        last = project_plans.last_change(self.data, self.real())
        project_plans.undo_project_skills(self.data, {'project': self.display, 'change_id': last['id']})
        self.damage()
        outcome = self.act(action='discard')
        self.assertEqual((outcome['status'], outcome['message']), ('restored', 'Everything is back as it was.'))
        self.assertEqual(self.snapshot(), before)

    def test_a_salvage_that_leaves_skills_off_says_so_instead_of_claiming_recovery(self):
        self.start()
        self.edit_like_claude_code()
        self.damage()
        real = skill_recovery._verify

        def held(*args, **kwargs):
            return {**real(*args, **kwargs), 'status': 'partly', 'still_off': ['echo']}

        with mock.patch.object(skill_recovery, '_verify', held):
            outcome = self.act(action='discard')
        self.assertEqual(outcome['status'], 'discarded')
        self.assertIn('1 could not be turned on: echo', outcome['message'])
        self.assertIsNotNone(outcome['may_be_off'])

    def test_a_salvage_that_cannot_check_its_write_does_not_claim_the_skills_are_on(self):
        self.start()
        self.edit_like_claude_code()
        self.damage()
        real = project_sets.build_context
        real_apply = project_plans.apply_project_skills
        state = {'writes': 0}

        def counted(*args, **kwargs):
            out = real_apply(*args, **kwargs)
            state['writes'] += 1
            return out

        def unreadable(*args, **kwargs):
            ctx = real(*args, **kwargs)
            if state['writes']:
                return {**ctx, 'unknown': {**ctx['unknown'], 'claude-code': 'broken'}}
            return ctx

        with mock.patch.object(project_plans, 'apply_project_skills', counted), \
                mock.patch.object(project_sets, 'build_context', unreadable):
            outcome = self.act(action='discard')
        self.assertEqual(outcome['status'], 'discarded')
        self.assertNotIn('The skills are back on', outcome['message'])
        self.assertIn('could not read the settings back', outcome['message'])


@needs_project_writes
class PauseBusyTests(PauseCase):
    def test_a_read_during_a_write_says_busy_instead_of_a_half_done_pause(self):
        self.pause()
        lock = mutation_lock(self.data / 'native-profiles')
        released = threading.Event()
        taken = threading.Event()

        def hold():
            with lock:
                taken.set()
                released.wait(10)

        thread = threading.Thread(target=hold)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(released.set)
        self.assertTrue(taken.wait(5))
        state = pause_all.get_state(self.data)
        released.set()
        self.assertEqual(state, {'paused': [], 'busy': True})


@needs_project_writes
class PauseOnTopOfSearchTests(PauseCase):
    def test_a_pause_over_a_choice_resumes_exactly_even_with_two_agents(self):
        self.choose(['alpha', 'bravo'], ['claude-code', 'gemini'])
        chosen = self.snapshot()
        result = self.pause(['claude-code', 'gemini'])
        self.resume(result['change_id'])
        self.assertEqual(self.snapshot(), chosen)



if __name__ == '__main__':
    unittest.main()
