"""Bounded, content-minimizing observations of OpenCode 2.3.2 evidence."""

import hashlib
import json
import re

from .run import MAX_INPUT_BYTES, MAX_STDOUT_BYTES, FidelityError, _LABEL, _NAME

_BLOCK = re.compile(r'<available_skills>(.*?)</available_skills>', re.DOTALL)
_ENTRY = re.compile(r'<skill>\s*<id>([^<]+)</id>\s*<name>([^<]+)</name>'
                    r'\s*<description>([^<]+)</description>\s*</skill>')


def _name(value):
    return isinstance(value, str) and len(value) <= 64 and bool(_NAME.fullmatch(value))


def listing_fingerprint(entries):
    """Hash a validated, canonical simulator-compatible listing."""
    try:
        if not isinstance(entries, (list, tuple)) or not 1 <= len(entries) <= 600:
            raise ValueError
        for row in entries:
            if (not isinstance(row, dict) or set(row) != {'name', 'description'}
                    or not _name(row['name']) or not isinstance(row['description'], str)
                    or not 1 <= len(row['description']) <= 4096):
                raise ValueError
            row['description'].encode('utf-8')
        ordered = sorted(entries, key=lambda row: row['name'])
        if len({row['name'] for row in ordered}) != len(ordered):
            raise ValueError
        encoded = json.dumps(ordered, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode('ascii')
        return hashlib.sha256(encoded).hexdigest()
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise FidelityError('invalid listing evidence') from None


def _text(message):
    content = message.get('content')
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        raise ValueError
    parts = []
    for part in content:
        if not isinstance(part, dict) or not isinstance(part.get('text'), str):
            raise ValueError
        parts.append(part['text'])
    return '\n'.join(parts)


def observe_request(request):
    """Observe model, listing and prompt hashes without retaining message text."""
    try:
        if not isinstance(request, dict):
            raise ValueError
        encoded = json.dumps(request, allow_nan=False, ensure_ascii=True).encode('ascii')
        if len(encoded) > MAX_INPUT_BYTES:
            raise ValueError
        model, messages = request.get('model'), request.get('messages')
        tools = request.get('tools')
        if tools is None:
            tools = []
        if (not isinstance(model, str) or not _LABEL.fullmatch(model)
                or not isinstance(messages, list) or not messages or not isinstance(tools, list)):
            raise ValueError
        tool_names = []
        for tool in tools:
            if not isinstance(tool, dict) or not isinstance(tool.get('function'), dict):
                raise ValueError
            name = tool['function'].get('name')
            if not isinstance(name, str) or not name:
                raise ValueError
            tool_names.append(name)
        if tool_names.count('skill') > 1:
            raise ValueError
        for message in messages:
            if not isinstance(message, dict) or not isinstance(message.get('role'), str):
                raise ValueError
        count = sum(message['role'] == 'tool' for message in messages)
        listing_hash = prompt_hash = None
        if 'skill' in tool_names:
            blocks = []
            for message in messages:
                if message['role'] in ('system', 'developer'):
                    blocks.extend(_BLOCK.findall(_text(message)))
            if len(blocks) != 1:
                raise ValueError
            entries, end = [], 0
            for match in _ENTRY.finditer(blocks[0]):
                if blocks[0][end:match.start()].strip():
                    raise ValueError
                identifier, name, description = match.groups()
                if identifier != name:
                    raise ValueError
                entries.append({'name': name, 'description': description})
                end = match.end()
            if blocks[0][end:].strip():
                raise ValueError
            listing_hash = listing_fingerprint(entries)
            users = [message for message in messages if message['role'] == 'user']
            if not users:
                raise ValueError
            prompt = _text(users[-1])
            if not prompt or len(prompt) > MAX_INPUT_BYTES:
                raise ValueError
            prompt_hash = hashlib.sha256(prompt.encode('utf-8')).hexdigest()
        return {'requested_model': model, 'listing_sha256': listing_hash,
                'prompt_sha256': prompt_hash, 'tool_result_count': count}
    except (ValueError, TypeError, UnicodeError, RecursionError, KeyError):
        raise FidelityError('invalid request evidence') from None


def observe_stream(raw):
    """Extract ordered completed skill calls; incomplete runs cannot prove no call."""
    try:
        if not isinstance(raw, bytes) or len(raw) > MAX_STDOUT_BYTES:
            raise ValueError
        events = [json.loads(line, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
                  for line in raw.splitlines() if line.strip()]
        calls, step_open, terminal, invalid = [], False, False, False
        for event in events:
            if not isinstance(event, dict) or not isinstance(event.get('type'), str) or terminal:
                raise ValueError
            kind = event['type']
            if kind == 'error':
                invalid = True
            elif kind == 'step_start':
                if step_open:
                    invalid = True
                step_open = True
            elif kind == 'step_finish':
                if not step_open:
                    invalid = True
                step_open = False
                part = event.get('part')
                if not isinstance(part, dict) or not isinstance(part.get('reason'), str):
                    raise ValueError
                if part['reason'] == 'stop':
                    terminal = True
                elif part['reason'] not in ('tool-calls', 'tool_calls'):
                    invalid = True
            elif kind == 'tool_use':
                if not step_open:
                    invalid = True
                part = event.get('part')
                if not isinstance(part, dict) or not isinstance(part.get('tool'), str) or not isinstance(part.get('state'), dict):
                    raise ValueError
                state = part['state']
                if not isinstance(state.get('status'), str):
                    raise ValueError
                if part['tool'] != 'skill' or state['status'] != 'completed':
                    invalid = True
                else:
                    inputs = state.get('input')
                    if not isinstance(inputs, dict) or not _name(inputs.get('id')):
                        raise ValueError
                    calls.append(inputs['id'])
            elif kind not in ('text', 'reasoning'):
                raise ValueError
        return {'terminal': 'stop' if terminal and not invalid else 'incomplete',
                'completed_skills': calls}
    except (ValueError, TypeError, UnicodeError, RecursionError, KeyError):
        raise FidelityError('invalid stream evidence') from None
