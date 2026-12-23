"""Offline tests for blinded conflict-judge calibration evidence."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.ai_fidelity import conflict_calibration as calibration


HASH = 'a' * 64
IDS = ['000000000001', '000000000002', '000000000003', '000000000004']


def candidate(ident, verdict=None):
    pair = {'id': ident, 'kind': 'contradiction', 'basis': 'heuristic', 'score': 0.99,
            'detail': 'PRIVATE RANK REASON',
            'a': {'layer': 'project', 'quote': 'Always use pnpm.', 'source': '/private/project'},
            'b': {'layer': 'skill', 'quote': 'Never use pnpm.', 'source': '/private/skill'}}
    if verdict is not None:
        pair['judge'] = {'basis': 'ai', 'verdict': verdict, 'why': 'PRIVATE MODEL REASON'}
    return pair


def run(verdicts=('conflict', 'conflict', 'compatible', 'unclear'), status='complete'):
    candidates = [candidate(ident, verdict) for ident, verdict in zip(IDS, verdicts)]
    return {'kind': 'conflicts', 'status': status, 'judged_ids': IDS[:len(verdicts)],
            'judged': sum(verdict is not None for verdict in verdicts), 'candidates': candidates,
            'conflicts': [pair for pair in candidates if pair.get('judge', {}).get('verdict') == 'conflict'],
            'scope': 'global', 'project': '/private/project', 'basis': 'heuristic',
            'run': {'feature': 'conflicts', 'estimate_only': False}}


def labels(*pairs, run_hash=HASH):
    return {'schema': 1, 'kind': 'conflict-judge-labels', 'run_sha256': run_hash,
            'labels': [{'id': ident, 'verdict': verdict} for ident, verdict in pairs]}


class ConflictCalibrationTests(unittest.TestCase):
    def test_review_is_blind_and_contains_only_judged_pairs(self):
        source = run()
        source['candidates'].append(candidate('000000000005', 'conflict'))
        packet = calibration.review_packet(source, run_sha256=HASH)
        self.assertEqual((packet['schema'], packet['kind'], packet['run_sha256']),
                         (1, 'conflict-judge-review', HASH))
        self.assertEqual(len(packet['pairs']), 4)
        self.assertEqual({pair['id'] for pair in packet['pairs']}, set(IDS))
        for pair in packet['pairs']:
            self.assertEqual(set(pair), {'id', 'a', 'b'})
            for side in ('a', 'b'):
                self.assertEqual(set(pair[side]), {'layer', 'quote'})
        rendered = json.dumps(packet)
        for secret in ('PRIVATE', '/private', 'verdict', 'score', 'reason'):
            self.assertNotIn(secret, rendered)

    def test_ppv_is_direct_fraction_of_clear_labels_for_predicted_positives(self):
        result = calibration.score(run(), labels((IDS[0], 'conflict'), (IDS[1], 'compatible'),
                                                 (IDS[2], 'conflict'), (IDS[3], 'unclear')),
                                   run_sha256=HASH)
        self.assertEqual((result['schema'], result['kind'], result['run_sha256']),
                         (1, 'conflict-judge-calibration', HASH))
        counts = result['counts']
        expected = {'requested': 4, 'judged': 4, 'predicted_conflict': 2,
                    'true_positive': 1, 'false_positive': 1, 'unclear_judgement': 1,
                    'missing_judgement': 0, 'unclear_label_for_positive': 0,
                    'missing_label_for_positive': 0}
        for key, value in expected.items():
            self.assertEqual(counts[key], value, key)
        self.assertEqual(result['positive_predictive_value'], 0.5)
        self.assertNotIn('interval', json.dumps(result).lower())
        no_true = calibration.score(run(), labels((IDS[0], 'compatible'), (IDS[1], 'compatible')),
                                    run_sha256=HASH)
        self.assertEqual(no_true['positive_predictive_value'], 0.0)

    def test_unclear_missing_and_zero_positive_ppv_are_unavailable(self):
        cases = [(run(), labels((IDS[0], 'unclear'), (IDS[1], 'compatible')), 'unclear_label_for_positive'),
                 (run(), labels((IDS[0], 'conflict')), 'missing_label_for_positive'),
                 (run(('compatible', 'unclear')), labels(), None),
                 (run(('conflict', None), 'partial'), labels((IDS[0], 'conflict')), 'missing_judgement')]
        for source, packet, count in cases:
            with self.subTest(count=count):
                result = calibration.score(source, packet, run_sha256=HASH)
                self.assertIsNone(result['positive_predictive_value'])
                if count:
                    self.assertEqual(result['counts'][count], 1)

    def test_wrong_and_duplicate_labels_rejected(self):
        for packet in (labels((IDS[0], 'conflict'), run_hash='b' * 64),
                       labels((IDS[0], 'conflict'), (IDS[0], 'compatible')),
                       labels(('000000000099', 'conflict')),
                       labels((IDS[0], 'maybe')),
                       {'schema': True, 'kind': 'conflict-judge-labels', 'run_sha256': HASH, 'labels': []}):
            with self.subTest(packet=packet), self.assertRaises(ValueError):
                calibration.score(run(), packet, run_sha256=HASH)

    def test_invalid_run_shape_and_accounting_rejected(self):
        bad_runs = []
        for mutate in (lambda r: r.update(kind='other'), lambda r: r.update(status='estimate'),
                       lambda r: r.update(judged=1), lambda r: r.update(judged_ids=[IDS[0], IDS[0]]),
                       lambda r: r.update(judged_ids=['not-hex']),
                       lambda r: r['candidates'][0]['judge'].update(basis='heuristic'),
                       lambda r: r['candidates'].append(copy.deepcopy(r['candidates'][0]))):
            source = run()
            mutate(source)
            bad_runs.append(source)
        for source in bad_runs:
            with self.subTest(source=source), self.assertRaises(ValueError):
                calibration.review_packet(source, run_sha256=HASH)
        with self.assertRaises(ValueError):
            calibration.review_packet(run(), run_sha256='invalid')

    def test_cli_review_and_score_use_file_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'run.json'
            path.write_text(json.dumps(run()), encoding='utf-8')
            args = [sys.executable, '-m', 'tools.ai_fidelity.conflict_calibration', '--run', str(path)]
            review = json.loads(subprocess.check_output(args, text=True))
            label_path = Path(tmp) / 'labels.json'
            label_path.write_text(json.dumps(labels((IDS[0], 'conflict'), (IDS[1], 'compatible'),
                                                   run_hash=review['run_sha256'])), encoding='utf-8')
            result = json.loads(subprocess.check_output(args + ['--labels', str(label_path)], text=True))
            self.assertEqual(result['positive_predictive_value'], 0.5)
            invalid = subprocess.run(args + ['--labels', ''], capture_output=True, check=False, timeout=20)
            self.assertEqual(invalid.returncode, 2)
            self.assertEqual(invalid.stdout, b'')


if __name__ == '__main__':
    unittest.main()
