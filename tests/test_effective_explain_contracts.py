"""Effective-resolution diagnostic contracts (issue #12).

Pins the read-only ``doctor --explain CONSUMER --project DIR`` diagnostic:

* per-consumer precedence is derived at read time from filesystem facts and
  cited to the primary source recorded in
  ``docs/12-agent-root-discovery-2026-09-08.md`` (Command Code six-way order,
  Codex no-merge, Claude triple plus both-load);
* a consumer with no recorded order returns ``undocumented-precedence`` and an
  unknown consumer returns ``unknown-consumer`` — never a guess;
* a missing project directory returns ``missing-project``;
* nothing is written: no file changes, no SQLite database appears, no
  ``effective_state`` other than ``unresolved`` is claimed.

All state lives in an isolated temporary HOME/data directory.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from skillsmgr import cli, effective
from skillsmgr.frontmatter import dump_frontmatter


def document(name: str, description: str) -> str:
    return dump_frontmatter({"name": name, "description": description}) + "Body.\n"


def skill(root: Path, name: str, description: str) -> Path:
    target = root / name
    target.mkdir(parents=True, exist_ok=True)
    (target / "SKILL.md").write_text(document(name, description), encoding="utf-8")
    return target


def tree_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        digest.update(str(path.relative_to(root)).encode("utf-8"))
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


class ExplainCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"
        self.project = self.base / "project"
        self.data = self.base / "data"
        self.home.mkdir()
        self.project.mkdir()
        self._old_home = os.environ.get("HOME")
        self._old_data = os.environ.get("SKILLS_MANAGER_DATA")
        os.environ["HOME"] = str(self.home)
        os.environ["SKILLS_MANAGER_DATA"] = str(self.data)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for key, old in (("HOME", self._old_home),
                         ("SKILLS_MANAGER_DATA", self._old_data)):
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    def home_skill(self, rel: str, name: str = "deploy", description="user copy") -> Path:
        return skill(self.home / rel, name, description)

    def project_skill(self, rel: str, name: str = "deploy", description="project copy") -> Path:
        return skill(self.project / rel, name, description)

    def invoke(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--data-dir", str(self.data), *argv])
        return code, out.getvalue(), err.getvalue()

    def explain(self, consumer: str, **kwargs) -> dict:
        return effective.explain(consumer, str(self.project), **kwargs)

    def winner_path(self, report: dict, name: str = "deploy") -> str | None:
        winner = report["skills"][name]["winner"]
        return winner["path"] if winner else None


class TestCommandCodeSixWayOrder(ExplainCase):
    def test_nested_scope_discovers_grouped_skills_and_stops_at_a_skill(self):
        project = self.project_skill(".commandcode/skills/group")
        self.project_skill(".commandcode/skills/group/deploy/references", name="example")
        user = self.home_skill(".commandcode/skills/category")
        self.home_skill(".agents/skills/team", name="review")

        report = self.explain("commandcode")
        self.assertEqual(self.winner_path(report), str(project.resolve()))
        self.assertEqual([row["path"] for row in report["skills"]["deploy"]["shadowed"]],
                         [str(user.resolve())])
        self.assertEqual(set(report["skills"]), {"deploy", "review"})

    def test_project_commandcode_beats_every_lower_tier(self):
        expected = self.project_skill(".commandcode/skills", description="winner")
        self.project_skill(".agents/skills")
        self.home_skill(".commandcode/skills")
        self.home_skill(".agents/skills")
        report = self.explain("commandcode")
        self.assertEqual(report["resolution"], "resolved")
        self.assertEqual(report["skills"]["deploy"]["winner_tier"], "project-commandcode")
        self.assertEqual(self.winner_path(report), str(expected))
        shadowed = {item["tier"] for item in report["skills"]["deploy"]["shadowed"]}
        self.assertEqual(shadowed, {"project-agents", "user-commandcode", "user-agents"})

    def test_project_agents_beats_user_roots(self):
        expected = self.project_skill(".agents/skills", description="winner")
        self.home_skill(".commandcode/skills")
        self.home_skill(".agents/skills")
        report = self.explain("commandcode")
        self.assertEqual(report["skills"]["deploy"]["winner_tier"], "project-agents")
        self.assertEqual(self.winner_path(report), str(expected))

    def test_user_commandcode_beats_user_agents(self):
        expected = self.home_skill(".commandcode/skills", description="winner")
        self.home_skill(".agents/skills")
        report = self.explain("commandcode")
        self.assertEqual(report["skills"]["deploy"]["winner_tier"], "user-commandcode")
        self.assertEqual(self.winner_path(report), str(expected))

    def test_user_agents_wins_when_nothing_else_exists(self):
        expected = self.home_skill(".agents/skills", description="winner")
        report = self.explain("commandcode")
        self.assertEqual(report["skills"]["deploy"]["winner_tier"], "user-agents")
        self.assertEqual(self.winner_path(report), str(expected))

    def test_unobservable_extras_and_bundled_tiers_are_warned_not_guessed(self):
        self.project_skill(".commandcode/skills")
        report = self.explain("commandcode")
        self.assertEqual(report["unobservable_tiers"], ["extras", "bundled"])
        self.assertEqual(len(report["warnings"]), 2)
        self.assertIn("extras", " ".join(report["warnings"]))

    def test_skill_filter_narrows_the_report(self):
        self.project_skill(".commandcode/skills", name="deploy")
        self.project_skill(".commandcode/skills", name="review")
        report = self.explain("commandcode", skill="deploy")
        self.assertEqual(list(report["skills"]), ["deploy"])
        self.assertEqual(self.explain("commandcode")["skill_count"], 2)


class TestCodexNoMerge(ExplainCase):
    def test_no_winner_is_elected_and_both_copies_are_reported(self):
        repo = self.project_skill(".agents/skills", description="repo copy")
        user = self.home_skill(".agents/skills", description="user copy")
        report = self.explain("codex")
        self.assertEqual(report["resolution"], "no-merge")
        self.assertEqual(report["policy"], "no-merge")
        entry = report["skills"]["deploy"]
        self.assertIsNone(entry["winner"])
        self.assertIsNone(entry["winner_tier"])
        self.assertEqual(entry["shadowed"], [])
        self.assertEqual(
            {item["path"] for item in entry["candidates"]},
            {str(repo), str(user)},
        )
        self.assertIn("do not merge", entry["reason"])

    def test_facade_codex_root_never_wins_and_is_warned(self):
        facade = self.home_skill(".codex/skills", description="facade copy")
        self.project_skill(".agents/skills", description="repo copy")
        report = self.explain("codex")
        warnings = " ".join(report["warnings"])
        self.assertIn("compatibility-only", warnings)
        self.assertIn("codex", warnings)
        self.assertIn("deploy", warnings)
        candidates = {item["path"] for item in report["skills"]["deploy"]["candidates"]}
        self.assertNotIn(str(facade), candidates)

    def test_documented_admin_root_is_reported(self):
        tiers = {tier["id"]: tier for tier in self.explain("codex")["tiers"]}
        self.assertEqual(tiers["admin"]["roots"], [str(Path("/etc/codex/skills"))])
        self.assertEqual(tiers["system"]["path_known"], False)


class TestClaudeTripleAndBothLoad(ExplainCase):
    def test_personal_beats_project(self):
        personal = self.home_skill(".claude/skills", description="personal")
        self.project_skill(".claude/skills", description="project")
        report = self.explain("claude-code")
        self.assertEqual(report["skills"]["deploy"]["winner_tier"], "personal")
        self.assertEqual(self.winner_path(report), str(personal))
        shadowed = [item["path"] for item in report["skills"]["deploy"]["shadowed"]]
        self.assertEqual(shadowed, [str(self.project / ".claude/skills/deploy")])

    def test_project_wins_when_no_personal_copy_exists(self):
        project = self.project_skill(".claude/skills", description="project")
        report = self.explain("claude-code")
        self.assertEqual(report["skills"]["deploy"]["winner_tier"], "project")
        self.assertEqual(self.winner_path(report), str(project))

    def test_nested_project_copy_both_loads_instead_of_being_shadowed(self):
        self.project_skill(".claude/skills", description="project")
        nested = self.project_skill("apps/web/.claude/skills", description="nested")
        report = self.explain("claude-code")
        entry = report["skills"]["deploy"]
        self.assertEqual(entry["winner_tier"], "project")
        self.assertNotIn(
            str(nested),
            [item["path"] for item in entry["shadowed"]],
        )
        self.assertEqual(
            [item["path"] for item in entry["also_loads"]],
            [str(nested)],
        )
        self.assertIn("both load", entry["also_loads_reason"])

    def test_unobservable_enterprise_tier_is_reported(self):
        self.home_skill(".claude/skills")
        report = self.explain("claude-code")
        self.assertIn("enterprise", report["unobservable_tiers"])
        self.assertIn("provisional", " ".join(report["warnings"]))


class TestGeminiOrderAndUndocumentedConsumers(ExplainCase):
    def test_standalone_gemini_skill_uses_document_name_and_location(self):
        target = self.project / ".gemini/skills/SKILL.md"
        target.parent.mkdir(parents=True)
        target.write_text(document("root-skill", "Standalone workspace skill"), encoding="utf-8")
        self.home_skill(".agents/skills", name="root-skill")
        self.project_skill(".gemini/skills", name="child-skill")
        before = tree_digest(self.base)

        report = self.explain("gemini")
        self.assertEqual(set(report["skills"]), {"root-skill", "child-skill"})
        winner = report["skills"]["root-skill"]["winner"]
        self.assertEqual(winner["path"], str(target))
        self.assertTrue(winner["read_only"])
        self.assertEqual(winner["description"], "Standalone workspace skill")
        self.assertEqual(tree_digest(self.base), before)

    def test_standalone_gemini_observations_obey_managed_roots(self):
        private = self.home / ".gemini/skills/SKILL.md"
        private.parent.mkdir(parents=True)
        private.write_text(document("private-standalone", "SYNTHETIC PRIVATE DESCRIPTION"), encoding="utf-8")
        visible = self.project / ".agents/skills/SKILL.md"
        visible.parent.mkdir(parents=True)
        visible.write_text(document("visible-standalone", "Shared workspace skill"), encoding="utf-8")

        report = self.explain("gemini", allowed_root=self.project)
        self.assertEqual(set(report["skills"]), {"visible-standalone"})
        self.assertNotIn("SYNTHETIC PRIVATE DESCRIPTION", json.dumps(report))
        self.assertEqual(self.winner_path(report, "visible-standalone"), str(visible))

    def test_gemini_prefers_the_agents_folder_at_each_level(self):
        """https://geminicli.com/docs/cli/skills/ ("Precedence and aliases")."""
        for place, winner_tier in ((self.home_skill, "user-agents"), (self.project_skill, "workspace-agents")):
            with self.subTest(tier=winner_tier):
                gemini = place(".gemini/skills", description="a")
                shared = place(".agents/skills", description="b")
                report = self.explain("gemini")
                entry = report["skills"]["deploy"]
                self.assertEqual((entry["resolution"], entry["winner_tier"]), ("resolved", winner_tier))
                self.assertEqual(self.winner_path(report), str(shared))
                self.assertIn(str(gemini), [item["path"] for item in entry["shadowed"]])

    def test_gemini_workspace_folder_beats_the_shared_home_folder(self):
        workspace = self.project_skill(".gemini/skills", description="workspace")
        self.home_skill(".agents/skills", description="home")
        self.assertEqual(self.winner_path(self.explain("gemini")), str(workspace))

    def test_workspace_beats_user(self):
        workspace = self.project_skill(".gemini/skills", description="workspace")
        self.home_skill(".gemini/skills", description="user")
        report = self.explain("gemini")
        self.assertEqual(report["skills"]["deploy"]["winner_tier"], "workspace")
        self.assertEqual(self.winner_path(report), str(workspace))

    def antigravity(self):
        return self.explain("antigravity")["skills"]["deploy"]

    def test_antigravity_project_beats_its_own_home_folder(self):
        """https://antigravity.google/docs/customization-discovery ("Which customization wins")."""
        project = self.project_skill(".agents/skills", description="project")
        self.home_skill(".gemini/config/skills", description="home")
        self.home_skill(".agents/skills", description="shared")
        entry = self.antigravity()
        self.assertEqual((entry["resolution"], entry["winner_tier"]), ("resolved", "project"))
        self.assertEqual(entry["winner"]["path"], str(project))
        self.assertEqual({item["tier"] for item in entry["shadowed"]}, {"user", "user-agents"})

    def test_antigravity_home_folder_beats_the_shared_folder(self):
        own = self.home_skill(".gemini/config/skills", description="own")
        self.home_skill(".agents/skills", description="shared")
        entry = self.antigravity()
        self.assertEqual((entry["resolution"], entry["winner"]["path"]), ("resolved", str(own)))

    def test_antigravity_names_no_winner_where_its_maker_names_none(self):
        self.project_skill(".agents/skills", description="project")
        self.home_skill(".agents/skills", description="shared")
        entry = self.antigravity()
        self.assertEqual((entry["resolution"], entry["winner"]), ("ambiguous", None))
        self.assertEqual({item["tier"] for item in entry["candidates"]}, {"project", "user-agents"})
        self.assertEqual(entry["shadowed"], [])
        self.assertIn("no order", entry["reason"])

    def test_antigravity_terminal_and_app_can_load_different_copies(self):
        self.home_skill(".gemini/skills", description="terminal")
        self.home_skill(".gemini/config/skills", description="app")
        self.home_skill(".agents/skills", description="shared")
        entry = self.antigravity()
        self.assertEqual((entry["resolution"], entry["winner"]), ("ambiguous", None))
        self.assertEqual({item["tier"] for item in entry["candidates"]}, {"terminal", "user"})
        self.assertEqual([item["tier"] for item in entry["shadowed"]], ["user-agents"])
        self.assertIn("the app does not read", entry["reason"])

    def test_antigravity_reads_one_folder_deep(self):
        self.home_skill(".gemini/config/skills/group", name="nested")
        self.assertNotIn("nested", self.explain("antigravity")["skills"])

    def test_undocumented_consumer_reports_no_order(self):
        self.home_skill(".cursor/skills")
        self.project_skill(".cursor/skills")
        report = self.explain("cursor")
        self.assertEqual(report["resolution"], "undocumented-precedence")
        entry = report["skills"]["deploy"]
        self.assertIsNone(entry["winner"])
        self.assertEqual(len(entry["candidates"]), 2)
        self.assertIn("no winner is elected", entry["reason"])

    def test_unknown_consumer_is_explicit_and_never_a_guess(self):
        report = self.explain("not-a-consumer")
        self.assertEqual(report["resolution"], "unknown-consumer")
        self.assertEqual(report["known_consumers"], sorted(effective.known_consumers()))
        self.assertNotIn("skills", report)
        self.assertIn("no order is guessed", report["reason"])

    def test_empty_consumer_is_rejected_without_raising(self):
        report = effective.explain("   ")
        self.assertEqual(report["resolution"], "unknown-consumer")

    def test_missing_project_is_reported(self):
        report = effective.explain("codex", str(self.base / "nope"))
        self.assertEqual(report["resolution"], "missing-project")
        self.assertIn("does not exist", report["reason"])


