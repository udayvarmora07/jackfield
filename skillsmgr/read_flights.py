"""Share concurrent reads without caching completed results or sharing objects."""

from __future__ import annotations

import threading

from .document_cache import copy_value


def _copy_result(result):
    """Independent copy; JSON-shaped rows avoid ``deepcopy``'s memo overhead."""
    return copy_value(result)


def _publish_read_snapshot(flight: dict, result, waiters: int) -> None:
    try:
        if waiters:
            # One shared immutable snapshot. Waiters copy it as they wake,
            # outside this call, so the copies spread over their own timelines
            # instead of all being built and held at once in the owner thread.
            flight["result"] = _copy_result(result)
    except BaseException as exc:
        flight["error"] = exc
        raise
    finally:
        flight["event"].set()


def _await_result(flight: dict):
    flight["event"].wait()
    if flight.get("error") is not None:
        raise flight["error"]
    if flight["waiters"] == 1:
        # Nobody else reads this snapshot, so it is already this caller's own.
        # The count is final: the flight was retired before the event was set.
        return flight["result"]
    return _copy_result(flight["result"])


def coalesced_read(flights: dict, flights_lock: threading.Lock, key, func):
    """Share one identical read while it is in flight, never after it ends.

    Callers never share objects; the owner keeps ``func()``'s own result, so a
    lone call copies nothing (about 22% of ``scopes.list_all()`` at 2,000 rows).
    Waiters copy a single shared snapshot after they wake, outside the lock; an
    only waiter takes that snapshot itself.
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
    return _await_result(flight)
