"""Contracts for Doctor's real Claude Code and Codex skill-listing evidence.

Claude Code lists personal skills, enabled plugin skills and project skills;
bundled skills live inside the program and are not counted.  Codex 0.176.0 and
later omit descriptions by default unless the user turns them back on with
[features] omit_skill_descriptions = false.  Every fixture here is synthetic.
"""
from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from sneck import cli_handlers, cli_render, hygiene, hygiene_claude, hygiene_plugins, loader, native_state

DOC = "---\nname: {name}\ndescription: {description}\n{extra}---\nBody.\n"


class _ListingFixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / ".git").mkdir()
        self.skills = self.home / ".claude" / "skills"
        self.skills.mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "CODEX_HOME": ""})
        env.start()
        self.addCleanup(env.stop)
        for name in ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_PLUGIN_CACHE_DIR",
                     native_state.LISTING_BUDGET_ENV):
            os.environ.pop(name, None)
        home = mock.patch.object(Path, "home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)

    # -- fixtures -----------------------------------------------------------
    def write_skill(self, root: Path, name: str, description: str = "Use this when testing.",
                    extra: str = "", disabled: bool = False) -> Path:
        folder = root / name
        folder.mkdir(parents=True)
        document = folder / ("SKILL.md.disabled" if disabled else "SKILL.md")
        document.write_text(DOC.format(name=name, description=description, extra=extra),
                            encoding="utf-8")
        return folder

    def codex_skill(self, root: Path, name: str, description: str = "Use when testing.",
                    extra: str = "") -> Path:
        return self.write_skill(root, name, description, extra=extra)

    def sync_skill(self, name: str, description: str = "Use when synced.",
                   extra: str = "") -> Path:
        folder = self.home / ".claude" / "skills" / "synced" / "fixture-sync" / name
        return self.write_skill(folder.parent, name, description, extra=extra)

    def sync_plugin(self, plugin_name: str, skill_name: str,
                    description: str = "Use when synced plugin.", *,
                    in_use: bool = True, folder_suffix: str = "~fixture",
                    extra: str = "") -> Path:
        root = (self.home / ".claude" / "plugins" / "synced" / "fixture-sync" /
                f"{plugin_name}{folder_suffix}")
        manifest = root / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"name": plugin_name}), encoding="utf-8")
        if in_use:
            (root / ".in_use").mkdir(exist_ok=True)
        self.write_skill(root / "skills", skill_name, description, extra=extra)
        return root

    def personal_records(self):
        if not self.skills.is_dir():
            return []
        rows = loader.scan_dir(self.skills, annotate_paths=True)
        for row in rows:
            row["scope"] = "claude-code"
            row["scope_label"] = "Claude Code"
            row["consumer"] = "claude-code"
            row.setdefault("path", str(self.skills / str(row.get("name", ""))))
            row["physical_path"] = row["path"]
        return rows

    def claude_section(self, *, project_root=None):
        report = hygiene.hygiene_report(
            self.personal_records(), scope="claude-code", home=self.home,
            project_root=project_root,
        )
        return report, report["claude_listing"]

    def write_settings(self, value: dict, path: Path | None = None) -> Path:
        path = path or (self.home / ".claude" / "settings.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def installed_plugin(self, *, plugin_id: str = "tool@market", manifest_name: str = "tool",
                         skill_name: str = "plugin-skill",
                         description: str = "Use when the plugin skill is needed.",
                         dmi: bool = False, enabled: bool = True,
                         install_path: Path | None = None, write_settings: bool = True):
        plugin_dir = install_path or (
            self.home / ".claude" / "plugins" / "cache" / "market" / "tool" / "1.0"
        )
        if install_path is None:
            manifest = plugin_dir / ".claude-plugin" / "plugin.json"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(json.dumps({"name": manifest_name}), encoding="utf-8")
            extra = "disable-model-invocation: true\n" if dmi else ""
            self.write_skill(plugin_dir / "skills", skill_name, description, extra=extra)
        installed = self.home / ".claude" / "plugins" / "installed_plugins.json"
        installed.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 2, "plugins": {plugin_id: [{
            "scope": "user", "installPath": str(plugin_dir), "version": "1.0"}]}}
        installed.write_text(json.dumps(payload), encoding="utf-8")
        if write_settings:
            self.write_settings({"enabledPlugins": {plugin_id: enabled}})
        return plugin_dir

    def codex_report(self, *, config: str | None = None):
        root = self.home / ".agents" / "skills"
        root.mkdir(parents=True, exist_ok=True)
        records = loader.scan_dir(root, annotate_paths=True)
        for record in records:
            record["scope"] = "agents"
            record["path"] = str(root / str(record.get("name", "")))
            record["physical_path"] = record["path"]
        if config is not None:
            path = self.home / ".codex" / "config.toml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(config, encoding="utf-8")
        return hygiene.hygiene_report(records, scope="agents", home=self.home, window="gpt-5")


