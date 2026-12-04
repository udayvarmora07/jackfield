#!/usr/bin/env python3
"""Compare supplied, sanitized attended OpenCode evidence without running an agent.

This validates supplied records; it cannot prove their origin or enforce their limits.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys

from skillsmgr.ai_study import OPENROUTER_ENDPOINT_SHA256, OPENROUTER_STUDY_MODELS, route_from_provenance, valid_backend_name

from . import run as fidelity
from .opencode_evidence import listing_fingerprint

_HEX = re.compile(r'^[0-9a-f]{64}$')


def _digest(value):
    return isinstance(value, str) and bool(_HEX.fullmatch(value))


def _integer(value, lower, upper=None):
    return type(value) is int and value >= lower and (upper is None or value <= upper)


def _reject():
    raise fidelity.FidelityError('invalid or mismatched supplied OpenCode evidence')


def compare(prompt_set, simulation, native, *, prompt_set_sha256, simulation_sha256):
    """Validate records and calculate agreement; no source authenticity is implied."""
    if not _digest(prompt_set_sha256) or not _digest(simulation_sha256):
        _reject()
    joined, meta = fidelity.join_runs(prompt_set, simulation, scope='opencode')
    if simulation.get('status') != 'complete' or meta.get('listing_snapshot_unavailable'):
        _reject()
    provenance = simulation.get('provenance')
    endpoint = provenance.get('endpoint_sha256') if isinstance(provenance, dict) else None
    if not _digest(endpoint) or meta['model'] not in OPENROUTER_STUDY_MODELS:
        _reject()
    listing = simulation['listing_snapshot']
    try:
        listing_hash = listing_fingerprint(listing)
        names = {row['name'] for row in listing}
    except (ValueError, TypeError, KeyError):
        _reject()
    if (listing_hash != meta.get('listing_sha256')
            or any(row['simulated'] is not None and row['simulated'] not in names for row in joined)):
        _reject()
    if not isinstance(native, dict) or any(native.get(k) != v for k, v in {
        'kind': 'opencode-native-evidence', 'schema': 1, 'source': 'attended',
        'opencode': 'opencode v2.3.2', 'model': meta['model'], 'provider': meta['provider'],
        'endpoint_sha256': endpoint, 'simulation_sha256': simulation_sha256,
        'prompt_set_sha256': prompt_set_sha256,
    }.items()) or type(native.get('schema')) is not int:
        _reject()
    route = None
    if meta['provider'] == 'openrouter':
        try:
            route = route_from_provenance(meta['model'], provenance.get('openrouter_route'))
        except ValueError:
            _reject()
        if endpoint != OPENROUTER_ENDPOINT_SHA256 or native.get('openrouter_route') != route.provenance():
            _reject()
    repeats = native.get('repeats')
    limits = native.get('limits')
    if not _integer(repeats, 1, 5) or not isinstance(limits, dict):
        _reject()
    if not all(_integer(limits.get(k), lo, hi) for k, lo, hi in (
        ('requests_per_case', 1, 6), ('run_tokens', 1, 50000),
        ('day_tokens', 1, 80000), ('prior_day_tokens', 0, 80000))):
        _reject()
    prior_run = limits.get('prior_run_tokens', 0)
    if not _integer(prior_run, 0, min(limits['run_tokens'], limits['prior_day_tokens'])):
        _reject()
    expected = {}
    for row in joined:
        digest = hashlib.sha256(row['text'].encode('utf-8')).hexdigest()
        key = (digest, row['expected'])
        if key in expected:
            _reject()
        expected[key] = row
    records = native.get('cases')
    if not isinstance(records, list) or len(records) != len(expected) * repeats:
        _reject()
    seen, cases, total, request_count = set(), [], 0, 0
    for record in records:
        if not isinstance(record, dict):
            _reject()
        prompt_hash, exp, trial = record.get('prompt_sha256'), record.get('expected'), record.get('trial')
        if not _digest(prompt_hash) or (exp is not None and not isinstance(exp, str)) or not _integer(trial, 1, repeats):
            _reject()
        key = (prompt_hash, exp)
        pair = (key, trial)
        if key not in expected or pair in seen:
            _reject()
        seen.add(pair)
        terminal, skills, requests = record.get('terminal'), record.get('completed_skills'), record.get('requests')
        if (terminal not in ('stop', 'incomplete') or not isinstance(skills, list)
                or any(not isinstance(skill, str) or skill not in names for skill in skills)
                or not isinstance(requests, list) or len(requests) > limits['requests_per_case']
                or (not requests and terminal != 'incomplete')):
            _reject()
        matching, usage_known, models_match, listing_valid = False, True, True, True
        backend_matches = True
        prior_tool_results, followups_in_order = 0, True
        for request in requests:
            if not isinstance(request, dict):
                _reject()
            requested, observed = request.get('requested_model'), request.get('observed_model')
            lh, ph = request.get('listing_sha256'), request.get('prompt_sha256')
            count, reserved, usage = request.get('tool_result_count'), request.get('reserved_tokens'), request.get('usage_tokens')
            if (not isinstance(requested, str) or (observed is not None and not isinstance(observed, str))
                    or (lh is not None and not _digest(lh)) or (ph is not None and not _digest(ph))
                    or not _integer(count, 0) or not _integer(reserved, 1)
                    or (usage is not None and not _integer(usage, 0))):
                _reject()
            total += max(reserved, usage or 0)
            request_count += 1
            usage_known &= usage is not None
            models_match &= requested == meta['model'] and observed == meta['model']
            if route is not None:
                backend = request.get('observed_backend')
                if backend is not None and not valid_backend_name(backend):
                    _reject()
                backend_matches &= backend == route.backend_name
            if count < prior_tool_results or (count and not matching):
                followups_in_order = False
            prior_tool_results = count
            if lh is not None or ph is not None:
                listing_valid &= lh == listing_hash and ph == prompt_hash
            if lh == listing_hash and ph == prompt_hash:
                matching = True
        reasons = [reason for check, reason in (
            (terminal == 'stop', 'incomplete-stream'),
            (matching and listing_valid, 'listing-or-prompt-mismatch'),
            (models_match, 'model-mismatch-or-unavailable'),
            (backend_matches, 'backend-mismatch-or-unavailable'),
            (usage_known, 'usage-unavailable'),
            (followups_in_order and prior_tool_results == len(skills), 'missing-or-unexpected-tool-results'),
        ) if not check]
        conclusive = not reasons
        observation = {'prompt_sha256': prompt_hash, 'expected': exp, 'trial': trial,
                       'simulated': expected[key]['simulated'], 'status': 'conclusive' if conclusive else 'inconclusive',
                       'actual': (skills[0] if skills else None) if conclusive else None,
                       'observed_skills': skills, 'multiple': len(skills) > 1, 'reasons': reasons}
        observation['agree'] = observation['actual'] == observation['simulated'] if conclusive else None
        cases.append(observation)
    if total + prior_run > limits['run_tokens'] or total + limits['prior_day_tokens'] > limits['day_tokens']:
        _reject()
    agreement = fidelity.case_agreement(cases)
    return {'schema': 1, 'kind': 'opencode-comparison',
            'notice': 'Agreement is based on supplied evidence. Authenticity and live limit enforcement are unverified.',
            'simulation': {'scope': meta['scope'], 'model': meta['model'], 'provider': meta['provider'],
                           'started': meta['started'], 'listing_sha256': listing_hash,
                           **({'openrouter_route': route.provenance()} if route else {}),
                           'endpoint_sha256': endpoint, 'run_sha256': simulation_sha256,
                           'prompt_set_sha256': prompt_set_sha256},
            'accounting': {'requests': request_count, 'charged_tokens': total, **limits},
            'coverage': {'requested': len(cases), 'conclusive': agreement['compared'],
                         'inconclusive': len(cases) - agreement['compared'],
                         'multiple': sum(case['multiple'] for case in cases)},
            'agreement': agreement, 'cases': cases}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prompt-set', required=True)
    parser.add_argument('--simulation', required=True)
    parser.add_argument('--native', required=True)
    args = parser.parse_args(argv)
    try:
        prompts, prompt_hash = fidelity.read_json(args.prompt_set)
        simulation, simulation_hash = fidelity.read_json(args.simulation)
        native, _ = fidelity.read_json(args.native)
        report = compare(prompts, simulation, native, prompt_set_sha256=prompt_hash, simulation_sha256=simulation_hash)
    except fidelity.FidelityError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
