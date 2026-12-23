"""Agent-scope reads: containment, drift rows and bounded document reuse."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import datetime
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import context
import sneck.path_safety as path_safety_module
from sneck import clock, document_cache, documents, loader, root_discovery, scopes
from sneck.store import SkillNotFound, Store


class ScopeReadCase(unittest.TestCase):
    """Fresh HOME and data root per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self._old = {key: os.environ.get(key) for key in ("HOME", "SNECK_DATA")}
        os.environ["HOME"] = str(self.home)
        os.environ["SNECK_DATA"] = str(self.base / "data")
        context.set_active_store(None)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        context.set_active_store(None)
        for key, old in self._old.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    @staticmethod
    def _document(name: str, description: str = "A skill for tests.") -> str:
        return f"---\nname: {name}\ndescription: {description}\n---\nbody of {name}\n"

    def _skill(self, directory: Path, name: str, *, disabled: bool = False) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        filename = "SKILL.md.disabled" if disabled else "SKILL.md"
        (directory / filename).write_text(self._document(name), encoding="utf-8")
        return directory

    def _flat_root(self, scope_id: str = "gemini") -> Path:
        return scopes.scope_by_id(scope_id).base

    def _recursive_root(self, scope_id: str = "agents") -> Path:
        return scopes.scope_by_id(scope_id).base

    def _seed_flat(self, count: int = 4, scope_id: str = "gemini") -> Path:
        root = self._flat_root(scope_id)
        for index in range(count):
            self._skill(root / f"flat-{index}", f"flat-{index}")
        return root

    def _seed_recursive(self, scope_id: str = "agents") -> Path:
        root = self._recursive_root(scope_id)
        for index in range(3):
            self._skill(root / f"top-{index}", f"top-{index}")
        for index in range(2):
            self._skill(root / "apps" / "web" / f"nested-{index}", f"nested-{index}")
        self._skill(root / "apps" / "web" / "parked", "parked", disabled=True)
        return root


class ScanScopePathTests(ScopeReadCase):
    def test_the_merged_list_never_re_derives_a_validated_path(self):
        self._seed_flat(3)
        self._seed_recursive()
        with mock.patch.object(
            path_safety_module, "contained_entry", wraps=path_safety_module.contained_entry
        ) as derive:
            rows = scopes.list_all()
        self.assertTrue(rows)
        derive.assert_not_called()

    def test_a_symlinked_scope_base_still_reports_the_resolved_base(self):
        real = self.home / "real-gemini"
        (real / "skills").mkdir(parents=True)
        (real / "skills" / "linked").mkdir()
        (real / "skills" / "linked" / "SKILL.md").write_text(
            self._document("linked"), encoding="utf-8"
        )
        (self.home / ".gemini").symlink_to(real, target_is_directory=True)
        scope = scopes.scope_by_id("gemini")
        rows = scopes.scan_scope("gemini")
        self.assertEqual(1, len(rows))
        resolved = root_discovery.resolved_root(scope)
        self.assertNotEqual(str(scope.base / "linked"), rows[0]["path"])
        self.assertEqual(str(resolved / "linked"), rows[0]["path"])
        self.assertEqual(str(resolved / "linked"), rows[0]["physical_path"])


class ScanDirTests(ScopeReadCase):
    def test_a_recursive_scan_finds_active_and_disabled_documents(self):
        root = self._seed_recursive()
        rows = loader.scan_dir(root, recursive=True)
        self.assertEqual(
            ["nested-0", "nested-1", "parked", "top-0", "top-1", "top-2"],
            sorted(r["name"] for r in rows),
        )
        self.assertEqual([1], [r["disabled"] for r in rows if r["name"] == "parked"])

    def test_the_default_recursive_scan_still_reports_the_enumerating_path(self):
        """A recursive record keeps ``str(child)``, which is *not* the resolved base.

        Only a symlinked scope base makes the two spellings differ, which is the
        case the annotated flat record must keep matching.
        """
        real = self.home / "real-agents"
        (real / "skills").mkdir(parents=True)
        self._skill(real / "skills" / "one", "one")
        self._skill(real / "skills" / "apps" / "web" / "two", "two")
        (self.home / ".agents").symlink_to(real, target_is_directory=True)
        root = scopes.scope_by_id("agents").base
        resolved = root.resolve()
        self.assertNotEqual(str(root), str(resolved))
        rows = loader.scan_dir(root, recursive=True)
        self.assertEqual(2, len(rows))
        for row in rows:
            self.assertTrue(str(row["path"]).startswith(str(root)))
            self.assertFalse(str(row["path"]).startswith(str(resolved)))


