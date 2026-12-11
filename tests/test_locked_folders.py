"""One locked folder or link loop must not stop a read, or hide the skills beside it.

``Path.is_dir`` and ``Path.exists`` raise for a locked parent before Python 3.14.
"""

from __future__ import annotations

import os
import unittest

from skillsmgr import scopes
from tests.test_effective_explain_contracts import ExplainCase, skill

LOCKABLE = unittest.skipUnless(
    os.name != "nt" and getattr(os, "geteuid", lambda: 0)() != 0, "needs a folder this user cannot open")
PLACES = ("home/.claude", "home/.claude/skills", "home/.claude/skills/one", "home/.agents",
          "project/.claude", "project/.claude/skills", "project/.claude/skills/mine", "vault")


@LOCKABLE
class LockedPlaceTests(ExplainCase):
    def setUp(self):
        super().setUp()
        for name in ("one", "two"):
            self.home_skill(".claude/skills", name=name)
        self.home_skill(".agents/skills", name="shared")
        self.home_skill(".gemini/skills", name="other")
        self.project_skill(".claude/skills", name="mine")
        vault = skill(self.base / "vault", "linked", "d")
        (self.home / ".claude/skills/linked").symlink_to(vault, target_is_directory=True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.project)

    def lock(self, place: str):
        folder = self.base / place
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        return folder

    def test_every_read_still_answers(self):
        for place in PLACES:
            with self.subTest(place=place):
                folder = self.lock(place)
                self.assertIn("other", [row["name"] for row in scopes.list_all()])
                scopes.list_scopes()
                for argv in (["list", "--scope", "all"], ["search", "d", "--scope", "all"], ["doctor"]):
                    code, _out, err = self.invoke(argv)
                    self.assertEqual(code, 0, (argv, err))
                for consumer in ("claude-code", "codex", "opencode", "gemini"):
                    for allowed in (None, [self.project]):
                        self.explain(consumer, allowed_root=allowed)
                folder.chmod(0o700)

    def test_the_skills_beside_a_locked_one_stay_listed(self):
        for place in ("home/.claude/skills/one", "vault"):
            with self.subTest(place=place):
                folder = self.lock(place)
                self.assertIn("two", self.explain("claude-code")["skills"])
                folder.chmod(0o700)

    def test_a_folder_that_cannot_be_listed_is_named_in_a_warning(self):
        for place in ("home/.claude", "home/.claude/skills"):
            with self.subTest(place=place):
                folder = self.lock(place)
                self.assertIn("could not be opened", " ".join(self.explain("claude-code")["warnings"]))
                folder.chmod(0o700)


@unittest.skipUnless(hasattr(os, "symlink") and os.name != "nt", "needs POSIX symlinks")
class NestedDocumentLinkTests(ExplainCase):
    def test_over_http_a_nested_project_document_that_links_outside_is_not_read(self):
        secret = skill(self.base / "outside", "secret", "SECRET") / "SKILL.md"
        document = self.project / "sub/.claude/skills/nested/SKILL.md"
        document.parent.mkdir(parents=True)
        document.symlink_to(secret)
        report = self.explain("claude-code", allowed_root=[self.project])
        self.assertNotIn("SECRET", str(report))
        self.assertIn("may still load them: nested", " ".join(report["warnings"]))


if __name__ == "__main__":
    unittest.main()
