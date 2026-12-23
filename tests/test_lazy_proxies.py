"""Lazy CLI handler proxies behave like ordinary functions for copy and pickle."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import copy
import pickle
import subprocess
import sys
import unittest
import unittest.mock

from sneck import cli, lazy


class LazyProxyTests(unittest.TestCase):
    def test_parsed_namespace_pickles_and_deep_copies(self):
        args = cli.build_parser().parse_args(["list"])
        self.assertEqual(args.func.__name__, "cmd_list")
        restored = pickle.loads(pickle.dumps(args))
        self.assertEqual(restored.func, args.func)
        self.assertEqual(copy.deepcopy(args).func, args.func)

    def test_proxy_resolves_the_real_handler_when_called(self):
        proxy = lazy.lazy_callable(".names", "validate_skill_name")
        from sneck.names import validate_skill_name

        self.assertIs(proxy.resolve(), validate_skill_name)
        self.assertEqual(proxy("ok-name"), validate_skill_name("ok-name"))

    def test_lazy_callables_do_not_invent_dunder_attributes(self):
        group = lazy.LazyCallables(".names")
        self.assertEqual(getattr(group, "__missing_dunder__", "DEFAULT"), "DEFAULT")
        self.assertIsInstance(copy.deepcopy(group), lazy.LazyCallables)
        self.assertIsInstance(pickle.loads(pickle.dumps(group)), lazy.LazyCallables)
        self.assertIs(group.validate_skill_name, group.validate_skill_name)

    def test_building_the_parser_still_imports_no_handler_module(self):
        code = ("import sys; from sneck import cli; cli.build_parser().parse_args(['list']); "
                "print('sneck.cli_handlers' in sys.modules, 'sneck.store' in sys.modules)")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertEqual(done.stdout.split(), ["False", "False"])


class LazyAiOpenerTests(unittest.TestCase):
    def test_starting_the_web_server_module_builds_no_tls_opener(self):
        code = ("import sneck.webapp; from sneck import ai_transport; "
                "print(ai_transport._OPENER._opener is None)")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertEqual(done.stdout.strip(), "True")

    def test_the_opener_is_built_once_and_refuses_redirects(self):
        from sneck import ai_transport

        opener = ai_transport._LazyOpener()
        built = []
        real = ai_transport.urllib.request.build_opener

        def spy(*handlers):
            built.append(handlers)
            return real(*handlers)

        with unittest.mock.patch.object(ai_transport.urllib.request, "build_opener", spy), \
                unittest.mock.patch("urllib.request.OpenerDirector.open", return_value="ok"):
            self.assertEqual(opener.open("request", timeout=1), "ok")
            self.assertEqual(opener.open("request", timeout=1), "ok")
        self.assertEqual(built, [(ai_transport._NoRedirect,)])


if __name__ == "__main__":
    unittest.main()