class TestOverallResolutionHonesty(ExplainCase):
    """The top-level verdict must not contradict the entries under it."""

    def test_a_report_whose_only_skill_has_no_instance_is_not_resolved(self):
        target = self.project_skill(".claude/skills")
        (target / "SKILL.md").rename(target / "SKILL.md.disabled")

        report = self.explain("claude-code")

        self.assertEqual(report["skills"]["deploy"]["resolution"], "no-instances")
        self.assertEqual(report["resolution"], "no-instances")

    def test_no_instances_anywhere_is_reported_as_such(self):
        report = self.explain("claude-code")

        self.assertEqual(report["skills"], {})
        self.assertEqual(report["resolution"], "no-instances")

    def test_a_mix_of_resolved_and_empty_skills_is_partially_resolved(self):
        self.project_skill(".claude/skills", name="deploy", description="resolvable")
        target = self.project_skill(".claude/skills", name="review", description="disabled")
        (target / "SKILL.md").rename(target / "SKILL.md.disabled")

        report = self.explain("claude-code")

        self.assertEqual(report["skills"]["deploy"]["resolution"], "resolved")
        self.assertEqual(report["skills"]["review"]["resolution"], "no-instances")
        self.assertEqual(report["resolution"], "partially-resolved")

    def test_a_nested_only_copy_is_loadable_not_no_instances(self):
        self.project_skill(
            "apps/web/.claude/skills", name="review", description="nested only"
        )

        report = self.explain("claude-code")

        entry = report["skills"]["review"]
        self.assertEqual(len(entry["also_loads"]), 1)
        self.assertEqual(entry["resolution"], "both-load-only")
        self.assertEqual(entry["candidates"], entry["also_loads"])
        self.assertNotIn("no loadable instance", entry["reason"])
        self.assertEqual(report["resolution"], "both-load-only")

    def test_nested_only_alongside_an_ordered_winner_is_partially_resolved(self):
        self.project_skill(".claude/skills", name="deploy", description="ordered")
        self.project_skill(
            "apps/web/.claude/skills", name="review", description="nested only"
        )

        report = self.explain("claude-code")

        self.assertEqual(report["skills"]["deploy"]["resolution"], "resolved")
        self.assertEqual(report["skills"]["review"]["resolution"], "both-load-only")
        self.assertEqual(report["resolution"], "partially-resolved")


