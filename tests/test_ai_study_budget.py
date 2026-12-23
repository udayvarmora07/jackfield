"""Offline tests for the shared, process-local study budget."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import threading
import unittest

from sneck.ai_study import (OpenRouterStudyBudget, OpenRouterStudyRoute, StudyBudgetError,
                                active_study_budget, active_study_route, study_route)

ROUTE = OpenRouterStudyRoute('deepseek/deepseek-v4.1-flash', 'backend', 'Backend')
DIGEST = 'a' * 64


class StudyBudgetTests(unittest.TestCase):
    def budget(self, **kwargs):
        return OpenRouterStudyBudget(ROUTE, estimate_input=lambda payload: len(payload),
                                     prior_day_tokens=0, **kwargs)

    def test_lifecycle_and_context(self):
        budget = self.budget()
        self.assertEqual(budget.estimate_input(b'abc'), 3)
        self.assertIsNone(active_study_budget())
        with study_route(ROUTE, budget=budget):
            self.assertIs(active_study_budget(), budget)
            self.assertEqual(active_study_route(), ROUTE)
            with study_route(ROUTE):
                self.assertIsNone(active_study_budget())
            self.assertIs(active_study_budget(), budget)
        self.assertIsNone(active_study_budget())
        budget.start_simulation()
        with self.assertRaises(StudyBudgetError):
            budget.finish_simulation(DIGEST)
        with budget.reserve('simulation', 10, 3) as settle:
            self.assertTrue(settle(8))
        with self.assertRaises(StudyBudgetError):
            budget.finish_simulation('A' * 64)
        budget.finish_simulation(DIGEST)
        with self.assertRaises(StudyBudgetError):
            budget.begin_capture('b' * 64)
        self.assertEqual(budget.begin_capture(DIGEST), 13)
        with self.assertRaises(StudyBudgetError):
            budget.begin_capture(DIGEST)
        with budget.reserve('capture', 7, 2) as settle:
            self.assertTrue(settle(9))
        self.assertEqual(budget.charged_tokens, 22)

    def test_invalid_parameters_and_route_context(self):
        for key, value in [('prior_day_tokens', True), ('prior_day_tokens', -1),
                           ('run_tokens', False), ('run_tokens', 50001), ('day_tokens', 0)]:
            args = {'estimate_input': lambda _: 1, 'prior_day_tokens': 0, key: value}
            with self.subTest(key=key, value=value), self.assertRaises(StudyBudgetError):
                OpenRouterStudyBudget(ROUTE, **args)
        other = OpenRouterStudyRoute('meta/muse-ember', 'backend', 'Backend')
        with self.assertRaises(ValueError):
            with study_route(other, budget=self.budget()):
                pass
        for estimate in (True, 0, -1, None, 80001):
            budget = OpenRouterStudyBudget(ROUTE, estimate_input=lambda _: estimate, prior_day_tokens=0)
            with self.assertRaises(StudyBudgetError):
                budget.estimate_input(b'x')
        budget = OpenRouterStudyBudget(ROUTE, estimate_input=lambda _: 1 / 0, prior_day_tokens=0)
        with self.assertRaises(StudyBudgetError) as caught:
            budget.estimate_input(b'sensitive')
        self.assertNotIn('sensitive', str(caught.exception))

    def test_key_binding_is_private_and_phase_bound(self):
        budget = self.budget()
        with self.assertRaises(StudyBudgetError):
            budget.check_key('fixture', bind=True)
        budget.start_simulation()
        with self.assertRaises(StudyBudgetError):
            budget.check_key('fixture')
        for key in ('', 'x' * 4097, '\ud800', 'fixture\r\nother', None):
            with self.subTest(key=repr(key)[:20]), self.assertRaises(StudyBudgetError):
                budget.check_key(key, bind=True)
        budget.check_key('fixture', bind=True)
        budget.check_key('fixture', bind=True)
        with self.assertRaises(StudyBudgetError):
            budget.check_key('different', bind=True)
        with budget.reserve('simulation', 1, 1) as settle:
            self.assertTrue(settle(2))
        budget.finish_simulation(DIGEST)
        budget.check_key('fixture')
        with self.assertRaises(StudyBudgetError):
            budget.check_key('fixture', bind=True)
        budget.begin_capture(DIGEST)
        budget.check_key('fixture')
        with self.assertRaises(StudyBudgetError):
            budget.check_key('different')
        budget.abort()
        with self.assertRaises(StudyBudgetError):
            budget.check_key('fixture')

    def test_rejection_does_not_charge(self):
        budget = self.budget(run_tokens=12, day_tokens=20)
        budget.start_simulation()
        for stage, incoming, output in [('capture', 1, 1), ('simulation', True, 1),
                                        ('simulation', 10, 3), ('simulation', 1, 0)]:
            with self.subTest(stage=stage, incoming=incoming, output=output):
                with self.assertRaises(StudyBudgetError):
                    with budget.reserve(stage, incoming, output):
                        self.fail('must reject before transport')
        self.assertEqual(budget.charged_tokens, 0)
        with budget.reserve('simulation', 10, 2) as settle:
            self.assertTrue(settle(12))
        self.assertEqual(budget.charged_tokens, 12)
        with self.assertRaises(StudyBudgetError):
            with budget.reserve('simulation', 1, 1):
                pass

    def test_incomplete_failure_overrun_and_abort_poison(self):
        for mode in ('missing', 'unverified', 'overrun', 'exception', 'no-settlement', 'abort'):
            budget = self.budget()
            budget.start_simulation()
            with self.subTest(mode=mode):
                if mode == 'abort':
                    budget.abort()
                else:
                    try:
                        with budget.reserve('simulation', 10, 2) as settle:
                            if mode == 'missing':
                                self.assertFalse(settle(None))
                            elif mode == 'unverified':
                                self.assertFalse(settle(15, verified=False))
                            elif mode == 'overrun':
                                self.assertFalse(settle(15))
                            elif mode == 'exception':
                                raise RuntimeError('fixture')
                    except RuntimeError:
                        self.assertEqual(mode, 'exception')
                    self.assertEqual(budget.charged_tokens, 15 if mode in ('overrun', 'unverified') else 12)
                with self.assertRaises(StudyBudgetError):
                    budget.finish_simulation(DIGEST)
                with self.assertRaises(StudyBudgetError):
                    with budget.reserve('simulation', 1, 1):
                        self.fail('poisoned')

    def test_concurrent_reservations_serialize_and_cannot_overadmit(self):
        budget = self.budget(run_tokens=10)
        budget.start_simulation()
        ready = threading.Barrier(3)
        results = []
        def work():
            ready.wait()
            try:
                with budget.reserve('simulation', 4, 2) as settle:
                    results.append('admitted')
                    settle(5)
            except StudyBudgetError:
                results.append('refused')
        threads = [threading.Thread(target=work) for _ in range(2)]
        for thread in threads:
            thread.start()
        ready.wait()
        for thread in threads:
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive())
        self.assertCountEqual(results, ['admitted', 'refused'])
        self.assertEqual(budget.charged_tokens, 6)


if __name__ == '__main__':
    unittest.main()
