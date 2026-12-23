"""Concurrency and lifetime contracts for read-path optimisations."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import threading
import time
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sneck import hygiene, hygiene_base, read_flights


class CoalescingContracts(unittest.TestCase):
    def setUp(self):
        self.flights = {}
        self.lock = threading.Lock()
        self.entered = threading.Event()
        self.release = threading.Event()
        self.addCleanup(self.release.set)

    def read(self, key, fn):
        return read_flights.coalesced_read(self.flights, self.lock, key, fn)

    def wait_for_waiters(self, count):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with self.lock:
                if self.flights.get('a', {}).get('waiters', 0) == count:
                    return
            time.sleep(.001)
        self.fail('waiters did not join flight')

    def test_concurrent_results_are_nested_independent_and_single_read(self):
        calls = []
        def produce():
            calls.append(1)
            self.entered.set()
            self.release.wait(3)
            return {'nested': {'value': 'original'}}
        with ThreadPoolExecutor(max_workers=3) as pool:
            owner = pool.submit(self.read, 'a', produce)
            self.assertTrue(self.entered.wait(3))
            waiters = [pool.submit(self.read, 'a', produce) for _ in range(2)]
            self.wait_for_waiters(2)
            self.release.set()
            values = [owner.result(3)] + [f.result(3) for f in waiters]
        self.assertEqual([1], calls)
        values[0]['nested']['value'] = 'changed'
        values[1]['nested']['value'] = 'other'
        self.assertEqual('original', values[2]['nested']['value'])
        self.assertEqual('other', values[1]['nested']['value'])

    def test_failed_read_wakes_waiters_and_retry_is_fresh(self):
        def fail():
            self.entered.set()
            self.release.wait(3)
            raise ValueError('read failed')
        with ThreadPoolExecutor(max_workers=3) as pool:
            owner = pool.submit(self.read, 'a', fail)
            self.assertTrue(self.entered.wait(3))
            waiters = [pool.submit(self.read, 'a', fail) for _ in range(2)]
            self.wait_for_waiters(2)
            self.release.set()
            for future in [owner, *waiters]:
                with self.assertRaisesRegex(ValueError, 'read failed'):
                    future.result(3)
        self.assertEqual({'fresh': True}, self.read('a', lambda: {'fresh': True}))

    def test_snapshot_failure_wakes_waiters_and_retry_is_fresh(self):
        class Uncopyable:
            def __deepcopy__(self, memo):
                raise ValueError('snapshot failed')
        def produce():
            self.entered.set()
            self.release.wait(3)
            return Uncopyable()
        with ThreadPoolExecutor(max_workers=3) as pool:
            owner = pool.submit(self.read, 'a', produce)
            self.assertTrue(self.entered.wait(3))
            waiters = [pool.submit(self.read, 'a', produce) for _ in range(2)]
            self.wait_for_waiters(2)
            self.release.set()
            for future in [owner, *waiters]:
                with self.assertRaisesRegex(ValueError, 'snapshot failed'):
                    future.result(3)
        self.assertEqual('fresh', self.read('a', lambda: 'fresh'))

    def test_snapshot_does_not_block_different_key(self):
        snapshot_entered = threading.Event()
        snapshot_release = threading.Event()
        self.addCleanup(snapshot_release.set)
        class SlowCopy:
            def __deepcopy__(self, memo):
                snapshot_entered.set()
                if not snapshot_release.wait(3):
                    raise TimeoutError('snapshot blocked')
                return 'copied'
        def produce():
            self.entered.set()
            self.release.wait(3)
            return SlowCopy()
        with ThreadPoolExecutor(max_workers=3) as pool:
            owner = pool.submit(self.read, 'a', produce)
            self.assertTrue(self.entered.wait(3))
            waiter = pool.submit(self.read, 'a', produce)
            self.wait_for_waiters(1)
            self.release.set()
            self.assertTrue(snapshot_entered.wait(3))
            other = pool.submit(self.read, 'b', lambda: 'independent')
            self.assertEqual('independent', other.result(1))
            snapshot_release.set()
            owner.result(3)
            self.assertEqual('copied', waiter.result(3))


class HygieneMemoContracts(unittest.TestCase):
    def link_between(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        first, second, link = root / 'first', root / 'second', root / 'link'
        first.mkdir()
        second.mkdir()
        try:
            link.symlink_to(first, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks unavailable: {exc}')

        def repoint():
            link.unlink()
            link.symlink_to(second, target_is_directory=True)
        return first, second, link, repoint

    def test_changed_symlink_is_resolved_fresh_on_next_report(self):
        first, _second, link, repoint = self.link_between()
        records = [{'name': 'alpha', 'scope': 'global', 'path': str(path)} for path in (link, first)]

        def instances():
            return hygiene.hygiene_report(records, scope='global')['summary']['physical_instances']
        self.assertEqual(1, instances())
        repoint()
        self.assertEqual(2, instances())

    def test_a_failed_report_leaves_no_memo_behind(self):
        first, second, link, repoint = self.link_between()
        record = {'name': 'alpha', 'scope': 'global', 'path': str(link)}
        with self.assertRaises(hygiene.HygieneError):
            hygiene.hygiene_report(None, scope='global')
        self.assertEqual(str(first.resolve()), hygiene_base.record_identity(record))
        repoint()
        self.assertEqual(str(second.resolve()), hygiene_base.record_identity(record))