class TestPhysicalRootDeduplication(ExplainCase):
    """An alias is not a second root (ADR-002 invariant 1)."""

    def test_aliased_roots_in_one_tier_are_not_a_false_ambiguity(self):
        self.project_skill(".agents/skills", name="deploy", description="the one file")
        (self.project / ".gemini").mkdir(parents=True)
        (self.project / ".gemini/skills").symlink_to(
            self.project / ".agents/skills", target_is_directory=True
        )

        report = self.explain("gemini")

        entry = report["skills"]["deploy"]
        self.assertEqual(len(entry["candidates"]), 1)
        self.assertEqual(entry["resolution"], "resolved")

    def test_a_winner_is_never_reported_as_its_own_shadowed_copy(self):
        personal = self.home_skill(".claude/skills", description="personal")
        (self.project / ".claude").mkdir(parents=True)
        (self.project / ".claude/skills").symlink_to(
            self.home / ".claude/skills", target_is_directory=True
        )
        self.assertTrue(personal.is_dir())

        report = self.explain("claude-code")

        entry = report["skills"]["deploy"]
        self.assertEqual(entry["winner_tier"], "personal")
        self.assertEqual(entry["shadowed"], [])
        self.assertEqual(
            os.path.realpath(self.winner_path(report)), os.path.realpath(str(personal))
        )

    def test_an_aliased_root_is_recorded_rather_than_silently_dropped(self):
        self.project_skill(".agents/skills", name="deploy")
        (self.project / ".gemini").mkdir(parents=True)
        (self.project / ".gemini/skills").symlink_to(
            self.project / ".agents/skills", target_is_directory=True
        )

        report = self.explain("gemini")

        aliased = [
            alias for tier in report["tiers"] for alias in tier["aliases"]
        ]
        self.assertEqual(len(aliased), 1)
        self.assertTrue(os.path.samefile(aliased[0], self.project / ".agents/skills"))


