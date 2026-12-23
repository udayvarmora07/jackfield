"""G6/G7 read-only config observations in the effective diagnostic.

G6 (Codex): ``[skills.bundled] enabled = false`` turns off all bundled
system skills (https://learn.chatgpt.com/docs/build-skills). The user
and project ``config.toml`` declarations are reported on the system
tier instead of a blanket "no readable path" warning.

G7 (OpenCode): opencode.json/opencode.jsonc may declare a top-level
``skills`` array of local directories and HTTP catalogs
(https://opencode.ai/docs/skills/). Entries are listed, never scanned,
counted or fetched; HTTP catalogs are marked unobserved.

Users without either setting must see the pre-existing report
unchanged, so the absent cases pin the default keys, warnings and
rendered text.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import cli_render, effective, native_state
from sneck.frontmatter import dump_frontmatter


def document(name: str, description: str) -> str:
    return dump_frontmatter({"name": name, "description": description}) + "Body.\n"


def skill(root: Path, name: str = "deploy", description: str = "a copy") -> Path:
    target = root / name
    target.mkdir(parents=True, exist_ok=True)
    (target / "SKILL.md").write_text(document(name, description), encoding="utf-8")
    return target


_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class ConfigObservationCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"
        self.project = self.base / "project"
        self.data = self.base / "data"
        self.home.mkdir()
        self.project.mkdir()
        self._saved = {key: os.environ.get(key) for key in ("HOME", "CODEX_HOME", "SNECK_DATA")}
        os.environ["HOME"] = str(self.home)
        os.environ["SNECK_DATA"] = str(self.data)
        os.environ.pop("CODEX_HOME", None)
        self.addCleanup(self._restore_env)
        self._home_patch = mock.patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        self.addCleanup(self._home_patch.stop)

    def _restore_env(self):
        for key, old in self._saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    def explain(self, consumer: str, **kwargs) -> dict:
        return effective.explain(consumer, str(self.project), **kwargs)

    def render(self, report: dict) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_explain(report)
        return _ANSI.sub("", out.getvalue())

    def codex_config(self, text: str, *, project: bool = False) -> Path:
        target = (self.project if project else self.home) / ".codex" / "config.toml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def opencode_config(self, text: str, *, name: str = "opencode.json", project: bool = False) -> Path:
        target = ((self.project / ".opencode") if project and name.startswith(".") else
                  (self.project if project else self.home / ".config" / "opencode")) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target


_DEFAULT_KEYS = {
    "consumer", "effective_state", "label", "notes", "persists_nothing", "policy",
    "policy_note", "project", "project_supplied", "read_only", "resolution", "skill",
    "skill_count", "skills", "source", "tiers", "unobservable_tiers", "warnings",
}


class TestCodexBundledSkills(ConfigObservationCase):
    def test_absent_config_keeps_default_report(self):
        skill(self.project / ".agents/skills")
        report = self.explain("codex")
        self.assertEqual(set(report), _DEFAULT_KEYS)
        self.assertEqual(report["unobservable_tiers"], ["system"])
        self.assertEqual(
            report["warnings"][-1],
            "tier 'system' is documented but has no readable path in this "
            "facade; a lower-tier winner may be provisional",
        )
        self.assertNotIn("Codex bundled skills:", self.render(report))
        self.assertIsNone(native_state.observe_codex_bundled(home=self.home, project=self.project))

    def test_present_config_without_bundled_key_is_no_observation(self):
        self.codex_config("[skills]\nmax_context_tokens = 4000\n")
        report = self.explain("codex")
        self.assertEqual(set(report), _DEFAULT_KEYS)
        self.assertIsNone(native_state.observe_codex_bundled(home=self.home, project=self.project))

    def test_user_disabled_bundled_skills(self):
        skill(self.project / ".agents/skills")
        self.codex_config("[skills.bundled]\nenabled = false\n")
        report = self.explain("codex")
        observation = report["bundled_skills"]
        self.assertEqual(observation["state"], "disabled")
        self.assertIs(observation["enabled"], False)
        self.assertEqual(observation["sources"],
                         [{"source": "user", "status": "ok", "enabled": False}])
        self.assertEqual(observation["effective_state"], "unknown")
        self.assertEqual(report["unobservable_tiers"], ["system"])
        self.assertIn("cannot confirm whether Codex loaded that setting", " ".join(report["warnings"]))
        self.assertIn("Codex bundled skills: disabled", self.render(report))

    def test_user_enabled_bundled_skills_is_recorded(self):
        self.codex_config("[skills.bundled]\nenabled = true\n")
        report = self.explain("codex")
        self.assertEqual(report["bundled_skills"]["state"], "enabled")
        self.assertIs(report["bundled_skills"]["enabled"], True)
        # The bundled contents still ship inside Codex, so the tier path
        # stays unobservable and the generic warning stands.
        self.assertEqual(report["unobservable_tiers"], ["system"])
        self.assertIn("Codex bundled skills: enabled", self.render(report))

    def test_reports_project_declaration_without_assuming_the_project_is_trusted(self):
        # The documented location is the project's trusted .codex/config.toml.
        self.codex_config("[skills.bundled]\nenabled = true\n")
        self.codex_config("[skills.bundled]\nenabled = false\n", project=True)
        report = self.explain("codex")
        observation = report["bundled_skills"]
        self.assertEqual(observation["state"], "disabled")
        self.assertEqual(observation["effective_state"], "unknown")
        self.assertIn("system", report["unobservable_tiers"])
        self.assertEqual([source["source"] for source in observation["sources"]],
                         ["project", "user"])

    def test_project_invalid_toml_is_unknown_not_fallback(self):
        self.codex_config("[skills.bundled]\nenabled = false\n")
        self.codex_config("[skills.bundled\n", project=True)
        report = self.explain("codex")
        observation = report["bundled_skills"]
        self.assertEqual(observation["state"], "unknown")
        self.assertIsNone(observation["enabled"])
        self.assertEqual(observation["sources"][0], {"source": "project", "status": "invalid"})
        self.assertEqual(report["unobservable_tiers"], ["system"])
        self.assertIn("whether bundled skills are enabled is unknown", " ".join(report["warnings"]))
        self.assertIn("Codex bundled skills: unknown", self.render(report))

    def test_invalid_bundled_shape_is_unknown(self):
        self.codex_config('[skills.bundled]\nenabled = "no"\n')
        observation = self.explain("codex")["bundled_skills"]
        self.assertEqual(observation["state"], "unknown")
        self.assertEqual(observation["sources"], [{"source": "user", "status": "invalid"}])

    def test_oversized_codex_config_is_unavailable(self):
        self.codex_config("# " + "x" * (native_state.MAX_CONFIG_BYTES + 10) + "\n")
        observation = self.explain("codex")["bundled_skills"]
        self.assertEqual(observation["state"], "unknown")
        self.assertEqual(observation["sources"], [{"source": "user", "status": "unavailable"}])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs POSIX FIFOs")
    def test_fifo_codex_config_is_refused(self):
        target = self.home / ".codex" / "config.toml"
        target.parent.mkdir(parents=True)
        os.mkfifo(target)
        observation = native_state.observe_codex_bundled(home=self.home, project=self.project)
        self.assertEqual(observation["state"], "unknown")
        self.assertEqual(observation["sources"], [{"source": "user", "status": "unavailable"}])

    def test_symlinked_user_codex_config_is_read_bounded(self):
        # Same policy as the other native config readers: a final symlink
        # to a regular file is followed within the byte bound.
        target = self.home / "real-config.toml"
        target.write_text("[skills.bundled]\nenabled = false\n", encoding="utf-8")
        link = self.home / ".codex" / "config.toml"
        link.parent.mkdir(parents=True)
        try:
            link.symlink_to(target)
        except OSError:
            self.skipTest("symlinks unavailable")
        observation = native_state.observe_codex_bundled(home=self.home)
        self.assertEqual(observation["state"], "disabled")


class TestOpenCodeConfiguredSkills(ConfigObservationCase):
    def test_absent_config_keeps_default_report(self):
        skill(self.project / ".opencode/skills")
        report = self.explain("opencode")
        self.assertEqual(set(report), _DEFAULT_KEYS)
        self.assertEqual(report["unobservable_tiers"], ["config", "built-in"])
        self.assertEqual(report["warnings"], [
            "tier 'config' is documented but has no readable path in this "
            "facade; a lower-tier winner may be provisional",
            "tier 'built-in' is documented but has no readable path in this "
            "facade; a lower-tier winner may be provisional",
        ])
        rendered = self.render(report)
        self.assertNotIn("configured skill path", rendered)
        self.assertNotIn("HTTP catalog", rendered)
        self.assertIsNone(native_state.observe_opencode_skills(home=self.home, project=self.project))

    def test_config_without_skills_key_is_no_observation(self):
        self.opencode_config('{"theme": "dark"}\n')
        report = self.explain("opencode")
        self.assertEqual(set(report), _DEFAULT_KEYS)

    def test_local_and_http_entries_are_listed_not_scanned(self):
        skill(self.project / ".opencode/skills")
        # A skill inside a configured folder must NOT appear: listed only.
        skill(self.home / "shared", name="ghost")
        self.opencode_config(json.dumps({"skills": [
            "./team-skills", str(self.home / "shared"),
            "https://user:secret@example.com/catalog/?token=abc",
        ]}))
        self.opencode_config('// team config\n{"skills": ["~/shared/opencode-skills", "/opt/company-skills",],}\n',
                             name="opencode.jsonc", project=True)
        report = self.explain("opencode")
        self.assertNotIn("ghost", report["skills"])
        observation = report["configured_skills"]
        self.assertFalse(observation["scanned"])
        by_source = {source["source"]: source for source in observation["sources"]}
        self.assertEqual(by_source["user"]["skills"], [
            {"kind": "local", "path": "./team-skills"},
            {"kind": "local", "path": os.path.join("~", "shared")},
            {"kind": "http-catalog", "url": "https://example.com/catalog/", "observed": False},
        ])
        self.assertEqual(by_source["project-jsonc"]["skills"], [
            {"kind": "local", "path": "~/shared/opencode-skills"},
            {"kind": "local", "path": "/opt/company-skills"},
        ])
        warnings = " ".join(report["warnings"])
        self.assertIn("5 configured skill source(s) are listed", warnings)
        self.assertIn("HTTP catalog(s) are not observed", warnings)
        # The tier itself stays unobservable: its folders were not read.
        self.assertIn("config", report["unobservable_tiers"])
        text = self.render(report)
        self.assertIn("OpenCode configured skill path (user): " + os.path.join("~", "shared"), text)
        self.assertIn("(not observed; never fetched)", text)
        self.assertNotIn("secret", json.dumps(observation))

    def test_malformed_jsonc_is_invalid(self):
        self.opencode_config('{"skills": [}\n', name="opencode.jsonc", project=True)
        report = self.explain("opencode")
        observation = report["configured_skills"]
        self.assertEqual(observation["sources"],
                         [{"source": "project-jsonc", "status": "invalid", "skills": []}])
        self.assertIn("could not be fully inspected", " ".join(report["warnings"]))
        self.assertIn("config", report["unobservable_tiers"])

    def test_invalid_skills_shapes_are_invalid(self):
        for payload in ('{"skills": "team-skills"}\n', '{"skills": [42]}\n', '{"skills": [""]}\n'):
            with self.subTest(payload=payload):
                self.opencode_config(payload)
                observation = self.explain("opencode")["configured_skills"]
                self.assertEqual(observation["sources"][0]["status"], "invalid")
                self.assertEqual(observation["sources"][0]["skills"], [])

    def test_too_many_entries_is_unavailable(self):
        entries = json.dumps({"skills": ["./s%d" % index for index in range(257)]})
        self.opencode_config(entries)
        observation = self.explain("opencode")["configured_skills"]
        self.assertEqual(observation["sources"][0]["status"], "unavailable")

    def test_oversized_opencode_config_is_unavailable(self):
        self.opencode_config('{"skills": []} ' + " " * native_state.MAX_CONFIG_BYTES)
        observation = self.explain("opencode")["configured_skills"]
        self.assertEqual(observation["sources"],
                         [{"source": "user", "status": "unavailable", "skills": []}])

    def test_over_http_configured_paths_are_redacted(self):
        self.opencode_config(json.dumps({"skills": [
            str(self.home / "private-skills"), "https://user:pw@example.com/c/",
        ]}))
        report = self.explain("opencode", allowed_root=[str(self.project)])
        self.assertNotIn(str(self.home), json.dumps(report))
        self.assertNotIn("pw@", json.dumps(report))
        entries = report["configured_skills"]["sources"][0]["skills"]
        self.assertEqual(entries[0], {"kind": "local", "path": "<redacted>"})
        self.assertEqual(entries[1]["url"], "https://example.com/c/")

    def test_symlinked_user_opencode_config_is_read_bounded(self):
        target = self.home / "real-opencode.json"
        target.write_text('{"skills": ["./team-skills"]}\n', encoding="utf-8")
        link_dir = self.home / ".config" / "opencode"
        link_dir.mkdir(parents=True)
        link = link_dir / "opencode.json"
        try:
            link.symlink_to(target)
        except OSError:
            self.skipTest("symlinks unavailable")
        observation = native_state.observe_opencode_skills(home=self.home, project=self.project)
        self.assertEqual(observation["sources"][0]["skills"],
                         [{"kind": "local", "path": "./team-skills"}])


class TestDefaultRenderedTextPin(ConfigObservationCase):
    """Users without either setting keep the exact pre-existing text."""

    def test_codex_default_text(self):
        skill(self.project / ".agents/skills")
        report = self.explain("codex")
        project = str(self.project.resolve())
        facade = (
            "the facade scope id 'codex' (~/.codex/skills) is compatibility-only and "
            "is NOT a documented Codex skills root; anything found there is reported "
            "as a facade-only observation, never as a REPO/USER/ADMIN win. "
            "codex-cli 0.175.0 does load it, and a project .codex/skills folder "
            "(checked offline 2026-12-11), so those skills can appear in Codex"
        )
        expected = (
            f"effective resolution for consumer Codex (codex) in {project}\n"
            "  policy: no-merge  resolution: no-merge\n"
            "  source: https://learn.chatgpt.com/docs/build-skills\n"
            "  deploy: no-merge - Codex documents an explicit no-merge policy: "
            "same-name skills do not merge and both can appear in selectors, "
            "so no winner is elected\n"
            "  note: same-name skills do NOT merge: both copies can appear in "
            "selectors, so no winner is elected\n"
            f"  warning: {facade}\n"
            "  warning: tier 'system' is documented but has no readable path in "
            "this facade; a lower-tier winner may be provisional\n"
        )
        self.assertEqual(self.render(report), expected)

    def test_opencode_default_text(self):
        skill(self.project / ".opencode/skills")
        report = self.explain("opencode")
        project = self.project.resolve()
        expected = (
            f"effective resolution for consumer OpenCode (opencode) in {project}\n"
            "  policy: ordered  resolution: resolved\n"
            "  source: https://opencode.ai/docs/skills/\n"
            f"  deploy: resolved -> project ({project / '.opencode/skills/deploy'})\n"
            "  note: documented order, lowest to highest: built-in < .claude/skills < "
            ".agents/skills < ~/.config/opencode/skills < project .opencode/skills < "
            "explicit skills config; a later source overrides an earlier one with "
            "the same ID\n"
            "  warning: tier 'config' is documented but has no readable path in this "
            "facade; a lower-tier winner may be provisional\n"
            "  warning: tier 'built-in' is documented but has no readable path in "
            "this facade; a lower-tier winner may be provisional\n"
        )
        self.assertEqual(self.render(report), expected)


if __name__ == "__main__":
    unittest.main()
