"""CLI contract tests for ``sneck picker`` against temporary homes and data."""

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

from sneck import __version__
from tests.test_picker import write_fake_program


@unittest.skipUnless(os.name == "posix", "fake picker program uses a POSIX shebang")
class PickerCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.claude_dir = self.home / ".claude"
        self.codex_dir = self.home / ".codex"
        self.project = self.root / "project"
        self.data_base = self.root / "data"
        self.data = self.data_base / "sneck"
        self.bin_dir = self.root / "bin"
        for folder in (self.home, self.claude_dir, self.codex_dir, self.project, self.bin_dir):
            folder.mkdir(parents=True)
        self.source = write_fake_program(self.bin_dir / "sneck-pick")
        repo_root = Path(__file__).resolve().parents[1]
        pythonpath = os.environ.get("PYTHONPATH")
        self.env = {
            **os.environ,
            "PYTHONPATH": str(repo_root) + (os.pathsep + pythonpath if pythonpath else ""),
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.claude_dir),
            "CODEX_HOME": str(self.codex_dir),
            "SNECK_DATA": str(self.data_base),
            "SNECK_PICK_BIN": str(self.source),
            "SHELL": "/bin/sh",
        }
        for key in ("SNECK_DATA", "SNECK_PICK_OFF"):
            self.env.pop(key, None)

    def run_cli(self, *args, code=0, cwd=None, env_extra=None, input_text=None, data_base=None):
        env = self.env.copy()
        env.update(env_extra or {})
        base = self.data_base if data_base is None else data_base
        result = subprocess.run(
            [sys.executable, "-m", "sneck", "--data-dir", str(base), *map(str, args)],
            text=True, capture_output=True, timeout=30, env=env,
            cwd=cwd or self.project, input=input_text,
        )
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        self.assertFalse((self.data / "sneck.db").exists())
        return result

    def json_cli(self, *args, code=0, **kwargs):
        result = self.run_cli(*args, "--json", code=code, **kwargs)
        return json.loads(result.stdout)

    def claude_settings(self):
        return self.claude_dir / "settings.json"

    def codex_settings(self):
        return self.codex_dir / "hooks.json"

    def test_preview_install_noop_stale_and_json_outputs(self):
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.assertEqual(preview["status"], "will-change")
        self.assertTrue(preview["plan"])
        self.assertEqual(preview["plan"], preview["plan_id"])
        self.assertEqual(preview["manual_remove_path"], "hooks.UserPromptSubmit")
        self.assertIn(str(self.data / "picker" / "bin" / "sneck-pick"),
                      "\n".join(preview["manual_remove_lines"]))
        self.assertEqual(preview["storage"]["session_retention_days"], 30)
        self.assertEqual(preview["storage"]["sessions_dir"], str(self.data / "picker" / "sessions"))
        self.assertIn("plugin", preview["coverage_note"])
        self.assertFalse(self.claude_settings().exists())
        self.assertFalse((self.data / "picker").exists())

        text = self.run_cli("picker", "preview", "--agent", "claude-code").stdout
        self.assertIn("~/.claude/settings.json", text)
        self.assertIn("Plan ID", text)
        self.assertIn("delete", text.lower())
        self.assertIn("30 days", text)
        self.assertIn("last 10", text)
        self.assertIn("old settings", text.lower())
        self.assertIn("secrets", text.lower())
        self.assertIn("plugin", text.lower())

        applied = self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        self.assertEqual(applied["status"], "applied")
        self.assertEqual(applied["build"], {
            "builtSkills": 3, "totalSkills": 3, "complete": True,
        })
        self.assertTrue(applied["backup_id"])
        settings = json.loads(self.claude_settings().read_text(encoding="utf-8"))
        entry = settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        copy = self.data / "picker" / "bin" / "sneck-pick"
        self.assertEqual(entry["type"], "command")
        self.assertEqual(entry["command"], str(copy))
        self.assertEqual(entry["args"], [
            "hook", "--agent", "claude-code", "--data", str(self.data),
        ])
        self.assertEqual(entry["timeout"], 5)
        self.assertTrue(copy.is_file())
        self.assertEqual(stat.S_IMODE(copy.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.claude_settings().stat().st_mode), 0o600)
        backup = self.data / "picker-backups" / (applied["backup_id"] + ".json")
        self.assertTrue(backup.is_file())
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        # The settings point at the stable copy, never the source environment path.
        self.assertNotIn(str(self.source), self.claude_settings().read_text(encoding="utf-8"))

        before = self.claude_settings().read_bytes()
        second = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.assertEqual(second["status"], "no-op")
        noop = self.json_cli("picker", "install", "--agent", "claude-code", "--plan", second["plan"])
        self.assertEqual(noop["status"], "no-op")
        self.assertEqual(self.claude_settings().read_bytes(), before)
        stale = self.run_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"], code=1
        )
        self.assertIn("stale", stale.stderr.lower())
        self.assertNotIn("Traceback", stale.stderr)
        self.assertEqual(self.claude_settings().read_bytes(), before)

    def test_codex_install_command_and_timeout(self):
        preview = self.json_cli("picker", "preview", "--agent", "codex")
        text = self.run_cli("picker", "preview", "--agent", "codex").stdout
        self.assertIn("/hooks", text)
        applied = self.json_cli("picker", "install", "--agent", "codex", "--plan", preview["plan"])
        self.assertEqual(applied["status"], "applied")
        settings = json.loads(self.codex_settings().read_text(encoding="utf-8"))
        entry = settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(entry["timeout"], 5)
        copy = self.data / "picker" / "bin" / "sneck-pick"
        self.assertEqual(shlex.split(entry["command"]), [
            str(copy), "hook", "--agent", "codex", "--data", str(self.data),
        ])

    def test_existing_hooks_and_formatting_are_preserved_and_remove_restores(self):
        original = (
            '{\n'
            '  "model": "keep",\n'
            '  "hooks": {\n'
            '    "Stop": [\n'
            '      {\n'
            '        "hooks": [\n'
            '          {\n'
            '            "type": "command",\n'
            '            "command": "/bin/stop"\n'
            '          }\n'
            '        ]\n'
            '      }\n'
            '    ],\n'
            '    "UserPromptSubmit": [\n'
            '      {\n'
            '        "hooks": [\n'
            '          {\n'
            '            "type": "command",\n'
            '            "command": "/bin/other",\n'
            '            "timeout": 10\n'
            '          }\n'
            '        ]\n'
            '      }\n'
            '    ]\n'
            '  }\n'
            '}\n'
        )
        path = self.claude_settings()
        path.write_text(original, encoding="utf-8")
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.assertFalse(preview["diff_suppressed"])
        self.assertIn(str(self.data / "picker" / "bin" / "sneck-pick"), preview["diff"])
        self.assertNotIn("/bin/other", preview["diff"])
        self.assertNotIn('"model": "keep"', preview["diff"])
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["model"], "keep")
        groups = data["hooks"]["UserPromptSubmit"]
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["hooks"][0]["command"], "/bin/other")
        self.assertEqual(groups[1]["hooks"][0]["timeout"], 5)
        removed = self.json_cli("picker", "remove", "--agent", "claude-code")
        self.assertEqual(removed["status"], "removed")
        self.assertEqual(path.read_text(encoding="utf-8"), original)
        self.assertIn(str(self.data / "picker"), removed["data_note"])

    def test_remove_after_user_edits_only_removes_sneck_entry(self):
        path = self.claude_settings()
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        data = json.loads(path.read_text(encoding="utf-8"))
        data["added_later"] = {"keep": True}
        group = data["hooks"]["UserPromptSubmit"][0]
        group["hooks"].append({"type": "command", "command": "/bin/user-added", "timeout": 9})
        data["hooks"]["Stop"] = [{"hooks": [{"type": "command", "command": "/bin/stop"}]}]
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        result = self.json_cli("picker", "remove", "--agent", "claude-code")
        self.assertEqual(result["status"], "removed")
        remaining = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(remaining["added_later"], {"keep": True})
        self.assertEqual(remaining["hooks"]["Stop"][0]["hooks"][0]["command"], "/bin/stop")
        group = remaining["hooks"]["UserPromptSubmit"][0]
        self.assertEqual([h["command"] for h in group["hooks"]], ["/bin/user-added"])
        self.assertFalse((self.data / "picker" / "bin" / "sneck-pick").exists())
        self.assertEqual((self.data / "picker").exists(), True)

    def test_remove_keeps_copy_until_other_agent_no_longer_uses_it(self):
        for agent in ("claude-code", "codex"):
            preview = self.json_cli("picker", "preview", "--agent", agent)
            self.json_cli("picker", "install", "--agent", agent, "--plan", preview["plan"])
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_bytes(b"index")
        sessions = self.data / "picker" / "sessions" / "keep"
        sessions.parent.mkdir(parents=True)
        sessions.write_bytes(b"session")
        copy = self.data / "picker" / "bin" / "sneck-pick"

        first = self.json_cli("picker", "remove", "--agent", "claude-code")
        self.assertTrue(first["program_kept"])
        self.assertFalse(first["program_removed"])
        self.assertTrue(copy.is_file())
        self.assertFalse(self.claude_settings().exists())
        self.assertTrue(self.codex_settings().is_file())

        second = self.json_cli("picker", "remove", "--agent", "codex")
        self.assertTrue(second["program_removed"])
        self.assertFalse(copy.exists())
        self.assertFalse(self.codex_settings().exists())
        self.assertTrue(index.is_file())
        self.assertTrue(sessions.is_file())
        self.assertIn(str(self.data / "picker"), second["data_note"])
        text = self.run_cli("picker", "remove", "--agent", "codex").stdout
        self.assertIn(str(self.data / "picker"), text)

    def test_malformed_duplicate_comment_empty_and_unusual_settings_refuse(self):
        path = self.claude_settings()
        for raw in (
            b"",
            b"{broken",
            b'{/* comments are not json */ "hooks": {}}',
            b'{"a": 1, "a": 2}',
            b'{"hooks": []}',
        ):
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                preview = self.json_cli("picker", "preview", "--agent", "claude-code")
                self.assertEqual(preview["status"], "manual-patch")
                self.assertIn("UserPromptSubmit", "\n".join(preview["manual_add_lines"]))
                failed = self.run_cli(
                    "picker", "install", "--agent", "claude-code", "--plan", preview["plan"], code=1
                )
                self.assertNotIn("Traceback", failed.stderr)
                self.assertIn("by hand", failed.stderr)
                self.assertEqual(path.read_bytes(), raw)

    def test_edited_file_between_preview_and_install_is_stale(self):
        path = self.claude_settings()
        path.write_text('{"other": 1}\n', encoding="utf-8")
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        path.write_text('{"other": 2}\n', encoding="utf-8")
        failed = self.run_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"], code=1
        )
        self.assertIn("stale", failed.stderr.lower())
        self.assertEqual(path.read_text(encoding="utf-8"), '{"other": 2}\n')
        self.assertFalse((self.data / "picker" / "bin" / "sneck-pick").exists())
        wrong = self.run_cli(
            "picker", "install", "--agent", "claude-code", "--plan", "0" * 64, code=1
        )
        self.assertIn("stale", wrong.stderr.lower())

    def test_concurrent_install_serializes_and_leaves_one_hook(self):
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        command = [
            sys.executable, "-m", "sneck", "--data-dir", str(self.data_base),
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"], "--json",
        ]
        first = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True, env=self.env, cwd=self.project)
        second = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, env=self.env, cwd=self.project)
        outputs = [first.communicate(timeout=30), second.communicate(timeout=30)]
        codes = sorted(proc.returncode for proc in (first, second))
        self.assertEqual(codes, [0, 1], outputs)
        settings = json.loads(self.claude_settings().read_text(encoding="utf-8"))
        self.assertEqual(len(settings["hooks"]["UserPromptSubmit"]), 1)
        self.assertEqual(len(list((self.data / "picker-backups").glob("*.json"))), 1)

    def test_paths_with_spaces_and_quotes_and_symlink_and_readonly_refusals(self):
        root = self.root / "weird dir 'q'"
        root.mkdir(mode=0o700)
        root.chmod(0o700)
        home = root / "home"
        claude = root / "claude config"
        codex = root / "codex config"
        data_base = root / "data base"
        source = write_fake_program(root / "bin dir" / "sneck-pick")
        for folder in (home, claude, codex, root / "project"):
            folder.mkdir(parents=True)
        env_extra = {
            "HOME": str(home),
            "CLAUDE_CONFIG_DIR": str(claude),
            "CODEX_HOME": str(codex),
            "SNECK_DATA": str(data_base),
            "SNECK_PICK_BIN": str(source),
        }
        preview = self.json_cli("picker", "preview", "--agent", "claude-code",
                                env_extra=env_extra, data_base=data_base, cwd=root / "project")
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"],
                      env_extra=env_extra, data_base=data_base, cwd=root / "project")
        data_dir = data_base / "sneck"
        copy = data_dir / "picker" / "bin" / "sneck-pick"
        entry = json.loads((claude / "settings.json").read_text(encoding="utf-8"))[
            "hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(entry["command"], str(copy))
        self.assertEqual(entry["args"][-1], str(data_dir))
        codex_preview = self.json_cli("picker", "preview", "--agent", "codex",
                                      env_extra=env_extra, data_base=data_base, cwd=root / "project")
        self.json_cli("picker", "install", "--agent", "codex", "--plan", codex_preview["plan"],
                      env_extra=env_extra, data_base=data_base, cwd=root / "project")
        codex_entry = json.loads((codex / "hooks.json").read_text(encoding="utf-8"))[
            "hooks"]["UserPromptSubmit"][0]["hooks"][0]
        self.assertEqual(shlex.split(codex_entry["command"]), [
            str(copy), "hook", "--agent", "codex", "--data", str(data_dir),
        ])

        # Symlinked settings file.
        path = claude / "settings.json"
        victim = self.root / "victim.json"
        victim.write_text('{"other": 1}\n', encoding="utf-8")
        path.unlink()
        path.symlink_to(victim)
        failed = self.run_cli("picker", "preview", "--agent", "claude-code", code=1,
                              env_extra=env_extra, data_base=data_base, cwd=root / "project")
        self.assertNotIn("Traceback", failed.stderr)
        self.assertEqual(victim.read_text(encoding="utf-8"), '{"other": 1}\n')
        path.unlink()

        # Read-only settings file.
        path.write_text('{"other": 1}\n', encoding="utf-8")
        path.chmod(0o444)
        try:
            preview = self.json_cli("picker", "preview", "--agent", "claude-code",
                                    env_extra=env_extra, data_base=data_base, cwd=root / "project")
            failed = self.run_cli(
                "picker", "install", "--agent", "claude-code", "--plan", preview["plan"], code=1,
                env_extra=env_extra, data_base=data_base, cwd=root / "project",
            )
            self.assertIn("read-only", failed.stderr.lower())
            self.assertEqual(path.read_text(encoding="utf-8"), '{"other": 1}\n')
        finally:
            path.chmod(0o600)

    def test_status_read_only_probe_duplicate_trust_off_and_text(self):
        # No files created by status on a clean fixture.
        before = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        status = self.json_cli("picker", "status")
        after = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        self.assertEqual(before, after)
        self.assertFalse(status["agents"]["claude-code"]["installed"])
        self.assertIn("Only personal skills are covered", status["coverage"]["note"])
        self.assertFalse(status["agents"]["claude-code"]["probe"]["ran"])

        for agent in ("claude-code", "codex"):
            preview = self.json_cli("picker", "preview", "--agent", agent)
            self.json_cli("picker", "install", "--agent", agent, "--plan", preview["plan"])
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_bytes(b"\x00not json\xff")
        project_settings = self.project / ".claude" / "settings.json"
        project_settings.parent.mkdir()
        project_settings.write_text(json.dumps({
            "hooks": {"UserPromptSubmit": [{"hooks": [{
                "type": "command",
                "command": str(self.data / "picker" / "bin" / "sneck-pick"),
                "args": ["hook", "--agent", "claude-code", "--data", str(self.root / "second data")],
                "timeout": 5,
            }]}]}
        }, indent=2) + "\n", encoding="utf-8")
        config_path = self.codex_dir / "config.toml"
        codex_entry = json.loads(self.codex_settings().read_text(encoding="utf-8"))[
            "hooks"]["UserPromptSubmit"][0]["hooks"][0]
        key = f"{self.codex_settings()}:user_prompt_submit:0:0"
        from sneck.picker import _codex_trust_hash
        config_path.write_text(
            f'[hooks.state.{json.dumps(key)}]\ntrusted_hash = '
            f'{json.dumps(_codex_trust_hash(codex_entry["command"], timeout=5))}\n',
            encoding="utf-8",
        )
        trace = self.root / "trace.json"
        status = self.json_cli(
            "picker", "status",
            env_extra={
                "FAKE_TRACE": str(trace), "FAKE_INDEX_SKILLS": "74",
                "FAKE_INDEX_BUILT_SKILLS": "74", "FAKE_INDEX_TOTAL_SKILLS": "74",
                "FAKE_INDEX_BUILT_AT": "1500000000", "FAKE_INDEX_FRESH": "0",
                "FAKE_INDEX_FORMAT": "2",
            },
        )
        claude = status["agents"]["claude-code"]
        self.assertTrue(claude["installed"])
        self.assertTrue(claude["configured_path_works"])
        self.assertTrue(claude["duplicate"])
        self.assertEqual(len(claude["duplicate_entries"]), 2)
        self.assertTrue(claude["other_data_entries"])
        self.assertEqual(claude["index"]["skills"], 74)
        self.assertEqual(claude["index"]["builtSkills"], 74)
        self.assertEqual(claude["index"]["totalSkills"], 74)
        self.assertEqual(claude["index"]["formatVersion"], 2)
        self.assertEqual(claude["index"]["builtAt"], 1500000000)
        self.assertFalse(claude["index"]["fresh"])
        self.assertTrue(claude["probe"]["valid"])
        self.assertEqual(status["agents"]["codex"]["trust"]["status"], "trusted")
        self.assertFalse((self.data / "picker" / "sessions" / "probe").exists())
        traced = json.loads(trace.read_text())
        self.assertNotIn(str(self.data), traced["args"])
        self.assertEqual(status["agents"]["claude-code"]["configured_version"], __version__)

        text = self.run_cli(
            "picker", "status",
            env_extra={
                "FAKE_INDEX_SKILLS": "74", "FAKE_INDEX_BUILT_SKILLS": "74",
                "FAKE_INDEX_TOTAL_SKILLS": "74", "FAKE_INDEX_BUILT_AT": "1500000000",
                "FAKE_INDEX_FRESH": "0", "FAKE_INDEX_FORMAT": "2",
            },
        ).stdout
        self.assertIn("claude-code", text)
        self.assertIn("74 of 74 skills indexed", text)
        self.assertIn("codex", text)
        self.assertIn("personal skills", text)
        self.assertIn("trusted", text)
        self.assertIn("duplicate", text.lower())

        # Stop conditions and off switches.
        self.claude_settings().write_text(
            json.dumps({"disableAllHooks": True, "allowManagedHooksOnly": True}), encoding="utf-8"
        )
        config_path.write_text("[features]\nhooks = false\n", encoding="utf-8")
        off_file = self.data / "picker" / "off"
        off_file.write_text("off", encoding="utf-8")
        status = self.json_cli(
            "picker", "status", env_extra={"SNECK_PICK_OFF": "1"}
        )
        self.assertTrue(status["switched_off"]["off"])
        self.assertIn("SNECK_PICK_OFF=1", " ".join(status["switched_off"]["reasons"]))
        self.assertIn(str(off_file), " ".join(status["switched_off"]["reasons"]))
        self.assertEqual(
            {row["setting"] for row in status["agents"]["claude-code"]["stopped_by"]},
            {"disableAllHooks", "allowManagedHooksOnly"},
        )
        self.assertEqual(
            {row["setting"] for row in status["agents"]["codex"]["stopped_by"]},
            {"features.hooks"},
        )
        config_path.write_text("bad = [toml", encoding="utf-8")
        status = self.json_cli("picker", "status", "--agent", "codex")
        self.assertEqual(status["agents"]["codex"]["trust"]["status"], "unknown, check /hooks")

    def test_test_subcommand_argument_stdin_silence_json_and_no_session_record(self):
        result = self.json_cli("picker", "test", "deploy this", "--agent", "claude-code")
        self.assertEqual(result["pick"], "alpha")
        self.assertIsNone(result["silent_reason"])
        self.assertEqual([row["skill"] for row in result["next"]], ["beta", "gamma", "delta", "epsilon"])
        self.assertEqual(result["results"][0], {"skill": "alpha", "score": 9.25})
        self.assertIsInstance(result["results"][0]["score"], float)
        self.assertFalse(result["silent"])
        self.assertEqual(result["blocked_reasons"], [])
        self.assertFalse((self.data / "picker" / "sessions").exists())
        trace = self.root / "trace.json"
        stdin_result = self.json_cli(
            "picker", "test", "--agent", "codex", env_extra={"FAKE_TRACE": str(trace)},
            input_text="deploy via stdin",
        )
        self.assertEqual(stdin_result["pick"], "alpha")
        args = json.loads(trace.read_text())["args"]
        self.assertEqual(args[:2], ["explain", "--agent"])
        self.assertEqual(args[3:], ["--data", str(self.data)])
        self.assertFalse((self.data / "picker").exists())

        building = self.json_cli(
            "picker", "test", "deploy this", "--agent", "claude-code",
            env_extra={
                "FAKE_SILENT_REASON": "building", "FAKE_INDEX_EXISTS": "1",
                "FAKE_INDEX_BUILT_SKILLS": "3", "FAKE_INDEX_TOTAL_SKILLS": "10",
                "FAKE_INDEX_SKILLS": "10",
            },
        )
        self.assertTrue(building["silent"])
        self.assertEqual(building["silent_reason"], "building")
        self.assertEqual(building["results"], [])
        self.assertEqual(building["built_skills"], 3)
        self.assertEqual(building["total_skills"], 10)
        building_text = self.run_cli(
            "picker", "test", "deploy this", "--agent", "claude-code",
            env_extra={
                "FAKE_SILENT_REASON": "building", "FAKE_INDEX_EXISTS": "1",
                "FAKE_INDEX_BUILT_SKILLS": "3", "FAKE_INDEX_TOTAL_SKILLS": "10",
                "FAKE_INDEX_SKILLS": "10",
            },
        ).stdout
        self.assertIn(
            "It would stay silent: the skill index is still being built (3 of 10 skills built)",
            building_text,
        )
        self.assertNotIn("Skills indexed:", building_text)

        silent = self.json_cli("picker", "test", "silent prompt", "--agent", "claude-code")
        self.assertIsNone(silent["pick"])
        self.assertTrue(silent["silent"])
        self.assertEqual(silent["silent_reason"], "below_threshold")
        text = self.run_cli("picker", "test", "silent prompt", "--agent", "claude-code").stdout
        self.assertIn("stay silent", text.lower())
        self.assertIn("cut-off", text)
        self.assertIn("Next: beta (score 3.5)", text)

        blocked = self.json_cli(
            "picker", "test", "deploy this", "--agent", "claude-code",
            env_extra={"FAKE_BLOCKED": "1"},
        )
        self.assertEqual(blocked["blocked_reasons"], ["alpha is switched off in settings"])
        blocked_text = self.run_cli(
            "picker", "test", "deploy this", "--agent", "claude-code",
            env_extra={"FAKE_BLOCKED": "1"},
        ).stdout
        self.assertIn("Blocked: alpha is switched off in settings", blocked_text)
        evil = self.run_cli(
            "picker", "test", "x", "--agent", "claude-code",
            env_extra={"FAKE_EVIL_NAME": "1"},
        )
        self.assertNotIn("\x1b", evil.stdout)

    def test_test_off_switch_and_unreadable_stdin_are_worded_correctly(self):
        off = self.json_cli(
            "picker", "test", "deploy this", "--agent", "claude-code",
            env_extra={"FAKE_SILENT_REASON": "off"},
        )
        self.assertEqual(off["silent_reason"], "off")
        self.assertEqual(off["skills"], 0)
        self.assertTrue(off["silent"])
        off_text = self.run_cli(
            "picker", "test", "deploy this", "--agent", "claude-code",
            env_extra={"FAKE_SILENT_REASON": "off"},
        ).stdout
        self.assertIn("switched off", off_text)
        self.assertNotIn("Skills indexed: 0", off_text)
        self.assertNotIn("Next:", off_text)

        trace = self.root / "trace.json"
        env = self.env.copy()
        env["FAKE_TRACE"] = str(trace)
        result = subprocess.run(
            [sys.executable, "-m", "sneck", "--data-dir", str(self.data_base),
             "picker", "test", "--agent", "claude-code", "--json"],
            input=b"\xff\xfe\x00", capture_output=True, timeout=30, env=env,
            cwd=self.project,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        value = json.loads(result.stdout.decode("utf-8"))
        self.assertTrue(value["silent"])
        self.assertEqual(value["silent_reason"], "empty")
        self.assertEqual(value["silent_reason_text"], "the prompt is empty")
        traced = json.loads(trace.read_text(encoding="utf-8"))
        self.assertEqual(traced["stdin"], "")
        self.assertEqual(traced["args"][:2], ["explain", "--agent"])
        self.assertFalse((self.data / "picker").exists())

    def test_remove_keeps_user_created_empty_settings_file(self):
        path = self.claude_settings()
        path.write_text("{}\n", encoding="utf-8")
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        removed = self.json_cli("picker", "remove", "--agent", "claude-code")
        self.assertEqual(removed["status"], "removed")
        self.assertFalse(removed["settings_file_removed"])
        self.assertEqual(path.read_text(encoding="utf-8"), "{}\n")

    def test_fresh_missing_agent_settings_folder_preview_then_install(self):
        fresh = self.root / "new home" / "claude"
        env_extra = {"CLAUDE_CONFIG_DIR": str(fresh)}
        preview = self.json_cli("picker", "preview", "--agent", "claude-code", env_extra=env_extra)
        self.assertEqual(preview["status"], "will-change")
        self.assertFalse(fresh.exists())
        self.json_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"],
            env_extra=env_extra,
        )
        self.assertTrue(fresh.is_dir())
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o700)
        settings = fresh / "settings.json"
        self.assertTrue(settings.is_file())
        self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o600)

    def test_foreign_sneck_entry_reported_untouched_in_preview_and_remove(self):
        other_data = self.root / "other data"
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        foreign_group = {"hooks": [{
            "type": "command", "command": str(copy_path),
            "args": ["hook", "--agent", "claude-code", "--data", str(other_data)],
            "timeout": 5,
        }]}
        path = self.claude_settings()
        path.write_text(json.dumps({"hooks": {"UserPromptSubmit": [foreign_group]}},
                                   indent=2) + "\n", encoding="utf-8")
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.assertEqual(len(preview["foreign_entries"]), 1)
        preview_text = self.run_cli("picker", "preview", "--agent", "claude-code").stdout
        self.assertIn("untouched", preview_text.lower())
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        groups = json.loads(path.read_text(encoding="utf-8"))["hooks"]["UserPromptSubmit"]
        self.assertEqual(groups[0], foreign_group)
        self.assertEqual(len(groups), 2)
        removed = self.json_cli("picker", "remove", "--agent", "claude-code")
        self.assertEqual(len(removed["foreign_entries"]), 1)
        self.assertTrue(removed["program_kept"])
        self.assertEqual(
            json.loads(path.read_text(encoding="utf-8"))["hooks"]["UserPromptSubmit"],
            [foreign_group],
        )
        remove_text = self.run_cli("picker", "remove", "--agent", "claude-code").stdout
        self.assertIn("untouched", remove_text.lower())

    def test_status_does_not_run_project_hook_and_reports_it(self):
        marker = self.root / "executed"
        script = self.project / "sneck-pick"
        script.write_text(
            "#!/bin/sh\nprintf ran > " + shlex.quote(str(marker)) + "\n", encoding="utf-8"
        )
        script.chmod(0o700)
        codex_dir = self.project / ".codex"
        codex_dir.mkdir()
        (codex_dir / "hooks.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [{
            "hooks": [{
                "type": "command",
                "command": "./sneck-pick hook --agent codex --data /x",
                "timeout": 5,
            }]
        }]}}), encoding="utf-8")
        report = self.json_cli("picker", "status", "--agent", "codex")
        self.assertFalse(marker.exists())
        codex = report["agents"]["codex"]
        self.assertIsNone(codex["configured_path"])
        self.assertFalse(codex["probe"]["ran"])
        self.assertTrue(codex["not_run_entries"])
        self.assertEqual(codex["not_run_entries"][0]["source"], "project")
        text = self.run_cli("picker", "status", "--agent", "codex").stdout
        self.assertIn("not run", text)
        self.assertIn("project", text)
        self.assertFalse(marker.exists())

    def test_status_sanitizes_built_at_text(self):
        for agent in ("claude-code", "codex"):
            preview = self.json_cli("picker", "preview", "--agent", agent)
            self.json_cli("picker", "install", "--agent", agent, "--plan", preview["plan"])
        status_text = self.run_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={
                "FAKE_INDEX_EXISTS": "1", "FAKE_INDEX_BUILT_AT": "bad\x1b[31mtime",
                "FAKE_INDEX_SKILLS": "1",
            },
        ).stdout
        self.assertNotIn("\x1b", status_text)
        self.assertIn("bad?[31mtime", status_text)

    def test_missing_program_sentence_and_no_changes(self):
        missing = str(self.root / "no-such-sneck-pick")
        env_extra = {"SNECK_PICK_BIN": missing}
        for args in (
            ("picker", "preview", "--agent", "claude-code"),
            ("picker", "install", "--agent", "claude-code", "--plan", "0" * 64),
            ("picker", "test", "hello", "--agent", "claude-code"),
        ):
            with self.subTest(args=args):
                failed = self.run_cli(*args, code=1, env_extra=env_extra)
                self.assertIn("This install has no picker program for this system.", failed.stderr)
                self.assertNotIn("Traceback", failed.stderr)
                self.assertFalse(self.claude_settings().exists())
                self.assertFalse((self.data / "picker").exists())
        status = self.json_cli("picker", "status", env_extra=env_extra)
        self.assertFalse(status["program"]["source"]["present"])

    def test_install_runs_build_shows_result_and_handles_failure(self):
        trace = self.root / "build-trace.json"
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        result = self.run_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"],
            env_extra={"FAKE_BUILD_TRACE": str(trace)},
        )
        self.assertIn("Index built: 3 of 3 skills.", result.stdout)
        self.assertEqual(
            json.loads(trace.read_text())["args"],
            ["build", "--agent", "claude-code", "--data", str(self.data)],
        )
        self.json_cli("picker", "remove", "--agent", "claude-code")
        self.assertFalse((self.data / "picker" / "bin" / "sneck-pick").exists())
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        failed = self.run_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"], code=1,
            env_extra={
                "FAKE_BUILD_FAIL": "1", "FAKE_BUILD_FAIL_REASON": "simulated build failure",
            },
        )
        self.assertIn("simulated build failure", failed.stderr)
        self.assertNotIn("Traceback", failed.stderr)
        self.assertFalse(self.claude_settings().exists())
        self.assertFalse((self.data / "picker" / "bin" / "sneck-pick").exists())

    def test_status_index_contract_cap_building_recovery_and_old_binary_text(self):
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        index = self.data / "picker" / "index" / "claude-code.bin"

        cap_env = {
            "FAKE_INDEX_PROBLEM": "too_many_skills",
            "FAKE_INDEX_SKILL_LIMIT": "5000",
            "FAKE_INDEX_SKILLS": "5001",
            "FAKE_INDEX_TOTAL_SKILLS": "5001",
            "FAKE_INDEX_BUILT_SKILLS": "5001",
        }
        status = self.json_cli(
            "picker", "status", "--agent", "claude-code", env_extra=cap_env,
        )
        cap = status["agents"]["claude-code"]["index"]
        self.assertEqual(cap["problem"], "too_many_skills")
        self.assertEqual(cap["skillLimit"], 5000)
        self.assertEqual(cap["state"], "too_many_skills")
        self.assertTrue(cap["needs_build"])
        self.assertIn("too many skills", cap["summary"])
        self.assertIn("stays silent", cap["summary"])
        cap_text = self.run_cli(
            "picker", "status", "--agent", "claude-code", env_extra=cap_env,
        ).stdout
        self.assertIn("too many skills", cap_text)
        self.assertIn("5000", cap_text)
        self.assertIn("stays silent", cap_text)
        self.assertIn("sneck picker preview", cap_text)
        self.assertIn("sneck picker install", cap_text)
        self.assertIn("reduce candidate skills and retry", cap_text)

        old = self.json_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={"FAKE_INDEX_OLD": "1"},
        )["agents"]["claude-code"]["index"]
        self.assertIsNone(old["problem"])
        self.assertIsNone(old["skillLimit"])
        self.assertEqual(old["state"], "ready")
        self.assertFalse(old["needs_build"])

        building = self.json_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={
                "FAKE_INDEX_PROBLEM": "building", "FAKE_INDEX_SKILLS": "7",
                "FAKE_INDEX_TOTAL_SKILLS": "7", "FAKE_INDEX_BUILT_SKILLS": "2",
            },
        )["agents"]["claude-code"]["index"]
        self.assertEqual(building["state"], "building")
        self.assertTrue(building["needs_build"])
        self.assertIn("still being built", building["summary"])
        self.assertIn("incomplete", building["summary"])
        self.assertIn("2 of 7", building["summary"])
        building_text = self.run_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={
                "FAKE_INDEX_PROBLEM": "building", "FAKE_INDEX_SKILLS": "7",
                "FAKE_INDEX_TOTAL_SKILLS": "7", "FAKE_INDEX_BUILT_SKILLS": "2",
            },
        ).stdout
        self.assertIn("still being built", building_text)
        self.assertIn("2 of 7", building_text)
        self.assertNotIn("slow disk", building_text)

        unreadable = self.json_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={"FAKE_INDEX_INFO_BAD": "1"},
        )["agents"]["claude-code"]["index"]
        self.assertEqual(unreadable["state"], "unreadable")
        self.assertTrue(unreadable["needs_build"])
        self.assertIn("sneck picker preview", unreadable["advice"])
        unreadable_text = self.run_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={"FAKE_INDEX_INFO_BAD": "1"},
        ).stdout
        self.assertIn("Index advice:", unreadable_text)
        self.assertIn("sneck picker preview", unreadable_text)

        index.unlink()
        missing = self.json_cli(
            "picker", "status", "--agent", "claude-code",
        )["agents"]["claude-code"]["index"]
        self.assertEqual(missing["state"], "missing")
        self.assertTrue(missing["needs_build"])
        missing_text = self.run_cli(
            "picker", "status", "--agent", "claude-code",
        ).stdout
        self.assertIn("Index: not built", missing_text)
        self.assertIn("Index status: missing", missing_text)
        self.assertIn("sneck picker install", missing_text)

        building_missing = self.json_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={"FAKE_INDEX_PROBLEM": "building"},
        )["agents"]["claude-code"]["index"]
        self.assertEqual(building_missing["state"], "building")
        self.assertTrue(building_missing["needs_build"])
        self.assertIn("incomplete", building_missing["summary"])
        self.assertIn("sneck picker preview", building_missing["advice"])

        index.write_bytes(b"fake-index")
        large = self.json_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={"FAKE_INDEX_PROBLEM": "index_too_large"},
        )["agents"]["claude-code"]["index"]
        self.assertEqual(large["state"], "index_too_large")
        self.assertIn("too large", large["summary"])
        self.assertIn("reduce candidate skills and retry", large["advice"])

    def test_test_cap_silence_retry_wording_without_hints(self):
        for reason, phrase in (
            ("too_many_skills", "limit 5000"),
            ("index_too_large", "too large"),
        ):
            with self.subTest(reason=reason):
                env_extra = {"FAKE_SILENT_REASON": reason}
                result = self.json_cli(
                    "picker", "test", "deploy this", "--agent", "claude-code",
                    env_extra=env_extra,
                )
                self.assertIsNone(result["pick"])
                self.assertTrue(result["silent"])
                self.assertEqual(result["silent_reason"], reason)
                self.assertEqual(result["results"], [])
                self.assertEqual(result["next"], [])
                self.assertIn(phrase, result["silent_reason_text"])
                self.assertIn("reduce candidate skills and retry", result["silent_reason_text"])
                text = self.run_cli(
                    "picker", "test", "deploy this", "--agent", "claude-code",
                    env_extra=env_extra,
                ).stdout
                self.assertIn("It would stay silent:", text)
                self.assertIn(phrase, text)
                self.assertIn("reduce candidate skills and retry", text)
                self.assertNotIn("Next:", text)
                self.assertNotIn("Skills indexed:", text)

    def test_preview_install_repairs_index_with_clear_output_and_rolls_back(self):
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.unlink()

        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.assertEqual(preview["status"], "will-change")
        self.assertEqual(preview["index_action"], "build")
        self.assertEqual(preview["index"]["state"], "missing")
        self.assertTrue(preview["index"]["needs_build"])
        self.assertTrue(any(
            change["operation"] == "rebuild index" for change in preview["changes"]
        ))
        preview_text = self.run_cli("picker", "preview", "--agent", "claude-code").stdout
        self.assertIn("Change: rebuild index", preview_text)
        self.assertIn("Index status: missing", preview_text)
        self.assertIn("Index advice:", preview_text)
        self.assertIn("sneck picker preview", preview_text)
        trace = self.root / "cli-repair-build.json"
        installed = self.json_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"],
            env_extra={"FAKE_BUILD_TRACE": str(trace)},
        )
        self.assertEqual(installed["status"], "applied")
        self.assertTrue(installed["index_rebuilt"])
        self.assertFalse(installed["settings_changed"])
        self.assertFalse(installed["program_changed"])
        self.assertEqual(installed["build"], {
            "builtSkills": 3, "totalSkills": 3, "complete": True,
        })
        self.assertEqual(
            json.loads(trace.read_text())["args"],
            ["build", "--agent", "claude-code", "--data", str(self.data)],
        )
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)
        self.assertTrue(index.is_file())
        fresh = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.assertEqual(fresh["status"], "no-op")
        self.assertEqual(fresh["index_action"], "none")
        noop = self.json_cli(
            "picker", "install", "--agent", "claude-code", "--plan", fresh["plan"],
        )
        self.assertEqual(noop["status"], "no-op")
        self.assertFalse(noop["index_rebuilt"])
        self.assertIsNone(noop["build"])

        index.unlink()
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        repair_text = self.run_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"],
        ).stdout
        self.assertIn("Picker index rebuilt for claude-code.", repair_text)
        self.assertIn("Index built: 3 of 3 skills.", repair_text)
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

        index.unlink()
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        failed = self.run_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"], code=1,
            env_extra={
                "FAKE_BUILD_FAIL": "1", "FAKE_BUILD_FAIL_REASON": "skill cap reached",
            },
        )
        self.assertIn("skill cap reached", failed.stderr)
        self.assertNotIn("Traceback", failed.stderr)
        self.assertFalse(index.exists())
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_preview_install_repairs_index_just_over_64_mib(self):
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        size = 64 * 1024 * 1024 + 1
        with open(index, "wb") as stream:
            stream.truncate(size)
        index.chmod(0o600)
        repair_env = {"FAKE_INDEX_CORRUPT": "1"}
        preview = self.json_cli(
            "picker", "preview", "--agent", "claude-code", env_extra=repair_env,
        )
        self.assertEqual(preview["status"], "will-change")
        self.assertEqual(preview["index_action"], "build")
        self.assertEqual(preview["index"]["size_bytes"], size)
        installed = self.json_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"],
            env_extra=repair_env,
        )
        self.assertEqual(installed["status"], "applied")
        self.assertTrue(installed["index_rebuilt"])
        self.assertFalse(installed["settings_changed"])
        self.assertFalse(installed["program_changed"])
        self.assertEqual(index.read_bytes(), b"fake-index")
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_oversized_index_cli_advises_manual_removal_and_refuses_install(self):
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        size = 128 * 1024 * 1024 + 1
        with open(index, "wb") as stream:
            stream.truncate(size)
        index.chmod(0o640)
        old_ns = 1_600_000_000_123_456_789
        os.utime(index, ns=(old_ns, old_ns))
        old_ino = index.stat().st_ino
        env_extra = {"FAKE_INDEX_PROBLEM": "index_too_large"}
        status = self.json_cli(
            "picker", "status", "--agent", "claude-code", env_extra=env_extra,
        )
        status_index = status["agents"]["claude-code"]["index"]
        self.assertEqual(status_index["state"], "index_too_large")
        self.assertEqual(status_index["size_bytes"], size)
        self.assertIn("128 MiB", status_index["summary"])
        self.assertIn("Remove the derived index file", status_index["advice"])
        status_text = self.run_cli(
            "picker", "status", "--agent", "claude-code", env_extra=env_extra,
        ).stdout
        self.assertIn("128 MiB", status_text)
        self.assertIn("Index advice:", status_text)
        self.assertIn("Remove the derived index file", status_text)

        preview = self.json_cli(
            "picker", "preview", "--agent", "claude-code", env_extra=env_extra,
        )
        self.assertEqual(preview["status"], "manual-index")
        self.assertEqual(preview["index_action"], "manual")
        self.assertTrue(any(
            change["operation"] == "remove oversized index by hand"
            for change in preview["changes"]
        ))
        preview_text = self.run_cli(
            "picker", "preview", "--agent", "claude-code", env_extra=env_extra,
        ).stdout
        self.assertIn("Status: manual-index", preview_text)
        self.assertIn("Change: remove oversized index by hand", preview_text)
        self.assertIn("Index advice:", preview_text)
        self.assertIn("Remove the derived index file", preview_text)
        failed = self.run_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"],
            code=1, env_extra=env_extra,
        )
        self.assertIn("Remove the derived index file", failed.stderr)
        self.assertIn("Nothing changed", failed.stderr)
        self.assertNotIn("Traceback", failed.stderr)
        info = index.stat()
        self.assertEqual(info.st_size, size)
        self.assertEqual(info.st_mtime_ns, old_ns)
        self.assertEqual(info.st_ino, old_ino)
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_stale_copy_version_reported_and_refreshed(self):
        old_source = write_fake_program(self.bin_dir / "old-pick", "0.9.0")
        preview = self.json_cli(
            "picker", "preview", "--agent", "claude-code",
            env_extra={"SNECK_PICK_BIN": str(old_source)},
        )
        self.json_cli(
            "picker", "install", "--agent", "claude-code", "--plan", preview["plan"],
            env_extra={"SNECK_PICK_BIN": str(old_source)},
        )
        same_source = self.json_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={"SNECK_PICK_BIN": str(old_source)},
        )
        self.assertEqual(same_source["program"]["source"]["version"], "0.9.0")
        self.assertEqual(same_source["program"]["copy"]["version"], "0.9.0")
        self.assertEqual(same_source["program"]["copy_relation"], "same")
        same_text = self.run_cli(
            "picker", "status", "--agent", "claude-code",
            env_extra={"SNECK_PICK_BIN": str(old_source)},
        ).stdout
        self.assertIn("same as source 0.9.0", same_text)
        status = self.json_cli("picker", "status", "--agent", "claude-code")
        self.assertEqual(status["program"]["source"]["version"], __version__)
        self.assertEqual(status["program"]["copy"]["version"], "0.9.0")
        self.assertEqual(status["program"]["copy_relation"], "older")
        self.assertEqual(status["agents"]["claude-code"]["configured_version"], "0.9.0")

        new_source = write_fake_program(self.source, __version__)
        preview = self.json_cli("picker", "preview", "--agent", "claude-code")
        self.assertEqual(preview["program"]["copy_action"], "replace")
        self.assertEqual(preview["status"], "will-change")
        result = self.json_cli("picker", "install", "--agent", "claude-code", "--plan", preview["plan"])
        self.assertEqual(result["status"], "applied")
        self.assertFalse(result["settings_changed"])
        self.assertTrue(result["program_changed"])
        status = self.json_cli("picker", "status", "--agent", "claude-code")
        self.assertEqual(status["program"]["copy"]["version"], __version__)
        self.assertEqual(status["program"]["copy_relation"], "same")
        self.assertTrue(new_source.is_file())


if __name__ == "__main__":
    unittest.main()
