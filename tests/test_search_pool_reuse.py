"""Global search reuses cached documents under the same rule as ``Store.list()``.

Entries cached for the library root itself must not count against the reuse
bound; without the root, a warm cache turned reuse off for search only.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import context, document_cache, scopes
from sneck.store import Store


class SearchPoolReuseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sneck-search-reuse-")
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
        document_cache.clear_document_cache()
        self.addCleanup(document_cache.clear_document_cache)
        self.store = Store(data_dir=base / "data" / "sneck")
        self.store.init_db()
        for name in ("alpha", "beta", "gamma"):
            self.store.create(name, f"{name} description", body=f"{name} body\n")
        context.set_active_store(self.store)

    def test_a_warm_same_root_cache_keeps_search_reuse_on(self):
        root = self.store.skills_dir.expanduser().resolve()
        with mock.patch.object(document_cache, "MAX_DOCUMENT_CACHE", 3):
            document_cache.clear_document_cache()
            self.store.list()  # caches the three library documents
            pool, reuse = scopes._global_search_pool(self.store, root)
        self.assertEqual(sorted(row["name"] for row in pool), ["alpha", "beta", "gamma"])
        self.assertTrue(reuse)
        self.assertEqual([row["name"] for row in scopes.search_all("beta", "global", store=self.store)],
                         ["beta"])


if __name__ == "__main__":
    unittest.main()
