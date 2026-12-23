"""File-side checks for Rules to skills. All text and folders are synthetic and live in a temp folder."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import conflicts, rule_sections, rules_to_skills, tokens, tracking
from sneck.errors import StoreError
from sneck.project_sets import ProjectSetError

AGENTS = ['claude-code', 'codex', 'gemini']


def tree_state(root: Path) -> dict:
    state = {}
    for path in sorted(root.rglob('*')):
        info = path.lstat()
        state[str(path)] = (info.st_mode, info.st_size, info.st_mtime_ns)
    return state


class RulesFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.data = self.root / 'data'
        self.data.mkdir(mode=0o700)
        env = mock.patch.dict(os.environ, {'HOME': str(self.home), 'SNECK_DATA': str(self.data)})
        env.start()
        self.addCleanup(env.stop)
        self.project = self.home / 'work' / 'app'
        self.project.mkdir(parents=True)
        self.display = tracking.display_path(self.project)
        self.track([self.display])

    def track(self, folders):
        document = {
            'version': 1, 'revision': 0,
            'agents': {'chosen': True, 'tracked': AGENTS, 'seen': [], 'count_projects': {}},
            'custom_agents': [],
            'projects': {'folders': folders, 'showing': folders[0] if folders else None},
            'tool_groups': {'add-skills': True, 'check-setup': True, 'ai-assist': True},
        }
        tracking.settings_path(self.data).write_text(json.dumps(document, indent=2) + '\n')

    def put(self, relative, text, base=None, raw=None):
        path = (base or self.home) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw if raw is not None else text.encode('utf-8'))
        return path

    def listing(self, project=None):
        return rules_to_skills.list_files(self.data, project, home=self.home)

    def file(self, label, project=None):
        return next(item for item in self.listing(project)['files'] if item['label'] == label)


STEPS = ''.join(f'{n}. Run step {n} of the release and read what it prints.\n' for n in range(1, 10))
NOTES = '# Rules\n\nNever commit secrets.\n\n## Release\n' + STEPS + '\n## Style\nUse tabs.\n'


class UserFileTests(RulesFixture):
    def test_no_files_means_an_empty_honest_list(self):
        result = self.listing()
        self.assertEqual((result['scope'], result['project'], result['files']), ('user', None, []))
        self.assertTrue(result['writes_nothing'])

    def test_the_known_user_files_are_listed_with_size_and_sections(self):
        self.put('.claude/CLAUDE.md', NOTES)
        self.put('.codex/AGENTS.md', '# Only\nNever lie.\n')
        self.put('.gemini/GEMINI.md', 'plain\n')
        result = self.listing()
        self.assertEqual([item['label'] for item in result['files']],
                         ['~/.claude/CLAUDE.md', '~/.codex/AGENTS.md', '~/.gemini/GEMINI.md'])
        first = result['files'][0]
        self.assertEqual((first['state'], first['layer'], first['agents']), ('ok', 'user', ['claude-code']))
        self.assertEqual(first['bytes'], len(NOTES.encode()))
        self.assertEqual(first['lines'], len(rule_sections.split_lines(NOTES)))
        self.assertEqual((first['tokens'], first['token_method']), tokens.count_tokens(NOTES))
        self.assertEqual([s['heading'] for s in first['sections']], ['Rules', 'Release', 'Style'])
        self.assertEqual(len(first['hash']), 64)
        self.assertNotIn('text', first['sections'][0])

    def test_the_file_list_is_the_one_the_contradiction_check_uses(self):
        for _agent, relative in conflicts.USER_FILES:
            self.put(relative, '# A\ntext\n')
        labels = {item['label'] for item in self.listing()['files']}
        self.assertEqual(labels, {'~/' + relative for _agent, relative in conflicts.USER_FILES})
        self.put('.claude/CLAUDE.local.md', '# A\n')
        self.put('CLAUDE.md', '# A\n')
        self.assertEqual({item['label'] for item in self.listing()['files']}, labels)

    def test_a_missing_file_is_not_listed_and_a_directory_in_its_place_is_unreadable(self):
        (self.home / '.claude').mkdir()
        (self.home / '.claude' / 'CLAUDE.md').mkdir()
        item = self.file('~/.claude/CLAUDE.md')
        self.assertEqual((item['state'], item['sections']), ('unreadable', []))
        self.assertIn('could not read', item['message'])

    def test_listing_changes_nothing(self):
        self.put('.claude/CLAUDE.md', NOTES)
        self.put('work/app/AGENTS.md', NOTES)
        before = tree_state(self.root)
        self.listing()
        self.listing(self.display)
        rules_to_skills.read_section(self.data, None, '~/.claude/CLAUDE.md', '2', self.file('~/.claude/CLAUDE.md')['hash'], home=self.home)
        self.assertEqual(tree_state(self.root), before)


class FileStateTests(RulesFixture):
    def test_an_empty_or_blank_file_is_empty(self):
        self.put('.claude/CLAUDE.md', '')
        self.put('.codex/AGENTS.md', ' \n\n\t\n')
        for label in ('~/.claude/CLAUDE.md', '~/.codex/AGENTS.md'):
            item = self.file(label)
            self.assertEqual((item['state'], item['sections']), ('empty', []))

    def test_a_file_over_the_size_bound_is_too_large_to_read(self):
        size = conflicts.MAX_FILE_BYTES + 1
        self.put('.claude/CLAUDE.md', '', raw=b'x' * size)
        item = self.file('~/.claude/CLAUDE.md')
        self.assertEqual((item['state'], item['bytes'], item['sections'], item['hash']), ('too-large', size, [], None))
        self.assertIn('too large', item['message'])

    def test_a_file_at_the_size_bound_is_read(self):
        text = ('word ' * 100 + '\n') * 400
        raw = text.encode()[:conflicts.MAX_FILE_BYTES]
        self.put('.claude/CLAUDE.md', '', raw=raw)
        self.assertEqual(self.file('~/.claude/CLAUDE.md')['state'], 'ok')

    def test_a_file_that_is_not_utf8_is_not_read(self):
        self.put('.claude/CLAUDE.md', '', raw=b'# Title\n\xff\xfe broken\n')
        self.put('.codex/AGENTS.md', '', raw=b'# Title\x00\nbinary\n')
        for label in ('~/.claude/CLAUDE.md', '~/.codex/AGENTS.md'):
            item = self.file(label)
            self.assertEqual((item['state'], item['sections'], item['hash']), ('not-text', [], None))

    def test_a_byte_order_mark_does_not_hide_the_first_heading(self):
        self.put('.claude/CLAUDE.md', '', raw=b'\xef\xbb\xbf# First\nNever x.\n')
        self.assertEqual(self.file('~/.claude/CLAUDE.md')['sections'][0]['heading'], 'First')

    def test_crlf_files_split_like_lf_files(self):
        self.put('.claude/CLAUDE.md', NOTES)
        self.put('.codex/AGENTS.md', '', raw=NOTES.replace('\n', '\r\n').encode())
        lf, crlf = (self.file(label) for label in ('~/.claude/CLAUDE.md', '~/.codex/AGENTS.md'))
        key = lambda item: [(s['heading'], s['start'], s['end'], s['answer']) for s in item['sections']]
        self.assertEqual(key(lf), key(crlf))
        self.assertNotEqual(lf['hash'], crlf['hash'])

    def test_a_file_with_no_headings_is_one_section(self):
        self.put('.claude/CLAUDE.md', 'Use tabs.\nNever force push.\n')
        item = self.file('~/.claude/CLAUDE.md')
        self.assertEqual([(s['kind'], s['start'], s['end']) for s in item['sections']], [('preamble', 1, 2)])

    def test_import_lines_are_counted_and_not_followed(self):
        self.put('.claude/CLAUDE.md', '@AGENTS.md\n@docs/more.md\n')
        self.put('AGENTS.md', '# Never read me\n')
        item = self.file('~/.claude/CLAUDE.md')
        self.assertEqual(item['imports'], 2)
        self.assertEqual(item['sections'][0]['answer'], 'decide')
        self.assertEqual(len(self.listing()['files']), 1)

    def test_too_many_sections_is_an_honest_state(self):
        text = ''.join(f'## S{n}\ntext\n' for n in range(rules_to_skills.MAX_SECTIONS_PER_FILE + 1))
        self.put('.claude/CLAUDE.md', text)
        item = self.file('~/.claude/CLAUDE.md')
        self.assertEqual((item['state'], item['sections']), ('too-many-sections', []))
        self.assertGreater(item['lines'], 0)
        self.assertIsNotNone(item['hash'])
        self.put('.claude/CLAUDE.md', ''.join(f'## S{n}\ntext\n' for n in range(rules_to_skills.MAX_SECTIONS_PER_FILE)))
        self.assertEqual(self.file('~/.claude/CLAUDE.md')['state'], 'ok')

    def test_the_total_section_bound_stops_later_files(self):
        text = ''.join(f'## S{n}\ntext\n' for n in range(10))
        for relative in ('.claude/CLAUDE.md', '.codex/AGENTS.md', '.gemini/GEMINI.md'):
            self.put(relative, text)
        with mock.patch.object(rules_to_skills, 'MAX_SECTIONS_TOTAL', 25):
            states = [(item['state'], len(item['sections'])) for item in self.listing()['files']]
        self.assertEqual(states, [('ok', 10), ('ok', 10), ('too-many-in-total', 0)])

    @unittest.skipIf(os.name != 'posix' or os.geteuid() == 0, 'needs a file this user cannot open')
    def test_a_file_that_cannot_be_opened_is_unreadable(self):
        path = self.put('.claude/CLAUDE.md', NOTES)
        path.chmod(0)
        self.addCleanup(path.chmod, 0o600)
        item = self.file('~/.claude/CLAUDE.md')
        self.assertEqual((item['state'], item['sections']), ('unreadable', []))


class ProjectTests(RulesFixture):
    def test_a_tracked_project_lists_only_its_own_files(self):
        self.put('.claude/CLAUDE.md', NOTES)
        for relative in conflicts.PROJECT_FILES:
            self.put(relative, '# Local\nNever x.\n', base=self.project)
        result = self.listing(self.display)
        self.assertEqual((result['scope'], result['project']), ('project', self.display))
        self.assertEqual([item['label'] for item in result['files']],
                         [f'{self.display}/{relative}' for relative in conflicts.PROJECT_FILES])
        self.assertTrue(all(item['layer'] == 'project' for item in result['files']))

    def test_an_untracked_or_odd_project_is_refused(self):
        other = self.home / 'other'
        other.mkdir()
        self.put('CLAUDE.md', '# x\n', base=other)
        for value in (tracking.display_path(other), str(other), '~/work/../other', '', '~', 7, None.__class__):
            with self.subTest(value=value):
                with self.assertRaises(StoreError):
                    self.listing(value)
        with self.assertRaises(ProjectSetError) as caught:
            self.listing(tracking.display_path(other))
        self.assertEqual(caught.exception.code, 'project_not_listed')

    def test_a_tracked_folder_that_is_gone_is_unavailable(self):
        gone = self.home / 'gone'
        self.track([self.display, tracking.display_path(gone)])
        with self.assertRaises(ProjectSetError) as caught:
            self.listing(tracking.display_path(gone))
        self.assertEqual(caught.exception.code, 'project_unavailable')

    def test_a_link_that_leaves_the_project_is_not_read(self):
        outside = self.put('elsewhere/secret.md', '# Secret\nNever tell.\n')
        link = self.project / 'CLAUDE.md'
        link.symlink_to(outside)
        item = self.file(f'{self.display}/CLAUDE.md', self.display)
        self.assertEqual((item['state'], item['sections'], item['hash']), ('outside-project', [], None))
        self.assertNotIn('Secret', json.dumps(self.listing(self.display)))

    def test_a_link_inside_the_project_is_read(self):
        self.put('docs/rules.md', '# Inside\nNever x.\n', base=self.project)
        (self.project / 'AGENTS.md').symlink_to(self.project / 'docs' / 'rules.md')
        item = self.file(f'{self.display}/AGENTS.md', self.display)
        self.assertEqual((item['state'], item['sections'][0]['heading']), ('ok', 'Inside'))


class SectionTests(RulesFixture):
    def setUp(self):
        super().setUp()
        self.put('.claude/CLAUDE.md', NOTES)
        self.label = '~/.claude/CLAUDE.md'
        self.digest = self.file(self.label)['hash']

    def read(self, section='2', digest=None, label=None, project=None):
        return rules_to_skills.read_section(self.data, project, label or self.label, section,
                                            digest or self.digest, home=self.home)

    def test_only_the_asked_section_text_comes_back(self):
        result = self.read('2')
        self.assertEqual(result['section']['heading'], 'Release')
        self.assertEqual(result['section']['text'], '## Release\n' + STEPS + '\n')
        self.assertNotIn('Use tabs', json.dumps(result))
        self.assertNotIn('Never commit', json.dumps(result))

    def test_the_draft_and_the_after_step_come_with_it(self):
        result = self.read('2')
        self.assertEqual(result['draft']['name'], 'release')
        self.assertTrue(result['draft']['description'].startswith('Use when ...'))
        self.assertEqual(result['draft']['body'], '## Release\n' + STEPS)
        row = result['section']
        self.assertEqual(result['after']['sentence'],
                         f"Lines {row['start']}-{row['end']} of ~/.claude/CLAUDE.md can go once the skill works.")
        self.assertEqual(result['after']['pointer'], 'Release: use the release skill.')

    def test_a_changed_file_is_refused_with_a_clear_message(self):
        self.put('.claude/CLAUDE.md', NOTES + 'one more line\n')
        with self.assertRaises(ProjectSetError) as caught:
            self.read('2')
        self.assertEqual((caught.exception.code, caught.exception.status), ('file_changed', 409))
        self.assertIn('changed', str(caught.exception))
        self.assertIn('Reload', str(caught.exception))

    def test_a_same_size_edit_is_also_caught(self):
        self.put('.claude/CLAUDE.md', NOTES.replace('Use tabs', 'Use dots'))
        with self.assertRaises(ProjectSetError) as caught:
            self.read('2')
        self.assertEqual(caught.exception.code, 'file_changed')

    def test_a_removed_file_is_not_listed(self):
        (self.home / '.claude' / 'CLAUDE.md').unlink()
        with self.assertRaises(ProjectSetError) as caught:
            self.read('2')
        self.assertEqual((caught.exception.code, caught.exception.status), ('file_not_listed', 404))

    def test_only_listed_labels_name_a_file(self):
        outside = self.put('notes/private.md', '# Private\nNever tell.\n')
        for label in (str(outside), '~/notes/private.md', '~/.claude/../notes/private.md', '/etc/passwd',
                      '~/.claude/CLAUDE.md/', '~/.claude/claude.md', '..', '~/.claude/CLAUDE.md\x00'):
            with self.subTest(label=label):
                with self.assertRaises(StoreError):
                    self.read('1', label=label)

    def test_bad_section_numbers_are_refused(self):
        for value in ('0', '-1', '1.5', 'abc', '', ' 2', '2 ', '999', '٣', None, True, 2.0, [], '1e1'):
            with self.subTest(value=value):
                with self.assertRaises(StoreError):
                    self.read(value)
        with self.assertRaises(ProjectSetError) as caught:
            self.read('9')
        self.assertEqual(caught.exception.code, 'section_missing')

    def test_bad_hashes_are_refused(self):
        for value in ('', 'abc', 'A' * 64, '0' * 63, '0' * 65, None, 5, 'g' * 64):
            with self.subTest(value=value):
                with self.assertRaises(StoreError):
                    rules_to_skills.read_section(self.data, None, self.label, '1', value, home=self.home)

    def test_a_wrong_but_well_formed_hash_means_changed(self):
        with self.assertRaises(ProjectSetError) as caught:
            self.read('1', digest='0' * 64)
        self.assertEqual(caught.exception.code, 'file_changed')

    def test_a_project_file_section(self):
        self.put('CLAUDE.md', '# Deploy\n' + STEPS, base=self.project)
        label = f'{self.display}/CLAUDE.md'
        digest = self.file(label, self.display)['hash']
        result = self.read('1', digest=digest, label=label, project=self.display)
        self.assertEqual(result['section']['heading'], 'Deploy')
        with self.assertRaises(ProjectSetError):
            self.read('1', digest=digest, label=label)

    def test_a_section_that_is_too_large_to_draft_is_refused_but_listed(self):
        big = '## Huge\n' + ('word ' * 15 + '\n') * 1000
        self.assertGreater(len(big.encode()), rules_to_skills.MAX_DRAFT_BYTES)
        self.put('.claude/CLAUDE.md', big + '## Small\nNever x.\n')
        item = self.file(self.label)
        self.assertEqual(item['state'], 'ok')
        with self.assertRaises(ProjectSetError) as caught:
            self.read('1', digest=item['hash'])
        self.assertEqual(caught.exception.code, 'section_too_large')
        self.assertEqual(self.read('2', digest=item['hash'])['section']['heading'], 'Small')

    def test_a_file_that_became_unreadable_is_refused(self):
        self.put('.claude/CLAUDE.md', '', raw=b'\xff\xfe')
        with self.assertRaises(ProjectSetError) as caught:
            self.read('1')
        self.assertEqual(caught.exception.code, 'file_unreadable')

    def test_the_draft_goes_through_the_skill_validator(self):
        from sneck.frontmatter import dump_frontmatter
        from sneck.validator import validate_text
        draft = self.read('2')['draft']
        document = dump_frontmatter({'name': draft['name'], 'description': draft['description']}) + draft['body']
        self.assertEqual(validate_text(document, draft['name']).errors, [])


if __name__ == '__main__':
    unittest.main()
