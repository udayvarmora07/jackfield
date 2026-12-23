"""An in-process CLI call resolves ``global`` through its own ``--data-dir``.

``WebAppServer`` leaves its Store bound in the ``scopes`` ContextVar, so the CLI
binds the requested one for the command and restores the previous one after.
"""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import context
from sneck import cli, colors, scopes
from sneck.store import Store


class CliGlobalStoreBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.stale = tempfile.TemporaryDirectory()
        self.addCleanup(self.stale.cleanup)
        env = mock.patch.dict(os.environ, {"HOME": self.tmp.name, "SNECK_DATA": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(context.set_active_store, None)

    def invoke(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--data-dir", self.tmp.name, *argv])
        return code, out.getvalue(), err.getvalue()

    def test_color_flags_do_not_leak_into_later_in_process_commands(self):
        for enabled, flag in ((False, "--color"), (True, "--no-color")):
            with self.subTest(flag=flag), mock.patch.object(colors.COLORS, "enabled", enabled):
                self.assertEqual(self.invoke([flag, "init"])[0], 0)
                self.assertIs(colors.COLORS.enabled, enabled)

    def test_color_flags_apply_to_the_error_message(self):
        for flag, colored in (("--color", True), ("--no-color", False)):
            with self.subTest(flag=flag):
                code, _out, err = self.invoke([flag, "view", "no-such-skill"])
                self.assertEqual(code, cli.EXIT_ERROR)
                self.assertIn("error:", err)
                self.assertEqual("\x1b[" in err, colored)

    def test_stale_bound_store_does_not_hide_the_requested_global_scope(self):
        stale_store = Store(Path(self.stale.name))
        context.set_active_store(stale_store)
        self.assertEqual(self.invoke(["create", "shared", "-d", "Global copy"])[0], cli.EXIT_OK)
        document = Path(self.tmp.name) / ".agents" / "skills" / "shared" / "SKILL.md"
        document.parent.mkdir(parents=True)
        document.write_text("---\nname: shared\ndescription: Agent copy\n---\nbody\n", encoding="utf-8")

        code, out, err = self.invoke(["doctor", "--scope", "all", "--json"])
        self.assertEqual(code, cli.EXIT_OK, err)
        report = json.loads(out)
        self.assertEqual([d["scopes"] for d in report["duplicates"]], [["agents", "global"]])

    def test_previous_binding_is_restored_after_the_command(self):
        stale_store = Store(Path(self.stale.name))
        context.set_active_store(stale_store)
        self.invoke(["list", "--json"])
        self.assertIs(context.ACTIVE_STORE.get(), stale_store)

    def test_binding_is_restored_when_the_command_fails(self):
        stale_store = Store(Path(self.stale.name))
        context.set_active_store(stale_store)
        code, _, _ = self.invoke(["view", "missing-skill"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIs(context.ACTIVE_STORE.get(), stale_store)

    def test_restore_targets_the_selected_agent_scope(self):
        for name, command in (("first", ["restore"]), ("second", ["trash", "restore"])):
            with self.subTest(command=command):
                self.assertEqual(self.invoke(["create", name, "-d", "Global copy"])[0], cli.EXIT_OK)
                self.assertEqual(self.invoke(["remove", name])[0], cli.EXIT_OK)
                scopes.create_skill("agents", name, "Agent copy")
                scopes.remove_skill("agents", name)

                code, out, err = self.invoke([*command, name, "--scope", "agents", "--json"])
                self.assertEqual(code, cli.EXIT_OK, err)
                self.assertEqual(json.loads(out)["scope"], "agents")
                self.assertEqual(scopes.get_skill("agents", name)["description"], "Agent copy")
                self.assertFalse((Path(self.tmp.name) / "sneck" / "skills" / name).exists())

    def test_restore_rejects_unknown_scope_without_restoring_global_copy(self):
        self.assertEqual(self.invoke(["create", "demo", "-d", "Global copy"])[0], cli.EXIT_OK)
        self.assertEqual(self.invoke(["remove", "demo"])[0], cli.EXIT_OK)
        code, _, err = self.invoke(["restore", "demo", "--scope", "unknown"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("scope", err)
        self.assertFalse((Path(self.tmp.name) / "sneck" / "skills" / "demo").exists())


if __name__ == "__main__":
    unittest.main()
