"""Concurrency contracts for ``coalesced_read``: isolation, error fan-out,
flight cleanup and where the per-waiter copies are made.

The last contract guards the memory behaviour: the owner publishes one shared
snapshot and each waiter copies it after waking, instead of the owner building
and holding every waiter's copy at once.
"""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from sneck import read_flights


class CoalescedReadContracts(unittest.TestCase):
    def setUp(self):
        self.flights = {}
        self.lock = threading.Lock()
        self.entered = threading.Event()
        self.release = threading.Event()
        self.addCleanup(self.release.set)

    def read(self, key, fn):
        return read_flights.coalesced_read(self.flights, self.lock, key, fn)

    def wait_for_waiters(self, count, key="a"):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with self.lock:
                if self.flights.get(key, {}).get("waiters", 0) == count:
                    return
            time.sleep(0.001)
        self.fail("waiters did not join flight")

    def test_many_waiters_are_isolated_and_flight_is_retired(self):
        def produce():
            self.entered.set()
            if not self.release.wait(3):
                raise TimeoutError("owner never released")
            return {"nested": {"value": "original"}, "rows": [{"id": 1}]}

        waiters = 4
        calls = []
        with ThreadPoolExecutor(max_workers=waiters + 1) as pool:
            owner = pool.submit(self.read, "a", lambda: (calls.append(1), produce())[1])
            self.assertTrue(self.entered.wait(3))
            futures = [pool.submit(self.read, "a", lambda: (calls.append(1), produce())[1])
                       for _ in range(waiters)]
            self.wait_for_waiters(waiters)
            self.release.set()
            values = [owner.result(3)] + [f.result(3) for f in futures]

        self.assertEqual(1, len(calls), "identical reads must be shared")
        self.assertEqual({}, self.flights, "flight must be retired after success")
        self.assertEqual(waiters + 1, len({id(v) for v in values}))
        self.assertEqual(waiters + 1, len({id(v["nested"]) for v in values}))
        self.assertEqual(waiters + 1, len({id(v["rows"]) for v in values}))
        values[0]["nested"]["value"] = "changed"
        for value in values[1:]:
            self.assertEqual("original", value["nested"]["value"])
        values[1]["rows"].append({"id": 2})
        for index, value in enumerate(values):
            if index != 1:
                self.assertEqual([{"id": 1}], value["rows"])

    def test_read_error_reaches_all_waiters_and_flight_is_retired(self):
        def fail():
            self.entered.set()
            if not self.release.wait(3):
                raise TimeoutError("owner never released")
            raise ValueError("read failed")

        waiters = 4
        with ThreadPoolExecutor(max_workers=waiters + 1) as pool:
            owner = pool.submit(self.read, "a", fail)
            self.assertTrue(self.entered.wait(3))
            futures = [pool.submit(self.read, "a", fail) for _ in range(waiters)]
            self.wait_for_waiters(waiters)
            self.release.set()
            for future in [owner, *futures]:
                with self.assertRaisesRegex(ValueError, "read failed"):
                    future.result(3)

        self.assertEqual({}, self.flights, "flight must be retired after failure")
        self.assertEqual({"fresh": True}, self.read("a", lambda: {"fresh": True}))

    def test_snapshot_error_reaches_all_waiters_and_flight_is_retired(self):
        class Uncopyable:
            def __deepcopy__(self, memo):
                raise ValueError("snapshot failed")

        def produce():
            self.entered.set()
            if not self.release.wait(3):
                raise TimeoutError("owner never released")
            return Uncopyable()

        waiters = 4
        with ThreadPoolExecutor(max_workers=waiters + 1) as pool:
            owner = pool.submit(self.read, "a", produce)
            self.assertTrue(self.entered.wait(3))
            futures = [pool.submit(self.read, "a", produce) for _ in range(waiters)]
            self.wait_for_waiters(waiters)
            self.release.set()
            for future in [owner, *futures]:
                with self.assertRaisesRegex(ValueError, "snapshot failed"):
                    future.result(3)

        self.assertEqual({}, self.flights, "flight must be retired after snapshot failure")
        self.assertEqual("fresh", self.read("a", lambda: "fresh"))

    def test_owner_publishes_one_snapshot_and_waiters_copy_after_waking(self):
        """Copies are deferred to waiters, not all built and held by the owner."""
        real_copy = read_flights.copy_value
        copies = []
        guard = threading.Lock()
        owner_thread = []
        waiters = 4

        def spy(value, depth=0):
            if depth == 0:
                with guard:
                    copies.append((threading.current_thread(), time.monotonic()))
            return real_copy(value, depth)

        def produce():
            owner_thread.append(threading.current_thread())
            self.entered.set()
            if not self.release.wait(3):
                raise TimeoutError("owner never released")
            return [{"row": index} for index in range(2000)]

        read_flights.copy_value = spy
        self.addCleanup(setattr, read_flights, "copy_value", real_copy)
        with ThreadPoolExecutor(max_workers=waiters + 1) as pool:
            owner = pool.submit(self.read, "a", produce)
            self.assertTrue(self.entered.wait(3))
            futures = [pool.submit(self.read, "a", produce) for _ in range(waiters)]
            self.wait_for_waiters(waiters)
            self.release.set()
            owner.result(3)
            for future in futures:
                future.result(3)

        self.assertEqual(1, len(owner_thread))
        owner_copies = [at for thread, at in copies if thread is owner_thread[0]]
        waiter_copies = [at for thread, at in copies if thread is not owner_thread[0]]
        self.assertEqual(1, len(owner_copies), "one shared snapshot, made by the owner")
        self.assertEqual(waiters, len(waiter_copies), "each waiter copies after waking")
        self.assertTrue(all(at >= owner_copies[0] for at in waiter_copies))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
