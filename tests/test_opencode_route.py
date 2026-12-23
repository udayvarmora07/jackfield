"""Paired route wiring uses the real simulator with both HTTP boundaries mocked."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sneck import ai, ai_skills, ai_transport
from sneck.ai_study import OPENROUTER_BASE, OpenRouterStudyBudget, OpenRouterStudyRoute
from tools.ai_fidelity import opencode_route
from tools.ai_fidelity.run import FidelityError


class RoutedStudyTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.cases, self.listing = opencode_route._fixture()
        self.route = OpenRouterStudyRoute('deepseek/deepseek-v4.1-flash', 'test-backend/variant', 'Fixture Backend')
        self.input_estimate = 30
        self.budget = OpenRouterStudyBudget(self.route, estimate_input=lambda _: self.input_estimate,
                                          prior_day_tokens=14)
        self.config = {'provider': 'openrouter', 'kind': 'openai', 'label': 'OpenRouter',
                       'model': self.route.model, 'base_url': OPENROUTER_BASE, 'key': 'fixture',
                       'json_mode': False, 'max_tokens_field': 'max_tokens', 'local': False,
                       'max_run_tokens': 50_000, 'max_day_tokens': 80_000}
        for patcher in (patch.object(ai, 'resolve_config', side_effect=lambda _: self.config.copy()),
                        patch.object(ai_skills, 'build_listing', return_value={
                            'scope': 'opencode', 'entries': self.listing, 'hidden': 0, 'over_cap': [],
                        })):
            patcher.start()
            self.addCleanup(patcher.stop)
        ai_skills.save_prompt_set(self.data, {'scope': 'opencode', 'prompts': [
            {'text': prompt, 'expected': expected} for prompt, expected in self.cases]})

    def _pointer(self, run):
        return self.data / 'ai/runs' / (run['run_id'] + '.json')

    def simulate(self, *args):
        answers = [{'id': f'p{index}', 'skill': None} for index in range(1, len(self.cases) + 1)]
        return {'model': self.route.model, 'provider': self.route.backend_name,
                'choices': [{'message': {'content': json.dumps({'answers': answers})}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 4, 'completion_tokens': 3, 'total_tokens': 7}}

    def test_complete_saved_simulation_feeds_guarded_transport(self):
        with patch.object(ai_transport, 'post_once', side_effect=self.simulate) as simulated:
            preview = opencode_route.route_simulation(self.data, self.route, repeats=1)
            simulated.assert_not_called()
            with self.assertRaises(FidelityError):
                opencode_route.route_simulation(self.data, self.route, estimate=False)
            run = opencode_route.route_simulation(self.data, self.route, estimate=False,
                                                  maintainer_present=True, budget=self.budget, repeats=1)
        self.assertEqual(run['status'], 'complete')
        self.assertEqual(preview['provenance'], run['provenance'])
        self.assertEqual(simulated.call_count, 2)
        self.assertTrue(all(entry.args[2]['provider'] == self.route.preferences() for entry in simulated.call_args_list))
        self.assertGreater(simulated.call_args.args[2]['max_tokens'], ai_transport.THINKING_HEADROOM)
        simulation_charge = sum(self.input_estimate + entry.args[2]['max_tokens']
                                for entry in simulated.call_args_list)
        self.assertEqual(self.budget.charged_tokens, simulation_charge)

        prompts = self.data / 'ai/prompt-sets/opencode.json'
        with self.assertRaises(FidelityError):
            opencode_route.RoutedCapture(prompts, self._pointer(run), api_key='fixture', budget=self.budget,
                                        output_tokens=16)
        altered = self.data / 'altered.json'
        altered.write_bytes(self._pointer(run).read_bytes() + b'\n')
        for path, key in ((altered, 'fixture'), (self._pointer(run), 'other-fixture')):
            with self.subTest(path=path, key=key), self.assertRaises(FidelityError):
                opencode_route.RoutedCapture(prompts, path, api_key=key, budget=self.budget,
                                            output_tokens=16, maintainer_present=True)
        capture = opencode_route.RoutedCapture(prompts, self._pointer(run), api_key='fixture', budget=self.budget,
                                              output_tokens=16, maintainer_present=True)
        self.assertEqual(capture.limits['prior_run_tokens'], simulation_charge)
        self.assertEqual(capture.limits['prior_day_tokens'], 14 + simulation_charge)
        with self.assertRaises(FidelityError):
            opencode_route.RoutedCapture(prompts, self._pointer(run), api_key='fixture', budget=self.budget,
                                        output_tokens=16, maintainer_present=True)
        listing = '<available_skills>' + ''.join(
            f"<skill><id>{x['name']}</id><name>{x['name']}</name><description>{x['description']}</description></skill>"
            for x in self.listing) + '</available_skills>'
        request = {'model': self.route.model, 'stream': True, 'tools': [{'function': {'name': 'skill'}}],
                   'messages': [{'role': 'system', 'content': listing}, {'role': 'user', 'content': self.cases[0][0]}]}
        frame = {'object': 'chat.completion.chunk', 'model': self.route.model, 'provider': self.route.backend_name,
                 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}],
                 'usage': {'prompt_tokens': 4, 'completion_tokens': 3, 'total_tokens': 7}}
        response = b'data: ' + json.dumps(frame).encode() + b'\n\ndata: [DONE]\n\n'
        with patch.object(opencode_route.opencode_transport, 'send_openrouter', return_value=response) as sent:
            with self.assertRaises(FidelityError):
                capture.exchange(1, 1, {**request, 'route': 'fallback'})
            with self.assertRaises(FidelityError):
                capture.exchange(2, 1, request)
            self.input_estimate = self.budget.run_tokens - simulation_charge - 15
            with self.assertRaises(FidelityError):
                capture.exchange(1, 1, request)
            self.assertEqual(capture.records(1, 1), [])
            sent.assert_not_called()
            self.input_estimate = 30
            self.assertEqual(capture.exchange(1, 1, request), response)
        wire = json.loads(sent.call_args.args[0])
        self.assertEqual(wire['max_tokens'], 16)
        self.assertEqual(wire['provider'], self.route.preferences())
        self.assertNotIn('api_key', wire)
        record, = capture.records(1, 1)
        self.assertEqual((record['observed_backend'], record['usage_tokens']), (self.route.backend_name, 7))
        self.assertEqual(self.budget.charged_tokens, simulation_charge + 46)
        frame['usage'] = {'prompt_tokens': 31, 'completion_tokens': 3, 'total_tokens': 34}
        underestimated = b'data: ' + json.dumps(frame).encode() + b'\n\ndata: [DONE]\n\n'
        with patch.object(opencode_route.opencode_transport, 'send_openrouter', return_value=underestimated) as sent:
            for _ in range(2):
                with self.assertRaises(FidelityError):
                    capture.exchange(1, 1, request)
            self.assertEqual(sent.call_count, 1)
        self.assertEqual(capture.records(1, 1)[1]['usage_tokens'], 34)
        self.assertEqual(self.budget.charged_tokens, simulation_charge + 92)

    def test_simulation_preflight_refuses_different_saved_inputs(self):
        ai_skills.save_prompt_set(self.data, {'scope': 'opencode', 'prompts': [
            {'text': 'not in the archived fixture', 'expected': None}]})
        with patch.object(ai_transport, 'post_once') as post, self.assertRaises(FidelityError):
            opencode_route.route_simulation(self.data, self.route, estimate=False, budget=self.budget,
                                             maintainer_present=True)
        post.assert_not_called()
        self.assertEqual(self.budget.charged_tokens, 0)


if __name__ == '__main__':
    unittest.main()
