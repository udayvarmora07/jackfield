"""Effective visibility sweep: full instances without the display cap."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import effective
from sneck.errors import StoreError


class VisibleInstancesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.data = self.root / 'data'
        self.data.mkdir(mode=0o700)
        self.project = self.home / 'project'
        self.project.mkdir()
        self.env = mock.patch.dict(os.environ, {
            'HOME': str(self.home), 'SNECK_DATA': str(self.data)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _skill(self, root: Path, name: str) -> None:
        folder = root / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'SKILL.md').write_text(
            f'---\nname: {name}\ndescription: Does {name}. Use when testing.\n---\nBody.\n')

    def test_full_sweep_has_600_loadable_instances_and_keeps_skips(self):
        root = self.project / '.claude' / 'skills'
        for index in range(600):
            self._skill(root, f'skill-{index:04d}')
        self._skill(root, 'disabled-one')
        (root / 'disabled-one' / 'SKILL.md').unlink()
        (root / 'disabled-one' / 'SKILL.md.disabled').write_text('---\nname: disabled-one\ndescription: Disabled.\n---\n')
        broken = root / 'broken-one'
        broken.mkdir(parents=True)
        (broken / 'SKILL.md').write_text('not frontmatter\n')

        sweep = effective.visible_instances('claude-code', self.project)
        loadable_names = {item['name'] for item in sweep['loadable']}
        self.assertEqual(len(loadable_names), 600)
        self.assertIn('skill-0000', loadable_names)
        self.assertIn('skill-0599', loadable_names)
        skipped_states = {item['name']: item['state'] for item in sweep['skipped']}
        self.assertEqual(skipped_states.get('disabled-one'), 'disabled')
        self.assertEqual(skipped_states.get('broken-one'), 'invalid')
        self.assertEqual(len(effective.explain('claude-code', self.project)['skills']), 500)

    def test_scans_dict_is_caller_owned_and_reused_within_one_sweep(self):
        root = self.project / '.claude' / 'skills'
        self._skill(root, 'deploy')
        scans: dict = {}
        first = effective.visible_instances('claude-code', self.project, scans=scans)
        self.assertTrue(scans)
        second = effective.visible_instances('cursor', self.project, scans=scans)
        self.assertIn('deploy', {item['name'] for item in first['loadable']})
        self.assertIn('deploy', {item['name'] for item in second['loadable']})
        fresh: dict = {}
        effective.visible_instances('claude-code', self.project, scans=fresh)
        self.assertTrue(fresh)
        self.assertIsNot(scans, fresh)

    def test_unknown_consumer_and_missing_project_are_clean_errors(self):
        with self.assertRaises(StoreError):
            effective.visible_instances('no-such-consumer', self.project)
        with self.assertRaises(StoreError):
            effective.visible_instances('claude-code', self.root / 'missing')


if __name__ == '__main__':
    unittest.main()
