"""Contracts for Doctor's real Claude Code and Codex skill-listing evidence.

Claude Code lists personal skills, enabled plugin skills and project skills;
bundled skills live inside the program and are not counted.  Codex 0.176.0 and
later omit descriptions by default unless the user turns them back on with
[features] omit_skill_descriptions = false.  Every fixture here is synthetic.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from skillsmgr import cli_handlers, cli_render, hygiene, hygiene_claude, loader, native_state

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
        self.assertEqual(section["status"], "within_budget")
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
        self.assertEqual(section["status"], "within_budget")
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


class CliProjectRootTests(unittest.TestCase):
    def test_hygiene_uses_current_directory_only_for_claude_code_scopes(self):
        with mock.patch.object(Path, "cwd", return_value=Path("/tmp/fixture-project")):
            self.assertEqual(cli_handlers._doctor_hygiene_project_root(True, "claude-code"),
                             Path("/tmp/fixture-project"))
            self.assertEqual(cli_handlers._doctor_hygiene_project_root(True, "all"),
                             Path("/tmp/fixture-project"))
            self.assertIsNone(cli_handlers._doctor_hygiene_project_root(True, "codex"))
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
