"""HTTP request-security policy for the local web UI."""

from __future__ import annotations

import ipaddress
import os
import socket
from email.message import Message
from typing import Mapping
from urllib.parse import urlparse

from .errors import RequestError
from .limits import DEFAULT_PORT as DEFAULT_PORT  # re-exported for webapp and desktop_launcher


def url_host(host: str) -> str:
    """*host* as a URL writes it: an IPv6 address goes in brackets."""
    return f"[{host}]" if ":" in host else host


def is_loopback_host(host: str) -> bool:
    """The one loopback policy both launchers use."""
    name = host.strip().lower()
    try:
        return name == "localhost" or ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def validate_request(
    headers: Mapping[str, str] | Message[str, str],
    allowed_hosts: set[str],
    allowed_origins: set[str],
) -> None:
    """Validate the pre-handler policy for **every** request.

    Absent headers are allowed for local CLI clients. SEC-1: reads need the
    same gate as mutations, or a hostile page can read the whole library.
    """

    host_header = headers.get("Host", "")
    if host_header not in allowed_hosts:
        raise RequestError(403, "invalid Host header")

    # Exact token only; padding is not a different policy decision.
    fetch_site = (headers.get("Sec-Fetch-Site") or "").strip().lower()
    if fetch_site == "cross-site":
        raise RequestError(403, "cross-origin request rejected")

    origin = headers.get("Origin")
    referer = headers.get("Referer")
    for value, label in ((origin, "Origin"), (referer, "Referer")):
        if not value:
            continue
        parsed = urlparse(value)
        if label == "Referer":
            actual = f"{parsed.scheme}://{parsed.netloc}"
        else:
            actual = value.rstrip("/")
        if not parsed.scheme or actual.rstrip("/") not in allowed_origins:
            raise RequestError(403, "cross-origin request rejected")


_PROC_NET = ("/proc/net/tcp", "/proc/net/tcp6")


def _proc_address(host: str, port: int) -> str | None:
    """``host:port`` in ``/proc/net/tcp[6]`` spelling, or ``None``.

    The kernel prints the network-order address as 32-bit words in host byte
    order.
    """
    for family, width in ((socket.AF_INET, 4), (socket.AF_INET6, 16)):
        try:
            raw = socket.inet_pton(family, host)
        except (OSError, ValueError):
            continue
        words = "".join(
            f"{int.from_bytes(raw[i:i + 4], 'little'):08X}" for i in range(0, width, 4)
        )
        return f"{words}:{port:04X}"
    return None


def connection_owner_uid(
    client: tuple, server: tuple, *, tables: tuple[str, ...] = _PROC_NET
) -> int | None:
    """The uid owning the *client* end of a loopback TCP connection (Linux).

    ``None`` means unknown, never a match.
    """
    try:
        local = _proc_address(str(client[0]), int(client[1]))
        remote = _proc_address(str(server[0]), int(server[1]))
    except (IndexError, TypeError, ValueError):
        return None
    if local is None or remote is None:
        return None
    for table in tables:
        try:
            with open(table, encoding="ascii", errors="replace") as handle:
                next(handle, None)
                for line in handle:
                    fields = line.split()
                    if len(fields) > 7 and fields[1] == local and fields[2] == remote:
                        return int(fields[7])
        except (OSError, ValueError):
            continue
    return None


def require_same_user(client: tuple, server: tuple, *, tables: tuple[str, ...] = _PROC_NET) -> None:
    """Reject a connection another local OS user opened (ADR-001 update).

    Loopback is reachable by every account. Unknown ownership is allowed.
    """
    getuid = getattr(os, "getuid", None)
    if getuid is None:
        return
    owner = connection_owner_uid(client, server, tables=tables)
    if owner is not None and owner != getuid():
        raise RequestError(403, "connection belongs to another local user")