class ClaudeSourceTests(_ListingFixture):
    def test_installed_plugin_fixture_uses_a_made_up_skill(self):
        self.write_skill(self.skills, "personal-skill", "Use when personal.")
        self.installed_plugin()
        self.write_skill(self.project / ".claude" / "skills", "project-skill",
                         "Use when project.")
        report, section = self.claude_section(project_root=self.project)
        sources = section["sources"]
        self.assertEqual((sources["personal"]["observed"], sources["personal"]["listed"]), (1, 1))
        self.assertEqual((sources["plugins"]["observed"], sources["plugins"]["listed"]), (1, 1))
        self.assertEqual((sources["project"]["observed"], sources["project"]["listed"]), (1, 1))
        self.assertFalse(sources["bundled"]["counted"])
        self.assertIn("real listing is larger", sources["bundled"]["note"])
        entries = {entry["name"]: entry for entry in section["entries"]}
        self.assertEqual(set(entries), {"personal-skill", "tool:plugin-skill", "project-skill"})
        self.assertEqual(entries["personal-skill"]["source"], "personal")
        self.assertEqual(entries["tool:plugin-skill"]["source"], "plugins")
        self.assertEqual(entries["project-skill"]["source"], "project")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_claude_listing_text(section)
        text = out.getvalue()
        self.assertIn("personal 1 listed", text)
        self.assertIn("plugins 1 listed", text)
        self.assertIn("project 1 listed", text)
        self.assertIn("bundled not counted", text)
        self.assertIn("real listing is larger", text)

    def test_disabled_plugin_skills_are_not_counted(self):
        self.installed_plugin(enabled=False)
        _report, section = self.claude_section(project_root=self.project)
        sources = section["sources"]
        self.assertEqual((sources["plugins"]["observed"], sources["plugins"]["listed"]), (0, 0))
        self.assertEqual(sources["plugins"]["disabled_plugins"], 1)
        self.assertEqual(section["listed_skills"], 0)

    def test_missing_or_unreadable_plugin_folder_is_partial_and_degrades(self):
        missing = self.root / "gone" / "plugin"
        self.installed_plugin(install_path=missing, write_settings=False)
        self.write_settings({"enabledPlugins": {"tool@market": True}})
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["state"], "partial")
        self.assertEqual(section["status"], "unknown")
        self.assertEqual(section["confidence"], "partial")
        self.assertTrue(any(item.get("section") == "claude-plugins" for item in report["degraded"]))

        file_path = self.root / "not-a-folder"
        file_path.write_text("not a directory", encoding="utf-8")
        self.installed_plugin(install_path=file_path, write_settings=False)
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["state"], "partial")

    @unittest.skipIf(os.name != "posix" or getattr(os, "geteuid", lambda: 0)() == 0,
                     "POSIX permissions are needed and root ignores them")
    def test_unreadable_plugin_folder_is_reported(self):
        plugin_dir = self.installed_plugin()
        plugin_dir.chmod(0)
        self.addCleanup(plugin_dir.chmod, 0o700)
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["state"], "partial")
        self.assertTrue(any(item.get("section") == "claude-plugins" for item in report["degraded"]))

    def test_malformed_installed_plugins_file_is_partial(self):
        path = self.home / ".claude" / "plugins" / "installed_plugins.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["state"], "partial")
        self.assertEqual(section["status"], "unknown")
        self.assertTrue(any(item.get("section") == "claude-plugins" for item in report["degraded"]))

    def test_disable_model_invocation_and_disabled_plugin_skills_are_excluded(self):
        self.installed_plugin(skill_name="manual", dmi=True)
        plugin_dir = self.home / ".claude" / "plugins" / "cache" / "market" / "tool" / "1.0"
        self.write_skill(plugin_dir / "skills", "off", "Use when off.", disabled=True)
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["observed"], 2)
        self.assertEqual(section["sources"]["plugins"]["listed"], 0)
        self.assertEqual(section["excluded"]["disable_model_invocation"], 1)
        self.assertEqual(section["excluded"]["disabled"], 1)

    def test_duplicate_name_across_personal_and_project_keeps_the_higher_source(self):
        self.write_skill(self.skills, "deploy", "Personal deploy.")
        self.write_skill(self.project / ".claude" / "skills", "deploy", "Project deploy.")
        _report, section = self.claude_section(project_root=self.project)
        names = [entry["name"] for entry in section["entries"]]
        self.assertEqual(names, ["deploy"])
        self.assertEqual(section["entries"][0]["source"], "personal")
        self.assertEqual(section["excluded"]["duplicate_name"], 1)
        self.assertEqual((section["sources"]["personal"]["listed"],
                          section["sources"]["project"]["listed"]), (1, 0))
        self.assertEqual((section["sources"]["project"]["observed"],
                          section["sources"]["project"]["listed"]), (1, 0))
        self.assertEqual(section["listing_chars"], len("deploy: Personal deploy."))

    def test_project_without_claude_skills_counts_zero_project(self):
        self.write_skill(self.skills, "personal-only", "Use when personal.")
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["project"], {
            "state": "observed", "observed": 0, "listed": 0})
        self.assertEqual(section["project_skills"]["instances"], 0)
        self.assertEqual(section["listed_skills"], 1)

    def test_zero_and_one_skill_keep_honest_counts_and_bundled_disclosure(self):
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["listed_skills"], 0)
        self.assertEqual(section["sources"]["personal"], {"observed": 0, "listed": 0})
        self.assertEqual(section["status"], "incomplete")
        self.assertFalse(section["sources"]["bundled"]["counted"])

        self.write_skill(self.skills, "one", "Use when one.")
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["listed_skills"], 1)
        self.assertEqual(section["sources"]["personal"], {"observed": 1, "listed": 1})
        self.assertIn("bundled", " ".join(section["partial_reasons"]).lower())

    def test_observed_listing_near_an_incomplete_budget_is_not_within_budget(self):
        self.write_skill(self.skills, "alpha", "x" * 85)
        with mock.patch.dict(os.environ, {native_state.LISTING_BUDGET_ENV: "100"}):
            _report, section = self.claude_section(project_root=self.project)
        self.assertLessEqual(section["listing_chars"], 100)
        self.assertGreaterEqual(section["listing_chars"], 90)
        self.assertEqual(section["status"], "incomplete")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_claude_listing_text(section)
        self.assertNotIn("Fits the listing budget", out.getvalue())
        self.assertIn("incomplete", out.getvalue().lower())

        with mock.patch.dict(os.environ, {native_state.LISTING_BUDGET_ENV: "10000"}):
            _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["status"], "incomplete")
        with mock.patch.dict(os.environ, {native_state.LISTING_BUDGET_ENV: "50"}):
            _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["status"], "over_budget_estimate")

    def test_existing_skills_dir_plugin_discovery_reports_nested_plugin_skill(self):
        plugin = self.skills / "plug"
        manifest = plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "plug"}), encoding="utf-8")
        self.write_skill(plugin / "skills", "one", "Use when nested.")
        self.assertEqual(len(self.personal_records()), 0)
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(report["skills_dir_plugins"]["total"], 1)
        self.assertEqual((section["sources"]["plugins"]["observed"],
                          section["sources"]["plugins"]["listed"]), (1, 1))
        self.assertEqual([entry["name"] for entry in section["entries"]], ["plug:one"])

    def test_a_root_skill_in_a_skills_dir_plugin_is_not_counted_twice(self):
        plugin = self.skills / "rootplug"
        manifest = plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "rootplug"}), encoding="utf-8")
        (plugin / "SKILL.md").write_text(
            DOC.format(name="rootplug", description="Use when root.", extra=""), encoding="utf-8")
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual([entry["name"] for entry in section["entries"]], ["rootplug"])
        self.assertEqual(section["sources"]["plugins"]["listed"], 0)
        self.assertEqual(len(section["entries"]), 1)
        self.assertEqual(report["skills_dir_plugins"]["total"], 1)

    def test_disabled_skills_dir_plugin_can_be_turned_off_in_settings(self):
        plugin = self.skills / "plug"
        manifest = plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "plug"}), encoding="utf-8")
        self.write_skill(plugin / "skills", "one", "Use when nested.")
        self.write_settings({"enabledPlugins": {"plug@skills-dir": False}})
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["observed"], 0)
        self.assertEqual(section["sources"]["plugins"]["disabled_plugins"], 1)

    def test_paths_with_spaces_and_native_separators_are_unredacted_safe(self):
        plugin_dir = (self.home / ".claude" / "plugins" / "cache" / "market place" /
                      "tool name" / "1.0.0")
        manifest = plugin_dir / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "tool"}), encoding="utf-8")
        self.write_skill(plugin_dir / "skills", "skill-one", "Use when spaced.")
        self.installed_plugin(install_path=plugin_dir)
        project = self.root / "project with spaces"
        (project / ".claude" / "skills" / "project-one").mkdir(parents=True)
        (project / ".claude" / "skills" / "project-one" / "SKILL.md").write_text(
            DOC.format(name="project-one", description="Use when project.", extra=""),
            encoding="utf-8")
        _report, section = self.claude_section(project_root=project)
        self.assertEqual(section["listed_skills"], 2)
        entries = {entry["name"]: entry for entry in section["entries"]}
        self.assertTrue(entries["tool:skill-one"]["path"].startswith("~" + os.sep))
        self.assertEqual(entries["tool:skill-one"]["path"],
                         "~" + os.sep + str(Path(".claude") / "plugins" / "cache" /
                                            "market place" / "tool name" / "1.0.0" /
                                            "skills" / "skill-one"))

    def test_manifest_skill_paths_add_to_the_default_and_cannot_escape(self):
        outside = self.home / "outside-skill"
        self.write_skill(outside, "outside-skill", "Use when outside.")
        plugin_dir = self.home / ".claude" / "plugins" / "cache" / "market" / "tool" / "1.0"
        manifest = plugin_dir / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({
            "name": "tool", "skills": ["./extra", "../outside-skill", str(outside)],
        }), encoding="utf-8")
        self.write_skill(plugin_dir / "skills", "default-skill", "Use when default.")
        self.write_skill(plugin_dir / "extra", "extra-skill", "Use when extra.")
        self.installed_plugin(install_path=plugin_dir)
        _report, section = self.claude_section(project_root=self.project)
        names = sorted(entry["name"] for entry in section["entries"])
        self.assertEqual(names, ["tool:default-skill", "tool:extra-skill"])

    def test_plugin_settings_precedence_uses_project_and_local_over_user(self):
        self.installed_plugin(enabled=False)
        self.write_settings({"enabledPlugins": {"tool@market": True}},
                            self.project / ".claude" / "settings.json")
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["listed"], 1)
        self.write_settings({"enabledPlugins": {"tool@market": False}},
                            self.project / ".claude" / "settings.local.json")
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["listed"], 0)
        self.assertEqual(section["sources"]["plugins"]["disabled_plugins"], 1)

    def test_ten_thousand_records_stay_fast_and_bounded_in_entries(self):
        root = self.root / "many"
        records = []
        for index in range(10_000):
            path = str(root / f"skill-{index:05d}")
            records.append({
                "name": f"skill-{index:05d}", "path": path, "physical_path": path,
                "scope": "claude-code", "scope_label": "Claude Code",
                "consumer": "claude-code", "description": "Use when testing.",
                "frontmatter_extensions": {}, "portable_frontmatter": {},
                "disabled": False,
            })
        started = time.monotonic()
        section, _findings = hygiene_claude.claude_listing_section(
            records, home=self.home, project_root=self.project, window="claude", degraded=[])
        elapsed = time.monotonic() - started
        self.assertEqual(section["listed_skills"], 10_000)
        self.assertEqual(section["entries_total"], 10_000)
        self.assertEqual(len(section["entries"]), 100)
        self.assertLess(elapsed, 20)


