"""HTTP contract for project skill sets."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
from platform_needs import needs_project_writes
import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from sneck import project_plans, tracking
from sneck.native_profiles import NativeProfileError
from sneck.store import Store
from sneck.webapp import WebAppServer

ALL_AGENTS = ['claude-code', 'codex', 'cursor', 'opencode', 'gemini', 'antigravity', 'commandcode']


class ProjectSkillsWebCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.data = self.root / 'data'
        self.env = mock.patch.dict(os.environ, {
            'HOME': str(self.home), 'SNECK_DATA': str(self.data)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.project = self.home / 'work/app'
        self.project.mkdir(parents=True)
        self.display = tracking.display_path(self.project)
        self.write_tracking()
        self.add_skill(self.project / '.claude/skills', 'deploy')
        self.add_skill(self.project / '.claude/skills', 'other')
        self.store = Store(self.data)
        self.store.init_db()
        self.server = WebAppServer(self.store, host='127.0.0.1', port=0)
        self.port = self.server.httpd.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.httpd.server_close)
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def write_tracking(self):
        document = {
            'version': 1, 'revision': 0,
            'agents': {'chosen': True, 'tracked': ALL_AGENTS, 'seen': [], 'count_projects': {}},
            'custom_agents': [],
            'projects': {'folders': [self.display], 'showing': self.display},
            'tool_groups': {'add-skills': True, 'check-setup': True, 'ai-assist': True},
        }
        self.data.mkdir(mode=0o700, parents=True, exist_ok=True)
        tracking.settings_path(self.data).write_text(json.dumps(document, indent=2) + '\n')

    def add_skill(self, base, name):
        folder = base / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'SKILL.md').write_text(
            f'---\nname: {name}\ndescription: Does {name}. Use when testing.\n---\nBody.\n')

    def request(self, method, path, body=None, headers=None, raw=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        request_headers = {'Host': f'127.0.0.1:{self.port}'}
        request_headers.update(headers or {})
        data = None
        if raw is not None:
            data = raw
        elif body is not None:
            data = json.dumps(body).encode('utf-8')
            request_headers.setdefault('Content-Type', 'application/json')
        elif method == 'POST':
            request_headers.setdefault('Content-Type', 'application/json')
        try:
            connection.request(method, path, body=data, headers=request_headers)
            response = connection.getresponse()
            text = response.read().decode('utf-8')
            return response.status, json.loads(text), text, dict(response.getheaders())
        finally:
            connection.close()

    def preview(self, keep=None, agents=None, project=None):
        return self.request('POST', '/api/project-skills/preview', {
            'project': self.display if project is None else project,
            'keep': ['deploy'] if keep is None else keep,
            'agents': ['claude-code'] if agents is None else agents})


class ProjectSkillsWebTests(ProjectSkillsWebCase):
    def test_get_list_and_detail_shapes_and_no_home_paths(self):
        status, payload, text, headers = self.request('GET', '/api/project-skills')
        self.assertEqual(status, 200)
        self.assertEqual(set(payload), {'projects'})
        self.assertEqual(payload['projects'][0]['path'], self.display)
        self.assertIn('X-Content-Type-Options', headers)
        status, payload, text, _ = self.request(
            'GET', '/api/project-skills?project=' + self.display.replace('~', '~'))
        # ~ in a URL query is literal; the server receives the display string.
        self.assertEqual(status, 200)
        self.assertEqual(set(payload), {'projects', 'project', 'writable', 'write_reason',
                                        'agents', 'skills', 'not_controllable', 'last_change'})
        self.assertEqual(payload['project'], self.display)
        self.assertNotIn(str(self.home), text)
        self.assertEqual([row['name'] for row in payload['skills']], ['deploy', 'other'])

    def test_project_not_listed_is_clean_400_code(self):
        for path in ('/api/project-skills?project=~/nope',
                     '/api/project-skills?project=' + str(self.project),):
            with self.subTest(path=path):
                status, payload, _text, _headers = self.request('GET', path)
                self.assertEqual(status, 400)
                self.assertEqual(payload['code'], 'project_not_listed')
                self.assertIn('error', payload)
                self.assertNotIn(str(self.home), json.dumps(payload))

    @needs_project_writes
    def test_preview_apply_undo_happy_path(self):
        status, preview, text, headers = self.preview()
        self.assertEqual(status, 200)
        self.assertEqual(preview['project'], self.display)
        self.assertEqual(preview['keep'], ['deploy'])
        self.assertTrue(preview['changes'])
        self.assertEqual(preview['agents'][0]['status'], 'will-change')
        self.assertEqual(preview['missing'], [])
        self.assertNotIn(str(self.home), text)
        self.assertEqual(headers.get('Cache-Control'), 'no-store')
        status, applied, _text, _headers = self.request('POST', '/api/project-skills/apply', {
            'project': self.display, 'keep': ['deploy'], 'agents': ['claude-code'],
            'plan_id': preview['plan_id']})
        self.assertEqual(status, 200)
        self.assertEqual(applied['status'], 'applied')
        self.assertEqual(len(applied['change_id']), 32)
        self.assertEqual(applied['agents'][0]['state'], 'changed')
        target = self.project / '.claude/settings.local.json'
        self.assertEqual(json.loads(target.read_text())['skillOverrides'],
                         {'other': 'off'})
        status, undone, _text, _headers = self.request('POST', '/api/project-skills/undo', {
            'project': self.display, 'change_id': applied['change_id']})
        self.assertEqual(status, 200)
        self.assertEqual(undone['status'], 'undone')
        self.assertEqual(undone['agents'][0]['state'], 'restored')
        self.assertFalse(target.exists())

    def test_unknown_fields_and_wrong_types_are_400_bad_request(self):
        cases = [
            ('/api/project-skills/preview', {'project': self.display, 'keep': [], 'agents': ['claude-code'], 'extra': 1}),
            ('/api/project-skills/preview', {'project': self.display, 'keep': []}),
            ('/api/project-skills/preview', {'project': 7, 'keep': [], 'agents': ['claude-code']}),
            ('/api/project-skills/preview', {'project': self.display, 'keep': 'deploy', 'agents': ['claude-code']}),
            ('/api/project-skills/preview', {'project': self.display, 'keep': [7], 'agents': ['claude-code']}),
            ('/api/project-skills/preview', {'project': self.display, 'keep': [], 'agents': 'claude-code'}),
            ('/api/project-skills/preview', {'project': self.display, 'keep': [], 'agents': [7]}),
            ('/api/project-skills/preview', {'project': self.display, 'keep': [], 'agents': []}),
            ('/api/project-skills/apply', {'project': self.display, 'keep': [], 'agents': ['claude-code'], 'plan_id': 'x'}),
            ('/api/project-skills/apply', {'project': self.display, 'keep': [], 'agents': ['claude-code'], 'plan_id': 'a' * 64, 'extra': 0}),
            ('/api/project-skills/undo', {'project': self.display, 'change_id': 'x'}),
            ('/api/project-skills/undo', {'project': self.display, 'change_id': 'A' * 32}),
        ]
        for path, body in cases:
            with self.subTest(path=path, body=body):
                status, payload, _text, _headers = self.request('POST', path, body)
                self.assertEqual(status, 400)
                self.assertEqual(payload['code'], 'bad_request')
                self.assertIn('error', payload)

    def test_huge_lists_are_rejected_before_scanning(self):
        cases = [
            {'project': self.display, 'keep': [f's{i}' for i in range(10001)], 'agents': ['claude-code']},
            {'project': self.display, 'keep': [], 'agents': ['claude-code'] * 33},
        ]
        for body in cases:
            with self.subTest(size=len(body['keep']), agents=len(body['agents'])):
                status, payload, _text, _headers = self.request('POST', '/api/project-skills/preview', body)
                self.assertEqual(status, 400)
                self.assertEqual(payload['code'], 'bad_request')

    def test_cross_origin_rejected_for_get_and_post(self):
        headers_cases = [
            {'Origin': 'http://attacker.example'},
            {'Sec-Fetch-Site': 'cross-site'},
            {'Host': f'attacker.example:{self.port}'},
        ]
        for headers in headers_cases:
            with self.subTest(headers=headers):
                status, payload, _text, _headers = self.request(
                    'GET', '/api/project-skills?project=' + self.display, headers=headers)
                self.assertEqual(status, 403)
                self.assertEqual(payload['code'], 'forbidden')
                body = {'project': self.display, 'keep': [], 'agents': ['claude-code']}
                status, payload, _text, _headers = self.request(
                    'POST', '/api/project-skills/preview', body, headers=headers)
                self.assertEqual(status, 403)
                self.assertFalse((self.project / '.claude/settings.local.json').exists())

    def test_post_requires_json_content_type(self):
        status, _payload, _text, _headers = self.request(
            'POST', '/api/project-skills/preview',
            raw=b'{"project": 1}', headers={'Content-Type': 'application/x-www-form-urlencoded'})
        self.assertEqual(status, 415)

    def test_stale_plan_is_409_stale_plan_and_writes_nothing(self):
        preview = self.preview()[1]
        self.add_skill(self.project / '.claude/skills', 'new-one')
        status, payload, _text, _headers = self.request('POST', '/api/project-skills/apply', {
            'project': self.display, 'keep': ['deploy'], 'agents': ['claude-code'],
            'plan_id': preview['plan_id']})
        self.assertEqual(status, 409)
        self.assertEqual(payload['code'], 'stale_plan')
        self.assertFalse((self.project / '.claude/settings.local.json').exists())

    @needs_project_writes
    def test_apply_failure_is_apply_failed_and_rolls_back(self):
        self.add_skill(self.project / '.gemini/skills', 'deploy')
        self.add_skill(self.project / '.gemini/skills', 'other')
        preview = self.preview(agents=['claude-code', 'gemini'])[1]
        real = project_plans.apply_native

        def fail_gemini(project, agent, *args, **kwargs):
            if agent == 'gemini':
                raise NativeProfileError('simulated')
            return real(project, agent, *args, **kwargs)

        with mock.patch.object(project_plans, 'apply_native', side_effect=fail_gemini):
            status, payload, _text, _headers = self.request('POST', '/api/project-skills/apply', {
                'project': self.display, 'keep': ['deploy'],
                'agents': ['claude-code', 'gemini'], 'plan_id': preview['plan_id']})
        self.assertEqual(status, 409)
        self.assertEqual(payload['code'], 'apply_failed')
        self.assertIn('Claude Code', payload['error'])
        self.assertIn('Gemini CLI', payload['error'])
        self.assertNotIn('change_id', payload)
        self.assertFalse((self.project / '.claude/settings.local.json').exists())

    @needs_project_writes
    def test_apply_failure_with_unrestored_agent_includes_change_id(self):
        self.add_skill(self.project / '.gemini/skills', 'deploy')
        self.add_skill(self.project / '.gemini/skills', 'other')
        preview = self.preview(agents=['claude-code', 'gemini'])[1]
        real = project_plans.apply_native

        def fail_gemini(project, agent, *args, **kwargs):
            if agent == 'gemini':
                raise NativeProfileError('simulated')
            return real(project, agent, *args, **kwargs)

        with mock.patch.object(project_plans, 'apply_native', side_effect=fail_gemini), \
                mock.patch.object(project_plans, 'undo_native', side_effect=NativeProfileError('refused')):
            status, payload, _text, _headers = self.request('POST', '/api/project-skills/apply', {
                'project': self.display, 'keep': ['deploy'],
                'agents': ['claude-code', 'gemini'], 'plan_id': preview['plan_id']})
        self.assertEqual(status, 409)
        self.assertEqual(payload['code'], 'apply_failed')
        self.assertEqual(len(payload['change_id']), 32)
        self.assertTrue((self.project / '.claude/settings.local.json').exists())

    def test_undo_unknown_change_is_nothing_to_undo(self):
        status, payload, _text, _headers = self.request('POST', '/api/project-skills/undo', {
            'project': self.display, 'change_id': 'a' * 32})
        self.assertEqual(status, 200)
        self.assertEqual(payload, {'status': 'nothing-to-undo', 'agents': []})


if __name__ == '__main__':
    unittest.main()
