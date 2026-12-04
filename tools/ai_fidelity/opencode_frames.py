"""Bounded frames for a private OpenCode relay socket."""

import math
import struct
import time

from .run import FidelityError

_TAGS = frozenset((b'Q', b'R', b'E', b'F'))
_MAX_LENGTH = (1 << 32) - 1
_ERROR = 'invalid or incomplete relay frame'


def _fail():
    raise FidelityError(_ERROR) from None


def _timeout(sock, deadline):
    if isinstance(deadline, bool) or not isinstance(deadline, (int, float)):
        _fail()
    remaining = deadline - time.monotonic()
    if not math.isfinite(remaining) or remaining <= 0:
        _fail()
    sock.settimeout(remaining)


def _valid_payload(tag, length):
    return (tag == b'E' and length == 0) or (tag != b'E' and length > 0)


def write_frame(sock, tag, payload, *, deadline):
    """Write one frame; the caller is responsible for its application size cap."""
    if (not isinstance(tag, bytes) or tag not in _TAGS
            or not isinstance(payload, bytes) or len(payload) > _MAX_LENGTH
            or not _valid_payload(tag, len(payload))):
        _fail()
    data = memoryview(tag + struct.pack('!I', len(payload)) + payload)
    try:
        while data:
            _timeout(sock, deadline)
            written = sock.send(data)
            if written <= 0:
                _fail()
            data = data[written:]
    except (OSError, ValueError, OverflowError):
        _fail()


def read_frame(sock, *, allowed, deadline):
    """Read one allowed frame, or return None on EOF before its header."""
    try:
        if not hasattr(allowed, 'items'):
            _fail()
        for tag, cap in allowed.items():
            if (not isinstance(tag, bytes) or tag not in _TAGS
                    or isinstance(cap, bool) or not isinstance(cap, int)
                    or not 0 <= cap <= _MAX_LENGTH):
                _fail()
        header = bytearray()
        while len(header) < 5:
            _timeout(sock, deadline)
            part = sock.recv(5 - len(header))
            if not part:
                if not header:
                    return None
                _fail()
            header.extend(part)
        tag = bytes(header[:1])
        size = struct.unpack('!I', header[1:])[0]
        if tag not in allowed or size > allowed[tag] or not _valid_payload(tag, size):
            _fail()
        payload = bytearray()
        while len(payload) < size:
            _timeout(sock, deadline)
            part = sock.recv(size - len(payload))
            if not part:
                _fail()
            payload.extend(part)
        return tag, bytes(payload)
    except (OSError, ValueError, OverflowError, TypeError):
        _fail()
