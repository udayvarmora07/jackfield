"""Store contracts for purge, export, filesystem truth, husks and the index lock."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import os
import shutil
import sqlite3
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from sneck.atomic_io import mutation_lock
from sneck.tree_hash import tree_content_hash
from sneck.store import SkillNotFound, Store, StoreError
from sneck import store as store_mod


class AuditStoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(data_dir=Path(self._tmp.name) / "data")
        self.store.init_db()
        self.data_dir = Path(self.store.data_dir)

    def make_skill(self, name="demo", extra_dirs=(), links=()):
        self.store.create(name, f"{name} skill")
        skill_dir = self.data_dir / "skills" / name
        for relative in extra_dirs:
            (skill_dir / relative).mkdir(parents=True, exist_ok=True)
        for relative, target in links:
            (skill_dir / relative).parent.mkdir(parents=True, exist_ok=True)
            os.symlink(target, skill_dir / relative)
        return skill_dir

    def make_undeletable(self, path: Path) -> None:
        """Failed purges move the tree, so restore permissions on any sibling."""
        path.chmod(0o500)
        skill_dir = path.parent
        self.addCleanup(self._restore_write, skill_dir)

    @staticmethod
    def _restore_write(skill_dir: Path) -> None:
        candidates = [skill_dir, *skill_dir.parent.glob(f"{skill_dir.name}*")]
        for parent in candidates:
            if not parent.is_dir():
                continue
            for target in [parent, *(p for p in parent.rglob("*") if p.is_dir())]:
                with contextlib.suppress(OSError):
                    target.chmod(0o700)


class PurgeTransactionContractTests(AuditStoreTestCase):
    def test_purge_trash_does_not_hold_a_write_transaction_across_rmtree(self):
        for name in ("t1", "t2"):
            self.store.create(name, f"{name} skill")
            self.store.remove(name)
        real_rmtree = shutil.rmtree
        writable = []

        def probing_rmtree(path, *args, **kwargs):
            conn = sqlite3.connect(self.store.db_path, timeout=0)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.rollback()
                writable.append(True)
            except sqlite3.OperationalError:
                writable.append(False)
            finally:
                conn.close()
            return real_rmtree(path, *args, **kwargs)

        with mock.patch.object(store_mod.shutil, "rmtree", side_effect=probing_rmtree):
            purged = self.store.purge_trash()

        self.assertEqual(sorted(purged["purged"]), ["t1", "t2"])
        self.assertEqual([True, True], writable)

    def test_failed_purge_keeps_every_index_row(self):
        self.store.create("demo", "demo skill")
        self.store.remove("demo")
        with mock.patch.object(
            store_mod.shutil, "rmtree", side_effect=OSError("permission denied")
        ):
            with self.assertRaises(StoreError):
                self.store.purge_trash()
        self.assertEqual(self.store.get("demo")["status"], "trashed")
        self.assertEqual(len(self.store.trash_list()), 1)


class RemovePurgeAtomicityTests(AuditStoreTestCase):
    def test_remove_purge_never_advertises_a_destroyed_skill(self):
        skill_dir = self.make_skill(extra_dirs=["scripts"])
        (skill_dir / "scripts" / "run.sh").write_text("x", encoding="utf-8")
        self.make_undeletable(skill_dir / "scripts")

        with self.assertRaises(StoreError) as ctx:
            self.store.remove("demo", purge=True)

        self.assertIn("could not purge skill 'demo'", str(ctx.exception))
        self.assertNotIsInstance(ctx.exception, OSError)

        advertised = "demo" in [row["name"] for row in self.store.list()]
        document_exists = (skill_dir / "SKILL.md").is_file()
        self.assertEqual(
            advertised,
            document_exists,
            "a skill was advertised without a backing document, or a surviving "
            "document was dropped from the index",
        )

        # get() must agree with list() in either branch.
        if advertised:
            self.assertEqual(self.store.get("demo")["status"], "active")
        else:
            with self.assertRaises(SkillNotFound):
                self.store.get("demo")

        # doctor() must be honest about whichever branch ran.
        report = self.store.doctor()
        if advertised:
            self.assertTrue(report["ok"])
            self.assertEqual(report["transaction_artifacts"], [])
        else:
            self.assertFalse(report["ok"])
            self.assertEqual(
                report["transaction_artifacts"], [os.path.join("skills", "demo.sneck-stage")]
            )

    def test_remove_purge_keeps_the_tree_when_nothing_was_deleted(self):
        skill_dir = self.make_skill()
        with mock.patch.object(
            store_mod.shutil, "rmtree", side_effect=OSError("nfs said no")
        ):
            with self.assertRaises(StoreError) as ctx:
                self.store.remove("demo", purge=True)
        self.assertNotIsInstance(ctx.exception, OSError)
        self.assertTrue((skill_dir / "SKILL.md").is_file())
        self.assertEqual(self.store.get("demo")["status"], "active")
        self.assertEqual([r["name"] for r in self.store.list()], ["demo"])

class ExportAtomicityTests(AuditStoreTestCase):
    def test_failed_export_leaves_the_existing_archive_untouched(self):
        self.make_skill()
        target = self.store.export()
        before = target.read_bytes()
        real_open = tarfile.open

        def exploding_open(name, *args, **kwargs):
            if args and args[0] == "w:gz":
                raise OSError("simulated I/O error")
            return real_open(name, *args, **kwargs)

        with mock.patch.object(store_mod.tarfile, "open", side_effect=exploding_open):
            with self.assertRaises(OSError):
                self.store.export(dest=target)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(
            [p.name for p in target.parent.iterdir() if p.name.startswith(".")], []
        )

class ExportSymlinkTests(AuditStoreTestCase):
    def test_export_does_not_store_symlink_members(self):
        skill_dir = self.make_skill(links=[("scripts/link.sh", "real.sh")])
        (skill_dir / "scripts" / "real.sh").write_text("echo hi\n", encoding="utf-8")
        archive = self.store.export()
        with tarfile.open(archive) as tar:
            types = {member.name: member.type for member in tar.getmembers()}
        self.assertNotIn(b"2", types.values())
        self.assertIn("skills/demo/scripts/real.sh", types)

    def test_symlinked_skill_archives_round_trip(self):
        skill_dir = self.make_skill(links=[("scripts/link.sh", "real.sh")])
        (skill_dir / "scripts" / "real.sh").write_text("echo hi\n", encoding="utf-8")
        (skill_dir / "linked.md").symlink_to(skill_dir / "SKILL.md")
        archive = self.store.export()

        other = Store(data_dir=Path(self._tmp.name) / "restored")
        other.init_db()
        report = other.import_(archive)

        self.assertEqual(report["imported"], ["demo"])
        restored = Path(other.data_dir) / "skills" / "demo"
        self.assertTrue((restored / "scripts" / "real.sh").is_file())
        self.assertTrue((restored / "SKILL.md").is_file())

    def test_content_hash_ignores_symlinks_and_escaping_links(self):
        skill_dir = self.make_skill(links=[("scripts/link.sh", "real.sh")])
        (skill_dir / "scripts" / "real.sh").write_text("echo hi\n", encoding="utf-8")
        outside = Path(self._tmp.name) / "outside.txt"
        outside.write_text("SECRET\n", encoding="utf-8")
        (skill_dir / "escape.md").symlink_to(outside)

        digest = tree_content_hash(skill_dir)
        (skill_dir / "escape.md").unlink()
        self.assertEqual(
            tree_content_hash(skill_dir), digest,
            "the digest changed when the escaping symlink was removed, so it "
            "hashed bytes outside the managed root",
        )

class FilesystemTruthTests(AuditStoreTestCase):
    def test_list_get_and_search_hide_a_row_whose_directory_is_gone(self):
        self.make_skill()
        shutil.move(
            str(self.data_dir / "skills" / "demo"),
            str(Path(self._tmp.name) / "parked"),
        )

        self.assertEqual(self.store.list(), [])
        self.assertEqual(self.store.search("demo"), [])
        self.assertEqual(self.store.search(""), [])
        record = self.store.get("demo")
        self.assertFalse(record["installed"])
        self.assertIsNone(record["path"])

    def test_get_still_serves_a_trashed_skill(self):
        # The trash legitimately moves the directory away: get() stays callable
        # and reports the skill as not installed instead of raising.
        self.make_skill()
        self.store.remove("demo")
        record = self.store.get("demo")
        self.assertEqual(record["status"], "trashed")
        self.assertFalse(record["installed"])

    def test_stats_counts_only_skills_that_exist_on_disk(self):
        self.make_skill("alpha")
        self.make_skill("beta")
        shutil.move(
            str(self.data_dir / "skills" / "beta"),
            str(Path(self._tmp.name) / "parked"),
        )
        stats = self.store.stats()
        self.assertEqual(stats["active"], 1)
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["categories"], {"uncategorized": 1})

    def test_doctor_still_reports_the_ghost_row_as_drift(self):
        self.make_skill()
        shutil.move(
            str(self.data_dir / "skills" / "demo"),
            str(Path(self._tmp.name) / "parked"),
        )
        report = self.store.doctor()
        self.assertEqual(report["stale_rows"], ["demo"])
        self.assertFalse(report["ok"])


class HuskVisibilityTests(AuditStoreTestCase):
    def test_doctor_reports_a_directory_with_no_document(self):
        self.make_skill("demo")
        husk = self.data_dir / "skills" / "husk"
        (husk / "scripts").mkdir(parents=True)
        (husk / "scripts" / "run.sh").write_text("x", encoding="utf-8")

        report = self.store.doctor()

        self.assertEqual(report["orphan_dirs"], ["husk"])
        self.assertFalse(report["ok"])
        self.assertEqual(report["skills_on_disk"], 2)

    def test_resync_never_indexes_a_document_less_directory(self):
        self.make_skill("demo")
        (self.data_dir / "skills" / "husk").mkdir()
        self.store.resync()
        self.assertEqual([r["name"] for r in self.store.list()], ["demo"])
        self.assertEqual(self.store.doctor()["orphan_dirs"], ["husk"])

    def test_store_scan_still_ignores_its_own_staging_markers(self):
        self.make_skill("demo")
        (self.data_dir / "skills" / "demo.sneck-stage").mkdir()
        report = self.store.doctor()
        self.assertEqual(report["orphan_dirs"], [])
        self.assertEqual(
            report["transaction_artifacts"], [os.path.join("skills", "demo.sneck-stage")]
        )


class IndexMutationLockTests(AuditStoreTestCase):
    def test_resync_and_create_wait_for_the_shared_index_lock(self):
        self.store.create("existing", "existing skill")
        for label, call in (
            ("resync", self.store.resync),
            ("create", lambda: self.store.create("alpha", "alpha skill")),
        ):
            with self.subTest(call=label):
                lock = mutation_lock(store_mod.index_lock_path(self.store.skills_dir))
                lock.acquire()
                done = threading.Event()

                def run():
                    call()
                    done.set()

                worker = threading.Thread(target=run)
                worker.start()
                try:
                    self.assertFalse(done.wait(0.4), f"{label} ignored the index lock")
                finally:
                    lock.release()
                worker.join(timeout=30)
                self.assertTrue(done.is_set())

if __name__ == "__main__":
    unittest.main()