class TestInstanceStatesAndSkips(ExplainCase):
    def test_disabled_copy_is_skipped_with_a_reason(self):
        target = self.project_skill(".commandcode/skills")
        (target / "SKILL.md").rename(target / "SKILL.md.disabled")
        report = self.explain("commandcode")
        entry = report["skills"]["deploy"]
        self.assertEqual(entry["resolution"], "no-instances")
        self.assertIn("only disabled or invalid copies were found", entry["reason"])
        tier = next(t for t in report["tiers"] if t["id"] == "project-commandcode")
        self.assertEqual(tier["instances"], [])
        self.assertEqual(tier["skipped"][0]["state"], "disabled")
        self.assertIn("SKILL.md.disabled", tier["skipped"][0]["skipped_reason"])

    def test_invalid_document_cannot_win(self):
        self.project_skill(".commandcode/skills", description="broken")
        broken = self.project / ".commandcode/skills/deploy/SKILL.md"
        broken.write_text("---\nname: [broken\n---\nbody\n", encoding="utf-8")
        fallback = self.project_skill(".agents/skills", description="healthy")
        report = self.explain("commandcode")
        entry = report["skills"]["deploy"]
        self.assertEqual(entry["winner_tier"], "project-agents")
        self.assertEqual(self.winner_path(report), str(fallback))
        tier = next(t for t in report["tiers"] if t["id"] == "project-commandcode")
        self.assertEqual(tier["skipped"][0]["state"], "invalid")

    def test_undecodable_document_is_skipped_not_fatal(self):
        target = self.project_skill(".commandcode/skills")
        with (target / "SKILL.md").open("ab") as handle:
            handle.write(b"caf\xe9\n")
        fallback = self.project_skill(".agents/skills", description="healthy")
        report = self.explain("commandcode")
        self.assertEqual(self.winner_path(report), str(fallback))
        tier = next(t for t in report["tiers"] if t["id"] == "project-commandcode")
        self.assertEqual(tier["skipped"][0]["state"], "invalid")
        self.assertIn("not valid UTF-8", tier["skipped"][0]["decode_error"])

    def test_every_instance_reports_unresolved_effective_state(self):
        self.project_skill(".commandcode/skills")
        report = self.explain("commandcode")
        self.assertEqual(report["effective_state"], "unresolved")
        for tier in report["tiers"]:
            for instance in tier["instances"]:
                self.assertEqual(instance["effective_state"], "unresolved")


