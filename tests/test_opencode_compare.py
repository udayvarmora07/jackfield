import isolate_home  # noqa: F401  (first: a throwaway home folder)
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from sneck.ai_study import OPENROUTER_ENDPOINT_SHA256
from tools.ai_fidelity import opencode_compare as comparator
from tools.ai_fidelity import run


class OpenCodeCompareTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'tools/ai_fidelity/evidence/2026-11-17'
        self.prompts = json.loads((root / 'deepseek-prompts.json').read_text())
        self.simulation = json.loads((root / 'deepseek-simulation.json').read_text())
        self.prompts['scope'] = self.simulation['scope'] = 'opencode'
        self.simulation['status'] = 'complete'
        self.ph, self.sh = 'a' * 64, 'b' * 64
        model = self.simulation['run']['model']
        listing = self.simulation['provenance']['listing_sha256']
        cases = []
        for row in self.prompts['prompts']:
            digest = hashlib.sha256(row['text'].encode()).hexdigest()
            skills = [row['expected']] if row['expected'] else []
            requests = [{'requested_model': model, 'observed_model': model,
                         'listing_sha256': listing, 'prompt_sha256': digest,
                         'tool_result_count': 0, 'reserved_tokens': 100, 'usage_tokens': 50}]
            if skills:
                requests.append({'requested_model': model, 'observed_model': model,
                                 'listing_sha256': None, 'prompt_sha256': None,
                                 'tool_result_count': 1, 'reserved_tokens': 100, 'usage_tokens': 50})
            cases.append({'prompt_sha256': digest, 'expected': row['expected'], 'trial': 1,
                          'terminal': 'stop', 'completed_skills': skills, 'requests': requests})
        self.native = {'kind': 'opencode-native-evidence', 'schema': 1, 'source': 'attended',
                       'opencode': 'opencode v2.3.2', 'model': model,
                       'provider': self.simulation['run']['provider'],
                       'endpoint_sha256': self.simulation['provenance']['endpoint_sha256'],
                       'prompt_set_sha256': self.ph, 'simulation_sha256': self.sh,
                       'repeats': 1, 'limits': {'requests_per_case': 6, 'run_tokens': 50000,
                       'day_tokens': 80000, 'prior_day_tokens': 0}, 'cases': cases}

    def compare(self):
        return comparator.compare(self.prompts, self.simulation, self.native,
                                  prompt_set_sha256=self.ph, simulation_sha256=self.sh)

    def test_complete_coverage_and_accounting(self):
        report = self.compare()
        self.assertEqual(report['coverage']['conclusive'], 12)
        self.assertEqual(report['agreement']['compared'], 12)
        self.assertEqual(report['accounting']['requests'], 20)
        self.assertEqual(report['accounting']['charged_tokens'], 2000)
        self.assertNotIn(self.prompts['prompts'][0]['text'], json.dumps(report))

    def test_openrouter_cases_require_the_same_observed_backend(self):
        proof = {'backend_slug': 'meta', 'backend_name': 'Meta'}
        self.simulation['run']['provider'] = self.native['provider'] = 'openrouter'
        self.simulation['provenance']['endpoint_sha256'] = self.native['endpoint_sha256'] = OPENROUTER_ENDPOINT_SHA256
        with self.assertRaises(run.FidelityError):
            self.compare()
        self.simulation['provenance']['openrouter_route'] = self.native['openrouter_route'] = proof
        for case in self.native['cases']:
            for request in case['requests']:
                request['observed_backend'] = 'Meta'
        self.native['cases'][0]['requests'][0]['observed_backend'] = 'Other Backend'
        self.native['cases'][1]['requests'][0].pop('observed_backend')
        report = self.compare()
        self.assertEqual(report['coverage']['conclusive'], 10)
        self.assertIn('backend-mismatch-or-unavailable', report['cases'][0]['reasons'])
        self.assertEqual(report['simulation']['openrouter_route'], proof)

    def test_missing_duplicate_and_invalid_provenance_rejected(self):
        for mutate in (
            lambda: self.native['cases'].pop(),
            lambda: self.native['cases'].__setitem__(1, copy.deepcopy(self.native['cases'][0])),
            lambda: self.native.__setitem__('source', 'loopback-stub'),
            lambda: self.native.__setitem__('endpoint_sha256', 'c' * 64),
            lambda: self.native.__setitem__('provider', 'other'),
            lambda: self.simulation.__setitem__('status', None),
        ):
            with self.subTest(mutate=mutate):
                self.setUp()
                mutate()
                with self.assertRaises(run.FidelityError):
                    self.compare()

    def test_unknown_incomplete_and_followup_are_inconclusive(self):
        case = self.native['cases'][0]
        case['requests'][0]['observed_model'] = None
        self.native['cases'][1]['terminal'] = 'incomplete'
        self.native['cases'][2]['requests'][0]['usage_tokens'] = None
        self.native['cases'][3]['requests'] = self.native['cases'][3]['requests'][:1]
        report = self.compare()
        self.assertEqual(report['coverage']['inconclusive'], 4)
        self.assertEqual(report['agreement']['compared'], 8)

    def test_multiple_first_skill_and_conservative_accounting(self):
        case = self.native['cases'][0]
        case['completed_skills'].append(case['completed_skills'][0])
        case['requests'][1]['tool_result_count'] = 2
        case['requests'][0]['usage_tokens'] = 150
        report = self.compare()
        self.assertTrue(report['cases'][0]['multiple'])
        self.assertEqual(report['cases'][0]['actual'], case['expected'])
        self.assertEqual(report['accounting']['charged_tokens'], 2050)
        self.native['limits']['run_tokens'] = 2049
        with self.assertRaises(run.FidelityError):
            self.compare()

    def test_wrong_listing_and_all_inconclusive_have_no_rate(self):
        for case in self.native['cases']:
            case['requests'][0]['listing_sha256'] = 'd' * 64
        report = self.compare()
        self.assertEqual(report['coverage']['conclusive'], 0)
        self.assertIsNone(report['agreement']['rate'])

    def test_repeated_trials_require_every_pair(self):
        self.native['repeats'] = 2
        second = copy.deepcopy(self.native['cases'])
        for case in second:
            case['trial'] = 2
        self.native['cases'].extend(second)
        self.assertEqual(self.compare()['coverage']['conclusive'], 24)
        self.native['cases'][-1]['trial'] = 1
        with self.assertRaises(run.FidelityError):
            self.compare()

    def test_day_cap_and_empty_case(self):
        self.native['limits']['prior_day_tokens'] = 78001
        with self.assertRaises(run.FidelityError):
            self.compare()
        self.native['limits']['prior_day_tokens'] = 0
        case = self.native['cases'][0]
        case['requests'] = []
        case['terminal'] = 'incomplete'
        self.assertEqual(self.compare()['cases'][0]['status'], 'inconclusive')
        case['terminal'] = 'stop'
        with self.assertRaises(run.FidelityError):
            self.compare()

    def test_simulation_reservation_counts_against_combined_run_limit(self):
        self.native['limits'].update(run_tokens=2020, prior_run_tokens=20, prior_day_tokens=30)
        report = self.compare()
        self.assertEqual(report['accounting']['prior_run_tokens'], 20)
        self.native['limits']['run_tokens'] = 2019
        with self.assertRaises(run.FidelityError):
            self.compare()
        self.native['limits'].update(run_tokens=2020, prior_day_tokens=19)
        with self.assertRaises(run.FidelityError):
            self.compare()

    def test_tool_result_order_and_simulation_choice_are_checked(self):
        case = self.native['cases'][0]
        case['requests'].append(dict(case['requests'][1], tool_result_count=0))
        self.assertIn('missing-or-unexpected-tool-results', self.compare()['cases'][0]['reasons'])
        self.simulation['prompts'][0]['choices'] = {'unlisted-skill': self.simulation['repeats']}
        with self.assertRaises(run.FidelityError):
            self.compare()

    def test_cli_hashes_input_files_and_refuses_loopback_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / f'{label}.json' for label in ('prompts', 'simulation', 'native')]
            for path, payload, key in zip(paths, (self.prompts, self.simulation),
                                          ('prompt_set_sha256', 'simulation_sha256')):
                content = json.dumps(payload).encode()
                path.write_bytes(content)
                self.native[key] = hashlib.sha256(content).hexdigest()
            paths[2].write_text(json.dumps(self.native), encoding='utf-8')
            argv = [sys.executable, '-m', 'tools.ai_fidelity.opencode_compare',
                    '--prompt-set', str(paths[0]), '--simulation', str(paths[1]), '--native', str(paths[2])]
            result = subprocess.run(argv, capture_output=True, check=True, timeout=20)
            self.assertEqual(json.loads(result.stdout)['agreement']['compared'], 12)
            self.native['source'] = 'loopback-stub'
            paths[2].write_text(json.dumps(self.native), encoding='utf-8')
            result = subprocess.run(argv, capture_output=True, check=False, timeout=20)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b'')
            self.assertNotIn(b'Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
