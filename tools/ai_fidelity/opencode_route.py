"""Bind the saved simulator and guarded development capture to one OpenRouter route."""

import hashlib

from skillsmgr import ai_runs, ai_skills, ai_trigger_evidence
from skillsmgr.ai_study import (OPENROUTER_ENDPOINT_SHA256, OpenRouterStudyBudget,
                               StudyBudgetError, route_from_provenance, study_route)

from . import opencode_transport, run as fidelity
from .opencode_capture import CaptureBudget
from .opencode_probe import _STUDY, _load_replay


def _fixture():
    cases, skills, _ = _load_replay(_STUDY)
    return ([(case['text'], case['expected']) for case in cases],
            [{'name': skill.name, 'description': skill.description} for skill in skills])


def route_simulation(data_dir, route, *, estimate=True, maintainer_present=False, budget=None,
                     repeats=3, seed=20261117):
    """Use the product simulator and its preflight on the checked study fixture."""
    if type(estimate) is not bool or (not estimate and maintainer_present is not True):
        raise fidelity.FidelityError('an attended simulation requires maintainer presence')
    if not estimate and (not isinstance(budget, OpenRouterStudyBudget) or budget.route != route):
        raise fidelity.FidelityError('an attended simulation needs its shared study budget')
    cases, listing = _fixture()

    def preflight(plan):
        provenance = plan['provenance']
        if (plan['listing_snapshot'] != listing
                or provenance['prompt_sha256'] != ai_trigger_evidence.fingerprint(cases)
                or provenance['endpoint_sha256'] != OPENROUTER_ENDPOINT_SHA256
                or provenance['openrouter_route'] != route.provenance()):
            raise fidelity.FidelityError('simulation inputs differ from the checked study fixture')

    payload = {
        'scope': 'opencode', 'saved': True, 'strict_saved': True, 'estimate': estimate,
        'repeats': repeats, 'seed': seed, 'compare_previous': False,
    }
    if estimate:
        with study_route(route):
            return ai_skills.trigger_test(data_dir, payload, preflight=preflight)
    try:
        budget.start_simulation()
    except StudyBudgetError:
        raise fidelity.FidelityError('study simulation could not start') from None
    sealed = False
    try:
        with study_route(route, budget=budget):
            result = ai_skills.trigger_test(data_dir, payload, preflight=preflight)
        if result.get('status') != 'complete':
            raise fidelity.FidelityError('study simulation did not produce a complete saved result')
        run_id = result['run_id']
        saved, digest = fidelity.read_json(ai_runs.runs_dir(data_dir) / f'{run_id}.json')
        if saved != {k: v for k, v in result.items() if k != 'run_id'}:
            raise fidelity.FidelityError('saved study simulation changed before capture')
        budget.finish_simulation(digest)
        sealed = True
        return result
    except StudyBudgetError:
        raise fidelity.FidelityError('study simulation budget could not be verified') from None
    finally:
        if not sealed:
            budget.abort()


class RoutedCapture:
    """One native capture budget bound to a completed pinned simulation."""

    def __init__(self, prompt_set_path, simulation_path, *, api_key, budget,
                 output_tokens, repeats=1, maintainer_present=False):
        if (maintainer_present is not True or not isinstance(budget, OpenRouterStudyBudget)
                or type(repeats) is not int or not 1 <= repeats <= 5
                or type(output_tokens) is not int or not 1 <= output_tokens <= 50000):
            raise fidelity.FidelityError('an attended capture requires maintainer presence and the shared study budget')
        prompt_set, self.prompt_set_sha256 = fidelity.read_json(prompt_set_path)
        simulation, self.simulation_sha256 = fidelity.read_json(simulation_path)
        rows, meta = fidelity.join_runs(prompt_set, simulation, scope='opencode')
        cases, listing = _fixture()
        provenance = simulation.get('provenance', {})
        if (simulation.get('status') != 'complete' or meta['provider'] != 'openrouter'
                or provenance.get('endpoint_sha256') != OPENROUTER_ENDPOINT_SHA256
                or simulation.get('listing_snapshot') != listing
                or [(row['text'], row['expected']) for row in rows] != cases
                or provenance.get('prompt_sha256') != ai_trigger_evidence.fingerprint(cases)):
            raise fidelity.FidelityError('capture needs a complete route-bound simulation of the checked fixture')
        try:
            self.route = route_from_provenance(meta['model'], provenance.get('openrouter_route'))
        except ValueError:
            raise fidelity.FidelityError('simulation does not specify an OpenRouter backend') from None
        if self.route != budget.route:
            raise fidelity.FidelityError('capture budget specifies a different OpenRouter backend')
        try:
            budget.check_key(api_key)
            self._simulation_charges = budget.begin_capture(self.simulation_sha256)
        except StudyBudgetError:
            raise fidelity.FidelityError('capture needs its own sealed simulation and study credential') from None

        self.cases = tuple(cases)
        self.repeats = repeats
        self.listing_sha256 = meta['listing_sha256']
        self._api_key = api_key
        self._study_budget = budget
        self._budget = CaptureBudget(
            self.route.model, run_tokens=budget.run_tokens, day_tokens=budget.day_tokens,
            prior_day_tokens=budget.prior_day_tokens + self._simulation_charges,
            output_tokens=output_tokens, expected_backend=self.route.backend_name, study_budget=budget)

    def _case_key(self, case, trial):
        if type(case) is not int or not 1 <= case <= len(self.cases) or type(trial) is not int or not 1 <= trial <= self.repeats:
            raise fidelity.FidelityError('capture case or trial is outside the reviewed plan')
        return f'{case}:{trial}'

    def exchange(self, case, trial, request):
        """Send the selected case request through admission and the fixed TLS transport."""
        key = self._case_key(case, trial)
        routing = self.route.preferences()
        if (not isinstance(request, dict) or {'models', 'route', 'plugins', 'debug'} & request.keys()
                or ('provider' in request and request['provider'] != routing)):
            raise fidelity.FidelityError('request routes away from the reviewed backend')
        prompt, _ = self.cases[case - 1]
        return self._budget.exchange(
            key, {**request, 'provider': routing},
            prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(), listing_sha256=self.listing_sha256,
            estimate_input=self._study_budget.estimate_input,
            send=lambda payload: opencode_transport.send_openrouter(payload, api_key=self._api_key),
        )

    def records(self, case, trial):
        return self._budget.records(self._case_key(case, trial))

    @property
    def limits(self):
        return {'prior_run_tokens': self._simulation_charges,
                **{key: getattr(self._budget, key)
                   for key in ('requests_per_case', 'run_tokens', 'day_tokens', 'prior_day_tokens')}}
