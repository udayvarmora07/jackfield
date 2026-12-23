"""Helper behaviour and the public names the ``sneck.cli`` adapter keeps."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import unittest

from sneck import cli, cli_handlers, key_support
from sneck.cli_output import err, print_json, render_table, truncate


class HelperCompatibilityTests(unittest.TestCase):

    def test_cli_output_helpers_print_truncate_and_tabulate(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            print_json({"ok": True})
            err("blocked")
        self.assertEqual(json.loads(stdout.getvalue()), {"ok": True})
        self.assertIn("blocked", stderr.getvalue())
        self.assertEqual(truncate("abcdef", 5), "ab...")
        self.assertEqual(truncate("abcde", 5), "abcde")
        self.assertEqual(render_table([["A", "B"], ["long", "b"]]).splitlines()[1], "long   b")
        self.assertEqual(render_table([]), "")

    def test_a_key_is_documented_if_any_agent_documents_it(self):
        self.assertTrue(key_support.documents_anywhere("disable-model-invocation"))
        self.assertTrue(key_support.documents_anywhere("metadata"))
        self.assertTrue(key_support.documents_anywhere("disable-slash-command"))
        self.assertFalse(key_support.documents_anywhere("not-a-documented-key"))

    def test_cli_public_handler_exports_remain_available(self):
        self.assertIs(cli.COMMANDS, cli_handlers.COMMANDS)
        handlers = (
            'cmd_init',
            'cmd_list',
            'cmd_create',
            'cmd_add',
            'cmd_view',
            'cmd_edit',
            'cmd_open',
            'cmd_remove',
            'cmd_disable',
            'cmd_enable',
            'cmd_validate',
            'cmd_search',
            'cmd_import',
            'cmd_export',
            'cmd_backup',
            'cmd_restore',
            'cmd_doctor',
            'cmd_stats',
            'cmd_trash_list',
            'cmd_trash_purge',
            'cmd_templates_list',
            'cmd_templates_new',
            'cmd_history',
            'cmd_db_rebuild',
            'cmd_db_resync',
            'cmd_sync',
            'cmd_scopes',
            'cmd_tokens',
            'cmd_install',
            'cmd_update',
            'cmd_gui',
        )
        for name in handlers:
            self.assertIn(name, cli.__all__)
            self.assertIs(getattr(cli, name), getattr(cli_handlers, name))


if __name__ == "__main__":
    unittest.main()
