"""Regression checks for interpreter-local collection and shard identity audits."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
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
        def read(process, report, label, deadline=None):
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

    def test_a_hung_shard_fails_by_the_deadline_and_is_stopped(self):
        import subprocess
        import time
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "ids.json"
            report.with_suffix(".log").write_text("still running test_hang\n", encoding="utf-8")
            process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            try:
                started = time.monotonic()
                with patch("builtins.print") as printed:
                    ok, data = tool.read_child(process, report, "shard 0", time.monotonic() + 0.2)
                self.assertLess(time.monotonic() - started, 30)
                self.assertEqual((ok, data), (False, None))
                self.assertIsNotNone(process.poll(), "the hung shard was left running")
                output = " ".join(str(arg) for call in printed.call_args_list for arg in call.args)
                self.assertIn("timed out", output)
                self.assertIn("test_hang", output)
            finally:
                tool.stop(process)

    def test_discovery_is_stopped_when_waiting_is_interrupted(self):
        class Process:
            returncode = None
            stopped = False
            def poll(self):
                return None if not self.stopped else -15
            def terminate(self):
                self.stopped = True
            def wait(self, timeout=None):
                return -15
        process = Process()
        with patch.object(tool, "start_child", return_value=(process, "report")), \
             patch.object(tool, "read_child", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                tool.run_interpreter("target-python", 1, ".")
        self.assertTrue(process.stopped)

    def test_timeout_must_be_positive(self):
        with patch("sys.stderr"), self.assertRaises(SystemExit) as stopped:
            tool.main(["--timeout", "0"])
        self.assertEqual(stopped.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