class DocumentPresenceTests(ScopeReadCase):
    def test_the_conflicting_document_state_is_still_reported(self):
        """All four presence combinations, through both the helper and the record."""
        cases = {
            "active-only": (("SKILL.md",), False, 0),
            "disabled-only": (("SKILL.md.disabled",), False, 1),
            "both": (("SKILL.md", "SKILL.md.disabled"), True, 0),
            "neither": ((), False, 0),
        }
        for label, (names, expected_conflict, expected_disabled) in cases.items():
            with self.subTest(case=label):
                skill = self.base / "skills" / label
                skill.mkdir(parents=True)
                for name in names:
                    (skill / name).write_text(self._document("one"), encoding="utf-8")
                self.assertEqual(
                    expected_conflict, documents.conflicting_documents(skill)
                )
                if not names:
                    with self.assertRaises(SkillNotFound):
                        loader.load_skill(skill)
                    self.assertTrue(
                        loader.load_skill(skill, include_husks=True)["document_missing"]
                    )
                    continue
                record = loader.load_skill(skill)
                self.assertEqual(expected_conflict, record["document_conflict"])
                self.assertEqual(expected_conflict, record["malformed"])
                self.assertEqual(expected_disabled, record["disabled"])

    @unittest.skipIf(not hasattr(os, "getuid") or os.getuid() == 0,
                     "needs POSIX permission bits and a non-root user")
    def test_a_document_in_an_unreadable_directory_is_reported_as_drift(self):
        skill = self._skill(self.base / "skills" / "locked", "locked")
        os.chmod(skill, 0o000)
        self.addCleanup(os.chmod, skill, 0o700)
        record = loader.load_skill(skill)
        self.assertTrue(record["malformed"])
        self.assertTrue(record["decode_error"])
        self.assertEqual("", record["body"])


class ScopeReadDriftTests(ScopeReadCase):
    def test_a_skill_linking_out_of_its_scope_is_still_reported_as_drift(self):
        root = self._flat_root("gemini")
        root.mkdir(parents=True, exist_ok=True)
        outside = self.base / "outside" / "escaped"
        outside.mkdir(parents=True)
        (outside / "SKILL.md").write_text(self._document("escaped"), encoding="utf-8")
        (root / "escaped").symlink_to(outside, target_is_directory=True)
        rows = {r["name"]: r for r in scopes.scan_scope("gemini")}
        self.assertIn("escaped", rows)
        row = rows["escaped"]
        self.assertTrue(row.get("link_escape"))
        self.assertTrue(row["malformed"])
        self.assertIn("invalid", row["instance_states"])
        self.assertEqual(str(root / "escaped"), row["path"])


