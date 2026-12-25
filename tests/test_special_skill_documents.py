"""A pipe where a skill document should be is reported as unreadable, never waited for.

Pipes are only read in a child process with a time limit, so a regression fails
these tests instead of hanging the suite.
"""
from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sneck import documents
from sneck.file_reads import read_whole_regular_file

ROOT = Path(__file__).resolve().parents[1]
TIME_LIMIT = 30
REFUSAL = "cannot be read (Not a regular file)"


def skill_text(name: str) -> str:
    return f"---\nname: {name}\ndescription: Use when checking that ordinary skills still load.\n---\n\nBody\n"


@unittest.skipUnless(hasattr(os, "mkfifo"), "needs POSIX pipes")
class PipeDocumentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name).resolve() / "home"
        self.project = self.home / "project"
        self.library = self.home / ".local/share/sneck/skills"
        self.claude = self.home / ".claude/skills"
        previous = os.umask(0o077)
        self.addCleanup(os.umask, previous)
        (self.project / ".git").mkdir(parents=True)
        self.env = {
            "HOME": str(self.home), "PATH": os.environ.get("PATH", ""),
            "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1",
        }

    def add_skill(self, root: Path, name: str) -> Path:
        folder = root / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(skill_text(name), encoding="utf-8")
        return folder

    def add_pipe(self, root: Path, name: str = "deploy", document: str = "SKILL.md") -> Path:
        folder = root / name
        folder.mkdir(parents=True)
        os.mkfifo(folder / document)
        return folder

    def run_python(self, *args, code: int = 0) -> str:
        try:
            result = subprocess.run(
                [sys.executable, *map(str, args)], env=self.env, cwd=self.project,
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                encoding="utf-8", timeout=TIME_LIMIT,
            )
        except subprocess.TimeoutExpired:
            self.fail(f"waited for a pipe: {' '.join(map(str, args))}")
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        return result.stdout + result.stderr

    def sneck(self, *args, code: int = 0) -> str:
        return self.run_python("-m", "sneck", *args, code=code)

    def test_every_kind_of_folder_lists_the_pipe_as_unreadable(self):
        roots = {
            "global": self.library,
            "claude-code": self.claude,
            "agents": self.home / ".agents/skills",
            "commandcode": self.home / ".commandcode/skills",  # scanned recursively
            "project-claude": self.project / ".claude/skills",
        }
        for root in roots.values():
            self.add_pipe(root)
            self.add_pipe(root, "paused", "SKILL.md.disabled")
            self.add_skill(root, "fine")
        linked = self.home / ".codex/skills/deploy"
        linked.parent.mkdir(parents=True)
        linked.symlink_to(roots["agents"] / "deploy", target_is_directory=True)

        self.sneck("db", "resync")
        rows = {(row["scope"], row["name"]): row
                for row in json.loads(self.sneck("list", "--scope", "all", "--json"))}

        for scope in roots:
            for name, disabled in (("deploy", 0), ("paused", 1)):
                with self.subTest(scope=scope, name=name):
                    row = rows[scope, name]
                    self.assertTrue(row["malformed"])
                    self.assertEqual(row["disabled"], disabled)
                    self.assertTrue(row["decode_error"].endswith(REFUSAL), row["decode_error"])
            self.assertFalse(rows[scope, "fine"]["malformed"], scope)
        self.assertTrue(rows["codex", "deploy"]["link_followed"])
        self.assertTrue(rows["codex", "deploy"]["decode_error"].endswith(REFUSAL))

    def explain(self) -> dict:
        report = json.loads(self.sneck(
            "doctor", "--explain", "claude-code", "--skill", "deploy", "--project", self.home, "--json"))
        return {check["id"]: check for check in report["checks"]}

    def test_explain_says_the_file_cannot_be_read(self):
        self.add_pipe(self.claude)
        header = self.explain()["header"]
        self.assertEqual((header["state"], header["word"]), ("fail", "Can’t open file"))
        self.assertIn("pipe", header["text"])

    def test_a_synced_pipe_does_not_stop_the_working_copy(self):
        self.add_skill(self.claude, "deploy")
        self.add_pipe(self.claude / "synced/acc")
        checks = self.explain()
        self.assertEqual(checks["header"]["state"], "ok")
        self.assertEqual(checks["winner"]["word"], "One copy wins")
        hygiene = json.loads(self.sneck("doctor", "--hygiene", "--scope", "claude-code", "--json"))["hygiene"]
        synced = hygiene["claude_listing"]["sources"]["synced_skills"]
        self.assertEqual((synced["observed"], synced["listed"]), (1, 0))

    def test_library_commands_report_or_refuse_the_pipe(self):
        folder = self.add_pipe(self.library)
        self.add_skill(self.library, "fine")
        self.sneck("db", "rebuild")
        self.assertEqual(json.loads(self.sneck("doctor", "--json"))["undecodable_documents"], ["deploy"])
        self.assertIn("cannot read SKILL.md: not a regular file", self.sneck("validate", "deploy", code=1))
        self.assertIn("deploy", self.sneck("export", code=1))
        self.assertIn("error:", self.sneck("sync", "deploy", "--to", "claude-code", code=1))
        self.assertFalse((self.claude / "deploy").exists())
        self.assertTrue((folder / "SKILL.md").is_fifo())

    def test_strict_and_plain_readers_raise_an_os_error(self):
        document = self.add_pipe(self.claude) / "SKILL.md"
        output = self.run_python("-c", (
            "import sys\n"
            "from sneck.documents import read_skill_text, read_skill_text_strict\n"
            "for read in (read_skill_text, lambda path: read_skill_text_strict(path, subject='x')):\n"
            "    try:\n"
            "        read(sys.argv[1])\n"
            "    except OSError as exc:\n"
            "        print(exc.strerror, exc.filename)\n"
        ), document)
        self.assertEqual(output.splitlines(), [f"Not a regular file {document}"] * 2)


class OrdinaryDocumentTests(unittest.TestCase):
    """Everything that is not a pipe reads, and fails, as ``open()`` does."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.document = self.root / "SKILL.md"

    def test_bytes_are_returned_unchanged(self):
        for content in (b"", b"one\r\ntwo\x1a\r\n\xff", b"x" * (3 * 1024 * 1024)):
            with self.subTest(size=len(content)):
                self.document.write_bytes(content)
                self.assertEqual(read_whole_regular_file(self.document), content)
                self.assertEqual(read_whole_regular_file(str(self.document)), content)

    def test_errors_match_a_plain_open(self):
        for path in (self.root, self.root / "absent"):
            with self.subTest(path=path.name):
                with self.assertRaises(OSError) as plain:
                    open(path, "rb").close()
                with self.assertRaises(OSError) as checked:
                    read_whole_regular_file(path)
                self.assertIs(type(checked.exception), type(plain.exception))
                self.assertEqual(checked.exception.strerror, plain.exception.strerror)

    def test_only_a_special_file_counts_as_special(self):
        self.assertFalse(documents.holds_special_document(self.root))
        self.document.mkdir()
        self.assertFalse(documents.holds_special_document(self.root))
        self.document.rmdir()
        self.document.write_text("text", encoding="utf-8")
        self.assertFalse(documents.holds_special_document(self.root))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs POSIX pipes")
    def test_a_disabled_pipe_counts_as_special(self):
        os.mkfifo(self.root / "SKILL.md.disabled")
        self.assertTrue(documents.holds_special_document(self.root))


if __name__ == "__main__":
    unittest.main()
