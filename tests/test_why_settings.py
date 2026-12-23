"""Settings checks, tracked-project HTTP access and missing-description winners.

Every fixture lives in an isolated temporary HOME and data folder.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
from platform_needs import needs_project_writes
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from sneck import effective, project_sets, tracking
from sneck.store import Store
from sneck.webapp import WebAppServer

GEMINI_SYSTEM_FILES = ("GEMINI_CLI_SYSTEM_DEFAULTS_PATH", "GEMINI_CLI_SYSTEM_SETTINGS_PATH")
ENV_KEYS = (
    "HOME",
    "USERPROFILE",
    "SNECK_DATA",
    "XDG_DATA_HOME",
    "XDG_CONFIG_HOME",
    "CLAUDE_CONFIG_DIR",
    "CODEX_HOME",
    "GEMINI_CLI_HOME",
    "OPENCODE_CONFIG",
    "OPENCODE_CONFIG_DIR",
    "OPENCODE_CONFIG_CONTENT",
    "GEMINI_CLI_SYSTEM_DEFAULTS_PATH",
    "GEMINI_CLI_SYSTEM_SETTINGS_PATH",
    "SLASH_COMMAND_TOOL_CHAR_BUDGET",
)
ALL_AGENTS = ["claude-code", "codex", "opencode", "gemini", "commandcode"]
ROOT_REL = {
    "claude-code": ".claude/skills",
    "opencode": ".opencode/skills",
    "gemini": ".gemini/skills",
    "commandcode": ".commandcode/skills",
    "codex": ".agents/skills",
}


def skill_text(name: str, *, description: str | None = "Does deploy. Use when testing.",
               header_name: str | None = None) -> str:
    lines = ["---"]
    if header_name != "":
        lines.append(f"name: {header_name if header_name is not None else name}")
    if description is not None:
        lines.append(f"description: {description}")
    lines.append("---")
    return "\n".join(lines) + "\nBody.\n"


class SettingsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.data = self.root / "data"
        self.data.mkdir(mode=0o700)
        self.project = self.home / "work/app"
        self.project.mkdir(parents=True)
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(self.home)
        # Off Linux Sneck reads the shared Gemini CLI files only when these name them.
        for name in GEMINI_SYSTEM_FILES:
            os.environ[name] = str(self.root / name)
        os.environ["SNECK_DATA"] = str(self.data)
        self.addCleanup(self._restore_env)
        self.projects = [self.project]
        self.write_tracking()

    def _restore_env(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def write_tracking(self, folders=None):
        folders = list(folders) if folders is not None else [tracking.display_path(p) for p in self.projects]
        showing = folders[0] if folders else None
        document = {
            "version": 1, "revision": 0,
            "agents": {"chosen": True, "tracked": ALL_AGENTS + ["cursor"], "seen": [],
                       "count_projects": {}},
            "custom_agents": [],
            "projects": {"folders": folders, "showing": showing},
            "tool_groups": {"add-skills": True, "check-setup": True, "ai-assist": True},
        }
        tracking.settings_path(self.data).write_text(json.dumps(document, indent=2) + "\n")

    def new_project(self, name: str) -> Path:
        project = self.home / "work" / name
        project.mkdir(parents=True)
        self.projects.append(project)
        self.write_tracking()
        return project

    def add_skill(self, base, name="deploy", folder=None, text=None) -> Path:
        target = Path(base) / (folder or name)
        target.mkdir(parents=True, exist_ok=True)
        (target / "SKILL.md").write_text(text or skill_text(name), encoding="utf-8")
        return target

    def write_json(self, path: Path, value) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def checks(self, report: dict) -> dict[str, dict]:
        return {item["id"]: item for item in report["checks"]}

    def explain(self, agent: str, skill: str = "deploy", project=True) -> dict:
        target = str(self.project) if project is True else project
        return effective.explain(agent, target, skill=skill, include_listing=False)

    def apply_set(self, project: Path, keep, agents) -> dict:
        display = tracking.display_path(project)
        preview = project_sets.preview_project_skills(self.data, {
            "project": display, "keep": list(keep), "agents": list(agents)})
        applied = project_sets.apply_project_skills(self.data, {
            "project": display, "keep": list(keep), "agents": list(agents),
            "plan_id": preview["plan_id"]})
        self.assertEqual(applied["status"], "applied", applied)
        return applied

    def undo_set(self, project: Path, change_id: str) -> dict:
        display = tracking.display_path(project)
        undone = project_sets.undo_project_skills(self.data, {
            "project": display, "change_id": change_id})
        self.assertEqual(undone["status"], "undone", undone)
        return undone


class SettingsCheckTests(SettingsCase):
    @needs_project_writes
    def test_user_off_plus_project_on_and_user_off_only(self):
        cases = {
            "claude-code": (
                {"skillOverrides": {"deploy": "off"}}, ".claude/settings.json",
                "skillOverrides"),
            "opencode": (
                {"permission": {"skill": {"deploy": "deny"}}},
                ".config/opencode/opencode.json", "permission.skill"),
        }
        for agent, (user_value, user_rel, key) in cases.items():
            with self.subTest(agent=agent):
                for name in ("deploy", "other"):
                    self.add_skill(self.project / ROOT_REL[agent], name)
                self.write_json(self.home / user_rel, user_value)
                check = self.checks(self.explain(agent))["settings"]
                self.assertEqual(check["state"], "fail")
                self.assertEqual(check["word"], "Turned off in settings")
                self.assertIn("your user settings", check["text"].lower())
                self.assertIn("~/" + user_rel, check["text"])
                self.assertIn(key, check["fix"])
                display = tracking.display_path(self.project)
                preview = project_sets.preview_project_skills(self.data, {
                    "project": display, "keep": ["deploy"], "agents": [agent]})
                self.assertIn("deploy", preview["agents"][0]["turn_on"])
                applied = self.apply_set(self.project, ["deploy"], [agent])
                check = self.checks(self.explain(agent))["settings"]
                self.assertEqual(check["state"], "ok", check)
                self.assertIn("No block seen", check["word"])
                self.undo_set(self.project, applied["change_id"])
                check = self.checks(self.explain(agent))["settings"]
                self.assertEqual(check["state"], "fail")
                self.assertIn("your user settings", check["text"].lower())
                for name in ("deploy", "other"):
                    folder = self.project / ROOT_REL[agent] / name
                    if folder.exists():
                        shutil.rmtree(folder)

    @needs_project_writes
    def test_gemini_user_off_only_is_not_turned_on_by_project_writer(self):
        self.add_skill(self.project / ".gemini/skills", "deploy")
        self.write_json(self.home / ".gemini/settings.json",
                        {"skills": {"disabled": ["deploy"]}})
        display = tracking.display_path(self.project)
        preview = project_sets.preview_project_skills(self.data, {
            "project": display, "keep": ["deploy"], "agents": ["gemini"]})
        agent = preview["agents"][0]
        self.assertEqual(agent["status"], "no-change")
        self.assertEqual(agent["still_off"], ["deploy"])
        self.assertFalse((self.project / ".gemini/settings.json").exists())
        check = self.checks(self.explain("gemini"))["settings"]
        self.assertEqual(check["state"], "fail")
        self.assertIn("your user settings", check["text"].lower())
        self.assertIn("~/.gemini/settings.json", check["text"])
        self.assertIn("skills.disabled", check["fix"])
        self.assertIn("~/.gemini/settings.json", check["fix"])
        self.assertNotIn("Project skills", check["fix"])

    def test_gemini_project_only_names_trust_limit(self):
        self.add_skill(self.project / ".gemini/skills", "deploy")
        self.write_json(self.project / ".gemini/settings.json",
                        {"skills": {"disabled": ["deploy"]}})
        check = self.checks(self.explain("gemini"))["settings"]
        self.assertEqual(check["state"], "fail")
        self.assertIn("this project", check["text"].lower())
        self.assertIn(".gemini/settings.json", check["text"])
        self.assertIn("Gemini CLI ignores project settings in a folder it does not trust",
                      check["text"])

    def test_no_project_checks_only_user_settings(self):
        for agent, rel, value in (
            ("claude-code", ".claude/settings.json", {"skillOverrides": {"deploy": "off"}}),
            ("opencode", ".config/opencode/opencode.json",
             {"permission": {"skill": {"deploy": "deny"}}}),
            ("gemini", ".gemini/settings.json", {"skills": {"disabled": ["deploy"]}}),
            ("commandcode", ".commandcode/settings.json", {"disabledSkills": ["deploy"]}),
        ):
            with self.subTest(agent=agent):
                self.write_json(self.home / rel, value)
                report = effective.explain(agent, None, skill="deploy", include_listing=False)
                check = self.checks(report)["settings"]
                self.assertEqual(check["state"], "fail")
                self.assertIn("Only your user settings were checked.", check["text"])
                self.assertNotIn("Project skills", check["fix"])
                self.assertNotIn("folder it does not trust", check["text"])
                (self.home / rel).unlink()
                report = effective.explain(agent, None, skill="deploy", include_listing=False)
                check = self.checks(report)["settings"]
                self.assertEqual(check["state"], "ok")
                self.assertIn("Only your user settings were checked.", check["text"])

    def test_folder_name_differs_from_header_name(self):
        text = skill_text("deploy", header_name="release")
        self.add_skill(self.project / ".claude/skills", "deploy", text=text)
        self.write_json(self.home / ".claude/settings.json",
                        {"skillOverrides": {"deploy": "off"}})
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.assertIn(
            "The folder is “deploy” but the file says “release”. "
                      "Agents don’t agree on which name their settings use.", check["text"])
        self.write_json(self.home / ".claude/settings.json",
                        {"skillOverrides": {"release": "off"}})
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.write_json(self.home / ".claude/settings.json",
                        {"skillOverrides": {"deploy": "off", "release": "off"}})
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "fail")
        self.write_json(self.home / ".claude/settings.json", {"skillOverrides": {}})
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "ok")

    def test_unreadable_settings_file_is_unknown(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        path = self.home / ".claude/settings.json"
        path.parent.mkdir(parents=True)
        path.write_text("{broken", encoding="utf-8")
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.assertEqual(check["word"], "Unknown")
        self.assertIn("~/.claude/settings.json", check["text"])
        self.assertIn("can’t read", check["text"])

    def test_environment_variable_moves_user_settings(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        alt = self.home / "alt-claude"
        self.write_json(alt / "settings.json", {"skillOverrides": {"deploy": "off"}})
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(alt)}):
            check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.assertIn("CLAUDE_CONFIG_DIR", check["text"])
        self.add_skill(self.project / ".opencode/skills", "deploy")
        xdg = self.home / "alt-xdg"
        self.write_json(xdg / "opencode/opencode.json",
                        {"permission": {"skill": {"deploy": "deny"}}})
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(xdg)}):
            check = self.checks(self.explain("opencode"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.assertIn("XDG_CONFIG_HOME", check["text"])
        self.add_skill(self.project / ".gemini/skills", "deploy")
        for agent, variable, value in (
            ("gemini", "GEMINI_CLI_HOME", str(self.home / "alt-gemini")),
            ("opencode", "OPENCODE_CONFIG", str(self.home / "extra.json")),
            ("opencode", "OPENCODE_CONFIG_DIR", str(self.home / "extra")),
            ("opencode", "OPENCODE_CONFIG_CONTENT", "{}"),
        ):
            with self.subTest(variable=variable), mock.patch.dict(os.environ, {variable: value}):
                check = self.checks(self.explain(agent))["settings"]
                self.assertEqual(check["state"], "unknown")
                self.assertIn(variable, check["text"])
        with mock.patch.dict(os.environ, {"GEMINI_CLI_HOME": str(self.home)}):
            self.assertEqual(self.checks(self.explain("gemini"))["settings"]["state"], "ok")

    def test_claude_user_invocable_only_warns_and_name_only_is_ok(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        path = self.home / ".claude/settings.json"
        self.write_json(path, {"skillOverrides": {"deploy": "user-invocable-only"}})
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "Only when you call it")
        self.assertIn("stop Claude from picking this skill by itself", check["text"])
        self.assertIn("your user settings", check["text"].lower())
        self.assertIn("~/.claude/settings.json", check["text"])
        self.write_json(path, {"skillOverrides": {"deploy": "name-only"}})
        check = self.checks(self.explain("claude-code", skill="deploy"))["settings"]
        self.assertEqual(check["state"], "ok")
        self.assertEqual(check["word"], "No block seen")

    def test_claude_later_project_layer_wins(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        user = len(os.listdir(self.home)) + 1
        self.assertTrue(user)
        self.write_json(self.home / ".claude/settings.json",
                        {"skillOverrides": {"deploy": "off"}})
        self.write_json(self.project / ".claude/settings.json",
                        {"skillOverrides": {"deploy": "on"}})
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "ok")
        self.write_json(self.project / ".claude/settings.local.json",
                        {"skillOverrides": {"deploy": "off"}})
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "fail")
        self.assertIn("this project", check["text"].lower())
        self.assertIn(".claude/settings.local.json", check["text"])

    def test_opencode_layer_mix_rules(self):
        self.add_skill(self.project / ".opencode/skills", "deploy")
        user = self.home / ".config/opencode/opencode.json"
        project = self.project / "opencode.json"
        self.write_json(user, {"permission": {"skill": {"deploy": "deny"}}})
        self.write_json(project, {"permission": {"skill": {"deploy": "allow"}}})
        check = self.checks(self.explain("opencode"))["settings"]
        self.assertEqual(check["state"], "ok")
        self.write_json(project, {"permission": {"skill": {"deploy": "ask"}}})
        check = self.checks(self.explain("opencode"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.write_json(project, {"permission": {"skill": {"deploy": "deny"}}})
        check = self.checks(self.explain("opencode"))["settings"]
        self.assertEqual(check["state"], "fail")
        self.assertIn("this project", check["text"].lower())
        self.assertIn("OpenCode agent rules can override", check["text"])
        self.write_json(user, {"permission": {"skill": {"deploy": "allow"}}})
        check = self.checks(self.explain("opencode"))["settings"]
        self.assertEqual(check["state"], "fail")

    def test_gemini_switch_layers_disagree_is_unknown(self):
        self.add_skill(self.project / ".gemini/skills", "deploy")
        self.write_json(self.home / ".gemini/settings.json",
                        {"skills": {"enabled": False}})
        check = self.checks(self.explain("gemini"))["settings"]
        self.assertEqual(check["state"], "fail")
        self.assertIn("skills.enabled", check["fix"])
        self.write_json(self.project / ".gemini/settings.json",
                        {"skills": {"enabled": True}})
        check = self.checks(self.explain("gemini"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.assertIn("disagree", check["text"])

    def test_commandcode_listed_in_any_layer_fails(self):
        self.add_skill(self.project / ".commandcode/skills", "deploy")
        self.write_json(self.home / ".commandcode/settings.json",
                        {"disabledSkills": ["deploy"]})
        check = self.checks(self.explain("commandcode"))["settings"]
        self.assertEqual(check["state"], "fail")
        self.assertEqual(check["word"], "Turned off in settings")
        self.assertIn("your user settings", check["text"].lower())
        self.assertIn("disabledSkills", check["fix"])
        self.write_json(self.home / ".commandcode/settings.json", {"disabledSkills": []})
        check = self.checks(self.explain("commandcode"))["settings"]
        self.assertEqual(check["state"], "ok")

    def test_codex_name_path_and_malformed_rules(self):
        project_copy = self.add_skill(self.project / ".agents/skills", "deploy")
        config = self.home / ".codex/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text('[[skills.config]]\nname = "deploy"\nenabled = false\n')
        check = self.checks(self.explain("codex"))["settings"]
        self.assertEqual(check["state"], "fail")
        self.assertIn("~/.codex/config.toml", check["text"])
        self.assertIn("skills.config", check["fix"])
        document = str((project_copy / "SKILL.md").resolve())
        config.write_text(
            f'[[skills.config]]\npath = {json.dumps(document)}\nenabled = false\n')
        check = self.checks(self.explain("codex"))["settings"]
        self.assertEqual(check["state"], "fail")
        config.write_text(
            '[[skills.config]]\nname = "deploy"\nenabled = "no"\n')
        check = self.checks(self.explain("codex"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.assertIn("rule", check["text"])
        config.write_text('[[skills.config]]\nname = "other"\nenabled = false\n')
        check = self.checks(self.explain("codex"))["settings"]
        self.assertEqual(check["state"], "ok")

    def test_gemini_disabled_name_ignores_case(self):
        self.add_skill(self.project / ".gemini/skills", "deploy")
        self.write_json(self.project / ".gemini/settings.json",
                        {"skills": {"disabled": ["DEPLOY"]}})
        self.assertEqual(self.checks(self.explain("gemini"))["settings"]["state"], "fail")

    def test_codex_path_rule_past_the_twentieth_copy_is_seen(self):
        root = self.project / ".agents/skills"
        for number in range(21):
            self.add_skill(root / f"group{number:02d}", "deploy")
        config = self.home / ".codex/config.toml"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text("[[skills.config]]\npath = " + json.dumps(
            str(root / "group20/deploy/SKILL.md")) + "\nenabled = false\n", encoding="utf-8")
        check = self.checks(self.explain("codex"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.assertIn("different answers", check["text"])
        self.assertIn("18 more places", check["text"])

    def test_codex_two_copies_path_rule_differs_is_unknown(self):
        project_copy = self.add_skill(self.project / ".agents/skills", "deploy")
        home_copy = self.add_skill(self.home / ".agents/skills", "deploy")
        self.assertTrue(home_copy.exists())
        config = self.home / ".codex/config.toml"
        config.parent.mkdir(parents=True)
        document = str((project_copy / "SKILL.md").resolve())
        config.write_text(
            f'[[skills.config]]\npath = {json.dumps(document)}\nenabled = false\n')
        check = self.checks(self.explain("codex"))["settings"]
        self.assertEqual(check["state"], "unknown")
        self.assertIn("~/.agents/skills/deploy", check["text"])
        self.assertIn(".agents/skills/deploy", check["text"])

    def test_two_claude_copies_same_setting_still_reports_off(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        self.add_skill(self.home / ".claude/skills", "deploy")
        self.write_json(self.home / ".claude/settings.json",
                        {"skillOverrides": {"deploy": "off"}})
        check = self.checks(self.explain("claude-code"))["settings"]
        self.assertEqual(check["state"], "fail")

    def test_winner_wording_never_says_uses(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        winner = self.checks(self.explain("claude-code"))["winner"]
        self.assertEqual(winner["state"], "ok")
        self.assertIn("comes first for Claude Code", winner["text"])
        self.assertNotIn("uses the copy", winner["text"])
        self.assertNotIn("settings", winner["text"].lower())


class MissingDescriptionTests(SettingsCase):
    def test_one_copy_per_agent(self):
        cases = (
            ("claude-code", ".claude/skills", "info",
             "Claude Code may still load it"),
            ("opencode", ".opencode/skills", "info",
             "OpenCode may still load it"),
            ("gemini", ".gemini/skills", "fail",
             "Gemini CLI skips a skill without a description"),
        )
        for agent, rel, state, phrase in cases:
            with self.subTest(agent=agent):
                project = self.new_project("one-" + agent)
                self.add_skill(project / rel, "deploy",
                               text=skill_text("deploy", description=None))
                report = effective.explain(agent, str(project), skill="deploy",
                                           include_listing=False)
                winner = self.checks(report)["winner"]
                self.assertEqual(winner["state"], state)
                self.assertIn(phrase, winner["text"])
                self.assertNotIn("header can’t be read", winner["text"])
                if state == "fail":
                    self.assertEqual(winner["word"], "No loadable copy")

    def test_gemini_missing_name_is_a_fail_in_header_and_winner(self):
        self.add_skill(self.project / ".gemini/skills", "deploy",
                       text=skill_text("deploy", header_name=""))
        checks = self.checks(self.explain("gemini"))
        self.assertEqual(checks["winner"]["state"], "fail")
        self.assertIn("Gemini CLI skips a skill without a name", checks["winner"]["text"])
        self.assertEqual(checks["header"]["state"], "fail")
        self.assertIn("Gemini CLI skips a skill without a name", checks["header"]["text"])
        self.assertIn("skillLoader.ts", checks["header"]["evidence"]["source_url"])

    def test_two_missing_description_copies_are_unknown(self):
        self.add_skill(self.home / ".claude/skills", "deploy",
                       text=skill_text("deploy", description=None))
        self.add_skill(self.project / ".claude/skills", "deploy",
                       text=skill_text("deploy", description=None))
        winner = self.checks(self.explain("claude-code"))["winner"]
        self.assertEqual(winner["state"], "unknown")
        self.assertIn("Claude Code may still load it", winner["text"])
        self.assertIn("can’t tell which copy comes first", winner["text"])

    def test_incomplete_copy_above_or_below_a_complete_one(self):
        # Claude Code documents personal before project; the others project before user.
        cases = (
            ("claude-code", ".claude/skills", ".claude/skills", "user", "unknown"),
            ("opencode", ".opencode/skills", ".config/opencode/skills", "project", "unknown"),
            ("gemini", ".gemini/skills", ".gemini/skills", "project", "ok"),
        )
        for agent, project_rel, user_rel, higher, above in cases:
            for incomplete in ("user", "project"):
                with self.subTest(agent=agent, incomplete=incomplete):
                    project = self.new_project(f"rank-{agent}-{incomplete}")
                    roots = {"project": project / project_rel, "user": self.home / user_rel}
                    for level, root in roots.items():
                        text = skill_text("deploy", description=None) if level == incomplete else None
                        self.add_skill(root, "deploy", **({"text": text} if text else {}))
                    report = effective.explain(agent, str(project), skill="deploy",
                                               include_listing=False)
                    winner = self.checks(report)["winner"]
                    expected = above if incomplete == higher else "ok"
                    self.assertEqual(winner["state"], expected, winner)
                    if expected == "ok":
                        self.assertIn("comes first for", winner["text"])
                    else:
                        self.assertIn("incomplete header", winner["text"])
                    self.assertNotIn("header can’t be read", winner["text"])
                    shutil.rmtree(roots["user"])


class HttpSettingsCase(SettingsCase):
    def setUp(self):
        super().setUp()
        self.store = Store(self.data)
        self.store.init_db()
        self.server = WebAppServer(self.store, host="127.0.0.1", port=0)
        self.port = self.server.httpd.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.httpd.server_close)
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def request(self, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request("GET", path, headers={"Host": f"127.0.0.1:{self.port}"})
            response = connection.getresponse()
            text = response.read().decode("utf-8")
            return response.status, json.loads(text), text
        finally:
            connection.close()

    def explain_http(self, agent, project=None, skill="deploy"):
        shown = tracking.display_path(project or self.project)
        path = (f"/api/doctor?explain={agent}&project={quote(shown)}"
                f"&skill={skill}&listing=0")
        status, payload, text = self.request(path)
        self.assertEqual(status, 200, (status, payload))
        return payload["explain"], text


class HttpWriterAndAccessTests(HttpSettingsCase):
    @needs_project_writes
    def test_real_project_set_writers_agree_cli_and_http_and_undo(self):
        for agent in ("claude-code", "opencode", "gemini"):
            with self.subTest(agent=agent):
                project = self.new_project("writer-" + agent)
                for name in ("deploy", "other"):
                    self.add_skill(project / ROOT_REL[agent], name)
                applied = self.apply_set(project, ["deploy"], [agent])
                report = effective.explain(agent, str(project), skill="other",
                                           include_listing=False)
                check = self.checks(report)["settings"]
                self.assertEqual(check["state"], "fail")
                self.assertEqual(check["word"], "Turned off in settings")
                self.assertIn("this project", check["text"].lower())
                self.assertIn("Open Project skills to keep it, or change", check["fix"])
                if agent == "gemini":
                    self.assertIn("in a folder it does not trust", check["text"])
                http_report, _text = self.explain_http(agent, project, "other")
                self.assertEqual(http_report["checks"], report["checks"])
                state = project_sets.get_project_skills(self.data, tracking.display_path(project))
                row = next(item for item in state["skills"] if item["name"] == "other")
                self.assertNotIn(agent, row["on"])
                self.undo_set(project, applied["change_id"])
                report = effective.explain(agent, str(project), skill="other",
                                           include_listing=False)
                check = self.checks(report)["settings"]
                self.assertEqual(check["state"], "ok")
                http_report, _text = self.explain_http(agent, project, "other")
                self.assertEqual(http_report["checks"], report["checks"])

    def test_untracked_subfolder_ancestor_and_home_are_refused(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        child = self.project / "sub"
        child.mkdir()
        outside = self.home / "work/untracked"
        outside.mkdir()
        self.add_skill(outside / ".claude/skills", "deploy")
        for label, value in (
            ("untracked", outside),
            ("subfolder", child),
            ("ancestor", self.home / "work"),
        ):
            with self.subTest(kind=label):
                shown = tracking.display_path(value)
                status, payload, text = self.request(
                    f"/api/doctor?explain=claude-code&project={quote(shown)}"
                    f"&skill=deploy&listing=0")
                self.assertEqual(status, 200)
                report = payload["explain"]
                self.assertEqual(report["resolution"], "project-outside-managed-roots")
                self.assertNotIn(str(self.home), text)
        self.projects = [self.home]
        self.write_tracking()
        status, payload, _text = self.request(
            f"/api/doctor?explain=claude-code&project={quote('~')}&skill=deploy&listing=0")
        self.assertEqual(status, 200)
        self.assertEqual(payload["explain"]["resolution"], "project-outside-managed-roots")

    def test_another_spelling_of_tracked_folder_is_accepted(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        self.write_json(self.project / ".claude/settings.json",
                        {"skillOverrides": {"deploy": "off"}})
        absolute = str(self.project)
        status, payload, text = self.request(
            f"/api/doctor?explain=claude-code&project={quote(absolute)}"
            f"&skill=deploy&listing=0")
        self.assertEqual(status, 200)
        report = payload["explain"]
        self.assertNotEqual(report["resolution"], "project-outside-managed-roots")
        check = self.checks(report)["settings"]
        self.assertEqual(check["state"], "fail")

    def test_tracking_document_missing_damaged_or_changed_between_requests(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        report, _ = self.explain_http("claude-code")
        self.assertNotEqual(report["resolution"], "project-outside-managed-roots")
        path = tracking.settings_path(self.data)
        path.unlink()
        report, _ = self.explain_http("claude-code")
        self.assertEqual(report["resolution"], "project-outside-managed-roots")
        path.write_text("{broken", encoding="utf-8")
        report, _ = self.explain_http("claude-code")
        self.assertEqual(report["resolution"], "project-outside-managed-roots")
        other = self.new_project("other")
        self.add_skill(other / ".claude/skills", "deploy")
        self.write_tracking(folders=["~/work/other"])
        report, _ = self.explain_http("claude-code", other)
        self.assertNotEqual(report["resolution"], "project-outside-managed-roots")
        report, _ = self.explain_http("claude-code", self.project)
        self.assertEqual(report["resolution"], "project-outside-managed-roots")

    def test_tracked_folder_replaced_by_link(self):
        self.add_skill(self.project / ".claude/skills", "deploy")
        link_target = self.home / "elsewhere"
        self.add_skill(link_target / ".claude/skills", "deploy")
        self.write_json(link_target / ".claude/settings.json",
                        {"skillOverrides": {"deploy": "off"}})
        import shutil
        shutil.rmtree(self.project)
        self.project.symlink_to(link_target, target_is_directory=True)
        status, payload, text = self.request(
            f"/api/doctor?explain=claude-code&project={quote('~/work/app')}"
            f"&skill=deploy&listing=0")
        self.assertEqual(status, 200)
        report = payload["explain"]
        self.assertNotEqual(report["resolution"], "project-outside-managed-roots")
        self.assertEqual(self.checks(report)["settings"]["state"], "fail")
        # A link to the user's home settings folder is refused by project_status.
        self.project.unlink()
        self.project.symlink_to(self.home, target_is_directory=True)
        status, payload, _text = self.request(
            f"/api/doctor?explain=claude-code&project={quote('~/work/app')}"
            f"&skill=deploy&listing=0")
        self.assertEqual(status, 200)
        self.assertEqual(payload["explain"]["resolution"], "project-outside-managed-roots")

    def test_skill_link_leaving_project_stays_unread(self):
        outside = self.home / "outside/escape"
        outside.mkdir(parents=True)
        (outside / "SKILL.md").write_text(
            skill_text("escape", description="Secret outside description. Use when hidden."),
            encoding="utf-8")
        try:
            (self.project / ".claude/skills").mkdir(parents=True)
            (self.project / ".claude/skills/escape").symlink_to(
                outside, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unavailable")
        status, payload, text = self.request(
            f"/api/doctor?explain=claude-code&project={quote('~/work/app')}"
            f"&skill=escape&listing=0")
        self.assertEqual(status, 200)
        report = payload["explain"]
        self.assertNotIn("Secret outside description", text)
        self.assertNotEqual(report["resolution"], "project-outside-managed-roots")
        self.assertNotIn("Secret outside description", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
