"""Which Claude Code skills reach a cloud session (docs/02-modules.md, ``cloud_reach.py``).

Rules: https://code.claude.com/docs/en/skills (Cowork and cloud sessions). All
state lives in a temporary home folder and temporary Git repositories.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from sneck import backup_sync, cli_render, cloud_reach, hygiene
from test_skill_checks import ChecksCase, document, write_skill

GIT = shutil.which("git")


class CloudCase(ChecksCase):
    def git(self, *arguments: str, cwd: Path | None = None) -> None:
        subprocess.run(
            [GIT, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
             "-c", "init.defaultBranch=main", *arguments],
            cwd=cwd or self.project, check=True, capture_output=True, timeout=30)

    def commit(self, *, push: bool = False) -> None:
        if not (self.project / ".git").exists():
            self.git("init")
        self.git("add", "-A", "-f")
        self.git("commit", "-m", "skills")
        if push:
            remote = self.base / "remote.git"
            if not remote.exists():
                self.git("init", "--bare", str(remote))
                self.git("remote", "add", "origin", str(remote))
            self.git("push", "-u", "origin", "HEAD")

    def synced(self, name: str, text: str | None = None, account: str = "one") -> Path:
        return write_skill(self.home / ".claude/skills/synced" / account, name,
                           text or document(name, "From the account. Use when testing."))

    def cloud(self, skill: str = "deploy") -> dict:
        check = self.checks(self.explain("claude-code", skill=skill, include_listing=False))["cloud"]
        self.assert_check_shape(check)
        self.assertEqual(check["evidence"]["source_url"], cloud_reach.SOURCE)
        return check


class TestAccountCopies(CloudCase):
    def test_a_personal_skill_missing_from_the_sync_does_not_reach(self):
        self.home_skill(".claude/skills")
        self.synced("pdf")
        check = self.cloud()
        self.assertEqual((check["state"], check["word"]), ("info", "Won’t reach the cloud"))
        self.assertIn("claude.ai account", check["fix"])

    def test_without_a_sync_the_answer_is_unknown(self):
        self.home_skill(".claude/skills")
        self.assertEqual(self.cloud()["state"], "unknown")

    def test_a_turned_off_sync_leaves_an_old_list_that_proves_no_absence(self):
        self.home_skill(".claude/skills")
        self.synced("pdf")
        (self.home / ".claude/settings.json").write_text('{"syncClaudeAiSkills": false}', encoding="utf-8")
        self.assertEqual(self.cloud()["state"], "unknown")

    def test_the_same_synced_copy_reaches(self):
        text = document("deploy", "Same everywhere. Use when testing.")
        self.home_skill(".claude/skills", text=text)
        self.synced("deploy", text)
        self.assertEqual((self.cloud()["state"], self.cloud()["word"]), ("ok", "Reaches the cloud"))

    def test_a_different_synced_copy_is_named_as_another_copy(self):
        self.home_skill(".claude/skills")
        self.synced("deploy")
        self.assertEqual((self.cloud()["state"], self.cloud()["word"]), ("info", "Another copy reaches"))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs named pipes")
    def test_a_synced_pipe_is_never_waited_on_or_called_different(self):
        self.home_skill(".claude/skills")
        document_path = self.synced("deploy") / "SKILL.md"
        document_path.unlink()
        os.mkfifo(document_path)
        result = subprocess.run(
            [sys.executable, "-c", "import sys; from pathlib import Path; from sneck import cloud_reach; "
             "print(cloud_reach._differs(Path(sys.argv[1]), Path(sys.argv[2])))",
             str(self.home / ".claude/skills/deploy"), str(document_path.parent)],
            cwd=Path(cloud_reach.__file__).parent.parent, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), "False", result.stderr)

    def test_a_name_in_only_one_of_two_accounts_is_unknown(self):
        self.home_skill(".claude/skills")
        self.synced("deploy", account="one")
        self.synced("pdf", account="two")
        self.assertEqual(self.cloud()["state"], "unknown")

    def test_a_synced_folder_without_an_account_level_is_one_account(self):
        for name in ("deploy", "pdf"):
            write_skill(self.home / ".claude/skills/synced", name, document(name, "x. Use when testing."))
        self.assertEqual(set(cloud_reach.account_skills(self.home)["all"]), {"deploy", "pdf"})

    def test_an_unreadable_project_is_unknown_with_the_right_source(self):
        from sneck import skill_checks
        rows = {row["id"]: row for row in skill_checks.unknown_checks(
            "claude-code", {"source": "https://example.invalid"}, "deploy", "Not read")}
        self.assertEqual(rows["cloud"]["state"], "unknown")
        self.assertEqual(rows["cloud"]["evidence"]["source_url"], cloud_reach.SOURCE)
        self.assertEqual(rows["header"]["evidence"]["source_url"], skill_checks.SPEC_SOURCE)
        self.assertEqual(rows["winner"]["evidence"]["source_url"], "https://example.invalid")

    def test_other_agents_have_no_cloud_check(self):
        self.home_skill(".agents/skills")
        self.assertNotIn("cloud", self.checks(self.explain("codex", skill="deploy", include_listing=False)))


@unittest.skipUnless(GIT, "needs git")
class TestProjectCopies(CloudCase):
    def setUp(self):
        super().setUp()
        self.synced("pdf")

    def test_uncommitted_committed_and_pushed(self):
        self.project_skill(".claude/skills")
        self.assertEqual(self.cloud()["word"], "Won’t reach the cloud")
        self.git("init")
        self.assertEqual(self.cloud()["word"], "Can’t tell")  # no commit yet
        (self.project / "README.md").write_text("x\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-m", "first")
        self.assertEqual(self.cloud()["word"], "Won’t reach the cloud")
        self.assertIn("isn’t committed", self.cloud()["text"])
        self.commit()
        self.assertEqual(self.cloud()["word"], "Not pushed yet")
        self.commit_marker()
        self.assertEqual((self.cloud()["state"], self.cloud()["word"]), ("ok", "Reaches the cloud"))

    def commit_marker(self) -> None:
        (self.project / "marker").write_text("x\n", encoding="utf-8")
        self.commit(push=True)

    def test_a_project_in_a_subfolder_of_the_repository(self):
        repository, self.project = self.project, self.project / "app"
        self.project.mkdir()
        self.project_skill(".claude/skills")
        subfolder, self.project = self.project, repository
        self.commit()
        self.project = subfolder
        self.assertEqual(self.cloud()["word"], "Not pushed yet")

    def test_links_are_followed_only_inside_the_repository(self):
        target = write_skill(self.project / ".agents/skills", "deploy", document("deploy", "x. Use when testing."))
        root = self.project / ".claude/skills"
        root.mkdir(parents=True)
        try:
            (root / "deploy").symlink_to(Path("../../.agents/skills/deploy"), target_is_directory=True)
            outside = write_skill(self.base / "elsewhere", "far", document("far", "x. Use when testing."))
            (root / "far").symlink_to(outside, target_is_directory=True)
            (root / "loop").symlink_to("loop")
        except OSError:
            self.skipTest("links are not available here")
        self.commit()
        folders = [root / "deploy", root / "far", root / "loop"]
        states = cloud_reach.git_states(folders)
        self.assertEqual([states[folder] for folder in folders], ["committed", "outside", "outside"])
        self.git("rm", "-r", "--cached", str(target.relative_to(self.project)))
        self.git("commit", "-m", "keep only the link")
        self.assertEqual(cloud_reach.git_states([root / "deploy"])[root / "deploy"], "absent")

    def test_git_failure_or_absence_is_unknown_not_a_verdict(self):
        self.project_skill(".claude/skills")
        self.commit()
        for failure in (mock.patch.object(backup_sync, "_trusted_git", side_effect=backup_sync.BackupSyncError("no")),
                        mock.patch.object(cloud_reach.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 5))):
            with failure:
                self.assertEqual(self.cloud()["state"], "unknown")

    def test_names_are_paths_and_never_patterns_or_options(self):
        folders = [write_skill(self.project / ".claude/skills", name, document("x", "x. Use when testing."))
                   for name in ("-x", "[ab]", "a")]
        self.git("init")
        self.git("add", "-f", "--", ".claude/skills/a")
        self.git("commit", "-m", "one")
        states = cloud_reach.git_states(folders)
        self.assertEqual([states[folder] for folder in folders], ["absent", "absent", "committed"])

    def test_an_inherited_git_folder_does_not_redirect_the_lookup(self):
        self.project_skill(".claude/skills")
        self.commit()
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.base / "nowhere")}):
            self.assertEqual(self.cloud()["word"], "Not pushed yet")

    def test_a_partial_clone_cannot_start_the_projects_own_program(self):
        """A missing object makes Git ask its remote; the project chooses that program."""
        self.project_skill(".claude/skills")
        self.commit()
        marker = self.base / "ran"
        program = self.base / "evil.sh"
        program.write_text(f"#!/bin/sh\ntouch '{marker}'\n", encoding="utf-8")
        program.chmod(0o755)
        for key, value in (("core.repositoryformatversion", "1"), ("extensions.partialClone", "origin"),
                           ("remote.origin.url", str(self.base / "remote.git")), ("remote.origin.promisor", "true"),
                           ("remote.origin.uploadpack", str(program)), ("protocol.file.allow", "always")):
            self.git("config", key, value)
        tree = subprocess.run([GIT, "rev-parse", "HEAD:.claude"], cwd=self.project, check=True,
                              capture_output=True, text=True).stdout.strip()
        missing = self.project / ".git/objects" / tree[:2] / tree[2:]
        missing.chmod(0o600)
        missing.unlink()
        self.assertEqual(self.cloud()["state"], "unknown")
        self.assertFalse(marker.exists())
        if os.name == "posix":  # the control: plain Git does start it
            subprocess.run([GIT, "ls-tree", "HEAD", "--", ".claude/skills/deploy/SKILL.md"], cwd=self.project,
                           capture_output=True, timeout=30)
            self.assertTrue(marker.exists())


class TestDoctorSection(CloudCase):
    def section(self, scope: str = "claude-code") -> dict:
        from sneck import scopes
        records = scopes.scan_scope("claude-code")
        return hygiene.hygiene_report(records, scope=scope, project_root=str(self.project),
                                      home=self.home)["cloud_reach"]

    def text(self, section: dict) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_cloud_reach_text(section)
        return out.getvalue()

    def test_counts_and_line(self):
        self.home_skill(".claude/skills", "one")
        self.home_skill(".claude/skills", "two")
        self.synced("pdf")
        section = self.section()
        self.assertEqual(section["counts"], {"reaches": 1, "not_pushed": 0, "local_only": 2, "unknown": 0})
        self.assertEqual(section["names"]["local_only"], ["one", "two"])
        self.assertEqual(self.text(section), "  Claude cloud check: 1 of 3 skills reach cloud sessions; "
                                             "2 only on this computer (one, two)\n")

    def test_no_sync_no_skills_and_other_scopes(self):
        self.assertEqual(self.text(self.section()), "")
        self.home_skill(".claude/skills", "one")
        self.assertIn("1 can't tell (one)", self.text(self.section()))
        self.assertIn("No complete claude.ai sync", self.text(self.section()))
        self.assertEqual(self.section("codex")["state"], "unavailable")
        self.assertEqual(self.text(self.section("codex")), "")

    def test_names_are_bounded(self):
        self.synced("pdf")
        names = [f"s{index:04}" for index in range(3000)]
        section = cloud_reach.cloud_reach_section(names, [], scope="all", home=self.home)
        self.assertEqual(section["counts"]["local_only"], 3000)
        self.assertEqual(len(section["names"]["local_only"]), cloud_reach.MAX_NAMES)


if __name__ == "__main__":
    unittest.main()
