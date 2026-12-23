"""Native adapter tests use a mocked worker and transport; no live capture."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sneck.ai_study import OPENROUTER_ENDPOINT_SHA256, OpenRouterStudyBudget, OpenRouterStudyRoute
from tools.ai_fidelity import opencode_compare, opencode_native, opencode_route
from tools.ai_fidelity.opencode_evidence import listing_fingerprint
from tools.ai_fidelity.opencode_probe import _load_replay, _STUDY
from tools.ai_fidelity.run import FidelityError


class NativeCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.joined, self.skills, _ = _load_replay(_STUDY)
        cases, listing = opencode_route._fixture()
        route = OpenRouterStudyRoute('deepseek/deepseek-v4.1-flash', 'test-backend/variant', 'Fixture Backend')
        simulation = {'status': 'complete', 'listing_snapshot': listing,
                      'provenance': {'endpoint_sha256': OPENROUTER_ENDPOINT_SHA256,
                                     'openrouter_route': route.provenance(),
                                     'prompt_sha256': opencode_route.ai_trigger_evidence.fingerprint(cases)}}
        meta = {'provider': 'openrouter', 'model': route.model, 'listing_sha256': 'a' * 64}
        budget = OpenRouterStudyBudget(route, estimate_input=lambda _: 1, prior_day_tokens=0)
        budget.start_simulation()
        budget.check_key('unused', bind=True)
        with budget.reserve('simulation', 1, 1) as settle:
            self.assertTrue(settle(1))
        budget.finish_simulation('c' * 64)
        with patch.object(opencode_route.fidelity, 'read_json', side_effect=[({}, 'b' * 64), (simulation, 'c' * 64)]), \
                patch.object(opencode_route.fidelity, 'join_runs', return_value=(self.joined, meta)), \
                patch.object(opencode_route, '_fixture', return_value=(cases, listing)):
            self.capture = opencode_route.RoutedCapture('prompts', 'simulation', api_key='unused',
                budget=budget, output_tokens=2,
                repeats=2, maintainer_present=True)
        self.records = {}
        self.record_patch = patch.object(self.capture, 'records', side_effect=lambda i, t: list(self.records.get((i, t), [])))
        self.record_patch.start()
        self.addCleanup(self.record_patch.stop)

    def test_worker_order_private_dirs_and_complete_envelope(self):
        calls = []
        def exchange(i, trial, request):
            self.records[(i, trial)] = [{'admitted': True}]
            return b'validated fixture SSE'
        def worker(binary, directory, case, *, model, exchange):
            self.assertEqual(binary, 'fixture-binary')
            if os.name == 'posix':
                self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
            self.assertEqual(list(directory.iterdir()), [])
            self.assertEqual(case.skills, self.skills)
            self.assertEqual(model, self.capture.route.model)
            self.assertEqual(exchange({'fixture': True}), b'validated fixture SSE')
            (directory / 'transient-session').write_text('Scripted data', encoding='utf-8')
            calls.append((directory, case.prompt))
            return {'terminal': 'stop', 'completed_skills': []}
        with patch.object(self.capture, 'exchange', side_effect=exchange), \
                patch.object(opencode_native.opencode_isolated, 'run_isolated_case', side_effect=worker):
            result = opencode_native.capture_isolated('fixture-binary', self.root, self.capture)
        self.assertEqual(len(calls), 2 * len(self.joined))
        self.assertEqual(len({directory for directory, _ in calls}), len(calls))
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual([p for _, p in calls], [r['text'] for r in self.joined for _ in range(2)])
        self.assertEqual(result['source'], 'attended')
        self.assertEqual(result['openrouter_route'], self.capture.route.provenance())
        self.assertEqual(result['endpoint_sha256'], OPENROUTER_ENDPOINT_SHA256)
        self.assertEqual(result['limits'], self.capture.limits)
        self.assertEqual(result['simulation_sha256'], 'c' * 64)
        self.assertEqual(result['prompt_set_sha256'], 'b' * 64)
        self.assertEqual([(r['prompt_sha256'], r['trial']) for r in result['cases']],
                         [(hashlib.sha256(row['text'].encode()).hexdigest(), t)
                          for row in self.joined for t in (1, 2)])
        self.assertTrue(all(r['terminal'] == 'stop' and r['requests'] for r in result['cases']))

    def test_failed_or_incomplete_trial_stops_and_keeps_admissions(self):
        for failure in ('raise', 'incomplete'):
            with self.subTest(failure=failure):
                self.records.clear()
                def worker(*args, **kwargs):
                    self.records[(1, 1)] = [{'admitted': True}]
                    if failure == 'raise':
                        raise FidelityError('fixture failure')
                    return {'terminal': 'incomplete', 'completed_skills': []}
                with patch.object(opencode_native.opencode_isolated, 'run_isolated_case', side_effect=worker) as mock:
                    result = opencode_native.capture_isolated('fixture', self.root, self.capture)
                self.assertEqual(mock.call_count, 1)
                self.assertEqual(result['cases'][0]['requests'], [{'admitted': True}])
                self.assertEqual(len(result['cases']), 2 * len(self.joined))
                self.assertTrue(all(r['terminal'] == 'incomplete' for r in result['cases']))
                self.assertTrue(all(not r['requests'] for r in result['cases'][1:]))

    def test_incomplete_envelope_is_accepted_by_comparator(self):
        listing = [{'name': skill.name, 'description': skill.description} for skill in self.skills]
        provenance = {'endpoint_sha256': OPENROUTER_ENDPOINT_SHA256,
                      'openrouter_route': self.capture.route.provenance()}
        simulation = {'status': 'complete', 'listing_snapshot': listing, 'provenance': provenance}
        meta = {'scope': 'opencode', 'provider': 'openrouter', 'model': self.capture.route.model,
                'started': 'fixture', 'listing_sha256': listing_fingerprint(listing),
                'listing_snapshot_unavailable': False}
        with patch.object(opencode_native.opencode_isolated, 'run_isolated_case',
                          side_effect=FidelityError('fixture')):
            native = opencode_native.capture_isolated('fixture', self.root, self.capture)
        with patch.object(opencode_compare.fidelity, 'join_runs', return_value=(self.joined, meta)):
            report = opencode_compare.compare({}, simulation, native, prompt_set_sha256='b' * 64,
                                               simulation_sha256='c' * 64)
        self.assertEqual(report['coverage']['requested'], 2 * len(self.joined))
        self.assertEqual(report['coverage']['inconclusive'], 2 * len(self.joined))

    def test_invalid_capture_fixture_and_reuse_refused(self):
        with self.assertRaises(FidelityError):
            opencode_native.capture_isolated('fixture', self.root, object())
        original = self.capture.cases
        self.capture.cases = (('changed', None),)
        with self.assertRaises(FidelityError):
            opencode_native.capture_isolated('fixture', self.root, self.capture)
        self.capture.cases = original
        self.records[(1, 1)] = [{'admitted': True}]
        with self.assertRaises(FidelityError):
            opencode_native.capture_isolated('fixture', self.root, self.capture)


if __name__ == '__main__':
    unittest.main()
