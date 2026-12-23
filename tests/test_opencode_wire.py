import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import unittest

from tools.ai_fidelity.opencode_wire import MAX_RESPONSE_BYTES, observe_response
from tools.ai_fidelity.run import FidelityError


def chunk(choices, **extra):
    return {'id': 'test', 'object': 'chat.completion.chunk', 'created': 0,
            'model': 'provider/model', 'choices': choices, **extra}


def choice(reason=None):
    return {'index': 0, 'delta': {}, 'finish_reason': reason}


def stream(*events, end=True):
    return b''.join(b'data: ' + json.dumps(e).encode() + b'\n\n' for e in events) + (b'data: [DONE]\n\n' if end else b'')


class ResponseEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.start = chunk([choice()])
        self.finish = chunk([choice('stop')])
        self.usage = chunk([], usage={'prompt_tokens': 7, 'completion_tokens': 3, 'total_tokens': 10})

    def test_complete_and_comments_crlf(self):
        raw = b': keepalive\r\n\r\n' + stream(self.start, self.finish, self.usage).replace(b'\n', b'\r\n')
        self.assertEqual(observe_response(raw), {
            'observed_model': 'provider/model', 'usage_tokens': 10, 'completion_tokens': 3,
        })

    def test_tool_call_and_optional_total(self):
        usage = chunk([], usage={'prompt_tokens': 7, 'completion_tokens': 3})
        self.assertEqual(observe_response(stream(chunk([choice('tool_calls')]), usage))['usage_tokens'], 10)

    def test_terminal_usage_with_openrouter_metadata(self):
        final = chunk([{**choice('stop'), 'native_finish_reason': 'stop'}],
                      provider='Provider', usage={'prompt_tokens': 7, 'completion_tokens': 3,
                                                 'total_tokens': 10, 'cost': 0.001})
        self.assertEqual(observe_response(stream(self.start, final)),
                         {'observed_model': 'provider/model', 'usage_tokens': 10, 'completion_tokens': 3,
                          'observed_backend': 'Provider'})
        for raw in (stream(self.start, final, self.usage), stream(self.start, final, end=False),
                    stream(chunk([choice()], usage={'prompt_tokens': 1, 'completion_tokens': 1}))):
            with self.subTest(raw=raw), self.assertRaises(FidelityError):
                observe_response(raw)

    def test_backend_consistency_and_display_name(self):
        name = 'Provider Inc. (US)/Fast+1'
        start = chunk([choice()], provider=None)
        finish = chunk([choice('stop')], provider=name)
        usage = chunk([], provider=name, usage={'prompt_tokens': 7, 'completion_tokens': 3})
        self.assertEqual(observe_response(stream(start, finish, usage))['observed_backend'], name)
        for invalid in ('', ' bad', 'bad\n', 'é', 'a' * 121, 1, True):
            with self.subTest(invalid=invalid), self.assertRaises(FidelityError):
                observe_response(stream(self.start, chunk([choice('stop')], provider=invalid), self.usage))
        with self.assertRaises(FidelityError):
            observe_response(stream(chunk([choice()], provider='First'),
                                    chunk([choice('stop')], provider='Second'), self.usage))

    def test_reject_bad_or_incomplete_streams(self):
        samples = [stream(self.start, self.finish, self.usage, end=False),
                   stream(self.start, self.finish, self.usage)[:-1],
                   stream(self.start, self.finish, self.usage) + b'garbage',
                   stream(self.start, self.finish),
                   stream(self.start, self.finish, self.usage, self.usage),
                   stream(self.start, chunk([choice('length')]), self.usage),
                   stream(self.start, self.finish, chunk([], model='wrong', usage={'prompt_tokens': 1, 'completion_tokens': 1})),
                   stream(self.finish, chunk([], usage={'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 5})),
                   stream(self.finish, chunk([], usage={'prompt_tokens': True, 'completion_tokens': 1})),
                   b'data: {"error":"secret"}\n\ndata: [DONE]\n\n',
                   b'event: error\n' + stream(self.finish, self.usage),
                   b'x' * (MAX_RESPONSE_BYTES + 1),
                   b'data: {"model":"a","model":"b"}\n\n']
        for raw in samples:
            with self.subTest(raw=raw[:80]), self.assertRaisesRegex(FidelityError, '^invalid response evidence$'):
                observe_response(raw)


if __name__ == '__main__':
    unittest.main()
