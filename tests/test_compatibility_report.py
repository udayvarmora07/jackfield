"""New observations share the existing report without becoming native state."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from sneck import cli_render, discovery_diagnostics, hygiene, project_config


class CompatibilityReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve() / 'home'
        self.project = self.home.parent / 'project'
        self.home.mkdir()
        self.project.mkdir()

    def project_config_file(self, text):
        (self.project / '.codex').mkdir()
        (self.project / '.codex' / 'config.toml').write_text(text, encoding='utf-8')

    def grouped_skill(self):
        folder = self.home / '.claude' / 'skills' / 'group' / 'nested'
        folder.mkdir(parents=True)
        (folder / 'SKILL.md').write_text('private content', encoding='utf-8')

    @unittest.skipUnless(project_config._supported(), 'requires safe descriptor-based config reads')
    def test_project_declarations_are_reported_without_changing_listing(self):
        base = hygiene.hygiene_report([], scope='codex', home=self.home)
        self.project_config_file(
            '[skills]\ninclude_instructions = false\n[[skills.config]]\nname = "demo"\nenabled = false\n')
        report = hygiene.hygiene_report([], scope='codex', home=self.home, project_root=self.project)
        self.assertEqual(report['codex_listing'], base['codex_listing'])
        finding = next(f for f in report['findings'] if f['category'] == 'codex-project-skill-config')
        self.assertEqual(finding['evidence']['runtime_state'], 'unknown')
        self.assertFalse(finding['automatic_action'])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_hygiene_text(report)
        self.assertIn('Codex project skill declarations', out.getvalue())
        self.assertIn('include_instructions=false; 1 rules declared', out.getvalue())

    @unittest.skipUnless(discovery_diagnostics._supports_safe_scan(), 'safe directory descriptors unavailable')
    def test_partial_group_evidence_does_not_invalidate_complete_document_coverage(self):
        self.grouped_skill()
        (self.home / '.claude' / 'skills' / 'group' / 'link').symlink_to(self.home, target_is_directory=True)
        report = hygiene.hygiene_report([], scope='claude-code', home=self.home)
        self.assertEqual(report['summary']['physical_instances'], 0)
        self.assertEqual(report['claude_listing']['listed_skills'], 0)
        self.assertTrue(report['claude_grouped_folders']['partial'])
        self.assertTrue(any(s['signal'] == 'claude-grouped-personal-folders' for s in report['unavailable_signals']))
        self.assertEqual(report['document_fingerprints']['status'], 'observed')
        self.assertTrue(any(f['category'] == 'claude-grouped-personal-folders' for f in report['findings']))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli_render.render_hygiene_text(report)
        self.assertIn('Claude personal group group: nested', out.getvalue())

    def test_unrelated_scope_does_not_report_extra_roots(self):
        self.grouped_skill()
        self.project_config_file('[skills]\ninclude_instructions = false\n')
        report = hygiene.hygiene_report([], scope='global', home=self.home, project_root=self.project)
        categories = {f['category'] for f in report['findings']}
        self.assertFalse(categories & {'claude-grouped-personal-folders', 'codex-project-skill-config'})

    def test_collision_findings_are_redacted_and_source_declarations_remain_unresolved(self):
        folder = self.home / '.agents'
        folder.mkdir()
        (folder / '.skill-lock.json').write_text(json.dumps({'version': 3, 'skills': {
            'My Skill': {'skillPath': '../private-token/SKILL.md'}, 'my-skill': {}}}))
        report = hygiene.hygiene_report([], scope='global', home=self.home)
        found = [f for f in report['findings'] if f['category'].startswith('lockfile-')]
        self.assertEqual({f['category'] for f in found}, {'lockfile-name-collision', 'lockfile-source-path'})
        self.assertNotIn(str(self.home), json.dumps(found))
        self.assertNotIn('private-token', json.dumps(found))
        self.assertTrue(all(not f['automatic_action'] for f in found))

    def test_unavailable_project_declarations_do_not_invalidate_document_baselines(self):
        self.project_config_file('broken [')
        report = hygiene.hygiene_report([], scope='codex', home=self.home, project_root=self.project)
        self.assertEqual(report['document_fingerprints']['status'], 'observed')
        self.assertTrue(any(s['signal'] == 'codex-project-config' for s in report['unavailable_signals']))


if __name__ == '__main__':
    unittest.main()
