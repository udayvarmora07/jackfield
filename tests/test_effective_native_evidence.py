"""Discovery rules corrected against what installed agents listed offline (tools/native_discovery.py)."""

from __future__ import annotations

import os
import unittest

from tests.test_effective_explain_contracts import ExplainCase

SYMLINKS = unittest.skipUnless(hasattr(os, "symlink") and os.name != "nt", "needs POSIX symlinks")


def loadable(report: dict, name: str) -> list[str]:
    entry = (report.get("skills") or {}).get(name) or {}
    copies = [item for tier in report["tiers"] for item in tier["instances"] if item["name"] == name]
    return [item["path"] for item in [*copies, *entry.get("also_loads", [])]]


class NestedProjectRootTests(ExplainCase):
    def test_only_the_agents_own_folder_counts_as_a_nested_root(self):
        for rel in (".agents/skills", "skills", "vendor/pkg/skills"):
            self.project_skill(rel, name="stray")
        self.project_skill("apps/web/.claude/skills", name="real")
        report = self.explain("claude-code")
        self.assertNotIn("stray", report["skills"])
        self.assertEqual(len(report["skills"]["real"]["also_loads"]), 1)


@SYMLINKS
class LinkedSkillTests(ExplainCase):
    def link(self, rel: str, target):
        link = self.home / rel / target.name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target, target_is_directory=True)

    def test_a_link_into_another_skill_folder_is_loadable(self):
        self.link(".claude/skills", self.home_skill(".agents/skills"))
        self.assertTrue(loadable(self.explain("claude-code"), "deploy"))

    def test_a_project_link_into_the_project_agents_folder_is_loadable(self):
        target = self.project_skill(".agents/skills")
        link = self.project / ".claude/skills/deploy"
        link.parent.mkdir(parents=True)
        link.symlink_to(target, target_is_directory=True)
        self.assertTrue(loadable(self.explain("claude-code"), "deploy"))

    def test_a_link_outside_every_skill_folder_is_called_linked_not_invalid(self):
        self.link(".claude/skills", self.home_skill("dev"))
        report = self.explain("claude-code")
        tier = next(item for item in report["tiers"] if item["id"] == "personal")
        self.assertEqual([item["state"] for item in tier["skipped"]], ["linked"])
        self.assertIn("may still load it", tier["skipped"][0]["skipped_reason"])
        self.assertIn("linked", report["skills"]["deploy"]["reason"])


class SubfolderTests(ExplainCase):
    def test_codex_searches_subfolders_of_the_shared_user_folder(self):
        self.home_skill(".agents/skills/team")
        self.assertTrue(loadable(self.explain("codex"), "deploy"))

    def test_opencode_searches_subfolders_of_every_folder(self):
        for rel in (".claude/skills/team", ".agents/skills/team", ".config/opencode/skills/team"):
            with self.subTest(rel=rel):
                self.home_skill(rel, name=rel.split("/")[0].strip("."))
                self.assertTrue(loadable(self.explain("opencode"), rel.split("/")[0].strip(".")))
        self.project_skill(".opencode/skills/team", name="grouped")
        self.assertTrue(loadable(self.explain("opencode"), "grouped"))


class SkillInsideASkillTests(ExplainCase):
    def test_opencode_does_not_load_it_and_codex_does(self):
        self.home_skill(".agents/skills", name="outer")
        self.home_skill(".agents/skills/outer/references", name="inner")
        self.assertFalse(loadable(self.explain("opencode"), "inner"))
        self.assertTrue(loadable(self.explain("codex"), "inner"))


@SYMLINKS
class LinkedInRecursiveFolderTests(ExplainCase):
    def test_an_outside_link_is_still_reported_by_agents_that_search_subfolders(self):
        link = self.home / ".agents/skills/deploy"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.home_skill("dev"), target_is_directory=True)
        for consumer, tier_id in (("codex", "user"), ("opencode", "agents-compat")):
            with self.subTest(consumer=consumer):
                tier = next(item for item in self.explain(consumer)["tiers"] if item["id"] == tier_id)
                self.assertEqual([item["state"] for item in tier["skipped"]], ["linked"])


class CodexFolderTests(ExplainCase):
    def test_the_warning_says_codex_was_seen_to_load_it(self):
        self.home_skill(".codex/skills")
        warnings = " ".join(self.explain("codex")["warnings"])
        self.assertIn("codex-cli 0.175.0 does load it", warnings)


if __name__ == "__main__":
    unittest.main()
