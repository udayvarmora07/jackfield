"""Regression checks for interpreter-local collection and shard identity audits."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "tools" / "parallel_tests.py"
spec = importlib.util.spec_from_file_location("parallel_test_audit", PATH)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class IdentityAuditTests(unittest.TestCase):
    def test_same_count_with_substitution_is_rejected(self):
        missing, extra = tool.audit_ids(["setup.a", "test.a"], ["setup.a"],
                                        [["setup.a", "test.b"]])
        self.assertEqual(dict(missing), {"test.a": 1})
        self.assertEqual(dict(extra), {"test.b": 1})

    def test_repeated_setup_ids_are_counted_once_per_shard(self):
        missing, extra = tool.audit_ids(["setup.a", "test.a", "test.b"], ["setup.a"],
                                        [["setup.a", "test.a"], ["setup.a", "test.b"]])
        self.assertFalse(missing or extra)
        missing, _ = tool.audit_ids(["setup.a", "test.a", "test.b"], ["setup.a"],
                                     [["setup.a", "test.a"], ["test.b"]])
        self.assertEqual(dict(missing), {"setup.a": 1})

    def test_discovery_uses_the_requested_interpreter(self):
        calls = []
        class Process:
            returncode = 0
            stdout = None
            def poll(self):
                return 0
            def communicate(self):
                return ("", None)
        def start(python, mode, names, base):
            calls.append((python, mode))
            return Process(), mode
        def read(process, report, label):
            return True, {"ids": ["setup.a"], "setup": ["setup.a"], "ran": 1, "skipped": 0}
        with patch.object(tool, "start_child", side_effect=start), \
             patch.object(tool, "read_child", side_effect=read), \
             patch.object(tool, "partition", return_value=[[]]):
            ok, count, _ = tool.run_interpreter("target-python", 1, ".")
        self.assertTrue(ok)
        self.assertEqual(count, 1)
        self.assertEqual(calls, [("target-python", "discover"), ("target-python", "run")])

    def test_child_collects_and_runs_setup_before_module_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "test_00_portable_environment.py").write_text(
                "import builtins\nbuiltins._sharder_setup_marker = True\n"
                "import unittest\nclass Setup(unittest.TestCase):\n def test_setup(self): pass\n")
            (root / "test_sample.py").write_text(
                "import builtins\nassert builtins._sharder_setup_marker\n"
                "import unittest\nclass Sample(unittest.TestCase):\n def test_sample(self): pass\n")
            report = root / "ids.json"
            # Exercise a fresh process so imports cannot inherit this test's state.
            code = ("import importlib.util; from pathlib import Path; "
                    f"s=importlib.util.spec_from_file_location('runner', {str(PATH)!r}); "
                    "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
                    f"m.ROOT=Path({tmp!r}); m.TESTS=m.ROOT; "
                    f"raise SystemExit(m.child('run', {str(report)!r}, ['test_sample']))")
            import subprocess
            run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            import json
            self.assertEqual(len(json.loads(report.read_text())["ids"]), 2)

    def test_real_shards_audit_a_small_suite(self):
        import shutil
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools").mkdir()
            (root / "tests").mkdir()
            shutil.copy(PATH, root / "tools" / "parallel_tests.py")
            (root / "tests" / "test_00_portable_environment.py").write_text(
                "import builtins, unittest\nbuiltins._sharder_ready = True\n"
                "class Setup(unittest.TestCase):\n def test_setup(self): pass\n")
            for name in ("one", "two"):
                (root / "tests" / f"test_{name}.py").write_text(
                    "import builtins, unittest\nassert builtins._sharder_ready\n"
                    "class Case(unittest.TestCase):\n def test_item(self): pass\n")
            run = subprocess.run([sys.executable, str(root / "tools" / "parallel_tests.py"),
                                  "--shards", "2"], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("3 discovered tests, 2 shards", run.stdout)
            self.assertIn("4 tests, 0 skips", run.stdout)


if __name__ == "__main__":
    unittest.main()
