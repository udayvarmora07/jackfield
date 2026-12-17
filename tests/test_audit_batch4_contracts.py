"""Unaddressable names, scan budgets, home/root selection, lock table, HTTP degradation and Store contracts."""

from __future__ import annotations

import http.client
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from skillsmgr import context


class BatchFourCase(unittest.TestCase):
    """Base: fresh HOME + data root per test, no environment leakage."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self._old = {key: os.environ.get(key) for key in ("HOME", "SKILLS_MANAGER_DATA")}
        os.environ["HOME"] = str(self.home)
        os.environ["SKILLS_MANAGER_DATA"] = str(self.base / "data")
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for key, old in self._old.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


class UnaddressableNamesTests(BatchFourCase):
    def _scope_skill(self, name: str, description: str = "A skill for tests.") -> Path:
        target = self.home / ".agents" / "skills" / name
        target.mkdir(parents=True)
        (target / "SKILL.md").write_text(
            f"---\nname: {name if name.islower() else 'x'}\ndescription: {description}\n---\nbody\n",
            encoding="utf-8",
        )
        return target

    def test_a_dot_directory_is_listed_but_marked_unaddressable(self):
        self._scope_skill("good", "A perfectly good skill.")
        self._scope_skill(".hidden-skill", "A hidden directory skill.")

        from skillsmgr import scopes

        rows = {row["name"]: row for row in scopes.scan_scope("agents")}

        self.assertIn(".hidden-skill", rows, "the filesystem entry must stay visible")
        self.assertFalse(rows[".hidden-skill"]["addressable"])
        self.assertIn("unaddressable", rows[".hidden-skill"]["instance_states"])
        self.assertTrue(rows["good"]["addressable"])
        self.assertNotIn("unaddressable", rows["good"]["instance_states"])

    def test_a_non_canonical_name_keeps_its_content_and_is_not_a_link_escape(self):
        self._scope_skill("Upper-Case", "An upper-case directory name.")

        from skillsmgr import scopes

        row = next(r for r in scopes.scan_scope("agents") if r["name"] == "Upper-Case")
        self.assertFalse(row.get("link_escape"))
        self.assertFalse(row["addressable"])
        self.assertEqual(row["description"], "An upper-case directory name.")
        self.assertIn("unaddressable", row["instance_states"])

    def test_a_container_dot_directory_is_a_husk_not_a_link_escape(self):
        # Codex materializes its bundled skills under ~/.codex/skills/.system/;
        # the container has no SKILL.md of its own.  The v2 Inbox shows it as
        # "Not a skill" (docs/08), so the row stays, but it must say what it is
        # -- a document-less, unaddressable folder -- not "escapes managed root".
        root = self.home / ".codex" / "skills"
        (root / ".system" / "imagegen").mkdir(parents=True)
        (root / ".system" / "imagegen" / "SKILL.md").write_text(
            "---\nname: imagegen\ndescription: Bundled.\n---\nbody\n", encoding="utf-8"
        )

        from skillsmgr import scopes

        rows = [r for r in scopes.scan_scope("codex") if r["name"] == ".system"]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["document_missing"])
        self.assertFalse(rows[0].get("link_escape"))
        self.assertFalse(rows[0]["addressable"])
        self.assertIn("unaddressable", rows[0]["instance_states"])
        # An empty folder with a valid name keeps the historical contract.
        (root / "empty-valid").mkdir()
        self.assertNotIn("empty-valid", [r["name"] for r in scopes.scan_scope("codex")])

    def test_an_undecodable_document_reports_no_mojibake_description(self):
        target = self.home / ".agents" / "skills" / "badenc"
        target.mkdir(parents=True)
        (target / "SKILL.md").write_bytes(
            b"---\nname: badenc\ndescription: \xff\xff bad\n---\nbody\n"
        )

        from skillsmgr import scopes

        row = next(r for r in scopes.scan_scope("agents") if r["name"] == "badenc")
        self.assertTrue(row["malformed"])
        self.assertIn("not valid UTF-8", row["decode_error"])
        self.assertEqual(row["description"], "")
        self.assertNotIn("\ufffd", row["description"])


class RogueIndexRowTests(BatchFourCase):
    def _store_with_rogue_row(self):
        from skillsmgr.store import Store

        store = Store()
        store.init_db()
        target = store.skills_dir / "Bad_Name"
        target.mkdir(parents=True)
        (target / "SKILL.md").write_text(
            "---\nname: Bad_Name\ndescription: A rogue row skill.\n---\nbody\n",
            encoding="utf-8",
        )
        store.create("fine", "A perfectly fine skill.")
        conn = sqlite3.connect(store.db_path)
        conn.execute(
            "INSERT INTO skills (name, status, description, body, category, disabled) "
            "VALUES ('Bad_Name', 'active', 'rogue', 'body', 'uncategorized', 0)"
        )
        conn.commit()
        conn.close()
        return store

    def test_one_rogue_row_no_longer_kills_every_global_aggregate(self):
        from skillsmgr import scopes

        store = self._store_with_rogue_row()
        context.set_active_store(store)
        self.addCleanup(context.set_active_store, None)

        for label, call in (
            ("list()", store.list),
            ("scan_scope('global')", lambda: scopes.scan_scope("global")),
            ("list_all()", scopes.list_all),
            ("find_duplicates()", scopes.find_duplicates),
            ("list_scopes()", scopes.list_scopes),
        ):
            with self.subTest(label=label):
                call()

    def test_the_rogue_row_is_reported_as_unaddressable_residue(self):
        from skillsmgr import scopes

        store = self._store_with_rogue_row()
        context.set_active_store(store)
        self.addCleanup(context.set_active_store, None)

        rows = {row["name"]: row for row in scopes.scan_scope("global")}
        self.assertIn("Bad_Name", rows)
        self.assertFalse(rows["Bad_Name"]["addressable"])
        self.assertTrue(rows["Bad_Name"]["malformed"])
        self.assertIn("canonical name rule", rows["Bad_Name"]["decode_error"])
        self.assertIsNone(rows["Bad_Name"]["path"])
        self.assertIn("fine", rows)


class BudgetEnforcementTests(BatchFourCase):
    def test_the_both_load_scan_respects_max_instances(self):
        from skillsmgr import effective

        project = self.base / "mono"
        for i in range(effective.MAX_ROOTS):
            for j in range(20):
                target = project / f"apps/a{i:02d}" / ".claude" / "skills" / f"s{i:02d}x{j:02d}"
                target.mkdir(parents=True)
                (target / "SKILL.md").write_text(
                    f"---\nname: s{i:02d}x{j:02d}\ndescription: skill {i} {j} here.\n---\nb\n",
                    encoding="utf-8",
                )

        report = effective.explain("claude-code", project)

        tier_total = sum(
            len(tier["instances"]) + len(tier["skipped"]) for tier in report["tiers"]
        )
        also_total = sum(len(entry.get("also_loads") or []) for entry in report["skills"].values())
        self.assertLessEqual(tier_total + also_total, effective.MAX_INSTANCES)
        self.assertTrue(
            any("truncated" in warning for warning in report["warnings"]),
            f"no truncation warning in {report['warnings']}",
        )


class HomeAndRelativeRootTests(BatchFourCase):
    def test_an_empty_home_does_not_relocate_scopes_to_the_root(self):
        from skillsmgr import paths, scopes

        self.addCleanup(os.environ.__setitem__, "HOME", str(self.home))
        os.environ["HOME"] = ""

        self.assertNotEqual(str(paths.home_dir()), "/")
        bases = [scope.base for scope in scopes.known_scopes()]
        for base in bases:
            self.assertFalse(
                str(base).startswith("/."),
                f"scope relocated to the filesystem root: {base}",
            )

    def test_a_whitespace_home_is_treated_as_unset(self):
        from skillsmgr import paths

        self.addCleanup(os.environ.__setitem__, "HOME", str(self.home))
        os.environ["HOME"] = "   "
        self.assertNotEqual(str(paths.home_dir()), "/")


class FlatPathShortCircuitTests(BatchFourCase):
    def test_a_grouping_directory_sharing_the_skill_name_does_not_hide_it(self):
        target = self.home / ".cursor" / "skills" / "deploy" / "deploy"
        target.mkdir(parents=True)
        (target / "SKILL.md").write_text(
            "---\nname: deploy\ndescription: A nested deploy skill.\n---\nbody\n",
            encoding="utf-8",
        )

        from skillsmgr import scopes

        listed = scopes.scan_scope("cursor")
        self.assertEqual([row["name"] for row in listed], ["deploy"])
        record = scopes.get_skill("cursor", "deploy")
        self.assertEqual(Path(record["path"]).name, "deploy")
        self.assertEqual(Path(record["path"]).parent.name, "deploy")
        self.assertEqual(record["description"], "A nested deploy skill.")


class TemplateCreationTests(BatchFourCase):
    def test_create_template_still_works_and_rejects_duplicates(self):
        from skillsmgr import templates

        target = templates.create_template(self.base / "t", "demo")
        self.assertTrue(target.is_file())
        with self.assertRaises(FileExistsError):
            templates.create_template(self.base / "t", "demo")


class BoundedLockTableTests(BatchFourCase):
    def _lock(self, name: str):
        from skillsmgr import atomic_io

        return atomic_io.mutation_lock(self.base / name / "SKILL.md")

    def _churn(self):
        from skillsmgr import atomic_io

        for index in range(atomic_io.MAX_MUTATION_LOCKS * 3):
            self._lock(f"churn-{index}")

    def test_an_idle_lock_is_dropped_once_the_table_is_full(self):
        first = self._lock("idle")
        self._churn()
        self.assertIsNot(self._lock("idle"), first, "the lock table grows without bound")

    def test_the_same_path_still_yields_the_same_lock(self):
        self.assertIs(self._lock("same"), self._lock("same"))

    def test_a_held_lock_is_never_evicted(self):
        held = self._lock("held")
        held.acquire()
        self.addCleanup(held.release)
        self._churn()
        self.assertIs(self._lock("held"), held, "a held lock was evicted, which would break exclusion")

    def test_a_lock_held_twice_is_not_free_after_one_release(self):
        from skillsmgr import atomic_io

        held = self._lock("held-twice")
        held.acquire()
        held.acquire()
        try:
            self.assertFalse(atomic_io._lock_is_free(held))
            held.release()
            self.assertFalse(atomic_io._lock_is_free(held),
                             "still held once, so a try-acquire by its owner must not report it free")
        finally:
            held.release()

    def test_a_lock_held_by_another_thread_is_not_free(self):
        from skillsmgr import atomic_io

        held = self._lock("held-by-other")
        acquired = threading.Event()
        release_now = threading.Event()

        def hold():
            held.acquire()
            acquired.set()
            release_now.wait(timeout=5)
            held.release()

        thread = threading.Thread(target=hold, daemon=True)
        thread.start()
        self.assertTrue(acquired.wait(timeout=5))
        try:
            self.assertFalse(atomic_io._lock_is_free(held))
        finally:
            release_now.set()
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())

    def test_a_released_lock_is_free(self):
        from skillsmgr import atomic_io

        lock = self._lock("released")
        lock.acquire()
        lock.release()
        self.assertTrue(atomic_io._lock_is_free(lock))


class WebAppHardeningTests(BatchFourCase):
    @classmethod
    def _serve(cls, store):
        from skillsmgr import webapp

        server = webapp.WebAppServer(store, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread

    def _store(self):
        from skillsmgr.store import Store

        store = Store()
        store.init_db()
        store.create("demo", "A demo skill for HTTP tests.")
        return store

    def _request(self, port, method, path):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request(method, path)
        response = conn.getresponse()
        body = response.read()
        headers = {key.lower(): value for key, value in response.getheaders()}
        conn.close()
        return response.status, body, headers

    def test_a_failed_stats_enrichment_still_fills_documented_keys(self):
        store = self._store()
        server, thread = self._serve(store)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)

        with mock.patch("skillsmgr.scopes.list_scopes", side_effect=RuntimeError("boom")):
            status, body, headers = self._request(server.port, "GET", "/api/stats?scope=all")

        self.assertEqual(status, 200)
        payload = json.loads(body)
        for key in ("scopes", "all_total", "all_tokens", "window_tokens", "largest"):
            self.assertIn(key, payload, f"{key} missing from the degraded payload")


class ReusableWorkflowPinTests(unittest.TestCase):
    def test_the_sha_pin_contract_covers_reusable_workflow_refs(self):
        from tests.test_ci_release_contracts import _SHA_RE, _THIRD_PARTY_PIN_RE

        sha = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"
        reusable = f"      - uses: owner/repo/.github/workflows/reusable.yml@{sha}"
        match = _THIRD_PARTY_PIN_RE.match(reusable)
        self.assertIsNotNone(match, "a reusable-workflow ref must be pin-checked")
        self.assertTrue(_SHA_RE.match(match.group(2)))

        moving = "      - uses: owner/repo/.github/workflows/reusable.yml@main"
        match = _THIRD_PARTY_PIN_RE.match(moving)
        self.assertIsNotNone(match)
        self.assertFalse(_SHA_RE.match(match.group(2)))

        for first_party in ("      - uses: actions/checkout@v4",
                            "      - uses: github/codeql-action/upload-sarif@v3"):
            self.assertIsNone(_THIRD_PARTY_PIN_RE.match(first_party))


class DocumentedStoreContractTests(BatchFourCase):
    def test_create_and_edit_return_their_documented_shapes(self):
        from skillsmgr.store import Store

        store = Store()
        store.init_db()
        created = store.create("demo", "A demo skill here.")
        self.assertEqual(sorted(created), ["name", "path"])
        edited = store.edit("demo", license="MIT")
        self.assertEqual(sorted(edited), ["changed", "name"])

    def test_a_failed_recreate_keeps_the_original_history_record(self):
        from skillsmgr.store import Store, StoreError

        store = Store()
        store.init_db()
        store.create("demo", "First creation here.")
        store.remove("demo")
        self.assertIn("create", [row["action"] for row in store.history("demo")])

        with mock.patch.object(store, "_upsert_entry", side_effect=StoreError("db failed")):
            with self.assertRaises(StoreError):
                store.create("demo", "Second creation here.")

        actions = [row["action"] for row in store.history("demo")]
        self.assertIn("create", actions, "the original creation record was erased")

    def test_a_users_own_tmp_file_is_not_a_transaction_artifact(self):
        from skillsmgr.store import Store

        store = Store()
        store.init_db()
        store.create("demo", "A demo skill here.")
        (store.skills_dir / "demo" / "notes.tmp").write_text("user data", encoding="utf-8")

        report = store.doctor()
        self.assertEqual(report["temporary_files"], [])
        self.assertTrue(report["ok"])

if __name__ == "__main__":
    unittest.main()
