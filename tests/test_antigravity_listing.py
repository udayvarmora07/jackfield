"""Antigravity's shared 20,000-token user customization budget (docs/66)."""
from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from sneck import cli_render, hygiene, loader

DOC = "---\nname: {n}\ndescription: {d}\n---\nBody.\n"


class AntigravityListingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name).resolve()
        self.root = self.home / ".gemini" / "config" / "skills"
        self.root.mkdir(parents=True)

    def skill(self, name: str, description: str = "Use when testing.") -> Path:
        folder = self.root / name
        folder.mkdir()
        (folder / "SKILL.md").write_text(DOC.format(n=name, d=description), encoding="utf-8")
        return folder

    def report(self, scope: str = "antigravity"):
        records = loader.scan_dir(self.root, annotate_paths=True)
        for record in records:
            record["scope"] = "antigravity"
        return hygiene.hygiene_report(records, scope=scope, home=self.home)

    def findings(self, report):
        return [f for f in report["findings"] if f["category"] == "antigravity-listing-budget"]

    def test_within_observed_skills_has_no_finding_and_redacts_paths(self):
        self.skill("one")
        section = self.report()["antigravity_listing"]
        self.assertEqual(section["budget_tokens"], 20000)
        self.assertEqual(section["listed_skills"], 1)
        self.assertGreater(section["listing_tokens_estimate"], 0)
        self.assertEqual(section["status"], "unknown")
        self.assertTrue(section["shared_budget_unobserved"])
        self.assertTrue(section["entries"][0]["path"].startswith("~"))
        self.assertNotIn(str(self.home), json.dumps(section))
        self.assertEqual(self.findings(self.report()), [])

    def test_over_budget_lists_largest_eviction_candidates_and_finding(self):
        for index in range(120):
            self.skill(f"skill-{index:03d}", "Use when " + "x" * 991)
        report = self.report()
        section = report["antigravity_listing"]
        self.assertEqual(section["listed_skills"], 120)
        self.assertEqual(section["entries_total"], 120)
        self.assertEqual(len(section["entries"]), hygiene.MAX_GROUP_INSTANCES)
        self.assertTrue(section["entries_truncated"])
        self.assertGreater(section["listing_tokens_estimate"], 20000)
        self.assertEqual(section["status"], "over_budget_estimate")
        self.assertEqual(section["tokens_to_free"],
                         section["listing_tokens_estimate"] - 20000)
        self.assertTrue(section["eviction_order"])
        tokens = [entry["tokens"] for entry in section["entries"]]
        self.assertEqual(tokens, sorted(tokens, reverse=True))
        found = self.findings(report)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["severity"], "info")
        self.assertEqual(found[0]["evidence"]["budget_tokens"], 20000)
        self.assertTrue(found[0]["evidence"]["shared_budget_unobserved"])

    def test_disabled_skills_are_excluded_and_other_scopes_observe_nothing(self):
        kept = self.skill("kept")
        off = self.skill("off")
        (off / "SKILL.md").rename(off / "SKILL.md.disabled")
        section = self.report()["antigravity_listing"]
        self.assertEqual(section["listed_skills"], 1)
        self.assertEqual(section["excluded"]["disabled"], 1)
        self.assertEqual(section["entries"][0]["name"], kept.name)
        other = self.report(scope="codex")["antigravity_listing"]
        self.assertEqual(other["instances_observed"], 0)
        self.assertEqual(other["status"], "no_instances")

    def test_terminal_line_states_budget_and_is_silent_without_instances(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_antigravity_listing_text({
                "status": "over_budget_estimate", "listed_skills": 120,
                "listing_tokens_estimate": 21360, "budget_tokens": 20000})
            cli_render.render_antigravity_listing_text({"status": "no_instances"})
        self.assertEqual(out.getvalue().count("\n"), 1)
        self.assertIn("~21,360 tokens vs 20,000 shared budget", out.getvalue())

    def test_shared_defaults_skip_nested_folders_and_defer_to_personal_skill(self):
        kept = self.skill("duplicate")
        shared = self.home / ".agents" / "skills"
        for folder in (shared / "duplicate", shared / "group" / "nested", shared / "shared"):
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(DOC.format(n=folder.name, d="Use when testing."), encoding="utf-8")
        records = loader.scan_dir(self.root, annotate_paths=True)
        records[0]["scope"] = "antigravity"
        shared_records = loader.scan_dir(shared, recursive=True)
        for record in shared_records:
            record["scope"] = "agents"
        section = hygiene.hygiene_report(
            records + shared_records, scope="all", home=self.home,
        )["antigravity_listing"]
        self.assertEqual(section["listed_skills"], 2)
        self.assertEqual(section["excluded"]["shadowed"], 1)
        entries = {entry["name"]: entry for entry in section["entries"]}
        self.assertEqual(set(entries), {"duplicate", "shared"})
        self.assertEqual(entries["duplicate"]["scope"], "antigravity")
        self.assertTrue(entries["duplicate"]["path"].endswith(kept.name))


if __name__ == "__main__":
    unittest.main()
