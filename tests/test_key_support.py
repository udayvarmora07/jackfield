"""Contracts for the ignored-frontmatter hygiene finding (docs/29 H1, docs/34).

The finding is advisory: it reports a key that has a documented behavioural
effect in Claude Code when the consumer reading that scope documents no such
effect.  It never claims the key was rejected -- only the claude.ai upload and
Skills API surfaces are documented to reject unknown keys.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import tempfile
import unittest
from pathlib import Path

from sneck import ai_port, hygiene, key_support
from sneck.frontmatter import dump_frontmatter


def write_skill(root: Path, name: str, extra: dict | None = None,
                description: str = "Use this skill when doing the work.") -> Path:
    directory = root / name
    directory.mkdir(parents=True, exist_ok=True)
    frontmatter = {"name": name, "description": description}
    frontmatter.update(extra or {})
    (directory / "SKILL.md").write_text(
        dump_frontmatter(frontmatter) + "Body.\n", encoding="utf-8"
    )
    return directory


def record(directory: Path, scope: str, name: str = "deploy") -> dict:
    return {
        "name": name,
        "scope": scope,
        "scope_label": scope,
        "path": str(directory),
    }


def key_findings(report: dict) -> list[dict]:
    return [
        finding for finding in report["findings"]
        if finding["category"] == "ignored-frontmatter"
    ]


class TestDocumentedKeyTable(unittest.TestCase):
    def test_dotted_entry_documents_its_top_level_key(self):
        self.assertTrue(key_support.documents("opencode", "metadata"))

    def test_every_row_cites_its_source(self):
        for consumer in key_support.known_consumers():
            self.assertTrue(key_support.source(consumer).startswith("https://"))

    def test_grok_build_documents_its_frontmatter_keys(self):
        self.assertEqual(key_support.label("cursor"), "Grok Build (formerly Cursor)")
        self.assertEqual(key_support.source("cursor"),
                         "https://docs.grok.com/build/agents-window/skills")
        for key in ("name", "description", "icon", "color", "globs", "paths",
                    "metadata", "disable-model-invocation"):
            self.assertTrue(key_support.documents("cursor", key), key)
        self.assertFalse(key_support.documents("cursor", "some-unknown-key"))

    def test_antigravity_documents_disable_slash_command(self):
        self.assertTrue(key_support.documents("antigravity", "disable-slash-command"))
        self.assertFalse(key_support.documents("antigravity", "some-unknown-key"))


class TestIgnoredFrontmatterFinding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_codex_reports_the_key_with_its_own_switch(self):
        directory = write_skill(self.root, "deploy",
                                {"disable-model-invocation": True})
        report = hygiene.hygiene_report([record(directory, "codex")], scope="codex")
        findings = key_findings(report)
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding["severity"], "info")
        self.assertEqual(finding["evidence"]["key"], "disable-model-invocation")
        self.assertEqual(finding["evidence"]["not_documented_by"], ["Codex"])
        self.assertEqual(finding["evidence"]["documented_by"], [])
        self.assertIn("agents/openai.yaml", finding["explanation"])
        self.assertIn("policy.allow_implicit_invocation", finding["explanation"])
        self.assertIn("https://learn.chatgpt.com/docs/build-skills",
                      finding["evidence"]["sources"])
        self.assertIn("not a rejection claim", finding["explanation"])

    def test_claude_code_documents_the_key_so_nothing_is_reported(self):
        directory = write_skill(self.root, "deploy",
                                {"disable-model-invocation": True})
        report = hygiene.hygiene_report([record(directory, "claude-code")],
                                        scope="claude-code")
        self.assertEqual(key_findings(report), [])

    def test_shared_agents_scope_names_who_documents_the_key(self):
        directory = write_skill(self.root, "deploy",
                                {"disable-model-invocation": True})
        report = hygiene.hygiene_report([record(directory, "agents")], scope="agents")
        findings = key_findings(report)
        self.assertEqual(len(findings), 1)
        evidence = findings[0]["evidence"]
        self.assertEqual(evidence["documented_by"], ["Grok Build (formerly Cursor)", "OpenCode", "Zed"])
        self.assertEqual(
            evidence["not_documented_by"],
            ["Amp", "Antigravity", "Codex", "Gemini CLI", "Roo Code"],
        )

    def test_shared_agents_scope_names_who_does_not_document_a_key(self):
        directory = write_skill(self.root, "deploy", {"allowed-tools": ["Bash"]})
        report = hygiene.hygiene_report([record(directory, "agents")], scope="agents")
        evidence = key_findings(report)[0]["evidence"]
        self.assertEqual(evidence["documented_by"], [])
        self.assertEqual(
            evidence["not_documented_by"],
            ["Amp", "Antigravity", "Codex", "Grok Build (formerly Cursor)", "Gemini CLI",
             "OpenCode", "Roo Code", "Zed"],
        )

    def test_opencode_documents_disable_model_invocation(self):
        directory = write_skill(self.root, "deploy",
                                {"disable-model-invocation": True})
        report = hygiene.hygiene_report([record(directory, "opencode")],
                                        scope="opencode")
        self.assertEqual(key_findings(report), [])

    def test_non_behavioural_unknown_keys_are_not_reported(self):
        directory = write_skill(self.root, "deploy", {"some-custom-flag": True})
        report = hygiene.hygiene_report([record(directory, "codex")], scope="codex")
        self.assertEqual(key_findings(report), [])

    def test_cursor_documents_grok_build_keys(self):
        directory = write_skill(self.root, "deploy", {
            "icon": "bolt",
            "color": "green",
            "globs": ["**/*.py"],
            "paths": "**/*.ts",
            "metadata": {"owner": "me"},
            "disable-model-invocation": True,
        })
        report = hygiene.hygiene_report([record(directory, "cursor")], scope="cursor")
        self.assertEqual(key_findings(report), [])
        signals = {item["signal"] for item in report["unavailable_signals"]}
        self.assertNotIn("frontmatter-key-support", signals)

    def test_antigravity_documents_disable_slash_command_in_hygiene(self):
        directory = write_skill(self.root, "deploy", {"disable-slash-command": True})
        report = hygiene.hygiene_report([record(directory, "antigravity")],
                                        scope="antigravity")
        self.assertEqual(key_findings(report), [])

    def test_porting_facts_skip_documented_keys_and_flag_unknown_ones(self):
        documented = {
            "portable_frontmatter": {"name": "deploy", "description": "Use it.",
                                     "metadata": {"owner": "me"}},
            "frontmatter_extensions": {"icon": "bolt", "color": "green",
                                       "globs": ["**/*.py"], "paths": "**/*.ts"},
            "body": "",
        }
        self.assertEqual(ai_port.porting_facts(documented, "cursor"), [])
        antigravity = {
            "portable_frontmatter": {"name": "deploy", "description": "Use it."},
            "frontmatter_extensions": {"disable-slash-command": True},
            "body": "",
        }
        self.assertEqual(ai_port.porting_facts(antigravity, "antigravity"), [])
        for target, record_data in (("cursor", documented), ("antigravity", antigravity)):
            with_unknown = dict(record_data)
            with_unknown["frontmatter_extensions"] = {
                **record_data["frontmatter_extensions"], "some-unknown-key": True}
            facts = ai_port.porting_facts(with_unknown, target)
            self.assertEqual([fact["id"] for fact in facts], ["key:some-unknown-key"])
            self.assertFalse(facts[0]["documented_elsewhere"])

    def test_scopes_without_a_key_list_are_unavailable_not_silent(self):
        directory = write_skill(self.root, "deploy",
                                {"disable-model-invocation": True})
        report = hygiene.hygiene_report([record(directory, "global")], scope="global")
        self.assertEqual(key_findings(report), [])
        signals = {item["signal"]: item for item in report["unavailable_signals"]}
        self.assertIn("frontmatter-key-support", signals)
        self.assertIn("global", signals["frontmatter-key-support"]["explanation"])

    def test_findings_are_bounded_and_json_serializable(self):
        records = [
            record(write_skill(self.root, f"skill-{index}",
                               {"disable-model-invocation": True}),
                   "codex", name=f"skill-{index}")
            for index in range(105)
        ]
        report = hygiene.hygiene_report(records, scope="codex")
        findings = key_findings(report)
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(len(finding["instances"]), hygiene.MAX_GROUP_INSTANCES)
        self.assertTrue(finding["evidence"]["instances_truncated"])
        self.assertEqual(finding["evidence"]["instances_total"], 105)
        json.dumps(report)


if __name__ == "__main__":
    unittest.main()