class ClaudeSyncedSourceTests(_ListingFixture):
    def sync_skill(self, name: str, description: str = "Use when synced.",
                   extra: str = "") -> Path:
        folder = self.home / ".claude" / "skills" / "synced" / "fixture-sync" / name
        return self.write_skill(folder.parent, name, description, extra=extra)

    def sync_plugin(self, plugin_name: str, skill_name: str,
                    description: str = "Use when synced plugin.", *,
                    in_use: bool = True, folder_suffix: str = "~fixture",
                    extra: str = "") -> Path:
        root = (self.home / ".claude" / "plugins" / "synced" / "fixture-sync" /
                f"{plugin_name}{folder_suffix}")
        manifest = root / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"name": plugin_name}), encoding="utf-8")
        if in_use:
            (root / ".in_use").mkdir(exist_ok=True)
        self.write_skill(root / "skills", skill_name, description, extra=extra)
        return root

    def test_synced_skills_and_active_synced_plugins_are_counted(self):
        self.sync_skill("synced-one")
        self.sync_plugin("engineering", "skill-one")
        self.sync_plugin("stale-plugin", "stale-skill", in_use=False)
        self.write_settings({"enabledPlugins": {}})
        _report, section = self.claude_section(project_root=self.project)
        sources = section["sources"]
        self.assertEqual((sources["synced_skills"]["observed"],
                          sources["synced_skills"]["listed"]), (1, 1))
        self.assertEqual((sources["synced_plugins"]["observed"],
                          sources["synced_plugins"]["listed"]), (1, 1))
        names = {entry["name"] for entry in section["entries"]}
        self.assertIn("anthropic-skills:synced-one", names)
        self.assertIn("engineering:skill-one", names)
        self.assertNotIn("stale-plugin:stale-skill", names)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_claude_listing_text(section)
        self.assertIn("synced skills 1 listed", out.getvalue())
        self.assertIn("synced plugins 1 listed", out.getvalue())

    def test_synced_plugins_without_markers_still_count_for_simple_fixtures(self):
        root = (self.home / ".claude" / "plugins" / "synced" / "fixture-sync" /
                "productivity")
        manifest = root / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "productivity"}), encoding="utf-8")
        self.write_skill(root / "skills", "task-management", "Use when planning.")
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["synced_plugins"]["listed"], 1)

    def test_synced_settings_can_disable_skills_and_plugins(self):
        self.sync_skill("synced-one")
        self.sync_plugin("engineering", "skill-one")
        self.write_settings({"syncClaudeAiSkills": False, "syncClaudeAiPlugins": False})
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["synced_skills"]["listed"], 0)
        self.assertEqual(section["sources"]["synced_plugins"]["listed"], 0)
        self.write_settings({"enabledPlugins": {"engineering@synced": False}})
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["synced_plugins"]["listed"], 0)
        self.assertEqual(section["sources"]["synced_plugins"]["disabled_plugins"], 1)

    def test_synced_plugin_respects_model_visibility_not_user_invocation(self):
        self.sync_plugin("engineering", "model-visible",
                         extra="user-invocable: false\n")
        self.sync_plugin("engineering", "manual-only",
                         extra="disable-model-invocation: true\n")
        self.write_settings({"enabledPlugins": {}})
        _report, section = self.claude_section(project_root=self.project)
        names = {entry["name"] for entry in section["entries"]}
        self.assertIn("engineering:model-visible", names)
        self.assertNotIn("engineering:manual-only", names)
        self.assertEqual(section["excluded"]["disable_model_invocation"], 1)


