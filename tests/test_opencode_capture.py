"""Capture admission is exercised with a fake transport, never a network."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest
from unittest.mock import patch

from tools.ai_fidelity.opencode_capture import CaptureBudget
from tools.ai_fidelity.opencode_evidence import listing_fingerprint
from tools.ai_fidelity.run import FidelityError


MODEL = 'provider/model'
PROMPT = 'synthetic prompt'
PH = hashlib.sha256(PROMPT.encode()).hexdigest()
LH = listing_fingerprint([{'name': 'fixture', 'description': 'Synthetic'}])
LISTING = ('<available_skills><skill><id>fixture</id><name>fixture</name>'
           '<description>Synthetic</description></skill></available_skills>')


def request(tools=False):
    result = {'model': MODEL, 'stream': True,
              'messages': [{'role': 'system', 'content': LISTING}, {'role': 'user', 'content': PROMPT}]}
    if tools:
        result['tools'] = [{'function': {'name': 'skill'}}]
    return result


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.budget = CaptureBudget(MODEL, run_tokens=2000, day_tokens=3000, output_tokens=100)
        self.sent = []

    def exchange(self, req, *, key='case', estimate=lambda _: 50, send=None, ph=PH, lh=LH):
        def transport(payload):
            self.sent.append(json.loads(payload))
            return b'wire'
        with patch('tools.ai_fidelity.opencode_wire.observe_response', return_value={
                'observed_model': MODEL, 'usage_tokens': 90, 'completion_tokens': 40}):
            return self.budget.exchange(key, req, prompt_sha256=ph, listing_sha256=lh,
                                        estimate_input=estimate, send=send or transport)

    def test_bootstrap_is_counted_and_payload_constrained(self):
        self.exchange(request())
        self.exchange({**request(True), 'max_completion_tokens': 200})
        self.assertEqual(self.sent[0]['max_tokens'], 100)
        self.assertEqual(self.sent[1]['max_completion_tokens'], 100)
        self.assertEqual(self.sent[1]['stream_options'], {'include_usage': True})
        rows = self.budget.records('case')
        self.assertEqual([r['reserved_tokens'] for r in rows], [150, 150])
        self.assertIsNone(rows[0]['listing_sha256'])
        self.assertEqual(rows[1]['prompt_sha256'], PH)
        self.assertNotIn(PROMPT, json.dumps(rows))
        rows[0]['usage_tokens'] = 999
        self.assertEqual(self.budget.records('case')[0]['usage_tokens'], 90)

    def test_refusal_never_sends(self):
        for alteration in ({'model': 'wrong'}, {'stream': False}, {'n': True},
                           {'max_tokens': 0}, {'max_tokens': 2, 'max_completion_tokens': 2},
                           {'stream_options': {'include_usage': False}}, {'modalities': ['audio']}):
            with self.subTest(alteration=alteration), self.assertRaises(FidelityError):
                self.exchange({**request(), **alteration})
        with self.assertRaises(FidelityError):
            self.exchange(request(True), ph='a' * 64)
        with self.assertRaises(FidelityError):
            self.exchange(request(), estimate=lambda _: 1950)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.budget.records('case'), [])

    def test_tool_result_requires_prior_matching_request(self):
        req = request(True)
        req['messages'].append({'role': 'tool', 'content': 'body'})
        with self.assertRaises(FidelityError):
            self.exchange(req)
        self.exchange(request(True))
        self.exchange(req)
        self.assertEqual(self.budget.records('case')[-1]['tool_result_count'], 1)
        with self.assertRaises(FidelityError):
            self.exchange(request(True))

    def test_bad_response_fails_closed_and_retains_attempt(self):
        for response in ({'observed_model': 'other', 'usage_tokens': 90},
                         {'observed_model': MODEL, 'usage_tokens': None},
                         {'observed_model': MODEL, 'usage_tokens': 151},
                         {'observed_model': MODEL, 'usage_tokens': 120, 'completion_tokens': 101}):
            with self.subTest(response=response):
                budget = CaptureBudget(MODEL, output_tokens=100)
                sends = []
                with patch('tools.ai_fidelity.opencode_wire.observe_response', return_value=response):
                    with self.assertRaises(FidelityError):
                        budget.exchange('a', request(), prompt_sha256=PH, listing_sha256=LH,
                                        estimate_input=lambda _: 50, send=lambda x: sends.append(x) or b'x')
                    with self.assertRaises(FidelityError):
                        budget.exchange('b', request(), prompt_sha256=PH, listing_sha256=LH,
                                        estimate_input=lambda _: 50, send=lambda x: sends.append(x) or b'x')
                self.assertEqual(len(sends), 1)
                self.assertEqual(budget.records('a')[0]['usage_tokens'], response['usage_tokens'])

    def test_expected_backend_is_required_and_mismatch_retains_evidence(self):
        for observed in ('Provider', 'Other', None):
            with self.subTest(observed=observed):
                self.budget = CaptureBudget(MODEL, output_tokens=100, expected_backend='Provider')
                response = {'observed_model': MODEL, 'usage_tokens': 90, 'completion_tokens': 40}
                if observed is not None:
                    response['observed_backend'] = observed
                sends = []
                with patch('tools.ai_fidelity.opencode_wire.observe_response', return_value=response):
                    args = dict(prompt_sha256=PH, listing_sha256=LH, estimate_input=lambda _: 50,
                                send=lambda x: sends.append(x) or b'wire')
                    if observed == 'Provider':
                        self.budget.exchange('case', request(), **args)
                    else:
                        with self.assertRaises(FidelityError):
                            self.budget.exchange('case', request(), **args)
                        with self.assertRaises(FidelityError):
                            self.budget.exchange('other', request(), **args)
                    row = self.budget.records('case')[0]
                    self.assertEqual((row['observed_backend'], row['observed_model'], row['usage_tokens']),
                                     (observed, MODEL, 90))
                    self.assertEqual(len(sends), 1)

    def test_invalid_expected_backend_is_rejected(self):
        for backend in ('', ' bad', 'é', 1):
            with self.subTest(backend=backend), self.assertRaises(FidelityError):
                CaptureBudget(MODEL, expected_backend=backend)

    def test_request_and_day_caps_refuse_before_transport(self):
        self.budget = CaptureBudget(MODEL, requests_per_case=1, run_tokens=1000,
                                    day_tokens=200, prior_day_tokens=50, output_tokens=100)
        self.exchange(request())
        with self.assertRaises(FidelityError):
            self.exchange(request())
        with self.assertRaises(FidelityError):
            self.exchange(request(), key='second')
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.budget.records('second'), [])

    def test_refuses_changing_case_identity(self):
        self.exchange(request(True))
        with self.assertRaises(FidelityError):
            self.exchange(request(), ph='a' * 64)
        self.assertEqual(len(self.sent), 1)

    def test_concurrent_cases_cannot_spend_the_same_reservation(self):
        self.budget = CaptureBudget(MODEL, run_tokens=150, day_tokens=300, output_tokens=100)
        ready = Barrier(2, timeout=5)

        def attempt(key):
            ready.wait()
            try:
                self.budget.exchange(key, request(), prompt_sha256=PH, listing_sha256=LH,
                                     estimate_input=lambda _: 50, send=lambda body: self.sent.append(body) or b'wire')
                return True
            except FidelityError:
                return False

        with patch('tools.ai_fidelity.opencode_wire.observe_response', return_value={
            'observed_model': MODEL, 'usage_tokens': 90, 'completion_tokens': 40,
        }), ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ('first', 'second')))
        self.assertCountEqual(results, [True, False])
        self.assertEqual(len(self.sent), 1)

    def test_transport_failure_closes_all_cases(self):
        def fail(_):
            raise OSError('sensitive transport detail')
        with self.assertRaises(FidelityError) as caught:
            self.exchange(request(), send=fail)
        self.assertNotIn('sensitive', str(caught.exception))
        with self.assertRaises(FidelityError):
            self.exchange(request(), key='other')
        self.assertEqual(len(self.budget.records('case')), 1)
        self.assertEqual(self.sent, [])


if __name__ == '__main__':
    unittest.main()
