"""Native setting writers operate only on temporary project fixtures."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import stat
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from sneck.native_profiles import NativeProfileError, apply_native, preview_native, undo_native


@unittest.skipUnless(os.name == "posix" and hasattr(os, "O_NOFOLLOW"), "guarded directory descriptors")
class NativeWrites(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.project = self.root / 'project'
        self.data = self.root / 'data'
        self.project.mkdir()
        self.data.mkdir(mode=0o700)
        (self.project / '.claude').mkdir()
        (self.project / '.gemini').mkdir()
        self.path = self.project / '.claude/settings.local.json'

    def preview(self, agent='claude-code', names=None):
        return preview_native(self.project, agent, names or ['deploy'])

    def apply(self, plan, agent='claude-code', names=None, on=()):
        return apply_native(self.project, agent, [] if names == [] else (names or ['deploy']),
                            plan['plan_id'], self.data, on=on)

    def test_apply_and_undo_preserve_exact_content_and_mode(self):
        original = b'{\n  "other": 42\n}\n'
        self.path.write_bytes(original)
        self.path.chmod(0o640)
        plan = self.preview()
        self.assertEqual(self.path.read_bytes(), original)
        applied = self.apply(plan)
        self.assertEqual(json.loads(self.path.read_text())['skillOverrides']['deploy'], 'off')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)
        self.assertEqual(stat.S_IMODE((self.data / 'native-backups' / (applied['backup_id'] + '.json')).stat().st_mode), 0o600)
        undo_native(applied['backup_id'], self.data)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)

    def test_set_id_mode_survives_apply_and_undo(self):
        self.path.write_text('{}')
        self.path.chmod(0o6755)
        if stat.S_IMODE(self.path.stat().st_mode) != 0o6755:
            self.skipTest('filesystem drops set-id bits')
        applied = self.apply(self.preview())
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o6755)
        undo_native(applied['backup_id'], self.data)
        self.assertEqual(self.path.read_text(), '{}')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o6755)

    def test_backup_record_with_nul_in_project_is_refused_cleanly(self):
        self.path.write_text('{}')
        applied = self.apply(self.preview())
        backup = self.data / 'native-backups' / (applied['backup_id'] + '.json')
        record = json.loads(backup.read_text())
        record['project'] += '\0x'
        backup.write_text(json.dumps(record))
        with self.assertRaises(NativeProfileError):
            undo_native(applied['backup_id'], self.data)

    def test_absent_file_undo_and_noop(self):
        result = self.apply(self.preview())
        self.assertEqual(self.preview()['status'], 'no-op')
        undo_native(result['backup_id'], self.data)
        self.assertFalse(self.path.exists())

    def test_stale_apply_and_undo_refuse(self):
        self.path.write_text('{}')
        plan = self.preview()
        self.path.write_text('{"other": 1}')
        with self.assertRaises(NativeProfileError):
            self.apply(plan)
        applied = self.apply(self.preview())
        self.path.write_text('{"other": 2}')
        with self.assertRaises(NativeProfileError):
            undo_native(applied['backup_id'], self.data)
        self.assertEqual(self.path.read_text(), '{"other": 2}')

    def test_completed_native_rename_can_be_undone_after_interruption(self):
        before = b'{"other": 42}\n'
        self.path.write_bytes(before)
        self.path.chmod(0o640)
        plan = self.preview()
        replace = os.replace

        def interrupt_after_replace(source, destination, **kwargs):
            replace(source, destination, **kwargs)
            if destination == self.path.name:
                raise KeyboardInterrupt

        with mock.patch("sneck.native_profiles.os.replace", side_effect=interrupt_after_replace):
            with self.assertRaises(KeyboardInterrupt):
                self.apply(plan)
        receipt, = (self.data / "native-backups").glob("*.json")
        self.assertNotEqual(self.path.read_bytes(), before)
        self.assertEqual(undo_native(receipt.stem, self.data)["status"], "undone")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)

    def test_native_undo_refuses_a_byte_identical_replacement(self):
        self.path.write_text('{}')
        applied = self.apply(self.preview())
        output = self.path.read_bytes()
        info = self.path.stat()
        replacement = self.path.with_name('external.json')
        replacement.write_bytes(output)
        replacement.chmod(stat.S_IMODE(info.st_mode))
        os.utime(replacement, ns=(info.st_atime_ns, info.st_mtime_ns))
        os.replace(replacement, self.path)
        with self.assertRaisesRegex(NativeProfileError, 'file was replaced'):
            undo_native(applied['backup_id'], self.data)
        self.assertEqual(self.path.read_bytes(), output)

    def test_three_changes_undo_in_reverse_order(self):
        self.path.write_text('{}\n')
        self.path.chmod(0o640)
        applied = []
        for name in ('alpha', 'beta', 'gamma'):
            plan = self.preview(names=[name])
            applied.append(self.apply(plan, names=[name]))
        for item in reversed(applied):
            self.assertEqual(undo_native(item['backup_id'], self.data)['status'], 'undone')
        self.assertEqual(self.path.read_bytes(), b'{}\n')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)

    def test_chain_undo_when_first_change_created_file(self):
        first = self.apply(self.preview(names=['alpha']), names=['alpha'])
        second = self.apply(self.preview(names=['beta']), names=['beta'])
        undo_native(second['backup_id'], self.data)
        self.assertTrue(self.path.exists())
        undo_native(first['backup_id'], self.data)
        self.assertFalse(self.path.exists())

    def test_undo_out_of_order_is_refused(self):
        self.path.write_text('{}\n')
        first = self.apply(self.preview(names=['alpha']), names=['alpha'])
        second = self.apply(self.preview(names=['beta']), names=['beta'])
        with self.assertRaisesRegex(NativeProfileError, 'undo refused'):
            undo_native(first['backup_id'], self.data)
        self.assertEqual(json.loads(self.path.read_text())['skillOverrides'],
                         {'alpha': 'off', 'beta': 'off'})
        undo_native(second['backup_id'], self.data)
        self.assertEqual(undo_native(first['backup_id'], self.data)['status'], 'undone')

    def test_chain_undo_refuses_foreign_edit_and_replacement(self):
        self.path.write_text('{}\n')
        first = self.apply(self.preview(names=['alpha']), names=['alpha'])
        second = self.apply(self.preview(names=['beta']), names=['beta'])
        undo_native(second['backup_id'], self.data)
        output = self.path.read_bytes()
        info = self.path.stat()
        replacement = self.path.with_name('external.json')
        replacement.write_bytes(output)
        replacement.chmod(stat.S_IMODE(info.st_mode))
        os.utime(replacement, ns=(info.st_atime_ns, info.st_mtime_ns))
        os.replace(replacement, self.path)
        with self.assertRaisesRegex(NativeProfileError, 'file was replaced'):
            undo_native(first['backup_id'], self.data)
        self.path.write_text('{"external": true}\n')
        with self.assertRaisesRegex(NativeProfileError, 'changed after apply'):
            undo_native(first['backup_id'], self.data)

    def test_chain_undo_several_agents_in_one_group(self):
        group = {'id': 'a' * 32, 'agents': ['claude-code', 'gemini'],
                 'at': '2026-12-21T10:00:00Z'}
        claude = apply_native(self.project, 'claude-code', ['alpha'],
                              self.preview(names=['alpha'])['plan_id'], self.data, group=group)
        gemini = apply_native(self.project, 'gemini', ['alpha'],
                              self.preview(agent='gemini', names=['alpha'])['plan_id'],
                              self.data, group=group)
        later = self.apply(self.preview(names=['beta']), names=['beta'])
        undo_native(later['backup_id'], self.data)
        undo_native(claude['backup_id'], self.data)
        self.assertFalse(self.path.exists())
        gemini_path = self.project / '.gemini/settings.json'
        self.assertTrue(gemini_path.exists())
        undo_native(gemini['backup_id'], self.data)
        self.assertFalse(gemini_path.exists())

    def test_crash_before_undone_file_keeps_earlier_undo_refused(self):
        self.path.write_text('{}\n')
        first = self.apply(self.preview(names=['alpha']), names=['alpha'])
        second = self.apply(self.preview(names=['beta']), names=['beta'])
        real_replace = os.replace

        def fail_record_update(source, destination, **kwargs):
            if destination == second['backup_id'] + '.json':
                raise OSError('simulated crash')
            return real_replace(source, destination, **kwargs)

        with mock.patch('sneck.native_profiles.os.replace', side_effect=fail_record_update):
            with self.assertRaises(NativeProfileError):
                undo_native(second['backup_id'], self.data)
        self.assertEqual(json.loads(self.path.read_text())['skillOverrides'], {'alpha': 'off'})
        with self.assertRaisesRegex(NativeProfileError, 'undo refused'):
            undo_native(first['backup_id'], self.data)

    def test_invalid_revision_fields_are_refused(self):
        self.path.write_text('{}')
        applied = self.apply(self.preview())
        backup = self.data / 'native-backups' / (applied['backup_id'] + '.json')
        original = json.loads(backup.read_text())
        for field, value in (('pre_file', 'gone'), ('pre_file', None), ('undone_file', [1, 2])):
            record = {**original, field: value}
            backup.write_text(json.dumps(record))
            backup.chmod(0o600)
            with self.assertRaisesRegex(NativeProfileError, 'Invalid backup record'):
                undo_native(applied['backup_id'], self.data)

    def test_old_record_without_revision_fields_still_undoes(self):
        self.path.write_text('{}')
        applied = self.apply(self.preview())
        backup = self.data / 'native-backups' / (applied['backup_id'] + '.json')
        record = json.loads(backup.read_text())
        record.pop('pre_file', None)
        record.pop('undone_file', None)
        backup.write_text(json.dumps(record))
        backup.chmod(0o600)
        self.assertEqual(undo_native(applied['backup_id'], self.data)['status'], 'undone')
        self.assertEqual(self.path.read_text(), '{}')

    def _swap_claude_folder(self):
        os.rename(self.project / '.claude', self.project / 'old-claude')
        (self.project / '.claude').mkdir()
        (self.project / '.claude/settings.local.json').write_text('{"external": true}\n')

    def test_apply_refuses_when_folder_is_replaced_before_write(self):
        self.path.write_text('{}\n')
        plan = self.preview(names=['alpha'])
        real_replace = os.replace
        swapped = []

        def replace_then_swap(source, destination, **kwargs):
            if destination == self.path.name and not swapped:
                swapped.append(True)
                self._swap_claude_folder()
            return real_replace(source, destination, **kwargs)

        with mock.patch('sneck.native_profiles.os.replace', side_effect=replace_then_swap):
            with self.assertRaises(NativeProfileError) as ctx:
                self.apply(plan, names=['alpha'])
        backup, = (self.data / 'native-backups').glob('*.json')
        self.assertIn('uncertain', str(ctx.exception).lower())
        self.assertIn(backup.stem, str(ctx.exception))
        live = json.loads((self.project / '.claude/settings.local.json').read_text())
        self.assertEqual(live, {'external': True})

    def test_undo_restore_refuses_when_folder_is_replaced(self):
        self.path.write_text('{}\n')
        applied = self.apply(self.preview(names=['alpha']), names=['alpha'])
        real_replace = os.replace
        swapped = []

        def replace_then_swap(source, destination, **kwargs):
            if destination == self.path.name and not swapped:
                swapped.append(True)
                self._swap_claude_folder()
            return real_replace(source, destination, **kwargs)

        with mock.patch('sneck.native_profiles.os.replace', side_effect=replace_then_swap):
            with self.assertRaises(NativeProfileError) as ctx:
                undo_native(applied['backup_id'], self.data)
        self.assertIn('uncertain', str(ctx.exception).lower())
        self.assertIn(applied['backup_id'], str(ctx.exception))

    def test_undo_remove_refuses_when_folder_is_replaced(self):
        applied = self.apply(self.preview(names=['alpha']), names=['alpha'])
        real_unlink = os.unlink
        swapped = []

        def unlink_then_swap(path, *args, **kwargs):
            if path == self.path.name and kwargs.get('dir_fd') is not None and not swapped:
                swapped.append(True)
                self._swap_claude_folder()
            return real_unlink(path, *args, **kwargs)

        with mock.patch('sneck.native_profiles.os.unlink', side_effect=unlink_then_swap):
            with self.assertRaises(NativeProfileError) as ctx:
                undo_native(applied['backup_id'], self.data)
        self.assertIn('uncertain', str(ctx.exception).lower())
        self.assertIn(applied['backup_id'], str(ctx.exception))

    def test_refuses_noncanonical_json_and_symlinks(self):
        for data in ('{ "other": 1 }', '{"x":1,"x":2}', '{/* comment */}'):
            self.path.write_text(data)
            with self.assertRaises(NativeProfileError):
                self.preview()
        self.path.unlink()
        victim = self.root / 'victim'
        victim.write_text('{}')
        self.path.symlink_to(victim)
        with self.assertRaises(NativeProfileError):
            self.preview()
        self.assertEqual(victim.read_text(), '{}')

    def test_gemini_and_opencode_dialects(self):
        gemini = self.project / '.gemini/settings.json'
        gemini.write_text('{}')
        plan = self.preview('gemini')
        self.apply(plan, 'gemini')
        self.assertEqual(json.loads(gemini.read_text())['skills']['disabled'], ['deploy'])
        opencode = self.project / 'opencode.json'
        for original in ('{"permission": {"skill": {}}}', '{"permissions": []}'):
            opencode.write_text(original)
            plan = self.preview('opencode', ['deploy', 'review'])
            self.apply(plan, 'opencode', ['deploy', 'review'])
            self.assertEqual(self.preview('opencode', ['deploy', 'review'])['status'], 'no-op')
        opencode.write_text('{}\n')
        plan = self.preview('opencode')
        self.assertEqual(plan['status'], 'will-change')
        self.apply(plan, 'opencode')
        self.assertEqual(json.loads(opencode.read_text())['permission']['skill'], {'deploy': 'deny'})

    def test_symlink_parent_and_changed_mode_are_refused(self):
        (self.project / '.claude').rmdir()
        outside = self.root / 'outside'
        outside.mkdir()
        (self.project / '.claude').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(NativeProfileError):
            self.preview()
        (self.project / '.claude').unlink()
        (self.project / '.claude').mkdir()
        self.path.write_text('{}')
        self.path.chmod(0o640)
        applied = self.apply(self.preview())
        self.path.chmod(0o600)
        with self.assertRaises(NativeProfileError):
            undo_native(applied['backup_id'], self.data)

    def test_opencode_extra_settings_are_refused(self):
        (self.project / 'opencode.json').write_text('{"permissions": []}')
        (self.project / 'opencode.jsonc').write_text('{}')
        with self.assertRaises(NativeProfileError):
            self.preview('opencode')

    def test_preview_suppresses_compact_lines_with_unrelated_secrets(self):
        secret = 'unrelated-secret-7392'
        self.path.write_text(json.dumps({'credential': secret, 'skillOverrides': {}}))
        plan = self.preview()
        self.assertNotIn(secret, json.dumps(plan))
        self.assertEqual(plan['diff'], '')
        self.assertTrue(plan['diff_suppressed'])
        self.assertEqual(plan['changes'], [{'skill': 'deploy', 'operation': 'ensure off'}])
        self.apply(plan)
        self.assertEqual(json.loads(self.path.read_text())['credential'], secret)

    def test_preview_diff_has_no_unrelated_context(self):
        secret = 'unrelated-secret-1283'
        self.path.write_text(json.dumps({'credential': secret, 'skillOverrides': {'deploy': 'on'}}, indent=2) + '\n')
        plan = self.preview()
        self.assertNotIn(secret, json.dumps(plan))
        self.assertFalse(plan['diff_suppressed'])
        self.assertIn('deploy', plan['diff'])
        self.assertNotIn('credential', plan['diff'])

    def test_target_container_with_unrelated_value_is_suppressed(self):
        secret = 'unrelated-secret-4582'
        self.path.write_text(json.dumps({'skillOverrides': {secret: 'on'}}))
        plan = self.preview()
        self.assertTrue(plan['diff_suppressed'])
        self.assertNotIn(secret, json.dumps(plan))

    def test_recheck_refuses_concurrent_write_after_backup(self):
        self.path.write_text('{}')
        plan = self.preview()
        from sneck import native_profiles
        original = native_profiles._write_new
        def mutate(fd, name, data, mode):
            info = original(fd, name, data, mode)
            if name.startswith('.sneck-'):
                self.path.write_text('{"other": 3}')
            return info
        with mock.patch.object(native_profiles, '_write_new', side_effect=mutate):
            with self.assertRaises(NativeProfileError):
                self.apply(plan)
        self.assertEqual(self.path.read_text(), '{"other": 3}')


    def test_engine_turning_on_claude_only_changes_off_values(self):
        self.path.write_text(json.dumps({
            'skillOverrides': {'deploy': 'off', 'keep-name-only': 'name-only',
                               'keep-user-only': 'user-invocable-only', 'already': 'on'},
        }, indent=2) + '\n')
        plan = preview_native(self.project, 'claude-code', [], ['deploy', 'keep-name-only', 'keep-user-only'])
        self.assertEqual(plan['status'], 'will-change')
        result = apply_native(self.project, 'claude-code', [], plan['plan_id'], self.data,
                              on=['deploy', 'keep-name-only', 'keep-user-only'])
        self.assertEqual(result['status'], 'applied')
        after = json.loads(self.path.read_text())['skillOverrides']
        self.assertEqual(after, {'keep-name-only': 'name-only',
                                 'keep-user-only': 'user-invocable-only', 'already': 'on'})

    def test_engine_turning_on_with_lower_layer_off_sets_on_and_removes_empty_object(self):
        self.path.write_text(json.dumps({'skillOverrides': {'deploy': 'off'}}) + '\n')
        plan = preview_native(self.project, 'claude-code', [], [('deploy', True)])
        self.apply(plan, 'claude-code', [], on=[('deploy', True)])
        self.assertEqual(json.loads(self.path.read_text()), {'skillOverrides': {'deploy': 'on'}})
        self.path.write_text(json.dumps({'skillOverrides': {'deploy': 'off'}}) + '\n')
        plan = preview_native(self.project, 'claude-code', [], ['deploy'])
        self.apply(plan, 'claude-code', [], on=['deploy'])
        self.assertEqual(json.loads(self.path.read_text()), {})
        self.path.write_text('{}\n')
        unchanged = preview_native(self.project, 'claude-code', [], ['deploy'])
        self.assertEqual(unchanged['status'], 'no-op')
        self.assertEqual(self.path.read_text(), '{}\n')
        self.path.unlink()
        missing = preview_native(self.project, 'claude-code', [], ['deploy'])
        self.assertEqual(missing['status'], 'no-op')
        self.assertFalse(self.path.exists())

    def test_engine_turning_on_gemini_removes_exact_and_reports_still_off(self):
        gemini = self.project / '.gemini/settings.json'
        gemini.write_text(json.dumps({'skills': {'disabled': ['deploy', 'other', 'deploy']}}) + '\n')
        plan = preview_native(self.project, 'gemini', [], [('deploy', True)])
        self.assertEqual(plan.get('still_off'), ['deploy'])
        self.apply(plan, 'gemini', [], on=[('deploy', True)])
        self.assertEqual(json.loads(gemini.read_text()), {'skills': {'disabled': ['other']}})
        self.assertEqual(preview_native(self.project, 'gemini', [], ['other'])['status'], 'will-change')

    def test_engine_turning_on_opencode_dialects_and_ask(self):
        opencode = self.project / 'opencode.json'
        cases = [
            ({'permission': {'skill': {'*': 'deny'}}}, {'permission': {'skill': {'*': 'deny', 'deploy': 'allow'}}}),
            ({'permission': {'skill': {'deploy': 'deny', 'later': 'ask'}}},
             {'permission': {'skill': {'later': 'ask'}}}),
            ({'permission': {'skill': {'deploy': 'ask'}}}, {'permission': {'skill': {'deploy': 'ask'}}}),
            ({'permissions': [{'action': 'skill', 'resource': '*', 'effect': 'deny'}]},
             {'permissions': [{'action': 'skill', 'resource': '*', 'effect': 'deny'},
                              {'action': 'skill', 'resource': 'deploy', 'effect': 'allow'}]}),
            ({'permissions': [{'action': 'skill', 'resource': 'deploy', 'effect': 'deny'}]},
             {'permissions': []}),
            ({'permissions': [{'action': 'skill', 'resource': 'deploy', 'effect': 'ask'}]},
             {'permissions': [{'action': 'skill', 'resource': 'deploy', 'effect': 'ask'}]}),
        ]
        for before, after in cases:
            with self.subTest(before=before):
                opencode.write_text(json.dumps(before) + '\n')
                plan = preview_native(self.project, 'opencode', [], ['deploy'])
                self.apply(plan, 'opencode', [], on=['deploy'])
                self.assertEqual(json.loads(opencode.read_text()), after)

    def test_engine_on_validation_and_plan_ids(self):
        for off, on in (([], []), (['deploy'], ['deploy'])):
            with self.assertRaises(NativeProfileError):
                preview_native(self.project, 'claude-code', off, on)
        with_off = preview_native(self.project, 'claude-code', ['deploy'])
        with_empty = preview_native(self.project, 'claude-code', ['deploy'], ())
        self.assertEqual(with_off['plan_id'], with_empty['plan_id'])
        with_on = preview_native(self.project, 'claude-code', ['review'], ['deploy'])
        without_on = preview_native(self.project, 'claude-code', ['review'])
        self.assertNotEqual(with_on['plan_id'], without_on['plan_id'])

    def test_engine_missing_folder_created_and_removed_on_undo(self):
        (self.project / '.claude').rmdir()
        plan = preview_native(self.project, 'claude-code', ['deploy'])
        self.assertEqual(plan['status'], 'will-change')
        self.assertTrue(plan['creates_folder'])
        self.assertTrue(plan['creates_file'])
        applied = self.apply(plan)
        self.assertTrue((self.project / '.claude').is_dir())
        self.assertEqual(stat.S_IMODE((self.project / '.claude').stat().st_mode), 0o755)
        self.assertEqual(json.loads(self.path.read_text())['skillOverrides'], {'deploy': 'off'})
        record = json.loads((self.data / 'native-backups' / (applied['backup_id'] + '.json')).read_text())
        self.assertTrue(record['created_folder'])
        undo_native(applied['backup_id'], self.data)
        self.assertFalse((self.project / '.claude').exists())

    def test_engine_undo_keeps_created_folder_that_got_another_file(self):
        (self.project / '.gemini').rmdir()
        gemini = self.project / '.gemini/settings.json'
        plan = preview_native(self.project, 'gemini', ['deploy'])
        applied = self.apply(plan, 'gemini')
        (self.project / '.gemini/other.txt').write_text('keep me')
        undo_native(applied['backup_id'], self.data)
        self.assertFalse(gemini.exists())
        self.assertTrue((self.project / '.gemini/other.txt').is_file())

    def test_engine_folder_appearing_between_preview_and_apply(self):
        (self.project / '.claude').rmdir()
        plan = preview_native(self.project, 'claude-code', ['deploy'])
        (self.project / '.claude').mkdir()
        applied = self.apply(plan)
        record = json.loads((self.data / 'native-backups' / (applied['backup_id'] + '.json')).read_text())
        self.assertFalse(record['created_folder'])
        (self.project / '.claude/other.txt').write_text('x')
        undo_native(applied['backup_id'], self.data)
        self.assertTrue((self.project / '.claude').is_dir())

    def test_engine_linked_missing_folder_and_broken_link_refused(self):
        (self.project / '.claude').rmdir()
        victim = self.root / 'victim'
        victim.mkdir()
        (self.project / '.claude').symlink_to(victim, target_is_directory=True)
        with self.assertRaises(NativeProfileError):
            preview_native(self.project, 'claude-code', ['deploy'])
        (self.project / '.claude').unlink()
        (self.project / '.claude').symlink_to(self.root / 'gone', target_is_directory=True)
        with self.assertRaises(NativeProfileError):
            preview_native(self.project, 'claude-code', ['deploy'])

    def test_engine_opencode_new_v1_shape_and_extra_layers(self):
        opencode = self.project / 'opencode.json'
        (self.project / '.opencode/skills/example').mkdir(parents=True)
        plan = preview_native(self.project, 'opencode', ['deploy'])
        self.assertFalse(plan['diff_suppressed'])
        applied = self.apply(plan, 'opencode')
        self.assertEqual(json.loads(opencode.read_text()),
                         {'permission': {'skill': {'deploy': 'deny'}}})
        undo_native(applied['backup_id'], self.data)
        self.assertFalse(opencode.exists())
        opencode.write_text('{}\n')
        plan = preview_native(self.project, 'opencode', ['deploy'])
        self.apply(plan, 'opencode')
        self.assertEqual(json.loads(opencode.read_text()),
                         {'permission': {'skill': {'deploy': 'deny'}}})
        opencode.write_text(json.dumps({'permission': {'bash': 'allow'}}) + '\n')
        plan = preview_native(self.project, 'opencode', ['deploy'])
        self.apply(plan, 'opencode')
        self.assertEqual(json.loads(opencode.read_text()),
                         {'permission': {'bash': 'allow', 'skill': {'deploy': 'deny'}}})
        for bad in ({'permission': {'skill': 'deny'}}, {'permission': 'deny'},
                    {'permission': {'skill': {}}, 'permissions': []}):
            with self.subTest(bad=bad):
                opencode.write_text(json.dumps(bad) + '\n')
                with self.assertRaises(NativeProfileError):
                    preview_native(self.project, 'opencode', ['deploy'])
        (self.project / 'opencode.jsonc').write_text('{}')
        with self.assertRaises(NativeProfileError):
            preview_native(self.project, 'opencode', ['deploy'])
        (self.project / 'opencode.jsonc').unlink()
        (self.project / '.opencode/opencode.json').write_text('{}')
        with self.assertRaises(NativeProfileError):
            preview_native(self.project, 'opencode', ['deploy'])

    def test_engine_turning_on_lower_layer_when_no_rule_exists(self):
        missing = preview_native(self.project, 'claude-code', [], [('deploy', True)])
        self.assertEqual(missing['status'], 'will-change')
        self.assertEqual(missing.get('turned_on'), ['deploy'])
        self.apply(missing, 'claude-code', [], on=[('deploy', True)])
        self.assertEqual(json.loads(self.path.read_text()), {'skillOverrides': {'deploy': 'on'}})
        opencode = self.project / 'opencode.json'
        plan = preview_native(self.project, 'opencode', [], [('deploy', True)])
        self.assertEqual(plan['status'], 'will-change')
        self.assertEqual(plan.get('turned_on'), ['deploy'])
        self.apply(plan, 'opencode', [], on=[('deploy', True)])
        self.assertEqual(json.loads(opencode.read_text()),
                         {'permission': {'skill': {'deploy': 'allow'}}})
        opencode.write_text(json.dumps({'permissions': []}) + '\n')
        plan = preview_native(self.project, 'opencode', [], [('deploy', True)])
        self.assertEqual(plan['status'], 'will-change')
        self.assertEqual(plan.get('turned_on'), ['deploy'])
        self.apply(plan, 'opencode', [], on=[('deploy', True)])
        self.assertEqual(json.loads(opencode.read_text()),
                         {'permissions': [{'action': 'skill', 'resource': 'deploy', 'effect': 'allow'}]})
        (self.project / '.claude/settings.local.json').write_text(
            json.dumps({'skillOverrides': {'deploy': 'name-only'}}) + '\n')
        plan = preview_native(self.project, 'claude-code', [], [('deploy', True)])
        self.assertEqual(plan['status'], 'no-op')
        self.assertEqual(plan.get('still_off'), ['deploy'])
        self.assertNotIn('turned_on', plan)

    def test_engine_limits_include_the_numbers(self):
        for agent, count, word in (('claude-code', 10001, '10,000'), ('gemini', 1001, '1,000'),
                                   ('opencode', 257, '256')):
            names = [f's{i}' for i in range(count)]
            with self.subTest(agent=agent):
                with self.assertRaisesRegex(NativeProfileError, word):
                    preview_native(self.project, agent, names)
        gemini = self.project / '.gemini/settings.json'
        gemini.write_text(json.dumps({'skills': {'disabled': [f's{i}' for i in range(1000)]}}) + '\n')
        with self.assertRaisesRegex(NativeProfileError, '1,000'):
            preview_native(self.project, 'gemini', ['extra'])
        opencode = self.project / 'opencode.json'
        rules = [{'action': 'skill', 'resource': f's{i}', 'effect': 'deny'} for i in range(256)]
        opencode.write_text(json.dumps({'permissions': rules}) + '\n')
        with self.assertRaisesRegex(NativeProfileError, '256'):
            preview_native(self.project, 'opencode', ['extra'])

    def test_engine_group_metadata_and_old_record_undo(self):
        group = {'id': 'a' * 32, 'agents': ['claude-code'], 'at': '2026-01-01T00:00:00Z'}
        applied = apply_native(self.project, 'claude-code', ['deploy'],
                               preview_native(self.project, 'claude-code', ['deploy'])['plan_id'],
                               self.data, group=group)
        record_path = self.data / 'native-backups' / (applied['backup_id'] + '.json')
        record = json.loads(record_path.read_text())
        self.assertEqual(record['group'], group)
        self.assertIs(record['created_folder'], False)
        undo_native(applied['backup_id'], self.data)
        self.assertFalse(self.path.exists())
        applied = self.apply(self.preview())
        record_path = self.data / 'native-backups' / (applied['backup_id'] + '.json')
        old = json.loads(record_path.read_text())
        old.pop('group', None)
        old.pop('created_folder', None)
        record_path.write_text(json.dumps(old))
        record_path.chmod(0o600)
        self.assertEqual(undo_native(applied['backup_id'], self.data)['status'], 'undone')
        self.assertFalse(self.path.exists())

    def test_engine_crlf_tab_indentation_roundtrip(self):
        original = (b'{\r\n\t"other": 1,\r\n\t"skillOverrides": {\r\n'
                    b'\t\t"deploy": "on"\r\n\t}\r\n}\r\n')
        self.path.write_bytes(original)
        plan = self.preview()
        self.assertFalse(plan['diff_suppressed'])
        applied = self.apply(plan)
        after = self.path.read_bytes()
        self.assertIn(b'\r\n', after)
        self.assertIn(b'\t', after)
        self.assertEqual(json.loads(after)['skillOverrides']['deploy'], 'off')
        undo_native(applied['backup_id'], self.data)
        self.assertEqual(self.path.read_bytes(), original)


    def test_engine_result_over_one_mib_is_refused(self):
        payload = 'a' * (1024 * 1024 - 40)
        data = json.dumps({'other': payload}, separators=(',', ':')).encode()
        self.assertLessEqual(len(data), 1024 * 1024)
        self.assertGreater(len(data), 1024 * 1024 - 60)
        self.path.write_bytes(data)
        with self.assertRaisesRegex(NativeProfileError, '1 MiB'):
            preview_native(self.project, 'claude-code', ['deploy'])

    def test_engine_readers_accept_written_shapes(self):
        from sneck import native_state
        home = self.root / 'home'
        home.mkdir()
        opencode = self.project / 'opencode.json'
        plan = preview_native(self.project, 'opencode', ['deploy'])
        self.apply(plan, 'opencode')
        observed = native_state.observe_native_state('opencode', 'deploy', home=home, project=self.project)
        target = next(entry for entry in observed['sources'] if entry['source'] == 'project')
        self.assertEqual(target.get('declared'), 'deny')
        opencode.write_text(json.dumps({'permission': {'skill': {'*': 'deny'}}}) + '\n')
        plan = preview_native(self.project, 'opencode', [], ['deploy'])
        self.apply(plan, 'opencode', [], on=['deploy'])
        observed = native_state.observe_native_state('opencode', 'deploy', home=home, project=self.project)
        target = next(entry for entry in observed['sources'] if entry['source'] == 'project')
        self.assertEqual(target.get('declared'), 'allow')


class NativeHandoffs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.project = root / 'project'
        self.data = root / 'data'
        self.project.mkdir()
        self.data.mkdir(mode=0o700)

    def test_codex_argv_is_structured_and_apply_refuses(self):
        plan = preview_native(self.project, 'codex', ['review', 'deploy'])
        self.assertEqual(plan['status'], 'launch-only')
        self.assertEqual(plan['argv'], ['codex', '-c', 'skills.config=[{name = "deploy", enabled = false}, {name = "review", enabled = false}]'])
        parsed = tomllib.loads(plan['argv'][2])
        self.assertEqual(parsed['skills']['config'], [
            {'name': 'deploy', 'enabled': False}, {'name': 'review', 'enabled': False}])
        with self.assertRaises(NativeProfileError):
            apply_native(self.project, 'codex', ['review', 'deploy'], plan['plan_id'], self.data)
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertEqual(list(self.data.iterdir()), [])

    def test_commandcode_patch_and_apply_refuse(self):
        plan = preview_native(self.project, 'commandcode', ['deploy'])
        self.assertEqual(plan['status'], 'manual-patch')
        self.assertEqual(plan['patch']['key'], 'disabledSkills')
        self.assertEqual(plan['patch']['names'], ['deploy'])
        with self.assertRaises(NativeProfileError):
            apply_native(self.project, 'commandcode', ['deploy'], plan['plan_id'], self.data)
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertEqual(list(self.data.iterdir()), [])

    def test_handoff_rejects_unsafe_names(self):
        for agent in ('codex', 'commandcode'):
            for name in ('../escape', 'x"; echo bad', 'plugin:name'):
                with self.subTest(agent=agent, name=name):
                    with self.assertRaises(ValueError):
                        preview_native(self.project, agent, [name])


if __name__ == '__main__':
    unittest.main()
