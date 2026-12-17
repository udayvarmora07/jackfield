"""Hermetic public contract tests for global and agent scope adapters.

These tests exercise the same scope-facing operations against the manager's
(global) root and a user/agent root.  All filesystem and index state lives in
an isolated temporary HOME/data directory.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skillsmgr import context
from skillsmgr import scopes
from skillsmgr import tokens
from skillsmgr.store import SkillNotFound, StoreError


class IsolatedScopeTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old_home = os.environ.get("HOME")
        self._old_data = os.environ.get("SKILLS_MANAGER_DATA")
        os.environ["HOME"] = self._tmp.name
        os.environ["SKILLS_MANAGER_DATA"] = str(Path(self._tmp.name) / "data")
        self.store = scopes.Store()
        context.set_active_store(self.store)
        self.store.init_db()
        self.addCleanup(self._reset_environment)

    def _reset_environment(self):
        context.set_active_store(None)
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        if self._old_data is None:
            os.environ.pop("SKILLS_MANAGER_DATA", None)
        else:
            os.environ["SKILLS_MANAGER_DATA"] = self._old_data

    def _root(self, scope_id: str) -> Path:
        if scope_id == "global":
            return self.store.skills_dir
        return next(item.base for item in scopes.known_scopes() if item.id == scope_id)

    def _create(self, scope_id: str, name: str = "contract", description: str = "Contract skill"):
        return scopes.create_skill(
            scope_id,
            name,
            description,
            category="testing",
            body="Original contract body",
        )


class TestGlobalAndFlatAgentContracts(IsolatedScopeTestCase):
    """Operations shared by the global and flat ``agents`` adapters."""

    def test_list_get_create_edit_contract(self):
        for scope_id in ("global", "agents"):
            with self.subTest(scope=scope_id):
                self._create(scope_id)
                listed = scopes.scan_scope(scope_id)
                self.assertEqual([row["name"] for row in listed], ["contract"])
                self.assertEqual(listed[0]["scope"], scope_id)
                self.assertEqual(scopes.get_skill(scope_id, "contract")["description"], "Contract skill")

                changed = scopes.edit_skill(
                    scope_id,
                    "contract",
                    description="Edited contract",
                    body="Edited contract body",
                )
                self.assertTrue(changed["changed"])
                record = scopes.get_skill(scope_id, "contract")
                self.assertEqual(record["description"], "Edited contract")
                self.assertEqual(record["body"], "Edited contract body\n")

    def test_disable_enable_contract(self):
        for scope_id in ("global", "agents"):
            with self.subTest(scope=scope_id):
                self._create(scope_id)
                disabled = scopes.toggle_skill(scope_id, "contract", enable=False)
                self.assertTrue(disabled["disabled"])
                row = scopes.scan_scope(scope_id)[0]
                if scope_id == "global":
                    self.assertEqual(row["disabled"], 1)
                else:
                    self.assertEqual(row["status"], "disabled")
                    self.assertTrue(row["disabled"])
                self.assertTrue((self._root(scope_id) / "contract" / "SKILL.md.disabled").is_file())

                enabled = scopes.toggle_skill(scope_id, "contract", enable=True)
                self.assertFalse(enabled["disabled"])
                self.assertEqual(scopes.scan_scope(scope_id)[0]["status"], "active")
                self.assertTrue((self._root(scope_id) / "contract" / "SKILL.md").is_file())

    def test_remove_contract_and_global_restore_from_trash(self):
        for scope_id in ("global", "agents"):
            with self.subTest(scope=scope_id):
                self._create(scope_id)
                result = scopes.remove_skill(scope_id, "contract")
                self.assertEqual(result["action"], "trashed")
                self.assertEqual(scopes.scan_scope(scope_id), [])
                self.assertFalse((self._root(scope_id) / "contract").exists())
                self.assertTrue(Path(result["trash_path"]).is_dir())

                if scope_id == "global":
                    restored = self.store.restore("contract")
                    self.assertEqual(restored["name"], "contract")
                    self.assertEqual(scopes.get_skill(scope_id, "contract")["description"], "Contract skill")

    def test_snapshot_restore_contract(self):
        for scope_id in ("global", "agents"):
            with self.subTest(scope=scope_id):
                self._create(scope_id)
                scopes.edit_skill(scope_id, "contract", body="Changed contract body")
                snapshots = scopes.list_snapshots_for(scope_id, "contract")
                self.assertEqual(len(snapshots), 1)
                restored = scopes.restore_snapshot(scope_id, "contract", snapshots[0])
                if scope_id == "global":
                    self.assertEqual(restored["name"], "contract")
                else:
                    self.assertEqual(restored["scope"], scope_id)
                self.assertEqual(scopes.get_skill(scope_id, "contract")["body"], "Original contract body\n")

    def test_purge_remove_contract(self):
        for scope_id in ("global", "agents"):
            with self.subTest(scope=scope_id):
                self._create(scope_id)
                result = scopes.remove_skill(scope_id, "contract", purge=True)
                self.assertEqual(result["action"], "purged")
                self.assertEqual(scopes.scan_scope(scope_id), [])
                self.assertFalse((self._root(scope_id) / "contract").exists())

    def test_search_contract_in_each_scope_and_aggregate(self):
        self._create("global", "global-contract", "Global needle skill")
        self._create("agents", "agent-contract", "Agent needle skill")
        for scope_id, expected in (
            ("global", {"global-contract"}),
            ("agents", {"agent-contract"}),
            ("all", {"global-contract", "agent-contract"}),
        ):
            with self.subTest(scope=scope_id):
                hits = scopes.search_all("needle", scope_id=scope_id)
                self.assertEqual({hit["name"] for hit in hits}, expected)

    def test_missing_names_and_invalid_inputs_are_consistent(self):
        for scope_id in ("global", "agents"):
            with self.subTest(scope=scope_id):
                with self.assertRaises(SkillNotFound):
                    scopes.get_skill(scope_id, "missing")
                with self.assertRaises(SkillNotFound):
                    scopes.toggle_skill(scope_id, "missing", enable=False)
                with self.assertRaises(StoreError):
                    scopes.create_skill(scope_id, "bad name", "Description")
                with self.assertRaises(StoreError):
                    scopes.search_all("x" * 201, scope_id=scope_id)

    def test_safe_scope_skill_path_refuses_non_string_names(self):
        scope = next(item for item in scopes.known_scopes() if item.id == "agents")
        for name in (None, 123):
            with self.subTest(name=name):
                with self.assertRaises(StoreError):
                    scopes.safe_scope_skill_path(scope, name)


class TestScopeDiscoveryContracts(IsolatedScopeTestCase):
    def test_disabled_and_malformed_agent_instances_are_observable(self):
        self._create("agents", "disabled-one", "Disabled skill")
        scopes.toggle_skill("agents", "disabled-one", enable=False)
        malformed = Path(self._tmp.name) / ".agents" / "skills" / "broken"
        malformed.mkdir(parents=True)
        (malformed / "SKILL.md").write_text(
            "---\nname: [broken\n---\nbody\n", encoding="utf-8"
        )

        rows = {row["name"]: row for row in scopes.scan_scope("agents")}
        self.assertEqual(rows["disabled-one"]["status"], "disabled")
        self.assertIn("disabled", rows["disabled-one"]["instance_states"])
        self.assertTrue(rows["broken"]["malformed"])
        self.assertIn("invalid", rows["broken"]["instance_states"])
        self.assertTrue(scopes.get_skill("agents", "broken")["malformed"])

    def test_the_loader_and_the_validator_agree_about_an_invalid_document(self):
        from skillsmgr.loader import load_skill
        from skillsmgr.validator import validate_skill

        no_frontmatter = Path(self._tmp.name) / ".agents" / "skills" / "nofm"
        no_frontmatter.mkdir(parents=True)
        (no_frontmatter / "SKILL.md").write_text("# just a heading\n", encoding="utf-8")

        entry = load_skill(no_frontmatter)
        verdict = validate_skill("nofm", no_frontmatter)

        self.assertEqual(entry["missing_required"], ["name", "description"])
        self.assertTrue(entry["malformed"], "the loader called an invalid document loadable")
        self.assertFalse(verdict.valid)
        self.assertEqual(entry["malformed"], not verdict.valid)

    def test_effective_does_not_offer_an_invalid_document_as_a_candidate(self):
        from skillsmgr import effective

        target = Path(self._tmp.name) / ".cursor" / "skills" / "broken"
        target.mkdir(parents=True)
        (target / "SKILL.md").write_text("# no frontmatter here\n", encoding="utf-8")

        report = effective.explain("cursor", Path(self._tmp.name))

        entry = report["skills"].get("broken")
        self.assertIsNotNone(entry, "the invalid document vanished from the report")
        self.assertNotIn(entry["resolution"], ("resolved", "both-load-only"))
        tiers = {tier["id"]: tier for tier in report["tiers"]}
        skipped = [row for tier in tiers.values() for row in tier["skipped"]]
        self.assertIn("broken", [row["name"] for row in skipped])

    def test_recursive_and_flat_discovery_are_distinct(self):
        flat_root = Path(self._tmp.name) / ".codex" / "skills"
        flat_nested = flat_root / "category" / "nested-flat"
        flat_nested.mkdir(parents=True)
        (flat_nested / "SKILL.md").write_text(
            "---\nname: nested-flat\ndescription: Flat nested\n---\nbody\n",
            encoding="utf-8",
        )
        recursive_root = Path(self._tmp.name) / ".cursor" / "skills"
        recursive_nested = recursive_root / "category" / "nested-recursive"
        recursive_nested.mkdir(parents=True)
        (recursive_nested / "SKILL.md").write_text(
            "---\nname: nested-recursive\ndescription: Recursive nested\n---\nbody\n",
            encoding="utf-8",
        )

        self.assertEqual(scopes.scan_scope("agents"), [])
        recursive_rows = scopes.scan_scope("cursor")
        self.assertEqual([row["name"] for row in recursive_rows], ["nested-recursive"])
        self.assertTrue(recursive_rows[0]["discovery_recursive"])
        self.assertEqual(scopes.get_skill("cursor", "nested-recursive")["description"], "Recursive nested")

    def test_availability_states_are_public_and_distinct(self):
        missing = scopes.Scope(
            "missing", "Missing", Path(self._tmp.name) / "missing", "agent", True
        )
        readonly_root = Path(self._tmp.name) / "readonly"
        readonly_root.mkdir()
        readonly = scopes.Scope("readonly", "Readonly", readonly_root, "agent", False)
        unsupported = scopes.Scope(
            "unsupported", "Unsupported", Path(self._tmp.name) / "unsupported", "agent", True, supported=False
        )
        with mock.patch("skillsmgr.scopes.known_scopes", return_value=[missing, readonly, unsupported]):
            descriptors = {
                item["id"]: item for item in scopes.list_scopes(include_missing=True)
            }
        self.assertEqual(descriptors["missing"]["availability"], "missing")
        self.assertEqual(descriptors["readonly"]["availability"], "read-only")
        self.assertEqual(descriptors["unsupported"]["availability"], "unsupported")

    def test_aggregate_lists_one_descriptor_for_resolved_aliases(self):
        agents_root = Path(self._tmp.name) / ".agents" / "skills"
        agents_root.mkdir(parents=True)
        (agents_root / "shared").mkdir()
        (agents_root / "shared" / "SKILL.md").write_text(
            "---\nname: shared\ndescription: Shared\n---\nbody\n", encoding="utf-8"
        )
        cursor_root = Path(self._tmp.name) / ".cursor" / "skills"
        cursor_root.parent.mkdir(parents=True)
        cursor_root.symlink_to(agents_root, target_is_directory=True)

        descriptors = scopes.list_scopes(include_missing=True)
        physical = [Path(item["path"]).resolve() for item in descriptors]
        self.assertEqual(len(physical), len(set(physical)))
        merged = scopes.list_all()
        shared = [row for row in merged if row["name"] == "shared"]
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0]["scope"], "cursor")

    def test_unreadable_document_is_reported_instead_of_aborting_the_scope(self):
        import stat

        self._create("agents", "good", description="A readable skill")
        self._create("agents", "locked", description="A skill about to be locked")
        locked = self._root("agents") / "locked" / "SKILL.md"
        locked.chmod(0o000)
        self.addCleanup(lambda: locked.chmod(0o644))
        if os.access(locked, os.R_OK):  # pragma: no cover - running as root
            self.skipTest("permission bits are not enforced for this user")
        self.assertTrue(stat.S_ISREG(locked.stat().st_mode))

        rows = scopes.scan_scope("agents")

        by_name = {row["name"]: row for row in rows}
        self.assertEqual(sorted(by_name), ["good", "locked"])
        self.assertFalse(by_name["good"]["malformed"])
        self.assertTrue(by_name["locked"]["malformed"])
        self.assertIn("cannot be read", by_name["locked"]["decode_error"])

        # The aggregate view must survive too.
        self.assertEqual(
            sorted({row["name"] for row in scopes.list_all() if row["scope"] == "agents"}),
            ["good", "locked"],
        )

    def test_a_tool_list_is_written_the_same_way_in_every_scope(self):
        for scope_id in ("global", "agents"):
            with self.subTest(scope=scope_id):
                scopes.create_skill(scope_id, "tooled", "Tools",
                                    allowed_tools=[" Read ", "", "Edit"])
                self.assertIn("allowed-tools: [Read, Edit]\n", scopes.get_raw(scope_id, "tooled"))
                scopes.edit_skill(scope_id, "tooled", allowed_tools=(" Bash", " "))
                self.assertIn("allowed-tools: [Bash]\n", scopes.get_raw(scope_id, "tooled"))

    def test_global_scope_has_one_identity_across_every_view(self):
        other = Path(self._tmp.name) / "other-data"
        injected = scopes.Store(data_dir=other)
        injected.init_db()
        context.set_active_store(injected)
        self._create("agents", "deploy", "An agent skill")

        result = scopes.sync_skill("deploy", "agents", ["global"])

        self.assertEqual(result["synced"], ["global"])
        env_root = Path(os.environ["SKILLS_MANAGER_DATA"]) / "skills-manager" / "skills"
        self.assertFalse((env_root / "deploy").is_dir(), "wrote to the env root")
        self.assertTrue((other / "skills" / "deploy").is_dir())
        self.assertEqual([row["name"] for row in injected.list()], ["deploy"])
        self.assertEqual(
            [row["name"] for row in scopes.scan_scope("global")], ["deploy"]
        )
        global_descriptor = next(
            item for item in scopes.list_scopes() if item["id"] == "global"
        )
        self.assertEqual(
            Path(global_descriptor["path"]).resolve(), injected.skills_dir.resolve()
        )
        self.assertEqual(scopes.get_skill("global", "deploy")["name"], "deploy")

    def test_same_name_instances_in_one_recursive_scope_are_all_listed(self):
        root = Path(self._tmp.name) / ".cursor" / "skills"
        for sub, description in (
            ("apps/api/docs", "api docs skill"),
            ("apps/web/docs", "web docs skill"),
            ("apps/web/web-only", "unique skill"),
        ):
            target = root / sub
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text(
                f"---\nname: {Path(sub).name}\ndescription: {description}\n---\nbody\n",
                encoding="utf-8",
            )

        scanned = scopes.scan_scope("cursor")
        merged = scopes.list_all()

        self.assertEqual(len(scanned), 3)
        self.assertEqual(len(merged), 3)
        docs = [row for row in merged if row["name"] == "docs"]
        self.assertEqual(len(docs), 2)
        for row in docs:
            self.assertIn("duplicated", row["instance_states"])
            self.assertIn("divergent", row["instance_states"])
        self.assertEqual(
            len(merged),
            sum(item["count"] for item in scopes.list_scopes() if item["id"] == "cursor"),
        )



class TestGetRawUsesTheBoundStore(IsolatedScopeTestCase):
    def test_global_fallback_never_reads_the_environment_data_root(self):
        """An indexed row with no directory must not fall back to ``$SKILLS_MANAGER_DATA``."""
        bound_data = Path(self._tmp.name) / "bound"
        bound = scopes.Store(data_dir=bound_data)
        bound.init_db()
        bound.create("ghost", "Bound store skill")
        import shutil
        shutil.rmtree(bound.skills_dir / "ghost")
        env_skill = self.store.skills_dir / "ghost"
        env_skill.mkdir()
        (env_skill / "SKILL.md").write_text("---\nname: ghost\ndescription: env\n---\nENV\n", encoding="utf-8")
        context.set_active_store(bound)
        with self.assertRaises(SkillNotFound):
            scopes.get_raw("global", "ghost")


class GetSkillDetailContracts(IsolatedScopeTestCase):
    def _get_skill(self, scope_id: str, name: str) -> dict:
        try:
            return scopes.get_skill(scope_id, name)
        except Exception as exc:
            self.fail(f"get_skill({scope_id!r}, {name!r}) raised {type(exc).__name__}: {exc}")

    def test_global_skill_detail_reports_measurements_and_frontmatter_split(self):
        body = "# Rich\n\nA body line for tokens.\n"
        self.store.create("rich", "Rich global skill", body=body)
        folder = self.store.skills_dir / "rich"
        text = (folder / "SKILL.md").read_text(encoding="utf-8")
        expected = tokens.estimate(text)
        body_tokens = tokens.estimate(body)["tokens"]
        record = self._get_skill("global", "rich")
        self.assertEqual(record.get("scope"), "global")
        self.assertEqual(record.get("scope_label"), scopes.GLOBAL_LABEL)
        self.assertEqual(record.get("tokens"), expected["tokens"])
        self.assertEqual(record.get("tokens_method"), expected["method"])
        self.assertEqual(record.get("tokens_pct"), expected["pct_window"])
        self.assertEqual(record.get("chars"), expected["chars"])
        self.assertEqual(record.get("lines"), expected["lines"])
        self.assertEqual(record.get("body_tokens"), body_tokens)
        self.assertEqual(
            record.get("frontmatter_tokens"),
            max(0, expected["tokens"] - body_tokens),
        )

        manual = self.store.skills_dir / "manual"
        manual.mkdir()
        manual_text = "---\nname: manual\ndescription: Manual skill\n---\n"
        (manual / "SKILL.md").write_text(manual_text, encoding="utf-8")
        self.store.resync()
        manual_record = self._get_skill("global", "manual")
        self.assertEqual(manual_record.get("body_tokens"), 0)
        self.assertEqual(
            manual_record.get("frontmatter_tokens"),
            tokens.estimate(manual_text)["tokens"],
        )
        self.assertEqual(manual_record.get("lines"), tokens.estimate(manual_text)["lines"])

        self.store.create("blank", "Blank document", body="")
        (self.store.skills_dir / "blank" / "SKILL.md").write_text("", encoding="utf-8")
        blank_record = self._get_skill("global", "blank")
        self.assertEqual(blank_record.get("tokens"), 0)
        self.assertEqual(blank_record.get("frontmatter_tokens"), 0)
        self.assertEqual(blank_record.get("lines"), 0)

    def test_agent_skill_detail_reports_fields_status_and_provenance(self):
        body = "# Agent\n\nBody for tokens.\n"
        created = scopes.create_skill(
            "agents",
            "rich",
            "Use when testing.",
            license="MIT",
            category="dev",
            version="2.0",
            compatibility="Python 3.11+",
            allowed_tools="Read, Grep",
            body=body,
        )
        text = (Path(created["path"]) / "SKILL.md").read_text(encoding="utf-8")
        expected = tokens.estimate(text)
        body_tokens = tokens.estimate(body)["tokens"]

        record = self._get_skill("agents", "rich")
        self.assertEqual(record.get("scope"), "agents")
        self.assertEqual(record.get("scope_label"), "Agents")
        self.assertEqual(record.get("status"), "active")
        self.assertEqual(record.get("name"), "rich")
        self.assertEqual(record.get("description"), "Use when testing.")
        self.assertEqual(record.get("license"), "MIT")
        self.assertEqual(record.get("category"), "dev")
        self.assertEqual(record.get("version"), "2.0")
        self.assertEqual(record.get("compatibility"), "Python 3.11+")
        self.assertEqual(record.get("allowed_tools"), "Read, Grep")
        self.assertEqual(record.get("body"), body)
        self.assertEqual(record.get("tokens"), expected["tokens"])
        self.assertEqual(record.get("body_tokens"), body_tokens)
        self.assertEqual(
            record.get("frontmatter_tokens"),
            max(0, expected["tokens"] - body_tokens),
        )
        self.assertEqual(record.get("lines"), expected["lines"])
        self.assertEqual((record.get("provenance") or {}).get("scope"), "agents")
        self.assertEqual(
            (record.get("provenance") or {}).get("consumer"),
            "shared-agent-skills",
        )
        self.assertIn("native_state", record)

        scopes.create_skill("agents", "parked", "Parked skill")
        scopes.toggle_skill("agents", "parked", enable=False)
        parked = self._get_skill("agents", "parked")
        self.assertEqual(parked.get("status"), "disabled")

        scopes.create_skill("agents", "empty", "Empty skill")
        empty_document = Path(scopes.scope_by_id("agents").base) / "empty" / "SKILL.md"
        empty_document.write_text("", encoding="utf-8")
        empty = self._get_skill("agents", "empty")
        self.assertEqual(empty.get("tokens"), 0)
        self.assertEqual(empty.get("body_tokens"), 0)
        self.assertEqual(empty.get("frontmatter_tokens"), 0)
        self.assertEqual(empty.get("lines"), 0)


class ListScopesDescriptorContracts(IsolatedScopeTestCase):
    def test_scope_descriptor_uses_records_and_reports_every_field(self):
        base = Path(self._tmp.name) / ".agents" / "skills"
        base.mkdir(parents=True)
        records = [
            {"name": "one", "scope": "agents", "tokens": 10},
            {"name": "two", "scope": "agents", "tokens": 20},
        ]
        try:
            descriptors = scopes.list_scopes(records=records)
        except Exception as exc:
            self.fail(f"list_scopes raised {type(exc).__name__}: {exc}")
        agents = [row for row in descriptors if row.get("id") == "agents"]
        self.assertEqual(len(agents), 1)
        self.assertEqual(
            agents[0],
            {
                "id": "agents",
                "label": "Agents",
                "formerly": "",
                "path": str(base),
                "physical_root": str(base.resolve()),
                "kind": "agent",
                "writable": True,
                "availability": "writable",
                "recursive": True,
                "supported": True,
                "consumer": "shared-agent-skills",
                "exists": True,
                "count": 2,
                "tokens": 30,
                "avg_tokens": 15,
                "max_tokens": 20,
            },
        )


class ProjectScopeDiscoveryContracts(IsolatedScopeTestCase):
    def test_project_scopes_skip_uncounted_specs_and_keep_metadata(self):
        project = Path(self._tmp.name) / "project"
        (project / ".codex" / "skills").mkdir(parents=True)
        specs = [
            ("Project .claude", ".claude/skills", False, "claude-code"),
            ("Project .codex", ".codex/skills", False, "codex"),
        ]

        class View:
            def counts_project(self, consumer):
                return consumer == "codex"

        found = scopes._project_scopes(project, specs, View(), [], False)
        self.assertEqual(len(found), 1)
        scope = found[0]
        self.assertEqual(scope.id, "project-codex")
        self.assertEqual(scope.label, "Project .codex")
        self.assertEqual(scope.base, project / ".codex" / "skills")
        self.assertEqual(scope.kind, "project")
        self.assertTrue(scope.writable)
        self.assertFalse(scope.recursive)
        self.assertTrue(scope.supported)
        self.assertEqual(scope.consumer, "codex")


if __name__ == "__main__":
    unittest.main()
