"""Direct, development-only OpenRouter transport for admitted capture requests.

A separate bounded child enforces a wall-clock deadline, including DNS and headers.
"""

import http.client
from pathlib import Path
import re
import ssl
import struct
import subprocess
import sys
import time

from . import opencode_wire
from .opencode_capture import MAX_REQUEST_BYTES
from .run import FidelityError


class OpenRouterTransportError(Exception):
    """The exchange failed or its response was not acceptable."""


_BEARER = re.compile(r"[A-Za-z0-9._~+/-]+=*\Z", re.ASCII)
_EXCHANGE_SECONDS = 30.0


def _validate(payload, api_key, timeout):
    if (not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_REQUEST_BYTES
            or not isinstance(api_key, str) or not 1 <= len(api_key) <= 4096
            or not _BEARER.fullmatch(api_key)
            or isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not 0 < timeout <= _EXCHANGE_SECONDS):
        raise OpenRouterTransportError('OpenRouter exchange refused')


def _send_once(payload: bytes, *, api_key: str, timeout: float = _EXCHANGE_SECONDS) -> bytes:
    """Send exactly one request to the fixed OpenRouter endpoint over verified TLS."""
    _validate(payload, api_key, timeout)
    deadline = time.monotonic() + timeout
    connection = None

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise OpenRouterTransportError('OpenRouter exchange timed out')
        return seconds

    def set_timeout():
        seconds = remaining()
        if connection.sock is not None:
            connection.sock.settimeout(seconds)

    try:
        connection = http.client.HTTPSConnection(
            'openrouter.ai', 443, timeout=remaining(), context=ssl.create_default_context())
        connection.connect()
        set_timeout()
        connection.request('POST', '/api/v1/chat/completions', body=payload, headers={
            'Authorization': 'Bearer ' + api_key,
            'Content-Type': 'application/json',
            'Accept': 'text/event-stream',
            'Accept-Encoding': 'identity',
        })
        set_timeout()
        response = connection.getresponse()
        set_timeout()
        if response.status != 200:
            raise OpenRouterTransportError('OpenRouter response rejected')
        # Reject duplicate or ambiguous metadata instead of choosing one value.
        types = response.headers.get_all('Content-Type', [])
        encodings = response.headers.get_all('Content-Encoding', [])
        lengths = response.headers.get_all('Content-Length', [])
        if (len(types) != 1 or types[0].split(';', 1)[0].strip().lower() != 'text/event-stream'
                or len(encodings) > 1 or (encodings and encodings[0].strip().lower() != 'identity')
                or len(lengths) > 1):
            raise OpenRouterTransportError('OpenRouter response rejected')
        length = None
        if lengths:
            value = lengths[0]
            if not re.fullmatch(r'[0-9]{1,10}', value):
                raise OpenRouterTransportError('OpenRouter response rejected')
            length = int(value)
            if length > opencode_wire.MAX_RESPONSE_BYTES:
                raise OpenRouterTransportError('OpenRouter response rejected')
        chunks, size = [], 0
        while True:
            set_timeout()
            chunk = response.read1(min(65536, opencode_wire.MAX_RESPONSE_BYTES + 1 - size))
            remaining()
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if size > opencode_wire.MAX_RESPONSE_BYTES:
                raise OpenRouterTransportError('OpenRouter response rejected')
        if length is not None and size != length:
            raise OpenRouterTransportError('OpenRouter response rejected')
        raw = b''.join(chunks)
        opencode_wire.observe_response(raw)
        return raw
    except (OSError, http.client.HTTPException, FidelityError, ValueError, OverflowError):
        raise OpenRouterTransportError('OpenRouter exchange failed or response rejected') from None
    finally:
        if connection is not None:
            connection.close()


# Isolated mode ignores PYTHONPATH and user startup code. Only this fixed checkout
# is added to the import path; secrets and request data travel through stdin.
_ROOT = str(Path(__file__).resolve().parents[2])
_CHILD_CODE = "import sys; sys.path.insert(0, sys.argv[1]); from tools.ai_fidelity.opencode_transport import _child; _child()"
_HEADER = struct.Struct('!IId')


def _child():
    try:
        raw = sys.stdin.buffer.read(_HEADER.size + 4096 + MAX_REQUEST_BYTES + 1)
        if len(raw) < _HEADER.size:
            raise ValueError
        key_length, payload_length, timeout = _HEADER.unpack_from(raw)
        if (not 1 <= key_length <= 4096 or not 1 <= payload_length <= MAX_REQUEST_BYTES
                or len(raw) != _HEADER.size + key_length + payload_length):
            raise ValueError
        key = raw[_HEADER.size:_HEADER.size + key_length].decode('ascii')
        payload = raw[_HEADER.size + key_length:]
        result = _send_once(payload, api_key=key, timeout=timeout)
        sys.stdout.buffer.write(b'R' + result)
    except (OpenRouterTransportError, OSError, ValueError, UnicodeError, OverflowError):
        sys.stdout.buffer.write(b'E')


def send_openrouter(payload: bytes, *, api_key: str, timeout: float = _EXCHANGE_SECONDS) -> bytes:
    """Send one request with a hard wall-clock timeout and bounded child output."""
    _validate(payload, api_key, timeout)
    key = api_key.encode('ascii')
    frame = _HEADER.pack(len(key), len(payload), timeout) + key + payload
    try:
        result = subprocess.run([sys.executable, '-I', '-B', '-S', '-c', _CHILD_CODE, _ROOT],
                                input=frame, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env={}, timeout=timeout, check=False, close_fds=True)
        raw = result.stdout
        if (result.returncode != 0 or not isinstance(raw, bytes) or not raw.startswith(b'R')
                or len(raw) > opencode_wire.MAX_RESPONSE_BYTES + 1):
            raise OpenRouterTransportError('OpenRouter exchange failed or timed out')
        opencode_wire.observe_response(raw[1:])
        return raw[1:]
    except (OSError, subprocess.SubprocessError, FidelityError, ValueError, OverflowError):
        raise OpenRouterTransportError('OpenRouter exchange failed or timed out') from None
