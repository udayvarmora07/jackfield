"""Token estimates on the library list: one read per document, never clobbered."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from sneck import loader, scopes
from sneck.store import Store
from sneck.webapp import WebAppServer


class LazyObservationTestCase(unittest.TestCase):
    """A private data root and a private HOME: scope routes read agent roots."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.data_dir = self.root / "data"
        home = self.root / "home"
        home.mkdir(mode=0o700)
        self._saved_env = {
            key: os.environ.get(key)
            for key in ("SNECK_DATA", "XDG_DATA_HOME", "HOME")
        }
        self.addCleanup(self._restore_env)
        os.environ["SNECK_DATA"] = str(self.data_dir)
        os.environ["XDG_DATA_HOME"] = str(home / ".local" / "share")
        os.environ["HOME"] = str(home)

    def _restore_env(self):
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def store(self) -> Store:
        store = Store(data_dir=self.data_dir)
        store.init_db()
        self.addCleanup(shutil.rmtree, self.data_dir, True)
        return store

    def write_skill(self, store: Store, name: str, body: str = "Body text.") -> Path:
        directory = store.skills_dir / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Use when doing {name}.\n"
            f"metadata:\n  category: testing\n---\n\n{body}\n",
            encoding="utf-8",
        )
        return directory

    def write_undecodable(self, store: Store, name: str) -> Path:
        """A SKILL.md that is not valid UTF-8."""
        directory = store.skills_dir / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "SKILL.md").write_bytes(
            f"---\nname: {name}\ndescription: Broken.\n---\n\n".encode("utf-8")
            + b"caf\xe9 not utf-8 " * 40
        )
        return directory

    def serve(self, store: Store) -> WebAppServer:
        server = WebAppServer(store, host="127.0.0.1", port=0)
        import threading

        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server

    def get_rows(self, server: WebAppServer, path: str) -> list[dict]:
        with urllib.request.urlopen(f"{server.url}{path}", timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return payload if isinstance(payload, list) else payload.get("skills", [])


class TheListRouteReadsEachDocumentOnce(LazyObservationTestCase):
    def test_the_global_list_route_reads_each_document_exactly_once(self):
        store = self.store()
        for i in range(6):
            self.write_skill(store, f"skill-{i}", "prose " * 40)
        store.db_rebuild()
        server = self.serve(store)

        reads = []
        real_read_text = loader.read_skill_text

        def counting_read_text(path):
            candidate = Path(path)
            if candidate.name == "SKILL.md":
                reads.append(candidate.parent.name)
            return real_read_text(path)

        with mock.patch.object(loader, "read_skill_text", counting_read_text):
            rows = self.get_rows(server, "/api/skills?scope=global")

        self.assertEqual(6, len(rows))
        self.assertEqual(sorted(f"skill-{i}" for i in range(6)), sorted(reads))

class EnrichmentNeverClobbersACorrectEstimate(LazyObservationTestCase):
    """A malformed document still occupies context."""

    def test_the_route_reports_a_malformed_document_as_occupying_context(self):
        store = self.store()
        self.write_undecodable(store, "bad-utf8")
        store.db_rebuild()
        server = self.serve(store)

        rows = self.get_rows(server, "/api/skills?scope=global")
        self.assertEqual(1, len(rows))
        self.assertTrue(rows[0]["malformed"], "the document is malformed and must say so")
        self.assertGreater(
            rows[0]["tokens"], 0,
            "GET /api/skills reported a malformed document as occupying no "
            "context, so the context-budget figures silently under-count it",
        )


class ListRowsCarryTheObservedFields(LazyObservationTestCase):
    def test_a_healthy_row_reports_every_documented_field(self):
        store = self.store()
        self.write_skill(store, "alpha", "prose " * 40)
        store.db_rebuild()

        rows = store.list()
        self.assertEqual(1, len(rows))
        row = rows[0]
        for key in (
            "content_hash", "metadata_hash", "observed_at", "provenance",
            "portable_frontmatter", "frontmatter_extensions", "malformed",
            "decode_error", "tokens", "tokens_method", "tokens_pct", "chars",
        ):
            self.assertIn(key, row, f"list() dropped the observed field {key!r}")
        self.assertTrue(row["addressable"])
        self.assertFalse(row["malformed"])
        self.assertIsNone(row["decode_error"])
        self.assertTrue(row["content_hash"])
        self.assertTrue(row["metadata_hash"])
        self.assertTrue(row["observed_at"])
        self.assertEqual("alpha", row["portable_frontmatter"]["name"])
        self.assertEqual("testing", row["category"])
        self.assertGreater(row["tokens"], 0)
        self.assertEqual(row["provenance"]["path"], str(store.skills_dir / "alpha"))

    def test_registry_provenance_is_kept_when_a_sidecar_exists(self):
        from sneck import registry

        store = self.store()
        directory = self.write_skill(store, "alpha", "prose " * 40)
        store.db_rebuild()

        self.assertNotIn("registry_provenance", store.list()[0])

        snapshot = registry.validate_snapshot(
            {
                "id": "acme/repo/alpha",
                "files": [
                    {
                        "path": "SKILL.md",
                        "contents": (directory / "SKILL.md").read_text(encoding="utf-8"),
                    }
                ],
            }
        )
        snapshot.update(
            {
                "source": "acme/repo",
                "slug": "alpha",
                "api_url": "https://skills.sh/api/download/acme/repo/alpha",
                "_registry": {"cache_state": "miss"},
            }
        )
        registry.write_provenance(
            directory, registry.provenance_for_snapshot(snapshot)
        )

        row = store.list()[0]
        self.assertIn("registry_provenance", row)
        self.assertEqual("acme/repo/alpha", row["registry_provenance"]["id"])
        self.assertNotIn("registry_provenance_error", row)

class StampRowTokensFallback(LazyObservationTestCase):
    def test_a_row_without_an_estimate_gets_one(self):
        store = self.store()
        self.write_skill(store, "alpha", "prose " * 40)
        row = {"name": "alpha"}

        scopes.stamp_row_tokens(store, row)

        self.assertGreater(row["tokens"], 0)
        self.assertGreater(row["chars"], 0)
        self.assertIn(row["tokens_method"], ("tiktoken", "heuristic"))

    def test_a_failed_estimate_is_marked_unavailable_instead_of_raising(self):
        row = {"name": "Not_Canonical"}

        with contextlib.redirect_stderr(io.StringIO()):
            scopes.stamp_row_tokens(self.store(), row)

        self.assertEqual("unavailable", row["tokens_method"])
        self.assertEqual((0, 0, 0), (row["tokens"], row["tokens_pct"], row["chars"]))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
