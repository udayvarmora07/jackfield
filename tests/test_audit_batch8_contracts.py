"""Workflow pins, release governance, developer launcher boundaries and secret hygiene."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import os
import re
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import browser_harness
import desktop_launcher
from sneck.launcher_security import trusted_executable


ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"

EXPECTED_FIRST_PARTY_SHAS = {
    "actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
    "actions/setup-python": "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
    "actions/setup-node": "8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce",
    "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",
    "actions/download-artifact": "9000827ccba6bdab643e8b6fd33ac0654aef8333",
    "actions/attest-build-provenance": "4d101475d8b20a2381f78447822ac1eab6504dd8",
    "actions/attest-sbom": "c604332985a26aa8cf1bdc465b92731239ec6b9e",
    # One SHA for every sub-action (init, analyze, upload-sarif).
    "github/codeql-action": "536ab0cf61cdc964bbc218ac93b5274e7c297b2c",
}

# The dash is optional: ``uses:`` may sit on the line after ``- name:``. A
# sub-action path (``github/codeql-action/init``) is keyed by its repository.
_FIRST_PARTY_PIN_RE = re.compile(
    r"^\s*(?:-\s+)?uses:\s+((?:actions|github)/[A-Za-z0-9_.-]+)(?:/[^\s@#]+)?@([^\s#]+)"
)


def _first_party_pins(text: str) -> list[tuple[str, str]]:
    """Every ``actions/*`` pin in *text*, in either YAML step form."""
    return [(m.group(1), m.group(2)) for m in
            (_FIRST_PARTY_PIN_RE.match(line) for line in text.splitlines()) if m]


def _unreviewed_first_party_pins(workflow: Path) -> list[tuple[str, str]]:
    """Pins in *workflow* whose ref is not that action's reviewed full SHA."""
    return [
        (action, ref)
        for action, ref in _first_party_pins(workflow.read_text(encoding="utf-8"))
        if ref != EXPECTED_FIRST_PARTY_SHAS.get(action)
    ]


class WorkflowHardeningTests(unittest.TestCase):
    def test_every_first_party_action_is_pinned_to_its_reviewed_sha(self):
        workflows = sorted(WORKFLOWS.glob("*.yml"))
        self.assertGreaterEqual({w.name for w in workflows}, {"ci.yml", "release.yml"})
        for workflow in workflows:
            with self.subTest(workflow=workflow.name):
                self.assertTrue(_first_party_pins(workflow.read_text(encoding="utf-8")))
                self.assertEqual(_unreviewed_first_party_pins(workflow), [])

    def test_the_pin_check_rejects_an_unreviewed_ref_on_a_named_step(self):
        action = "actions/attest-build-provenance"
        step = "      - name: Attest\n        uses: " + action + "@{}\n"
        with tempfile.TemporaryDirectory() as tmp:
            workflow = Path(tmp) / "release.yml"
            workflow.write_text(step.format(EXPECTED_FIRST_PARTY_SHAS[action]), encoding="utf-8")
            self.assertEqual(_unreviewed_first_party_pins(workflow), [])
            for ref in ("v2", "0" * 39 + "1"):
                with self.subTest(ref=ref):
                    workflow.write_text(step.format(ref), encoding="utf-8")
                    self.assertEqual(_unreviewed_first_party_pins(workflow), [(action, ref)])

    def test_release_writer_has_a_protected_environment(self):
        text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
        writer = text.split("\n  github-release:", 1)[1].split(
            "\n  postpublish-verify:", 1
        )[0]
        self.assertIn("environment: release", writer)

    def test_codeowners_and_dependabot_cover_workflows(self):
        codeowners = ROOT / ".github" / "CODEOWNERS"
        dependabot = ROOT / ".github" / "dependabot.yml"
        self.assertTrue(codeowners.is_file())
        codeowners_text = codeowners.read_text(encoding="utf-8")
        self.assertIn("/.github/workflows/ @udayvarmora07", codeowners_text)
        self.assertIn("* @udayvarmora07", codeowners_text)
        self.assertTrue(dependabot.is_file())
        dependabot_text = dependabot.read_text(encoding="utf-8")
        self.assertIn("package-ecosystem: github-actions", dependabot_text)
        self.assertIn("directory: /", dependabot_text)
        self.assertIn("schedule:", dependabot_text)


class LauncherHardeningTests(unittest.TestCase):
    def test_harness_chrome_keeps_its_sandbox_and_binds_cdp_to_loopback(self):
        with mock.patch.object(browser_harness, "chrome_executable", return_value="chrome"), \
             mock.patch.object(browser_harness.subprocess, "Popen", side_effect=OSError("stop")) as popen:
            with self.assertRaises(OSError):
                browser_harness._launch_chrome(Path("profile"), io.StringIO())
        argv = popen.call_args.args[0]
        self.assertNotIn("--no-sandbox", argv)
        self.assertIn("--remote-debugging-address=127.0.0.1", argv)
        self.assertIn("--remote-debugging-port=0", argv)

    @unittest.skipUnless(os.name == "posix", "PATH permission checks are POSIX-specific")
    def test_launchers_refuse_a_world_writable_browser_or_node(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("node", "chromium", "google-chrome", "chromium-browser"):
                planted = Path(directory) / name
                planted.write_text("#!/bin/sh\n", encoding="utf-8")
                planted.chmod(0o777)
            with mock.patch.dict(os.environ, {"PATH": directory}):
                for lookup in (browser_harness.node_executable, browser_harness.chrome_executable):
                    with self.subTest(lookup=lookup.__name__):
                        with self.assertRaises(RuntimeError):
                            lookup()
            self.assertIsNone(
                desktop_launcher.find_chromium(which=lambda name: str(Path(directory) / name))
            )

    @unittest.skipUnless(os.name == "posix", "ownership checks are POSIX-specific")
    def test_rejects_a_world_writable_path_match(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fake-browser"
            path.write_text("#!/bin/sh\n", encoding="utf-8")
            path.chmod(stat.S_IRWXU | stat.S_IWGRP | stat.S_IWOTH)
            self.assertIsNone(
                trusted_executable("fake-browser", which=lambda _name: str(path))
            )

    def test_accepts_a_private_executable_path_match(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fake-browser"
            path.write_text("#!/bin/sh\n", encoding="utf-8")
            path.chmod(stat.S_IRWXU)
            self.assertEqual(
                trusted_executable("fake-browser", which=lambda _name: str(path)),
                str(path.resolve()),
            )

    @unittest.skipUnless(os.name == "posix", "PATH permission checks are POSIX-specific")
    def test_skips_a_match_in_a_world_writable_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            unsafe_dir = root / "unsafe"
            safe_dir = root / "safe"
            unsafe_dir.mkdir()
            safe_dir.mkdir()
            unsafe_dir.chmod(0o700)
            safe_dir.chmod(0o700)
            unsafe = unsafe_dir / "node"
            safe = safe_dir / "node"
            for path in (unsafe, safe):
                path.write_text("#!/bin/sh\n", encoding="utf-8")
                path.chmod(0o700)
            unsafe_dir.chmod(0o777)
            old_path = os.environ.get("PATH")
            os.environ["PATH"] = os.pathsep.join((str(unsafe_dir), str(safe_dir)))
            try:
                self.assertEqual(trusted_executable("node"), str(safe.resolve()))
            finally:
                if old_path is None:
                    os.environ.pop("PATH", None)
                else:
                    os.environ["PATH"] = old_path


class GitignoreHygieneTests(unittest.TestCase):
    def test_gitignore_covers_local_configuration_databases_and_keys(self):
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for pattern in (".env", ".env.*", "*.db", "*.sqlite*", "*.pem", "*.key", ".netrc"):
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, lines)


if __name__ == "__main__":
    unittest.main()
