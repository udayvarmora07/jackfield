"""Transport-independent, fail-closed admission for OpenCode capture requests.

The caller supplies the transport and token estimator. Reservations constrain
admission within this process. Only sanitized observations are retained.
"""

from contextlib import nullcontext
import json
import re
import threading

from skillsmgr.ai_study import StudyBudgetError, valid_backend_name

from . import opencode_wire
from .opencode_evidence import observe_request
from .run import FidelityError

MAX_REQUEST_BYTES = 512 * 1024
_HEX = re.compile(r"^[0-9a-f]{64}$")
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}$")


def _int(value, low, high=None):
    return type(value) is int and value >= low and (high is None or value <= high)


def _fail():
    raise FidelityError("OpenCode capture request refused or incomplete")


class CaptureBudget:
    """Serialize admissions and retain conservative accounting for every send."""

    def __init__(self, model, *, requests_per_case=6, run_tokens=50000,
                 day_tokens=80000, prior_day_tokens=0, output_tokens=512,
                 expected_backend=None, study_budget=None):
        if (not isinstance(model, str) or not _MODEL.fullmatch(model)
                or (expected_backend is not None and not valid_backend_name(expected_backend))
                or not _int(requests_per_case, 1, 6)
                or not _int(run_tokens, 1, 50000)
                or not _int(day_tokens, 1, 80000)
                or not _int(prior_day_tokens, 0, 80000)
                or prior_day_tokens > day_tokens
                or not _int(output_tokens, 1, 50000)):
            _fail()
        self.model = model
        self.expected_backend = expected_backend
        self.requests_per_case = requests_per_case
        self.run_tokens = run_tokens
        self.day_tokens = day_tokens
        self.prior_day_tokens = prior_day_tokens
        self.output_tokens = output_tokens
        self._study_budget = study_budget
        self._lock = threading.Lock()
        self._rows = {}
        self._identities = {}
        self._charged = 0
        self._failed = False

    def records(self, case_key):
        with self._lock:
            return [dict(row) for row in self._rows.get(case_key, ())]

    def exchange(self, case_key, request, *, prompt_sha256, listing_sha256,
                 estimate_input, send):
        """Admit, send once, and validate one SSE response under a shared lock."""
        with self._lock:
            if (self._failed or not isinstance(case_key, str) or not 1 <= len(case_key) <= 256
                    or not isinstance(prompt_sha256, str) or not _HEX.fullmatch(prompt_sha256)
                    or not isinstance(listing_sha256, str) or not _HEX.fullmatch(listing_sha256)
                    or not callable(estimate_input) or not callable(send)):
                _fail()
            rows = self._rows.get(case_key, [])
            identity = (prompt_sha256, listing_sha256)
            if case_key in self._identities and self._identities[case_key] != identity:
                _fail()
            if len(rows) >= self.requests_per_case:
                _fail()
            payload, observed, output = self._prepare(request)
            listing, prompt = observed['listing_sha256'], observed['prompt_sha256']
            matching = listing == listing_sha256 and prompt == prompt_sha256
            listed_before = any(row['listing_sha256'] == listing_sha256 for row in rows)
            if ((listing is not None or prompt is not None) and not matching
                    or observed['tool_result_count'] and not listed_before
                    or rows and observed['tool_result_count'] < rows[-1]['tool_result_count']):
                _fail()
            try:
                estimate = estimate_input(payload)
            except Exception:
                raise FidelityError("OpenCode capture input estimate failed") from None
            if not _int(estimate, 1, 80000):
                _fail()
            reserved = estimate + output
            if (self._charged + reserved > self.run_tokens
                    or self.prior_day_tokens + self._charged + reserved > self.day_tokens):
                _fail()
            study = (self._study_budget.reserve('capture', estimate, output)
                     if self._study_budget is not None else nullcontext())
            try:
                with study as settle:
                    row = {**observed, 'observed_model': None, 'reserved_tokens': reserved,
                           'usage_tokens': None}
                    if self.expected_backend is not None:
                        row['observed_backend'] = None
                    self._rows.setdefault(case_key, []).append(row)
                    self._identities[case_key] = identity
                    self._charged += reserved
                    return self._exchange_admitted(send, payload, row, output, settle)
            except StudyBudgetError:
                _fail()

    def _exchange_admitted(self, send, payload, row, output, settle):
        try:
            raw = send(payload)
            response = opencode_wire.observe_response(raw)
            model, usage = response['observed_model'], response['usage_tokens']
            completion = response.get('completion_tokens')
            reserved = row['reserved_tokens']
            if isinstance(model, str):
                row['observed_model'] = model
            if _int(usage, 0):
                row['usage_tokens'] = usage
                self._charged += max(0, usage - reserved)
            if self.expected_backend is not None:
                row['observed_backend'] = response.get('observed_backend')
            verified = (model == self.model and _int(usage, 0, reserved)
                        and _int(completion, 0, output)
                        and (self.expected_backend is None
                             or response.get('observed_backend') == self.expected_backend))
            if settle is not None:
                prompt_fits = verified and 0 <= usage - completion <= reserved - output
                verified = settle(usage, verified=prompt_fits)
            if not verified:
                _fail()
            return raw
        except BaseException as exc:
            self._failed = True
            if not isinstance(exc, Exception):
                raise
            raise FidelityError("OpenCode capture exchange failed or could not be verified") from None

    def _prepare(self, request):
        try:
            # Round-trip creates an isolated JSON object and rejects non-JSON values.
            raw = json.dumps(request, allow_nan=False, ensure_ascii=True, separators=(',', ':')).encode('ascii')
            if len(raw) > MAX_REQUEST_BYTES:
                _fail()
            item = json.loads(raw)
            if (not isinstance(item, dict) or item.get('model') != self.model
                    or item.get('stream') is not True
                    or ('n' in item and (type(item['n']) is not int or item['n'] != 1))
                    or ('modalities' in item and item['modalities'] != ['text'])
                    or 'audio' in item):
                _fail()
            if 'response_format' in item and item['response_format'] != {'type': 'text'}:
                _fail()
            keys = [key for key in ('max_tokens', 'max_completion_tokens') if key in item]
            if len(keys) > 1:
                _fail()
            key = keys[0] if keys else 'max_tokens'
            value = item.get(key, self.output_tokens)
            if not _int(value, 1):
                _fail()
            output = min(value, self.output_tokens)
            item[key] = output
            options = item.get('stream_options', {})
            if (not isinstance(options, dict) or set(options) - {'include_usage'}
                    or ('include_usage' in options and options['include_usage'] is not True)):
                _fail()
            item['stream_options'] = {'include_usage': True}
            evidence = observe_request(item)
            payload = json.dumps(item, allow_nan=False, ensure_ascii=True, separators=(',', ':')).encode('ascii')
            if len(payload) > MAX_REQUEST_BYTES:
                _fail()
            return payload, evidence, output
        except (TypeError, ValueError, UnicodeError, RecursionError):
            raise FidelityError("invalid OpenCode capture request") from None
