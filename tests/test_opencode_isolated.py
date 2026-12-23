"""Parent relay handling with a fake channel and no upstream transport."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import time
import unittest
from unittest.mock import patch

from tools.ai_fidelity import opencode_isolated as relay
from tools.ai_fidelity.run import FidelityError


class IsolatedDriverTests(unittest.TestCase):
    def drive(self, frames, callback):
        with patch.object(relay.opencode_frames, 'read_frame', side_effect=frames), \
                patch.object(relay.opencode_frames, 'write_frame') as reply:
            summary = relay._drive(object(), callback, time.monotonic() + 2, {'fixture'})
        return summary, reply

    def test_admitted_request_then_sanitized_terminal(self):
        result = {'terminal': 'stop', 'completed_skills': ['fixture']}
        summary, reply = self.drive([(b'Q', b'{"model":"fixture"}'), (b'F', json.dumps(result).encode()), None],
                                    lambda request: request['model'].encode())
        self.assertEqual(summary, result)
        self.assertEqual(reply.call_args.args[1:], (b'R', b'fixture'))

    def test_malformed_request_never_reaches_host_callback(self):
        for raw in (b'[]', b'{"model":"first","model":"second"}', b'{"temperature":NaN}'):
            with self.subTest(raw=raw), patch.object(relay.opencode_frames, 'read_frame', return_value=(b'Q', raw)), \
                    patch.object(relay.opencode_frames, 'write_frame') as reply, \
                    self.assertRaisesRegex(FidelityError, 'request was refused'):
                relay._drive(object(), lambda _: self.fail('callback was invoked'), time.monotonic() + 2, {'fixture'})
            self.assertEqual(reply.call_args.args[1:], (b'E', b''))

    def test_never_accepts_summary_without_requests_or_with_extra_fields(self):
        for frames in ([(b'F', b'{"terminal":"stop","completed_skills":[]}')],
                       [(b'Q', b'{}'), (b'F', b'{"terminal":"stop","completed_skills":[],"raw":"extra"}')]):
            with self.subTest(frames=frames), self.assertRaises(FidelityError):
                self.drive(frames, lambda _: b'fixture')


if __name__ == '__main__':
    unittest.main()