class ScopeRowShapeTests(ScopeReadCase):
    def test_a_scope_row_keeps_its_documented_fields(self):
        self._seed_flat(2)
        row = scopes.scan_scope("gemini")[0]
        for field in (
            "name", "scope", "scope_label", "path", "physical_root", "physical_path",
            "status", "description", "body", "category", "tokens", "tokens_method",
            "tokens_pct", "chars", "root_availability", "discovery_recursive",
            "consumer", "content_hash", "metadata_hash", "provenance",
            "portable_frontmatter", "frontmatter_extensions", "malformed",
            "addressable", "disabled", "document_missing", "decode_error",
            "document_conflict", "missing_required", "instance_states",
            "instance_state", "effective_state",
        ):
            self.assertIn(field, row)

    def test_a_global_row_carries_its_scope_and_consumer(self):
        store = Store()
        store.init_db()
        store.create("global-one", "A global skill for the read path tests.")
        context.set_active_store(store)
        row = scopes.scan_scope("global")[0]
        self.assertEqual("global", row["scope"])
        self.assertEqual("sneck", row["consumer"])
        self.assertTrue(row["tokens"] > 0)
        self.assertEqual(
            ["global-one"], [r["name"] for r in scopes.list_all()]
        )


class DocumentReuseWarmTests(ScopeReadCase):
    def setUp(self):
        super().setUp()
        document_cache.clear_document_cache()
        self.addCleanup(document_cache.clear_document_cache)

    def _derived_calls(self, run):
        """Count ``loader.parse_frontmatter`` calls made by *run*."""
        real = loader.parse_frontmatter
        seen: list[str] = []

        def counting(text):
            seen.append(text[:40])
            return real(text)

        with mock.patch.object(loader, "parse_frontmatter", counting):
            rows = run()
        return rows, seen

    def test_a_warm_repeated_merged_read_re_derives_no_document(self):
        self._seed_flat(4)
        self._seed_recursive()
        rows1, first = self._derived_calls(scopes.list_all)
        rows2, second = self._derived_calls(scopes.list_all)
        self.assertTrue(rows1)
        self.assertEqual(len(rows1), len(rows2))
        self.assertEqual(len(rows1), len(first), "one derivation per row, per request")
        self.assertEqual([], second, "a warm request re-parsed every document")

    def test_the_cache_is_bounded(self):
        document_cache.clear_document_cache()
        self.addCleanup(document_cache.clear_document_cache)
        root = self._seed_flat(12)
        documents = sorted(p for p in root.iterdir() if p.is_dir())
        self.assertEqual(12, len(documents))
        with mock.patch.object(document_cache, "MAX_DOCUMENT_CACHE", 5):
            for skill_dir in documents:
                loader.load_skill(skill_dir)
            self.assertEqual(5, document_cache.document_cache_size())
            for skill_dir in documents:
                loader.load_skill(skill_dir)
            self.assertEqual(5, document_cache.document_cache_size())
        # With the bound restored the same twelve all fit again.
        document_cache.clear_document_cache()
        for skill_dir in documents:
            loader.load_skill(skill_dir)
        self.assertEqual(12, document_cache.document_cache_size())