class CodexSourceRootTests(_ListingFixture):
    def codex_skill(self, root: Path, name: str, description: str = "Use when testing.",
                    extra: str = "") -> Path:
        return self.write_skill(root, name, description, extra=extra)

    def test_codex_roots_are_ordered_and_same_real_file_counts_once(self):
        codex_root = self.home / ".codex" / "skills"
        codex_skill = self.codex_skill(codex_root, "codex-skill")
        agents = self.home / ".agents" / "skills"
        agents_skill = self.codex_skill(agents, "agents-skill")
        link = agents / "linked-skill"
        try:
            os.symlink(codex_skill, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        records = []
        for record in (loader.load_skill(agents_skill), loader.load_skill(codex_skill)):
            record = dict(record)
            record["scope"] = "agents"
            record["path"] = str(agents_skill if record["name"] == "agents-skill" else link)
            record["physical_path"] = record["path"]
            records.append(record)
        report = hygiene.hygiene_report(records, scope="agents", home=self.home, window="gpt-5")
        section = report["codex_listing"]
        by_id = {row["id"]: row for row in section["sources"]}
        self.assertEqual(by_id["codex_home"]["listed"], 1)
        self.assertEqual(by_id["agents"]["listed"], 1)
        self.assertEqual(section["listed_skills"], 2)
        self.assertEqual(by_id["agents"]["duplicates"], 1)

    def test_codex_same_name_in_two_roots_keeps_both(self):
        self.codex_skill(self.home / ".codex" / "skills", "shared-name")
        self.codex_skill(self.home / ".agents" / "skills", "shared-name")
        section = self.codex_report()["codex_listing"]
        self.assertEqual(section["listed_skills"], 2)
        self.assertEqual([entry["name"] for entry in section["entries"]].count("shared-name"), 2)

    def test_codex_system_and_enabled_plugins_are_counted_and_named(self):
        system = self.home / ".codex" / "skills" / ".system"
        self.codex_skill(system, "sys-skill")
        self.codex_skill(system, "manual-sys",
                         extra="")  # explicit-only metadata added below
        meta = system / "manual-sys" / "agents"
        meta.mkdir()
        (meta / "openai.yaml").write_text(
            "policy:\n  allow_implicit_invocation: false\n", encoding="utf-8")
        plugin = self.home / ".codex" / "plugins" / "cache" / "openai-bundled" / "visualize" / "1.0.132"
        manifest = plugin / ".codex-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "visualize", "skills": "./skills/"}),
                            encoding="utf-8")
        self.codex_skill(plugin / "skills", "visualize")
        off = self.home / ".codex" / "plugins" / "cache" / "openai-bundled" / "other" / "1.0"
        manifest = off / ".codex-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "other", "skills": "./skills/"}),
                            encoding="utf-8")
        self.codex_skill(off / "skills", "off-skill")
        config = ('[plugins."visualize@openai-bundled"]\nenabled = true\n'
                  '[plugins."other@openai-bundled"]\nenabled = false\n')
        section = self.codex_report(config=config)["codex_listing"]
        by_id = {row["id"]: row for row in section["sources"]}
        self.assertEqual(by_id["system"]["listed"], 1)
        self.assertEqual(by_id["plugins"]["listed"], 1)
        names = {entry["name"] for entry in section["entries"]}
        self.assertIn("visualize:visualize", names)
        self.assertNotIn("other:off-skill", names)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_codex_listing_text(section)
        text = out.getvalue()
        codex_home = os.path.join("~", ".codex", "skills")
        agents = os.path.join("~", ".agents", "skills")
        system = os.path.join("~", ".codex", "skills", ".system")
        plugins = os.path.join("~", ".codex", "plugins", "cache")
        for label in (codex_home, agents, system, plugins):
            self.assertIn(label, text)
        self.assertIn(f"{system} 1", text)
        self.assertIn(f"{plugins} 1", text)

    def test_codex_nested_plugin_manifest_namespaces_a_skill_folder(self):
        folder = self.home / ".codex" / "skills" / "nested-skill"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            DOC.format(name="nested-skill", description="Use when nested.", extra=""),
            encoding="utf-8")
        manifest = folder / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir()
        manifest.write_text(json.dumps({"name": "nested"}), encoding="utf-8")
        section = self.codex_report()["codex_listing"]
        self.assertIn("nested:nested-skill", {entry["name"] for entry in section["entries"]})

    def test_codex_system_disabled_and_invalid_plugin_config_are_not_counted(self):
        self.codex_skill(self.home / ".codex" / "skills" / ".system", "sys-skill")
        section = self.codex_report(config="[skills.bundled]\nenabled = false\n")["codex_listing"]
        by_id = {row["id"]: row for row in section["sources"]}
        self.assertEqual(by_id["system"]["listed"], 0)
        self.assertEqual(by_id["system"]["state"], "disabled")
        self.assertEqual(section["listed_skills"], 0)
        section = self.codex_report(config='plugins = "invalid"\n')["codex_listing"]
        by_id = {row["id"]: row for row in section["sources"]}
        self.assertEqual(by_id["plugins"]["state"], "unavailable")
        self.assertEqual(section["status"], "unknown")


