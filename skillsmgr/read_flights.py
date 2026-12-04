"""Share concurrent reads without caching completed results or sharing objects."""

from __future__ import annotations

import copy
import threading


def _publish_read_snapshot(flight: dict, result, waiters: int) -> None:
    try:
        if waiters:
            flight["result"] = copy.deepcopy(result)
    except BaseException as exc:
        flight["error"] = exc
        raise
    finally:
        flight["event"].set()


def coalesced_read(flights: dict, flights_lock: threading.Lock, key, func):
    """Share one identical read while it is in flight, never after it ends.

    Callers never share objects; the owner keeps ``func()``'s own result, so a
    lone call copies nothing (about 22% of ``scopes.list_all()`` at 2,000 rows).
    """
    with flights_lock:
        flight = flights.get(key)
        if flight is None:
            flight = {"event": threading.Event(), "waiters": 0}
            flights[key] = flight
            owner = True
        else:
            flight["waiters"] = flight.get("waiters", 0) + 1
            owner = False
    if owner:
        try:
            result = func()
        except BaseException as exc:
            # ``BaseException``: a KeyboardInterrupt must not leave the flight
            # registered, or later callers of that key wait forever.
            with flights_lock:
                flight["error"] = exc
                flights.pop(key, None)
                flight["event"].set()
            raise
        with flights_lock:
            flights.pop(key, None)
            waiters = flight.get("waiters", 0)
        # The flight is retired, so the copy can run outside the shared lock.
        _publish_read_snapshot(flight, result, waiters)
        return result
    flight["event"].wait()
    if flight.get("error") is not None:
        raise flight["error"]
    return copy.deepcopy(flight["result"])
