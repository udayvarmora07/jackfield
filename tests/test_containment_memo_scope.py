"""SCOPE-3: containment verdicts are memoized per sweep, never per request.

A request-wide memo let a symlink swapped between two steps of one GET (for
example between a doctor's scans) pass on the first step's verdict, so a read
could leave the managed root. Each sweep (``scopes.list_all``,
``list_scopes``, ``inventory.stats_summary``) may still share one memo between
its check and its read.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import http.client
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from sneck import context, path_safety
from sneck.store import Store
from sneck.webapp import WebAppServer


def _memo_active() -> bool:
    return getattr(path_safety._containment_local, "memo", None) is not None


class SweepMemoSemantics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sneck-memo-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "skills"
        (self.root / "alpha").mkdir(parents=True)
        (self.root / "alpha" / "SKILL.md").write_text("inside\n", encoding="utf-8")
        (self.base / "outside").mkdir()
        (self.base / "outside" / "SKILL.md").write_text("outside\n", encoding="utf-8")

    def swap_to_outside_link(self):
        (self.root / "alpha" / "SKILL.md").unlink()
        (self.root / "alpha").rmdir()
        os.symlink(self.base / "outside", self.root / "alpha")

    @unittest.skipUnless(hasattr(os, "symlink"), "needs symlinks")
    def test_a_fresh_check_after_a_swap_rejects_the_escape(self):
        path_safety.contained_entry_under(self.root, "alpha")
        try:
            self.swap_to_outside_link()
        except OSError as exc:  # Windows without the symlink privilege
            self.skipTest(f"cannot create symlink: {exc}")
        with self.assertRaises(ValueError):
            path_safety.contained_entry_under(self.root, "alpha")

    def test_memo_is_cleared_when_the_sweep_ends(self):
        self.assertFalse(_memo_active())
        with path_safety.containment_memo() as outer:
            with path_safety.containment_memo() as inner:
                self.assertIs(inner, outer)
            path_safety.contained_entry_under(self.root, "alpha")
            self.assertTrue(_memo_active())
        self.assertFalse(_memo_active())


class NoRequestWideMemo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sneck-memo-web-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        (base / "home").mkdir()
        env = mock.patch.dict(os.environ, {
            "HOME": str(base / "home"), "USERPROFILE": str(base / "home"),
            "SNECK_DATA": str(base / "data"),
        })
        env.start()
        self.addCleanup(env.stop)
        context.set_active_store(None)
        self.addCleanup(context.set_active_store, None)
        self.store = Store(data_dir=base / "data" / "sneck")
        self.store.init_db()
        self.store.create("alpha", "Alpha description", body="body\n")
        context.set_active_store(self.store)
        self.server = WebAppServer(self.store, host="127.0.0.1", port=0)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def test_get_steps_run_without_a_request_wide_memo(self):
        seen: list[bool] = []
        original = Store.get

        def spy(store, *args, **kwargs):
            seen.append(_memo_active())
            return original(store, *args, **kwargs)

        with mock.patch.object(Store, "get", spy):
            connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=30)
            try:
                connection.request("GET", "/api/skills/alpha")
                response = connection.getresponse()
                body = response.read()
            finally:
                connection.close()
        self.assertEqual(response.status, 200, body[:300])
        self.assertTrue(seen, "the single-skill GET no longer calls Store.get; update the spy")
        self.assertEqual(seen, [False] * len(seen))


if __name__ == "__main__":
    unittest.main()
