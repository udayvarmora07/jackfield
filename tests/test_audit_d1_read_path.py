"""The library read path: one read per document, containment, bounded reuse."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import context, document_cache, loader, path_safety, registry, scopes
from sneck.registry import RegistryError, read_provenance
from sneck.store import Store


def _valid_snapshot() -> dict:
    files = [
        {
            "path": "SKILL.md",
            "contents": "---\nname: alpha\ndescription: Demo.\n---\n# Alpha\n",
        },
    ]
    return {
        "id": "acme/repo/alpha",
        "files": files,
        "hash": registry.registry_snapshot_hash(files),
    }


def _write_skill(skills_dir: Path, name: str, body: str = "body") -> Path:
    skill_dir = skills_dir / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Use this when you need {name} things.\n"
        "license: MIT\ncategory: bench\n---\n"
        f"# {name}\n\n{body}\n",
        encoding="utf-8",
    )
    return skill_dir


class ReadPathTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(data_dir=Path(self._tmp.name) / "data")
        self.store.init_db()

    def seed(self, count: int) -> None:
        for i in range(count):
            _write_skill(self.store.skills_dir, f"bench-{i:04d}")
        self.store.db_rebuild()


class PreResolvedContainmentTests(ReadPathTestCase):
    def test_it_rejects_windows_separators_drive_prefixes_and_non_canonical_names(self):
        root = self.store.skills_dir.resolve()
        for part in ("alpha\\beta", "C:/beta"):
            with self.subTest(part=part):
                with self.assertRaises(ValueError):
                    path_safety.contained_path_under(root, part)
        for name in ("Not_A_Canonical_Name", "--lead", "trail-", "a" * 65):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    path_safety.safe_skill_path_under(root, name)

    def test_listing_resolves_the_skills_root_once_not_once_per_row(self):
        self.seed(40)
        resolved = []
        real_resolve = Path.resolve

        def counting_resolve(path, *args, **kwargs):
            if path == self.store.skills_dir:
                resolved.append(path)
            return real_resolve(path, *args, **kwargs)

        with mock.patch.object(Path, "resolve", counting_resolve):
            self.assertEqual(40, len(self.store.list()))

        self.assertLessEqual(len(resolved), 1)


class ProvenanceSidecarProbeTests(ReadPathTestCase):
    def test_a_missing_sidecar_does_not_walk_a_symlinked_ancestry(self):
        base = Path(self._tmp.name) / "real"
        base.mkdir()
        skill_dir = base / "alpha"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("---\nname: alpha\ndescription: d\n---\nb\n", encoding="utf-8")
        link = Path(self._tmp.name) / "link"
        link.symlink_to(base)

        self.assertIsNone(read_provenance(link / "alpha"))

    def test_a_present_sidecar_under_a_symlinked_ancestry_is_still_refused(self):
        base = Path(self._tmp.name) / "real"
        base.mkdir()
        skill_dir = base / "alpha"
        snapshot = registry.validate_snapshot(_valid_snapshot())
        snapshot.update({
            "source": "acme/repo",
            "slug": "alpha",
            "api_url": "https://skills.sh/api/download/acme/repo/alpha",
            "_registry": {"cache_state": "miss"},
        })
        registry.materialize_snapshot(snapshot, skill_dir)
        registry.write_provenance(
            skill_dir, registry.provenance_for_snapshot(snapshot)
        )
        link = Path(self._tmp.name) / "link"
        link.symlink_to(base)

        with self.assertRaises(RegistryError):
            read_provenance(link / "alpha")
        self.assertIsNotNone(read_provenance(skill_dir))


class MergedReadTests(ReadPathTestCase):
    def setUp(self):
        super().setUp()
        home = Path(self._tmp.name) / "home"
        home.mkdir()
        env = mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)})
        env.start()
        self.addCleanup(env.stop)
        _write_skill(home / ".agents" / "skills", "from-agents")
        context.set_active_store(self.store)
        self.addCleanup(context.set_active_store, None)

    def test_a_merged_list_opens_each_document_once_and_keeps_token_fields(self):
        self.seed(6)
        opened = []
        real_read_text = loader.read_skill_text

        def counting_read_text(path):
            candidate = Path(path)
            if candidate.name == "SKILL.md":
                opened.append(candidate.parent.name)
            return real_read_text(path)

        with mock.patch.object(loader, "read_skill_text", counting_read_text):
            rows = scopes.list_all()

        names = sorted([f"bench-{i:04d}" for i in range(6)] + ["from-agents"])
        self.assertEqual(names, sorted(row["name"] for row in rows))
        self.assertEqual(names, sorted(opened))
        for row in rows:
            with self.subTest(name=row["name"]):
                self.assertGreater(row["tokens"], 0)
                self.assertIn(row["tokens_method"], ("tiktoken", "heuristic"))
                self.assertGreaterEqual(row["tokens_pct"], 0)
                self.assertGreater(row["chars"], 0)


class StoreListReuseGuardTests(ReadPathTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(document_cache.clear_document_cache)

    def test_a_list_reuses_documents_only_when_they_all_fit_the_bound(self):
        self.seed(6)
        for bound, cached in ((4, 0), (64, 6)):
            with self.subTest(bound=bound):
                # Indexing populates the cache; measure list() alone.
                document_cache.clear_document_cache()
                with mock.patch.object(document_cache, "MAX_DOCUMENT_CACHE", bound):
                    self.assertEqual(6, len(self.store.list()))
                    self.assertEqual(cached, document_cache.document_cache_size())


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
