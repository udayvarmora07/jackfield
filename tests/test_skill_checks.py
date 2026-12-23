"""Contracts for the "Why isn't this skill used?" checks (task 4).

Fixtures cite the document line each per-agent rule comes from.  All state
lives in an isolated temporary HOME and data directory.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sneck import cli, effective, key_support

NODE = shutil.which("node") is not None

ENV_KEYS = (
    "HOME",
    "SNECK_DATA",
    "SNECK_DATA",
    "XDG_DATA_HOME",
    "XDG_CONFIG_HOME",
    "SLASH_COMMAND_TOOL_CHAR_BUDGET",
    "CODEX_HOME",
    "GEMINI_CLI_SYSTEM_DEFAULTS_PATH",
    "GEMINI_CLI_SYSTEM_SETTINGS_PATH",
)


def document(name: str, description: str, extra: dict | None = None) -> str:
    lines = ["---", f"name: {name}", f"description: {description}"]
    for key, value in (extra or {}).items():
        if isinstance(value, list):
            lines.append(f"{key}:")
            lines.extend(f"  - {item}" for item in value)
        else:
            lines.append(f"{key}: {value}")
    lines.append("---")
    return "\n".join(lines) + "\nBody.\n"


def write_skill(root: Path, folder: str, text: str, *, disabled: bool = False) -> Path:
    target = root / folder
    target.mkdir(parents=True, exist_ok=True)
    name = "SKILL.md.disabled" if disabled else "SKILL.md"
    (target / name).write_text(text, encoding="utf-8")
    return target


class ChecksCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.home = self.base / "home"
        self.project = self.base / "project"
        self.data = self.base / "data"
        for folder in (self.home, self.project, self.data):
            folder.mkdir(mode=0o700)
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        os.environ["HOME"] = str(self.home)
        os.environ["SNECK_DATA"] = str(self.data)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def home_skill(self, rel: str, folder: str = "deploy", text: str | None = None,
                   *, disabled: bool = False) -> Path:
        return write_skill(self.home / rel, folder, text or document(folder, "Does deploy. Use when testing."),
                           disabled=disabled)

    def project_skill(self, rel: str, folder: str = "deploy", text: str | None = None,
                      *, disabled: bool = False) -> Path:
        return write_skill(self.project / rel, folder, text or document(folder, "Does deploy. Use when testing."),
                           disabled=disabled)

    def explain(self, consumer: str, **kwargs) -> dict:
        return effective.explain(consumer, str(self.project), **kwargs)

    def checks(self, report: dict) -> dict[str, dict]:
        items = report["checks"]
        ids = [item["id"] for item in items]
        self.assertEqual(len(ids), len(set(ids)), ids)
        return {item["id"]: item for item in items}

    def assert_check_shape(self, check: dict):
        self.assertEqual(set(check), {"id", "state", "word", "text", "fix", "evidence"})
        self.assertIn(check["state"], {"ok", "fail", "warn", "info", "unknown"})
        self.assertIsInstance(check["word"], str)
        self.assertTrue(check["word"].strip())
        self.assertIsInstance(check["text"], str)
        self.assertTrue(check["text"].strip())
        self.assertTrue(check["text"].endswith("."), check["text"])
        if check["fix"] is not None:
            self.assertIsInstance(check["fix"], str)
            self.assertTrue(check["fix"].endswith("."), check["fix"])
        if check["evidence"] is not None:
            self.assertEqual(set(check["evidence"]), {"path", "line", "source_url", "place"})
        for value in (check["word"], check["text"], check["fix"] or ""):
            self.assertNotIn(str(self.home), value)
            self.assertNotIn("'", value)


class TestChecksContract(ChecksCase):
    def test_checks_are_added_only_when_skill_is_given(self):
        self.home_skill(".claude/skills")
        plain = self.explain("claude-code")
        self.assertNotIn("checks", plain)
        narrowed = self.explain("claude-code", skill="deploy")
        self.assertIn("checks", narrowed)
        self.assertEqual(set(narrowed) - set(plain), {"checks"})
        self.assertEqual(narrowed["skills"], {k: v for k, v in narrowed["skills"].items() if k == "deploy"})
        for check in narrowed["checks"]:
            self.assert_check_shape(check)

    def test_listing_check_can_be_deferred(self):
        self.home_skill(".claude/skills")
        with_listing = self.checks(self.explain("claude-code", skill="deploy"))
        self.assertIn("listing", with_listing)
        without = self.checks(self.explain("claude-code", skill="deploy", include_listing=False))
        self.assertNotIn("listing", without)
        self.assertEqual(set(with_listing) - set(without), {"listing"})

    def test_no_paths_check_without_a_paths_key(self):
        self.home_skill(".claude/skills")
        self.assertNotIn("paths", self.checks(self.explain("claude-code", skill="deploy")))

    def test_evidence_place_is_public_for_known_agents_and_none_elsewhere(self):
        self.home_skill(".claude/skills")
        header = self.checks(self.explain("claude-code", skill="deploy"))["header"]
        self.assertEqual(header["evidence"]["place"], "~/.claude/skills/deploy/SKILL.md")
        self.home_skill(".cline/skills")
        cline = self.checks(self.explain("cline", skill="deploy"))["header"]
        self.assertEqual(cline["evidence"]["path"], str(self.home / ".cline/skills/deploy/SKILL.md"))
        self.assertIsNone(cline["evidence"]["place"])

    def test_project_outside_roots_gives_unknown_checks_with_a_reason(self):
        from sneck.webapp import WebAppServer
        from sneck.store import Store

        outside = self.base / "outside"
        write_skill(outside / ".claude/skills", "deploy", document("deploy", "Does deploy. Use when testing."))
        store = Store()
        store.init_db()
        server = WebAppServer(store, port=0)
        base_url = f"http://127.0.0.1:{server.httpd.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(
                base_url + f"/api/doctor?explain=claude-code&project={outside}&skill=deploy", timeout=10
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.httpd.server_close()
        report = payload["explain"]
        self.assertEqual(report["resolution"], "project-outside-managed-roots")
        checks = {item["id"]: item for item in report["checks"]}
        self.assertTrue(checks)
        for check in checks.values():
            self.assertEqual(check["state"], "unknown")
            self.assertEqual(check["word"], "Unknown")
            self.assertIn("outside the folders", check["text"])
        self.assertNotIn(str(self.home), json.dumps(report))
        self.assertNotIn(str(outside), json.dumps(report))


class TestWinnerCheck(ChecksCase):
    def test_claude_personal_beats_project(self):
        # docs/12 line 34: "Enterprise > personal > project for conflicts".
        personal = self.home_skill(".claude/skills")
        self.project_skill(".claude/skills")
        check = self.checks(self.explain("claude-code", skill="deploy"))["winner"]
        self.assertEqual(check["state"], "ok")
        self.assertEqual(check["evidence"]["path"], str(personal))
        self.assertIn("~/.claude/skills", check["text"])
        self.assertIn("comes first for Claude Code", check["text"])
        self.assertNotIn("uses the copy", check["text"])
        self.assertIsNone(check["fix"])

    def test_codex_never_elects_a_winner_between_copies(self):
        # docs/12 line 39: "same-name skills do NOT merge — both can appear in selectors".
        self.home_skill(".agents/skills")
        self.project_skill(".agents/skills")
        check = self.checks(self.explain("codex", skill="deploy"))["winner"]
        self.assertEqual(check["state"], "info")
        self.assertEqual(check["word"], "Both copies can appear")
        self.assertIn("doesn’t merge", check["text"])
        self.assertIsNone(check["fix"])

    def test_cursor_reports_unknown_when_it_has_no_documented_order(self):
        # docs/12 line 38: "same-name priority across roots is undocumented".
        self.home_skill(".cursor/skills")
        self.project_skill(".cursor/skills")
        check = self.checks(self.explain("cursor", skill="deploy"))["winner"]
        self.assertEqual(check["state"], "unknown")
        self.assertEqual(check["word"], "Unknown")
        self.assertIn("doesn’t document which copy it picks", check["text"])

    def test_no_copy_found_is_a_failure(self):
        check = self.checks(self.explain("claude-code", skill="deploy"))["winner"]
        self.assertEqual(check["state"], "fail")
        self.assertEqual(check["word"], "No copy found")
        self.assertIn("Claude Code reads", check["text"])

    def test_only_a_disabled_copy_is_not_loadable(self):
        self.home_skill(".claude/skills", disabled=True)
        check = self.checks(self.explain("claude-code", skill="deploy"))["winner"]
        self.assertEqual(check["state"], "fail")
        self.assertEqual(check["word"], "No loadable copy")
        self.assertIn("switched off", check["text"])

    def test_codex_compatibility_folder_copy_is_read_for_the_header_check(self):
        # docs/12: ~/.codex/skills is a compatibility facade, not a documented root.
        self.home_skill(
            ".codex/skills", "deploy",
            "---\nname: deploy\nname: deploy\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        checks = self.checks(self.explain("codex", skill="deploy"))
        self.assertEqual(checks["winner"]["state"], "info")
        self.assertEqual(checks["winner"]["word"], "Compatibility copy")
        self.assertIn("~/.codex/skills", checks["winner"]["text"])
        self.assertIn("still reads this older folder", checks["winner"]["text"])
        self.assertNotIn("0.175.0", checks["winner"]["text"])
        self.assertEqual(checks["header"]["state"], "fail")
        self.assertIn("duplicate", checks["header"]["text"])
        self.assertEqual(checks["header"]["evidence"]["line"], 3)


class TestNameCheck(ChecksCase):
    def test_claude_folder_and_frontmatter_name_mismatch(self):
        # docs/34 line 37 and code.claude.com/docs/en/skills: the name line sets
        # the command when set; the folder name also invokes the skill.
        folder = self.home_skill(
            ".claude/skills", "deploy",
            "---\nname: other\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        check = self.checks(self.explain("claude-code", skill="deploy"))["name"]
        self.assertEqual(check["state"], "info")
        self.assertEqual(check["word"], "Name sets the command")
        self.assertIn("other", check["text"])
        self.assertIn("deploy", check["text"])
        self.assertEqual(check["fix"], "Give the folder and the name line the same name.")
        self.assertEqual(check["evidence"]["line"], 2)
        self.assertEqual(check["evidence"]["path"], str(folder / "SKILL.md"))
        self.assertEqual(check["evidence"]["place"], "~/.claude/skills/deploy/SKILL.md")
        self.assertEqual(check["evidence"]["source_url"], "https://code.claude.com/docs/en/skills")

    def test_uppercase_and_spaces_use_the_standard_warning_when_claude_is_silent(self):
        self.home_skill(
            ".claude/skills", "deploy",
            "---\nname: Deploy Now\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        check = self.checks(self.explain("claude-code", skill="deploy"))["name"]
        self.assertEqual(check["state"], "warn")
        self.assertIn("The skill standard asks for matching names", check["text"])
        self.assertIn("lowercase", check["text"])
        self.assertIn("lowercase", check["fix"])
        self.assertNotIn("64", check["fix"])

    def test_commandcode_skips_a_mismatched_name(self):
        self.home_skill(
            ".commandcode/skills", "deploy",
            "---\nname: other\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        check = self.checks(self.explain("commandcode", skill="deploy"))["name"]
        self.assertEqual(check["state"], "fail")
        self.assertEqual(check["word"], "Skill skipped")
        self.assertEqual(check["evidence"]["source_url"], "https://commandcode.ai/docs/skills")
        self.assertEqual(check["fix"], "Give the folder and the name line the same name.")

    def test_antigravity_missing_name_uses_the_folder_name(self):
        # docs/34 line 48 and antigravity.google/docs/skills: name is optional
        # and defaults to the folder name.
        self.home_skill(
            ".gemini/config/skills", "deploy",
            "---\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        checks = self.checks(self.explain("antigravity", skill="deploy"))
        self.assertEqual(checks["header"]["state"], "info")
        self.assertEqual(checks["header"]["word"], "Uses folder name")
        self.assertIn("no name", checks["header"]["text"])
        self.assertIn("folder name", checks["header"]["text"])
        self.assertNotIn("name", checks)

    def test_fix_matches_the_problem(self):
        self.home_skill(
            ".claude/skills", "a",
            "---\nname: b\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        mismatch = self.checks(self.explain("claude-code", skill="a"))["name"]
        self.assertEqual(mismatch["fix"], "Give the folder and the name line the same name.")
        self.assertNotIn("lowercase", mismatch["fix"])
        self.assertNotIn("64", mismatch["fix"])

        self.home_skill(
            ".claude/skills", "Bad Name",
            "---\nname: Bad Name\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        pattern = self.checks(self.explain("claude-code", skill="Bad Name"))["name"]
        self.assertEqual(pattern["fix"], "Use lowercase letters, digits and single hyphens in the name.")
        self.assertNotIn("64", pattern["fix"])
        self.assertNotIn("same name", pattern["fix"])

        long_name = "a" * 65
        self.home_skill(
            ".claude/skills", long_name,
            f"---\nname: {long_name}\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        length = self.checks(self.explain("claude-code", skill=long_name))["name"]
        self.assertEqual(length["fix"], "Shorten the name to 64 characters or fewer.")
        self.assertNotIn("lowercase", length["fix"])
        self.assertNotIn("same name", length["fix"])


class TestRound3ReviewRegressions(ChecksCase):
    def test_truncated_scan_looks_up_named_skill_directly(self):
        for index in range(500):
            self.home_skill(".claude/skills", f"skill-{index:03d}")
        self.home_skill(".claude/skills", "zzz")
        report = self.explain("claude-code", skill="zzz")
        checks = self.checks(report)
        self.assertEqual(checks["winner"]["state"], "ok")
        self.assertEqual(checks["winner"]["word"], "One copy wins")
        self.assertIn("~/.claude/skills", checks["winner"]["text"])

    def test_truncated_scan_finds_a_project_skill_after_personal_skills_fill_the_cap(self):
        for index in range(500):
            self.home_skill(".claude/skills", f"skill-{index:03d}")
        self.project_skill(".claude/skills", "zzz")
        report = self.explain("claude-code", skill="zzz")
        checks = self.checks(report)
        self.assertIn("zzz", report["skills"])
        self.assertEqual(checks["winner"]["state"], "ok")
        self.assertEqual(checks["winner"]["evidence"]["place"], ".claude/skills/zzz")

    def test_truncated_lookup_never_leaves_the_skill_folders(self):
        for index in range(501):
            self.home_skill(".claude/skills", f"skill-{index:03d}")
        self.home_skill(".claude", "secret")
        for name in ("../secret", "..", ".", "", "../missing", "skill-000/../../secret", "a\0b"):
            with self.subTest(name=name):
                report = self.explain("claude-code", skill=name)
                self.assertEqual(self.checks(report)["winner"]["state"], "unknown")
                self.assertNotIn("secret", json.dumps(self.checks(report)["header"]))

    def test_truncated_lookup_stops_at_a_skill_like_the_ordinary_scan(self):
        root = self.project / ".opencode/skills"
        write_skill(root, "outer", document("outer", "Use when testing."))
        write_skill(root / "outer", "target", document("target", "Use when testing."))
        write_skill(root / "group", "target", document("target", "Use when testing."))
        found, complete = effective._named_dirs(root, "target", recursive=True, stop_at_skill=True)
        self.assertEqual(([path.relative_to(root).as_posix() for path in found], complete), (["group/target"], True))

    def test_unread_nested_link_only_makes_its_own_name_uncertain(self):
        outside = write_skill(self.base / "outside", "linked", document("linked", "Use when testing links."))
        nested = self.project / "src/.claude/skills"
        nested.mkdir(parents=True)
        try:
            (nested / "linked").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unavailable")
        self.home_skill(".claude/skills", "deploy")
        for name, state in (("deploy", "ok"), ("linked", "unknown")):
            with self.subTest(name=name):
                self.assertEqual(self.checks(self.explain("claude-code", skill=name))["winner"]["state"], state)

    def test_truncated_recursive_lookup_falls_back_to_unknown(self):
        from unittest import mock

        for index in range(501):
            self.home_skill(".agents/skills", f"skill-{index:03d}")
        with mock.patch.object(effective, "MAX_WALK_ENTRIES", 10):
            report = self.explain("codex", skill="skill-000")
        check = self.checks(report)["winner"]
        self.assertEqual(check["state"], "unknown")
        self.assertEqual(check["word"], "Unknown")
        self.assertIn("incomplete", check["text"])

    def test_antigravity_over_budget_not_evicted_is_unknown_not_fits(self):
        for index in range(20):
            self.home_skill(
                ".gemini/config/skills", f"big-{index}",
                f"---\nname: big-{index}\ndescription: {'x' * 8000}\n---\nBody.\n",
            )
        self.home_skill(".gemini/config/skills", "target")
        check = self.checks(self.explain("antigravity", skill="target"))["listing"]
        self.assertEqual(check["state"], "unknown")
        self.assertEqual(check["word"], "Unknown")
        self.assertNotEqual(check["word"], "Fits")

    def test_symlink_alias_compares_entry_name_and_points_evidence_at_entry(self):
        real = self.home_skill(".commandcode/skills", "real-skill")
        alias = self.home / ".commandcode/skills/alias"
        alias.symlink_to(real, target_is_directory=True)
        checks = self.checks(self.explain("commandcode", skill="alias"))
        name = checks["name"]
        self.assertEqual(name["state"], "fail")
        self.assertEqual(name["word"], "Skill skipped")
        self.assertEqual(name["evidence"]["place"], "~/.commandcode/skills/alias/SKILL.md")
        self.assertTrue(Path(name["evidence"]["path"]).as_posix().endswith("/.commandcode/skills/alias/SKILL.md"))
        self.assertEqual(checks["winner"]["evidence"]["place"], "~/.commandcode/skills/alias")

    def test_claude_partial_settings_cap_is_unknown_with_default_warning(self):
        description = "Does deploy. Use when testing. " + "x" * 1600
        self.home_skill(".claude/skills", "longone", document("longone", description))
        (self.home / ".claude/settings.json").write_text("{broken json", encoding="utf-8")
        checks = self.checks(self.explain("claude-code", skill="longone"))
        cap = checks["description"]
        self.assertEqual(cap["state"], "unknown")
        self.assertEqual(cap["word"], "Unknown")
        self.assertIn("default", cap["text"])
        self.assertIn("may differ", cap["text"])
        listing = checks["listing"]
        self.assertEqual(listing["state"], "unknown")
        self.assertEqual(listing["word"], "Unknown")
        self.assertNotIn("Description cut", listing["word"])

    def test_unknown_agent_folder_prose_uses_its_own_skill_folder(self):
        self.home_skill(".cline/skills", "deploy")
        report = effective.explain("cline", None, skill="deploy", allowed_root=[self.data])
        checks = self.checks(report)
        winner = checks["winner"]
        self.assertNotIn("~/.cline", winner["text"])
        self.assertIn("its own skill folder", winner["text"])
        self.assertEqual(winner["evidence"]["place"], None)
        self.assertEqual(winner["evidence"]["path"], "<redacted>")


class TestAgentNameRules(ChecksCase):
    ROOTS = {
        "claude-code": ".claude/skills",
        "codex": ".agents/skills",
        "cursor": ".cursor/skills",
        "opencode": ".config/opencode/skills",
        "gemini": ".gemini/skills",
        "antigravity": ".gemini/config/skills",
        "commandcode": ".commandcode/skills",
        "cline": ".cline/skills",
        "kiro": ".kiro/skills",
        "amp": ".config/agents/skills",
        "roo": ".roo/skills",
        "zed": ".agents/skills",
        "copilot": ".copilot/skills",
        "devin": ".config/devin/skills",
    }
    EXPECTED = {
        "claude-code": ("info", "warn", "warn", "info", "info", "https://code.claude.com/docs/en/skills"),
        "codex": ("warn", "warn", "warn", "warn", "warn", "https://learn.chatgpt.com/docs/build-skills"),
        "cursor": ("warn", "warn", "warn", "warn", "warn", "https://docs.grok.com/build/agents-window/skills"),
        "opencode": ("info", "info", "info", "info", "warn", "https://opencode.ai/docs/skills/"),
        "gemini": ("warn", "warn", "warn", "fail", "fail", "https://geminicli.com/docs/cli/creating-skills/"),
        "antigravity": ("info", "warn", "warn", "info", "warn", "https://antigravity.google/docs/skills/"),
        "commandcode": ("fail", "fail", "fail", "fail", "fail", "https://commandcode.ai/docs/skills"),
        "cline": ("warn", "warn", "warn", "warn", "warn", "https://docs.cline.bot/customization/skills"),
        "kiro": ("fail", "fail", "fail", "fail", "fail", "https://kiro.dev/docs/skills/"),
        "amp": ("warn", "warn", "warn", "warn", "warn", "https://ampcode.com/docs/customize/skills"),
        "roo": ("fail", "fail", "fail", "fail", "fail", "https://roocodeinc.github.io/Roo-Code/features/skills/"),
        "zed": ("warn", "fail", "fail", "fail", "warn", "https://zed.dev/docs/ai/skills"),
        "copilot": ("warn", "warn", "warn", "warn", "warn", "https://docs.github.com/en/copilot/concepts/customizations/agent-skills"),
        "devin": ("info", "warn", "warn", "warn", "warn", "https://docs.devin.ai/desktop/devin-local/customizations"),
    }

    def _rules(self, agent: str):
        mismatch, pattern, length, missing_name, missing_desc, source = self.EXPECTED[agent]
        root = self.ROOTS[agent]
        self.home_skill(
            root, "deploy",
            "---\nname: other\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        check = self.checks(self.explain(agent, skill="deploy"))["name"]
        self.assertEqual((check["state"], check["evidence"]["source_url"]), (mismatch, source))

        self.home_skill(
            root, "Bad Name",
            "---\nname: Bad Name\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        check = self.checks(self.explain(agent, skill="Bad Name"))["name"]
        self.assertEqual((check["state"], check["evidence"]["source_url"]), (pattern, source))

        long_name = "a" * 65
        self.home_skill(
            root, long_name,
            f"---\nname: {long_name}\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        check = self.checks(self.explain(agent, skill=long_name))["name"]
        self.assertEqual((check["state"], check["evidence"]["source_url"]), (length, source))

        self.home_skill(
            root, "no-name",
            "---\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        check = self.checks(self.explain(agent, skill="no-name"))["header"]
        header_source = (
            "https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/"
            "skills/skillLoader.ts" if agent == "gemini" else source)
        self.assertEqual((check["state"], check["evidence"]["source_url"]),
                         (missing_name, header_source))

        self.home_skill(
            root, "no-desc",
            "---\nname: no-desc\n---\nBody.\n",
        )
        check = self.checks(self.explain(agent, skill="no-desc"))["header"]
        self.assertEqual((check["state"], check["evidence"]["source_url"]),
                         (missing_desc, header_source))

    def test_claude_code(self):
        self._rules("claude-code")

    def test_codex(self):
        self._rules("codex")

    def test_cursor(self):
        self._rules("cursor")

    def test_opencode(self):
        self._rules("opencode")

    def test_gemini(self):
        self._rules("gemini")

    def test_antigravity(self):
        self._rules("antigravity")

    def test_commandcode(self):
        self._rules("commandcode")

    def test_cline(self):
        self._rules("cline")

    def test_kiro(self):
        self._rules("kiro")

    def test_amp(self):
        self._rules("amp")

    def test_roo(self):
        self._rules("roo")

    def test_zed(self):
        self._rules("zed")

    def test_copilot(self):
        self._rules("copilot")

    def test_devin(self):
        self._rules("devin")


class TestHeaderCheck(ChecksCase):
    def test_duplicate_key_names_the_line_and_fix(self):
        # docs/34 line 37 + validator: malformed frontmatter and duplicate keys.
        self.home_skill(
            ".claude/skills", "deploy",
            "---\nname: deploy\nname: deploy\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        check = self.checks(self.explain("claude-code", skill="deploy"))["header"]
        self.assertEqual(check["state"], "fail")
        self.assertEqual(check["word"], "Broken header")
        self.assertIn("duplicate", check["text"])
        self.assertIn("name", check["text"])
        self.assertEqual(check["evidence"]["line"], 3)
        self.assertIn("Remove", check["fix"])

    def test_missing_name_and_description_use_the_agent_fallback(self):
        # code.claude.com/docs/en/skills: name defaults to the folder name;
        # an omitted description uses the first non-empty line of the body.
        self.home_skill(".claude/skills", "deploy", "---\nlicense: MIT\n---\nBody.\n")
        check = self.checks(self.explain("claude-code", skill="deploy"))["header"]
        self.assertEqual(check["state"], "info")
        self.assertEqual(check["word"], "Uses folder name")
        self.assertIn("no name", check["text"])
        self.assertIn("no description", check["text"])
        self.assertIn("folder name", check["text"])
        self.assertIn("first non-empty line", check["text"])
        self.assertIsNone(check["fix"])
        self.assertEqual(check["evidence"]["source_url"], "https://code.claude.com/docs/en/skills")
        self.assertEqual(check["evidence"]["place"], "~/.claude/skills/deploy/SKILL.md")

    def test_missing_header_parts_join_as_full_sentences(self):
        self.home_skill(".claude/skills", "deploy", "---\nlicense: MIT\n---\nBody.\n")
        check = self.checks(self.explain("claude-code", skill="deploy"))["header"]
        self.assertIn("no name. Claude Code uses the folder name", check["text"])
        self.assertIn("no description. Claude Code uses the first non-empty line", check["text"])
        self.assertNotIn("description Claude", check["text"])

    def test_unreadable_oserror_has_its_own_permissions_text(self):
        from unittest import mock

        self.home_skill(".claude/skills", "deploy")
        with mock.patch("sneck.skill_checks.documents.document_path", side_effect=OSError("denied")):
            check = self.checks(self.explain("claude-code", skill="deploy"))["header"]
        self.assertEqual(check["state"], "fail")
        self.assertEqual(check["word"], "Can’t open file")
        self.assertIn("could not be opened", check["text"])
        self.assertIn("permissions", check["fix"])
        self.assertNotIn("UTF-8", check["text"])

    def test_multi_copy_checks_report_the_worst_copy_and_name_its_place(self):
        self.home_skill(".agents/skills", "deploy")
        self.project_skill(
            ".agents/skills", "deploy",
            "---\nname: deploy\nname: deploy\ndescription: Does deploy. Use when testing.\n---\nBody.\n",
        )
        checks = self.checks(self.explain("codex", skill="deploy"))
        header = checks["header"]
        self.assertEqual(header["state"], "fail")
        self.assertEqual(header["word"], "Broken header")
        self.assertIn("In .agents/skills/deploy/SKILL.md:", header["text"])
        self.assertEqual(header["evidence"]["place"], ".agents/skills/deploy/SKILL.md")

    def test_byte_order_mark_is_fatal_for_codex_and_a_warning_elsewhere(self):
        # docs/44: Codex skips a skill whose --- follows a BOM (openai/codex#13918).
        raw = "\ufeff---\nname: deploy\ndescription: Does deploy. Use when testing.\n---\nBody.\n"
        self.home_skill(".agents/skills", "deploy", raw)
        codex = self.checks(self.explain("codex", skill="deploy"))["header"]
        self.assertEqual(codex["state"], "fail")
        self.assertEqual(codex["word"], "Byte-order mark")
        self.assertEqual(codex["evidence"]["line"], 1)
        self.assertIn("byte-order mark", codex["text"])
        self.assertIn("without", codex["fix"])

    def test_byte_order_mark_is_a_warning_for_claude(self):
        raw = "\ufeff---\nname: deploy\ndescription: Does deploy. Use when testing.\n---\nBody.\n"
        self.home_skill(".claude/skills", "deploy", raw)
        check = self.checks(self.explain("claude-code", skill="deploy"))["header"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "Byte-order mark")
        self.assertEqual(check["evidence"]["line"], 1)

    def test_unreadable_text_is_reported_without_the_home_path(self):
        folder = self.home_skill(".claude/skills", "deploy")
        (folder / "SKILL.md").write_bytes(b"\xff\xfe\x00broken")
        check = self.checks(self.explain("claude-code", skill="deploy"))["header"]
        self.assertEqual(check["state"], "fail")
        self.assertEqual(check["word"], "Not readable text")
        self.assertIn("UTF-8", check["fix"])
        self.assertNotIn(str(self.home), check["text"])

    def test_a_clean_header_passes(self):
        self.home_skill(".claude/skills")
        check = self.checks(self.explain("claude-code", skill="deploy"))["header"]
        self.assertEqual(check["state"], "ok")
        self.assertEqual(check["word"], "Header fine")
        self.assertIsNone(check["fix"])


class TestPathsCheck(ChecksCase):
    def test_claude_documents_paths_as_a_condition(self):
        # docs/34 line 37: Claude Code documents `paths`.
        self.home_skill(".claude/skills", "deploy",
                        document("deploy", "Does deploy. Use when testing.", {"paths": "src/**"}))
        check = self.checks(self.explain("claude-code", skill="deploy"))["paths"]
        self.assertEqual(check["state"], "info")
        self.assertEqual(check["word"], "Only some files")
        self.assertEqual(check["text"], "Only offered when you work on files matching: src/**.")
        self.assertIsNone(check["fix"])
        self.assertEqual(check["evidence"]["line"], 4)
        self.assertEqual(check["evidence"]["source_url"], key_support.source("claude-code"))

    def test_cursor_accepts_legacy_globs_as_a_fallback(self):
        # docs/34 line 47: legacy `globs` is still accepted as a fallback for `paths`.
        self.home_skill(".cursor/skills", "deploy",
                        document("deploy", "Does deploy. Use when testing.", {"globs": ["src/**", "docs/**"]}))
        check = self.checks(self.explain("cursor", skill="deploy"))["paths"]
        self.assertEqual(check["state"], "info")
        self.assertIn("src/**, docs/**", check["text"])
        self.assertIn("globs", check["text"])

    def test_codex_has_no_documented_paths_key(self):
        # docs/34 line 39: Codex documents only `name` and `description`.
        self.home_skill(".agents/skills", "deploy",
                        document("deploy", "Does deploy. Use when testing.", {"paths": "src/**"}))
        check = self.checks(self.explain("codex", skill="deploy"))["paths"]
        self.assertEqual(check["state"], "info")
        self.assertEqual(check["word"], "No documented effect")
        self.assertIn("Codex does not document paths", check["text"])

    def test_commandcode_paths_check_is_not_shown(self):
        # key_support.py records no documented key list for Command Code.
        self.project_skill(".commandcode/skills", "deploy",
                           document("deploy", "Does deploy. Use when testing.", {"paths": "src/**"}))
        self.assertNotIn("paths", self.checks(self.explain("commandcode", skill="deploy")))


class TestDescriptionCheck(ChecksCase):
    def test_missing_description_is_a_hint(self):
        self.home_skill(".claude/skills", "deploy", "---\nname: deploy\n---\nBody.\n")
        checks = self.checks(self.explain("claude-code", skill="deploy"))
        self.assertEqual(checks["header"]["state"], "info")
        self.assertIn("first non-empty line", checks["header"]["text"])
        self.assertEqual(checks["description"]["state"], "warn")
        self.assertEqual(checks["description"]["word"], "No description")

    def test_short_description_and_missing_use_cue(self):
        self.home_skill(".claude/skills", "deploy",
                        "---\nname: deploy\ndescription: Do it.\n---\nBody.\n")
        check = self.checks(self.explain("claude-code", skill="deploy"))["description"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "Description short")
        self.assertIn("6 characters", check["text"])
        self.assertIn("use it. The description has no cue", check["text"])
        self.assertIn("Use", check["text"])
        self.assertIn("use it. Add a sentence", check["fix"])

    def test_no_when_to_use_cue(self):
        self.home_skill(".claude/skills", "deploy",
                        "---\nname: deploy\ndescription: Runs deployment steps for the team.\n---\nBody.\n")
        check = self.checks(self.explain("claude-code", skill="deploy"))["description"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "No when-to-use cue")
        self.assertIn("Use ... when ...", check["text"])

    def test_claude_length_cap_includes_when_to_use(self):
        description = "Does deploy. Use when testing. " + "x" * 1520
        self.home_skill(".claude/skills", "deploy", document("deploy", description))
        checks = self.checks(self.explain("claude-code", skill="deploy"))
        self.assertEqual(checks["header"]["state"], "ok")
        check = checks["description"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "Description over cap")
        self.assertIn("1536", check["text"])

    def test_codex_length_cap_is_1024(self):
        description = "Does deploy. Use when testing. " + "x" * 1100
        self.home_skill(".agents/skills", "deploy", document("deploy", description))
        check = self.checks(self.explain("codex", skill="deploy"))["description"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "Description over cap")
        self.assertIn("1024", check["text"])

    def test_a_good_description_passes(self):
        self.home_skill(".claude/skills")
        check = self.checks(self.explain("claude-code", skill="deploy"))["description"]
        self.assertEqual(check["state"], "ok")
        self.assertEqual(check["word"], "Description fine")


class TestListingCheck(ChecksCase):
    def test_claude_listing_fits(self):
        # docs/34 lines 63-75: Claude Code listing budget and description cap.
        self.home_skill(".claude/skills")
        check = self.checks(self.explain("claude-code", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "ok")
        self.assertEqual(check["word"], "Fits")
        self.assertIn("partial", check["text"])
        self.assertEqual(check["evidence"]["source_url"], "https://code.claude.com/docs/en/skills")

    def test_claude_listing_is_unknown_when_settings_are_unreadable(self):
        self.home_skill(".claude/skills")
        (self.home / ".claude").mkdir(parents=True, exist_ok=True)
        (self.home / ".claude/settings.json").write_text("{bad", encoding="utf-8")
        check = self.checks(self.explain("claude-code", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "unknown")
        self.assertEqual(check["word"], "Unknown")
        self.assertIn("can’t tell", check["text"])

    def test_claude_listing_over_budget_warns_the_description_may_be_dropped(self):
        self.home_skill(".claude/skills")
        os.environ["SLASH_COMMAND_TOOL_CHAR_BUDGET"] = "10"
        check = self.checks(self.explain("claude-code", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "May be dropped")
        self.assertIn("over", check["text"])

    def test_claude_listing_over_the_per_entry_cap_is_cut(self):
        description = "Does deploy. Use when testing. " + "x" * 1600
        self.home_skill(".claude/skills", "deploy", document("deploy", description))
        os.environ["SLASH_COMMAND_TOOL_CHAR_BUDGET"] = "100000"
        check = self.checks(self.explain("claude-code", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "Description cut")
        self.assertIn("1536", check["text"])

    def test_codex_names_only_is_the_default_mode(self):
        # hygiene_codex.py: Codex 0.176.0+ lists names only by default (openai/codex#67374).
        self.home_skill(".agents/skills")
        check = self.checks(self.explain("codex", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "Description not listed")
        self.assertIn("omit_skill_descriptions", check["fix"])

    def test_codex_descriptions_listed_fits(self):
        self.home_skill(".agents/skills")
        (self.home / ".codex").mkdir(parents=True, exist_ok=True)
        (self.home / ".codex/config.toml").write_text(
            "[features]\nomit_skill_descriptions = false\n", encoding="utf-8")
        check = self.checks(self.explain("codex", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "ok")
        self.assertEqual(check["word"], "Fits")

    def test_codex_invalid_config_is_unknown(self):
        self.home_skill(".agents/skills")
        (self.home / ".codex").mkdir(parents=True, exist_ok=True)
        (self.home / ".codex/config.toml").write_text("[[[", encoding="utf-8")
        check = self.checks(self.explain("codex", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "unknown")
        self.assertEqual(check["word"], "Unknown")

    def test_antigravity_shared_budget_is_unknown_when_it_fits(self):
        # docs/66 lines 3-7: one shared 20,000-token user customization budget.
        self.home_skill(".gemini/config/skills")
        check = self.checks(self.explain("antigravity", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "unknown")
        self.assertEqual(check["word"], "Unknown")
        self.assertIn("20,000", check["text"])
        self.assertIn("share", check["text"])

    def test_antigravity_over_budget_drops_the_largest_descriptions(self):
        target = document("deploy", "Does deploy. Use when testing. " + "x" * 1000)
        self.home_skill(".gemini/config/skills", "deploy", target)
        filler = "Does things. Use when testing. " + "y" * 900
        for index in range(150):
            self.home_skill(".gemini/config/skills", f"filler-{index:02d}",
                            document(f"filler-{index:02d}", filler))
        check = self.checks(self.explain("antigravity", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "warn")
        self.assertEqual(check["word"], "Description dropped")
        self.assertIn("20,000", check["text"])

    def test_antigravity_project_copy_is_unknown_with_a_reason(self):
        self.project_skill(".agents/skills")
        check = self.checks(self.explain("antigravity", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "unknown")
        self.assertIn("project", check["text"])

    def test_unreadable_copy_listing_is_unknown(self):
        folder = self.home_skill(".claude/skills", "deploy")
        (folder / "SKILL.md").write_bytes(b"\xff\xfe\x00broken")
        check = self.checks(self.explain("claude-code", skill="deploy"))["listing"]
        self.assertEqual(check["state"], "unknown")
        self.assertEqual(check["word"], "Unknown")
        self.assertIn("can’t tell how this skill fits", check["text"])


class TestCliExplainChecks(ChecksCase):
    def invoke(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--data-dir", str(self.data), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_json_output_includes_checks_only_with_skill(self):
        from sneck import skill_checks

        self.home_skill(".claude/skills")
        code, out, err = self.invoke(
            ["doctor", "--explain", "claude-code", "--project", str(self.project), "--skill", "deploy", "--json"])
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        report = json.loads(out)
        ids = [item["id"] for item in report["checks"]]
        self.assertIn("winner", ids)
        self.assertIn("header", ids)
        lines = skill_checks.text_lines(report["checks"])
        self.assertTrue(any(line.startswith("  winner:") for line in lines))
        code, out, _ = self.invoke(
            ["doctor", "--explain", "claude-code", "--project", str(self.project), "--json"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertNotIn("checks", json.loads(out))


class TestRestExplainChecks(ChecksCase):
    def setUp(self):
        super().setUp()
        from sneck.store import Store
        from sneck.webapp import WebAppServer

        self.store = Store()
        self.store.init_db()
        self.server = WebAppServer(self.store, port=0)
        self.base_url = f"http://127.0.0.1:{self.server.httpd.server_port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self):
        self.server.shutdown()
        self._thread.join(timeout=5)
        self.server.httpd.server_close()

    def get(self, path: str):
        try:
            with urllib.request.urlopen(self.base_url + path, timeout=15) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_rest_explain_with_skill_includes_checks_and_defers_listing(self):
        managed = self.store.data_dir / "project"
        write_skill(managed / ".claude/skills", "deploy", document("deploy", "Does deploy. Use when testing."))
        status, payload = self.get(
            f"/api/doctor?explain=claude-code&project={managed}&skill=deploy&listing=0")
        self.assertEqual(status, 200)
        checks = {item["id"]: item for item in payload["explain"]["checks"]}
        self.assertIn("winner", checks)
        self.assertNotIn("listing", checks)
        status, payload = self.get(
            f"/api/doctor?explain=claude-code&project={managed}&skill=deploy")
        self.assertEqual(status, 200)
        self.assertIn("listing", {item["id"] for item in payload["explain"]["checks"]})

    def test_invalid_listing_param_is_a_clean_400(self):
        status, payload = self.get("/api/doctor?explain=claude-code&skill=deploy&listing=maybe")
        self.assertEqual(status, 400)
        self.assertNotIn("Traceback", json.dumps(payload))

    def test_checks_redact_home_paths_over_http(self):
        self.home_skill(".agents/skills")
        managed = self.store.data_dir / "project2"
        managed.mkdir(parents=True, exist_ok=True)
        status, payload = self.get(
            f"/api/doctor?explain=codex&project={managed}&skill=deploy&listing=0")
        self.assertEqual(status, 200)
        report = payload["explain"]
        text = json.dumps(report)
        self.assertNotIn(str(self.home), text)
        checks = {item["id"]: item for item in report["checks"]}
        self.assertEqual(checks["winner"]["state"], "ok")
        self.assertEqual(checks["winner"]["evidence"]["path"], "<redacted>")
        self.assertEqual(checks["header"]["evidence"]["place"], "~/.agents/skills/deploy/SKILL.md")

    def test_unknown_agent_folder_discloses_no_place_over_http(self):
        self.home_skill(".cline/skills")
        status, payload = self.get(
            "/api/doctor?explain=cline&skill=deploy&listing=0")
        self.assertEqual(status, 200)
        report = payload["explain"]
        text = json.dumps(report)
        self.assertNotIn(str(self.home), text)
        checks = {item["id"]: item for item in report["checks"]}
        self.assertEqual(checks["header"]["evidence"]["path"], "<redacted>")
        self.assertIsNone(checks["header"]["evidence"]["place"])


def _node_why(body: str):
    """Load screen-why.js into Node with the small browser seams it uses."""
    script = (
        "const fs=require('fs'), vm=require('vm');"
        "let apiHandler=()=>Promise.resolve({explain:{}});"
        "const calls=[];"
        "const sandbox={console,URLSearchParams,setTimeout,clearTimeout,Promise};"
        "sandbox.window={};sandbox.window.window=sandbox.window;"
        "let component=null;"
        "sandbox.window.Sneck={register(fn){fn({component(name,options){component=options;}});},"
        "router:{skillHref(name,screen='',query){return '#/skills/'+encodeURIComponent(name)+(screen?'/'+screen:'');}}};"
        "sandbox.window.SkillManagerDomain={"
        "observeRecord(r){return {linkEscape:!!r.link_escape,notAddressable:r.addressable===false,"
        "malformedDocument:!!r.malformed,isDisabled:!!r.disabled};},"
        "api(url){calls.push(url);return apiHandler(url);}};"
        "sandbox.window.SkillsV2Model={settingBlocks:new Set(['off','deny']),"
        "agentMark(id,label){return {id,name:label||id,initials:String(label||id).slice(0,2).toUpperCase(),mark:''};},"
        "placeName(id,label,kind){const project=kind==='project'||String(id).startsWith('project-');"
        "if(!project)return label||id;const folder=String(label||'').replace(/^Project\\s+/i,'');"
        "return folder?'This project · '+folder:'This project';},"
        "homePath(p){return String(p||'');}};"
        "vm.createContext(sandbox);"
        "vm.runInContext(fs.readFileSync('sneck/webui/screen-why.js','utf8'),sandbox);"
        "const C=component.computed, M=component.methods;"
        "const makeCtx=(extra)=>Object.assign({name:'deploy',scopes:[],records:[],project:'',busy:false,error:'',"
        "readerHref:'',reports:new Map(),listingState:{},generation:0,checking:false,waitingForInventory:false,"
        "checked:false,discoveryError:false,copyStatus:'',$emit(){},$refs:{},"
        "checkDiscovery:M.checkDiscovery,loadListing:M.loadListing,checkAgain:M.checkAgain},extra||{});"
        "const places=(ctx)=>{ctx.places=C.places.call(ctx);return ctx.places;};"
        "const extraRows=(ctx)=>{places(ctx);return C.extraRows.call(ctx);};"
        "const answers=(ctx)=>{places(ctx);ctx.href=C.href.call(ctx);ctx.editHref=C.editHref.call(ctx);"
        "ctx.pending=C.pending.call(ctx);return C.answers.call(ctx);};"
        "const next=(ctx)=>{places(ctx);ctx.href=C.href.call(ctx);ctx.editHref=C.editHref.call(ctx);"
        "return C.next.call(ctx);};"
        "const status=(ctx)=>{ctx.listingPending=C.listingPending.call(ctx);ctx.pending=C.pending.call(ctx);"
        "return C.status.call(ctx);};"
        "const tick=()=>new Promise(r=>setTimeout(r,0));"
        f"const out=(async function(){{{body}}})();"
        "Promise.resolve(out).then(value=>console.log(JSON.stringify(value)))"
        ".catch(error=>{console.error(error);process.exit(1);});"
    )
    res = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8",
                         cwd=str(Path(__file__).resolve().parent.parent))
    if res.returncode != 0:
        raise AssertionError(f"node failed: {res.stderr.strip()}")
    return json.loads(res.stdout)


@unittest.skipUnless(NODE, "node is required")
class TestWhyScreenChecks(ChecksCase):
    SCOPES_JS = (
        "const scopeCC={id:'claude-code',label:'Claude Code',kind:'agent',exists:true,writable:true,"
        "availability:'writable',consumer:'claude-code',path:'/home/test/.claude/skills'};"
        "const scopePJ={id:'project-claude',label:'Project .claude',kind:'project',exists:true,writable:true,"
        "availability:'writable',consumer:'claude-code',path:'/home/test/project/.claude/skills'};"
        "const scopeCursor={id:'cursor',label:'Grok Build',kind:'agent',exists:true,writable:true,"
        "availability:'writable',consumer:'cursor',path:'/home/test/.cursor/skills'};"
        "const rec=(scope,path,over)=>Object.assign({name:'deploy',scope,scope_label:scope,"
        "description:'Does deploy. Use when testing.',disabled:0,malformed:false,addressable:true,"
        "content_hash:'h1',physical_path:path,path},over||{});"
        "const query=(project,listing)=>'/api/doctor?'+new URLSearchParams(Object.assign("
        "{explain:'claude-code',skill:'deploy',listing:listing?'1':'0'},project?{project}:{})).toString();"
    )

    def test_places_map_winner_checks_and_answers(self):
        out = _node_why(self.SCOPES_JS + """
        const copy='/home/test/.claude/skills/deploy';
        const records=[rec('claude-code',copy),rec('project-claude','/home/test/project/.claude/skills/deploy')];
        const checks=[
          {id:'winner',state:'ok',word:'One copy wins',text:'Claude Code uses the copy in ~/.claude/skills.',
           fix:null,evidence:{path:copy,line:null,source_url:'u'}},
          {id:'header',state:'ok',word:'Header fine',text:'Header is fine.',fix:null,
           evidence:{path:copy+'/SKILL.md',line:2,source_url:'u'}},
          {id:'description',state:'ok',word:'Description fine',text:'Description is fine.',fix:null,
           evidence:{path:copy+'/SKILL.md',line:3,source_url:'u'}}];
        const reports=new Map([
          [query('',false),{consumer:'claude-code',skill:'deploy',checks}],
          [query('/home/test/project',false),{consumer:'claude-code',skill:'deploy',
            checks:[checks[0],...checks.slice(1).map(c=>({...c,state:'unknown',word:'Unknown',evidence:null}))]}]]);
        const ctx=makeCtx({scopes:[scopeCC,scopePJ],records,reports,project:'/home/test/project'});
        const pl=places(ctx);
        const cc=pl.find(p=>p.id==='claude-code'), pj=pl.find(p=>p.id==='project-claude');
        const ans=answers(ctx), rows=extraRows(ctx).map(r=>r.id), nx=next(ctx);
        return {cc:cc.extra.winner.word, pj:pj.extra.winner.word, pjState:pj.extra.winner.state,
          rows, answers:ans.map(a=>[a.name,a.line,a.tone]), nextTitle:nx&&nx.title,
          nextHref:nx&&nx.linkHref, nextLabel:nx&&nx.linkLabel};""")
        self.assertEqual(out["cc"], "This copy wins")
        self.assertEqual(out["pj"], "Another copy wins")
        self.assertEqual(out["pjState"], "fail")
        self.assertIn("winner", out["rows"])
        self.assertNotIn("paths", out["rows"])
        self.assertIn("listing", out["rows"])
        self.assertEqual(out["answers"][0][1], "whether its settings allow it. Still checking the skill list…")
        self.assertEqual(out["answers"][0][2], "unknown")
        self.assertEqual(out["answers"][1][1], "Another copy wins")
        self.assertEqual(out["answers"][1][2], "fail")
        self.assertEqual(out["nextTitle"], "Another copy wins for this project’s .claude folder")
        self.assertEqual(out["nextHref"], "#/skills/deploy")
        self.assertEqual(out["nextLabel"], "Open skill page")

    def test_hidden_rows_and_first_failed_step_headline(self):
        out = _node_why(self.SCOPES_JS + """
        const copy='/home/test/.cursor/skills/deploy';
        const reports=new Map([['/api/doctor?'+new URLSearchParams({explain:'cursor',skill:'deploy',listing:'0'}),
          {consumer:'cursor',skill:'deploy',checks:[
            {id:'winner',state:'ok',word:'Only copy',text:'Grok Build has one copy.',fix:null,
             evidence:{path:copy,line:null,source_url:'u'}},
            {id:'description',state:'warn',word:'No when-to-use cue',
             text:'The description has no cue like Use ... when ....',fix:'Add a sentence such as Use this when ....',
             evidence:{path:copy+'/SKILL.md',line:3,source_url:'u'}}]}]]);
        const ctx=makeCtx({scopes:[scopeCursor],records:[rec('cursor',copy,{disabled:1})],reports});
        const ans=answers(ctx), rows=extraRows(ctx).map(r=>r.id), nx=next(ctx);
        return {rows, answer:ans[0], nextTitle:nx&&nx.title};""")
        self.assertEqual(out["rows"], ["winner", "description"])
        self.assertEqual(out["answer"]["line"], "Switched off in Sneck")
        self.assertEqual(out["answer"]["tone"], "fail")
        self.assertEqual(out["nextTitle"], "The file is switched off in Grok Build")

    def test_slow_listing_is_a_second_step_and_late_answers_are_ignored(self):
        out = _node_why(self.SCOPES_JS + """
        const copy='/home/test/.claude/skills/deploy';
        let resolveListing;
        apiHandler=(url)=>{
          if(url.includes('listing=1')) return new Promise(r=>{resolveListing=r;});
          return Promise.resolve({explain:{consumer:'claude-code',skill:'deploy',checks:[
            {id:'winner',state:'ok',word:'One copy wins',text:'Claude Code uses the copy.',fix:null,
             evidence:{path:copy,line:null,source_url:'u'}}]}});
        };
        const ctx=makeCtx({scopes:[scopeCC],records:[rec('claude-code',copy)]});
        const pending=M.checkDiscovery.call(ctx);
        await tick();
        const before=places(ctx)[0].extra.listing.word;
        const beforeStatus=status(ctx);
        resolveListing({explain:{consumer:'claude-code',skill:'deploy',checks:[
          {id:'listing',state:'ok',word:'Fits',text:'The listing fits.',fix:null,evidence:null}]}});
        await pending;
        const after=places(ctx)[0].extra.listing.word;
        // A slower first answer must not replace a newer answer.
        const resolvers=[];
        apiHandler=(url)=>{
          if(url.includes('listing=1')) return Promise.resolve({explain:{consumer:'claude-code',skill:'deploy',checks:[]}});
          return new Promise(r=>resolvers.push(r));
        };
        const ctx2=makeCtx({scopes:[scopeCC],records:[rec('claude-code',copy)]});
        const first=M.checkDiscovery.call(ctx2);
        await tick();
        const second=M.checkDiscovery.call(ctx2);
        await tick();
        resolvers[1]({explain:{consumer:'claude-code',skill:'deploy',checks:[
          {id:'winner',state:'ok',word:'One copy wins',text:'Second answer.',fix:null,evidence:{path:copy,line:null,source_url:'u'}}]}});
        await second;
        resolvers[0]({explain:{consumer:'claude-code',skill:'deploy',checks:[
          {id:'winner',state:'unknown',word:'Unknown',text:'Old answer.',fix:null,evidence:null}]}});
        await first;
        const kept=[...ctx2.reports.values()][0].checks.find(c=>c.id==='winner').text;
        return {before,beforeStatus,after,kept};""")
        self.assertEqual(out["before"], "Checking…")
        self.assertEqual(out["beforeStatus"], "Checking the listing budget…")
        self.assertEqual(out["after"], "Fits")
        self.assertEqual(out["kept"], "Second answer.")

    def test_no_loadable_copy_keeps_its_own_headline_and_pending_answers_wait(self):
        out = _node_why(self.SCOPES_JS + """
        const copy='/home/test/.claude/skills/deploy';
        const reports=new Map([[query('',false),{consumer:'claude-code',skill:'deploy',checks:[
          {id:'winner',state:'fail',word:'No loadable copy',
           text:"The copy in ~/.claude/skills can't be loaded because it is a link Sneck did not follow.",
           fix:'Open the skill page to repair or turn on the copy.',
           evidence:{path:copy,line:null,source_url:'u'}}]}]]);
        const ctx=makeCtx({scopes:[scopeCC],records:[rec('claude-code',copy,{link_escape:true})],reports});
        const nx=next(ctx), ans=answers(ctx);
        const waiting=makeCtx({scopes:[scopeCC],records:[rec('claude-code',copy)],checking:true});
        const pendingAns=answers(waiting);
        return {title:nx&&nx.title, line:ans[0].line, pending:pendingAns[0].line};""")
        self.assertEqual(out["title"], "No loadable copy in Claude Code")
        self.assertEqual(out["line"], "No loadable copy")
        self.assertEqual(out["pending"], "Checking…")

    def test_editor_link_for_a_refused_name_and_copy_path_for_settings(self):
        out = _node_why(self.SCOPES_JS + """
        const copy='/home/test/.claude/skills/deploy';
        const reports=new Map([[query('',false),{consumer:'claude-code',skill:'deploy',checks:[
          {id:'winner',state:'ok',word:'One copy wins',text:'Claude Code uses the copy.',fix:null,
           evidence:{path:copy,line:null,source_url:'u'}},
          {id:'name',state:'fail',word:'Name may be refused',
           text:"The folder is named 'deploy' but the frontmatter name is 'other'.",
           fix:'Rename the folder and the frontmatter name.',evidence:{path:copy+'/SKILL.md',line:2,source_url:'u'}}]}]]);
        const ctx=makeCtx({scopes:[scopeCC],records:[rec('claude-code',copy)],reports});
        const ans=answers(ctx), nx=next(ctx);
        const native={consumer:'claude-code',sources:[{source:'user',status:'ok',declared:'off'}],observed_setting:'off'};
        const reports2=new Map([[query('',false),{consumer:'claude-code',skill:'deploy',checks:[]}]]);
        const ctx2=makeCtx({scopes:[scopeCC],records:[rec('claude-code',copy,{native_state:native})],reports:reports2});
        const nx2=next(ctx2);
        return {answer:ans[0], nextTitle:nx&&nx.title, nextHref:nx&&nx.linkHref,
          nextLabel:nx&&nx.linkLabel, settingsTitle:nx2&&nx2.title, settingsPath:nx2&&nx2.path};""")
        self.assertEqual(out["answer"]["href"], "#/skills/deploy/edit")
        self.assertEqual(out["answer"]["linkLabel"], "Open editor")
        self.assertEqual(out["nextHref"], "#/skills/deploy/edit")
        self.assertEqual(out["nextLabel"], "Open editor")
        self.assertEqual(out["settingsTitle"], "Claude Code’s own settings turn this skill off")
        self.assertEqual(out["settingsPath"], "~/.claude/settings.json")


if __name__ == "__main__":
    unittest.main()
