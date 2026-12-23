import isolate_home  # noqa: F401  (first: a throwaway home folder)
import http.client
import io
import unittest
from email.message import Message
from unittest.mock import patch

from tools.ai_fidelity import opencode_transport as transport


SSE = (b'data: {"model":"test","object":"chat.completion.chunk","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\n'
       b'data: {"model":"test","object":"chat.completion.chunk","choices":[],"usage":{"prompt_tokens":1,"completion_tokens":1}}\n\n'
       b'data: [DONE]\n\n')


class FakeResponse:
    def __init__(self, body=SSE, status=200, headers=None):
        self.body = body
        self.status = status
        self.headers = Message()
        for key, value in (headers if headers is not None else [('Content-Type', 'text/event-stream')]):
            self.headers[key] = value

    def read1(self, size):
        data, self.body = self.body[:size], self.body[size:]
        return data


class FakeConnection:
    def __init__(self, response):
        self.response = response
        self.sock = self
        self.requests = []
        self.closed = False

    def connect(self):
        pass

    def settimeout(self, value):
        pass

    def request(self, *args, **kwargs):
        self.requests.append((args, kwargs))

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class TransportTests(unittest.TestCase):
    def exchange(self, response, **kwargs):
        connection = FakeConnection(response)
        with patch.object(transport.http.client, 'HTTPSConnection', return_value=connection) as factory:
            try:
                result = transport._send_once(b'{}', api_key='secret-key', **kwargs)
                return result, connection, factory
            finally:
                self.assertTrue(connection.closed)
                self.assertEqual(factory.call_count, 1)
                self.assertEqual(len(connection.requests), 1)

    def test_direct_single_post_and_valid_response(self):
        raw, conn, factory = self.exchange(FakeResponse())
        self.assertEqual(raw, SSE)
        self.assertEqual(factory.call_args.args, ('openrouter.ai', 443))
        self.assertEqual(conn.requests[0][0], ('POST', '/api/v1/chat/completions'))
        headers = conn.requests[0][1]['headers']
        self.assertEqual(headers['Authorization'], 'Bearer secret-key')
        self.assertEqual(headers['Accept-Encoding'], 'identity')

    def test_invalid_inputs_never_connect(self):
        with patch.object(transport.http.client, 'HTTPSConnection') as factory:
            for key in ('', 'a\r\nX: injected', 'a b', '☃', 'a\x00b'):
                with self.subTest(key=key), self.assertRaises(transport.OpenRouterTransportError):
                    transport.send_openrouter(b'{}', api_key=key)
            for payload in (b'', b'x' * (transport.MAX_REQUEST_BYTES + 1), '{}'):
                with self.subTest(payload_type=type(payload)), self.assertRaises(transport.OpenRouterTransportError):
                    transport.send_openrouter(payload, api_key='key')
            for timeout in (0, -1, 31, 10 ** 400, float('inf'), float('nan'), True):
                with self.subTest(timeout=timeout), self.assertRaises(transport.OpenRouterTransportError):
                    transport.send_openrouter(b'{}', api_key='key', timeout=timeout)
            factory.assert_not_called()

    def test_rejects_redirect_invalid_headers_and_body(self):
        cases = [FakeResponse(status=302), FakeResponse(body=b'bad'),
                 FakeResponse(body=SSE[:-4]),
                 FakeResponse(body=b'x' * (transport.opencode_wire.MAX_RESPONSE_BYTES + 1)),
                 FakeResponse(headers=[('Content-Type', 'text/event-stream'), ('Content-Encoding', 'gzip')]),
                 FakeResponse(headers=[('Content-Type', 'application/json')]),
                 FakeResponse(headers=[('Content-Type', 'text/event-stream'), ('Content-Length', str(len(SSE) + 1))]),
                 FakeResponse(headers=[('Content-Type', 'text/event-stream'), ('Content-Length', '999999999')])]
        for response in cases:
            with self.subTest(response=response), self.assertRaises(transport.OpenRouterTransportError):
                self.exchange(response)

    def test_deadline_and_error_are_sanitized(self):
        with patch.object(transport.time, 'monotonic', side_effect=[0, 0, 0, 31]):
            with self.assertRaises(transport.OpenRouterTransportError) as raised:
                self.exchange(FakeResponse())
        self.assertNotIn('secret-key', str(raised.exception))

    def test_wrapper_sends_secrets_only_via_stdin_and_validates_response(self):
        from subprocess import CompletedProcess
        with patch.object(transport.subprocess, 'run', return_value=CompletedProcess([], 0, b'R' + SSE)) as run:
            self.assertEqual(transport.send_openrouter(b'{}', api_key='secret-key'), SSE)
        args, kwargs = run.call_args
        self.assertNotIn('secret-key', repr(args))
        self.assertEqual(kwargs['env'], {})
        self.assertIn(b'secret-key', kwargs['input'])
        self.assertNotIn('secret-key', repr(kwargs['env']))
        for output in (b'E', b'Rinvalid', b'R' + b'x' * (transport.opencode_wire.MAX_RESPONSE_BYTES + 1)):
            with self.subTest(output_length=len(output)), patch.object(transport.subprocess, 'run', return_value=CompletedProcess([], 0, output)):
                with self.assertRaises(transport.OpenRouterTransportError):
                    transport.send_openrouter(b'{}', api_key='secret-key')

    def test_child_decodes_what_the_wrapper_writes_and_emits_only_the_result(self):
        from subprocess import CompletedProcess
        with patch.object(transport.subprocess, 'run', return_value=CompletedProcess([], 0, b'R' + SSE)) as run:
            transport.send_openrouter(b'{"a":1}', api_key='key', timeout=2.0)
        stdin = type('Input', (), {'buffer': io.BytesIO(run.call_args.kwargs['input'])})()
        stdout = type('Output', (), {'buffer': io.BytesIO()})()
        with patch.object(transport.sys, 'stdin', stdin), patch.object(transport.sys, 'stdout', stdout), \
             patch.object(transport, '_send_once', return_value=SSE) as send:
            transport._child()
        send.assert_called_once_with(b'{"a":1}', api_key='key', timeout=2.0)
        self.assertEqual(stdout.buffer.getvalue(), b'R' + SSE)

    def test_wrapper_kills_slow_child_at_wall_clock_deadline(self):
        import time
        start = time.monotonic()
        with patch.object(transport, '_CHILD_CODE', 'import time; time.sleep(10)'):
            with self.assertRaises(transport.OpenRouterTransportError) as caught:
                transport.send_openrouter(b'{}', api_key='secret-key', timeout=0.15)
        self.assertLess(time.monotonic() - start, 3)
        self.assertNotIn('secret-key', str(caught.exception))

    def test_connection_errors_are_sanitized_and_closed(self):
        conn = FakeConnection(FakeResponse())
        conn.getresponse = lambda: (_ for _ in ()).throw(http.client.RemoteDisconnected('secret-key'))
        with patch.object(transport.http.client, 'HTTPSConnection', return_value=conn):
            with self.assertRaises(transport.OpenRouterTransportError) as raised:
                transport._send_once(b'{}', api_key='secret-key')
        self.assertTrue(conn.closed)
        self.assertNotIn('secret-key', str(raised.exception))
