"""A batch plan is bound to the content and state it previewed."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from sneck import context
from sneck import batch, loader, scopes, webapp
from sneck.store import Store
from sneck.webapp import WebAppServer
from smoke_fixtures import start_server_thread


def _private(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


class BatchServerCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = _private(Path(self._tmp.name).resolve())
        self.home = _private(base / "home")
        self.agents = _private(self.home / ".agents/skills")
        saved = {key: os.environ.get(key) for key in ("SNECK_DATA", "HOME")}
        os.environ["SNECK_DATA"] = str(_private(base / "data"))
        os.environ["HOME"] = str(self.home)

        def restore():
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        self.addCleanup(restore)
        self.store = Store()
        self.store.init_db()
        self.store.create("demo", "Demo skill", body="# demo\n\noriginal\n")
        self.server = WebAppServer(self.store, port=0)
        self.port = self.server.httpd.server_port
        thread = start_server_thread(self.server)

        def stop():
            self.server.shutdown()
            thread.join(timeout=5)
            self.server.httpd.server_close()
            context.set_active_store(None)

        self.addCleanup(stop)

    def request(self, method, path, body=None):
        raw = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=raw, method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def target(self, scope="global"):
        _, rows = self.request("GET", "/api/skills?scope=all&body=0")
        row = next(r for r in rows if r["name"] == "demo" and r["scope"] == scope)
        return {"name": row["name"], "scope": row["scope"], "physical_path": row["physical_path"]}

    def preview(self, operation, target, **extra):
        status, plan = self.request("POST", "/api/batch/preview",
                                    {"operation": operation, "targets": [target], **extra})
        self.assertEqual(status, 200, plan)
        return plan

    def execute(self, operation, target, plan, **extra):
        return self.request("POST", "/api/batch/execute", {
            "operation": operation, "targets": [target], "plan_id": plan["plan_id"], **extra,
        })

    def document(self) -> Path:
        return Path(self.store.data_dir) / "skills/demo/SKILL.md"


class BatchPlanBindingTests(BatchServerCase):
    def test_unchanged_target_still_executes(self):
        target = self.target()
        plan = self.preview("disable", target)
        status, result = self.execute("disable", target, plan)
        self.assertEqual(status, 200, result)
        self.assertTrue(result["ok"])

    def test_preview_reports_the_bound_content_hash(self):
        plan = self.preview("disable", self.target())
        self.assertRegex(plan["targets"][0]["content_hash"], r"^[0-9a-f]{64}$")

    def test_rewritten_document_makes_the_plan_stale(self):
        target = self.target()
        plan = self.preview("remove", target)
        self.store.edit("demo", body="# demo\n\nrewritten after review\n")
        status, result = self.execute("remove", target, plan)
        self.assertEqual(status, 400)
        self.assertIn("stale", result["error"])
        self.assertTrue(self.document().exists(), "the stale plan must not trash the skill")

    def test_toggled_state_makes_the_plan_stale(self):
        target = self.target()
        plan = self.preview("remove", target)
        self.store.disable("demo")
        status, result = self.execute("remove", target, plan)
        self.assertEqual(status, 400)
        self.assertIn("stale", result["error"])

    def test_changed_sync_destination_makes_a_forced_plan_stale(self):
        scopes.sync_skill("demo", "global", ["agents"], force=False)
        destination = self.agents / "demo/SKILL.md"
        self.assertTrue(destination.exists())
        target = self.target()
        plan = self.preview("sync", target, to_scopes=["agents"], force=True)
        edited = destination.read_text().replace("original", "local work")
        destination.write_text(edited)
        status, result = self.execute("sync", target, plan, to_scopes=["agents"], force=True)
        self.assertEqual(status, 400)
        self.assertIn("stale", result["error"])
        self.assertEqual(destination.read_text(), edited, "the destination edit must survive")

    def test_source_companion_change_makes_sync_stale(self):
        reference = self.document().parent / "reference.txt"
        reference.write_text("reviewed")
        target = self.target()
        plan = self.preview("sync", target, to_scopes=["agents"], force=True)
        reference.write_text("changed")
        status, result = self.execute("sync", target, plan, to_scopes=["agents"], force=True)
        self.assertEqual(status, 400, result)
        self.assertIn("stale", result["error"])
        self.assertFalse((self.agents / "demo").exists())

    def test_destination_companion_change_makes_sync_stale(self):
        reference = self.document().parent / "reference.txt"
        reference.write_text("reviewed")
        scopes.sync_skill("demo", "global", ["agents"], force=False)
        target = self.target()
        plan = self.preview("sync", target, to_scopes=["agents"], force=True)
        destination = self.agents / "demo/reference.txt"
        destination.write_text("local work")
        status, result = self.execute("sync", target, plan, to_scopes=["agents"], force=True)
        self.assertEqual(status, 400, result)
        self.assertIn("stale", result["error"])
        self.assertEqual("local work", destination.read_text())

    @unittest.skipIf(os.name == "nt", "Windows does not store POSIX executable bits")
    def test_permission_only_change_preserves_the_folder_after_stale_remove(self):
        companion = self.document().parent / "script.sh"
        companion.write_text("fixture script contents\n", encoding="utf-8")
        companion.chmod(0o644)
        target = self.target()
        plan = self.preview("remove", target)
        companion.chmod(0o755)
        status, result = self.execute("remove", target, plan)
        self.assertEqual(status, 400, result)
        self.assertIn("stale", result["error"])
        self.assertTrue(companion.exists())
        self.assertTrue(companion.stat().st_mode & 0o100)

    def test_batch_rejects_symlink_in_skill_tree(self):
        (self.document().parent / "reference").symlink_to(self.home, target_is_directory=True)
        status, result = self.request("POST", "/api/batch/preview", {
            "operation": "remove", "targets": [self.target()],
        })
        self.assertEqual(status, 400, result)
        self.assertIn("symlink", result["error"])

    def test_linked_target_never_hashes_outside_tree(self):
        outside = self.home / "outside"
        outside.mkdir()
        (outside / "SKILL.md").write_text("secret")
        (self.agents / "linked").symlink_to(outside, target_is_directory=True)
        row = {"name": "linked", "scope": "agents", "path": str(self.agents / "linked"),
               "physical_path": str(outside), "link_escape": True}
        with mock.patch.object(batch, "reviewed_tree_hash") as hashed:
            with self.assertRaises(webapp.StoreError):
                batch.resolve_target(row, [row], set())
            hashed.assert_not_called()

    def test_linked_destination_never_hashes_outside_tree(self):
        outside = self.home / "outside"
        outside.mkdir()
        (outside / "SKILL.md").write_text("secret")
        (self.agents / "demo").symlink_to(outside, target_is_directory=True)
        row = {"name": "demo", "scope": "agents", "path": str(self.agents / "demo"),
               "physical_path": str(outside), "read_only": True}
        target = self.target()
        # A real scan leaves the link out, so inject the row a racing scan could return.
        records = scopes.list_named({"demo"}) + [row]
        with mock.patch.object(scopes, "list_named", return_value=records), \
                mock.patch.object(batch, "reviewed_tree_hash", wraps=batch.reviewed_tree_hash) as hashed:
            with self.assertRaises(webapp.StoreError):
                batch.preview({"operation": "sync", "targets": [target], "to_scopes": ["agents"]})
        self.assertNotIn(outside.resolve(), [Path(call.args[0]).resolve() for call in hashed.call_args_list])

    def test_a_plan_reads_only_the_skills_it_names(self):
        for name in ("demo", "bystander"):
            _private(self.agents / name)
            (self.agents / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {name} copy\n---\n")
        self.store.create("elsewhere", "Another library skill", body="# e\n")
        with mock.patch.object(loader, "load_skill", wraps=loader.load_skill) as loaded, \
                mock.patch.object(Store, "_observe_index_row", autospec=True,
                                  side_effect=Store._observe_index_row) as observed:
            plan = batch.preview({"operation": "disable", "targets": [{"name": "demo", "scope": "agents"}]})
        self.assertEqual({"demo"}, {Path(call.args[0]).name for call in loaded.call_args_list})
        self.assertEqual({"demo"}, {call.args[1]["name"] for call in observed.call_args_list})
        # The other copy still counts, although it was not asked for.
        self.assertEqual("duplicated", plan["targets"][0]["instance_state"])

    def test_named_rows_match_the_full_list(self):
        for name in ("demo", "bystander"):
            _private(self.agents / name)
            (self.agents / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {name} copy\n---\n")
        (self.agents / "bystander/SKILL.md").rename(self.agents / "bystander/SKILL.md.disabled")

        def rows(records):
            return [{key: value for key, value in row.items() if key != "observed_at"} for row in records]

        full = rows(scopes.list_all())
        self.assertEqual(3, len(full))
        for wanted in ({"demo"}, {"bystander"}, {"demo", "bystander"}, {"absent"}):
            with self.subTest(wanted=wanted):
                self.assertEqual([row for row in full if row["name"] in wanted], rows(scopes.list_named(wanted)))

    def test_malformed_skill_can_be_trashed(self):
        self.document().write_text("---\nname: [broken\n---\nbody\n")
        target = self.target()
        plan = self.preview("remove", target)
        status, result = self.execute("remove", target, plan)
        self.assertEqual(200, status, result)
        self.assertTrue(result["ok"], result)
        self.assertFalse(self.document().exists())

    def test_scope_root_symlink_allows_real_child(self):
        actual = self.home / "real-agent-skills"
        self.agents.rename(actual)
        self.agents.symlink_to(actual, target_is_directory=True)
        demo = actual / "agentdemo"
        demo.mkdir()
        (demo / "SKILL.md").write_text("---\nname: agentdemo\ndescription: Demo\n---\nbody\n")
        status, rows = self.request("GET", "/api/skills?scope=all&body=0")
        row = next(r for r in rows if r["name"] == "agentdemo" and r["scope"] == "agents")
        target = {"name": row["name"], "scope": row["scope"], "physical_path": row["physical_path"]}
        plan = self.preview("remove", target)
        status, result = self.execute("remove", target, plan)
        self.assertEqual(200, status, result)
        self.assertTrue(result["ok"], result)


class BatchSelectedCopyTests(BatchServerCase):
    """Subfolders can hold one name twice; a batch changes the copy it showed."""

    def setUp(self):
        super().setUp()
        for group in ("a", "b"):
            folder = _private(self.agents / group / "twin")
            (folder / "SKILL.md").write_text(f"---\nname: twin\ndescription: {group}\n---\nbody\n", encoding="utf-8")

    def second(self):
        _, rows = self.request("GET", "/api/skills?scope=all&body=0")
        row = next(r for r in rows if r["name"] == "twin" and r["path"].endswith(os.path.join("b", "twin")))
        return {"name": "twin", "scope": row["scope"], "physical_path": row["physical_path"]}

    def present(self):
        return sorted(path.relative_to(self.agents).as_posix() for path in self.agents.rglob("SKILL.md*"))

    def test_turn_off_then_on_changes_the_selected_copy(self):
        for operation, expected in (("disable", "b/twin/SKILL.md.disabled"), ("enable", "b/twin/SKILL.md")):
            target = self.second()
            self.execute(operation, target, self.preview(operation, target))
            self.assertEqual(self.present(), ["a/twin/SKILL.md", expected])

    def test_trash_and_copy_refuse_it_rather_than_act_on_the_other(self):
        for operation in ("remove", "sync"):
            status, result = self.request("POST", "/api/batch/preview", {
                "operation": operation, "targets": [self.second()], "to_scopes": ["claude-code"]})
            self.assertEqual(status, 400, result)
        self.assertEqual(self.present(), ["a/twin/SKILL.md", "b/twin/SKILL.md"])


if __name__ == "__main__":
    unittest.main()
