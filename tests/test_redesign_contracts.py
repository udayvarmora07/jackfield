"""Observed link-escape state, and the offline design contract."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEBUI = ROOT / "sneck" / "webui"
DOMAIN_JS = WEBUI / "domain.js"
TOKENS_CSS = WEBUI / "tokens.css"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _domain_script(body: str) -> dict:
    """Run ``body`` against the real domain.js in a Node VM and parse stdout."""
    script = f"""
const fs = require('fs'), vm = require('vm');
const sandbox = {{ window: {{}}, document: {{}} }};
vm.runInNewContext(fs.readFileSync({str(DOMAIN_JS)!r}, 'utf8'), sandbox);
const D = sandbox.window.SkillManagerDomain;
{body}
"""
    result = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8")
    if result.returncode != 0:
        raise AssertionError(f"node harness failed:\n{result.stderr}")
    return json.loads(result.stdout)


class ObservedStateVocabularyTests(unittest.TestCase):
    def test_a_link_escape_is_told_apart_from_a_malformed_document(self):
        # A refused link needs a different remedy from broken frontmatter, and
        # existing counts keyed on malformedDocument must still include it.
        link = {"name": "linked-skill", "malformed": True,
                "decode_error": "path escapes managed root: /home/u/.agents/skills/linked-skill"}
        broken = {"name": "broken", "malformed": True, "decode_error": "undecodable byte at 0x41"}
        out = _domain_script(f"""
console.log(JSON.stringify({json.dumps([link, broken])}.map(record => {{
  const o = D.observeRecord(record);
  return {{ malformed: o.malformedDocument, link: o.linkEscape }};
}})));
""")
        self.assertEqual(out, [{"malformed": True, "link": True}, {"malformed": True, "link": False}])


class DesignContractTests(unittest.TestCase):
    def test_a_vendored_face_covers_basic_latin_for_each_family(self):
        # With only a latin-ext face the browser never fetches it and every
        # visitor silently gets the fallback font.
        faces = re.findall(r"@font-face\s*\{([^}]*)\}", _read(TOKENS_CSS))
        for family in ("IBM Plex Sans", "IBM Plex Mono"):
            with self.subTest(family=family):
                self.assertTrue(any(family in face and "U+0000-00FF" in face for face in faces))

    def test_no_easing_curve_overshoots(self):
        # y1 and y2 in cubic-bezier(x1, y1, x2, y2); above 1.0 the motion bounces.
        css = "".join(_read(path) for path in sorted(WEBUI.glob("*.css")))
        curves = re.findall(r"cubic-bezier\(([^)]*)\)", css)
        self.assertTrue(curves, "no cubic-bezier found: the check is vacuous")
        for curve in curves:
            parts = [float(part) for part in curve.split(",")]
            self.assertLessEqual(max(parts[1], parts[3]), 1.0, f"cubic-bezier({curve}) overshoots")

    def test_the_design_token_gate_passes(self):
        script = ROOT / "check_design_tokens.py"
        result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()