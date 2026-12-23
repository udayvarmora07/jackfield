"""Shared frontend contracts: the domain seam, preferences bootstrap, the
Markdown renderer and the browser harness helpers.

Stdlib unittest only, no browser: Node runs the checked-in ``sneck/webui``
sources. Interface behaviour is pinned in
``test_v2_interface_contracts`` and ``test_v2_tool_behaviors``.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEBUI = ROOT / "sneck" / "webui"
INDEX_HTML = WEBUI / "index.html"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class FrontendSourceContractTests(unittest.TestCase):

    def test_chrome_launch_retries_before_giving_up(self):
        """Chrome sometimes fails to start on a shared runner; one failure is not a result."""
        from unittest import mock
        import browser_harness as harness

        attempts = []
        real_popen = subprocess.Popen

        def exits_at_once(cmd, *args, **kwargs):
            attempts.append(cmd)
            return real_popen([sys.executable, "-c", "raise SystemExit(3)"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        with tempfile.TemporaryDirectory() as profile, \
             mock.patch.object(harness, "chrome_executable", return_value="/nonexistent/chrome"), \
             mock.patch.object(harness.subprocess, "Popen", exits_at_once), \
             mock.patch.object(harness.time, "sleep"), \
             self.assertRaises(RuntimeError):
            harness._launch_chrome(Path(profile), io.StringIO(), attempts=3)
        self.assertEqual(len(attempts), 3)

    def test_harness_cleanup_cannot_fail_a_run(self):
        """A child that ignores SIGTERM is killed; cleanup never raises over the result."""
        import browser_harness as harness

        script = (
            "import signal, sys, time; "
            "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            "print('ready', flush=True); "
            "time.sleep(120)"
        )
        child = subprocess.Popen(
            [sys.executable, "-c", script], stdout=subprocess.PIPE, text=True
        )
        try:
            self.assertEqual(child.stdout.readline().strip(), "ready")
            harness._stop_process(child, "stubborn-child", timeout=1.0)
            self.assertIsNotNone(child.poll(), "child survived cleanup")
            # An already-dead child is a no-op, not an error.
            harness._stop_process(child, "already-dead", timeout=1.0)
        finally:
            if child.poll() is None:  # pragma: no cover - only on failure
                child.kill()
                child.wait(timeout=5)
            child.stdout.close()

    def test_browser_workspace_retries_a_profile_cleanup_race(self):
        import errno
        from unittest import mock
        import browser_harness as harness

        original_cleanup = harness.tempfile.TemporaryDirectory.cleanup
        errors = [OSError(errno.ENOTEMPTY, "profile write raced with cleanup")]

        def cleanup(directory):
            if errors:
                raise errors.pop()
            return original_cleanup(directory)

        with mock.patch.object(harness.tempfile.TemporaryDirectory, "cleanup", cleanup):
            with harness._browser_workspace() as directory:
                self.assertTrue(Path(directory).is_dir())
        self.assertFalse(Path(directory).exists())
        self.assertEqual(errors, [])

    def test_compatibility_lists_and_maps_read_as_text(self):
        script = r'''
const fs = require('fs'), vm = require('vm');
const sandbox = {window:{}, document:{}};
vm.runInNewContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const format = sandbox.window.SkillManagerDomain.formatCompat;
console.log(JSON.stringify([format(['codex', 'cursor']), format({python: '3.11', node: '22'}), format('any'), format(null)]));
'''
        result = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True,
                                cwd=str(ROOT))
        self.assertEqual(json.loads(result.stdout), ["codex, cursor", "python 3.11, node 22", "any", ""])

    def test_preference_bootstrap_resolves_saved_values_before_stylesheet(self):
        html = _read(INDEX_HTML)
        # Running after the stylesheet would flash the wrong theme.
        self.assertLess(html.index('<script src="preferences.js"></script>'),
                        html.index('<link rel="stylesheet" href="styles.css">'))
        script = r'''
const fs = require('fs'), vm = require('vm');
function run(savedTheme, savedSize, dark, fail) {
  const root = {dataset:{}};
  const saved = {'sneck-theme': savedTheme, 'sneck-text-size': savedSize};
  const sandbox = {document:{documentElement:root}, window:{
    localStorage:{getItem(key){if (fail) throw new Error('storage'); return saved[key] ?? null;}},
    matchMedia(query){if (fail) throw new Error('media'); return {matches: dark && query === '(prefers-color-scheme: dark)'};}}};
  vm.runInNewContext(fs.readFileSync('sneck/webui/preferences.js', 'utf8'), sandbox);
  return root.dataset;
}
console.log(JSON.stringify([run('dark','large',false,false), run('system','bad',true,false), run('invalid','invalid',true,true)]));
'''
        result = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True,
                                cwd=str(ROOT))
        values = json.loads(result.stdout)
        self.assertEqual(values[0], {"themePreference": "dark", "theme": "dark", "textSize": "large"})
        self.assertEqual(values[1], {"themePreference": "system", "theme": "dark", "textSize": "standard"})
        self.assertEqual(values[2], {"themePreference": "system", "theme": "light", "textSize": "standard"})


class MarkdownRendererEscapingTests(unittest.TestCase):
    """``renderMarkdown`` takes attacker-authored ``SKILL.md`` bodies."""

    #: Payloads that must never survive as live HTML. The link payloads use a
    #: scheme *with* ``//`` on purpose: the renderer's pattern requires it, so a
    #: bare ``javascript:alert(1)`` would never match and would prove nothing.
    PAYLOADS = [
        "<script>alert(1)</script>",
        '<img src=x onerror="alert(1)">',
        "<svg/onload=alert(1)>",
        "<iframe src=javascript:alert(1)></iframe>",
        "[click](javascript://alert(1))",
        "[x](JavaScript://alert(1))",
        "[x](data://text/html,<script>alert(1)</script>)",
        "[x](vbscript://msgbox(1))",
        "[x](file:///etc/passwd)",
        '<a href="#" onclick="alert(1)">x</a>',
        "<div onmouseover=alert(1)>hover</div>",
        "` <script>alert(1)</script> `",
        "**<img src=x onerror=alert(1)>**",
        "| a | b |\n|---|---|\n| <script>alert(1)</script> | x |",
        "> <script>alert(1)</script>",
        "- <script>alert(1)</script>",
        "\x00<script>alert(1)</script>",
        "[ok](https://example.com) and [no](javascript://x)",
    ]

    #: Every tag the renderer is allowed to emit. `div` is used for the table
    #: wrapper; the rest is block/inline Markdown.
    ALLOWED_TAGS = {
        "p", "br", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol",
        "li", "blockquote", "pre", "code", "a", "table", "thead",
        "tbody", "tr", "th", "td", "strong", "em", "hr", "div",
    }

    def test_rendered_markdown_never_contains_a_live_html_sink(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const sandbox = { window: {} };
vm.runInNewContext(fs.readFileSync('sneck/webui/static/vendor/markdown-it.umd.min.js', 'utf8'), sandbox);
vm.runInNewContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const render = sandbox.window.SkillManagerDomain.renderMarkdown;
const payloads = JSON.parse(process.argv[1]);
console.log(JSON.stringify(payloads.map(payload => render(payload))));
"""
        result = subprocess.run(
            ["node", "-e", script, json.dumps(self.PAYLOADS)],
            capture_output=True, encoding="utf-8", check=True, cwd=str(ROOT),
        )
        rendered = json.loads(result.stdout)
        self.assertEqual(len(rendered), len(self.PAYLOADS))

        for payload, html in zip(self.PAYLOADS, rendered):
            with self.subTest(payload=payload):
                # The invariant that matters: every '<' the renderer emits opens
                # one of its own known-safe tags. Escaped attacker text contains
                # no '<' at all, so it cannot appear here.
                tags = re.findall(r"<\s*/?\s*([a-zA-Z][a-zA-Z0-9]*)", html)
                self.assertTrue(
                    set(tags) <= self.ALLOWED_TAGS,
                    f"unexpected tags {set(tags) - self.ALLOWED_TAGS} in {html!r}",
                )
                # No emitted tag may carry an event-handler attribute...
                for match in re.finditer(r"<([a-zA-Z][^>]*)>", html):
                    attributes = match.group(1)
                    self.assertNotRegex(
                        attributes, r"\son[a-z]+\s*=",
                        f"event handler survived in {attributes!r}",
                    )
                    self.assertNotIn(
                        "javascript:", attributes.lower(),
                        f"javascript: URL survived in {attributes!r}",
                    )
                # ...and no dangerous element name appears at all.
                lowered = html.lower()
                for element in ("<script", "<img", "<svg", "<iframe", "<object"):
                    self.assertNotIn(element, lowered)
                # Any attribute value the renderer emits is a fixed literal.
                for href in re.findall(r'href="([^"]*)"', html):
                    self.assertTrue(
                        href.startswith("https://") or href.startswith("http://"),
                        f"non-http link target survived: {href!r}",
                    )

    def test_escaped_payloads_stay_visible_as_text(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const sandbox = { window: {} };
vm.runInNewContext(fs.readFileSync('sneck/webui/static/vendor/markdown-it.umd.min.js', 'utf8'), sandbox);
vm.runInNewContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
console.log(JSON.stringify(sandbox.window.SkillManagerDomain.renderMarkdown(
  '<script>alert(1)</script>')));
"""
        result = subprocess.run(
            ["node", "-e", script], capture_output=True, encoding="utf-8", check=True,
            cwd=str(ROOT),
        )
        html = json.loads(result.stdout)
        # Escaped, not stripped: the reader still sees the text, inert.
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script", html.lower())

    def test_the_frontend_has_no_raw_html_or_eval_sink(self):
        # The closed set of v-html bindings is pinned in test_v2_interface_contracts.
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML",
                     "document.write", "eval(", "new Function("):
            with self.subTest(sink=sink):
                for path in sorted(WEBUI.glob("*.js")) + [INDEX_HTML]:
                    self.assertNotIn(sink, _read(path), f"{sink} in {path.name}")


if __name__ == "__main__":
    unittest.main()
