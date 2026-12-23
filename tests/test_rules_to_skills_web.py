"""HTTP contract for Rules to skills. Synthetic folders only."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import http.client
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from sneck import tracking
from sneck.store import Store
from sneck.webapp import WebAppServer

STEPS = ''.join(f'{n}. Run step {n} of the release and read what it prints.\n' for n in range(1, 10))
TEXT = '# Rules\nNever commit secrets.\n\n## Release\n' + STEPS


class RulesWebCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.data = self.root / 'data'
        env = mock.patch.dict(os.environ, {'HOME': str(self.home), 'SNECK_DATA': str(self.data)})
        env.start()
        self.addCleanup(env.stop)
        self.project = self.home / 'work' / 'app'
        self.project.mkdir(parents=True)
        self.display = tracking.display_path(self.project)
        self.data.mkdir(mode=0o700)
        document = {
            'version': 1, 'revision': 0,
            'agents': {'chosen': True, 'tracked': ['claude-code'], 'seen': [], 'count_projects': {}},
            'custom_agents': [], 'projects': {'folders': [self.display], 'showing': self.display},
            'tool_groups': {'add-skills': True, 'check-setup': True, 'ai-assist': True},
        }
        tracking.settings_path(self.data).write_text(json.dumps(document))
        (self.home / '.claude').mkdir()
        (self.home / '.claude' / 'CLAUDE.md').write_text(TEXT)
        (self.project / 'AGENTS.md').write_text('# Local\n' + STEPS)
        self.store = Store(self.data)
        self.store.init_db()
        self.server = WebAppServer(self.store, host='127.0.0.1', port=0)
        self.port = self.server.httpd.server_port
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.httpd.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        headers = {'Host': f'127.0.0.1:{self.port}'}
        if method == 'POST':
            headers['Content-Type'] = 'application/json'
        try:
            connection.request(method, path, body=json.dumps(body or {}).encode() if method == 'POST' else None,
                               headers=headers)
            response = connection.getresponse()
            text = response.read().decode('utf-8')
            return response.status, json.loads(text) if text else None, text
        finally:
            connection.close()

    def get(self, **params):
        query = urllib.parse.urlencode(params)
        return self.request('GET', '/api/rules-to-skills' + ('?' + query if query else ''))


class RulesWebTests(RulesWebCase):
    def test_your_own_rules(self):
        status, body, _text = self.get()
        self.assertEqual(status, 200)
        self.assertEqual((body['scope'], body['project']), ('user', None))
        self.assertEqual([item['label'] for item in body['files']], ['~/.claude/CLAUDE.md'])
        self.assertEqual([s['heading'] for s in body['files'][0]['sections']], ['Rules', 'Release'])
        self.assertNotIn(str(self.home), json.dumps(body))
        sections = json.dumps(body['files'][0]['sections'])
        self.assertNotIn('Run step 5 of the release', sections)
        self.assertTrue(all('text' not in section for section in body['files'][0]['sections']))

    def test_a_tracked_project(self):
        status, body, _text = self.get(project=self.display)
        self.assertEqual(status, 200)
        self.assertEqual(body['project'], self.display)
        self.assertEqual([item['label'] for item in body['files']], [f'{self.display}/AGENTS.md'])
        self.assertNotIn(str(self.home), json.dumps(body))

    def test_an_untracked_project_is_refused_with_a_code(self):
        other = self.home / 'other'
        other.mkdir()
        (other / 'CLAUDE.md').write_text('# x\n')
        for value in (tracking.display_path(other), str(other), '~/work/../other', '', '/', '~'):
            with self.subTest(value=value):
                status, body, _text = self.get(project=value)
                self.assertEqual(status, 400)
                self.assertIn('error', body)
        status, body, _text = self.get(project=tracking.display_path(other))
        self.assertEqual(body['code'], 'project_not_listed')

    def test_one_section_with_the_hash_from_the_list(self):
        listing = self.get()[1]['files'][0]
        status, body, _text = self.get(file=listing['label'], section='2', hash=listing['hash'])
        self.assertEqual(status, 200)
        self.assertEqual(body['section']['text'], '## Release\n' + STEPS)
        self.assertEqual(body['draft']['name'], 'release')
        self.assertNotIn('Never commit secrets', json.dumps(body))

    def test_a_project_section_needs_its_project(self):
        listing = self.get(project=self.display)[1]['files'][0]
        ok = self.get(project=self.display, file=listing['label'], section='1', hash=listing['hash'])
        self.assertEqual(ok[0], 200)
        missing = self.get(file=listing['label'], section='1', hash=listing['hash'])
        self.assertEqual((missing[0], missing[1]['code']), (404, 'file_not_listed'))

    def test_a_changed_file_answers_409(self):
        listing = self.get()[1]['files'][0]
        (self.home / '.claude' / 'CLAUDE.md').write_text(TEXT + 'extra\n')
        status, body, _text = self.get(file=listing['label'], section='2', hash=listing['hash'])
        self.assertEqual((status, body['code']), (409, 'file_changed'))
        self.assertIn('changed', body['error'])

    def test_odd_requests_are_refused_cleanly(self):
        listing = self.get()[1]['files'][0]
        good = {'file': listing['label'], 'section': '1', 'hash': listing['hash']}
        cases = [
            {'file': listing['label']},
            {'file': listing['label'], 'section': '1'},
            {'section': '1', 'hash': listing['hash']},
            {**good, 'section': '0'},
            {**good, 'section': 'x'},
            {**good, 'hash': 'nope'},
            {**good, 'file': '/etc/passwd'},
            {**good, 'file': '../../etc/passwd'},
            {**good, 'extra': '1'},
            {'text': 'all'},
            {'all': '1'},
        ]
        for params in cases:
            with self.subTest(params=params):
                status, body, _text = self.get(**params)
                self.assertIn(status, (400, 404))
                self.assertIn('error', body)
                self.assertNotIn('Traceback', json.dumps(body))

    def test_a_repeated_parameter_is_refused(self):
        listing = self.get()[1]['files'][0]
        path = f"/api/rules-to-skills?file={urllib.parse.quote(listing['label'])}&section=1&section=2&hash={listing['hash']}"
        status, body, _text = self.request('GET', path)
        self.assertEqual(status, 400)
        self.assertIn('once', body['error'])
        status, body, _text = self.request('GET', '/api/rules-to-skills?project=a&project=b')
        self.assertEqual(status, 400)

    def test_there_is_no_write_route(self):
        for method in ('POST',):
            status, _body, _text = self.request(method, '/api/rules-to-skills', {})
            self.assertIn(status, (404, 405))

    def test_a_missing_data_folder_file_list_still_answers(self):
        (self.home / '.claude' / 'CLAUDE.md').unlink()
        status, body, _text = self.get()
        self.assertEqual((status, body['files']), (200, []))


if __name__ == '__main__':
    unittest.main()
