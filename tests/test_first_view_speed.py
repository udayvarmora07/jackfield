"""What the first view waits for: start-up imports, early reads and shared rows."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import html
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from sneck import context, read_flights, webapp
from sneck.errors import StoreError
from sneck.store import Store

ROOT = Path(__file__).resolve().parents[1]
WEBUI = ROOT / "sneck" / "webui"


class StartUpImportTests(unittest.TestCase):
    def test_the_server_starts_without_the_ai_modules(self):
        code = (
            "import sys, sneck.webapp\n"
            "print([n for n in sys.modules if n.startswith('sneck.ai')])"
        )
        out = subprocess.run(
            [sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True, check=True,
        )
        self.assertEqual(out.stdout.strip(), "[]")


class EarlyReadTests(unittest.TestCase):
    def test_the_page_preloads_exactly_the_reads_its_first_refresh_makes(self):
        page = (WEBUI / "index.html").read_text(encoding="utf-8")
        links = re.findall(r'<link rel="preload" as="fetch" crossorigin href="([^"]+)">', page)
        state = (WEBUI / "state.js").read_text(encoding="utf-8")
        reads = re.search(r"const \[scopes, records\] = await Promise\.all\(\[(.*?)\]\)", state, re.S)
        self.assertIsNotNone(reads)
        # A preload whose address differs by one character is a second full read.
        self.assertEqual([html.unescape(link) for link in links], re.findall(r'api\("([^"]+)"', reads[1]))
        self.assertLess(page.index('rel="preload"'), page.index("<script"))


class StartUpReadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "data")
        self.store.init_db()

    def _run(self, *, open_browser, read):
        """``webapp.run`` with a server that stops once the start-up work is done."""
        opened, done = [], threading.Event()

        def rows(scope):
            try:
                return read(scope)
            finally:
                done.set()

        def serve(server):
            self.assertTrue(done.wait(10), "the start-up read never ran")

        with mock.patch.object(webapp, "_open_browser", opened.append), \
             mock.patch.object(webapp.scopes, "rows_for_scope", rows), \
             mock.patch.object(webapp.WebAppServer, "serve_forever", serve), \
             mock.patch.object(webapp.WebAppServer, "shutdown", lambda server: server.httpd.server_close()), \
             mock.patch("builtins.print"):
            before = set(threading.enumerate())
            self.assertEqual(webapp.run(self.store, port=0, open_browser=open_browser), 0)
            for thread in set(threading.enumerate()) - before:
                thread.join(10)
        return opened

    def test_the_start_up_read_uses_this_servers_library(self):
        seen = []

        def read(scope):
            seen.append((scope, context.ACTIVE_STORE.get(), context.SCOPE_OVERLAY.get() is not None))
            return []

        self.assertEqual(self._run(open_browser=False, read=read), [])
        self.assertEqual(seen, [("all", self.store, True)])

    def test_a_failed_start_up_read_neither_stops_the_server_nor_the_browser(self):
        for error in (StoreError("unsafe data root"), OSError("disk"), ValueError("bad")):
            with self.subTest(error=error), mock.patch.object(webapp, "_diagnose") as diagnose:
                def read(scope, error=error):
                    raise error

                opened = self._run(open_browser=True, read=read)
                self.assertEqual(len(opened), 1)
                self.assertRegex(opened[0], r"^http://127\.0\.0\.1:\d+/$")
                diagnose.assert_called_once()


class SharedRowTests(unittest.TestCase):
    def _share(self, waiters):
        flights, lock, started, release = {}, threading.Lock(), threading.Event(), threading.Event()

        def read():
            started.set()
            release.wait(10)
            return [{"name": "demo", "tags": ["a"]}]

        results = []
        threads = [threading.Thread(target=lambda: results.append(
            read_flights.coalesced_read(flights, lock, "k", read))) for _ in range(waiters + 1)]
        with mock.patch.object(read_flights, "copy_value", wraps=read_flights.copy_value) as copies:
            threads[0].start()
            self.assertTrue(started.wait(10))
            for thread in threads[1:]:
                thread.start()
            while flights["k"]["waiters"] < waiters:
                pass
            release.set()
            for thread in threads:
                thread.join(10)
        return results, copies.call_count

    def test_one_waiter_costs_one_copy_and_every_caller_keeps_its_own_rows(self):
        for waiters, copies in ((0, 0), (1, 1), (2, 3), (5, 6)):
            with self.subTest(waiters=waiters):
                results, made = self._share(waiters)
                self.assertEqual(made, copies)
                self.assertEqual(len(results), waiters + 1)
                self.assertEqual(len({id(rows) for rows in results}), waiters + 1)
                self.assertEqual(len({id(rows[0]["tags"]) for rows in results}), waiters + 1)
                results[0][0]["tags"].append("changed")
                self.assertTrue(all(rows[0]["tags"] == ["a"] for rows in results[1:]))


if __name__ == "__main__":
    unittest.main()
