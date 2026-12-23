"""Offline OpenCode evidence extraction contracts."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import hashlib
import json
import unittest

from tools.ai_fidelity.opencode_evidence import listing_fingerprint, observe_request, observe_stream
from tools.ai_fidelity.run import FidelityError


def stream(*events):
    return b'\n'.join(json.dumps(event).encode() for event in events)


def call(name='unit-fixture', status='completed', tool='skill'):
    return {'type': 'tool_use', 'part': {'tool': tool, 'state': {'status': status, 'input': {'id': name}}}}


START = {'type': 'step_start'}
STOP = {'type': 'step_finish', 'part': {'reason': 'stop'}}


class EvidenceTests(unittest.TestCase):
    def test_listing_canonical_and_strict(self):
        entries = [{'name': 'z', 'description': 'Z'}, {'name': 'a', 'description': 'A'}]
        expected = hashlib.sha256(json.dumps(list(reversed(entries)), sort_keys=True, ensure_ascii=True,
                                             separators=(',', ':')).encode()).hexdigest()
        self.assertEqual(listing_fingerprint(entries), expected)
        for invalid in ([], entries + [entries[0]], [{'name': 'bad name', 'description': 'x'}],
                        [{'name': 'a', 'description': 'x', 'body': 'secret'}]):
            with self.subTest(invalid=invalid), self.assertRaises(FidelityError):
                listing_fingerprint(invalid)

    def test_request_hashes_only_tool_capable_requests(self):
        listing = ('<available_skills><skill><id>a</id><name>a</name>'
                   '<description>Test</description></skill></available_skills>')
        request = {'model': 'provider/model', 'messages': [{'role': 'system', 'content': listing},
                    {'role': 'user', 'content': 'prompt'}, {'role': 'tool', 'content': 'private'}],
                   'tools': [{'function': {'name': 'skill'}}]}
        result = observe_request(request)
        self.assertEqual(result, {'requested_model': 'provider/model',
                                  'listing_sha256': listing_fingerprint([{'name': 'a', 'description': 'Test'}]),
                                  'prompt_sha256': hashlib.sha256(b'prompt').hexdigest(), 'tool_result_count': 1})
        request['tools'] = []
        self.assertEqual(observe_request(request)['listing_sha256'], None)
        self.assertEqual(observe_request(request)['prompt_sha256'], None)
        self.assertEqual(observe_request(request)['tool_result_count'], 1)
        request['tools'] = [{'function': {'name': 'skill'}}]
        for bad in (listing * 2, listing.replace('<id>a</id>', '<id>b</id>'), listing.replace('</skill>', 'x</skill>')):
            request['messages'][0]['content'] = bad
            with self.subTest(bad=bad), self.assertRaises(FidelityError):
                observe_request(request)

    def test_stream_success_and_incomplete(self):
        self.assertEqual(observe_stream(stream(START, STOP)), {'terminal': 'stop', 'completed_skills': []})
        self.assertEqual(observe_stream(stream(START, call('a'), call('a'), call('b'), STOP)),
                         {'terminal': 'stop', 'completed_skills': ['a', 'a', 'b']})
        for events in ((), (STOP,), (START,), (START, call(),), (START, {'type': 'error'}, STOP),
                       (START, call(status='error'), STOP), (START, call(tool='bash'), STOP),
                       (START, {'type': 'step_finish', 'part': {'reason': 'length'}})):
            with self.subTest(events=events):
                self.assertEqual(observe_stream(stream(*events))['terminal'], 'incomplete')

    def test_stream_malformed(self):
        for raw in (b'bad', b'{"type":NaN}', stream(START, STOP, STOP),
                    stream({'type': 'tool_use', 'part': {}}), stream({'type': 'unknown'})):
            with self.subTest(raw=raw), self.assertRaises(FidelityError):
                observe_stream(raw)


if __name__ == '__main__':
    unittest.main()
