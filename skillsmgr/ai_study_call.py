"""Holds one AI run to the OpenRouter study's route and shared budget (``ai_study``)."""
from __future__ import annotations

import json

from . import ai_transport
from .ai_errors import AiError
from .ai_study import (MAX_DAY_TOKENS, MAX_RUN_TOKENS, OPENROUTER_BASE, StudyBudgetError,
                       active_study_budget, active_study_route)


class StudyGuard:
    """The study that was active when a run started; does nothing when there was none."""

    def __init__(self):
        self._route = active_study_route()
        self._budget = active_study_budget()

    def config(self, config: dict, feature: str) -> dict:
        route = self._route
        if route is None:
            return config
        if (feature != 'trigger-test' or config['provider'] != 'openrouter' or config['kind'] != 'openai'
                or config['model'] != route.model or config['base_url'] != OPENROUTER_BASE):
            raise AiError('the study requires its selected OpenRouter model and endpoint', 'ai-input')
        return {**config, 'quirks': ('thinks',),
                'max_run_tokens': min(config['max_run_tokens'], MAX_RUN_TOKENS),
                'max_day_tokens': min(config['max_day_tokens'], MAX_DAY_TOKENS)}

    def check(self, config: dict, *, estimate_only: bool) -> None:
        if active_study_route() != self._route or active_study_budget() is not self._budget:
            raise AiError('the study route or budget changed during the run', 'ai-input')
        if self._route is not None and not estimate_only:
            self._check_budget(config)

    def _check_budget(self, config: dict) -> None:
        if self._budget is None or self._budget.route != self._route:
            raise AiError('the study requires its shared budget', 'ai-budget', 409)
        if (self._budget.run_tokens > config['max_run_tokens']
                or self._budget.day_tokens > config['max_day_tokens']):
            raise AiError('the shared study budget exceeds configured limits', 'ai-budget', 409)

    def call(self, config: dict, system: str, user: str, max_output: int, prefix: str) -> tuple[str, dict]:
        if self._route is None:
            return ai_transport.call(config, system, user, max_output, prefix)
        self._check_budget(config)
        body = {**ai_transport.openai_body(config, system, user, max_output, prefix),
                'provider': self._route.preferences()}
        output_cap = body[config['max_tokens_field']]
        try:
            self._budget.check_key(config['key'], bind=True)
            estimate = self._budget.estimate_input(json.dumps(body).encode('utf-8'))
            with self._budget.reserve('simulation', estimate, output_cap) as settle:
                data = self._post(config, body)
                text, usage, verified = self._response(data, config, output_cap)
                total = _known_total(usage)
                verified = verified and total is not None and usage['input_tokens'] <= estimate
                if not (settle(total, verified=verified) and verified):
                    usage['error'] = AiError('the study provider response did not verify the requested '
                                             'route and usage', 'ai-provider', 502)
                return text, usage
        except StudyBudgetError:
            raise AiError('the shared study budget refused the request', 'ai-budget', 409) from None

    @staticmethod
    def _post(config: dict, body: dict) -> dict:
        """One attempt: a retry would spend outside the reservation."""
        headers = {'Authorization': 'Bearer ' + config['key']}
        try:
            return ai_transport.post_once(config['base_url'] + '/chat/completions', headers, body,
                                          ai_transport.REQUEST_TIMEOUT)
        except ai_transport.Transient as exc:
            raise exc.error from None

    def _response(self, data, config: dict, output_cap: int) -> tuple[str, dict, bool]:
        """``(text, usage, whether the answer came from the requested route)``."""
        raw = data.get('usage') if isinstance(data, dict) else None
        raw_usage = raw if isinstance(raw, dict) else {}
        usage = ai_transport.openai_usage(raw_usage)
        total = _known_total(usage)
        if total is None:
            return '', ai_transport.openai_usage({}), False
        reported = raw_usage.get('total_tokens', total)
        if (data.get('model') != self._route.model or data.get('provider') != self._route.backend_name
                or usage['output_tokens'] > output_cap or type(reported) is not int or reported != total):
            return '', usage, False
        try:
            text, truncated, thought_out = ai_transport.openai_text(data, config)
        except AiError:
            return '', usage, False
        return text, {**usage, 'truncated': truncated, 'thought_out': thought_out}, True


def _known_total(usage: dict) -> int | None:
    counts = (usage['input_tokens'], usage['output_tokens'])
    return sum(counts) if all(type(count) is int and count >= 0 for count in counts) else None
