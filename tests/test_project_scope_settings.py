"""Project-scope settings observations and global skill detail fields."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import context, scopes, tracking
from sneck.risk import risk_scan
from sneck.store import Store


class _Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.data = self.root / "data"
        self.data.mkdir(mode=0o700)
        self.env = mock.patch.dict(os.environ, {
            "HOME": str(self.home),
            "SNECK_DATA": str(self.data),
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.store = Store(self.data)
        self.store.init_db()

    def add_skill(self, base, name):
        folder = Path(base) / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Use when testing {name}.\n---\nBody.\n",
            encoding="utf-8",
        )
        return folder

    def write_tracking(self, project, *, tracked=("claude-code",)):
        display = tracking.display_path(project)
        document = {
            "version": 1, "revision": 0,
            "agents": {"chosen": True, "tracked": list(tracked), "seen": [],
                       "count_projects": {}},
            "custom_agents": [],
            "projects": {"folders": [display], "showing": display},
            "tool_groups": {"add-skills": True, "check-setup": True, "ai-assist": True},
        }
        tracking.settings_path(self.data).write_text(json.dumps(document, indent=2) + "\n")
        return display


class ProjectScopeNativeSettingsTests(_Case):
    def test_project_scope_uses_its_own_project_not_the_working_directory(self):
        project = self.home / "work" / "app"
        self.add_skill(project / ".claude/skills", "gamma")
        (project / ".claude/settings.local.json").write_text(
            json.dumps({"skillOverrides": {"gamma": "off"}}), encoding="utf-8")
        self.write_tracking(project)
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        overlay = tracking.Overlay(self.data)
        with mock.patch.object(scopes, "working_directory", return_value=elsewhere), \
                context.bound_store(self.store), context.bound_scope_overlay(overlay):
            rows = scopes.scan_scope("project-claude")
            detail = scopes.get_skill("project-claude", "gamma")
        row = next(item for item in rows if item["name"] == "gamma")
        for state in (row["native_state"], detail["native_state"]):
            local = next(entry for entry in state["sources"]
                         if entry["source"] == "project-local")
            self.assertEqual(local["status"], "ok")
            self.assertEqual(local.get("declared"), "off")
            self.assertEqual(state.get("observed_setting"), "off")

    def test_user_scope_still_observes_the_working_directory_project(self):
        self.add_skill(self.home / ".claude/skills", "user-demo")
        project = self.home / "cwd-project"
        (project / ".claude").mkdir(parents=True)
        (project / ".claude/settings.local.json").write_text(
            json.dumps({"skillOverrides": {"user-demo": "off"}}), encoding="utf-8")
        with mock.patch.object(scopes, "working_directory", return_value=project), \
                context.bound_store(self.store):
            rows = scopes.scan_scope("claude-code")
        row = next(item for item in rows if item["name"] == "user-demo")
        self.assertEqual(row["native_state"].get("observed_setting"), "off")


class GlobalSkillDetailFieldsTests(_Case):
    def test_global_skill_detail_includes_parsed_compatibility_and_allowed_tools(self):
        self.store.create(
            "risky-global",
            "Use when testing global detail.",
            compatibility="Python 3.11+",
            allowed_tools="Bash",
            body="Body text.\n",
        )
        with context.bound_store(self.store):
            record = scopes.get_skill("global", "risky-global")
        self.assertEqual(record.get("compatibility"), "Python 3.11+")
        self.assertEqual(record.get("allowed_tools"), "Bash")
        findings = risk_scan({**record, "files": []})
        self.assertTrue(any(item.get("kind") == "tool" for item in findings))


if __name__ == "__main__":
    unittest.main()
