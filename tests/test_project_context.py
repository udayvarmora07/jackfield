"""Read-only HTTP project context stays inside the operator's boundary."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
from pathlib import Path
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

from sneck import context
from sneck.adapters import workspaces_payload
from sneck.store import Store
from sneck.webapp import WebAppServer
from smoke_fixtures import start_server_thread, stop_server


class ProjectContextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.store = Store(self.root / 'data')
        self.store.init_db()
        context.set_active_store(self.store)
        self.project = self.store.data_dir / 'project'
        self.project.mkdir()
        self.addCleanup(context.set_active_store, None)
        patcher = mock.patch.dict(os.environ, {'HOME': str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def serve(self, extra_roots=()):
        server = WebAppServer(self.store, port=0, extra_allowed_roots=list(extra_roots))
        thread = start_server_thread(server)
        self.addCleanup(stop_server, server, thread)
        return server

    def query(self, project=None, *, scope='global', server=None):
        """Return ``(status, payload)`` of one hygiene doctor request."""
        params = {'scope': scope, 'hygiene': '1'}
        if project is not None:
            params['project'] = str(project)
        url = (server or self.serve()).url + 'api/doctor?' + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(url, timeout=10) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, json.load(exc)

    def assert_refused(self, project, server=None):
        with mock.patch('sneck.webapp.doctor.doctor_report') as doctor:
            status, payload = self.query(project, server=server)
        self.assertEqual(status, 400, payload)
        doctor.assert_not_called()
        text = json.dumps(payload)
        self.assertNotIn('Traceback', text)
        self.assertNotIn('outside-secret', text)
        self.assertNotIn('private-settings', text)

    def test_project_lock_and_claude_listing_use_selected_context(self):
        skill = self.project / '.claude/skills/project-fixture'
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').write_text(
            '---\nname: project-fixture\ndescription: Use for a synthetic project.\n---\nBody.\n'
        )
        (self.project / 'skills-lock.json').write_text('{"version":1,"skills":{}}')
        status, report = self.query(self.project, scope='all')
        self.assertEqual(status, 200, report)
        self.assertEqual(report['project']['path'], str(self.project))
        self.assertEqual(report['hygiene']['lockfiles']['project']['state'], 'ok')
        listing = report['hygiene']['claude_listing']
        self.assertEqual(listing['project_skills']['instances'], 1)
        self.assertNotIn('no project root', json.dumps(listing['partial_reasons']))

    def test_missing_context_retains_unavailable_project_evidence(self):
        status, report = self.query()
        self.assertEqual(status, 200, report)
        self.assertEqual(report['hygiene']['lockfiles']['project']['state'], 'unavailable')

    def test_selected_project_listing_excludes_the_servers_working_project(self):
        other = self.store.data_dir / 'other-project'
        for project, name in ((other, 'other-skill'), (self.project, 'selected-skill')):
            skill = project / '.claude/skills' / name
            skill.mkdir(parents=True)
            (skill / 'SKILL.md').write_text(f'---\nname: {name}\ndescription: Use for tests.\n---\n')
        with mock.patch('sneck.scopes.working_directory', return_value=other):
            status, report = self.query(self.project, scope='all')
        self.assertEqual(status, 200, report)
        listing = report['hygiene']['claude_listing']
        self.assertEqual([entry['name'] for entry in listing['entries']], ['selected-skill'])
        self.assertEqual(listing['project_skills']['instances'], 1)

    def test_outside_and_missing_projects_fail_before_any_doctor_scan(self):
        outside = self.root / 'outside-secret'
        outside.mkdir()
        server = self.serve()
        for project in (outside, self.home, self.project / 'missing',
                        self.project / '../../outside-secret', '\x00'):
            with self.subTest(project=project):
                self.assert_refused(project, server)

    def test_explicit_operator_root_is_accepted_without_widening_the_default(self):
        outside = self.root / 'operator-project'
        outside.mkdir()
        status, report = self.query(outside, server=self.serve([outside]))
        self.assertEqual(status, 200, report)
        self.assertEqual(report['project']['status'], 'accepted')
        self.assertEqual(report['project']['path'], str(outside))
        self.assertEqual(self.query(outside)[0], 400)

    @unittest.skipUnless(hasattr(os, 'symlink'), 'symlinks unavailable')
    def test_project_and_nested_directory_links_cannot_escape(self):
        outside = self.root / 'outside-secret'
        outside.mkdir()
        server = self.serve()
        for rel in ('linked-project', '.claude', '.claude/skills', '.agents', '.agents/skills'):
            with self.subTest(rel=rel):
                link = self.project / rel
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(outside, target_is_directory=True)
                try:
                    self.assert_refused(link if rel == 'linked-project' else self.project, server)
                finally:
                    link.unlink()

    @unittest.skipUnless(hasattr(os, 'symlink'), 'symlinks unavailable')
    def test_project_settings_links_cannot_read_outside_files(self):
        outside = self.root / 'private-settings.json'
        outside.write_text('{"skillListingMaxDescChars":987654}')
        server = self.serve()
        for rel in ('.claude/settings.json', '.claude/settings.local.json', 'skills-lock.json', 'apm.yml'):
            with self.subTest(rel=rel):
                link = self.project / rel
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(outside)
                try:
                    self.assert_refused(self.project, server)
                finally:
                    link.unlink()

    def test_workspace_choices_are_only_the_supplied_roots_without_a_directory_walk(self):
        roots = [self.store.data_dir, self.project, self.project]
        with mock.patch.object(Path, 'iterdir', side_effect=AssertionError('must not enumerate')):
            payload = workspaces_payload(allowed_roots=roots)
        self.assertEqual(payload['managed_roots'], [str(self.store.data_dir), str(self.project)])
        self.assertEqual(payload['project']['status'], 'not-requested')

    def test_repeated_requests_leave_the_data_directory_unchanged(self):
        (self.project / 'skills-lock.json').write_text('{"version":1,"skills":{}}')
        server = self.serve()

        def snapshot():
            return {str(p): p.read_bytes() for p in self.store.data_dir.rglob('*') if p.is_file()}

        before = snapshot()
        for _ in range(2):
            status, report = self.query(self.project, server=server)
            self.assertEqual(status, 200, report)
            self.assertEqual(report['project']['status'], 'accepted')
        self.assertEqual(snapshot(), before)


if __name__ == '__main__':
    unittest.main()