class DocumentReuseStaysAuthoritativeTests(ScopeReadCase):
    """The filesystem stays the source of truth through the reuse."""

    def setUp(self):
        super().setUp()
        document_cache.clear_document_cache()
        self.addCleanup(document_cache.clear_document_cache)

    def test_a_same_size_edit_with_a_restored_mtime_is_still_observed(self):
        skill = self._skill(self.base / "skills" / "mutate", "mutate")
        document = skill / "SKILL.md"
        scopes.list_all()
        loader.load_skill(skill)
        before = document.stat()
        original = document.read_text(encoding="utf-8")
        edited = original.replace("A skill for tests.", "B skill for testz.")
        self.assertEqual(len(original), len(edited))
        document.write_text(edited, encoding="utf-8")
        os.utime(document, ns=(before.st_atime_ns, before.st_mtime_ns))
        after = document.stat()
        self.assertEqual(before.st_size, after.st_size)
        self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)
        record = loader.load_skill(skill)
        self.assertEqual("B skill for testz.", record["description"])

    def test_a_deleted_document_is_not_served_from_the_cache(self):
        skill = self._skill(self.base / "skills" / "gone", "gone")
        self.assertFalse(loader.load_skill(skill)["malformed"])
        (skill / "SKILL.md").unlink()
        with self.assertRaises(SkillNotFound):
            loader.load_skill(skill)

    def test_a_second_document_appearing_after_the_cache_is_warm_is_reported(self):
        skill = self._skill(self.base / "skills" / "twin", "twin")
        self.assertFalse(loader.load_skill(skill)["document_conflict"])
        (skill / "SKILL.md.disabled").write_bytes((skill / "SKILL.md").read_bytes())
        record = loader.load_skill(skill)
        self.assertTrue(record["document_conflict"])
        self.assertTrue(record["malformed"])

    def test_toggling_the_document_name_after_the_cache_is_warm_is_observed(self):
        skill = self._skill(self.base / "skills" / "parked", "parked")
        self.assertEqual(0, loader.load_skill(skill)["disabled"])
        (skill / "SKILL.md").rename(skill / "SKILL.md.disabled")
        record = loader.load_skill(skill)
        self.assertEqual(1, record["disabled"])
        self.assertFalse(record["document_conflict"])

    def test_a_hit_hands_out_a_record_the_cache_never_sees_again(self):
        skill = self._skill(self.base / "skills" / "one", "one")
        warm = loader.load_skill(skill)  # miss
        self.assertEqual("one", warm["portable_frontmatter"]["name"])
        warm["provenance"]["scope"] = "gemini"
        warm["portable_frontmatter"]["name"] = "hijacked"
        warm["name"] = "hijacked"
        warm["malformed"] = True
        warm["missing_required"].append("INJECTED")
        again = loader.load_skill(skill)  # hit
        self.assertIsNot(again, warm)
        self.assertEqual("one", again["name"])
        self.assertIsNone(again["provenance"]["scope"])
        self.assertEqual("one", again["portable_frontmatter"]["name"])
        self.assertFalse(again["malformed"])
        self.assertEqual([], again["missing_required"])
        again["provenance"]["scope"] = "gemini"
        again["portable_frontmatter"]["name"] = "hijacked"
        again["missing_required"].append("INJECTED")
        third = loader.load_skill(skill)
        self.assertIsNone(third["provenance"]["scope"])
        self.assertEqual("one", third["portable_frontmatter"]["name"])
        self.assertEqual([], third["missing_required"])

    def test_two_undecodable_documents_sharing_replacement_text_stay_distinct(self):
        skill = self.base / "skills" / "latin"
        skill.mkdir(parents=True)
        document = skill / "SKILL.md"
        lossy: dict[str, str] = {}
        for bad in (b"\xe9", b"\xe8"):
            document.write_bytes(
                b"---\nname: latin\ndescription: caf" + bad + b"\n---\n"
            )
            lossy[bad.hex()] = documents.read_skill_text(document)[0]
            record = loader.load_skill(skill)
            self.assertTrue(record["malformed"], bad)
            self.assertIn(f"0x{bad.hex()}", record["decode_error"])
            self.assertIn(f"0x{bad.hex()}", loader.load_skill(skill)["decode_error"])
        # Both render identically, so only the decode reason separates them.
        self.assertEqual(lossy["e9"], lossy["e8"])

    def test_the_record_reports_the_spelling_the_caller_addressed(self):
        real = self.home / "real-gemini"
        (real / "skills").mkdir(parents=True)
        self._skill(real / "skills" / "one", "one")
        (self.home / ".gemini").symlink_to(real, target_is_directory=True)
        scope = scopes.scope_by_id("gemini")
        self.assertNotEqual(str(scope.base), str(scope.base.resolve()))
        through_scan = loader.load_skill(scope.base.resolve() / "one")
        through_record = loader.load_skill(scope.base / "one")
        self.assertEqual(
            str(scope.base.resolve() / "one"), through_scan["provenance"]["path"]
        )
        self.assertEqual(str(scope.base / "one"), through_record["provenance"]["path"])

    def test_a_registry_provenance_sidecar_appearing_later_is_reported(self):
        import hashlib
        import json

        from sneck import registry

        skill = self._skill(self.base / "skills" / "fetched", "fetched")
        self.assertNotIn("registry_provenance", loader.load_skill(skill))
        raw = (skill / "SKILL.md").read_bytes()
        files = [
            {
                "path": "SKILL.md",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "contents": raw.decode("utf-8"),
            }
        ]
        provenance = {
            "version": 1,
            "kind": "skills.sh",
            "id": "owner/repo/fetched",
            "source": "owner/repo",
            "slug": "fetched",
            "page_url": "https://skills.sh/owner/repo/fetched",
            "api_url": "https://skills.sh/api/download/owner/repo/fetched",
            "remote_hash": None,
            "remote_hash_verified": False,
            "registry_hash": "0" * 64,
            "local_snapshot_hash": registry.snapshot_hash(files),
            "hash_verified": False,
            "fetched_at": "2026-01-01T00:00:00Z",
            "cache_state": "miss",
            "normalization": None,
            "files": [{key: entry[key] for key in ("path", "sha256", "bytes")} for entry in files],
        }
        (skill / registry.PROVENANCE_FILENAME).write_text(
            json.dumps(provenance), encoding="utf-8"
        )
        record = loader.load_skill(skill)
        self.assertIn("registry_provenance", record)
        self.assertEqual("owner/repo", record["registry_provenance"]["source"])
        self.assertFalse(record["malformed"])
        (skill / registry.PROVENANCE_FILENAME).unlink()
        self.assertNotIn("registry_provenance", loader.load_skill(skill))

    def test_a_malformed_sidecar_after_a_warm_read_is_reported_as_drift(self):
        from sneck import registry

        skill = self._skill(self.base / "skills" / "drifted", "drifted")
        self.assertFalse(loader.load_skill(skill)["malformed"])
        (skill / registry.PROVENANCE_FILENAME).write_text("{not json", encoding="utf-8")
        record = loader.load_skill(skill)
        self.assertTrue(record["malformed"])
        self.assertIn("registry_provenance_error", record)
        self.assertNotIn("registry_provenance", record)

    def test_a_reused_record_equals_a_fresh_one_and_shares_no_container(self):
        skill = self.base / "skills" / "deep"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\nname: deep\ndescription: Nested.\nmetadata:\n  category: c\n"
            "extra:\n  - one\n  - two\n---\nbody\n",
            encoding="utf-8",
        )
        cold = loader.load_skill(skill)
        first = loader.load_skill(skill)
        second = loader.load_skill(skill)
        cold.pop("observed_at")
        self.assertEqual(cold, {k: v for k, v in first.items() if k != "observed_at"})
        containers = [k for k, v in first.items() if isinstance(v, (dict, list))]
        self.assertIn("portable_frontmatter", containers)
        for key in containers:
            with self.subTest(key=key):
                self.assertIsNot(first[key], second[key])
        self.assertIsNot(
            first["portable_frontmatter"]["metadata"],
            second["portable_frontmatter"]["metadata"],
        )


