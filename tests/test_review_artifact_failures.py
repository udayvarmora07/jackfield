"""Failure paths and path handling retained by the review extraction."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import atomic_io, backup_sync, registry, source_update
from sneck.store import Store


class ReviewArtifactFailures(unittest.TestCase):
    def test_sync_rejects_symlink_before_dotdot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'elsewhere' / 'child').mkdir(parents=True)
            (root / 'link').symlink_to(root / 'elsewhere' / 'child', target_is_directory=True)
            with self.assertRaisesRegex(backup_sync.BackupSyncError, 'path cannot contain a symlink'):
                backup_sync.read_sync_review(root / 'link' / '..' / 'data', 'a' * 32)

    @unittest.skipIf(os.name == 'nt', 'Windows cannot rename a directory that holds an open file')
    def test_atomic_write_cleans_temp_after_directory_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / 'review'
            directory.mkdir()
            moved = root / 'moved'

            def move_then_fail(fd):
                directory.rename(moved)
                raise OSError('simulated concurrent move')

            with mock.patch('sneck.atomic_io.os.fsync', side_effect=move_then_fail):
                with self.assertRaises(OSError):
                    atomic_io.atomic_write_text(directory / 'review.json', '{}')
            self.assertEqual([], list(moved.iterdir()))

    def test_failed_atomic_write_does_not_walk_the_surrounding_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / 'a' / 'b' / 'pins.json'
            (root / 'a' / 'deep' / 'down').mkdir(parents=True)
            bystander = root / 'a' / 'deep' / 'down' / 'x.sneck-tmp'
            bystander.write_text('keep')
            walked = AssertionError('walked the tree')
            with mock.patch.object(Path, 'rglob', side_effect=walked), \
                    mock.patch.object(Path, 'glob', side_effect=walked), \
                    mock.patch('sneck.atomic_io.os.walk', side_effect=walked), \
                    mock.patch('sneck.atomic_io._replace', side_effect=OSError('boom')):
                with self.assertRaises(OSError):
                    atomic_io.atomic_write_text(target, '{}')
            self.assertEqual([], list(target.parent.iterdir()))
            self.assertTrue(bystander.exists())

    def test_registry_closes_descriptor_if_fchmod_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            captured = []

            def fail(fd, mode):
                captured.append(fd)
                raise OSError('simulated fchmod failure')

            with mock.patch('sneck.review_artifacts.os.fchmod', side_effect=fail, create=True):
                with self.assertRaises(OSError):
                    registry.write_private_bytes(root / 'review.json', b'{}')
            self.assertEqual(1, len(captured))
            with self.assertRaises(OSError):
                os.fstat(captured[0])
            self.assertEqual([], list(root.iterdir()))

    def test_update_review_is_written_where_fchmod_is_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 'data')
            store.init_db()
            store.create('demo', 'Use demo when testing.')
            source = Path(tmp) / 'source'
            source.mkdir()
            (source / 'SKILL.md').write_text(
                '---\nname: demo\ndescription: Use demo when testing.\n---\nnew\n', encoding='utf-8')
            with mock.patch('os.fchmod', side_effect=OSError('unsupported'), create=True):
                review = source_update.prepare_local_update(store.data_dir, 'demo', 'global', source)
            stored = source_update.read_update_review(store.data_dir, review['review_id'])
            self.assertEqual(stored['review_state'], 'pending')
