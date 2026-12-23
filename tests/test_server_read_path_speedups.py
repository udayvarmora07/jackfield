"""Pins for the read-path shortcuts: same answers, less filesystem/path work."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import document_cache, loader


def _write_doc(directory: Path, name: str = "alpha", body: str = "body\n") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: A skill for the read-path pins.\n---\n{body}",
        encoding="utf-8",
    )
    return directory


class WalkDocumentDirsEquivalence(unittest.TestCase):
    def test_walk_matches_rglob_parents_on_awkward_tree(self):
        """Real dirs recurse; dir links are listed but not descended into."""
        tmp = tempfile.TemporaryDirectory(prefix="sneck-walk-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        _write_doc(root / "a")
        _write_doc(root / "a" / "sub" / "deep")
        (root / "directory-doc" / "SKILL.md").mkdir(parents=True)
        _write_doc(root / "directory-doc" / "SKILL.md" / "inner")
        _write_doc(root / "root-husk")
        (root / "SKILL.md.disabled").write_text("disabled", encoding="utf-8")
        (root / ".hidden").mkdir()
        (root / ".hidden" / "SKILL.md").write_text("hidden", encoding="utf-8")
        try:
            (root / "link-doc").mkdir()
            os.symlink(root / "a" / "SKILL.md", root / "link-doc" / "SKILL.md")
            os.symlink(root / "nowhere", root / "dead")
            os.symlink(root / "a", root / "linked-dir")
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        expected = {
            path.parent
            for path in root.rglob("*")
            if path.name in loader.DOCUMENT_NAMES
        }
        self.assertEqual(expected, loader._recursive_document_dirs(root))


class CopyValuePins(unittest.TestCase):
    def test_deep_and_tuple_values_are_copied_independently(self):
        deep: object = {"leaf": ["value"]}
        for _ in range(document_cache._COPY_MAX_DEPTH + 2):
            deep = [deep]
        copied = document_cache.copy_value(deep)
        self.assertEqual(deep, copied)
        self.assertIsNot(deep, copied)
        source = {"tuple": ({"nested": "value"}, 1)}
        target = document_cache.copy_value(source)
        self.assertEqual(source, target)
        self.assertIsNot(source["tuple"][0], target["tuple"][0])


class CacheSizePins(unittest.TestCase):
    def test_byte_limit_evicts_records_and_oversized_records_are_not_cached(self):
        document_cache.clear_document_cache()
        self.addCleanup(document_cache.clear_document_cache)
        first, second = ("/first/SKILL.md",), ("/other/SKILL.md",)
        record = {"body": "content"}
        limit = document_cache._entry_size(first, record)
        with mock.patch.object(document_cache, "_MAX_DOCUMENT_CACHE_BYTES", limit):
            document_cache.document_cache_store(first, record)
            self.assertEqual(document_cache.document_cache_lookup(first)["body"], "content")
            document_cache.document_cache_store(second, record)
            self.assertIsNone(document_cache.document_cache_lookup(first))
            document_cache.document_cache_store(second, record)
            self.assertEqual(document_cache.document_cache_size(), 1)
            document_cache.document_cache_store(first, {"body": "x" * limit})
            self.assertIsNone(document_cache.document_cache_lookup(first))
            self.assertEqual(document_cache.document_cache_lookup(second)["body"], "content")
            document_cache.clear_document_cache()
            self.assertEqual(document_cache._document_cache_bytes, 0)


if __name__ == "__main__":
    unittest.main()
