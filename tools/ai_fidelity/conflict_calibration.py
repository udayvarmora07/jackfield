"""Create blind review packets and score labelled, saved conflict-judge runs.

This development-only utility reads supplied files and makes no model calls.
It does not establish label independence or population representativeness.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

from .run import FidelityError, _read_json

_ID = re.compile(r'^[0-9a-f]{12}$')
_SHA = re.compile(r'^[0-9a-f]{64}$')
_VERDICTS = frozenset({'conflict', 'compatible', 'unclear'})
_LAYERS = frozenset({'user', 'project', 'skill'})


def _invalid():
    raise FidelityError('invalid conflict calibration input')


def _hash(value):
    return isinstance(value, str) and bool(_SHA.fullmatch(value))


def _id(value):
    return isinstance(value, str) and bool(_ID.fullmatch(value))


def _validated(run, run_sha256):
    if not _hash(run_sha256) or not isinstance(run, dict) or run.get('kind') != 'conflicts':
        _invalid()
    status, metadata = run.get('status'), run.get('run')
    if (not isinstance(status, str) or status not in ('complete', 'partial') or not isinstance(metadata, dict)
            or metadata.get('estimate_only') is not False or metadata.get('feature') != 'conflicts'):
        _invalid()
    identifiers, candidates = run.get('judged_ids'), run.get('candidates')
    if (not isinstance(identifiers, list) or not 1 <= len(identifiers) <= 40
            or not all(_id(value) for value in identifiers) or len(set(identifiers)) != len(identifiers)
            or not isinstance(candidates, list) or len(candidates) > 200):
        _invalid()
    wanted, chosen = set(identifiers), {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            _invalid()
        identifier = candidate.get('id')
        # Only selected pairs are examined: unselected candidates are not study data.
        if not isinstance(identifier, str) or identifier not in wanted:
            continue
        if identifier in chosen:
            _invalid()
        sides = []
        for key in ('a', 'b'):
            side = candidate.get(key)
            if not isinstance(side, dict):
                _invalid()
            quote, layer = side.get('quote'), side.get('layer')
            if (not isinstance(quote, str) or not 1 <= len(quote) <= 400
                    or not isinstance(layer, str) or layer not in _LAYERS):
                _invalid()
            try:
                quote.encode('utf-8')
            except UnicodeError:
                _invalid()
            sides.append({'quote': quote, 'layer': layer})
        judge = candidate.get('judge')
        verdict = None
        if judge is not None:
            if (not isinstance(judge, dict) or judge.get('basis') != 'ai'
                    or not isinstance(judge.get('verdict'), str) or judge.get('verdict') not in _VERDICTS):
                _invalid()
            verdict = judge['verdict']
        chosen[identifier] = (sides, verdict)
    if set(chosen) != wanted:
        _invalid()
    judged = sum(verdict is not None for _, verdict in chosen.values())
    if (type(run.get('judged')) is not int or run['judged'] != judged
            or (status == 'complete') != (judged == len(identifiers))):
        _invalid()
    return chosen


def review_packet(run, *, run_sha256):
    """Return only the selected source quotes and layers for blind labelling."""
    chosen = _validated(run, run_sha256)
    pairs = [{'id': identifier, 'a': first, 'b': second}
             for identifier, ((first, second), _) in sorted(chosen.items())]
    return {'schema': 1, 'kind': 'conflict-judge-review', 'run_sha256': run_sha256, 'pairs': pairs}


def score(run, labels, *, run_sha256):
    """Return aggregate counts; a value describes only this selected sample."""
    chosen = _validated(run, run_sha256)
    if (not isinstance(labels, dict) or type(labels.get('schema')) is not int or labels['schema'] != 1
            or labels.get('kind') != 'conflict-judge-labels' or labels.get('run_sha256') != run_sha256):
        _invalid()
    entries = labels.get('labels')
    if not isinstance(entries, list) or len(entries) > len(chosen):
        _invalid()
    lookup = {}
    for row in entries:
        if not isinstance(row, dict) or set(row) != {'id', 'verdict'}:
            _invalid()
        identifier, verdict = row.get('id'), row.get('verdict')
        if not _id(identifier) or identifier not in chosen or identifier in lookup or not isinstance(verdict, str) or verdict not in _VERDICTS:
            _invalid()
        lookup[identifier] = verdict
    counts = {'requested': len(chosen), 'judged': 0, 'predicted_conflict': 0,
              'true_positive': 0, 'false_positive': 0, 'unclear_judgement': 0,
              'missing_judgement': 0, 'unclear_label_for_positive': 0, 'missing_label_for_positive': 0,
              'labelled': len(lookup), 'missing_label': len(chosen) - len(lookup),
              'unclear_label': sum(value == 'unclear' for value in lookup.values())}
    for identifier, (_, verdict) in chosen.items():
        if verdict is None:
            counts['missing_judgement'] += 1
            continue
        counts['judged'] += 1
        if verdict == 'unclear':
            counts['unclear_judgement'] += 1
        if verdict != 'conflict':
            continue
        counts['predicted_conflict'] += 1
        label = lookup.get(identifier)
        if label == 'conflict':
            counts['true_positive'] += 1
        elif label == 'compatible':
            counts['false_positive'] += 1
        elif label == 'unclear':
            counts['unclear_label_for_positive'] += 1
        else:
            counts['missing_label_for_positive'] += 1
    positives = counts['predicted_conflict']
    ppv = None
    if (run['status'] == 'complete' and positives and not counts['unclear_label_for_positive']
            and not counts['missing_label_for_positive']):
        ppv = counts['true_positive'] / positives
    return {'schema': 1, 'kind': 'conflict-judge-calibration', 'run_sha256': run_sha256,
            'counts': counts, 'positive_predictive_value': ppv,
            'notice': 'Counts describe the selected sample. Label independence and representativeness are unverified.'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--labels')
    args = parser.parse_args(argv)
    try:
        run, digest = _read_json(args.run)
        if args.labels is not None:
            labels, _ = _read_json(args.labels)
            result = score(run, labels, run_sha256=digest)
        else:
            result = review_packet(run, run_sha256=digest)
    except FidelityError:
        print('invalid conflict calibration input', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
