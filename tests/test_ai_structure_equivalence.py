"""Draft and trigger tests share one listing and one generation request."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from skillsmgr import ai_draft, ai_listing, ai_routing, evals


class StructureEquivalence(unittest.TestCase):
    def test_listing_retains_distinct_hidden_and_cap_policies(self):
        records = [
            {'name': 'hidden', 'disabled': True},
            {'name': 'visible', 'description': 'x' * 1600},
            {'name': 'visible', 'description': 'duplicate'},
            {'name': None, 'description': 'invalid'},
        ]
        scope = SimpleNamespace(writable=True, base=Path('/fixture'), recursive=False)
        with mock.patch.object(ai_draft.scopes, 'scope_by_id', return_value=scope), \
             mock.patch.object(ai_draft.scopes, 'peer_link_roots', return_value=[]), \
             mock.patch.object(ai_draft, 'scan_dir', return_value=records):
            draft, names, root = ai_draft._scope_listing('agent')
        with mock.patch.object(ai_listing.scopes, 'scan_scope', return_value=records):
            listing = ai_listing.build_listing('agent')
        self.assertEqual(draft['entries'], listing['entries'])
        self.assertEqual(len(listing['entries'][0]['description']), ai_listing.DESCRIPTION_CAP)
        self.assertEqual((draft['hidden'], draft['over_cap']), (3, []))
        self.assertEqual((listing['hidden'], listing['over_cap']), (1, ['visible']))
        self.assertEqual(names, {'hidden', 'visible'})
        self.assertEqual(root, Path('/fixture'))

    def test_prompt_ask_preserves_capped_request_and_estimate(self):
        listing = {'entries': [{'name': f's{i}', 'description': 'desc'} for i in range(40)]}
        targets = [entry['name'] for entry in listing['entries']]
        run = SimpleNamespace(estimate_only=True, ask_json=mock.Mock(return_value={}))
        result = ai_draft._generate(run, listing, targets, 2)
        run.ask_json.assert_called_once_with(ai_routing.GEN_SYSTEM,
            ai_routing.generation_request(listing, targets, 3, 2), max_output=4000)
        self.assertEqual(len(result), 122)
        self.assertTrue(all(item['expected'] is None for item in result[-2:]))

    def test_next_iteration_uses_same_naming_and_ignores_other_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('iteration-2', 'iteration-11', 'iteration-x', 'iteration-3z'):
                (root / name).mkdir()
            self.assertEqual(evals.next_iteration(root), 12)
            self.assertEqual(evals.iteration_dir(root, 12).name, 'iteration-12')
            self.assertEqual(evals.next_iteration(root / 'missing'), 1)


if __name__ == '__main__':
    unittest.main()