class TestReadOnlyGuarantees(ExplainCase):
    def test_diagnostic_writes_nothing(self):
        self.home_skill(".agents/skills")
        self.project_skill(".commandcode/skills")
        before = tree_digest(self.base)
        for consumer in effective.known_consumers():
            effective.explain(consumer, str(self.project))
        self.assertEqual(tree_digest(self.base), before)

    def test_result_declares_read_only_and_no_persistence(self):
        report = self.explain("commandcode")
        self.assertTrue(report["read_only"])
        self.assertTrue(report["persists_nothing"])


class TestCliExplainSurface(ExplainCase):
    def test_text_output_names_the_winner_and_the_source(self):
        winner = self.project_skill(".commandcode/skills", description="winner")
        self.project_skill(".agents/skills", description="loser")
        code, out, err = self.invoke(
            ["doctor", "--explain", "commandcode", "--project", str(self.project)]
        )
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(err, "")
        self.assertIn("effective resolution for consumer", out)
        self.assertIn(str(winner), out)
        self.assertIn("shadowed by project-commandcode", out)
        self.assertIn("https://commandcode.ai/docs/skills", out)

    def test_json_output_is_the_report(self):
        self.project_skill(".commandcode/skills")
        code, out, err = self.invoke(
            ["doctor", "--explain", "commandcode", "--project", str(self.project), "--json"]
        )
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(err, "")
        report = json.loads(out)
        self.assertEqual(report["consumer"], "commandcode")
        self.assertEqual(report["resolution"], "resolved")

    def test_unknown_consumer_exits_one_with_a_clean_message(self):
        code, out, err = self.invoke(
            ["doctor", "--explain", "nope", "--project", str(self.project)]
        )
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertEqual(out, "")
        self.assertIn("no recorded precedence row", err)
        self.assertIn("known consumers", err)
        self.assertNotIn("Traceback", err)

    def test_missing_project_exits_one_with_a_clean_message(self):
        code, _, err = self.invoke(
            ["doctor", "--explain", "codex", "--project", str(self.base / "nope")]
        )
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("does not exist", err)
        self.assertNotIn("Traceback", err)

    def test_skill_flag_limits_the_report(self):
        self.project_skill(".commandcode/skills", name="deploy")
        self.project_skill(".commandcode/skills", name="review")
        code, out, _ = self.invoke(
            ["doctor", "--explain", "commandcode", "--project", str(self.project),
             "--skill", "review", "--json"]
        )
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(list(json.loads(out)["skills"]), ["review"])

    def test_plain_doctor_payload_is_unchanged(self):
        code, out, _ = self.invoke(["doctor", "--json"])
        self.assertEqual(code, cli.EXIT_OK)
        report = json.loads(out)
        self.assertNotIn("explain", report)
        self.assertIn("filesystem_index_drift", report)


