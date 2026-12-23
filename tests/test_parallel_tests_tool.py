"""The opt-in sharded runner must cover every test module exactly once."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import importlib.util
from pathlib import Path
import tempfile
import unittest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "parallel_tests.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("parallel_tests_tool", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PartitionTests(unittest.TestCase):
    def modules(self, sizes):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in root.iterdir()] and root.rmdir())
        paths = []
        for name, size in sizes.items():
            path = root / f"{name}.py"
            path.write_text("#" * size)
            paths.append(path)
        return paths

    def test_every_module_lands_in_exactly_one_shard(self):
        tool = load_tool()
        paths = self.modules({f"test_{index}": 10 + index for index in range(11)})
        groups = tool.partition(paths, 4)
        flat = sorted(name for group in groups for name in group)
        self.assertEqual(flat, sorted(path.stem for path in paths))

    def test_shards_are_balanced_by_size_and_never_empty(self):
        tool = load_tool()
        paths = self.modules({"test_big": 100, "test_a": 50, "test_b": 50, "test_c": 50, "test_d": 50})
        groups = tool.partition(paths, 3)
        self.assertEqual(len(groups), 3)
        self.assertTrue(all(groups))
        self.assertEqual(groups[0], ["test_big"])

    def test_more_shards_than_modules_gives_one_module_each(self):
        tool = load_tool()
        paths = self.modules({"test_a": 5, "test_b": 6})
        self.assertEqual(sorted(sum(tool.partition(paths, 8), [])), ["test_a", "test_b"])
        self.assertEqual(len(tool.partition(paths, 8)), 2)
        self.assertEqual(len(tool.partition(paths, 0)), 1)


if __name__ == "__main__":
    unittest.main()
