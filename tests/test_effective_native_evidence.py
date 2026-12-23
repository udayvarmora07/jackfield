"""Discovery rules corrected against what installed agents listed offline (tools/native_discovery.py)."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import sys
import unittest

from tests.test_effective_explain_contracts import ExplainCase, skill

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

    def test_a_project_folder_named_like_the_agent_folder_is_not_itself_nested(self):
        self.project = self.base / ".claude"
        self.project_skill("skills", name="stray")
        self.assertNotIn("stray", self.explain("claude-code")["skills"])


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


@SYMLINKS
class LinkSafetyTests(ExplainCase):
    """What the independent review of the link rules reproduced."""

    def link(self, path, target):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target, target_is_directory=True)

    def test_a_project_folder_that_links_elsewhere_does_not_widen_what_is_read(self):
        private = self.base / "private"
        payroll = skill(private, "payroll", "SECRET")
        self.link(self.project / ".agents/skills", private)
        self.link(self.project / ".claude/skills/innocent", payroll)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.project)
        self.assertNotIn("SECRET", json.dumps(self.explain("claude-code")))

    def test_a_link_loop_in_another_agents_folder_does_not_stop_the_report(self):
        self.project_skill(".claude/skills")
        loop = self.project / ".gemini/skills"
        loop.parent.mkdir()
        loop.symlink_to(loop)
        self.assertTrue(loadable(self.explain("claude-code"), "deploy"))

    def test_a_linked_skill_keeps_the_name_of_the_link(self):
        self.link(self.home / ".agents/skills/alias", self.home_skill(".claude/skills", name="real-name"))
        self.assertTrue(loadable(self.explain("codex"), "alias"))

    def test_one_folder_reached_twice_is_one_copy(self):
        target = self.home_skill(".agents/skills")
        self.link(self.home / ".gemini/skills/deploy", target)
        self.assertEqual(self.explain("gemini")["skills"]["deploy"]["resolution"], "resolved")

    def test_over_http_a_link_between_home_folders_is_still_followed(self):
        self.link(self.home / ".claude/skills/deploy", self.home_skill(".agents/skills"))
        self.assertTrue(loadable(self.explain("claude-code", allowed_root=[self.project]), "deploy"))

    def test_over_http_a_project_folder_that_leaves_the_project_is_not_read(self):
        skill(self.base / "elsewhere/team", "hidden", "SECRET")
        self.link(self.project / ".opencode/skills", self.base / "elsewhere")
        report = self.explain("opencode", allowed_root=[self.project])
        self.assertNotIn("hidden", report["skills"])
        self.assertIn("was not read", " ".join(report["warnings"]))


@unittest.skipUnless(os.name != "nt" and getattr(os, "geteuid", lambda: 0)() != 0, "needs a folder this user cannot open")
class LockedSkillTests(ExplainCase):
    def test_a_locked_skill_folder_is_still_listed(self):
        locked = self.home_skill(".agents/skills", name="locked")
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        for consumer, tier_id in (("codex", "user"), ("opencode", "agents-compat")):
            with self.subTest(consumer=consumer):
                tier = next(item for item in self.explain(consumer)["tiers"] if item["id"] == tier_id)
                self.assertEqual([item["name"] for item in tier["skipped"]], ["locked"])


@SYMLINKS
class SecondReviewTests(ExplainCase):
    def link(self, path, target):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target, target_is_directory=True)

    def test_a_link_loop_in_a_folder_the_report_reads_does_not_stop_it(self):
        self.home_skill(".claude/skills")
        loop = self.project / ".claude/skills"
        loop.parent.mkdir()
        loop.symlink_to(loop)
        for allowed in (None, [self.project]):
            with self.subTest(allowed=allowed):
                self.assertIn("deploy", self.explain("claude-code", allowed_root=allowed)["skills"])

    def test_an_alias_inside_a_searched_folder_keeps_its_own_name(self):
        self.link(self.home / ".agents/skills/alias", self.home_skill(".agents/skills", name="real"))
        self.assertTrue({"alias", "real"} <= set(self.explain("codex")["skills"]))

    def test_over_http_a_project_document_that_links_outside_is_not_read(self):
        secret = skill(self.base / "elsewhere", "secret", "SECRET") / "SKILL.md"
        document = self.project / ".claude/skills/innocent/SKILL.md"
        document.parent.mkdir(parents=True)
        document.symlink_to(secret)
        self.assertNotIn("SECRET", json.dumps(self.explain("claude-code", allowed_root=[self.project])))


@unittest.skipUnless(os.name != "nt" and getattr(os, "geteuid", lambda: 0)() != 0, "needs a folder this user cannot open")
class LockedProjectTests(ExplainCase):
    def test_a_locked_folder_the_report_reads_is_a_warning_not_a_crash(self):
        self.home_skill(".claude/skills")
        self.project_skill(".claude/skills", name="hidden")
        locked = self.project / ".claude"
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.project)
        report = self.explain("claude-code")
        self.assertIn("deploy", report["skills"])
        self.assertNotIn("hidden", report["skills"])
        # Python 3.14 reports a locked folder as absent instead of raising.
        if sys.version_info < (3, 14):
            self.assertIn("could not be opened", " ".join(report["warnings"]))


class CodexFolderTests(ExplainCase):
    def test_the_warning_says_codex_was_seen_to_load_it(self):
        self.home_skill(".codex/skills")
        warnings = " ".join(self.explain("codex")["warnings"])
        self.assertIn("codex-cli 0.175.0 does load it", warnings)


if __name__ == "__main__":
    unittest.main()
