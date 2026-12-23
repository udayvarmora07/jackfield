"""The compiled web page is served only while it matches its sources."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import http.client
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import compiled_ui, webapp
from sneck.store import Store
from smoke_fixtures import start_server_thread

WEBUI = Path(__file__).resolve().parents[1] / "sneck" / "webui"
REBUILD = "run: npm ci --ignore-scripts --prefix tools/webui_build && node tools/webui_build/build.mjs"


class ShippedPageTests(unittest.TestCase):
    def test_the_compiled_page_matches_the_sources(self):
        manifest = json.loads((WEBUI / "compiled" / "manifest.json").read_text(encoding="utf-8"))
        for folder, names in ((WEBUI, manifest["inputs"]), (WEBUI / "compiled", manifest["outputs"])):
            for name, digest in names.items():
                self.assertEqual(compiled_ui._digest(folder / name), digest, f"{name} changed; {REBUILD}")
        self.assertIsNotNone(compiled_ui.CompiledPage(WEBUI).index())

    def test_it_covers_every_script_and_leaves_no_template_to_compile(self):
        manifest = json.loads((WEBUI / "compiled" / "manifest.json").read_text(encoding="utf-8"))
        self.assertLessEqual({path.name for path in WEBUI.glob("*.js")}, set(manifest["inputs"]))
        self.assertEqual({path.name for path in (WEBUI / "compiled").iterdir()} - {"manifest.json"},
                         set(manifest["outputs"]))
        for path in (WEBUI / "compiled").glob("*.js"):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"""\btemplate:\s*[`"'](?:#|\s*<)""", path.name)
            self.assertNotRegex(text, r"\bnew Function\b|\beval\(", path.name)
        page = (WEBUI / "compiled" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'<script src="([^"]+)"', page), ["preferences.js", "compiled/app.js"])
        self.assertNotIn("<template", page)


class FreshnessTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.webui = Path(temp.name) / "webui"
        shutil.copytree(WEBUI, self.webui)
        self.page = compiled_ui.CompiledPage(self.webui)
        self.assertIsNotNone(self.page.index())

    def _edit(self, name, change):
        path = self.webui / name
        path.write_bytes(change(path.read_bytes()))

    def test_an_edited_source_wins_and_undoing_the_edit_restores_the_compiled_page(self):
        original = (self.webui / "table.js").read_bytes()
        self._edit("table.js", lambda body: body + b"\n// edited\n")
        self.assertIsNone(self.page.index())
        self.assertIsNone(self.page.index(), "the verdict is remembered, not only the change")
        (self.webui / "table.js").write_bytes(original)
        self.assertIsNotNone(self.page.index())

    def test_a_damaged_partial_or_missing_build_falls_back(self):
        damage = {
            "changed output": lambda: self._edit("compiled/app.js", lambda body: body[:-10]),
            "missing output": lambda: (self.webui / "compiled/tool-center.js").unlink(),
            "bad manifest": lambda: (self.webui / "compiled/manifest.json").write_text("[]", encoding="utf-8"),
            "not JSON": lambda: (self.webui / "compiled/manifest.json").write_text("{", encoding="utf-8"),
            "empty manifest": lambda: (self.webui / "compiled/manifest.json").write_text(
                '{"version": 1, "inputs": {}, "outputs": {}}', encoding="utf-8"),
            "nested past the parser's limit": lambda: (self.webui / "compiled/manifest.json").write_text(
                "[" * 200_000, encoding="utf-8"),
            "missing folder": lambda: shutil.rmtree(self.webui / "compiled"),
        }
        for name, break_it in damage.items():
            with self.subTest(name):
                shutil.rmtree(self.webui)
                shutil.copytree(WEBUI, self.webui)
                self.assertIsNotNone(self.page.index())
                break_it()
                self.assertIsNone(self.page.index())

    def test_rewritten_line_endings_are_the_same_source(self):
        # A Windows checkout already has CRLF here.
        self._edit("table.js", lambda body: body.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertIsNotNone(self.page.index())

    def test_an_unchanged_page_is_not_read_again(self):
        with mock.patch.object(compiled_ui, "read_regular_file") as read:
            self.assertIsNotNone(self.page.index())
        read.assert_not_called()


class ServedPageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = Store(Path(temp.name) / "data")
        store.init_db()
        self.server = webapp.WebAppServer(store, "127.0.0.1", 0)
        thread = start_server_thread(self.server)

        def stop():
            self.server.shutdown()
            thread.join(timeout=5)

        self.addCleanup(stop)

    def _get(self, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=30)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.getheader("Content-Security-Policy"), response.read().decode("utf-8")
        finally:
            connection.close()

    def test_only_the_uncompiled_page_may_compile_code(self):
        status, policy, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn('src="compiled/app.js"', body)
        self.assertNotIn("unsafe-eval", policy)

        with mock.patch.object(webapp._COMPILED_PAGE, "index", return_value=None):
            _, policy, body = self._get("/")
            self.assertIn('src="static/vendor/vue.global.prod.js"', body)
            self.assertIn("script-src 'self' 'unsafe-eval';", policy)
            for path in ("/app.js", "/api/scopes", "/missing"):
                self.assertNotIn("unsafe-eval", self._get(path)[1], path)

    def test_the_compiled_page_has_one_address(self):
        self.assertEqual(self._get("/compiled/index.html")[0], 307)
        self.assertEqual(self._get("/compiled/app.js")[0], 200)



class OtherSpellingTests(unittest.TestCase):
    def test_every_path_to_the_page_gets_the_compiled_one(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp) / "data")
            store.init_db()
            server = webapp.WebAppServer(store, "127.0.0.1", 0)
            thread = start_server_thread(server)
            try:
                for path in ("/", "/./index.html", "/static/../index.html"):
                    connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
                    connection.request("GET", path)
                    self.assertIn(b"compiled/app.js", connection.getresponse().read(), path)
                    connection.close()
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
