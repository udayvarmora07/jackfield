"""Saved browser preferences move to the Sneck keys once, without loss."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

PREFERENCES = Path(__file__).resolve().parent.parent / "sneck/webui/preferences.js"
NODE = shutil.which("node")

SCRIPT = r"""
const fs = require('fs'), vm = require('vm');
const [file, start, mode] = [process.argv[1], JSON.parse(process.argv[2]), process.argv[3]];
const data = new Map(Object.entries(start));
const storage = {
  getItem: (k) => { if (mode === 'blocked') throw new Error('blocked'); return data.has(k) ? data.get(k) : null; },
  setItem: (k, v) => { if (mode !== 'ok') throw new Error('full'); data.set(k, v); },
  removeItem: (k) => { data.delete(k); },
};
const ctx = {window: {localStorage: storage, matchMedia: () => ({matches: false})},
             document: {documentElement: {dataset: {}}}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(file, 'utf8'), ctx);
process.stdout.write(JSON.stringify({
  stored: Object.fromEntries(data),
  theme: ctx.window.SneckPrefs.get('theme'),
  shown: ctx.document.documentElement.dataset.themePreference,
}));
"""


def run(start: dict[str, str], mode: str = "ok") -> dict:
    result = subprocess.run([NODE, "-e", SCRIPT, str(PREFERENCES), json.dumps(start), mode],
                            capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


@unittest.skipUnless(NODE, "Node.js not installed")
class PreferenceKeyMoveTests(unittest.TestCase):
    OLD = {
        "skillsmgr-theme": "dark",
        "skillsmgr-text-size": "large",
        "skillsmgr-locale": "en-IN",
        "jackfield-first-table": "1",
        "jackfield-last-library-backup": "2026-12-01",
        "skillsmgr-history-name": "demo",
        "skillsmgr-history-scope": "global",
        "skillsmgr-external-scan": "static",
        "skillsmgr-document-baseline-v1": "{\"a\":1}",
    }

    def test_every_saved_value_moves_and_the_first_paint_uses_it(self):
        out = run(self.OLD)
        moved = {key.replace("skillsmgr-", "sneck-").replace("jackfield-", "sneck-"): value
                 for key, value in self.OLD.items()}
        self.assertEqual(out["stored"], moved)
        self.assertEqual((out["theme"], out["shown"]), ("dark", "dark"))

    def test_a_value_already_saved_under_the_new_key_wins(self):
        out = run({"skillsmgr-theme": "dark", "sneck-theme": "light"})
        self.assertEqual(out["stored"], {"sneck-theme": "light"})
        self.assertEqual(out["theme"], "light")

    def test_full_storage_keeps_the_old_values(self):
        out = run(self.OLD, "full")
        self.assertEqual(out["stored"], self.OLD)

    def test_blocked_storage_does_not_stop_the_page(self):
        out = run(self.OLD, "blocked")
        self.assertEqual(out["stored"], self.OLD)
        self.assertEqual(out["theme"], "system")


if __name__ == "__main__":
    unittest.main()