class ReuseAboveTheBoundTests(ScopeReadCase):
    def setUp(self):
        super().setUp()
        document_cache.clear_document_cache()
        self.addCleanup(document_cache.clear_document_cache)

    def _derived_calls(self, run):
        real = loader.parse_frontmatter
        seen: list[str] = []

        def counting(text):
            seen.append(text[:40])
            return real(text)

        with mock.patch.object(loader, "parse_frontmatter", counting):
            rows = run()
        return rows, len(seen)

    def test_a_scan_beyond_the_bound_publishes_nothing_and_reuses_nothing(self):
        root = self._seed_flat(40)
        with mock.patch.object(document_cache, "MAX_DOCUMENT_CACHE", 8):
            rows, first = self._derived_calls(lambda: loader.scan_dir(root))
            self.assertEqual(40, len(rows))
            self.assertEqual(40, first)
            self.assertEqual(0, document_cache.document_cache_size())
            rows2, second = self._derived_calls(lambda: loader.scan_dir(root))
            self.assertEqual(40, len(rows2))
            self.assertEqual(40, second, "reuse must not thrash; it must be off")
            self.assertEqual(0, document_cache.document_cache_size())

    def test_documents_already_retained_count_against_the_bound(self):
        first = self._seed_flat(4, "gemini")
        second = self._seed_flat(4, "commandcode")
        with mock.patch.object(document_cache, "MAX_DOCUMENT_CACHE", 6):
            loader.scan_dir(first)
            self.assertEqual(4, document_cache.document_cache_size())
            self.assertEqual(4, len(loader.scan_dir(second)))
            self.assertEqual(4, document_cache.document_cache_size())


