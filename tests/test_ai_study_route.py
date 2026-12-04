"""Private study route exercises the real saved-prompt simulator without egress."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from skillsmgr import ai, ai_skills, ai_transport
from skillsmgr.ai_study import (OPENROUTER_BASE, OpenRouterStudyBudget, OpenRouterStudyRoute,
                                study_route)


class StudyRouteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.route = OpenRouterStudyRoute('deepseek/deepseek-v4.1-flash', 'test-provider', 'Test Provider')
        self.config = {'provider': 'openrouter', 'kind': 'openai', 'label': 'OpenRouter',
                       'model': self.route.model, 'base_url': OPENROUTER_BASE, 'key': 'test',
                       'json_mode': False, 'max_tokens_field': 'max_tokens', 'local': False,
                       'max_run_tokens': 100000, 'max_day_tokens': 200000}
        self.listing = {'scope': 'opencode', 'entries': [{'name': 'demo', 'description': 'demo'}],
                        'hidden': 0, 'over_cap': False}
        ai_skills.save_prompt_set(self.path, {'scope': 'opencode', 'prompts': [
            {'text': 'use demo', 'expected': 'demo'}]})
        self.payload = {'scope': 'opencode', 'saved': True, 'repeats': 1, 'compare_previous': False}
        for patcher in (mock.patch.object(ai, 'resolve_config', return_value=self.config.copy()),
                        mock.patch.object(ai_skills, 'build_listing', return_value=self.listing.copy())):
            patcher.start()
            self.addCleanup(patcher.stop)

    def response(self):
        return {'model': self.route.model, 'provider': self.route.backend_name,
                'usage': {'prompt_tokens': 17, 'completion_tokens': 3},
                'choices': [{'message': {'content': json.dumps({'answers': [
                    {'id': 'p1', 'skill': 'demo'}]})}, 'finish_reason': 'stop'}]}

    def budget(self, *, estimator=lambda _: 20, run_tokens=50000, day_tokens=80000):
        budget = OpenRouterStudyBudget(self.route, estimate_input=estimator, prior_day_tokens=0,
                                       run_tokens=run_tokens, day_tokens=day_tokens)
        budget.start_simulation()
        return budget

    def run_study(self, payload=None, preflight=lambda result: None, budget=None):
        with study_route(self.route, budget=budget or self.budget()):
            return ai_skills.trigger_test(self.path, payload or self.payload, preflight=preflight)

    def test_real_saved_run_and_estimate_capture_route(self):
        with mock.patch.object(ai_transport, 'post_once', return_value=self.response()) as post, \
             mock.patch.object(ai_transport, '_post', side_effect=AssertionError('unexpected retry transport')):
            preview = self.run_study({**self.payload, 'estimate': True})
            result = self.run_study()
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[0], OPENROUTER_BASE + '/chat/completions')
        self.assertEqual(post.call_args.args[2]['provider'], self.route.preferences())
        self.assertEqual(result['provenance']['openrouter_route'], self.route.provenance())
        self.assertEqual(preview['provenance'], result['provenance'])
        self.assertEqual((result['run']['input_tokens'], result['run']['output_tokens']), (17, 3))
        self.assertTrue(result['run_id'])
        self.assertEqual(result['status'], 'complete')

    def test_wrong_destination_scope_prompts_and_missing_preflight_never_send(self):
        with mock.patch.object(ai_transport, 'post_once') as post:
            for payload in ({**self.payload, 'scope': 'claude-code'},
                            {**self.payload, 'saved': False, 'prompts': ['x']},
                            {**self.payload, 'generate_for': ['demo']}):
                with self.subTest(payload=payload), self.assertRaises(ai.AiError):
                    self.run_study(payload)
            with self.assertRaises(ai.AiError):
                self.run_study(preflight=None)
            for field, value in (('model', 'wrong'), ('provider', 'openai'),
                                 ('base_url', 'https://example.invalid/v1')):
                with self.subTest(field=field), mock.patch.object(ai, 'resolve_config',
                        return_value={**self.config, field: value}), self.assertRaises(ai.AiError):
                    self.run_study()
            post.assert_not_called()

    def test_response_mismatch_is_accounted_and_no_completed_run(self):
        for field, value in (('model', 'wrong'), ('provider', 'Wrong Provider')):
            with self.subTest(field=field), mock.patch.object(ai_transport, 'post_once',
                    return_value={**self.response(), field: value}), self.assertRaises(ai.AiError):
                self.run_study()
        rows = [json.loads(line) for line in (self.path / 'ai' / 'usage.jsonl').read_text().splitlines()]
        self.assertEqual([(r['input_tokens'], r['output_tokens']) for r in rows], [(17, 3), (17, 3)])
        self.assertEqual(ai_skills.list_runs(self.path), [])

    def test_invalid_usage_and_transient_do_not_retry(self):
        for usage in ({}, {'prompt_tokens': -1, 'completion_tokens': 2},
                      {'prompt_tokens': True, 'completion_tokens': 2}):
            with self.subTest(usage=usage), mock.patch.object(ai_transport, 'post_once',
                    return_value={**self.response(), 'usage': usage}), self.assertRaises(ai.AiError):
                self.run_study()
        with mock.patch.object(ai_transport, 'post_once', side_effect=ai_transport.Transient(ai.AiError('offline'))) as post:
            with self.assertRaises(ai.AiError):
                self.run_study()
            self.assertEqual(post.call_count, 1)

    def test_serialized_payload_and_full_output_cap_are_reserved(self):
        seen = []
        budget = self.budget(estimator=lambda payload: seen.append(payload) or 42)
        with mock.patch.object(ai_transport, 'post_once', return_value=self.response()) as post:
            self.run_study(budget=budget)
        body = post.call_args.args[2]
        self.assertEqual(seen, [json.dumps(body).encode('utf-8')])
        self.assertEqual(budget.charged_tokens, 42 + body[self.config['max_tokens_field']])

    def test_shared_budget_denies_before_provider_and_missing_budget_fails_closed(self):
        budget = self.budget(run_tokens=1)
        with mock.patch.object(ai_transport, 'post_once') as post:
            with self.assertRaises(ai.AiError):
                self.run_study(budget=budget)
            with study_route(self.route):
                with self.assertRaises(ai.AiError):
                    ai_skills.trigger_test(self.path, self.payload, preflight=lambda result: None)
                preview = ai_skills.trigger_test(self.path, {**self.payload, 'estimate': True},
                                                 preflight=lambda result: None)
            self.assertIsNotNone(preview)
            post.assert_not_called()

    def test_product_limits_bound_shared_budget_before_sending(self):
        for field, limit in (('max_run_tokens', 49999), ('max_day_tokens', 79999)):
            with self.subTest(field=field), mock.patch.object(ai, 'resolve_config',
                    return_value={**self.config, field: limit}), mock.patch.object(ai_transport, 'post_once') as post:
                with self.assertRaises(ai.AiError):
                    self.run_study()
                preview = self.run_study({**self.payload, 'estimate': True})
                self.assertIsNotNone(preview)
                post.assert_not_called()

    def test_malformed_response_is_clean_and_key_mismatch_never_sends(self):
        with mock.patch.object(ai_transport, 'post_once', return_value=[]) as post:
            with self.assertRaises(ai.AiError):
                self.run_study()
            self.assertEqual(post.call_count, 1)
        budget = self.budget()
        budget.check_key('another-key', bind=True)
        with mock.patch.object(ai_transport, 'post_once') as post:
            with self.assertRaises(ai.AiError):
                self.run_study(budget=budget)
            post.assert_not_called()

    def test_bad_route_charges_known_usage_before_clean_error(self):
        budget = self.budget()
        with mock.patch.object(ai_transport, 'post_once', return_value={**self.response(), 'provider': 'Wrong'}):
            with self.assertRaises(ai.AiError):
                self.run_study(budget=budget)
        self.assertGreaterEqual(budget.charged_tokens, 20)
        rows = [json.loads(line) for line in (self.path / 'ai' / 'usage.jsonl').read_text().splitlines()]
        self.assertEqual((rows[-1]['input_tokens'], rows[-1]['output_tokens']), (17, 3))

    def test_input_underestimate_stops_later_sends(self):
        budget = self.budget(estimator=lambda _: 16)
        with mock.patch.object(ai_transport, 'post_once', return_value=self.response()) as post:
            with self.assertRaises(ai.AiError):
                self.run_study(budget=budget)
            charged = budget.charged_tokens
            self.assertGreater(charged, 20)
            with self.assertRaises(ai.AiError):
                self.run_study(budget=budget)
            self.assertEqual(budget.charged_tokens, charged)
            self.assertEqual(post.call_count, 1)

    def test_caps_and_ordinary_request_body(self):
        with study_route(self.route):
            run = ai.AiRun(self.path, 'trigger-test', estimate_only=True)
            self.assertEqual((run.config['max_run_tokens'], run.config['max_day_tokens']), (50000, 80000))
            with self.assertRaises(ai.AiError):
                ai.AiRun(self.path, 'another-feature')
        self.assertNotIn('provider', ai_transport.openai_body(self.config, 'system', 'user', 100, ''))


if __name__ == '__main__':
    unittest.main()
