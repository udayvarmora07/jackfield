"""Unit tests for the Store and its helpers.

Hermetic: every test uses an isolated $SKILLS_MANAGER_DATA tmp dir.
Filesystem is the source of truth; the DB is only an index.

Run:  python3 -m unittest discover -s tests -v
"""

import contextlib
import io
import os
import shutil
import sqlite3
import tarfile
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from skillsmgr.frontmatter import dump_frontmatter, parse_frontmatter
from skillsmgr.loader import load_skill
from skillsmgr.scopes import known_scopes
from skillsmgr.search import rank_results
from skillsmgr import atomic_io, context, scopes, store as store_module
from skillsmgr.store import (
    SkillNotFound,
    Store,
    StoreError,
    StoreLayoutError,
    list_snapshots,
    read_snapshot,
    write_snapshot,
)
from skillsmgr.validator import description_score, validate_skill, validate_text


def _skill_body(name="demo", description="Demo skill"):
    return dump_frontmatter(
        {
            "name": name,
            "description": description,
            "license": "",
            "compatibility": "",
            "version": "",
            "allowed_tools": "",
        },
    ) + "# Demo\n\nBody text.\n"


class IsolatedStoreTestCase(unittest.TestCase):
    """Base: fresh $SKILLS_MANAGER_DATA per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        os.environ["SKILLS_MANAGER_DATA"] = self._tmp.name
        self.store = Store()
        self.store.init_db()

    def make_skill_dir(self, name, text):
        d = Path(self._tmp.name) / name
        d.mkdir(exist_ok=True)
        (d / "SKILL.md").write_text(text, encoding="utf-8")
        return d


class TestCreateGetList(IsolatedStoreTestCase):
    def test_create_rejects_duplicate(self):
        self.store.create("demo", "Demo skill")
        with self.assertRaises(StoreError):
            self.store.create("demo", "Other description")


class TestEditToggle(IsolatedStoreTestCase):
    def test_toggle_rolls_back_document_when_history_fails(self):
        self.store.create("demo", "Demo skill")
        skill_dir = self.store.skills_dir / "demo"
        for enable in (False, True):
            if enable:
                self.store.disable("demo")
            with mock.patch.object(self.store, "_commit_history", side_effect=StoreError("history failed")):
                with self.assertRaisesRegex(StoreError, "history failed"):
                    (self.store.enable if enable else self.store.disable)("demo")
            self.assertEqual((skill_dir / "SKILL.md").is_file(), not enable)
            self.assertEqual((skill_dir / "SKILL.md.disabled").is_file(), enable)
            self.assertEqual(bool(self.store.get("demo")["disabled"]), enable)

    def test_toggle_reports_blocked_rollback(self):
        self.store.create("demo", "Demo skill")
        toggle = store_module.toggle_document
        calls = 0

        def fail_rollback(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                return toggle(*args, **kwargs)
            raise StoreError("rollback blocked")

        with mock.patch.object(self.store, "_commit_history", side_effect=StoreError("history failed")):
            with mock.patch.object(store_module, "toggle_document", side_effect=fail_rollback):
                with self.assertRaisesRegex(StoreError, "rollback blocked.*history failed"):
                    self.store.disable("demo")
        self.assertTrue((self.store.skills_dir / "demo" / "SKILL.md.disabled").is_file())

    def test_edit_preserves_unknown_client_frontmatter(self):
        source = self.make_skill_dir(
            "custom",
            "---\nname: custom\ndescription: Original\nclient-x:\n  mode: strict\n  flags: [a, b]\n---\nbody\n",
        )
        self.store.add(source)

        self.store.edit("custom", description="Updated")

        text = (self.store.skills_dir / "custom" / "SKILL.md").read_text(encoding="utf-8")
        data, _ = parse_frontmatter(text)
        self.assertEqual(data["description"], "Updated")
        self.assertEqual(data["client-x"], {"mode": "strict", "flags": ["a", "b"]})

    def test_doctor_reports_a_directory_holding_both_documents(self):
        self.store.create("demo", "Demo skill")
        (self.store.skills_dir / "demo" / "SKILL.md.disabled").write_text(
            _skill_body(name="demo", description="Second copy"), encoding="utf-8"
        )

        report = self.store.doctor()

        self.assertFalse(report["ok"])
        self.assertEqual(report["conflicting_documents"], ["demo"])

    def test_edit_preserves_original_when_atomic_replacement_fails(self):
        self.store.create("demo", "Demo skill", body="Original body")
        original = (self.store.skills_dir / "demo" / "SKILL.md").read_text(encoding="utf-8")

        with mock.patch("skillsmgr.store.os.replace", side_effect=OSError("replace failed")):
            with self.assertRaises(StoreError):
                self.store.edit("demo", description="Changed")

        self.assertEqual(
            (self.store.skills_dir / "demo" / "SKILL.md").read_text(encoding="utf-8"),
            original,
        )
        self.assertEqual(self.store.get("demo")["description"], "Demo skill")

    def test_edit_rolls_back_when_index_update_fails(self):
        self.store.create("demo", "Demo skill", body="Original body")
        original = (self.store.skills_dir / "demo" / "SKILL.md").read_text(encoding="utf-8")
        with closing(sqlite3.connect(self.store.db_path)) as conn, conn:
            conn.execute("CREATE TRIGGER refuse BEFORE UPDATE ON skills "
                         "BEGIN SELECT RAISE(ABORT, 'index refused'); END")

        with self.assertRaisesRegex(StoreError, "index refused"):
            self.store.edit("demo", description="Changed")

        self.assertEqual(
            (self.store.skills_dir / "demo" / "SKILL.md").read_text(encoding="utf-8"),
            original,
        )

    def test_concurrent_edits_leave_one_complete_document(self):
        self.store.create("demo", "Demo skill", body="Original body")
        errors = []

        def edit(description):
            try:
                Store(data_dir=self.store.data_dir).edit("demo", description=description)
            except Exception as exc:  # pragma: no cover - assertion below reports the error
                errors.append(exc)

        threads = [
            threading.Thread(target=edit, args=(f"Description {index}",))
            for index in range(8)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        self.assertEqual(errors, [])
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        loaded = self.store.get("demo")
        self.assertIn(loaded["description"], {f"Description {index}" for index in range(8)})
        self.assertTrue((self.store.skills_dir / "demo" / "SKILL.md").read_text(encoding="utf-8").endswith("\n"))


    def test_remove_waits_for_an_add_of_the_same_skill_to_finish(self):
        # Otherwise remove() can carry a half-copied tree to the trash.
        source = Path(self._tmp.name) / "racing"
        source.mkdir(parents=True)
        (source / "SKILL.md").write_text(_skill_body("racing"), encoding="utf-8")
        copying, release, removed = threading.Event(), threading.Event(), threading.Event()
        real_copytree = shutil.copytree
        errors = []

        def paused_copytree(*args, **kwargs):
            copying.set()
            release.wait(timeout=10)
            return real_copytree(*args, **kwargs)

        def add():
            try:
                self.store.add(source, name="racing")
            except Exception as exc:  # pragma: no cover - asserted below
                errors.append(exc)

        def remove():
            try:
                self.store.remove("racing")
            except Exception as exc:  # pragma: no cover - asserted below
                errors.append(exc)
            finally:
                removed.set()

        with mock.patch("skillsmgr.store.shutil.copytree", side_effect=paused_copytree):
            adder = threading.Thread(target=add)
            adder.start()
            self.assertTrue(copying.wait(timeout=10))
            remover = threading.Thread(target=remove)
            remover.start()
            raced = removed.wait(timeout=0.5)
            release.set()
            adder.join(timeout=10)
            remover.join(timeout=10)

        self.assertFalse(raced, "remove() ran while add() was still copying")
        self.assertEqual(errors, [])
        self.assertEqual([row["name"] for row in self.store.trash_list()], ["racing"])
        self.assertTrue(self.store.doctor()["ok"])

    def test_add_leaves_no_staging_directory_and_fails_cleanly(self):
        source = Path(self._tmp.name) / "incoming"
        source.mkdir(parents=True)
        (source / "SKILL.md").write_text(_skill_body("staged"), encoding="utf-8")

        with mock.patch("skillsmgr.store.os.replace", side_effect=OSError("replace failed")):
            with self.assertRaises(StoreError) as ctx:
                self.store.add(source, name="staged")
        self.assertIn("could not install skill 'staged'", str(ctx.exception))
        self.assertFalse((self.store.skills_dir / "staged").exists())
        self.assertEqual(
            sorted(p.name for p in self.store.skills_dir.iterdir()), []
        )
        self.assertTrue(self.store.doctor()["ok"])


class TestAddTransactions(IsolatedStoreTestCase):
    def setUp(self):
        super().setUp()
        self.source = self.make_skill_dir("incoming", _skill_body("demo"))

    def test_history_failure_leaves_no_published_skill_or_index(self):
        with mock.patch.object(self.store, "_history", side_effect=sqlite3.OperationalError("history failed")):
            with self.assertRaisesRegex(StoreError, "history failed"):
                self.store.add(self.source, name="demo")
        self.assertTrue((self.source / "SKILL.md").is_file())
        self.assertFalse((self.store.skills_dir / "demo").exists())
        self.assertEqual(self.store.list(), [])
        with self.assertRaises(SkillNotFound):
            self.store.get("demo")
        self.assertEqual(self.store.history("demo"), [])
        self.assertEqual(list(self.store.skills_dir.iterdir()), [])

    def test_publish_failure_rolls_back_index_and_history(self):
        with mock.patch("skillsmgr.store.os.replace", side_effect=OSError("publish failed")):
            with self.assertRaisesRegex(StoreError, "publish failed"):
                self.store.add(self.source, name="demo")
        self.assertTrue((self.source / "SKILL.md").is_file())
        self.assertFalse((self.store.skills_dir / "demo").exists())
        self.assertEqual(self.store.list(), [])
        with self.assertRaises(SkillNotFound):
            self.store.get("demo")
        self.assertEqual(self.store.history("demo"), [])

    def test_commit_failure_preserves_published_skill_and_reports_repair(self):
        connect = self.store._connect

        class FailedCommit:
            def __init__(self):
                self.conn = connect()

            def __getattr__(self, name):
                return getattr(self.conn, name)

            def commit(self):
                raise sqlite3.OperationalError("commit failed")

        with mock.patch.object(self.store, "_connect", side_effect=FailedCommit):
            with self.assertRaisesRegex(StoreError, "was installed.*db resync"):
                self.store.add(self.source, name="demo")
        self.assertTrue((self.store.skills_dir / "demo" / "SKILL.md").is_file())
        self.assertEqual(self.store.history("demo"), [])
        self.assertEqual(self.store.list(), [])
        self.store.resync()
        self.assertEqual([row["name"] for row in self.store.list()], ["demo"])


class TestTrash(IsolatedStoreTestCase):
    def test_restore_prefix_collision(self):
        """Restoring 'demo' must not match trashed 'demo-x'."""
        self.store.create("demo", "Demo skill")
        self.store.create("demo-x", "Demo x skill")
        self.store.remove("demo-x")
        self.store.remove("demo")
        self.store.restore("demo")
        self.assertEqual(self.store.get("demo")["description"], "Demo skill")
        self.assertEqual(len(self.store.trash_list()), 1)


    def test_restore_reports_a_lost_trash_copy_as_a_store_error(self):
        self.store.create("demo", "Demo skill")
        self.store.remove("demo")
        source = next(p for p in self.store.trash_dir.iterdir() if p.is_dir())

        with mock.patch("skillsmgr.atomic_io.rename_new_directory", side_effect=FileNotFoundError("gone")):
            with self.assertRaises(StoreError) as ctx:
                self.store.restore("demo")
        self.assertIn("cannot restore 'demo'", str(ctx.exception))
        self.assertTrue(source.exists())

    def test_resync_repairs_a_trashed_row_with_no_trash_copy(self):
        self.store.create("demo", "Demo skill")
        self.store.remove("demo")
        shutil.rmtree(self.store.trash_dir)

        report = self.store.resync()

        self.assertEqual(report["removed"], 1)
        self.assertEqual(self.store.trash_list(), [])
        self.assertTrue(self.store.doctor()["ok"])

    def test_purge_trash_waits_for_a_restore_in_progress(self):
        # Both consume the same trash entries.
        self.store.create("demo", "Demo skill")
        self.store.remove("demo")
        moving, release, purged = threading.Event(), threading.Event(), threading.Event()
        real_rename = atomic_io.rename_new_directory
        outcome = {}

        def paused_rename(source, destination):
            moving.set()
            release.wait(timeout=10)
            return real_rename(source, destination)

        def purge():
            outcome["purged"] = self.store.purge_trash()["purged"]
            purged.set()

        with mock.patch("skillsmgr.atomic_io.rename_new_directory", side_effect=paused_rename):
            restorer = threading.Thread(target=self.store.restore, args=("demo",))
            restorer.start()
            self.assertTrue(moving.wait(timeout=10))
            purger = threading.Thread(target=purge)
            purger.start()
            raced = purged.wait(timeout=0.5)
            release.set()
            restorer.join(timeout=10)
            purger.join(timeout=10)

        self.assertFalse(raced, "purge_trash ran while a restore was moving the entry")
        self.assertEqual(outcome["purged"], [])
        self.assertEqual(self.store.get("demo")["description"], "Demo skill")


class TestArchivesAndRecovery(IsolatedStoreTestCase):
    def test_full_export_import_restores_trash_and_templates(self):
        self.store.create("keep", "Keeper skill")
        self.store.create("goner", "Doomed skill")
        self.store.remove("goner")
        (self.store.templates_dir / "tmpl.md").write_text("# T\n", encoding="utf-8")
        dest = Path(self._tmp.name) / "full.tar.gz"
        self.store.export(dest=str(dest), full=True)
        self.store.remove("keep", purge=True)
        self.store.purge_trash()
        (self.store.templates_dir / "tmpl.md").unlink()
        result = self.store.import_(str(dest), full=True)
        self.assertIn("keep", result["imported"])
        self.assertEqual(len(result["restored_trash"]), 1)
        self.assertEqual(result["restored_templates"], ["tmpl.md"])
        self.assertEqual(len(self.store.trash_list()), 1)
        self.assertTrue((self.store.templates_dir / "tmpl.md").is_file())

    def test_full_import_rejects_slim_archive(self):
        self.store.create("demo", "Demo skill", body="Hello.")
        dest = Path(self._tmp.name) / "slim.tar.gz"
        self.store.export(dest=str(dest))
        with self.assertRaises(StoreError):
            self.store.import_(str(dest), full=True)

    def test_plain_import_ignores_full_payload(self):
        self.store.create("keep", "Keeper skill")
        self.store.create("goner", "Doomed skill")
        self.store.remove("goner")
        dest = Path(self._tmp.name) / "full2.tar.gz"
        self.store.export(dest=str(dest), full=True)
        self.store.remove("keep", purge=True)
        self.store.purge_trash()
        result = self.store.import_(str(dest))
        self.assertIn("keep", result["imported"])
        self.assertNotIn("restored_trash", result)
        self.assertEqual(self.store.trash_list(), [])

    def test_create_rolls_back_on_a_driver_failure_as_a_clean_error(self):
        # The history write comes last, after the file and the index row exist.
        with closing(sqlite3.connect(self.store.db_path)) as conn, conn:
            conn.execute("CREATE TRIGGER refuse BEFORE INSERT ON history "
                         "BEGIN SELECT RAISE(ABORT, 'history failed'); END")

        with self.assertRaisesRegex(StoreError, "could not record history for 'demo'"):
            self.store.create("demo", "Demo skill")

        self.assertFalse((self.store.skills_dir / "demo").exists())
        self.assertEqual(self.store.list(), [])

    def test_create_works_on_a_fresh_data_dir_without_init_db(self):
        fresh = Store(data_dir=Path(self._tmp.name) / "fresh")

        created = fresh.create("alpha", "A skill made on a fresh store")

        self.assertEqual(created["name"], "alpha")
        self.assertTrue((fresh.skills_dir / "alpha" / "SKILL.md").is_file())
        self.assertEqual([row["name"] for row in fresh.list()], ["alpha"])
        self.assertEqual([row["action"] for row in fresh.history("alpha")], ["create"])
        self.assertTrue(fresh.doctor()["ok"])

    def test_doctor_reports_transaction_artifacts_snapshot_issues_and_drift(self):
        self.store.create("demo", "Demo skill", body="Original body")
        skill_file = self.store.skills_dir / "demo" / "SKILL.md"
        skill_file.write_text(skill_file.read_text(encoding="utf-8") + "changed\n", encoding="utf-8")
        (self.store.skills_dir / ".demo.skillsmgr-stage").mkdir()
        snapshot_dir = self.store.data_dir / "snapshots" / "global" / "demo"
        snapshot_dir.mkdir(parents=True)
        (snapshot_dir / "not-a-snapshot.md").write_text("stale", encoding="utf-8")

        report = self.store.doctor()

        self.assertFalse(report["ok"])
        self.assertIn("demo", report["filesystem_index_drift"])
        self.assertTrue(report["transaction_artifacts"])
        self.assertTrue(report["temporary_files"])
        self.assertTrue(report["stale_snapshots"])


class TestSnapshots(IsolatedStoreTestCase):
    def test_edit_creates_snapshot_and_restore_rolls_back(self):
        self.store.create("demo", "Original", body="old")
        self.store.edit("demo", description="Changed", body="new")
        snapshots = list_snapshots(self.store.data_dir, "global", "demo")
        self.assertEqual(len(snapshots), 1)
        result = self.store.restore("demo", snapshot=snapshots[0])
        self.assertEqual(result["snapshot"], snapshots[0])
        self.assertEqual(self.store.get("demo")["description"], "Original")
        self.assertIn("old", self.store.get("demo")["body"])

    def test_snapshot_restore_racing_a_disable_is_a_store_error(self):
        self.store.create("demo", "Original", body="old")
        self.store.edit("demo", description="Changed", body="new")
        snapshot = list_snapshots(self.store.data_dir, "global", "demo")[0]
        real_lock = store_module.mutation_lock

        @contextlib.contextmanager
        def disable_first(*args, **kwargs):
            # Another process disables the skill after the pre-lock checks.
            skill_dir = self.store.skills_dir / "demo"
            (skill_dir / "SKILL.md").rename(skill_dir / "SKILL.md.disabled")
            with real_lock(*args, **kwargs):
                yield

        with mock.patch.object(store_module, "mutation_lock", disable_first):
            with self.assertRaises(StoreError):
                self.store.restore("demo", snapshot=snapshot)

    def test_snapshot_retention_keeps_newest_five(self):
        self.store.create("demo", "Original", body="old")
        seconds = [f"2026-09-08_00-00-{i:02d}Z" for i in range(7)]
        with mock.patch("skillsmgr.snapshots.stamp", side_effect=seconds):
            for i in range(7):
                self.store.edit("demo", body=f"body-{i}")
        kept = [
            read_snapshot(self.store.data_dir, "global", "demo", snap)
            for snap in list_snapshots(self.store.data_dir, "global", "demo")
        ]
        # Each snapshot holds the text an edit replaced: body-1 .. body-5.
        self.assertEqual(len(kept), 5)
        self.assertEqual(
            sorted(text.rstrip().rsplit("\n", 1)[-1] for text in kept),
            [f"body-{i}" for i in range(1, 6)],
        )

    def test_snapshots_written_within_one_second_stay_in_write_order(self):
        self.store.create("demo", "Original", body="body-0")
        with mock.patch("skillsmgr.snapshots.stamp", return_value="2026-09-08_00-00-00Z"):
            for i in range(1, 13):
                self.store.edit("demo", body=f"body-{i}")
                newest = list_snapshots(self.store.data_dir, "global", "demo")[0]
                text = read_snapshot(self.store.data_dir, "global", "demo", newest)
                self.assertEqual(text.rstrip().rsplit("\n", 1)[-1], f"body-{i - 1}")
        kept = [
            read_snapshot(self.store.data_dir, "global", "demo", snap).rstrip().rsplit("\n", 1)[-1]
            for snap in list_snapshots(self.store.data_dir, "global", "demo")
        ]
        self.assertEqual(kept, [f"body-{i}" for i in range(11, 6, -1)])


class TestValidatorLoaderScopes(unittest.TestCase):
    def test_validator_reads_disabled_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "demo"
            p.mkdir()
            (p / "SKILL.md.disabled").write_text(
                "---\nname: demo\ndescription: Demo skill.\n---\nBody.\n",
                encoding="utf-8",
            )
            self.assertTrue(validate_skill("demo", p).valid)

    def test_validator_warns_on_missing_use_context(self):
        result = validate_text(_skill_body(description="Does stuff"))
        self.assertTrue(
            any("use-context" in i.message for i in result.warnings),
            [i.message for i in result.issues],
        )
        ok = validate_text(
            _skill_body(description="Use when deploying to staging.")
        )
        self.assertFalse(
            any("use-context" in i.message for i in ok.issues),
            [i.message for i in ok.issues],
        )

    def test_validator_warns_on_vague_filler(self):
        result = validate_text(_skill_body(description="Handles various stuff"))
        self.assertTrue(
            any("filler" in i.message for i in result.warnings),
            [i.message for i in result.issues],
        )

    def test_validator_warns_on_missing_layout_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "demo"
            p.mkdir()
            (p / "SKILL.md").write_text(
                _skill_body(description="Use when testing refs.")
                + "\nRead references/api.md when the API errors.\n",
                encoding="utf-8",
            )
            result = validate_skill("demo", p)
            self.assertTrue(
                any("references/api.md" in i.message for i in result.warnings),
                [i.message for i in result.issues],
            )
            (p / "references").mkdir()
            (p / "references" / "api.md").write_text("# API\n", encoding="utf-8")
            result = validate_skill("demo", p)
            self.assertFalse(
                any("references/api.md" in i.message for i in result.issues),
                [i.message for i in result.issues],
            )

    def test_validator_warns_on_oversize_body_tokens(self):
        big = "word " * 6000  # heuristic ~9000 tokens, over the 5000 cap
        result = validate_text(_skill_body() + "\n" + big)
        self.assertTrue(
            any("tokens" in i.message for i in result.warnings),
            [i.message for i in result.issues],
        )

    def test_description_score(self):
        good = description_score("Use this skill when reviewing pull requests.")
        self.assertTrue(good["has_use_context"])
        self.assertEqual(good["filler_hits"], [])
        bad = description_score("Handles various things appropriately.")
        self.assertFalse(bad["has_use_context"])
        self.assertIn("various", bad["filler_hits"])

    def test_loader_exposes_observations_and_frontmatter_extensions(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "observed"
            p.mkdir()
            (p / "SKILL.md").write_text(
                "---\nname: observed\ndescription: Observed\nclient-x:\n  mode: strict\n---\nbody\n",
                encoding="utf-8",
            )

            record = load_skill(p)

            self.assertEqual(record["frontmatter_extensions"], {"client-x": {"mode": "strict"}})
            self.assertEqual(len(record["content_hash"]), 64)
            self.assertEqual(len(record["metadata_hash"]), 64)
            self.assertEqual(record["provenance"]["path"], str(p))
            self.assertTrue(record["observed_at"].endswith("Z"))

    def test_known_scopes_include_all_agents(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(
            os.environ, {"SKILLS_MANAGER_DATA": directory}, clear=False
        ):
            ids = {s.id for s in known_scopes()}
        self.assertTrue(
            {
                "global",
                "claude-code",
                "codex",
                "cursor",
                "opencode",
                "gemini",
                "commandcode",
                "agents",
            }
            <= ids
        )


class TestFrontmatterSearchUnits(unittest.TestCase):
    def test_search_scoring_prefers_exact(self):
        recs = [
            {"name": "other", "description": "mentions deploy here", "category": ""},
            {"name": "deploy", "description": "", "category": ""},
        ]
        ranked = rank_results(recs, "deploy")
        self.assertEqual(ranked[0][0]["name"], "deploy")

    def test_adversarial_wildcards_fail_fast(self):
        with self.assertRaises(ValueError):
            rank_results([{"name": "x", "description": "a" * 200}], "*a" * 12)
        with self.assertRaises(ValueError):
            rank_results([{"name": "x", "description": "plain"}], "x" * 201)

    def test_repeated_wildcards_are_safe_and_normal_patterns_work(self):
        ranked = rank_results(
            [{"name": "deploy-app", "description": "Deploys the app"}],
            "deploy***",
        )
        self.assertEqual(ranked[0][0]["name"], "deploy-app")


if __name__ == "__main__":
    unittest.main()


class StoreMutationGapTests(IsolatedStoreTestCase):
    """Behaviour the first mutation run on store.py showed no test pinning (2026-12-12)."""

    def _index_row(self, name):
        import sqlite3

        conn = sqlite3.connect(self.store.db_path)
        try:
            return conn.execute("SELECT disabled FROM skills WHERE name = ?", (name,)).fetchone()
        finally:
            conn.close()

    def test_enable_clears_the_index_flag_and_both_toggles_are_in_history(self):
        self.store.create("toggled", "A skill that is switched off and on")
        self.store.disable("toggled")
        self.assertEqual(self._index_row("toggled"), (1,))
        self.store.enable("toggled")
        self.assertEqual(self._index_row("toggled"), (0,))
        actions = [entry["action"] for entry in self.store.history("toggled")]
        self.assertIn("disable", actions)
        self.assertIn("enable", actions)
        self.assertLess(actions.index("enable"), actions.index("disable"), "newest first")

    def test_a_failed_create_leaves_no_index_row_and_no_folder(self):
        import sqlite3
        from unittest import mock

        with mock.patch.object(Store, "_commit_history", side_effect=sqlite3.OperationalError("disk I/O error")):
            with self.assertRaises(Exception):
                self.store.create("half-made", "Creation fails after the index row")
        self.assertIsNone(self._index_row("half-made"))
        self.assertFalse((self.store.skills_dir / "half-made").exists())

    def test_export_creates_missing_parent_folders_for_its_destination(self):
        self.store.create("exported", "A skill to export")
        dest = Path(self._tmp.name) / "out" / "nested" / "library.tar.gz"
        written = self.store.export(dest=dest)
        self.assertEqual(Path(written), dest.resolve())
        self.assertTrue(dest.is_file())


class SecondMutationPassTests(IsolatedStoreTestCase):
    """Survivors of the 2026-12-13 mutation run on store.py that changed behaviour."""

    def _statuses(self):
        with closing(sqlite3.connect(self.store.db_path)) as conn:
            return dict(conn.execute("SELECT name, status FROM skills"))

    def test_resync_keeps_a_trashed_row_while_its_copy_exists(self):
        for name in ("kept", "lost"):
            self.store.create(name, "A trashed skill")
            self.store.remove(name)
        for entry in self.store.trash_dir.iterdir():
            if entry.name.startswith("lost-"):
                shutil.rmtree(entry)
        self.assertEqual(self.store.resync()["removed"], 1)
        self.assertEqual(self._statuses(), {"kept": "trashed"})

    def test_purging_the_trash_removes_its_index_rows_only(self):
        self.store.create("live", "A live skill")
        self.store.create("gone", "A trashed skill")
        self.store.remove("gone")
        self.assertEqual(len(self.store.purge_trash()["purged"]), 1)
        self.assertEqual(self._statuses(), {"live": "active"})

    def test_a_failed_snapshot_restore_puts_the_current_text_and_index_back(self):
        self.store.create("demo", "First description", body="first")
        self.store.edit("demo", description="Second description", body="second")
        document = self.store.skills_dir / "demo" / "SKILL.md"
        before = document.read_bytes()
        [snapshot] = list_snapshots(self.store.data_dir, "global", "demo")
        with mock.patch.object(Store, "_commit_history", side_effect=sqlite3.OperationalError("disk I/O error")):
            with self.assertRaisesRegex(Exception, "disk I/O error"):
                self.store.restore("demo", snapshot=snapshot)
        self.assertEqual(document.read_bytes(), before)
        with closing(sqlite3.connect(self.store.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT description FROM skills").fetchall(), [("Second description",)])

    def test_a_snapshot_restore_keeps_the_text_it_replaced(self):
        self.store.create("demo", "First description", body="first")
        self.store.edit("demo", body="second")
        [snapshot] = list_snapshots(self.store.data_dir, "global", "demo")
        self.store.restore("demo", snapshot=snapshot)
        [replaced] = set(list_snapshots(self.store.data_dir, "global", "demo")) - {snapshot}
        self.assertIn("second", read_snapshot(self.store.data_dir, "global", "demo", replaced))

    def test_one_stuck_or_recent_leftover_does_not_stop_the_sweep(self):
        # Shallow paths are swept first, so each obstacle comes before work still to do.
        data = self.store.data_dir
        marker = atomic_io.STAGE_MARKER
        stuck, recent, parent = (data / f".{name}{marker}" for name in ("stuck", "recent", "parent"))
        last = data / "skills" / "group" / f".last{marker}"
        for path in (stuck, recent, parent / f".child{marker}", last):
            path.mkdir(parents=True)
        now = recent.stat().st_mtime
        sweep = store_module._sweep_abandoned_artifacts
        self.assertEqual(sweep(data, now=now), ([], []), "a recent leftover may be in use")
        later = now + store_module.TRANSACTION_ARTIFACT_GRACE_SECONDS + 60
        os.utime(recent, (later, later))
        real = shutil.rmtree

        def rmtree(path, *args, **kwargs):
            if Path(path) == stuck:
                raise PermissionError("held open")
            return real(path, *args, **kwargs)

        with mock.patch.object(store_module.shutil, "rmtree", rmtree), contextlib.redirect_stderr(io.StringIO()):
            cleared, failed = sweep(data, now=later)
        self.assertEqual(cleared, [parent.name, str(last.relative_to(data))])
        self.assertEqual(failed, [stuck.name])
        self.assertTrue(recent.is_dir())

    def test_resync_counts_every_change_and_passes_over_a_folder_without_a_document(self):
        (self.store.skills_dir / "aaa-empty").mkdir()
        for name in ("one", "two"):
            folder = self.store.skills_dir / name
            folder.mkdir()
            (folder / "SKILL.md").write_text(_skill_body(name), encoding="utf-8")
        self.assertEqual(self.store.resync(), {"added": 2, "updated": 0, "removed": 0})
        for name in ("one", "two"):
            shutil.rmtree(self.store.skills_dir / name)
        self.assertEqual(self.store.resync(), {"added": 0, "updated": 0, "removed": 2})

    def test_exports_named_in_the_same_second_all_survive(self):
        self.store.create("demo", "A skill to export")
        with mock.patch.object(store_module, "stamp", return_value="2026-12-17_00-00-00Z"):
            names = [self.store.export().name for _ in range(4)]
        stem = "export-2026-12-17_00-00-00Z"
        self.assertEqual(names, [f"{stem}.tar.gz"] + [f"{stem}-{serial}.tar.gz" for serial in (1, 2, 3)])

    def test_a_full_export_watches_every_folder_it_reads(self):
        roots = store_module._export_roots(self.store, True)
        self.assertEqual(roots[:3], (self.store.skills_dir, self.store.trash_dir, self.store.templates_dir))
        self.assertEqual(len(roots), 4)

    def test_a_full_export_leaves_out_a_template_that_is_a_link(self):
        outside = Path(self._tmp.name) / "private.md"
        outside.write_text("not a template\n")
        self.store.templates_dir.mkdir(exist_ok=True)
        (self.store.templates_dir / "real.md").write_text("a template\n")
        try:
            (self.store.templates_dir / "linked.md").symlink_to(outside)
        except OSError:
            self.skipTest("symlinks need extra privilege here")
        archive = self.store.export(full=True)
        with tarfile.open(archive) as tar:
            names = [name for name in tar.getnames() if name.startswith("templates/")]
        self.assertEqual(names, ["templates/real.md"])

    def test_trash_copies_are_ordered_by_their_recorded_time(self):
        order = ["demo-2026-01-01_00-00-00Z", "demo-2026-01-01_00-00-00Z-2", "demo-2026-01-02_00-00-00Z"]
        paths = []
        for index, name in enumerate(order):
            path = self.store.trash_dir / name
            path.mkdir(parents=True)
            os.utime(path, (1000 - index, 1000 - index))  # modification times say the opposite
            paths.append(path)
        self.assertEqual(store_module._trash_oldest_first(paths[::-1], "demo"), paths)
        # Without a recorded time, the modification time decides.
        undated = [self.store.trash_dir / name for name in ("z-older", "a-newer")]
        for index, path in enumerate(undated):
            path.mkdir()
            os.utime(path, (index, index))
        self.assertEqual(store_module._trash_oldest_first(undated[::-1], "demo"), undated)


class ReviewedImportDestinationTests(IsolatedStoreTestCase):
    """A destination that changes between the plan check and the write is refused."""

    def setUp(self):
        super().setUp()
        for name in ("alpha", "beta"):
            self.store.create(name, "An archived skill", body="archived")
        self.store.templates_dir.mkdir(exist_ok=True)
        (self.store.templates_dir / "note.md").write_text("archived\n")
        self.archive = self.store.export(dest=Path(self._tmp.name) / "out.tar.gz", full=True)
        self.target = Store(data_dir=Path(self._tmp.name) / "target")
        self.target.init_db()

    def _change_before(self, function, change):
        real = getattr(store_module, function)

        def changed(*args, **kwargs):
            change()
            return real(*args, **kwargs)

        return mock.patch.object(store_module, function, changed)

    def test_a_library_skill_edited_after_the_check_is_kept_and_the_rest_load(self):
        self.target.create("alpha", "An older skill", body="older")
        document = self.target.skills_dir / "alpha" / "SKILL.md"
        plan = self.target.import_(self.archive, force=True, preview=True)
        with self._change_before("_apply_import_skills", lambda: document.write_text("edited meanwhile\n")):
            result = self.target.import_(self.archive, force=True, plan_id=plan["plan_id"])
        self.assertEqual(document.read_text(), "edited meanwhile\n")
        self.assertEqual(result["imported"], ["beta"])
        [skipped] = result["skipped"]
        self.assertRegex(skipped, "^alpha: .*changed after review")

    def test_a_template_edited_after_the_check_stops_the_full_restore(self):
        self.target.templates_dir.mkdir(exist_ok=True)
        template = self.target.templates_dir / "note.md"
        template.write_text("older\n")
        plan = self.target.import_(self.archive, force=True, full=True, preview=True)
        with self._change_before("_restore_full_entries", lambda: template.write_text("edited meanwhile\n")):
            with self.assertRaisesRegex(StoreError, "changed after review"):
                self.target.import_(self.archive, force=True, full=True, plan_id=plan["plan_id"])
        self.assertEqual(template.read_text(), "edited meanwhile\n")
        self.assertEqual(self.target.list(), [])

    def test_a_skipped_skill_does_not_stop_the_ones_after_it(self):
        self.target.create("alpha", "An older skill", body="older")
        plan = self.target.import_(self.archive, preview=True)
        result = self.target.import_(self.archive, plan_id=plan["plan_id"])
        self.assertEqual((result["imported"], result["skipped"]), (["beta"], ["alpha"]))

    def test_a_skill_that_cannot_be_written_is_reported_and_the_rest_load(self):
        real = store_module._archive.commit_staged_skill

        def commit(source, dest, *args, **kwargs):
            if dest.name == "alpha":
                raise OSError("disk full")
            return real(source, dest, *args, **kwargs)

        with mock.patch.object(store_module._archive, "commit_staged_skill", commit):
            result = self.target.import_(self.archive)
        self.assertEqual((result["imported"], result["skipped"]), (["beta"], ["alpha: disk full"]))


class DoctorReportContractTests(IsolatedStoreTestCase):
    def _report(self, store):
        return {
            "data_dir": str(store.data_dir),
            "repair": [],
            "dirs": {
                "skills": str(store.skills_dir),
                "trash": str(store.trash_dir),
                "templates": str(store.templates_dir),
                "backups": str(store.backups_dir),
                "db": str(store.db_path),
            },
            "db_integrity": "ok",
            "skills_on_disk": 0,
            "db_rows": 0,
            "orphan_dirs": [],
            "stale_rows": [],
            "filesystem_index_drift": [],
            "undecodable_documents": [],
            "conflicting_documents": [],
            "transaction_artifacts": [],
            "temporary_files": [],
            "incomplete_transactions": [],
            "stale_snapshots": [],
            "trash_count": 0,
            "templates_count": 0,
            "ok": True,
        }

    def test_fresh_unindexed_library_has_a_healthy_empty_report(self):
        fresh = Store(data_dir=Path(self._tmp.name) / "fresh")
        expected = self._report(fresh)
        expected["db_integrity"] = "unindexed"
        self.assertEqual(fresh.doctor(), expected)
        self.assertFalse(fresh.data_dir.exists(), "doctor() must not create the layout")

    def test_healthy_library_report_counts_skills_templates_and_trash(self):
        self.store.create("demo", "Demo skill")
        self.store.create("gone", "Trashed skill")
        self.store.remove("gone")
        for name in ("one.md", "two.md"):
            (self.store.templates_dir / name).write_text("# Template\n", encoding="utf-8")
        (self.store.templates_dir / "notes.txt").write_text("not a template\n", encoding="utf-8")
        expected = self._report(self.store)
        expected.update(
            skills_on_disk=1,
            db_rows=2,
            trash_count=1,
            templates_count=2,
        )
        self.assertEqual(self.store.doctor(), expected)

    def test_orphan_skill_directory_report_is_unhealthy(self):
        self.store.create("demo", "Demo skill")
        extra = self.store.skills_dir / "extra"
        extra.mkdir()
        (extra / "SKILL.md").write_text(_skill_body("extra", "Extra skill"), encoding="utf-8")
        expected = self._report(self.store)
        expected.update(
            skills_on_disk=2,
            db_rows=1,
            orphan_dirs=["extra"],
            ok=False,
        )
        self.assertEqual(self.store.doctor(), expected)

    def test_stale_snapshot_report_is_unhealthy(self):
        self.store.create("demo", "Demo skill")
        stale = self.store.data_dir / "snapshots" / "global" / "demo" / "not-a-snapshot.md"
        stale.parent.mkdir(parents=True)
        stale.write_text("stale\n", encoding="utf-8")
        expected = self._report(self.store)
        expected.update(
            skills_on_disk=1,
            db_rows=1,
            stale_snapshots=[os.path.join("snapshots", "global", "demo", "not-a-snapshot.md")],
            ok=False,
        )
        self.assertEqual(self.store.doctor(), expected)

    def test_abandoned_transaction_artifact_report_is_unhealthy(self):
        self.store.create("demo", "Demo skill")
        (self.store.skills_dir / ".demo.skillsmgr-stage").mkdir()
        artifact = os.path.join("skills", ".demo.skillsmgr-stage")
        expected = self._report(self.store)
        expected.update(
            skills_on_disk=1,
            db_rows=1,
            transaction_artifacts=[artifact],
            temporary_files=[artifact],
            incomplete_transactions=[artifact],
            ok=False,
        )
        self.assertEqual(self.store.doctor(), expected)

    def test_trashed_row_without_a_trash_copy_report_is_unhealthy(self):
        self.store.create("gone", "Trashed skill")
        self.store.remove("gone")
        shutil.rmtree(self.store.trash_dir)
        expected = self._report(self.store)
        expected.update(db_rows=1, ok=False)
        self.assertEqual(self.store.doctor(), expected)


class StatsReportContractTests(IsolatedStoreTestCase):
    def test_stats_without_an_index_are_all_zero(self):
        fresh = Store(data_dir=Path(self._tmp.name) / "fresh")
        self.assertEqual(
            fresh.stats(),
            {
                "total": 0,
                "active": 0,
                "disabled": 0,
                "trashed": 0,
                "db_rows": 0,
                "size_bytes": 0,
                "db_bytes": 0,
                "categories": {},
            },
        )
        self.assertFalse(fresh.data_dir.exists(), "stats() must not create the layout")

    def test_stats_with_an_empty_index_are_all_zero(self):
        self.assertEqual(
            self.store.stats(),
            {
                "total": 0,
                "active": 0,
                "disabled": 0,
                "trashed": 0,
                "db_rows": 0,
                "size_bytes": 0,
                "db_bytes": self.store.db_path.stat().st_size,
                "categories": {},
            },
        )

    def test_stats_report_counts_filesystem_skills_and_categories(self):
        self.store.create("alpha", "Alpha skill", category="ops")
        self.store.create("beta", "Beta skill", category="ops")
        self.store.disable("beta")
        self.store.create("gamma", "Gamma skill", category="dev")
        self.store.create("gone", "Trashed skill", category="old")
        self.store.remove("gone")
        expected_size = sum(
            path.stat().st_size
            for path in self.store.skills_dir.rglob("*")
            if path.is_file()
        )
        self.assertEqual(
            self.store.stats(),
            {
                "total": 4,
                "active": 3,
                "disabled": 1,
                "trashed": 1,
                "db_rows": 4,
                "size_bytes": expected_size,
                "db_bytes": self.store.db_path.stat().st_size,
                "categories": {"ops": 2, "dev": 1},
            },
        )


class SearchResultContractTests(IsolatedStoreTestCase):
    def test_search_omits_body_for_blank_and_matching_queries(self):
        self.store.create(
            "ops",
            "Deploy ops",
            category="ops",
            body="contains secretword in the body",
        )
        expected_keys = {
            "name",
            "description",
            "category",
            "license",
            "version",
            "disabled",
            "updated_at",
        }
        for query in ("", "Deploy", "secretword"):
            with self.subTest(query=query):
                results = self.store.search(query)
                self.assertEqual(len(results), 1)
                row = results[0]
                self.assertEqual(set(row), expected_keys)
                self.assertNotIn("body", row)
                self.assertEqual(row["name"], "ops")
                self.assertEqual(row["description"], "Deploy ops")
                self.assertEqual(row["category"], "ops")


class StoreLayoutContractTests(IsolatedStoreTestCase):
    def _assert_layout_error(self):
        for label, call in (
            ("doctor", self.store.doctor),
            ("stats", self.store.stats),
            ("list", self.store.list),
        ):
            with self.subTest(call=label):
                with self.assertRaises(StoreLayoutError) as caught:
                    call()
                message = str(caught.exception)
                self.assertIn(str(self.store.db_path), message)
                self.assertIn("mv", message)

    def test_index_path_that_is_a_directory_raises_a_layout_error(self):
        self.store.db_path.unlink()
        self.store.db_path.mkdir()
        self._assert_layout_error()

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires os.mkfifo")
    def test_index_path_that_is_not_a_regular_file_raises_a_layout_error(self):
        self.store.db_path.unlink()
        os.mkfifo(self.store.db_path)
        self._assert_layout_error()


class ScanAndHuskContractTests(IsolatedStoreTestCase):
    def test_scan_orders_entries_by_lowercased_name_then_path(self):
        entries = [
            {"name": "Same", "path": "A-path"},
            {"name": "same"},
            {"name": "_alpha", "path": "_alpha"},
            {"name": "Beta", "path": "beta"},
        ]
        with mock.patch.object(store_module, "scan_dir", return_value=entries):
            scanned = self.store._scan_dir(self.store.skills_dir)
        self.assertEqual(
            [entry["name"] for entry in scanned],
            ["_alpha", "Beta", "same", "Same"],
        )

    def test_scan_dir_husk_entries_carry_their_path(self):
        husk = self.store.skills_dir / "empty-husk"
        husk.mkdir()
        rows = self.store._scan_dir(self.store.skills_dir)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "empty-husk")
        self.assertTrue(rows[0]["document_missing"])
        self.assertEqual(rows[0].get("path"), str(husk))

    def test_husk_scan_does_not_stop_at_a_transaction_artifact_directory(self):
        self.store.create("demo", "Demo skill")
        (self.store.skills_dir / ".aaa.skillsmgr-stage").mkdir()
        (self.store.skills_dir / "zz-husk").mkdir()
        report = self.store.doctor()
        self.assertEqual(report["orphan_dirs"], ["zz-husk"])
        self.assertEqual(
            report["transaction_artifacts"],
            [os.path.join("skills", ".aaa.skillsmgr-stage")],
        )
        self.assertFalse(report["ok"])

    def test_husk_scan_continues_after_a_child_cannot_be_inspected(self):
        self.store.create("demo", "Demo skill")
        (self.store.skills_dir / "aaa-broken").mkdir()
        (self.store.skills_dir / "zz-husk").mkdir()
        real_has_document = store_module.has_document

        def inspect(child):
            if child.name == "aaa-broken":
                raise PermissionError("denied")
            return real_has_document(child)

        with mock.patch.object(store_module, "has_document", side_effect=inspect):
            report = self.store.doctor()
        self.assertEqual(report["orphan_dirs"], ["zz-husk"])

    def test_non_canonical_husks_appear_once_in_scan_and_doctor(self):
        self.store.create("demo", "Demo skill")
        cache = self.store.skills_dir / ".cache"
        system = self.store.skills_dir / ".system"
        cache.mkdir()
        system.mkdir()

        rows = self.store._scan_dir(self.store.skills_dir)

        self.assertEqual([row["name"] for row in rows], [".cache", ".system", "demo"])
        by_name = {row["name"]: row for row in rows}
        for path in (cache, system):
            self.assertTrue(by_name[path.name]["document_missing"])
            self.assertEqual(Path(by_name[path.name]["path"]).resolve(), path.resolve())
        report = self.store.doctor()
        self.assertEqual(report["skills_on_disk"], 3)
        self.assertEqual(report["orphan_dirs"], [".cache", ".system"])
        self.assertEqual(report["filesystem_index_drift"], [])
        self.assertEqual(report["stale_rows"], [])
        self.assertFalse(report["ok"])


class ResyncContractTests(IsolatedStoreTestCase):
    def test_resync_reports_all_added_and_removed_changes_around_a_husk(self):
        for name in ("gone-a", "gone-b"):
            self.store.create(name, f"{name} skill")
        for name in ("gone-a", "gone-b"):
            shutil.rmtree(self.store.skills_dir / name)
        (self.store.skills_dir / "aaa-empty").mkdir()
        for name in ("new-a", "new-b"):
            folder = self.store.skills_dir / name
            folder.mkdir()
            (folder / "SKILL.md").write_text(_skill_body(name), encoding="utf-8")
        self.assertEqual(
            self.store.resync(),
            {"added": 2, "updated": 0, "removed": 2},
        )
        self.assertEqual(
            [row["name"] for row in self.store.list()],
            ["new-a", "new-b"],
        )
        self.assertEqual(self.store.doctor()["orphan_dirs"], ["aaa-empty"])

    def test_resync_keeps_a_trashed_copy_and_removes_every_orphaned_trashed_row(self):
        names = ("aaa-keep", "zzz-lost-1", "zzz-lost-2")
        for name in names:
            self.store.create(name, f"{name} skill")
            self.store.remove(name)
        for entry in list(self.store.trash_dir.iterdir()):
            if entry.name.startswith(("zzz-lost-1-", "zzz-lost-2-")):
                shutil.rmtree(entry)
        self.assertEqual(self.store.resync()["removed"], 2)
        with closing(sqlite3.connect(self.store.db_path)) as conn:
            statuses = dict(conn.execute("SELECT name, status FROM skills"))
        self.assertEqual(statuses, {"aaa-keep": "trashed"})

    def _doctor_report(self, **changes):
        report = {
            "data_dir": str(self.store.data_dir),
            "repair": [],
            "dirs": {
                "skills": str(self.store.skills_dir),
                "trash": str(self.store.trash_dir),
                "templates": str(self.store.templates_dir),
                "backups": str(self.store.backups_dir),
                "db": str(self.store.db_path),
            },
            "db_integrity": "ok",
            "skills_on_disk": 0,
            "db_rows": 0,
            "orphan_dirs": [],
            "stale_rows": [],
            "filesystem_index_drift": [],
            "undecodable_documents": [],
            "conflicting_documents": [],
            "transaction_artifacts": [],
            "temporary_files": [],
            "incomplete_transactions": [],
            "stale_snapshots": [],
            "trash_count": 0,
            "templates_count": 0,
            "ok": True,
        }
        report.update(changes)
        return report

    def _active_rows_without_timestamps(self):
        with closing(sqlite3.connect(self.store.db_path)) as conn:
            return conn.execute(
                "SELECT name, status, description, body, category, license, version, disabled "
                "FROM skills WHERE status = 'active' ORDER BY name"
            ).fetchall()

    def test_resync_drops_an_active_row_for_a_husk_and_doctor_reports_it_as_an_orphan(self):
        self.store.create("demo", "Demo skill", body="unique body")
        (self.store.skills_dir / "demo" / "SKILL.md").unlink()

        self.assertEqual(self.store.resync(), {"added": 0, "updated": 0, "removed": 1})

        self.assertEqual(self.store.list(), [])
        self.assertEqual(self.store.search(""), [])
        self.assertEqual(self.store.search("demo"), [])
        self.assertEqual(
            self.store.doctor(),
            self._doctor_report(
                skills_on_disk=1,
                orphan_dirs=["demo"],
                undecodable_documents=["demo"],
                ok=False,
            ),
        )

    def test_resync_adds_the_skill_back_when_its_document_returns(self):
        self.store.create("demo", "Demo skill", body="unique body")
        document = self.store.skills_dir / "demo" / "SKILL.md"
        original = document.read_text(encoding="utf-8")
        document.unlink()
        self.assertEqual(self.store.resync(), {"added": 0, "updated": 0, "removed": 1})
        self.assertEqual(self.store.list(), [])

        document.write_text(original, encoding="utf-8")
        self.assertEqual(self.store.resync(), {"added": 1, "updated": 0, "removed": 0})
        self.assertEqual([row["name"] for row in self.store.list()], ["demo"])
        self.assertEqual(self.store.get("demo")["description"], "Demo skill")
        self.assertEqual([row["name"] for row in self.store.search("demo")], ["demo"])
        self.assertTrue(self.store.doctor()["ok"])

    def test_resync_and_db_rebuild_leave_the_same_active_rows_on_a_mixed_tree(self):
        self.store.create("healthy", "Healthy skill")
        self.store.create("disabled", "Disabled skill")
        self.store.disable("disabled")
        self.store.create("husk", "Husk skill")
        (self.store.skills_dir / "husk" / "SKILL.md").unlink()
        self.store.create("trashed", "Trashed skill")
        self.store.remove("trashed")

        resync_result = self.store.resync()
        after_resync = self._active_rows_without_timestamps()
        self.store.db_rebuild()
        after_rebuild = self._active_rows_without_timestamps()

        self.assertEqual(resync_result, {"added": 0, "updated": 0, "removed": 1})
        self.assertEqual(after_resync, after_rebuild)
        self.assertEqual(
            [row[0] for row in after_resync],
            ["disabled", "healthy"],
        )

    def test_resync_applies_the_trash_copy_rule_when_a_live_folder_is_a_husk(self):
        for name in ("kept", "lost"):
            self.store.create(name, f"{name} skill")
            self.store.remove(name)
        for entry in list(self.store.trash_dir.iterdir()):
            if entry.name.startswith("lost-"):
                shutil.rmtree(entry)
        for name in ("kept", "lost"):
            (self.store.skills_dir / name).mkdir()

        self.assertEqual(self.store.resync(), {"added": 0, "updated": 0, "removed": 1})
        with closing(sqlite3.connect(self.store.db_path)) as conn:
            statuses = dict(conn.execute("SELECT name, status FROM skills"))
        self.assertEqual(statuses, {"kept": "trashed"})
        self.assertEqual(self.store.doctor()["orphan_dirs"], ["kept", "lost"])


class LibrarySymlinkPolicyTests(IsolatedStoreTestCase):
    def _symlink(self, target: Path, link: Path, *, relative: bool = False):
        link.parent.mkdir(parents=True, exist_ok=True)
        destination = target.name if relative else target
        try:
            link.symlink_to(destination, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlinks are unavailable on this platform: {exc}")

    def _fresh_store(self, label: str) -> Store:
        store = Store(data_dir=Path(self._tmp.name) / label)
        store.init_db()
        return store

    def _target(self, store: Store, name="victim-b", *, disabled=False) -> Path:
        store.create(name, "Target skill", body="target body")
        target = store.skills_dir / name
        (target / "companion.bin").write_bytes(b"\x00target-bytes")
        if disabled:
            store.disable(name)
        return target

    def _alias(self, store: Store, target_name="victim-b", alias_name="victim-a",
               *, relative=False, disabled=False):
        target = self._target(store, target_name, disabled=disabled)
        link = store.skills_dir / alias_name
        self._symlink(target, link, relative=relative)
        return target, link

    def _link_error(self, store: Store, alias_name: str, target_name: str,
                    *, missing: bool = False) -> str:
        link_path = store.skills_dir.resolve() / alias_name
        if missing:
            return (
                f"skill '{alias_name}' is a link to missing Library skill "
                f"'{target_name}'; delete the link at {link_path}"
            )
        return (
            f"skill '{alias_name}' is a link to Library skill '{target_name}'; "
            f"change '{target_name}' instead, or delete the link at {link_path}"
        )

    def _tree_bytes(self, root: Path):
        return {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(root.rglob("*"))
            if path.is_file() and not path.is_symlink()
        }

    def _rows(self, store: Store | None = None):
        store = store or self.store
        with closing(sqlite3.connect(store.db_path)) as conn:
            return {
                name: (status, disabled, description)
                for name, status, disabled, description in conn.execute(
                    "SELECT name, status, disabled, description FROM skills ORDER BY name"
                )
            }

    def _snapshot_bytes(self, store: Store):
        root = store.data_dir / "snapshots"
        if not root.is_dir():
            return {}
        return {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*")
            if path.is_file()
        }

    def test_reads_of_an_in_root_alias_keep_the_named_entry(self):
        target = self._target(self.store)
        relative_link = self.store.skills_dir / "victim-a"
        absolute_link = self.store.skills_dir / "victim-c"
        self._symlink(target, relative_link, relative=True)
        self._symlink(target, absolute_link)
        self.store.resync()

        alias_root = self.store.skills_dir.resolve()
        self.assertEqual(
            self._rows(),
            {
                "victim-a": ("active", 0, "Target skill"),
                "victim-b": ("active", 0, "Target skill"),
                "victim-c": ("active", 0, "Target skill"),
            },
        )
        listed = {row["name"]: row for row in self.store.list()}
        for name, link in (("victim-a", relative_link), ("victim-c", absolute_link)):
            self.assertEqual(listed[name]["provenance"]["path"], str(alias_root / name))
            record = self.store.get(name)
            self.assertEqual(record["name"], name)
            self.assertEqual(record["path"], str(alias_root / name))
            self.assertEqual(record["description"], "Target skill")
            self.assertEqual(record["body"], "target body\n")
            self.assertEqual(os.path.realpath(link), os.path.realpath(target))
        self.assertEqual(
            self.store.get("victim-b")["path"], str(alias_root / "victim-b")
        )
        with context.bound_store(self.store):
            raw = scopes.get_raw("global", "victim-a")
            scope_rows = {row["name"]: row for row in scopes.scan_scope("global")}
            reader_path = scopes.reader_directory(
                "global", "victim-a", str(alias_root / "victim-a")
            )
        self.assertEqual(raw, (target / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual(scope_rows["victim-a"]["path"], str(alias_root / "victim-a"))
        self.assertEqual(scope_rows["victim-b"]["path"], str(alias_root / "victim-b"))
        self.assertEqual(scope_rows["victim-c"]["path"], str(alias_root / "victim-c"))
        self.assertEqual(reader_path, alias_root / "victim-a")

    def test_every_change_to_an_absolute_or_relative_alias_is_refused(self):
        for relative in (False, True):
            label = "relative" if relative else "absolute"
            with self.subTest(link=label):
                store = self._fresh_store(f"alias-{label}")
                target, link = self._alias(store, relative=relative)
                store.resync()
                before_tree = self._tree_bytes(target)
                before_rows = self._rows(store)
                before_history = store.history()
                snapshot_id = write_snapshot(
                    store.data_dir, "global", "victim-a", "snapshot body"
                )
                before_snapshots = self._snapshot_bytes(store)
                source = Path(self._tmp.name) / f"incoming-{label}"
                source.mkdir()
                (source / "SKILL.md").write_text(
                    _skill_body("victim-a", "Incoming skill"), encoding="utf-8"
                )
                operations = [
                    ("edit", lambda: store.edit("victim-a", body="changed")),
                    ("disable", lambda: store.disable("victim-a")),
                    ("enable", lambda: store.enable("victim-a")),
                    (
                        "restore snapshot",
                        lambda: store.restore("victim-a", snapshot=snapshot_id),
                    ),
                    ("create over", lambda: store.create("victim-a", "Replacement")),
                    ("add over", lambda: store.add(source, name="victim-a")),
                    ("remove", lambda: store.remove("victim-a")),
                    ("purge", lambda: store.remove("victim-a", purge=True)),
                    ("restore trash", lambda: store.restore("victim-a")),
                ]
                for operation_label, operation in operations:
                    with self.subTest(link=label, operation=operation_label):
                        with self.assertRaises(StoreError) as caught:
                            operation()
                        self.assertEqual(
                            str(caught.exception),
                            self._link_error(store, "victim-a", "victim-b"),
                        )
                        self.assertEqual(self._tree_bytes(target), before_tree)
                        self.assertEqual(self._rows(store), before_rows)
                        self.assertEqual(store.history(), before_history)
                        self.assertEqual(self._snapshot_bytes(store), before_snapshots)
                        self.assertEqual(list(store.trash_dir.iterdir()), [])
                        self.assertTrue(link.is_symlink())
                        self.assertEqual(
                            os.path.realpath(link), os.path.realpath(target)
                        )

    def test_dangling_aliases_refuse_every_change_as_a_missing_skill(self):
        for relative in (False, True):
            label = "relative" if relative else "absolute"
            with self.subTest(link=label):
                store = self._fresh_store(f"dangling-{label}")
                target = store.skills_dir / "victim-b"
                link = store.skills_dir / "victim-a"
                self._symlink(target, link, relative=relative)
                before_rows = self._rows(store)
                before_history = store.history()
                operations = [
                    ("edit", lambda: store.edit("victim-a", body="changed")),
                    ("disable", lambda: store.disable("victim-a")),
                    ("remove", lambda: store.remove("victim-a")),
                    ("purge", lambda: store.remove("victim-a", purge=True)),
                    ("create over", lambda: store.create("victim-a", "Replacement")),
                ]
                for operation_label, operation in operations:
                    with self.subTest(link=label, operation=operation_label):
                        with self.assertRaises(StoreError) as caught:
                            operation()
                        self.assertEqual(
                            str(caught.exception),
                            self._link_error(
                                store, "victim-a", "victim-b", missing=True
                            ),
                        )
                        self.assertTrue(link.is_symlink())
                        self.assertFalse(target.exists())
                        self.assertEqual(self._rows(store), before_rows)
                        self.assertEqual(store.history(), before_history)
                        self.assertEqual(list(store.trash_dir.iterdir()), [])

    def test_alias_to_a_disabled_target_refuses_changes_and_keeps_target(self):
        target, link = self._alias(self.store, relative=True, disabled=True)
        self.store.resync()
        before_tree = self._tree_bytes(target)
        before_rows = self._rows()
        before_history = self.store.history()
        self.assertEqual(
            before_rows,
            {
                "victim-a": ("active", 1, "Target skill"),
                "victim-b": ("active", 1, "Target skill"),
            },
        )
        for label, operation in (
            ("edit", lambda: self.store.edit("victim-a", body="changed")),
            ("disable", lambda: self.store.disable("victim-a")),
            ("enable", lambda: self.store.enable("victim-a")),
            ("remove", lambda: self.store.remove("victim-a")),
            ("purge", lambda: self.store.remove("victim-a", purge=True)),
        ):
            with self.subTest(operation=label):
                with self.assertRaises(StoreError) as caught:
                    operation()
                self.assertEqual(
                    str(caught.exception),
                    self._link_error(self.store, "victim-a", "victim-b"),
                )
                self.assertEqual(self._tree_bytes(target), before_tree)
                self.assertEqual(self._rows(), before_rows)
                self.assertEqual(self.store.history(), before_history)
                self.assertTrue(link.is_symlink())
                self.assertEqual(os.path.realpath(link), os.path.realpath(target))

    def test_import_over_an_alias_skips_it_and_imports_the_rest(self):
        archive_source = self._fresh_store("archive-source")
        archive_source.create("victim-a", "Archived alias", body="archive body")
        archive_source.create("other", "Archived other", body="other body")
        archive = archive_source.export(dest=Path(self._tmp.name) / "mixed.tar.gz")
        for force in (False, True):
            with self.subTest(force=force):
                store = self._fresh_store(f"import-target-{force}")
                target, link = self._alias(store)
                store.resync()
                before_tree = self._tree_bytes(target)
                before_alias_row = self._rows(store)["victim-a"]
                result = store.import_(archive, force=force)

                self.assertEqual(result["imported"], ["other"])
                self.assertEqual(len(result["skipped"]), 1)
                self.assertIn("victim-a", result["skipped"][0])
                if force:
                    self.assertIn("unlinked skill directory", result["skipped"][0])
                self.assertEqual(self._tree_bytes(target), before_tree)
                self.assertTrue(link.is_symlink())
                self.assertEqual(os.path.realpath(link), os.path.realpath(target))
                rows = self._rows(store)
                self.assertEqual(rows["victim-a"], before_alias_row)
                self.assertEqual(rows["victim-b"], ("active", 0, "Target skill"))
                self.assertEqual(rows["other"], ("active", 0, "Archived other"))

    def test_link_leaving_the_library_is_still_refused(self):
        outside = Path(self._tmp.name) / "outside-skill"
        outside.mkdir()
        (outside / "SKILL.md").write_text(
            _skill_body("victim-a", "Outside skill"), encoding="utf-8"
        )
        link = self.store.skills_dir / "victim-a"
        self._symlink(outside, link)
        before_tree = self._tree_bytes(outside)
        for label, operation in (
            ("edit", lambda: self.store.edit("victim-a", description="x")),
            ("disable", lambda: self.store.disable("victim-a")),
            ("remove", lambda: self.store.remove("victim-a")),
        ):
            with self.subTest(operation=label):
                with self.assertRaises(StoreError) as caught:
                    operation()
                self.assertIn("escapes managed root", str(caught.exception))
                self.assertEqual(self._tree_bytes(outside), before_tree)
                self.assertTrue(link.is_symlink())


class LinkedDocumentMutationTests(IsolatedStoreTestCase):
    def _linked_document(self, label: str, style: str, *, snapshot: bool = False):
        store = Store(data_dir=Path(self._tmp.name) / f"doc-{label}")
        store.init_db()
        store.create("demo", "Demo skill", body="clean body")
        skill_dir = store.skills_dir / "demo"
        (skill_dir / "companion.bin").write_bytes(b"companion")
        snapshot_id = None
        if snapshot:
            snapshot_id = write_snapshot(
                store.data_dir, "global", "demo", "restore content\n"
            )
        outside = Path(self._tmp.name) / f"{label}-outside.md"
        if style == "dangling":
            link_target = Path(self._tmp.name) / f"{label}-missing.md"
        else:
            outside.write_bytes(b"OUTSIDE-SECRET\n")
            link_target = outside if style == "absolute" else Path(
                os.path.relpath(outside, skill_dir)
            )
        document = skill_dir / "SKILL.md"
        document.unlink()
        try:
            document.symlink_to(link_target)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlinks are unavailable on this platform: {exc}")
        return store, skill_dir, document, outside, link_target, snapshot_id

    def _rows(self, store: Store):
        with closing(sqlite3.connect(store.db_path)) as conn:
            return conn.execute(
                "SELECT name, status, description, body, disabled FROM skills ORDER BY name"
            ).fetchall()

    def _snapshot_bytes(self, store: Store):
        root = store.data_dir / "snapshots"
        if not root.is_dir():
            return {}
        return {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*")
            if path.is_file()
        }

    def _assert_document_refused(self, store, skill_dir, document, outside, link_target):
        before_rows = self._rows(store)
        before_history = store.history()
        before_snapshots = self._snapshot_bytes(store)
        outside_before = outside.read_bytes() if outside.exists() else None
        companion = (skill_dir / "companion.bin").read_bytes()
        return (before_rows, before_history, before_snapshots, outside_before, companion)

    def _check_unchanged(self, store, skill_dir, document, outside, link_target, before):
        before_rows, before_history, before_snapshots, outside_before, companion = before
        self.assertEqual(self._rows(store), before_rows)
        self.assertEqual(store.history(), before_history)
        self.assertEqual(self._snapshot_bytes(store), before_snapshots)
        self.assertEqual((skill_dir / "companion.bin").read_bytes(), companion)
        if outside_before is None:
            self.assertFalse(outside.exists())
        else:
            self.assertEqual(outside.read_bytes(), outside_before)
        self.assertTrue(document.is_symlink())
        expected = Path(link_target)
        if not expected.is_absolute():
            expected = skill_dir / expected
        self.assertEqual(Path(os.path.realpath(document)), Path(os.path.realpath(expected)))
        for contents in self._snapshot_bytes(store).values():
            self.assertNotIn(b"OUTSIDE-SECRET", contents)

    def test_edit_refuses_a_linked_document_for_absolute_relative_and_dangling_links(self):
        for label, style in (
            ("edit-abs", "absolute"),
            ("edit-rel", "relative"),
            ("edit-dangling", "dangling"),
        ):
            with self.subTest(link=style):
                store, skill_dir, document, outside, link_target, _ = self._linked_document(label, style)
                before = self._assert_document_refused(
                    store, skill_dir, document, outside, link_target
                )
                with self.assertRaisesRegex(
                    StoreError, "cannot mutate a symlinked skill document"
                ):
                    store.edit("demo", body="changed")
                self._check_unchanged(
                    store, skill_dir, document, outside, link_target, before
                )

    def test_restore_snapshot_refuses_a_linked_document_without_writing_outside(self):
        for label, style in (
            ("restore-abs", "absolute"),
            ("restore-rel", "relative"),
            ("restore-dangling", "dangling"),
        ):
            with self.subTest(link=style):
                store, skill_dir, document, outside, link_target, snapshot_id = (
                    self._linked_document(label, style, snapshot=True)
                )
                before = self._assert_document_refused(
                    store, skill_dir, document, outside, link_target
                )
                with self.assertRaisesRegex(
                    StoreError, "cannot mutate a symlinked skill document"
                ):
                    store.restore("demo", snapshot=snapshot_id)
                self._check_unchanged(
                    store, skill_dir, document, outside, link_target, before
                )

    def test_toggle_refuses_a_linked_document_for_absolute_relative_and_dangling_links(self):
        for label, style in (
            ("toggle-abs", "absolute"),
            ("toggle-rel", "relative"),
            ("toggle-dangling", "dangling"),
        ):
            with self.subTest(link=style):
                store, skill_dir, document, outside, link_target, _ = self._linked_document(label, style)
                before = self._assert_document_refused(
                    store, skill_dir, document, outside, link_target
                )
                with self.assertRaisesRegex(
                    StoreError, "cannot mutate a symlinked skill document"
                ):
                    store.disable("demo")
                self._check_unchanged(
                    store, skill_dir, document, outside, link_target, before
                )
                self.assertFalse(os.path.lexists(skill_dir / "SKILL.md.disabled"))

    def test_enable_refuses_a_linked_disabled_document(self):
        store = Store(data_dir=Path(self._tmp.name) / "doc-enable")
        store.init_db()
        store.create("demo", "Demo skill", body="clean body")
        store.disable("demo")
        skill_dir = store.skills_dir / "demo"
        (skill_dir / "companion.bin").write_bytes(b"companion")
        outside = Path(self._tmp.name) / "enable-outside.md"
        outside.write_bytes(b"OUTSIDE-SECRET\n")
        document = skill_dir / "SKILL.md.disabled"
        document.unlink()
        try:
            document.symlink_to(Path(os.path.relpath(outside, skill_dir)))
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlinks are unavailable on this platform: {exc}")
        before = self._assert_document_refused(
            store, skill_dir, document, outside, document.readlink()
        )
        with self.assertRaisesRegex(
            StoreError, "cannot mutate a symlinked skill document"
        ):
            store.enable("demo")
        self._check_unchanged(
            store, skill_dir, document, outside, document.readlink(), before
        )
        self.assertFalse(os.path.lexists(skill_dir / "SKILL.md"))
