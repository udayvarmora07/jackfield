"""tools/check_design_match.py: the design artifacts, the exported boards and the app stylesheet agree."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import check_design_match as cdm  # noqa: E402

COPY = (
    "design/tokens.json",
    "sneck/webui",
    "branding/sneck/kit/svg",
    "branding/sneck/icons",
    "designs/current-boards.json",
    "designs/final",
    "designs/publish/design-system",
    "designs/publish/canvas/project/canvas.json",
    "designs/wireframe/src",
)


class CssHelpers(unittest.TestCase):
    def test_rules_include_media_blocks_whole(self):
        rules = cdm.css_rules("a{color:red}/* x */ @media (max-width:5px){b{top:0}c{top:1}} d,e{left:0}")
        self.assertEqual([r[0] for r in rules], ["a", "@media (max-width:5px)", "d,e"])

    def test_selector_key_unifies_theme_spelling_and_order(self):
        a = cdm.selector_key('.x .y,:root[data-theme="dark"] .z')
        b = cdm.selector_key(".sm-root.dark .z,.x   .y")
        self.assertEqual(a, b)

    def test_commas_inside_brackets_do_not_split(self):
        self.assertEqual(cdm.selector_key('[data-a="a,b"],.k'), '.k,[data-a="a,b"]')

    def test_compare_reports_each_kind(self):
        d = {"a": "1", "b": "2", "c": "3"}
        a = {"a": "1", "b": "9", "z": "3"}
        self.assertEqual(cdm.compare_css(d, a), {"design-only": ["c"], "app-only": ["z"], "differs": ["b"]})


class RealTree(unittest.TestCase):
    """Runs the check on a private copy of the files it reads, so each test can break one thing."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        for rel in COPY:
            src, dst = ROOT / rel, cls.root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                # the check reads the app's stylesheets, scripts and page, and its Lucide notice, not the fonts or Vue
                keep = shutil.ignore_patterns("fonts", "vue.global.prod.js", "markdown-it.umd.min.js") if rel == "sneck/webui" else None
                shutil.copytree(src, dst, ignore=keep)
            else:
                shutil.copy2(src, dst)
        cls.manifest = json.loads((cls.root / "designs/current-boards.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def board(self, side="light", index=0):
        return self.root / "designs/final" / side / self.manifest["current"][index][side]

    def broken(self, path: Path, edit):
        """Apply edit(text) -> text to path, run the check, restore the file, return the report."""
        original = path.read_text(encoding="utf-8")
        try:
            path.write_text(edit(original), encoding="utf-8")
            return cdm.check(self.root)
        finally:
            path.write_text(original, encoding="utf-8")

    def messages(self, report):
        return "\n".join(report.failures)

    def test_the_tree_passes_with_no_known_gaps(self):
        report = cdm.check(self.root)
        self.assertEqual(report.failures, [])
        self.assertEqual(cdm.KNOWN_GAPS, {})  # the app matches the design; a new gap has to be added here by name
        self.assertEqual(report.gaps, {})
        self.assertGreater(report.checked["boards"], 100)
        self.assertEqual(report.checked["app icons in PATHS"], 29)

    def test_tokens_must_match_the_repository(self):
        path = self.root / "designs/publish/design-system/project/tokens.json"
        report = self.broken(path, lambda t: t.replace("#205684", "#2D58D0", 1))
        self.assertIn("tokens.json differs", self.messages(report))

    def test_old_colour_in_a_current_board(self):
        report = self.broken(self.board(), lambda t: t.replace("</style>", ".x{color:#8CAEFF}</style>", 1))
        self.assertIn("old colour #8CAEFF", self.messages(report))

    def test_old_name_in_a_current_board(self):
        report = self.broken(self.board("dark", 3), lambda t: t.replace("<title>", "<title>Jackfield ", 1))
        self.assertIn("old name", self.messages(report))

    def test_an_old_agent_name_in_a_current_board(self):
        for old, new, said in (("name: 'Grok Build', formerly: 'Cursor'", "name: 'Cursor'", "the app says Grok Build"),
                               ("name: 'Gemini CLI', mark: 'Gemini'", "name: 'Gemini', mark: 'Gemini'", "the app says Gemini CLI"),
                               ("Found Gemini CLI (", "Found Gemini (", "should say Gemini CLI")):
            with self.subTest(old=old):
                path = self.board_with(old)
                self.assertIn(said, self.messages(self.broken(path, lambda t: t.replace(old, new, 1))))

    def test_a_board_with_gemini_cli_needs_the_antigravity_column(self):
        path = self.board_with("{ id: 'antigravity'")
        report = self.broken(path, lambda t: t.replace("{ id: 'antigravity'", "{ id: 'other'", 1))
        self.assertIn("lists the Gemini CLI column but not the Antigravity column", self.messages(report))

    def board_with(self, text):
        return next(self.root / "designs/final/light" / e["light"] for e in self.manifest["current"]
                    if text in (self.root / "designs/final/light" / e["light"]).read_text(encoding="utf-8"))

    def test_changed_agent_icon_in_a_board(self):
        def edit(t):
            self.assertIn("--agp:url(", t)
            i = t.index('--agp:url("data:image/svg+xml;base64,') + len('--agp:url("data:image/svg+xml;base64,')
            return t[:i] + "AAAA" + t[i:]
        path = next(self.root / "designs/final/light" / e["light"] for e in self.manifest["current"]
                    if "--agp:url(" in (self.root / "designs/final/light" / e["light"]).read_text(encoding="utf-8"))
        self.assertIn("not one of the files in branding/sneck/icons/agents", self.messages(self.broken(path, edit)))

    def test_a_drawn_inline_icon_in_a_board(self):
        edit = lambda t: t.replace("<body>", '<body><svg viewBox="0 0 24 24"><path d="M3 3l18 18"/></svg>', 1)
        path = next(self.root / "designs/final/light" / e["light"] for e in self.manifest["current"]
                    if "<body>" in (self.root / "designs/final/light" / e["light"]).read_text(encoding="utf-8"))
        self.assertIn("inline icon that is not an exact Lucide shape", self.messages(self.broken(path, edit)))

    def test_a_drawn_mask_in_the_design_system(self):
        path = self.root / "designs/publish/design-system/project/components/bundle.css"
        edit = lambda t: t + "\n.x{-webkit-mask:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'%3E%3Cpath d='M0 0l5 5'/%3E%3C/svg%3E\")}\n"
        self.assertIn("a drawn mask that is not an exact Lucide shape", self.messages(self.broken(path, edit)))

    def test_a_script_path_that_is_not_lucide(self):
        path = next(self.root / "designs/final/light" / e["light"] for e in self.manifest["current"]
                    if "const OK = '" in (self.root / "designs/final/light" / e["light"]).read_text(encoding="utf-8"))
        edit = lambda t: re.sub(r"const OK = '[^']*'", "const OK = 'M1 1l9 9'", t, count=1)
        self.assertIn("not an exact Lucide path", self.messages(self.broken(path, edit)))

    def test_other_font_in_a_board(self):
        report = self.broken(self.board(), lambda t: t.replace("</style>", "h1{font-family:Inter,sans-serif}</style>", 1))
        self.assertIn("'Inter' is not IBM Plex", self.messages(report))

    def test_other_font_link_in_a_board(self):
        report = self.broken(self.board(), lambda t: t.replace("family=IBM+Plex+Sans", "family=Inter", 1))
        self.assertIn("font link", self.messages(report))

    def test_changed_word_in_a_board(self):
        def edit(t):
            i = t.index('class="sk-logo"')
            j = t.index(' d="', i) + 4
            return t[:j] + "M0 0" + t[j:]
        path = next(self.root / "designs/final/light" / e["light"] for e in self.manifest["current"]
                    if 'class="sk-logo"' in (self.root / "designs/final/light" / e["light"]).read_text(encoding="utf-8"))
        report = self.broken(path, edit)
        self.assertIn("the Sneck word differs", self.messages(report))

    def test_changed_face_in_a_board(self):
        board = next(e for e in self.manifest["current"] if e["id"] == "A16")
        path = self.root / "designs/final/light" / board["light"]

        def edit(t):
            i = t.index('class="sk-face"')
            j = t.index(' d="', i) + 4
            return t[:j] + "M0 0" + t[j:]
        self.assertIn("a face that is neither", self.messages(self.broken(path, edit)))

    def test_a_new_css_difference_fails(self):
        path = self.root / "designs/publish/design-system/project/components/bundle.css"
        report = self.broken(path, lambda t: t + "\n.sm-new-thing{color:red}\n")
        self.assertIn("differ (design-only): .sm-new-thing", self.messages(report))

    def test_a_changed_shared_rule_fails(self):
        path = self.root / "designs/publish/design-system/project/components/bundle.css"
        report = self.broken(path, lambda t: t.replace(".sm-btn{", ".sm-btn{outline:1px solid red;", 1))
        self.assertIn("differ (differs): .sm-btn", self.messages(report))

    def test_a_gap_that_no_longer_exists_must_leave_the_list(self):
        with mock.patch.dict(cdm.KNOWN_GAPS, {"old-thing": ("both", r"\.no-such-rule", "gone")}):
            report = cdm.check(self.root)
        self.assertIn("known gap 'old-thing' no longer exists", self.messages(report))

    def test_a_drawn_icon_in_the_app_fails(self):
        path = self.root / "sneck/webui/ui-core.js"
        report = self.broken(path, lambda t: t.replace("<path d=\"M20 6 9 17l-5-5\"/>", "<path d=\"m5 12.5 4.5 4.5L19 7.5\"/>", 1))
        self.assertIn("a PATHS icon that is not an exact Lucide shape", self.messages(report))

    def test_a_drawn_inline_icon_in_the_app_fails(self):
        path = self.root / "sneck/webui/ui-table.js"
        report = self.broken(path, lambda t: t.replace("<path d=\"M5 12h14\"/><path d=\"m12 5 7 7-7 7\"/>", "<path d=\"M5 12h14M13 6l6 6-6 6\"/>", 1))
        self.assertIn("ui-table.js: an inline icon that is not an exact Lucide shape", self.messages(report))

    def test_a_drawn_starter_layout_icon_fails(self):
        path = self.root / "sneck/webui/screen-new.js"
        drawn = '{ title: "Blank", hint: "Just a title", icon: "<path d=\\"M6 3h8\\"/>'
        report = self.broken(path, lambda t: t.replace('{ title: "Blank", hint: "Just a title", icon: "', drawn, 1))
        self.assertIn("a starter-layout icon that is not an exact Lucide shape", self.messages(report))

    def test_the_apps_lucide_notice_must_be_the_kits(self):
        path = self.root / "sneck/webui/static/vendor/lucide-LICENSE.txt"
        report = self.broken(path, lambda t: t + "\nextra")
        self.assertIn("lucide-LICENSE.txt is missing or is not the licence", self.messages(report))

    def test_a_board_missing_from_the_manifest(self):
        extra = self.root / "designs/final/light/ZZ-Extra.dc.html"
        extra.write_text("<x-dc></x-dc>", encoding="utf-8")
        try:
            report = cdm.check(self.root)
        finally:
            extra.unlink()
        self.assertIn("ZZ-Extra.dc.html is in no group", self.messages(report))

    def test_old_name_in_the_wireframe_sources(self):
        path = self.root / "designs/wireframe/src/views.js"
        report = self.broken(path, lambda t: t + "\n// Jackfield\n")
        self.assertIn("views.js: old name", self.messages(report))

    def test_strict_fails_on_known_gaps_and_plain_run_does_not(self):
        path = self.root / "designs/publish/design-system/project/components/bundle.css"
        original = path.read_text(encoding="utf-8")
        gap = {"new-thing": ("design-only", r"^\.sm-new-thing$", "the app has not caught up")}
        out = io.StringIO()
        try:
            path.write_text(original + "\n.sm-new-thing{color:red}\n", encoding="utf-8")
            with mock.patch.dict(cdm.KNOWN_GAPS, gap), contextlib.redirect_stdout(out):
                self.assertEqual(cdm.main(["--root", str(self.root)]), 0)
                self.assertEqual(cdm.main(["--root", str(self.root), "--strict"]), 1)
        finally:
            path.write_text(original, encoding="utf-8")
        self.assertIn("KNOWN GAPS", out.getvalue())

if __name__ == "__main__":
    unittest.main()
