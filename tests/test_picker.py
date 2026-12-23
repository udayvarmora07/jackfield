"""Unit tests for the local skill picker installer and helpers."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import json
import os
import shlex
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import __version__, picker
from sneck.picker import PickerError


FAKE_PROGRAM = '''#!/usr/bin/env python3
import json
import os
import sys
import time
from pathlib import Path

VERSION = "__VERSION__"
args = sys.argv[1:]
if args == ["--version"]:
    print("sneck-pick " + VERSION)
    raise SystemExit(0)
if args and args[0] == "explain":
    prompt = sys.stdin.read()
    if os.environ.get("FAKE_TRACE"):
        Path(os.environ["FAKE_TRACE"]).write_text(json.dumps({"args": args, "stdin": prompt}))
    if os.environ.get("FAKE_EXPLAIN_BAD"):
        print("not json")
        raise SystemExit(0)
    if os.environ.get("FAKE_EXPLAIN_OLD"):
        payload = {"pick": "alpha", "ranked": [{"name": "alpha", "score": 9}], "skills": 1}
    elif os.environ.get("FAKE_EVIL_NAME"):
        payload = {
            "pick": "evil\\x1b[31m",
            "silentReason": None,
            "results": [{"skill": "evil\\x1b[31m", "score": 9.25}],
            "skills": 1,
            "blockedReasons": ["evil\\x1b[31m blocked"],
        }
    elif not prompt.strip():
        payload = {
            "pick": None,
            "silentReason": "empty",
            "results": [],
            "skills": 2,
            "blockedReasons": [],
        }
    elif "silent" in prompt or os.environ.get("FAKE_SILENT_REASON"):
        reason = os.environ.get("FAKE_SILENT_REASON", "below_threshold")
        cap = reason in ("off", "building", "too_many_skills", "index_too_large")
        if reason == "building":
            skills = int(os.environ.get("FAKE_INDEX_TOTAL_SKILLS", "5"))
        elif reason == "off":
            skills = 0
        elif reason == "too_many_skills":
            skills = int(os.environ.get("FAKE_CAP_SKILLS", "5001"))
        elif reason == "index_too_large":
            skills = 0
        else:
            skills = 2
        payload = {
            "pick": None,
            "silentReason": reason,
            "results": [] if cap else [{"skill": "beta", "score": 3.5}],
            "skills": skills,
            "blockedReasons": [],
        }
    else:
        payload = {
            "pick": "alpha",
            "silentReason": None,
            "results": [
                {"skill": "alpha", "score": 9.25},
                {"skill": "beta", "score": 7.5},
                {"skill": "gamma", "score": 5.75},
                {"skill": "delta", "score": 3.25},
                {"skill": "epsilon", "score": 2.0},
                {"skill": "zeta", "score": 1.0},
            ],
            "skills": 6,
            "blockedReasons": [],
        }
        if os.environ.get("FAKE_BLOCKED"):
            payload["blockedReasons"] = ["alpha is switched off in settings"]
    print(json.dumps(payload))
    raise SystemExit(0)
if args and args[0] == "index-info":
    agent = args[args.index("--agent") + 1]
    data = Path(args[args.index("--data") + 1])
    if os.environ.get("FAKE_INDEX_INFO_BAD"):
        print("not json")
        raise SystemExit(0)
    path = data / "picker" / "index" / (agent + ".bin")
    default_exists = "1" if path.is_file() else "0"
    exists = os.environ.get("FAKE_INDEX_EXISTS", default_exists) == "1"
    if os.environ.get("FAKE_INDEX_CORRUPT"):
        payload = {
            "exists": exists,
            "formatVersion": None,
            "skills": None,
            "builtSkills": None,
            "totalSkills": None,
            "builtAt": None,
            "fresh": None,
        }
    else:
        raw_built = os.environ.get("FAKE_INDEX_BUILT_AT", "1700000000")
        built_at = int(raw_built) if raw_built.lstrip("-").isdigit() else raw_built
        skills = int(os.environ.get("FAKE_INDEX_SKILLS", "4")) if exists else None
        total = int(os.environ.get("FAKE_INDEX_TOTAL_SKILLS", str(skills))) if exists else None
        built = int(os.environ.get("FAKE_INDEX_BUILT_SKILLS", str(total))) if exists else None
        payload = {
            "exists": exists,
            "formatVersion": int(os.environ.get("FAKE_INDEX_FORMAT", "1")) if exists else None,
            "skills": skills,
            "builtSkills": built,
            "totalSkills": total,
            "builtAt": built_at if exists else None,
            "fresh": (os.environ.get("FAKE_INDEX_FRESH", "1") == "1") if exists else None,
        }
    if os.environ.get("FAKE_INDEX_OLD") != "1":
        payload["problem"] = os.environ.get("FAKE_INDEX_PROBLEM") or None
        payload["skillLimit"] = int(os.environ.get("FAKE_INDEX_SKILL_LIMIT", "5000"))
    print(json.dumps(payload))
    raise SystemExit(0)
if args and args[0] == "build":
    agent = args[args.index("--agent") + 1]
    data = Path(args[args.index("--data") + 1])
    if os.environ.get("FAKE_BUILD_TRACE"):
        Path(os.environ["FAKE_BUILD_TRACE"]).write_text(json.dumps({"args": args}))
    delay = os.environ.get("FAKE_BUILD_SLEEP")
    if delay:
        time.sleep(float(delay))
    if os.environ.get("FAKE_BUILD_FAIL"):
        print(os.environ.get("FAKE_BUILD_FAIL_REASON", "simulated build failure"), file=sys.stderr)
        raise SystemExit(1)
    if os.environ.get("FAKE_BUILD_BAD"):
        print("not json")
        raise SystemExit(0)
    built = int(os.environ.get("FAKE_BUILD_BUILT", "3"))
    total = int(os.environ.get("FAKE_BUILD_TOTAL", "3"))
    complete = os.environ.get("FAKE_BUILD_COMPLETE", "1") == "1"
    if os.environ.get("FAKE_BUILD_NO_INDEX", "0") != "1":
        index_path = data / "picker" / "index" / (agent + ".bin")
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_bytes(b"fake-index")
    print(json.dumps({"builtSkills": built, "totalSkills": total, "complete": complete}))
    raise SystemExit(0)
if args and args[0] == "hook":
    data = Path(args[args.index("--data") + 1])
    raw = sys.stdin.read()
    if os.environ.get("FAKE_TRACE"):
        Path(os.environ["FAKE_TRACE"]).write_text(json.dumps({"args": args, "stdin": raw}))
    if os.environ.get("FAKE_HOOK_BAD"):
        print("plain text")
        raise SystemExit(0)
    if os.environ.get("FAKE_HOOK_NONZERO"):
        raise SystemExit(1)
    if os.environ.get("FAKE_HOOK_STDERR"):
        sys.stderr.write("noise")
    (data / "picker" / "sessions").mkdir(parents=True, exist_ok=True)
    (data / "picker" / "sessions" / "probe").write_text("temporary record")
    if os.environ.get("FAKE_HOOK_SILENT"):
        raise SystemExit(0)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "probe"}}))
    raise SystemExit(0)
print("unexpected args", file=sys.stderr)
raise SystemExit(2)
'''


def fake_program_text(version=__version__):
    return FAKE_PROGRAM.replace("__VERSION__", version)


def write_fake_program(path, version=__version__):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(fake_program_text(version), encoding="utf-8")
    path.chmod(0o700)
    return path


@unittest.skipUnless(os.name == "posix", "fake picker program uses a POSIX shebang")
class PickerUnitTests(unittest.TestCase):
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
        for folder in (self.home, self.claude_dir, self.codex_dir, self.project):
            folder.mkdir(parents=True)
        self.source = write_fake_program(self.root / "bin" / "sneck-pick")
        self.saved_env = {key: os.environ.get(key) for key in (
            "HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "SNECK_PICK_BIN", "SNECK_PICK_OFF",
            "SNECK_DATA", "FAKE_TRACE",
            "FAKE_EXPLAIN_BAD", "FAKE_EXPLAIN_OLD", "FAKE_EVIL_NAME", "FAKE_HOOK_BAD",
            "FAKE_HOOK_NONZERO", "FAKE_HOOK_SILENT", "FAKE_HOOK_STDERR", "FAKE_BLOCKED",
            "FAKE_SILENT_REASON", "FAKE_INDEX_INFO_BAD", "FAKE_INDEX_EXISTS",
            "FAKE_INDEX_FORMAT", "FAKE_INDEX_SKILLS", "FAKE_INDEX_BUILT_AT", "FAKE_INDEX_FRESH",
            "FAKE_INDEX_BUILT_SKILLS", "FAKE_INDEX_TOTAL_SKILLS", "FAKE_BUILD_TRACE",
            "FAKE_BUILD_SLEEP", "FAKE_BUILD_FAIL", "FAKE_BUILD_FAIL_REASON", "FAKE_BUILD_BAD",
            "FAKE_BUILD_BUILT", "FAKE_BUILD_TOTAL", "FAKE_BUILD_COMPLETE", "FAKE_BUILD_NO_INDEX",
            "FAKE_INDEX_PROBLEM", "FAKE_INDEX_SKILL_LIMIT", "FAKE_INDEX_OLD",
            "FAKE_INDEX_CORRUPT", "FAKE_CAP_SKILLS",
        )}
        for key in self.saved_env:
            os.environ.pop(key, None)
        os.environ.update({
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.claude_dir),
            "CODEX_HOME": str(self.codex_dir),
            "SNECK_PICK_BIN": str(self.source),
            "SNECK_DATA": str(self.data_base),
        })
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def claude_settings(self):
        return self.claude_dir / "settings.json"

    def codex_settings(self):
        return self.codex_dir / "hooks.json"

    def test_codex_shell_command_quotes_posix_and_windows_and_refuses_unsafe_windows(self):
        posix = picker._codex_shell_command(
            Path("/tmp/a b/sneck-pick"), "codex", Path("/tmp/da ta 'q'"), windows=False
        )
        self.assertEqual(shlex.split(posix), [
            "/tmp/a b/sneck-pick", "hook", "--agent", "codex", "--data", "/tmp/da ta 'q'",
        ])
        windows = picker._codex_shell_command(
            Path(r"C:\Program Files\Sneck\sneck-pick.exe"), "codex",
            Path(r"C:\Users\me\Data & More"), windows=True,
        )
        self.assertEqual(
            windows,
            '"C:\\Program Files\\Sneck\\sneck-pick.exe" hook --agent codex '
            '--data "C:\\Users\\me\\Data & More"',
        )
        for bad in (r"C:\data%TEMP%", 'C:\\a"b', "C:\\a\nb", "C:\\a!b"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(PickerError, "quoted safely"):
                    picker._codex_shell_command(
                        Path(r"C:\Sneck\sneck-pick.exe"), "codex", Path(bad), windows=True
                    )

    def test_codex_trust_hash_matches_codex_source_algorithm(self):
        digest = picker._codex_trust_hash(
            "/data/picker/bin/sneck-pick hook --agent codex --data /data", timeout=5
        )
        self.assertEqual(
            digest,
            "sha256:01fa6af323f426a4043f095d2b6abb77e5823fed752ceb969c4b52a493b7de5e",
        )

    def test_program_resolution_order_and_override(self):
        scripts = self.root / "scripts"
        exe = self.root / "exe"
        argv_dir = self.root / "argv"
        write_fake_program(scripts / "sneck-pick", "1.0.0")
        write_fake_program(exe / "sneck-pick", "2.0.0")
        write_fake_program(argv_dir / "sneck-pick", "3.0.0")
        os.environ.pop("SNECK_PICK_BIN")
        with mock.patch("sneck.picker.sysconfig.get_path", return_value=str(scripts)), \
                mock.patch("sneck.picker.sys.executable", str(exe / "python")), \
                mock.patch("sneck.picker.sys.argv", [str(argv_dir / "sneck")]):
            found = picker.resolve_program(windows=False)
            self.assertEqual(found["version"], "1.0.0")
            (scripts / "sneck-pick").unlink()
            found = picker.resolve_program(windows=False)
            self.assertEqual(found["version"], "2.0.0")
            (exe / "sneck-pick").unlink()
            found = picker.resolve_program(windows=False)
            self.assertEqual(found["version"], "3.0.0")
        os.environ["SNECK_PICK_BIN"] = str(self.root / "missing")
        self.assertFalse(picker.resolve_program(windows=False)["present"])

    def test_preview_suppresses_compact_unrelated_settings_and_preserves_them(self):
        path = self.claude_settings()
        secret = "unrelated-secret-9421"
        path.write_text(json.dumps({"credential": secret, "hooks": {}}), encoding="utf-8")
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["status"], "will-change")
        self.assertTrue(preview["diff_suppressed"])
        self.assertEqual(preview["diff"], "")
        self.assertNotIn(secret, json.dumps(preview))
        applied = picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertEqual(applied["status"], "applied")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["credential"], secret)
        self.assertEqual(data["hooks"]["UserPromptSubmit"][0]["hooks"][0]["timeout"], 5)

    def test_preview_and_install_on_crlf_file_preserve_bytes_after_remove(self):
        path = self.claude_settings()
        original = b'{\r\n  "other": 1\r\n}\r\n'
        path.write_bytes(original)
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["status"], "will-change")
        picker.install_picker("claude-code", preview["plan"], self.data)
        raw = path.read_bytes()
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
        self.assertEqual(json.loads(raw.decode("utf-8"))["other"], 1)
        removed = picker.remove_picker("claude-code", self.data)
        self.assertEqual(removed["status"], "removed")
        self.assertEqual(path.read_bytes(), original)

    def test_malformed_unusual_and_empty_settings_become_manual_patch(self):
        path = self.claude_settings()
        cases = (
            b"",
            b"{not json",
            b'{/* comment */ "hooks": {}}',
            b'{"a": 1, "a": 2}',
            b'{"hooks": []}',
            b'{"hooks": {"UserPromptSubmit": "bad"}}',
            b'{"hooks": {"UserPromptSubmit": [42]}}',
            b'{"hooks": {"UserPromptSubmit": [{"hooks": "bad"}]}}',
        )
        for raw in cases:
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                preview = picker.preview_picker("claude-code", self.data)
                self.assertEqual(preview["status"], "manual-patch")
                text = "\n".join(preview["manual_add_lines"])
                self.assertIn("UserPromptSubmit", text)
                self.assertIn(str(self.data / "picker" / "bin" / "sneck-pick"), text)
                with self.assertRaisesRegex(PickerError, "Add this entry|Add these lines|by hand"):
                    picker.install_picker("claude-code", preview["plan"], self.data)
                self.assertEqual(path.read_bytes(), raw)
                self.assertFalse(self.data.exists())

    def test_status_never_executes_project_or_foreign_hooks(self):
        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.project)
        marker = self.root / "executed"
        script_body = "#!/bin/sh\nprintf ran > " + shlex.quote(str(marker)) + "\n"
        project_script = self.project / "sneck-pick"
        project_script.write_text(script_body, encoding="utf-8")
        project_script.chmod(0o700)
        cod_dir = self.project / ".codex"
        cod_dir.mkdir()
        (cod_dir / "hooks.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [{
            "hooks": [{
                "type": "command",
                "command": "./sneck-pick hook --agent codex --data /x",
                "timeout": 5,
            }]
        }]}}), encoding="utf-8")
        foreign_dir = self.root / "foreign"
        foreign_dir.mkdir()
        foreign = foreign_dir / "sneck-pick"
        foreign.write_text(script_body, encoding="utf-8")
        foreign.chmod(0o700)
        self.claude_settings().write_text(json.dumps({"hooks": {"UserPromptSubmit": [{
            "hooks": [{
                "type": "command", "command": str(foreign),
                "args": ["hook", "--agent", "claude-code", "--data", str(self.data)],
                "timeout": 5,
            }]
        }]}}, indent=2) + "\n", encoding="utf-8")

        report = picker.status_picker(self.data)
        self.assertFalse(marker.exists())
        codex = report["agents"]["codex"]
        self.assertIsNone(codex["configured_path"])
        self.assertFalse(codex["probe"]["ran"])
        self.assertTrue(any(
            row["source"] == "project" and row["path"] == "./sneck-pick"
            for row in codex["not_run_entries"]
        ))
        claude = report["agents"]["claude-code"]
        self.assertIsNone(claude["configured_path"])
        self.assertFalse(claude["probe"]["ran"])
        self.assertTrue(any(
            row["source"] == "user" and row["path"] == str(foreign)
            for row in claude["not_run_entries"]
        ))
        self.assertEqual(picker.test_picker("claude-code", "x", self.data)["pick"], "alpha")
        self.assertFalse(marker.exists())

        record = {
            "path": str(self.root / "bad%TEMP%" / "sneck-pick.exe"),
            "entry": {"type": "command", "command": "x"},
        }
        argv, reason = picker._probe_argv("codex", record, str(self.root / "tmpdata"), True)
        self.assertIsNone(argv)
        self.assertIn("quoted safely", reason)

    def test_preview_windows_refuses_unquotable_codex_path_before_any_change(self):
        bad_data = self.root / "data%temp"
        with self.assertRaisesRegex(PickerError, "quoted safely"):
            picker.preview_picker("codex", bad_data, windows=True)
        self.assertFalse(bad_data.exists())
        self.assertFalse(self.codex_settings().exists())

    def test_remove_without_hook_creates_nothing(self):
        result = picker.remove_picker("claude-code", self.data)
        self.assertEqual(result["status"], "no-op")
        self.assertFalse(self.data.exists())

    def test_unusual_remove_refuses_and_keeps_file(self):
        path = self.claude_settings()
        raw = b'{"hooks": []}'
        path.write_bytes(raw)
        with self.assertRaisesRegex(PickerError, "by hand|strict JSON"):
            picker.remove_picker("claude-code", self.data)
        self.assertEqual(path.read_bytes(), raw)

    def test_symlinked_settings_and_parent_are_refused(self):
        victim = self.root / "victim.json"
        victim.write_text('{"other": 1}\n', encoding="utf-8")
        path = self.claude_settings()
        path.symlink_to(victim)
        with self.assertRaisesRegex(PickerError, "symbolic link|unsafe|unavailable"):
            picker.preview_picker("claude-code", self.data)
        path.unlink()
        real_dir = self.claude_dir
        link_dir = self.root / "linked-claude"
        link_dir.symlink_to(real_dir, target_is_directory=True)
        os.environ["CLAUDE_CONFIG_DIR"] = str(link_dir)
        with self.assertRaises(PickerError):
            picker.preview_picker("claude-code", self.data)
        self.assertEqual(victim.read_text(encoding="utf-8"), '{"other": 1}\n')

    def test_read_only_settings_preview_works_and_install_refuses_before_copy(self):
        path = self.claude_settings()
        path.write_text('{"other": 1}\n', encoding="utf-8")
        path.chmod(0o444)
        try:
            preview = picker.preview_picker("claude-code", self.data)
            self.assertEqual(preview["status"], "will-change")
            self.assertTrue(preview.get("warnings"))
            with self.assertRaisesRegex(PickerError, "read-only|not writable"):
                picker.install_picker("claude-code", preview["plan"], self.data)
            self.assertEqual(path.read_text(encoding="utf-8"), '{"other": 1}\n')
            self.assertFalse((self.data / "picker" / "bin" / "sneck-pick").exists())
        finally:
            path.chmod(0o600)

    def test_unwritable_data_picker_refuses_install(self):
        picker_dir = self.data / "picker"
        picker_dir.mkdir(parents=True, mode=0o700)
        self.data.chmod(0o700)
        picker_dir.chmod(0o555)
        try:
            preview = picker.preview_picker("claude-code", self.data)
            with self.assertRaisesRegex(PickerError, "not writable"):
                picker.install_picker("claude-code", preview["plan"], self.data)
            self.assertFalse(self.claude_settings().exists())
            self.assertFalse((picker_dir / "bin").exists())
        finally:
            picker_dir.chmod(0o700)

    def test_copy_rolls_back_when_settings_write_fails(self):
        old_copy = self.data / "picker" / "bin" / "sneck-pick"
        write_fake_program(old_copy, "0.1.0")
        old_bytes = old_copy.read_bytes()
        source_v2 = write_fake_program(self.root / "bin-v2" / "sneck-pick", "2.0.0")
        os.environ["SNECK_PICK_BIN"] = str(source_v2)
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["program"]["copy_action"], "replace")
        with mock.patch.object(picker, "_write_settings", side_effect=PickerError("simulated write failure")):
            with self.assertRaisesRegex(PickerError, "simulated write failure"):
                picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertEqual(old_copy.read_bytes(), old_bytes)
        self.assertFalse(self.claude_settings().exists())
        # No previous copy: rollback removes the new copy.
        old_copy.unlink()
        old_copy.parent.rmdir()
        preview = picker.preview_picker("claude-code", self.data)
        with mock.patch.object(picker, "_write_settings", side_effect=PickerError("simulated write failure")):
            with self.assertRaises(PickerError):
                picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertFalse(old_copy.exists())

    def test_deeply_nested_value_scan_is_iterative_and_fail_closed(self):
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        target = picker._same_path_key(copy_path)
        nested = "leaf"
        for _ in range(800):
            nested = {"n": nested}
        self.assertFalse(picker._value_references_path(nested, target))
        nested = str(copy_path)
        for _ in range(800):
            nested = {"n": nested}
        self.assertTrue(picker._value_references_path(nested, target))

        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.project)
        project_settings = self.project / ".claude" / "settings.json"
        project_settings.parent.mkdir()
        deep_text = '{"deep":' + '{"n":' * 800 + "0" + "}" * 800 + "}"
        project_settings.write_text(deep_text, encoding="utf-8")
        self.assertFalse(picker._settings_reference_copy("claude-code", None, target))
        deep_ref = '{"deep":' + '{"n":' * 800 + json.dumps(str(copy_path)) + "}" * 800 + "}"
        project_settings.write_text(deep_ref, encoding="utf-8")
        self.assertTrue(picker._settings_reference_copy("claude-code", None, target))

    def test_backup_retention_keeps_last_ten_per_agent_and_preview_explains(self):
        self.data.mkdir(parents=True, mode=0o700)
        self.data.chmod(0o700)
        for index in range(12):
            path = self.claude_dir / f"settings-{index}.json"
            after = f'{{"n": {index}}}\n'.encode()
            picker._write_settings(
                path, "claude-code", self.data, None, after, None,
                picker.native._digest(after),
            )
        last_hash = picker.native._digest(b'{"n": 11}\n')
        codex_path = self.codex_settings()
        codex_after = b'{"codex": 1}\n'
        picker._write_settings(
            codex_path, "codex", self.data, None, codex_after, None,
            picker.native._digest(codex_after),
        )
        receipts = [
            json.loads(item.read_text())
            for item in (self.data / "picker-backups").glob("*.json")
        ]
        claude_receipts = [item for item in receipts if item["agent"] == "claude-code"]
        self.assertEqual(len(claude_receipts), 10)
        self.assertIn(last_hash, {item.get("post_hash") for item in claude_receipts})
        self.assertEqual(len([item for item in receipts if item["agent"] == "codex"]), 1)
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["storage"]["backup_retention"], 10)
        self.assertIn("old settings", preview["storage"]["backups_note"])
        self.assertIn("secrets", preview["storage"]["backups_note"])

    def test_claude_managed_paths_windows_and_dropin_merge(self):
        folder = self.root / "Program Files" / "ClaudeCode"
        folder.mkdir(parents=True)
        (folder / "managed-settings.json").write_text(json.dumps({
            "strictPluginOnlyCustomization": ["hooks"], "disableAllHooks": False,
            "model": "sonnet",
            "sandbox": {
                "network": {"allowedDomains": ["a"], "x": 1},
                "filesystem": {"allowRead": ["r1"]},
            },
        }), encoding="utf-8")
        dropin = folder / "managed-settings.d"
        dropin.mkdir()
        (dropin / "20-b.json").write_text(json.dumps({
            "allowManagedHooksOnly": True,
            "strictPluginOnlyCustomization": ["skills"],
        }), encoding="utf-8")
        (dropin / "10-a.json").write_text(json.dumps({
            "disableAllHooks": True, "model": "opus",
            "sandbox": {
                "network": {"allowedDomains": ["b", "a"], "y": 2},
                "filesystem": {"allowRead": ["r2", "r1"]},
            },
        }), encoding="utf-8")
        (dropin / ".hidden.json").write_text(json.dumps({
            "disableAllHooks": False, "strictPluginOnlyCustomization": True,
        }), encoding="utf-8")
        (dropin / "ignored.txt").write_text("{}", encoding="utf-8")
        (dropin / "sub.json").mkdir()
        old_program_files = os.environ.get("ProgramFiles")
        os.environ["ProgramFiles"] = str(self.root / "Program Files")
        try:
            paths = picker._claude_managed_paths(windows=True)
            self.assertEqual(
                [path.name for path in paths],
                ["managed-settings.json", "10-a.json", "20-b.json"],
            )
            merged = picker._read_claude_managed_settings(windows=True)
            self.assertTrue(merged["disableAllHooks"])
            self.assertTrue(merged["allowManagedHooksOnly"])
            self.assertEqual(merged["strictPluginOnlyCustomization"], ["hooks", "skills"])
            self.assertEqual(merged["model"], "opus")
            self.assertEqual(
                merged["sandbox"]["network"]["allowedDomains"], ["a", "b"],
            )
            self.assertEqual(merged["sandbox"]["network"]["x"], 1)
            self.assertEqual(merged["sandbox"]["network"]["y"], 2)
            self.assertEqual(
                merged["sandbox"]["filesystem"]["allowRead"], ["r1", "r2"],
            )
            os.environ.pop("ProgramFiles", None)
            default = picker._claude_managed_dir(windows=True)
            self.assertIn("Program Files", str(default))
            self.assertIn("ClaudeCode", str(default))
            self.assertNotIn("ProgramData", str(default))
            self.assertEqual(picker._claude_managed_paths(windows=True)[0].name,
                             "managed-settings.json")
        finally:
            if old_program_files is None:
                os.environ.pop("ProgramFiles", None)
            else:
                os.environ["ProgramFiles"] = old_program_files
        other = self.root / "other-program-files" / "ClaudeCode"
        other.mkdir(parents=True)
        (other / "managed-settings.json").write_text(
            json.dumps({"disableAllHooks": True}), encoding="utf-8"
        )
        with mock.patch.object(picker, "_claude_managed_dir", return_value=other):
            rows = picker._stopped_by("claude-code", self.claude_settings(), {})
        self.assertIn("disableAllHooks", {row["setting"] for row in rows})

    def test_index_info_optional_contract_cap_and_old_binary(self):
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.parent.mkdir(parents=True, mode=0o700)
        self.data.chmod(0o700)
        index.write_bytes(b"fake-index")
        os.environ["FAKE_INDEX_OLD"] = "1"
        report = picker.status_picker(self.data, "claude-code")
        old = report["agents"]["claude-code"]["index"]
        self.assertIsNone(old["problem"])
        self.assertIsNone(old["skillLimit"])
        self.assertTrue(old["readable"])
        self.assertFalse(old["needs_build"])

        os.environ.pop("FAKE_INDEX_OLD")
        os.environ.update({
            "FAKE_INDEX_PROBLEM": "too_many_skills",
            "FAKE_INDEX_SKILL_LIMIT": "5000",
            "FAKE_INDEX_SKILLS": "5001",
            "FAKE_INDEX_TOTAL_SKILLS": "5001",
            "FAKE_INDEX_BUILT_SKILLS": "5001",
        })
        report = picker.status_picker(self.data, "claude-code")
        current = report["agents"]["claude-code"]["index"]
        self.assertEqual(current["problem"], "too_many_skills")
        self.assertEqual(current["skillLimit"], 5000)
        self.assertEqual(current["state"], "too_many_skills")
        self.assertTrue(current["needs_build"])
        self.assertIn("too many skills", current["summary"])
        self.assertIn("5000", current["summary"])
        self.assertIn("stays silent", current["summary"])
        self.assertIn("reduce candidate skills and retry", current["advice"])
        self.assertIn("sneck picker preview", current["advice"])
        self.assertIn("sneck picker install", current["advice"])

        os.environ["FAKE_INDEX_PROBLEM"] = "weird\x1b[31m problem"
        report = picker.status_picker(self.data, "claude-code")
        current = report["agents"]["claude-code"]["index"]
        self.assertNotIn("\x1b", current["problem"])
        self.assertNotIn("\x1b", current["summary"])
        self.assertNotIn("\x1b", current["advice"])

        base = {
            "exists": True, "formatVersion": 1, "skills": 1,
            "builtSkills": 1, "totalSkills": 1, "builtAt": 1, "fresh": True,
        }
        self.assertTrue(picker._valid_index_info(base))
        self.assertTrue(picker._valid_index_info({**base, "problem": None, "skillLimit": 5000}))
        self.assertTrue(picker._valid_index_info({**base, "problem": "unknown"}))
        self.assertFalse(picker._valid_index_info({**base, "problem": 1}))
        self.assertFalse(picker._valid_index_info({**base, "skillLimit": "5000"}))

    def test_status_cap_building_and_recovery_advice(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        index = self.data / "picker" / "index" / "claude-code.bin"
        self.assertTrue(index.is_file())

        index.unlink()
        report = picker.status_picker(self.data, "claude-code")["agents"]["claude-code"]
        missing = report["index"]
        self.assertEqual(missing["state"], "missing")
        self.assertTrue(missing["needs_build"])
        self.assertIn("not built", missing["summary"])
        self.assertIn("sneck picker preview", missing["advice"])
        self.assertIn("sneck picker install", missing["advice"])

        index.write_bytes(b"corrupt-index")
        os.environ["FAKE_INDEX_CORRUPT"] = "1"
        report = picker.status_picker(self.data, "claude-code")["agents"]["claude-code"]
        corrupt = report["index"]
        self.assertEqual(corrupt["state"], "corrupt")
        self.assertTrue(corrupt["needs_build"])
        self.assertIn("unreadable", corrupt["summary"])
        self.assertIn("sneck picker preview", corrupt["advice"])
        os.environ.pop("FAKE_INDEX_CORRUPT")

        os.environ["FAKE_INDEX_INFO_BAD"] = "1"
        report = picker.status_picker(self.data, "claude-code")["agents"]["claude-code"]
        unreadable = report["index"]
        self.assertEqual(unreadable["state"], "unreadable")
        self.assertTrue(unreadable["needs_build"])
        self.assertIn("sneck picker preview", unreadable["advice"])
        os.environ.pop("FAKE_INDEX_INFO_BAD")

        index.write_bytes(b"fake-index")
        os.environ.update({
            "FAKE_INDEX_BUILT_SKILLS": "1", "FAKE_INDEX_TOTAL_SKILLS": "5",
            "FAKE_INDEX_SKILLS": "5", "FAKE_INDEX_FRESH": "1",
        })
        report = picker.status_picker(self.data, "claude-code")["agents"]["claude-code"]
        partial = report["index"]
        self.assertEqual(partial["state"], "partial")
        self.assertTrue(partial["needs_build"])
        self.assertIn("1 of 5", partial["summary"])
        self.assertIn("sneck picker preview", partial["advice"])
        os.environ.update({
            "FAKE_INDEX_BUILT_SKILLS": "3", "FAKE_INDEX_TOTAL_SKILLS": "10",
            "FAKE_INDEX_SKILLS": "10", "FAKE_INDEX_PROBLEM": "building",
        })
        report = picker.status_picker(self.data, "claude-code")["agents"]["claude-code"]
        building = report["index"]
        self.assertEqual(building["state"], "building")
        self.assertTrue(building["needs_build"])
        self.assertIn("still being built", building["summary"])
        self.assertIn("incomplete", building["summary"])
        self.assertIn("3 of 10", building["summary"])
        self.assertIn("sneck picker preview", building["advice"])
        self.assertNotIn("slow disk", building["summary"])
        self.assertNotIn("slow disk", building["advice"])

        os.environ["FAKE_INDEX_PROBLEM"] = "index_too_large"
        report = picker.status_picker(self.data, "claude-code")["agents"]["claude-code"]
        large = report["index"]
        self.assertEqual(large["state"], "index_too_large")
        self.assertIn("too large", large["summary"])
        self.assertIn("stays silent", large["summary"])
        self.assertIn("reduce candidate skills and retry", large["advice"])
        for key in ("FAKE_INDEX_BUILT_SKILLS", "FAKE_INDEX_TOTAL_SKILLS",
                    "FAKE_INDEX_SKILLS", "FAKE_INDEX_FRESH", "FAKE_INDEX_PROBLEM"):
            os.environ.pop(key, None)
        os.environ.update({
            "FAKE_INDEX_SKILLS": "1", "FAKE_INDEX_TOTAL_SKILLS": "1",
            "FAKE_INDEX_BUILT_SKILLS": "1",
        })
        report = picker.status_picker(self.data, "claude-code")["agents"]["claude-code"]
        self.assertEqual(report["index"]["state"], "ready")
        self.assertIsNone(report["index"]["summary"])
        self.assertIsNone(report["index"]["advice"])

    def test_explain_cap_reasons_stay_silent_without_hints(self):
        for reason, phrase in (
            ("too_many_skills", "5000"),
            ("index_too_large", "too large"),
        ):
            with self.subTest(reason=reason):
                os.environ["FAKE_SILENT_REASON"] = reason
                result = picker.test_picker("claude-code", "deploy this", self.data)
                os.environ.pop("FAKE_SILENT_REASON")
                self.assertIsNone(result["pick"])
                self.assertTrue(result["silent"])
                self.assertEqual(result["silent_reason"], reason)
                self.assertEqual(result["results"], [])
                self.assertEqual(result["next"], [])
                self.assertIn(phrase, result["silent_reason_text"])
                self.assertIn("reduce candidate skills and retry", result["silent_reason_text"])
        with mock.patch.object(picker, "_explain", return_value={
            "pick": None,
            "silent_reason": "too_many_skills",
            "results": [{"skill": "beta", "score": 3.5}],
            "skills": 5001,
            "blocked_reasons": [],
        }):
            result = picker.test_picker("claude-code", "deploy this", self.data)
        self.assertEqual(result["results"], [])
        self.assertEqual(result["next"], [])
        self.assertEqual(result["silent_reason"], "too_many_skills")

    def test_preview_install_repairs_missing_index_and_fresh_index_noops(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.unlink()
        trace = self.root / "repair-build.json"
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["status"], "will-change")
        self.assertEqual(preview["index_action"], "build")
        self.assertTrue(preview["index"]["needs_build"])
        self.assertEqual(preview["index"]["state"], "missing")
        self.assertTrue(any(
            change["operation"] == "rebuild index"
            for change in preview["changes"]
        ))
        self.assertFalse(trace.exists())
        os.environ["FAKE_BUILD_TRACE"] = str(trace)
        installed = picker.install_picker("claude-code", preview["plan"], self.data)
        os.environ.pop("FAKE_BUILD_TRACE")
        self.assertEqual(installed["status"], "applied")
        self.assertFalse(installed["settings_changed"])
        self.assertFalse(installed["program_changed"])
        self.assertTrue(installed["index_rebuilt"])
        self.assertEqual(installed["build"], {
            "builtSkills": 3, "totalSkills": 3, "complete": True,
        })
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)
        self.assertTrue(index.is_file())
        self.assertEqual(
            json.loads(trace.read_text())["args"],
            ["build", "--agent", "claude-code", "--data", str(self.data)],
        )
        fresh = picker.preview_picker("claude-code", self.data)
        self.assertEqual(fresh["status"], "no-op")
        self.assertEqual(fresh["index_action"], "none")
        self.assertEqual(fresh["plan"], preview["plan"])
        trace2 = self.root / "no-repair-build.json"
        os.environ["FAKE_BUILD_TRACE"] = str(trace2)
        noop = picker.install_picker("claude-code", fresh["plan"], self.data)
        os.environ.pop("FAKE_BUILD_TRACE")
        self.assertEqual(noop["status"], "no-op")
        self.assertIsNone(noop["build"])
        self.assertFalse(trace2.exists())
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_preview_install_repairs_corrupt_and_partial_index(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.write_bytes(b"corrupt-index")
        os.environ["FAKE_INDEX_CORRUPT"] = "1"
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["status"], "will-change")
        self.assertEqual(preview["index_action"], "build")
        self.assertEqual(preview["index"]["state"], "corrupt")
        installed = picker.install_picker("claude-code", preview["plan"], self.data)
        os.environ.pop("FAKE_INDEX_CORRUPT")
        self.assertTrue(installed["index_rebuilt"])
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)
        self.assertEqual(picker.preview_picker("claude-code", self.data)["status"], "no-op")

        os.environ.update({
            "FAKE_INDEX_BUILT_SKILLS": "1", "FAKE_INDEX_TOTAL_SKILLS": "5",
            "FAKE_INDEX_SKILLS": "5", "FAKE_INDEX_FRESH": "1",
        })
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["status"], "will-change")
        self.assertEqual(preview["index_action"], "build")
        self.assertEqual(preview["index"]["state"], "partial")
        self.assertTrue(any(
            change["operation"] == "rebuild index"
            for change in preview["changes"]
        ))
        installed = picker.install_picker("claude-code", preview["plan"], self.data)
        for key in ("FAKE_INDEX_BUILT_SKILLS", "FAKE_INDEX_TOTAL_SKILLS",
                    "FAKE_INDEX_SKILLS", "FAKE_INDEX_FRESH"):
            os.environ.pop(key, None)
        self.assertTrue(installed["index_rebuilt"])
        self.assertFalse(installed["settings_changed"])
        self.assertFalse(installed["program_changed"])
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)
        self.assertEqual(picker.preview_picker("claude-code", self.data)["status"], "no-op")

    def test_failed_repair_build_restores_index_and_leaves_settings(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.write_bytes(b"corrupt-index")
        index.chmod(0o640)
        old_ns = 1_600_000_000_123_456_789
        os.utime(index, ns=(old_ns, old_ns))
        old_ino = index.stat().st_ino
        backups = sorted((self.data / "picker-backups").glob("*.json"))
        os.environ.update({
            "FAKE_INDEX_CORRUPT": "1", "FAKE_BUILD_FAIL": "1",
            "FAKE_BUILD_FAIL_REASON": "too many skills for index",
        })
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["index_action"], "build")
        with self.assertRaisesRegex(PickerError, "too many skills for index"):
            picker.install_picker("claude-code", preview["plan"], self.data)
        for key in ("FAKE_INDEX_CORRUPT", "FAKE_BUILD_FAIL", "FAKE_BUILD_FAIL_REASON"):
            os.environ.pop(key, None)
        self.assertEqual(index.read_bytes(), b"corrupt-index")
        info = index.stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o640)
        self.assertEqual(info.st_mtime_ns, old_ns)
        self.assertEqual(info.st_ino, old_ino)
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)
        self.assertEqual(sorted((self.data / "picker-backups").glob("*.json")), backups)

    def test_failed_repair_after_partial_index_write_restores_bytes_and_mtime(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.write_bytes(b"old-corrupt-index")
        index.chmod(0o640)
        old_ns = 1_600_000_000_123_456_789
        os.utime(index, ns=(old_ns, old_ns))
        os.environ["FAKE_INDEX_CORRUPT"] = "1"
        try:
            preview = picker.preview_picker("claude-code", self.data)
            self.assertEqual(preview["index_action"], "build")
            def partial_write(copy, agent, data):
                index.write_bytes(b"partial-new-index")
                raise PickerError("simulated build failure after write")
            with mock.patch.object(picker, "_build_index", side_effect=partial_write):
                with self.assertRaisesRegex(
                    PickerError, "simulated build failure after write"
                ):
                    picker.install_picker("claude-code", preview["plan"], self.data)
        finally:
            os.environ.pop("FAKE_INDEX_CORRUPT", None)
        self.assertEqual(index.read_bytes(), b"old-corrupt-index")
        info = index.stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o640)
        self.assertEqual(info.st_mtime_ns, old_ns)
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_repair_index_just_over_64_mib_bounded(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        size = 64 * 1024 * 1024 + 1
        with open(index, "wb") as stream:
            stream.truncate(size)
        index.chmod(0o600)
        os.environ["FAKE_INDEX_CORRUPT"] = "1"
        try:
            preview = picker.preview_picker("claude-code", self.data)
            self.assertEqual(preview["status"], "will-change")
            self.assertEqual(preview["index_action"], "build")
            self.assertTrue(preview["index"]["needs_build"])
            self.assertEqual(preview["index"]["size_bytes"], size)
            installed = picker.install_picker("claude-code", preview["plan"], self.data)
        finally:
            os.environ.pop("FAKE_INDEX_CORRUPT", None)
        self.assertEqual(installed["status"], "applied")
        self.assertTrue(installed["index_rebuilt"])
        self.assertFalse(installed["settings_changed"])
        self.assertFalse(installed["program_changed"])
        self.assertEqual(index.read_bytes(), b"fake-index")
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_oversized_index_requires_manual_removal_without_snapshot(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        limit = 128 * 1024 * 1024
        size = limit + 1
        with open(index, "wb") as stream:
            stream.truncate(size)
        index.chmod(0o640)
        old_ns = 1_600_000_000_123_456_789
        os.utime(index, ns=(old_ns, old_ns))
        old_ino = index.stat().st_ino
        trace = self.root / "oversized-build.json"
        implicit = picker.status_picker(
            self.data, "claude-code"
        )["agents"]["claude-code"]["index"]
        self.assertEqual(implicit["state"], "index_too_large")
        self.assertTrue(implicit["needs_build"])
        self.assertIn("Remove the derived index file", implicit["advice"])
        os.environ["FAKE_INDEX_PROBLEM"] = "too_many_skills"
        self.assertEqual(
            picker.status_picker(self.data, "claude-code")["agents"]["claude-code"]["index"]
            ["advice"],
            "Reduce candidate skills and retry. " + implicit["advice"],
        )
        os.environ["FAKE_INDEX_PROBLEM"] = "index_too_large"
        try:
            self.assertEqual(picker.MAX_INDEX_SNAPSHOT_BYTES, limit)
            report = picker.status_picker(
                self.data, "claude-code"
            )["agents"]["claude-code"]["index"]
            self.assertEqual(report["size_bytes"], size)
            self.assertEqual(report["state"], "index_too_large")
            self.assertTrue(report["needs_build"])
            self.assertIn("128 MiB", report["summary"])
            self.assertIn("too large", report["summary"])
            self.assertIn("hook stays silent", report["summary"])
            self.assertIn("Remove the derived index file", report["advice"])
            self.assertIn(str(index), report["advice"])
            self.assertIn("by hand", report["advice"])

            preview = picker.preview_picker("claude-code", self.data)
            self.assertEqual(preview["status"], "manual-index")
            self.assertEqual(preview["index_action"], "manual")
            self.assertEqual(preview["index"]["state"], "index_too_large")
            self.assertTrue(any(
                change["operation"] == "remove oversized index by hand"
                and change["path"] == str(index)
                for change in preview["changes"]
            ))
            os.environ["FAKE_BUILD_TRACE"] = str(trace)
            with self.assertRaisesRegex(
                PickerError, "Remove the derived index file.*Nothing changed"
            ):
                picker.install_picker("claude-code", preview["plan"], self.data)
        finally:
            os.environ.pop("FAKE_INDEX_PROBLEM", None)
            os.environ.pop("FAKE_BUILD_TRACE", None)
        self.assertFalse(trace.exists())
        info = index.stat()
        self.assertEqual(info.st_size, size)
        self.assertEqual(info.st_mtime_ns, old_ns)
        self.assertEqual(info.st_ino, old_ino)
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_hook_finishing_index_between_preview_and_install_keeps_plan(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.unlink()
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["status"], "will-change")
        self.assertEqual(preview["index_action"], "build")
        result = subprocess.run(
            [str(copy_path), "build", "--agent", "claude-code", "--data", str(self.data)],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(index.is_file())
        after = picker.preview_picker("claude-code", self.data)
        self.assertEqual(after["status"], "no-op")
        self.assertEqual(after["plan"], preview["plan"])
        trace = self.root / "after-hook-build.json"
        os.environ["FAKE_BUILD_TRACE"] = str(trace)
        installed = picker.install_picker("claude-code", preview["plan"], self.data)
        os.environ.pop("FAKE_BUILD_TRACE")
        self.assertEqual(installed["status"], "no-op")
        self.assertFalse(trace.exists())
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_repair_index_with_read_only_settings_and_stale_settings_refused(self):
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path = self.claude_settings()
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        settings_before = path.read_bytes()
        copy_before = copy_path.read_bytes()
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.unlink()
        path.chmod(0o444)
        try:
            preview = picker.preview_picker("claude-code", self.data)
            self.assertEqual(preview["status"], "will-change")
            self.assertEqual(preview["index_action"], "build")
            self.assertFalse(any("read-only" in warning for warning in preview["warnings"]))
            installed = picker.install_picker("claude-code", preview["plan"], self.data)
        finally:
            path.chmod(0o600)
        self.assertTrue(installed["index_rebuilt"])
        self.assertFalse(installed["settings_changed"])
        self.assertFalse(installed["program_changed"])
        self.assertEqual(path.read_bytes(), settings_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)
        self.assertTrue(index.is_file())

        index.unlink()
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["index_action"], "build")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["other"] = 1
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        changed_before = path.read_bytes()
        with self.assertRaisesRegex(PickerError, "stale|changed"):
            picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertFalse(index.exists())
        self.assertEqual(path.read_bytes(), changed_before)
        self.assertEqual(copy_path.read_bytes(), copy_before)

    def test_strict_plugin_only_policy_warns_refuses_and_reports(self):
        folder = self.root / "policy-managed"
        folder.mkdir()
        policy_file = folder / "managed-settings.json"
        policy_file.write_text(
            json.dumps({"strictPluginOnlyCustomization": ["hooks"]}), encoding="utf-8"
        )
        with mock.patch.object(picker, "_claude_managed_dir", return_value=folder):
            preview = picker.preview_picker("claude-code", self.data)
            warnings = " ".join(preview["warnings"])
            self.assertIn("strictPluginOnlyCustomization", warnings)
            self.assertIn("would not run", warnings)
            with self.assertRaisesRegex(PickerError, "hooks.*would not run"):
                picker.install_picker("claude-code", preview["plan"], self.data)
            self.assertFalse(self.claude_settings().exists())
            self.assertFalse((self.data / "picker" / "bin" / "sneck-pick").exists())

            report = picker.status_picker(self.data, "claude-code")
            claude = report["agents"]["claude-code"]
            self.assertTrue(claude["policy"]["hook_blocked"])
            self.assertTrue(any(
                "strictPluginOnlyCustomization" in warning and "would not run" in warning
                for warning in claude["warnings"]
            ))
            self.assertTrue(any(
                row["setting"] == "strictPluginOnlyCustomization.hooks"
                for row in claude["stopped_by"]
            ))
            self.assertFalse(claude["probe"]["ran"])

            policy_file.write_text(
                json.dumps({"strictPluginOnlyCustomization": ["skills"]}), encoding="utf-8"
            )
            report = picker.status_picker(self.data, "claude-code")
            claude = report["agents"]["claude-code"]
            self.assertTrue(claude["policy"]["skills_blocked"])
            self.assertTrue(any(
                "nothing to suggest" in warning for warning in claude["warnings"]
            ))
            tested = picker.test_picker("claude-code", "deploy this", self.data)
            self.assertTrue(tested["silent"])
            self.assertIsNone(tested["pick"])
            self.assertIn("nothing to suggest", tested["silent_reason_text"])
            preview = picker.preview_picker("claude-code", self.data)
            self.assertTrue(any(
                "nothing to suggest" in warning for warning in preview["warnings"]
            ))
            self.assertFalse(preview["policy"]["hook_blocked"])
            self.assertTrue(preview["policy"]["skills_blocked"])

        self.assertEqual(
            picker._locked_customization({"strictPluginOnlyCustomization": True}),
            {"skills", "agents", "hooks", "mcp"},
        )
        self.assertEqual(
            picker._locked_customization({"strictPluginOnlyCustomization": "yes"}),
            {"skills", "agents", "hooks", "mcp"},
        )
        self.assertEqual(
            picker._locked_customization({
                "strictPluginOnlyCustomization": ["unknown", "hooks"],
            }),
            {"hooks"},
        )
        self.assertEqual(
            picker._locked_customization({"strictPluginOnlyCustomization": False}), set()
        )

    def test_status_never_runs_symlinked_or_nonregular_copy(self):
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        copy_path.parent.mkdir(parents=True, mode=0o700)
        self.data.chmod(0o700)
        marker = self.root / "executed"
        target = self.root / "fake-target"
        target.write_text(
            "#!/bin/sh\nprintf ran > " + shlex.quote(str(marker)) + "\n",
            encoding="utf-8",
        )
        target.chmod(0o700)
        copy_path.symlink_to(target)
        self.claude_settings().write_text(json.dumps({"hooks": {"UserPromptSubmit": [{
            "hooks": [{
                "type": "command", "command": str(copy_path),
                "args": ["hook", "--agent", "claude-code", "--data", str(self.data)],
                "timeout": 5,
            }]
        }]}}, indent=2) + "\n", encoding="utf-8")
        report = picker.status_picker(self.data, "claude-code")
        self.assertFalse(marker.exists())
        copy = report["program"]["copy"]
        self.assertTrue(copy["exists"])
        self.assertFalse(copy["regular"])
        self.assertIsNone(copy["version"])
        self.assertFalse(copy["works"])
        self.assertIn("symbolic link", copy["problem"])
        claude = report["agents"]["claude-code"]
        self.assertIsNone(claude["configured_path"])
        self.assertFalse(claude["probe"]["ran"])
        self.assertTrue(any(
            row["source"] == "user" and "symbolic link" in row["reason"]
            for row in claude["not_run_entries"]
        ))
        copy_path.unlink()
        copy_path.mkdir()
        report = picker.status_picker(self.data, "claude-code")
        self.assertFalse(report["program"]["copy"]["works"])
        self.assertFalse(report["program"]["copy"]["regular"])
        self.assertIn("regular file", report["program"]["copy"]["problem"])
        self.assertFalse(marker.exists())

    def test_config_dir_ignores_relative_env_and_reuses_agents_config_root(self):
        os.environ["CLAUDE_CONFIG_DIR"] = "relative-claude"
        os.environ["CODEX_HOME"] = "relative-codex"
        self.assertEqual(
            picker.settings_path("claude-code"),
            self.home / ".claude" / "settings.json",
        )
        self.assertEqual(
            picker.settings_path("codex"),
            self.home / ".codex" / "hooks.json",
        )
        os.environ["CLAUDE_CONFIG_DIR"] = "~/.claude"
        self.assertEqual(
            picker.settings_path("claude-code"),
            self.home / ".claude" / "settings.json",
        )
        absolute = self.root / "absolute-claude"
        os.environ["CLAUDE_CONFIG_DIR"] = str(absolute)
        self.assertEqual(picker.settings_path("claude-code"), absolute / "settings.json")
        with mock.patch.object(picker, "config_root", wraps=picker.config_root) as root:
            self.assertEqual(
                picker._config_dir("claude-code"), absolute,
            )
            self.assertTrue(root.called)

    def test_low_info_fixes(self):
        self.assertEqual(picker._parse_safe(None), ({}, None))
        self.assertIsNone(picker._built_age(float("inf")))
        self.assertIsNone(picker._built_age(float("nan")))
        with mock.patch.object(picker, "_run_version", return_value="1.0.0"), \
                mock.patch.object(
                    picker, "_program_bytes",
                    side_effect=PickerError("Picker program is too large."),
                ), \
                mock.patch.object(
                    picker, "_source_candidates",
                    return_value=[self.root / "sneck-pick"],
                ):
            source = picker.resolve_program(windows=False)
        self.assertFalse(source["present"])
        self.assertEqual(source["problem"], "Picker program is too large.")
        with mock.patch.object(picker, "resolve_program", return_value=source):
            with self.assertRaisesRegex(PickerError, "too large"):
                picker.preview_picker("claude-code", self.data)

    def test_swap_posix_uses_capped_reader_for_previous_copy(self):
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        copy_path.parent.mkdir(parents=True)
        copy_path.write_bytes(b"this old copy is longer than the limit")
        copy_path.chmod(0o700)
        old_bytes = copy_path.read_bytes()
        data = fake_program_text("2.0.0").encode("utf-8")
        with mock.patch.object(picker, "MAX_PROGRAM_BYTES", 10):
            with self.assertRaisesRegex(PickerError, "Previous program copy"):
                picker._apply_program_copy(copy_path, data, "2.0.0", windows=False)
        self.assertEqual(copy_path.read_bytes(), old_bytes)

    def test_backup_dir_ignores_mode_bits_on_windows(self):
        self.data.mkdir(parents=True, mode=0o700)
        self.data.chmod(0o700)
        folder = self.data / "picker-backups"
        folder.mkdir(mode=0o755)
        folder.chmod(0o755)
        with mock.patch.object(picker.os, "name", "nt"), \
                mock.patch.object(picker, "Path", type(self.data)), \
                mock.patch.object(picker, "mkdir_private", lambda path: None):
            self.assertEqual(picker._backup_dir(self.data), folder)

    def test_nonguarded_settings_write_and_delete_paths(self):
        path = self.claude_settings()
        original_unlink = os.unlink
        unlink_calls = []

        def tracking_unlink(target, *args, **kwargs):
            unlink_calls.append((str(target), kwargs))
            return original_unlink(target, *args, **kwargs)

        with mock.patch.object(picker, "_guarded_paths", return_value=False), \
                mock.patch.object(
                    picker, "_write_settings_path", wraps=picker._write_settings_path
                ) as write_path, \
                mock.patch.object(picker.os, "unlink", side_effect=tracking_unlink):
            preview = picker.preview_picker("claude-code", self.data)
            installed = picker.install_picker("claude-code", preview["plan"], self.data)
            self.assertEqual(installed["status"], "applied")
            self.assertTrue(path.is_file())
            self.assertGreaterEqual(write_path.call_count, 1)
            unlink_calls.clear()
            removed = picker.remove_picker("claude-code", self.data)
            self.assertEqual(removed["status"], "removed")
            self.assertFalse(path.exists())
        target_calls = [
            kwargs for target, kwargs in unlink_calls if target == str(path)
        ]
        self.assertTrue(target_calls)
        self.assertTrue(all("dir_fd" not in kwargs for kwargs in target_calls))

    def _inode_swap_install_fails(self, guarded):
        path = self.claude_settings()
        path.write_text('{"other": 1}\n', encoding="utf-8")
        preview = picker.preview_picker("claude-code", self.data)

        def swap_and_build(copy, agent, data):
            temp = path.with_name("swapped-settings.json")
            temp.write_bytes(path.read_bytes())
            temp.chmod(stat.S_IMODE(path.stat().st_mode))
            os.replace(temp, path)
            return {"builtSkills": 1, "totalSkills": 1, "complete": True}

        unguarded = (
            contextlib.nullcontext() if guarded
            else mock.patch.object(picker, "_guarded_paths", return_value=False)
        )
        with mock.patch.object(picker, "_build_index", side_effect=swap_and_build), unguarded:
            with self.assertRaisesRegex(PickerError, "replaced|Apply failed"):
                picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertEqual(path.read_text(encoding="utf-8"), '{"other": 1}\n')
        self.assertNotIn("hooks", json.loads(path.read_text(encoding="utf-8")))

    def test_install_refuses_inode_swap_on_guarded_path(self):
        self._inode_swap_install_fails(True)

    def test_install_refuses_inode_swap_on_unguarded_path(self):
        self._inode_swap_install_fails(False)

    def test_failed_install_removes_new_sessions_directory(self):
        sessions = self.data / "picker" / "sessions"

        def build_creates_sessions(copy, agent, data):
            sessions.mkdir(parents=True, exist_ok=True)
            return {"builtSkills": 0, "totalSkills": 0, "complete": True}

        def fail_replace(fd, name, after, mode, pre_hash, expected_mode,
                         record_staged=None, expected_file=None):
            raise picker.native.NativeProfileError("simulated replace failure")

        preview = picker.preview_picker("claude-code", self.data)
        with mock.patch.object(picker, "_build_index", side_effect=build_creates_sessions):
            with mock.patch.object(picker.native, "_replace", side_effect=fail_replace):
                with self.assertRaisesRegex(PickerError, "Apply failed"):
                    picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertFalse(sessions.exists())
        self.assertFalse((self.data / "picker").exists())

    def test_failed_install_restores_index_dirs_and_receipts(self):
        def fail_replace(fd, name, after, mode, pre_hash, expected_mode,
                         record_staged=None, expected_file=None):
            if record_staged is not None:
                record_staged([4, 5, 6])
            raise picker.native.NativeProfileError("simulated replace failure")

        def tree_state():
            state = {}
            for rel in ("picker", "picker-backups"):
                folder = self.data / rel
                if not folder.exists():
                    state[rel] = "missing"
                    continue
                records = []
                for path in sorted(folder.rglob("*")):
                    rel_path = str(path.relative_to(self.data))
                    if path.is_dir():
                        records.append((rel_path, "dir"))
                    else:
                        records.append((rel_path, path.read_bytes(),
                                        stat.S_IMODE(path.stat().st_mode)))
                state[rel] = records
            return state

        old_index = self.data / "picker" / "index" / "claude-code.bin"
        old_index.parent.mkdir(parents=True, mode=0o700)
        old_index.write_bytes(b"old-index-bytes")
        old_index.chmod(0o600)
        preview = picker.preview_picker("claude-code", self.data)
        before = tree_state()
        with mock.patch.object(picker.native, "_replace", side_effect=fail_replace):
            with self.assertRaisesRegex(PickerError, "Apply failed"):
                picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertEqual(old_index.read_bytes(), b"old-index-bytes")
        self.assertEqual(stat.S_IMODE(old_index.stat().st_mode), 0o600)
        self.assertEqual(tree_state(), before)

        self.claude_settings().unlink(missing_ok=True)
        old_index.unlink()
        old_index.parent.rmdir()
        (self.data / "picker").rmdir()
        before = tree_state()
        preview = picker.preview_picker("claude-code", self.data)
        with mock.patch.object(picker.native, "_replace", side_effect=fail_replace):
            with self.assertRaisesRegex(PickerError, "Apply failed"):
                picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertEqual(tree_state(), before)
        self.assertFalse((self.data / "picker").exists())
        self.assertFalse((self.data / "picker-backups").exists())

    def test_install_runs_build_after_copy_before_settings(self):
        trace = self.root / "build-trace.json"
        os.environ["FAKE_BUILD_TRACE"] = str(trace)
        preview = picker.preview_picker("claude-code", self.data)
        result = picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertEqual(result["build"], {
            "builtSkills": 3, "totalSkills": 3, "complete": True,
        })
        self.assertEqual(
            json.loads(trace.read_text())["args"],
            ["build", "--agent", "claude-code", "--data", str(self.data)],
        )
        self.assertTrue(self.claude_settings().is_file())
        self.assertTrue((self.data / "picker" / "index" / "claude-code.bin").is_file())

    def test_install_build_failure_restores_copy_and_skips_settings(self):
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        write_fake_program(copy_path, "0.1.0")
        old_bytes = copy_path.read_bytes()
        source_v2 = write_fake_program(self.root / "bin-v2" / "sneck-pick", "2.0.0")
        os.environ["SNECK_PICK_BIN"] = str(source_v2)
        os.environ["FAKE_BUILD_FAIL"] = "1"
        os.environ["FAKE_BUILD_FAIL_REASON"] = "disk full while building index"
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["program"]["copy_action"], "replace")
        with self.assertRaisesRegex(PickerError, "disk full while building index"):
            picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertFalse(self.claude_settings().exists())
        self.assertEqual(copy_path.read_bytes(), old_bytes)

        copy_path.unlink()
        copy_path.parent.rmdir()
        preview = picker.preview_picker("claude-code", self.data)
        with self.assertRaisesRegex(PickerError, "disk full"):
            picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertFalse(copy_path.exists())
        self.assertFalse(self.claude_settings().exists())

        os.environ.pop("FAKE_BUILD_FAIL")
        os.environ["FAKE_BUILD_COMPLETE"] = "0"
        preview = picker.preview_picker("claude-code", self.data)
        with self.assertRaisesRegex(PickerError, "incomplete|did not complete|3 of 3"):
            picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertFalse(self.claude_settings().exists())

    def test_install_build_timeout_is_reported_and_rolls_back(self):
        os.environ["FAKE_BUILD_SLEEP"] = "0.5"
        preview = picker.preview_picker("claude-code", self.data)
        with mock.patch.object(picker, "BUILD_TIMEOUT", 0.05):
            with self.assertRaisesRegex(PickerError, "timed out after 0.05 seconds"):
                picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertFalse((self.data / "picker" / "bin" / "sneck-pick").exists())
        self.assertFalse(self.claude_settings().exists())

    def test_windows_copy_replacement_renames_old_aside_and_reports_failure(self):
        dest = self.root / "win" / "sneck-pick.exe"
        write_fake_program(dest, "1.0.0")
        old_bytes = dest.read_bytes()
        data = fake_program_text("2.0.0").encode("utf-8")
        real_replace = os.replace

        def fail_new(source, target):
            if Path(target) == dest and Path(source).name.startswith(".sneck-pick"):
                raise PermissionError("file is in use")
            return real_replace(source, target)

        with mock.patch("sneck.picker.os.replace", side_effect=fail_new):
            with self.assertRaisesRegex(PickerError, "running picker program copy"):
                picker._apply_program_copy(dest, data, "2.0.0", windows=True)
        self.assertEqual(dest.read_bytes(), old_bytes)
        self.assertEqual(list(dest.parent.glob("*.old-*")), [])

    def test_install_refreshes_copy_without_changing_settings_command(self):
        path = self.claude_settings()
        first = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", first["plan"], self.data)
        settings_before = path.read_bytes()
        source_v2 = write_fake_program(self.source, __version__)
        source_v2.write_text(fake_program_text("9.9.9"), encoding="utf-8")
        # Change the source in place; the hook command must stay the same.
        self.source.write_text(fake_program_text("9.9.9"), encoding="utf-8")
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(preview["program"]["copy_action"], "replace")
        result = picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertEqual(result["status"], "applied")
        self.assertFalse(result["settings_changed"])
        self.assertTrue(result["program_changed"])
        self.assertEqual(path.read_bytes(), settings_before)
        copy_version = picker._run_version(self.data / "picker" / "bin" / "sneck-pick")
        self.assertEqual(copy_version, "9.9.9")

    def test_status_is_read_only_and_reports_off_duplicates_trust_and_probe(self):
        previous_cwd = os.getcwd()
        self.addCleanup(os.chdir, previous_cwd)
        os.chdir(self.project)
        # Not installed, no files may be created.
        before = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        report = picker.status_picker(self.data)
        after = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        self.assertEqual(before, after)
        self.assertFalse(report["agents"]["claude-code"]["installed"])
        self.assertFalse(report["program"]["copy"]["exists"])
        self.assertTrue(report["program"]["source"]["present"])

        # Install both agents, add an index and a duplicate project entry.
        os.environ["FAKE_TRACE"] = str(self.root / "trace.json")
        p1 = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", p1["plan"], self.data)
        p2 = picker.preview_picker("codex", self.data)
        picker.install_picker("codex", p2["plan"], self.data)
        index = self.data / "picker" / "index" / "claude-code.bin"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_bytes(b"\x00binary index bytes\xff")
        os.environ.update({
            "FAKE_INDEX_SKILLS": "7", "FAKE_INDEX_BUILT_SKILLS": "6",
            "FAKE_INDEX_TOTAL_SKILLS": "7", "FAKE_INDEX_BUILT_AT": "1600000000",
            "FAKE_INDEX_FRESH": "1", "FAKE_INDEX_FORMAT": "3",
        })
        project_settings = self.project / ".claude" / "settings.json"
        project_settings.parent.mkdir()
        project_settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{
            "type": "command",
            "command": str(self.data / "picker" / "bin" / "sneck-pick"),
            "args": ["hook", "--agent", "claude-code", "--data", str(self.root / "other data")],
            "timeout": 5,
        }]}]}}, indent=2) + "\n", encoding="utf-8")

        # Codex trust state in its own config.toml, keyed by codex's hook key.
        codex_entry = json.loads(self.codex_settings().read_text(encoding="utf-8"))[
            "hooks"]["UserPromptSubmit"][0]["hooks"][0]
        key = f"{self.codex_settings()}:user_prompt_submit:0:0"
        current_hash = picker._codex_trust_hash(codex_entry["command"], timeout=5)
        config_path = self.codex_dir / "config.toml"
        config_path.write_text(
            f'[hooks.state.{json.dumps(key)}]\ntrusted_hash = {json.dumps(current_hash)}\n',
            encoding="utf-8",
        )

        # Existing index and sessions files must stay untouched by status.
        sessions = self.data / "picker" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "keep").write_text("real")
        real_before = {
            str(p.relative_to(self.data)): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in self.data.rglob("*") if p.is_file()
        }
        report = picker.status_picker(self.data)
        real_after = {
            str(p.relative_to(self.data)): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in self.data.rglob("*") if p.is_file()
        }
        self.assertEqual(real_before, real_after)
        claude = report["agents"]["claude-code"]
        self.assertTrue(claude["installed"])
        self.assertTrue(claude["configured_path_works"])
        self.assertEqual(claude["configured_version"], __version__)
        self.assertTrue(claude["duplicate"])
        self.assertEqual(len(claude["duplicate_entries"]), 2)
        self.assertTrue(claude["other_data_entries"])
        self.assertTrue(claude["index"]["exists"])
        self.assertTrue(claude["index"]["readable"])
        self.assertEqual(claude["index"]["skills"], 7)
        self.assertEqual(claude["index"]["builtSkills"], 6)
        self.assertEqual(claude["index"]["totalSkills"], 7)
        self.assertEqual(claude["index"]["formatVersion"], 3)
        self.assertEqual(claude["index"]["builtAt"], 1600000000)
        self.assertTrue(claude["index"]["fresh"])
        self.assertTrue(claude["probe"]["ran"])
        self.assertTrue(claude["probe"]["valid"])
        self.assertFalse((sessions / "probe").exists())
        self.assertIn("Only personal skills are covered", report["coverage"]["note"])
        self.assertEqual(report["agents"]["codex"]["trust"]["status"], "trusted")
        self.assertEqual(report["agents"]["codex"]["trust"]["key"], key)

        # Modified and absent trust states are reported honestly.
        config_path.write_text(
            f'[hooks.state.{json.dumps(key)}]\ntrusted_hash = "sha256:old"\n', encoding="utf-8"
        )
        self.assertEqual(picker.status_picker(self.data, "codex")["agents"]["codex"]["trust"]["status"], "modified")
        config_path.write_text("this is [not toml", encoding="utf-8")
        self.assertEqual(
            picker.status_picker(self.data, "codex")["agents"]["codex"]["trust"]["status"],
            "unknown, check /hooks",
        )
        config_path.write_text("", encoding="utf-8")
        self.assertEqual(picker.status_picker(self.data, "codex")["agents"]["codex"]["trust"]["status"], "untrusted")

        # Invalid hook output is reported as an invalid probe.
        os.environ["FAKE_HOOK_BAD"] = "1"
        report = picker.status_picker(self.data, "claude-code")
        self.assertTrue(report["agents"]["claude-code"]["probe"]["ran"])
        self.assertFalse(report["agents"]["claude-code"]["probe"]["valid"])
        self.assertEqual(report["agents"]["claude-code"]["probe"]["result"], "invalid")

        # A silent hook answer is valid.
        os.environ.pop("FAKE_HOOK_BAD", None)
        os.environ["FAKE_HOOK_SILENT"] = "1"
        report = picker.status_picker(self.data, "claude-code")
        self.assertTrue(report["agents"]["claude-code"]["probe"]["valid"])
        self.assertEqual(report["agents"]["claude-code"]["probe"]["result"], "silent")
        os.environ.pop("FAKE_HOOK_SILENT", None)

        # Invalid index-info output is reported without crashing status.
        os.environ["FAKE_INDEX_INFO_BAD"] = "1"
        report = picker.status_picker(self.data, "claude-code")
        self.assertFalse(report["agents"]["claude-code"]["index"]["readable"])
        self.assertIsNotNone(report["agents"]["claude-code"]["index"]["error"])
        os.environ.pop("FAKE_INDEX_INFO_BAD", None)

        # Switched off by environment or file.
        os.environ["SNECK_PICK_OFF"] = "1"
        off_file = self.data / "picker" / "off"
        off_file.write_text("off", encoding="utf-8")
        report = picker.status_picker(self.data)
        self.assertTrue(report["switched_off"]["off"])
        self.assertEqual(len(report["switched_off"]["reasons"]), 2)
        self.assertIn("SNECK_PICK_OFF=1", " ".join(report["switched_off"]["reasons"]))
        self.assertIn(str(off_file), " ".join(report["switched_off"]["reasons"]))

    def test_status_reports_stopped_settings_and_missing_source(self):
        self.claude_settings().write_text(
            json.dumps({"disableAllHooks": True, "allowManagedHooksOnly": True}), encoding="utf-8"
        )
        (self.codex_dir / "config.toml").write_text("[features]\nhooks = false\n", encoding="utf-8")
        os.environ["SNECK_PICK_BIN"] = str(self.root / "missing-picker")
        report = picker.status_picker(self.data)
        self.assertFalse(report["program"]["source"]["present"])
        claude_stoppers = {row["setting"] for row in report["agents"]["claude-code"]["stopped_by"]}
        self.assertEqual(claude_stoppers, {"disableAllHooks", "allowManagedHooksOnly"})
        codex_stoppers = {row["setting"] for row in report["agents"]["codex"]["stopped_by"]}
        self.assertEqual(codex_stoppers, {"features.hooks"})

    def test_explain_contract_parsing_silence_blocked_and_validation(self):
        result = picker.test_picker("claude-code", "please deploy this", self.data)
        self.assertEqual(result["pick"], "alpha")
        self.assertIsNone(result["silent_reason"])
        self.assertEqual([row["skill"] for row in result["next"]], ["beta", "gamma", "delta", "epsilon"])
        self.assertEqual(result["results"][0], {"skill": "alpha", "score": 9.25})
        self.assertIsInstance(result["results"][0]["score"], float)
        self.assertEqual(result["skills"], 6)
        self.assertEqual(result["blocked_reasons"], [])

        os.environ["FAKE_BLOCKED"] = "1"
        blocked = picker.test_picker("claude-code", "please deploy this", self.data)
        self.assertEqual(blocked["blocked_reasons"], ["alpha is switched off in settings"])
        os.environ.pop("FAKE_BLOCKED")

        silent = picker.test_picker("claude-code", "silent please", self.data)
        self.assertIsNone(silent["pick"])
        self.assertTrue(silent["silent"])
        self.assertEqual(silent["silent_reason"], "below_threshold")
        self.assertEqual(silent["silent_reason_text"], "no skill scored above the cut-off")
        self.assertEqual(silent["next"], [{"skill": "beta", "score": 3.5}])

        os.environ["FAKE_SILENT_REASON"] = "named_skill"
        named = picker.test_picker("claude-code", "silent please", self.data)
        self.assertEqual(named["silent_reason"], "named_skill")
        self.assertIn("already names an installed skill", named["silent_reason_text"])
        os.environ.pop("FAKE_SILENT_REASON")

        os.environ["FAKE_SILENT_REASON"] = "off"
        off = picker.test_picker("claude-code", "please deploy this", self.data)
        self.assertIsNone(off["pick"])
        self.assertEqual(off["silent_reason"], "off")
        self.assertEqual(off["skills"], 0)
        self.assertEqual(off["results"], [])
        self.assertEqual(off["silent_reason_text"], "the picker is switched off")
        os.environ.pop("FAKE_SILENT_REASON")

        os.environ.update({
            "FAKE_SILENT_REASON": "building", "FAKE_INDEX_EXISTS": "1",
            "FAKE_INDEX_BUILT_SKILLS": "3", "FAKE_INDEX_TOTAL_SKILLS": "10",
            "FAKE_INDEX_SKILLS": "10",
        })
        building = picker.test_picker("claude-code", "please deploy this", self.data)
        self.assertIsNone(building["pick"])
        self.assertEqual(building["silent_reason"], "building")
        self.assertEqual(building["silent_reason_text"], "the skill index is still being built")
        self.assertEqual(building["results"], [])
        self.assertEqual(building["built_skills"], 3)
        self.assertEqual(building["total_skills"], 10)
        for key in ("FAKE_SILENT_REASON", "FAKE_INDEX_EXISTS", "FAKE_INDEX_BUILT_SKILLS",
                    "FAKE_INDEX_TOTAL_SKILLS", "FAKE_INDEX_SKILLS"):
            os.environ.pop(key, None)

        empty = picker.test_picker("claude-code", "   ", self.data)
        self.assertIsNone(empty["pick"])
        self.assertEqual(empty["silent_reason"], "empty")
        self.assertEqual(empty["silent_reason_text"], "the prompt is empty")

        os.environ["FAKE_EXPLAIN_BAD"] = "1"
        with self.assertRaisesRegex(PickerError, "invalid"):
            picker.test_picker("claude-code", "x", self.data)
        os.environ.pop("FAKE_EXPLAIN_BAD")

        os.environ["FAKE_EXPLAIN_OLD"] = "1"
        with self.assertRaisesRegex(PickerError, "invalid"):
            picker.test_picker("claude-code", "x", self.data)
        os.environ.pop("FAKE_EXPLAIN_OLD")

        valid = json.dumps({
            "pick": None, "silentReason": "off",
            "results": [{"skill": "alpha", "score": 4.125}], "skills": 1,
            "blockedReasons": ["blocked"],
        }).encode("utf-8")
        parsed = picker._parse_explain_output(valid)
        self.assertEqual(parsed["silent_reason"], "off")
        self.assertEqual(parsed["results"][0]["score"], 4.125)
        self.assertEqual(parsed["blocked_reasons"], ["blocked"])
        for broken in (
            {"pick": "a", "silentReason": None, "results": [], "skills": 1},
            {"pick": "a", "silentReason": None, "results": [{"skill": "a", "score": True}],
             "skills": 1, "blockedReasons": []},
            {"pick": "a", "silentReason": None, "results": [{"skill": "a", "score": "1.0"}],
             "skills": 1, "blockedReasons": []},
            {"pick": "a", "silentReason": None, "results": [{"skill": "a", "score": float("nan")}],
             "skills": 1, "blockedReasons": []},
            {"pick": "a", "silentReason": None, "results": [], "skills": 1,
             "blockedReasons": [1]},
        ):
            with self.subTest(broken=broken):
                with self.assertRaisesRegex(PickerError, "invalid"):
                    picker._parse_explain_output(json.dumps(broken).encode("utf-8"))
        for reason, words in picker.SILENT_REASON_TEXT.items():
            self.assertTrue(words)
            self.assertEqual(picker.silent_reason_text(reason), words)
        self.assertIn("cut-off", picker.silent_reason_text("below_threshold"))

        os.environ["FAKE_EVIL_NAME"] = "1"
        evil = picker.test_picker("claude-code", "x", self.data)
        self.assertNotIn("\x1b", evil["pick"])
        self.assertNotIn("\x1b", evil["blocked_reasons"][0])

    def test_copy_reference_scan_checks_every_source_and_raw_handler(self):
        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.project)
        copy_path = self.data / "picker" / "bin" / "sneck-pick"
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertTrue(copy_path.is_file())
        project_settings = self.project / ".claude" / "settings.json"
        project_settings.parent.mkdir()
        project_settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{
            "hooks": [{
                "type": "command",
                "command": str(copy_path),
                "args": ["hook", "--agent", "claude-code", "--data", str(self.data)],
                "timeout": 5,
            }]
        }]}}, indent=2) + "\n", encoding="utf-8")
        removed = picker.remove_picker("claude-code", self.data)
        self.assertTrue(removed["program_kept"])
        self.assertFalse(removed["program_removed"])
        self.assertTrue(copy_path.is_file())
        project_settings.unlink()
        removed = picker.remove_picker("claude-code", self.data)
        self.assertTrue(removed["program_removed"])
        self.assertFalse(copy_path.exists())

        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        settings = json.loads(self.claude_settings().read_text(encoding="utf-8"))
        settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["args"].insert(1, "--verbose")
        self.claude_settings().write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        removed = picker.remove_picker("claude-code", self.data)
        self.assertTrue(removed["program_kept"])
        self.assertTrue(copy_path.is_file())
        self.assertIn("--verbose", self.claude_settings().read_text(encoding="utf-8"))

        project_settings.write_text("{not json", encoding="utf-8")
        self.assertTrue(picker._copy_in_use(copy_path, None))
        project_settings.write_text("{}", encoding="utf-8")
        self.claude_settings().write_text("{}\n", encoding="utf-8")
        self.assertFalse(picker._copy_in_use(copy_path, None))

        config_path = self.codex_dir / "config.toml"
        command = (
            f"{copy_path} hook --agent codex --verbose --data /x"
        )
        config_path.write_text(
            "[[hooks.UserPromptSubmit]]\n[[hooks.UserPromptSubmit.hooks]]\n"
            f"type = \"command\"\ncommand = {json.dumps(command)}\ntimeout = 5\n",
            encoding="utf-8",
        )
        self.assertTrue(picker._copy_in_use(copy_path, None))

    def test_foreign_sneck_entry_is_reported_and_never_touched(self):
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
        preview = picker.preview_picker("claude-code", self.data)
        self.assertEqual(len(preview["foreign_entries"]), 1)
        self.assertEqual(preview["foreign_entries"][0]["data_dir"], str(other_data))
        installed = picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertEqual(installed["status"], "applied")
        data = json.loads(path.read_text(encoding="utf-8"))
        groups = data["hooks"]["UserPromptSubmit"]
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0], foreign_group)
        self.assertEqual(groups[1]["hooks"][0]["args"][-1], str(self.data))
        removed = picker.remove_picker("claude-code", self.data)
        self.assertEqual(len(removed["foreign_entries"]), 1)
        self.assertTrue(removed["program_kept"])
        self.assertTrue(copy_path.is_file())
        remaining = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(remaining["hooks"]["UserPromptSubmit"], [foreign_group])

    def test_remove_never_deletes_user_file_after_recreated_from_stale_receipt(self):
        path = self.claude_settings()
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        first = picker.remove_picker("claude-code", self.data)
        self.assertTrue(first["settings_file_removed"])
        self.assertFalse(path.exists())
        receipts = [json.loads(item.read_text()) for item in (self.data / "picker-backups").glob("*.json")]
        self.assertTrue(any(item.get("consumed") for item in receipts))
        path.write_text("{}\n", encoding="utf-8")
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        removed = picker.remove_picker("claude-code", self.data)
        self.assertFalse(removed["settings_file_removed"])
        self.assertEqual(path.read_text(encoding="utf-8"), "{}\n")

        path.unlink()
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        path.write_text("{}\n", encoding="utf-8")
        removed = picker.remove_picker("claude-code", self.data)
        self.assertFalse(removed["settings_file_removed"])
        self.assertTrue(path.exists())

    def test_failed_settings_apply_leaves_no_creation_receipt(self):
        path = self.claude_settings()
        preview = picker.preview_picker("claude-code", self.data)

        def fail_replace(fd, name, after, mode, pre_hash, expected_mode,
                         record_staged=None, expected_file=None):
            if record_staged is not None:
                record_staged([1, 2, 3])
            raise picker.native.NativeProfileError("simulated replace failure")

        with mock.patch.object(picker.native, "_replace", side_effect=fail_replace):
            with self.assertRaisesRegex(PickerError, "Apply failed"):
                picker.install_picker("claude-code", preview["plan"], self.data)
        self.assertFalse(path.exists())
        backups = self.data / "picker-backups"
        receipts = [json.loads(item.read_text()) for item in backups.glob("*.json")] if backups.is_dir() else []
        self.assertFalse(any(item.get("created_file") is True for item in receipts))
        self.assertFalse(picker._settings_file_created_by_sneck(self.data, "claude-code", path))

    def test_remove_keeps_user_created_empty_settings_file(self):
        path = self.claude_settings()
        path.write_text("{}\n", encoding="utf-8")
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        receipt_files = sorted((self.data / "picker-backups").glob("*.json"))
        self.assertEqual(len(receipt_files), 1)
        self.assertFalse(json.loads(receipt_files[0].read_text())["created_file"])
        removed = picker.remove_picker("claude-code", self.data)
        self.assertEqual(removed["status"], "removed")
        self.assertFalse(removed["settings_file_removed"])
        self.assertEqual(path.read_text(encoding="utf-8"), "{}\n")

    def test_preview_missing_settings_folder_and_install_creates_it_private(self):
        fresh = self.root / "fresh home" / "codex-home"
        os.environ["CODEX_HOME"] = str(fresh)
        preview = picker.preview_picker("codex", self.data)
        self.assertEqual(preview["status"], "will-change")
        self.assertFalse(fresh.exists())
        picker.install_picker("codex", preview["plan"], self.data)
        self.assertTrue(fresh.is_dir())
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o700)
        path = fresh / "hooks.json"
        self.assertTrue(path.is_file())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_status_copy_relation_uses_source_program_version(self):
        source = write_fake_program(self.root / "old bin" / "sneck-pick", "0.9.0")
        os.environ["SNECK_PICK_BIN"] = str(source)
        preview = picker.preview_picker("claude-code", self.data)
        picker.install_picker("claude-code", preview["plan"], self.data)
        report = picker.status_picker(self.data, "claude-code")
        self.assertEqual(report["program"]["source"]["version"], "0.9.0")
        self.assertEqual(report["program"]["copy_relation"], "same")
        source.write_text(fake_program_text("1.0.0"), encoding="utf-8")
        report = picker.status_picker(self.data, "claude-code")
        self.assertEqual(report["program"]["source"]["version"], "1.0.0")
        self.assertEqual(report["program"]["copy_relation"], "older")


if __name__ == "__main__":
    unittest.main()
