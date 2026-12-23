"""Relay validation without launching a provider or opening a listener."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
from email.message import Message
from types import SimpleNamespace
import time
import unittest
from unittest import mock

from tools.ai_fidelity import opencode_relay as relay


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.fixture = {'prompt': 'Synthetic prompt', 'skills': [
            {'name': 'sample-skill', 'description': 'Synthetic description', 'body': 'Synthetic body'}]}

    def test_fixture_rejects_traversal_duplicates_and_extra_fields(self):
        self.assertEqual(relay._case(self.fixture).skills[0].name, 'sample-skill')
        for value in (
            {'prompt': 'x', 'skills': [{**self.fixture['skills'][0], 'name': '../bad'}]},
            {'prompt': 'x', 'skills': [{**self.fixture['skills'][0], 'name': None}]},
            {'prompt': 'x', 'skills': self.fixture['skills'] * 2},
            {**self.fixture, 'unexpected': 'x'},
            {'prompt': 'x', 'skills': [{**self.fixture['skills'][0], 'description': 'a\nb'}]},
        ):
            with self.subTest(value=value), self.assertRaises((ValueError, relay.FidelityError)):
                relay._case(value)

    def handler(self, body, *, auth='Bearer secret', path='/v1/chat/completions', headers=()):
        handler = relay.RelayHandler.__new__(relay.RelayHandler)
        handler.server = SimpleNamespace(token='secret', model='sample', channel=object(),
                                         deadline=time.monotonic() + 5, failed=False)
        handler.path = path
        handler.headers = Message()
        handler.headers['Authorization'] = auth
        handler.headers['Content-Length'] = str(len(body))
        for key, value in headers:
            handler.headers[key] = value
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.request = mock.Mock()
        handler.request_version = 'HTTP/1.1'
        handler.command = 'POST'
        handler.requestline = 'POST /v1/chat/completions HTTP/1.1'
        handler.close_connection = False
        return handler

    def test_valid_request_is_forwarded_verbatim(self):
        body = b'{"model": "sample", "messages": []}'
        handler = self.handler(body)
        with mock.patch.object(relay.opencode_frames, 'write_frame') as write, \
             mock.patch.object(relay.opencode_frames, 'read_frame', return_value=(b'R', b'data: [DONE]\n\n')):
            handler.do_POST()
        self.assertEqual(write.call_args.args[1:], (b'Q', body))
        self.assertTrue(handler.close_connection)
        self.assertIn(b'200 OK', handler.wfile.getvalue())
        self.assertFalse(handler.server.failed)

    def test_bad_requests_never_forwarded(self):
        valid = b'{"model":"sample"}'
        cases = [self.handler(valid, auth='Basic secret'),
                 self.handler(valid, path='http://example/v1/chat/completions'),
                 self.handler(valid, headers=[('Transfer-Encoding', 'chunked')]),
                 self.handler(valid, headers=[('Content-Length', '1')]),
                 self.handler(b'{"model":"other"}'),
                 self.handler(b'not-json')]
        for handler in cases:
            with self.subTest(path=handler.path), mock.patch.object(relay.opencode_frames, 'write_frame') as write:
                handler.do_POST()
                write.assert_not_called()
                self.assertTrue(handler.server.failed)
                self.assertIn(b'400 Bad Request', handler.wfile.getvalue())
                self.assertNotIn(b'secret', handler.wfile.getvalue())

    def test_parent_error_stops_exchange(self):
        handler = self.handler(b'{"model":"sample"}')
        with mock.patch.object(relay.opencode_frames, 'write_frame'), \
             mock.patch.object(relay.opencode_frames, 'read_frame', return_value=(b'E', b'')):
            handler.do_POST()
        self.assertTrue(handler.server.failed)
        self.assertIn(b'400 Bad Request', handler.wfile.getvalue())

    def test_expired_deadline_never_forwards(self):
        handler = self.handler(b'{"model":"sample"}')
        handler.server.deadline = time.monotonic() - 1
        with mock.patch.object(relay.opencode_frames, 'write_frame') as write:
            handler.do_POST()
        write.assert_not_called()
        self.assertTrue(handler.server.failed)


if __name__ == '__main__':
    unittest.main()
