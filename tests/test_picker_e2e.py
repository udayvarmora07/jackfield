"""End-to-end test against the real ``sneck-pick`` binary.

Set ``SNECK_PICK_BIN`` to a built real binary to run this test; otherwise it is
skipped, because the fake program in ``test_picker.py`` is only a contract
double.
"""
from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RealPickerEndToEnd(unittest.TestCase):
    def setUp(self):
        raw = os.environ.get("SNECK_PICK_BIN")
        if not raw:
            self.skipTest("SNECK_PICK_BIN is not set to a real sneck-pick binary")
        self.binary = Path(raw)
        if not self.binary.is_file():
            self.skipTest(f"SNECK_PICK_BIN does not point at a file: {raw}")
        try:
            version = subprocess.run(
                [str(self.binary), "--version"], capture_output=True, text=True, timeout=10
            )
        except OSError as exc:
            self.skipTest(f"SNECK_PICK_BIN could not be run: {exc}")
        if version.returncode != 0 or not version.stdout.startswith("sneck-pick "):
            self.skipTest("SNECK_PICK_BIN is not a working sneck-pick binary")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.claude_dir = self.home / ".claude"
        self.codex_dir = self.home / ".codex"
        self.project = self.root / "project"
        self.data_base = self.root / "data"
        for folder in (self.home, self.claude_dir, self.codex_dir, self.project):
            folder.mkdir(parents=True, mode=0o700)
        for folder in (
            self.claude_dir / "skills" / "deploy-check",
            self.home / ".agents" / "skills" / "deploy-check",
            self.codex_dir / "skills" / "deploy-check",
        ):
            folder.mkdir(parents=True, mode=0o700)
            (folder / "SKILL.md").write_text(
                "---\nname: deploy-check\n"
                "description: Use when deploying the release to production.\n"
                "---\n\nDeploy carefully.\n",
                encoding="utf-8",
            )
        pythonpath = os.environ.get("PYTHONPATH")
        self.env = {
            **os.environ,
            "PYTHONPATH": str(ROOT) + (os.pathsep + pythonpath if pythonpath else ""),
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.claude_dir),
            "CODEX_HOME": str(self.codex_dir),
            "SNECK_DATA": str(self.data_base),
            "SNECK_PICK_BIN": str(self.binary),
            "SHELL": "/bin/sh",
        }
        for key in ("SNECK_PICK_OFF", "SNECK_DATA"):
            self.env.pop(key, None)
        self.data = self.data_base / "sneck"

    def cli(self, *args, code=0, input_text=None, env_extra=None):
        env = self.env.copy()
        env.update(env_extra or {})
        result = subprocess.run(
            [sys.executable, "-m", "sneck", "--data-dir", str(self.data_base),
             *map(str, args)],
            text=True, capture_output=True, timeout=30, env=env,
            cwd=self.project, input=input_text,
        )
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        return result

    def cli_json(self, *args, code=0, env_extra=None):
        return json.loads(self.cli(*args, "--json", code=code, env_extra=env_extra).stdout)

    def assert_valid_hook_output(self, stdout: str):
        if stdout == "":
            return None
        self.assertTrue(stdout.endswith("\n"))
        body = stdout[:-1]
        self.assertNotIn("\n", body)
        value = json.loads(body)
        self.assertEqual(set(value), {"hookSpecificOutput"})
        output = value["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "UserPromptSubmit")
        self.assertIsInstance(output["additionalContext"], str)
        return output["additionalContext"]

    def test_install_hook_test_status_and_remove_with_real_program(self):
        explained = self.cli_json("picker", "test", "deploy the release to production",
                                  "--agent", "claude-code")
        sessions = self.data / "picker" / "sessions"
        self.assertFalse(sessions.exists() and any(sessions.iterdir()))
        self.assertGreaterEqual(explained["skills"], 1)
        self.assertEqual(explained["pick"], "deploy-check")
        self.assertIsInstance(explained["results"][0]["score"], (int, float))
        self.assertNotIsInstance(explained["results"][0]["score"], bool)
        self.assertTrue({
            "pick", "next", "results", "skills", "silent_reason", "blocked_reasons",
        } <= set(explained))

        preview = self.cli_json("picker", "preview", "--agent", "claude-code")
        self.assertEqual(preview["status"], "will-change")
        installed = self.cli_json(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"]
        )
        self.assertEqual(installed["status"], "applied")
        self.assertTrue(installed["build"]["complete"])
        self.assertGreaterEqual(installed["build"]["totalSkills"], 1)
        self.assertEqual(installed["build"]["builtSkills"], installed["build"]["totalSkills"])
        copy = self.data / "picker" / "bin" / "sneck-pick"
        self.assertTrue(copy.is_file())
        settings = json.loads((self.claude_dir / "settings.json").read_text(encoding="utf-8"))
        claude_entry = settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(claude_entry["command"], str(copy))
        self.assertEqual(claude_entry["timeout"], 5)
        self.assertEqual(stat.S_IMODE(copy.stat().st_mode), 0o700)

        explained = self.cli_json("picker", "test", "deploy the release to production",
                                  "--agent", "claude-code")
        self.assertGreaterEqual(explained["skills"], 1)
        self.assertEqual(explained["pick"], "deploy-check")

        hook_input = json.dumps({
            "hook_event_name": "UserPromptSubmit",
            "session_id": "e2e-claude-1",
            "cwd": str(self.project),
            "prompt": "deploy the release to production",
        })
        hook = subprocess.run(
            [claude_entry["command"], *claude_entry["args"]],
            input=hook_input, text=True, capture_output=True, timeout=10,
            env=self.env, cwd=self.project,
        )
        self.assertEqual(hook.returncode, 0, hook.stderr)
        self.assertEqual(hook.stderr, "")
        context = self.assert_valid_hook_output(hook.stdout)
        self.assertIsNotNone(context)
        self.assertIn("deploy-check", context)

        codex_preview = self.cli_json("picker", "preview", "--agent", "codex")
        self.cli_json("picker", "install", "--agent", "codex", "--plan", codex_preview["plan"])
        codex_settings = json.loads(
            (self.codex_dir / "hooks.json").read_text(encoding="utf-8")
        )
        codex_entry = codex_settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(codex_entry["timeout"], 5)
        self.assertEqual(shlex.split(codex_entry["command"])[0], str(copy))
        codex_explained = self.cli_json(
            "picker", "test", "deploy the release to production", "--agent", "codex"
        )
        self.assertEqual(codex_explained["pick"], "deploy-check")
        codex_hook_input = json.dumps({
            "hook_event_name": "UserPromptSubmit",
            "session_id": "e2e-codex-1",
            "cwd": str(self.project),
            "prompt": "deploy the release to production",
        })
        codex_hook = subprocess.run(
            ["/bin/sh", "-lc", codex_entry["command"]],
            input=codex_hook_input, text=True, capture_output=True, timeout=10,
            env=self.env, cwd=self.project,
        )
        self.assertEqual(codex_hook.returncode, 0, codex_hook.stderr)
        self.assertEqual(codex_hook.stderr, "")
        codex_context = self.assert_valid_hook_output(codex_hook.stdout)
        self.assertIsNotNone(codex_context)
        self.assertIn("deploy-check", codex_context)

        status = self.cli_json("picker", "status")
        claude = status["agents"]["claude-code"]
        codex = status["agents"]["codex"]
        self.assertTrue(claude["installed"])
        self.assertTrue(claude["configured_path_works"])
        self.assertTrue(claude["probe"]["valid"])
        self.assertTrue(codex["installed"])
        self.assertTrue(codex["configured_path_works"])
        self.assertTrue(codex["probe"]["valid"])
        self.assertEqual(status["program"]["source"]["version"],
                         status["program"]["copy"]["version"])
        self.assertEqual(status["program"]["copy_relation"], "same")
        self.assertTrue(claude["index"]["exists"])
        self.assertTrue(claude["index"]["fresh"])
        self.assertGreaterEqual(claude["index"]["skills"], 1)
        self.assertEqual(claude["index"]["builtSkills"], claude["index"]["totalSkills"])
        self.assertEqual(claude["index"]["totalSkills"], claude["index"]["skills"])
        self.assertIsNotNone(claude["index"]["builtAt"])
        self.assertIsNotNone(claude["index"]["formatVersion"])
        self.assertIn(codex["trust"]["status"], {"trusted", "untrusted", "modified",
                                                  "unknown, check /hooks"})
        self.assertIn("personal skills", status["coverage"]["note"])
        status_text = self.cli("picker", "status").stdout
        count = claude["index"]["totalSkills"]
        self.assertIn(f"{count} of {count} skills indexed", status_text)

        off = self.cli_json(
            "picker", "test", "deploy the release to production", "--agent", "claude-code",
            env_extra={"SNECK_PICK_OFF": "1"},
        )
        self.assertEqual(off["silent_reason"], "off")
        self.assertEqual(off["skills"], 0)
        off_text = self.cli(
            "picker", "test", "deploy the release to production", "--agent", "claude-code",
            env_extra={"SNECK_PICK_OFF": "1"},
        ).stdout
        self.assertIn("switched off", off_text)
        self.assertNotIn("Skills indexed: 0", off_text)
        off_status = self.cli_json("picker", "status", env_extra={"SNECK_PICK_OFF": "1"})
        self.assertTrue(off_status["switched_off"]["off"])
        off_status_text = self.cli(
            "picker", "status", env_extra={"SNECK_PICK_OFF": "1"}
        ).stdout
        self.assertIn("switched off", off_status_text)

        raw = subprocess.run(
            [sys.executable, "-m", "sneck", "--data-dir", str(self.data_base),
             "picker", "test", "--agent", "claude-code", "--json"],
            input=b"\xff\xfe", capture_output=True, timeout=30, env=self.env,
            cwd=self.project,
        )
        self.assertEqual(raw.returncode, 0, raw.stderr)
        empty = json.loads(raw.stdout.decode("utf-8"))
        self.assertEqual(empty["silent_reason"], "empty")
        self.assertTrue(empty["silent"])

        removed_claude = self.cli_json("picker", "remove", "--agent", "claude-code")
        self.assertEqual(removed_claude["status"], "removed")
        self.assertTrue(removed_claude["program_kept"])
        self.assertFalse((self.claude_dir / "settings.json").exists())
        self.assertTrue(copy.is_file())
        removed_codex = self.cli_json("picker", "remove", "--agent", "codex")
        self.assertEqual(removed_codex["status"], "removed")
        self.assertTrue(removed_codex["program_removed"])
        self.assertFalse((self.codex_dir / "hooks.json").exists())
        self.assertFalse(copy.exists())
        self.assertTrue((self.data / "picker").is_dir())
        self.assertIn(str(self.data / "picker"), removed_codex["data_note"])

    def test_corrupt_and_oversized_index_recovery_with_real_program(self):
        preview = self.cli_json("picker", "preview", "--agent", "claude-code")
        installed = self.cli_json(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"]
        )
        self.assertTrue(installed["build"]["complete"])
        index = self.data / "picker" / "index" / "claude-code.bin"
        path = self.claude_dir / "settings.json"
        copy = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy.read_bytes()

        sparse_64 = 64 * 1024 * 1024 + 1
        with open(index, "wb") as stream:
            stream.truncate(sparse_64)
        index.chmod(0o600)
        corrupt_preview = self.cli_json("picker", "preview", "--agent", "claude-code")
        self.assertEqual(corrupt_preview["status"], "will-change")
        self.assertEqual(corrupt_preview["index_action"], "build")
        self.assertTrue(corrupt_preview["index"]["needs_build"])
        self.assertEqual(corrupt_preview["index"]["size_bytes"], sparse_64)
        repaired = self.cli_json(
            "picker", "install", "--agent", "claude-code",
            "--plan", corrupt_preview["plan"],
        )
        self.assertEqual(repaired["status"], "applied")
        self.assertTrue(repaired["index_rebuilt"])
        self.assertFalse(repaired["settings_changed"])
        self.assertFalse(repaired["program_changed"])
        self.assertTrue(index.is_file())
        self.assertLess(index.stat().st_size, 1024 * 1024)
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy.read_bytes(), copy_before)
        ready = self.cli_json(
            "picker", "status", "--agent", "claude-code"
        )["agents"]["claude-code"]["index"]
        self.assertEqual(ready["state"], "ready")
        self.assertTrue(ready["fresh"])

        sparse_128 = 128 * 1024 * 1024 + 1
        with open(index, "wb") as stream:
            stream.truncate(sparse_128)
        index.chmod(0o640)
        old_ns = 1_600_000_000_123_456_789
        os.utime(index, ns=(old_ns, old_ns))
        old_ino = index.stat().st_ino
        oversized = self.cli_json(
            "picker", "status", "--agent", "claude-code"
        )["agents"]["claude-code"]["index"]
        self.assertEqual(oversized["state"], "index_too_large")
        self.assertTrue(oversized["needs_build"])
        self.assertEqual(oversized["size_bytes"], sparse_128)
        self.assertIn("128 MiB", oversized["summary"])
        self.assertIn("Remove the derived index file", oversized["advice"])
        oversized_preview = self.cli_json(
            "picker", "preview", "--agent", "claude-code"
        )
        self.assertEqual(oversized_preview["status"], "manual-index")
        self.assertEqual(oversized_preview["index_action"], "manual")
        oversized_text = self.cli("picker", "preview", "--agent", "claude-code").stdout
        self.assertIn("Status: manual-index", oversized_text)
        self.assertIn("Remove the derived index file", oversized_text)
        failed = self.cli(
            "picker", "install", "--agent", "claude-code",
            "--plan", oversized_preview["plan"], code=1,
        )
        self.assertIn("Remove the derived index file", failed.stderr)
        self.assertIn("Nothing changed", failed.stderr)
        self.assertNotIn("Traceback", failed.stderr)
        info = index.stat()
        self.assertEqual(info.st_size, sparse_128)
        self.assertEqual(info.st_mtime_ns, old_ns)
        self.assertEqual(info.st_ino, old_ino)
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy.read_bytes(), copy_before)


if __name__ == "__main__":
    unittest.main()
