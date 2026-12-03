"""Extract bounded, content-minimizing evidence from a Chat Completions stream."""

import json

from skillsmgr.ai_study import valid_backend_name

from .run import FidelityError, _LABEL

MAX_RESPONSE_BYTES = 2 * 1024 * 1024


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _number(value):
    return type(value) is int and value >= 0


def observe_response(raw: bytes) -> dict:
    """Require one complete, coherent single-choice SSE response with final usage."""
    try:
        if not isinstance(raw, bytes) or not raw or len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError
        text = raw.decode('utf-8')
        # SSE permits CR, LF, and CRLF as line endings.
        lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        # Reject an unterminated trailing line, including after [DONE].
        if lines[-1]:
            raise ValueError
        lines = lines[:-1]
        data, model, backend, usage, output, terminal, done = [], None, None, None, None, False, False

        def event(payload):
            nonlocal model, backend, usage, output, terminal, done
            if done:
                raise ValueError
            if payload == '[DONE]':
                if not terminal or usage is None:
                    raise ValueError
                done = True
                return
            row = json.loads(payload, object_pairs_hook=_object,
                             parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
            if not isinstance(row, dict) or 'error' in row:
                raise ValueError
            current = row.get('model')
            if not isinstance(current, str) or not _LABEL.fullmatch(current):
                raise ValueError
            if model is not None and current != model:
                raise ValueError
            model = current
            provider = row.get('provider')
            if provider is not None:
                if (not valid_backend_name(provider)
                        or backend is not None and provider != backend):
                    raise ValueError
                backend = provider
            if row.get('object') != 'chat.completion.chunk':
                raise ValueError
            choices = row.get('choices')
            if not isinstance(choices, list):
                raise ValueError
            if choices:
                if len(choices) != 1 or terminal:
                    raise ValueError
                choice = choices[0]
                if (not isinstance(choice, dict) or 'error' in choice
                        or type(choice.get('index')) is not int or choice['index'] != 0
                        or not isinstance(choice.get('delta'), dict)):
                    raise ValueError
                reason = choice.get('finish_reason')
                if reason is not None:
                    if reason not in ('stop', 'tool_calls'):
                        raise ValueError
                    terminal = True
            value = row.get('usage')
            if value is not None:
                if usage is not None or not terminal or not isinstance(value, dict):
                    raise ValueError
                prompt, completion = value.get('prompt_tokens'), value.get('completion_tokens')
                if not _number(prompt) or not _number(completion):
                    raise ValueError
                total = value.get('total_tokens', prompt + completion)
                if not _number(total) or total != prompt + completion:
                    raise ValueError
                usage, output = total, completion
            elif not choices:
                raise ValueError

        for line in lines:
            if not line:
                if data:
                    event('\n'.join(data))
                    data = []
                continue
            if line.startswith(':'):
                continue
            field, separator, value = line.partition(':')
            if separator and value.startswith(' '):
                value = value[1:]
            if field == 'data':
                data.append(value)
            elif field == 'event':
                if value not in ('', 'message'):
                    raise ValueError
            elif field not in ('id', 'retry'):
                raise ValueError
        if data or not done:
            raise ValueError
        result = {'observed_model': model, 'usage_tokens': usage, 'completion_tokens': output}
        if backend is not None:
            result['observed_backend'] = backend
        return result
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise FidelityError('invalid response evidence') from None