class ObservedAtRefreshTests(ScopeReadCase):
    def setUp(self):
        super().setUp()
        document_cache.clear_document_cache()
        self.addCleanup(document_cache.clear_document_cache)

    @contextlib.contextmanager
    def _frozen_clock(self, moment: str = "2026-10-05T18:00:00"):
        """Yield a setter for the instant ``clock`` reports."""
        holder = [moment]

        class Frozen(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.datetime.fromisoformat(holder[0]).replace(tzinfo=tz)

        with mock.patch.object(clock, "datetime", Frozen):
            yield lambda value: holder.__setitem__(0, value)

    def test_a_reused_record_is_re_stamped_with_the_time_of_the_read(self):
        skill = self._skill(self.base / "skills" / "one", "one")
        with self._frozen_clock("2026-10-05T18:08:28") as at:
            first = loader.load_skill(skill)
            at("2026-10-05T18:08:31")
            second = loader.load_skill(skill)
        self.assertEqual("2026-10-05T18:08:28Z", first["observed_at"])
        self.assertEqual("2026-10-05T18:08:31Z", second["observed_at"])
        self.assertEqual(1, document_cache.document_cache_size(), "the second read was a hit")
        for field in (
            "content_hash", "metadata_hash", "description", "body", "tokens",
            "category", "portable_frontmatter", "frontmatter_extensions",
        ):
            self.assertEqual(first[field], second[field], field)

    def test_the_global_store_path_reports_a_current_observation(self):
        store = Store()
        store.init_db()
        store.create("global-one", "A global skill for the observation tests.")
        context.set_active_store(store)
        with self._frozen_clock("2026-10-05T18:00:00") as at:
            first = store.list()[0]
            at("2026-10-05T18:00:07")
            second = store.list()[0]
        self.assertEqual("2026-10-05T18:00:00Z", first["observed_at"])
        self.assertEqual("2026-10-05T18:00:07Z", second["observed_at"])


class ScopeEntryAnnotationTests(ScopeReadCase):
    def test_annotation_fills_defaults_skips_invalid_names_and_stamps_provenance(self):
        scope = scopes.scope_by_id("gemini")
        base = scope.base
        base.mkdir(parents=True, exist_ok=True)
        expected_path = Path(os.path.realpath(base)) / "demo"
        entries = [
            {"name": "bad name"},
            {"name": "demo", "provenance": {"scope": None, "consumer": None}},
        ]
        try:
            scopes._annotate_scope_entries(entries, scope, str(base.resolve()))
        except Exception as exc:
            self.fail(f"_annotate_scope_entries raised {type(exc).__name__}: {exc}")

        row = entries[1]
        self.assertEqual(row.get("scope"), "gemini")
        self.assertEqual(row.get("scope_label"), "Gemini CLI")
        self.assertEqual(row.get("path"), str(expected_path))
        self.assertEqual(row.get("physical_root"), str(base.resolve()))
        self.assertEqual(row.get("physical_path"), str(expected_path))
        self.assertEqual(row.get("status"), "active")
        self.assertEqual(row.get("tokens_pct"), 0)
        self.assertEqual(row.get("chars"), 0)
        self.assertEqual(row.get("root_availability"), "writable")
        self.assertFalse(row.get("discovery_recursive"))
        self.assertEqual(row.get("consumer"), "gemini")
        provenance = row.get("provenance") or {}
        self.assertEqual(provenance.get("scope"), "gemini")
        self.assertEqual(provenance.get("consumer"), "gemini")


class ReaderDirectorySelectionTests(ScopeReadCase):
    def _symlink(self, target: Path, link: Path) -> None:
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            link.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlinks are unavailable on this platform: {exc}")

    def _reader(self, scope_id: str, name: str, target: Path) -> Path:
        try:
            return scopes.reader_directory(scope_id, name, str(target))
        except Exception as exc:
            self.fail(
                f"reader_directory({scope_id!r}, {name!r}) raised "
                f"{type(exc).__name__}: {exc}"
            )

    def _refused(self, scope_id: str, name: str, target: Path) -> None:
        try:
            result = scopes.reader_directory(scope_id, name, str(target))
        except SkillNotFound:
            return
        except Exception as exc:
            self.fail(
                f"expected SkillNotFound, got {type(exc).__name__}: {exc}"
            )
        self.fail(f"expected SkillNotFound for {target!r}, got {result!r}")

    def test_reader_directory_accepts_both_spellings_under_a_symlinked_root(self):
        real = self.base / "dotfiles" / "gemini"
        self._skill(real / "skills" / "demo", "demo")
        self._symlink(real, self.home / ".gemini")
        scope = scopes.scope_by_id("gemini")
        expected = (real / "skills" / "demo").resolve()
        self.assertEqual(self._reader("gemini", "demo", scope.base / "demo"), expected)
        root = Path(os.path.realpath(scope.base))
        self.assertEqual(self._reader("gemini", "demo", root / "demo"), expected)

    def test_reader_directory_refuses_another_name_and_parent_segments(self):
        base = self._flat_root("gemini")
        self._skill(base / "demo", "demo")
        self._skill(base / "other", "other")
        self._refused("gemini", "demo", base / "other")

        root = self._recursive_root("cursor")
        self._skill(root / "nested-demo", "nested-demo")
        (root / "sub").mkdir()
        target = root / "sub" / ".." / "nested-demo"
        self.assertIn("..", target.parts)
        self._refused("cursor", "nested-demo", target)

    def test_recursive_reader_refuses_a_nested_entry_below_a_directory_link(self):
        root = self._recursive_root("cursor")
        self._skill(root / "origin" / "nested", "nested")
        (root / "safe").mkdir(parents=True)
        self._symlink(root / "origin", root / "safe" / "linked")
        target = root / "safe" / "linked" / "nested"
        self._refused("cursor", "nested", target)

    def test_non_commandcode_reader_may_descend_below_a_skill_folder(self):
        root = self._recursive_root("cursor")
        self._skill(root / "outer", "outer")
        self._skill(root / "outer" / "inner", "inner")
        target = root / "outer" / "inner"
        expected = Path(os.path.realpath(target))
        self.assertEqual(self._reader("cursor", "inner", target), expected)

    def test_commandcode_reader_stops_below_an_existing_skill_document(self):
        root = self._recursive_root("commandcode")
        self._skill(root / "outer", "outer")
        self._skill(root / "outer" / "inner", "inner")
        self._refused("commandcode", "inner", root / "outer" / "inner")

    def test_direct_symlink_entries_follow_recursive_and_consumer_rules(self):
        for scope_id, allowed in (
            ("gemini", True),
            ("cursor", False),
            ("commandcode", True),
        ):
            with self.subTest(scope=scope_id):
                root = Path(scopes.scope_by_id(scope_id).base)
                real = root / "real"
                self._skill(real, "real")
                link = root / "alias"
                self._symlink(real, link)
                if allowed:
                    self.assertEqual(
                        self._reader(scope_id, "alias", link),
                        Path(os.path.realpath(real)),
                    )
                else:
                    self._refused(scope_id, "alias", link)


if __name__ == "__main__":
    unittest.main()