class ClaudeReviewFollowupTests(_ListingFixture):
    def write_installed(self, plugins: dict, *, settings: dict | None = None):
        path = self.home / ".claude" / "plugins" / "installed_plugins.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 2, "plugins": plugins}), encoding="utf-8")
        if settings is not None:
            self.write_settings(settings)

    def test_nested_project_walks_to_repository_root_but_not_above(self):
        repo = self.root / "repo"
        (repo / ".git").mkdir(parents=True)
        nested = repo / "packages" / "app"
        self.write_skill(repo / ".claude" / "skills", "root-skill")
        self.write_skill(nested / ".claude" / "skills", "nested-skill")
        self.write_skill(self.root / ".claude" / "skills", "outside-skill")
        _report, section = self.claude_section(project_root=nested)
        names = {entry["name"] for entry in section["entries"]}
        self.assertEqual(names, {"root-skill", "nested-skill"})
        self.assertEqual((section["sources"]["project"]["observed"],
                          section["sources"]["project"]["listed"]), (2, 2))

    def test_project_without_git_marks_project_partial_with_reason(self):
        nested = self.root / "nogit" / "app"
        self.write_skill(nested / ".claude" / "skills", "local-skill")
        _report, section = self.claude_section(project_root=nested)
        self.assertEqual(section["sources"]["project"]["state"], "partial")
        self.assertEqual(section["sources"]["project"]["listed"], 1)
        self.assertTrue(any(".git" in reason or "repository root" in reason
                            for reason in section["partial_reasons"]))

    @unittest.skipIf(os.name != "posix" or getattr(os, "geteuid", lambda: 0)() == 0,
                     "POSIX permissions are needed and root ignores them")
    def test_unreadable_project_skills_root_degrades(self):
        repo = self.project
        root = repo / ".claude" / "skills"
        root.mkdir(parents=True)
        root.chmod(0)
        self.addCleanup(root.chmod, 0o700)
        report, _section = self.claude_section(project_root=repo)
        self.assertTrue(any(item.get("section") == "claude-listing"
                            for item in report["degraded"]))
        self.assertTrue(report["summary"]["partial"])

    def test_marketplace_plugin_ignores_skill_overrides(self):
        self.installed_plugin()
        self.write_settings({
            "enabledPlugins": {"tool@market": True},
            "skillOverrides": {"tool:plugin-skill": "off", "plugin-skill": "off"},
        })
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual([entry["name"] for entry in section["entries"]],
                         ["tool:plugin-skill"])
        self.assertEqual(section["excluded"]["skillOverrides_off"], 0)
        self.assertEqual(section["entries"][0]["listing"], "full")

    def test_managed_settings_enable_and_disable_plugins(self):
        self.installed_plugin(write_settings=False)
        managed = self.root / "managed-settings.json"
        with mock.patch.object(hygiene_plugins, "_claude_managed_settings_paths",
                               return_value=[managed]):
            managed.write_text(json.dumps({"enabledPlugins": {"tool@market": True}}),
                               encoding="utf-8")
            _report, section = self.claude_section(project_root=self.project)
            self.assertEqual(section["listed_skills"], 1)
            self.write_settings({"enabledPlugins": {"tool@market": True}})
            managed.write_text(json.dumps({"enabledPlugins": {"tool@market": False}}),
                               encoding="utf-8")
            _report, section = self.claude_section(project_root=self.project)
            self.assertEqual(section["listed_skills"], 0)
            self.assertEqual(section["sources"]["plugins"]["disabled_plugins"], 1)
        self.assertTrue(any("--settings" in reason and "not observed" in reason
                            for reason in section["partial_reasons"]))

    def test_relative_and_root_install_paths_degrade(self):
        plugin = self.installed_plugin(write_settings=False)
        for raw in ("relative/plugin", str(Path(Path.cwd().anchor))):
            with self.subTest(raw=raw):
                self.write_installed({"tool@market": [{
                    "scope": "user", "installPath": raw, "version": "1.0"}]},
                    settings={"enabledPlugins": {"tool@market": True}})
                report, section = self.claude_section(project_root=self.project)
                self.assertEqual(section["sources"]["plugins"]["state"], "partial")
                self.assertEqual(section["listed_skills"], 0)
                self.assertTrue(any(item.get("section") == "claude-plugins"
                                    for item in report["degraded"]))
        self.assertTrue(plugin.is_dir())

    def test_oversized_settings_and_installed_plugins_degrade(self):
        self.installed_plugin(write_settings=False)
        big = '{"x":"' + "a" * (1024 * 1024 + 10) + '"}'
        self.write_settings({"enabledPlugins": {}})
        (self.home / ".claude" / "settings.json").write_text(big, encoding="utf-8")
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["status"], "unknown")
        self.assertTrue(any(item.get("section") == "claude-plugins"
                            for item in report["degraded"]))
        (self.home / ".claude" / "plugins" / "installed_plugins.json").write_text(
            big, encoding="utf-8")
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["state"], "partial")
        self.assertTrue(any(item.get("section") == "claude-plugins"
                            for item in report["degraded"]))

    def test_odd_enabled_plugins_types_degrade(self):
        self.installed_plugin(write_settings=False)
        for entries in ([], {"tool@market": "yes"}):
            with self.subTest(entries=entries):
                self.write_settings({"enabledPlugins": entries})
                report, section = self.claude_section(project_root=self.project)
                self.assertEqual(section["sources"]["plugins"]["state"], "partial")
                self.assertEqual(section["status"], "unknown")
                self.assertTrue(any(item.get("section") == "claude-plugins"
                                    for item in report["degraded"]))

    def test_two_plugins_sharing_a_skill_name_both_list(self):
        root = self.home / ".claude" / "plugins" / "cache"
        plugins = {}
        for name in ("first", "second"):
            folder = root / "market" / name / "1.0"
            manifest = folder / ".claude-plugin" / "plugin.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"name": name}), encoding="utf-8")
            self.write_skill(folder / "skills", "shared", f"Use when {name}.")
            plugins[f"{name}@market"] = [{
                "scope": "user", "installPath": str(folder), "version": "1.0"}]
        self.write_installed(plugins, settings={"enabledPlugins": {
            "first@market": True, "second@market": True}})
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual({entry["name"] for entry in section["entries"]},
                         {"first:shared", "second:shared"})
        self.assertEqual(section["listed_skills"], 2)

    def test_project_equal_home_does_not_double_count(self):
        self.write_skill(self.skills, "personal-skill", "Use when personal.")
        plugin = self.skills / "plug"
        manifest = plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "plug"}), encoding="utf-8")
        self.write_skill(plugin / "skills", "one", "Use when nested.")
        _report, section = self.claude_section(project_root=self.home)
        self.assertEqual(section["listed_skills"], 2)
        self.assertEqual((section["sources"]["project"]["observed"],
                          section["sources"]["project"]["listed"]), (0, 0))
        self.assertEqual((section["sources"]["plugins"]["observed"],
                          section["sources"]["plugins"]["listed"]), (1, 1))

    def test_shadowed_project_skills_dir_plugin_is_skipped(self):
        personal = self.skills / "plug"
        manifest = personal / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "plug"}), encoding="utf-8")
        self.write_skill(personal / "skills", "personal-one", "Use when personal.")
        project_plugin = self.project / ".claude" / "skills" / "copy"
        manifest = project_plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "plug"}), encoding="utf-8")
        self.write_skill(project_plugin / "skills", "project-two", "Use when project.")
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual({entry["name"] for entry in section["entries"]},
                         {"plug:personal-one"})
        self.assertEqual(section["sources"]["plugins"]["listed"], 1)

    def test_control_characters_in_skill_name_are_refused_and_degrade(self):
        plugin = self.installed_plugin()
        skill = plugin / "skills" / "plugin-skill" / "SKILL.md"
        skill.write_text("---\nname: bad\x01name\ndescription: Use when bad.\n---\n",
                         encoding="utf-8")
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["listed_skills"], 0)
        self.assertEqual(section["excluded"]["refused_name"], 1)
        self.assertTrue(any(item.get("section") == "claude-listing"
                            for item in report["degraded"]))

    def test_claude_config_dir_is_used_for_settings_plugins_and_synced_skills(self):
        config_dir = self.root / "custom-claude"
        self.write_settings({"enabledPlugins": {"tool@market": True}},
                            config_dir / "settings.json")
        plugin = config_dir / "plugins" / "cache" / "market" / "tool" / "1.0"
        manifest = plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "tool"}), encoding="utf-8")
        self.write_skill(plugin / "skills", "plugin-skill", "Use when plugin.")
        synced = config_dir / "skills" / "synced" / "fixture-sync" / "synced-one"
        self.write_skill(synced.parent, "synced-one", "Use when synced.")
        (config_dir / "plugins").mkdir(parents=True, exist_ok=True)
        (config_dir / "plugins" / "installed_plugins.json").write_text(
            json.dumps({"version": 2, "plugins": {"tool@market": [{
                "scope": "user", "installPath": str(plugin), "version": "1.0"}]}}),
            encoding="utf-8")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config_dir)}):
            _report, section = self.claude_section(project_root=self.project)
        names = {entry["name"] for entry in section["entries"]}
        self.assertEqual(names, {"tool:plugin-skill", "anthropic-skills:synced-one"})

    def test_symlink_loops_do_not_crash_or_duplicate(self):
        self.sync_skill("synced-one")
        loop = self.home / ".claude" / "skills" / "synced" / "fixture-sync" / "loop"
        try:
            os.symlink(loop.parent, loop, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.sync_plugin("engineering", "skill-one")
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["listed_skills"], 2)
        self.assertEqual(section["sources"]["synced_skills"]["listed"], 1)
        self.assertEqual(section["sources"]["synced_plugins"]["listed"], 1)

    def test_non_boolean_default_enabled_degrades_and_disables(self):
        plugin = self.skills / "plug"
        manifest = plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "plug", "defaultEnabled": "false"}),
                            encoding="utf-8")
        self.write_skill(plugin / "skills", "one", "Use when nested.")
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["plugins"]["state"], "partial")
        self.assertEqual(section["sources"]["plugins"]["listed"], 0)
        self.assertEqual(section["sources"]["plugins"]["disabled_plugins"], 1)
        self.assertTrue(any(item.get("section") == "claude-plugins"
                            for item in report["degraded"]))

    def test_managed_settings_d_files_merge_in_order(self):
        self.installed_plugin(write_settings=False)
        managed = self.root / "managed-settings.json"
        extra = self.root / "managed-extra.json"
        managed.write_text(json.dumps({"enabledPlugins": {"tool@market": False}}),
                           encoding="utf-8")
        extra.write_text(json.dumps({"enabledPlugins": {"tool@market": True}}),
                         encoding="utf-8")
        with mock.patch.object(hygiene_plugins, "_claude_managed_settings_paths",
                               return_value=[managed, extra]):
            _report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["listed_skills"], 1)

    def test_plugin_skill_symlink_loop_does_not_crash(self):
        plugin = self.skills / "loop-plug"
        manifest = plugin / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "loop-plug"}), encoding="utf-8")
        skills = plugin / "skills"
        self.write_skill(skills, "one", "Use when one.")
        try:
            os.symlink(skills / "one", skills / "alias", target_is_directory=True)
            os.symlink(skills, skills / "loop", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        _report, section = self.claude_section(project_root=self.project)
        self.assertEqual({entry["name"] for entry in section["entries"]}, {"loop-plug:one"})
        self.assertEqual(section["sources"]["plugins"]["observed"], 1)
        self.assertEqual(section["sources"]["plugins"]["listed"], 1)

    def test_synced_plugin_non_boolean_default_enabled_degrades(self):
        self.sync_plugin("engineering", "skill-one")
        manifest = (self.home / ".claude" / "plugins" / "synced" / "fixture-sync" /
                    "engineering~fixture" / ".claude-plugin" / "plugin.json")
        manifest.write_text(json.dumps({"name": "engineering", "defaultEnabled": 0}),
                            encoding="utf-8")
        report, section = self.claude_section(project_root=self.project)
        self.assertEqual(section["sources"]["synced_plugins"]["state"], "partial")
        self.assertEqual(section["sources"]["synced_plugins"]["listed"], 0)
        self.assertTrue(any(item.get("section") == "claude-plugins"
                            for item in report["degraded"]))

    def test_reading_new_sources_creates_no_files(self):
        self.installed_plugin()
        self.sync_skill("synced-one")
        self.sync_plugin("engineering", "skill-one")
        managed = self.root / "managed-settings.json"
        with mock.patch.object(hygiene_plugins, "_claude_managed_settings_paths",
                               return_value=[managed]):
            before = self.snapshot()
            self.claude_section(project_root=self.project)
            self.assertEqual(self.snapshot(), before)

    def snapshot(self):
        entries = []
        for path in sorted(self.root.rglob("*")):
            info = path.lstat()
            entries.append((str(path.relative_to(self.root)), info.st_size, info.st_mtime_ns))
        return entries


class CodexReviewFollowupTests(_ListingFixture):
    def test_codex_home_and_config_dirs_are_used(self):
        codex_home = self.root / "custom-codex"
        self.codex_skill(codex_home / "skills", "custom-root")
        self.codex_skill(codex_home / "skills" / ".system", "custom-system")
        plugin = codex_home / "plugins" / "cache" / "market" / "tool" / "1.0"
        manifest = plugin / ".codex-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "tool", "skills": "./skills/"}),
                            encoding="utf-8")
        self.codex_skill(plugin / "skills", "plugin-skill")
        self.codex_skill(self.home / ".agents" / "skills", "agents-skill")
        self.codex_skill(self.home / ".codex" / "skills", "decoy-home")
        (codex_home / "config.toml").write_text(
            '[plugins."tool@market"]\nenabled = true\n', encoding="utf-8")
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(codex_home)}):
            section = self.codex_report()["codex_listing"]
        by_id = {row["id"]: row for row in section["sources"]}
        self.assertEqual(by_id["codex_home"]["listed"], 1)
        self.assertEqual(by_id["system"]["listed"], 1)
        self.assertEqual(by_id["plugins"]["listed"], 1)
        self.assertEqual(by_id["agents"]["listed"], 1)
        names = {entry["name"] for entry in section["entries"]}
        self.assertIn("custom-root", names)
        self.assertNotIn("decoy-home", names)

    def test_codex_description_explanation_names_user_config_limit(self):
        self.write_skill(self.home / ".agents" / "skills", "one")
        info = self.codex_report()["codex_listing"]["description_listing"]
        self.assertIn("user config", info["explanation"])
        self.assertIn("not observed", info["explanation"])

    def test_codex_project_codex_root_is_first_and_agents_walk_to_repo_root(self):
        repo = self.root / "repo"
        (repo / ".git").mkdir(parents=True)
        (repo / ".codex").mkdir()
        (repo / ".codex" / "config.toml").write_text("# project\n", encoding="utf-8")
        self.codex_skill(repo / ".codex" / "skills", "project-codex")
        self.codex_skill(repo / ".agents" / "skills", "project-agents")
        nested = repo / "packages" / "app"
        self.codex_skill(nested / ".agents" / "skills", "nested-agents")
        section = hygiene.hygiene_report(
            [], scope="codex", home=self.home, project_root=repo)["codex_listing"]
        active = [row["id"] for row in section["sources"] if row["listed"]]
        self.assertEqual(active[:1], ["project_codex"])
        self.assertEqual(active[-1], "project_agents")
        nested_report = hygiene.hygiene_report(
            [], scope="codex", home=self.home, project_root=nested)["codex_listing"]
        nested_ids = [row["id"] for row in nested_report["sources"]
                      if row["id"].startswith("project_agents")]
        self.assertEqual([row["listed"] for row in nested_report["sources"]
                          if row["id"].startswith("project_agents")], [1, 1])
        self.assertEqual(len(nested_ids), 2)

    @unittest.skipUnless(shutil.which("codex"), "codex CLI is required for live prompt check")
    def test_codex_roots_match_live_debug_prompt_input_in_fake_home_and_project(self):
        repo = self.root / "live-repo"
        (repo / ".git").mkdir(parents=True)
        (repo / ".codex").mkdir()
        (repo / ".codex" / "config.toml").write_text(
            "[features]\nomit_skill_descriptions = false\n", encoding="utf-8")
        self.codex_skill(self.home / ".codex" / "skills", "live-codex-home")
        self.codex_skill(self.home / ".agents" / "skills", "live-home-agents")
        self.codex_skill(repo / ".codex" / "skills", "live-project-codex")
        self.codex_skill(repo / ".agents" / "skills", "live-project-agents")
        nested = repo / "packages" / "app"
        self.codex_skill(nested / ".agents" / "skills", "live-nested-agents")
        env = {**os.environ, "HOME": str(self.home),
               "CODEX_HOME": str(self.home / ".codex")}
        for cwd, project_root in ((repo, repo), (nested, nested)):
            with self.subTest(cwd=cwd.name):
                result = subprocess.run(
                    ["codex", "debug", "prompt-input"], cwd=cwd, env=env,
                    capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                prompt = ""
                for item in json.loads(result.stdout):
                    if item.get("type") != "message":
                        continue
                    for block in item.get("content", []):
                        if "<skills_instructions>" in block.get("text", ""):
                            prompt = block["text"]
                self.assertTrue(prompt)
                roots = {}
                for line in prompt.splitlines():
                    match = re.match(r"- `(r\d+)` = `(.*)`$", line)
                    if match:
                        roots[match.group(1)] = Path(match.group(2))
                prompt_names = []
                for line in prompt.splitlines():
                    match = re.match(r"^- (.+?): \(file: r\d+/", line)
                    if match:
                        prompt_names.append(match.group(1))
                section = hygiene.hygiene_report(
                    [], scope="codex", home=self.home,
                    project_root=project_root)["codex_listing"]
                live_roots = [str(roots[key])
                              for key in sorted(roots, key=lambda k: int(k[1:]))]
                doctor_roots = [
                    str(self.home) + row["path"][1:] if row["path"].startswith("~")
                    else row["path"]
                    for row in section["sources"] if row["listed"]
                ]
                self.assertEqual(len(live_roots), len(doctor_roots))
                for live, doctor in zip(live_roots, doctor_roots):
                    self.assertEqual(os.path.realpath(live), os.path.realpath(doctor))
                self.assertEqual(sorted(prompt_names),
                                 sorted(entry["name"] for entry in section["entries"]))


class HygieneTextOutputTests(unittest.TestCase):
    def test_validation_findings_are_grouped_by_severity_and_explanation_in_text_only(self):
        explanation = "The existing validator reported one or more error-level issues for this physical instance."
        other = "Another validator explanation."
        findings = [
            {"severity": "error", "category": "validation", "title": "alpha has validation errors",
             "explanation": explanation, "instances": [], "recommendation": "Open Validate."},
            {"severity": "error", "category": "validation", "title": "beta has validation errors",
             "explanation": explanation, "instances": [], "recommendation": "Open Validate."},
            {"severity": "warning", "category": "validation", "title": "delta has validation warnings",
             "explanation": other, "instances": [], "recommendation": "Open Validate."},
            {"severity": "warning", "category": "unaddressable", "title": "gamma cannot be addressed",
             "explanation": "different explanation", "instances": [], "recommendation": "Rename it."},
        ]
        summary = {"observed_records": 4, "physical_instances": 4, "logical_names": 4,
                   "errors": 2, "warnings": 2, "informational": 0, "unavailable": 0,
                   "finding_count": 4, "findings_returned": 4, "findings_truncated": False}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_hygiene_text({"scope": "agent", "summary": summary,
                                            "findings": findings})
        text = out.getvalue()
        self.assertEqual(text.count(explanation), 1)
        self.assertEqual(text.count(other), 1)
        self.assertIn(f"2 validation findings; {explanation}", text)
        self.assertIn(f"1 validation finding; {other}", text)
        self.assertIn("[error] validation:", text)
        self.assertIn("[warning] validation:", text)
        self.assertIn("gamma cannot be addressed", text)


class CliProjectRootTests(unittest.TestCase):
    def test_hygiene_uses_current_directory_for_claude_and_codex_scopes(self):
        with mock.patch.object(Path, "cwd", return_value=Path("/tmp/fixture-project")):
            for scope in ("claude-code", "all", "codex", "agents"):
                with self.subTest(scope=scope):
                    self.assertEqual(
                        cli_handlers._doctor_hygiene_project_root(True, scope),
                        Path("/tmp/fixture-project"))
            self.assertIsNone(cli_handlers._doctor_hygiene_project_root(True, "cursor"))
            self.assertIsNone(cli_handlers._doctor_hygiene_project_root(False, "claude-code"))


class CodexDescriptionModeTests(_ListingFixture):
    def report_with_skill(self, config=None, description="Use when detailed description."):
        self.write_skill(self.home / ".agents" / "skills", "one", description)
        return self.codex_report(config=config)

    def test_missing_config_reports_names_only_default_and_version_dependent(self):
        folder = self.home / ".agents" / "skills" / "one"
        report = self.report_with_skill()
        section = report["codex_listing"]
        info = section["description_listing"]
        self.assertEqual(info["mode"], "names-only")
        self.assertTrue(info["version_dependent"])
        self.assertEqual(info["default_from_version"], "0.176.0")
        self.assertIsNone(info["config_value"])
        self.assertFalse(info["configured"])
        self.assertFalse(section["descriptions_listed"])
        line = f"- one: (file: {folder / 'SKILL.md'})\n"
        self.assertEqual(section["listing_tokens_estimate"],
                         -(-len(line.encode("utf-8")) // 4))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_codex_listing_text(section)
        text = out.getvalue()
        self.assertIn("names only", text)
        self.assertIn("version dependent", text)
        self.assertIn("omit_skill_descriptions = false", text)

    def test_config_false_turns_descriptions_back_on(self):
        folder = self.home / ".agents" / "skills" / "one"
        report = self.report_with_skill("[features]\nomit_skill_descriptions = false\n")
        section = report["codex_listing"]
        info = section["description_listing"]
        self.assertEqual(info["mode"], "descriptions")
        self.assertTrue(info["configured"])
        self.assertIs(info["config_value"], False)
        self.assertTrue(section["descriptions_listed"])
        line = f"- one: Use when detailed description. (file: {folder / 'SKILL.md'})\n"
        self.assertEqual(section["listing_tokens_estimate"],
                         -(-len(line.encode("utf-8")) // 4))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_codex_listing_text(section)
        self.assertIn("descriptions included", out.getvalue())
        self.assertIn("omit_skill_descriptions = false", out.getvalue())

    def test_config_true_forces_names_only(self):
        report = self.report_with_skill("[features]\nomit_skill_descriptions = true\n")
        info = report["codex_listing"]["description_listing"]
        self.assertEqual(info["mode"], "names-only")
        self.assertTrue(info["configured"])
        self.assertIs(info["config_value"], True)

    def test_invalid_feature_value_leaves_the_description_mode_unknown(self):
        report = self.report_with_skill('[features]\nomit_skill_descriptions = "no"\n')
        section = report["codex_listing"]
        self.assertEqual(section["description_listing"]["mode"], "unknown")
        self.assertEqual(section["description_listing"]["config_status"], "invalid")
        self.assertEqual(section["status"], "unknown")
        self.assertIsNone(section["tokens_to_free"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_codex_listing_text(section)
        self.assertIn("unknown", out.getvalue().lower())


if __name__ == "__main__":
    unittest.main()
