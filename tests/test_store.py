"""Unit tests for the Store and its helpers.

Hermetic: every test uses an isolated $SKILLS_MANAGER_DATA tmp dir.
Filesystem is the source of truth; the DB is only an index.

Run:  python3 -m unittest discover -s tests -v
"""

import contextlib
import os
import shutil
import sqlite3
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
from skillsmgr import atomic_io, store as store_module
from skillsmgr.store import SkillNotFound, Store, StoreError, list_snapshots, read_snapshot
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
