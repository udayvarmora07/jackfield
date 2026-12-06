"""Private route policy shared by the paired OpenRouter study paths."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import threading

OPENROUTER_BASE = 'https://openrouter.ai/api/v1'
OPENROUTER_ENDPOINT_SHA256 = hashlib.sha256(json.dumps(OPENROUTER_BASE).encode()).hexdigest()
OPENROUTER_STUDY_MODELS = frozenset({'deepseek/deepseek-v4.1-flash', 'meta/muse-ember'})
MAX_RUN_TOKENS = 50000
MAX_DAY_TOKENS = 80000
_BACKEND_SLUG = re.compile(r'[a-z0-9][a-z0-9_-]{0,62}(?:/[a-z0-9][a-z0-9_.-]{0,62})?')
_BACKEND_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9 ._()/+-]{0,119}')
_BEARER = re.compile(r'[A-Za-z0-9._~+/-]+=*')
_ROUTE = ContextVar('jackfield_openrouter_study_route', default=None)
_BUDGET = ContextVar('jackfield_openrouter_study_budget', default=None)
_DIGEST = re.compile(r'[0-9a-f]{64}')


def valid_backend_name(name):
    return isinstance(name, str) and name == name.strip() and bool(_BACKEND_NAME.fullmatch(name))


@dataclass(frozen=True)
class OpenRouterStudyRoute:
    model: str
    backend_slug: str
    backend_name: str

    def __post_init__(self):
        if (not isinstance(self.model, str) or self.model not in OPENROUTER_STUDY_MODELS
                or not isinstance(self.backend_slug, str) or not _BACKEND_SLUG.fullmatch(self.backend_slug)
                or not valid_backend_name(self.backend_name)):
            raise ValueError('invalid OpenRouter study route')

    def preferences(self):
        return {'only': [self.backend_slug], 'allow_fallbacks': False, 'require_parameters': True}

    def provenance(self):
        return {'backend_slug': self.backend_slug, 'backend_name': self.backend_name}


def route_from_provenance(model, value):
    if not isinstance(value, dict) or set(value) != {'backend_slug', 'backend_name'}:
        raise ValueError('invalid OpenRouter study route')
    return OpenRouterStudyRoute(model, value['backend_slug'], value['backend_name'])


class StudyBudgetError(ValueError):
    """A study budget could not safely admit or settle a request."""


def _budget_fail():
    raise StudyBudgetError('study budget refused or incomplete') from None


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


class OpenRouterStudyBudget:
    """One-process, one-use conservative budget for the paired study.

    Reservations are retained after settlement. An uncertain exchange poisons
    the budget. This is not a durable or cross-process accounting ledger.
    """

    def __init__(self, route, *, estimate_input, prior_day_tokens, run_tokens=MAX_RUN_TOKENS, day_tokens=MAX_DAY_TOKENS):
        if (not isinstance(route, OpenRouterStudyRoute) or not callable(estimate_input)
                or not _integer(run_tokens, 1, MAX_RUN_TOKENS) or not _integer(day_tokens, 1, MAX_DAY_TOKENS)
                or not _integer(prior_day_tokens, 0, day_tokens)):
            _budget_fail()
        self._route = route
        self._estimator = estimate_input
        self._prior = prior_day_tokens
        self._run = run_tokens
        self._day = day_tokens
        self._charged = 0
        self._settled_simulation = 0
        self._digest = None
        self._key_digest = None
        self._phase = 'new'
        self._lock = threading.Lock()

    @property
    def route(self):
        return self._route

    @property
    def prior_day_tokens(self):
        return self._prior

    @property
    def run_tokens(self):
        return self._run

    @property
    def day_tokens(self):
        return self._day

    @property
    def charged_tokens(self):
        with self._lock:
            return self._charged

    def estimate_input(self, payload):
        if not isinstance(payload, bytes) or not payload:
            _budget_fail()
        try:
            estimate = self._estimator(payload)
        except Exception:
            _budget_fail()
        if not _integer(estimate, 1, MAX_DAY_TOKENS):
            _budget_fail()
        return estimate

    def check_key(self, api_key, *, bind=False):
        """Bind or compare a credential in memory without retaining the key."""
        if (not isinstance(api_key, str) or not 1 <= len(api_key) <= 4096
                or not _BEARER.fullmatch(api_key) or type(bind) is not bool):
            _budget_fail()
        digest = hashlib.sha256(api_key.encode('ascii')).digest()
        with self._lock:
            if bind and self._phase == 'simulation' and self._key_digest is None:
                self._key_digest = digest
                return
            if (self._phase not in ('simulation', 'sealed', 'capture')
                    or (bind and self._phase != 'simulation') or self._key_digest is None
                    or not hmac.compare_digest(self._key_digest, digest)):
                _budget_fail()

    def start_simulation(self):
        with self._lock:
            if self._phase != 'new':
                _budget_fail()
            self._phase = 'simulation'

    def finish_simulation(self, simulation_sha256):
        with self._lock:
            if (self._phase != 'simulation' or not self._settled_simulation
                    or not isinstance(simulation_sha256, str)
                    or not _DIGEST.fullmatch(simulation_sha256)):
                _budget_fail()
            self._digest = simulation_sha256
            self._phase = 'sealed'

    def begin_capture(self, simulation_sha256):
        with self._lock:
            if self._phase != 'sealed' or simulation_sha256 != self._digest:
                _budget_fail()
            self._phase = 'capture'
            return self._charged

    def abort(self):
        with self._lock:
            self._phase = 'poisoned'

    @contextmanager
    def reserve(self, stage, estimated_input, output_cap):
        """Charge before sending and hold the lock until settlement or failure."""
        if (stage not in ('simulation', 'capture') or not _integer(estimated_input, 1, MAX_DAY_TOKENS)
                or not _integer(output_cap, 1, MAX_RUN_TOKENS)):
            _budget_fail()
        with self._lock:
            amount = estimated_input + output_cap
            if (self._phase != stage or self._charged + amount > self._run
                    or self._prior + self._charged + amount > self._day):
                _budget_fail()
            self._charged += amount
            active, settled = True, False

            def settle(used_tokens, *, verified=True):
                nonlocal settled
                if not active or settled:
                    _budget_fail()
                settled = True
                known = _integer(used_tokens, 0, 2 ** 63 - 1)
                if known and used_tokens > amount:
                    self._charged += used_tokens - amount
                if not known or verified is not True or used_tokens > amount:
                    self._phase = 'poisoned'
                    return False
                if stage == 'simulation':
                    self._settled_simulation += 1
                return True

            try:
                yield settle
            except BaseException:
                self._phase = 'poisoned'
                raise
            finally:
                active = False
                if not settled:
                    self._phase = 'poisoned'


@contextmanager
def study_route(route, *, budget=None):
    if (not isinstance(route, OpenRouterStudyRoute)
            or (budget is not None and (not isinstance(budget, OpenRouterStudyBudget)
                                        or budget.route != route))):
        raise ValueError('invalid OpenRouter study route')
    token = _ROUTE.set(route)
    budget_token = _BUDGET.set(budget)
    try:
        yield
    finally:
        _BUDGET.reset(budget_token)
        _ROUTE.reset(token)


def active_study_route():
    return _ROUTE.get()


def active_study_budget():
    return _BUDGET.get()