class TestRestExplainSurface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from skillsmgr.store import Store
        from skillsmgr.webapp import WebAppServer

        cls.tmp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.tmp.name)
        cls.home = cls.base / "home"
        cls.project = cls.base / "project"
        cls.home.mkdir()
        cls.project.mkdir()
        skill(cls.project / ".commandcode/skills", "deploy", "winner")
        skill(cls.project / ".agents/skills", "deploy", "loser")
        cls._old_home = os.environ.get("HOME")
        cls._old_data = os.environ.get("SKILLS_MANAGER_DATA")
        os.environ["HOME"] = str(cls.home)
        os.environ["SKILLS_MANAGER_DATA"] = str(cls.base / "data")
        store = Store()
        store.init_db()
        cls.server = WebAppServer(store, port=0)
        cls.base_url = f"http://127.0.0.1:{cls.server.httpd.server_port}"
        cls._thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls._thread.join(timeout=5)
        cls.server.httpd.server_close()
        cls.tmp.cleanup()
        for key, old in (("HOME", cls._old_home), ("SKILLS_MANAGER_DATA", cls._old_data)):
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    @classmethod
    def get(cls, path: str):
        with urllib.request.urlopen(cls.base_url + path, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_doctor_explain_query_refuses_a_project_outside_the_managed_roots(self):
        # SEC-2/SEC-3: ``project`` comes from an unauthenticated query string.
        status, payload = self.get(
            f"/api/doctor?explain=commandcode&project={self.project}"
        )
        self.assertEqual(status, 200)
        report = payload["explain"]
        self.assertEqual(report["consumer"], "commandcode")
        self.assertEqual(report["resolution"], "project-outside-managed-roots")
        self.assertNotIn(str(self.project), json.dumps(report))
        self.assertNotIn(str(self.home), json.dumps(report))
        self.assertNotIn(str(self.server.httpd.store.data_dir), json.dumps(report))
        self.assertTrue(report["paths_redacted"])

    def test_doctor_explain_redacts_paths_below_the_data_directory(self):
        # Inside the boundary the diagnostic still works, but the real
        # agent-scope roots below $HOME are redacted rather than disclosed.
        managed = self.server.httpd.store.data_dir / "project"
        skill(managed / ".commandcode/skills", "deploy", "winner")
        status, payload = self.get(f"/api/doctor?explain=commandcode&project={managed}")
        self.assertEqual(status, 200)
        report = payload["explain"]
        self.assertEqual(report["resolution"], "resolved")
        self.assertEqual(
            report["skills"]["deploy"]["winner_tier"], "project-commandcode"
        )
        self.assertIn(str(managed), report["project"])
        text = json.dumps(report)
        self.assertNotIn(str(self.home), text)
        self.assertNotIn("<redacted>", report["project"])

    def test_doctor_explain_redacts_the_real_agent_root_paths(self):
        # SEC-3: no path below the real ``~/.agents/skills`` may reach the caller.
        skill(self.home / ".agents" / "skills", "deploy", "private workflow detail")
        managed = self.server.httpd.store.data_dir / "project2"
        managed.mkdir(parents=True, exist_ok=True)
        status, payload = self.get(f"/api/doctor?explain=codex&project={managed}")
        self.assertEqual(status, 200)
        report = payload["explain"]
        text = json.dumps(report)
        self.assertNotIn(str(self.home), text)
        # The caller-declared project is echoed back.
        self.assertEqual(report["project"], str(managed))
        tiers = {tier["id"]: tier for tier in report["tiers"]}
        self.assertEqual(tiers["user"]["roots"], ["<redacted>"])
        self.assertEqual(tiers["admin"]["roots"], ["<redacted>"])

    def test_doctor_without_explain_keeps_its_shape(self):
        status, payload = self.get("/api/doctor")
        self.assertEqual(status, 200)
        self.assertNotIn("explain", payload)

    def test_rest_unknown_consumer_is_an_explicit_result_not_an_error(self):
        status, payload = self.get("/api/doctor?explain=nope")
        self.assertEqual(status, 200)
        self.assertEqual(payload["explain"]["resolution"], "unknown-consumer")


if __name__ == "__main__":
    unittest.main()
