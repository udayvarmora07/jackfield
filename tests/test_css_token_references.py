"""The loaded stylesheets must resolve every custom property."""

from pathlib import Path
import re
import unittest


WEBUI = Path(__file__).resolve().parents[1] / "skillsmgr" / "webui"
SHEETS = ("tokens.css", "system.css", "layout.css", "styles.css", "tools.css")
INLINE_STYLE = re.compile(r"""(?<![\w-]):?style\s*=\s*(["'])(.*?)\1""", re.DOTALL)
PAGE_FILES = (WEBUI / "index.html", *sorted(WEBUI.glob("*.js")))


PASS_THROUGH = re.compile(r"--([\w-]+)\s*:\s*var\(\s*--([\w-]+)\s*\)\s*[;}]")
# The 52 phase-0 aliases that Phase 7 replaced with canonical tokens (3403d33).
RETIRED_ALIASES = (
    "sunken", "hover", "line-strong", "muted", "brand", "mark", "on-ink", "paper",
    "tree-bg", "canvas", "sel", "hover-2", "line-2", "line-3", "doc", "doc-2",
    "ink-hover", "warn-text", "bad-text", "ribbon-bg", "ribbon-line", "warn-edge",
    "d-ok", "d-warn", "d-bad", "d-off", "track", "switch-off", "soft-hover",
    "chip-text", "ok", "ok-bg", "ok-line", "warn-bg", "bad-bg", "bad-line", "off",
    "off-bg", "add-bg", "add-ink", "del-bg", "del-ink", "r-xs", "r-sm", "r-md",
    "r-lg", "r-xl", "r-pill", "shadow-lift", "ui", "display", "mono",
)

PAPER_SHEETS = ("layout.css", "styles.css", "tools.css")
_WIDTH = re.compile(
    r"\(\s*(?:(max|min)-width\s*:\s*(\d+)px|width\s*(<=|>=|<|>)\s*(\d+)px)\s*\)")


def _squash(text):
    return re.sub(r"\s+", "", text)


def _width_conditions(css):
    """Return {(kind, px)}, with kind "max" or "min", for every width media query in css."""
    found = set()
    for prelude in re.findall(r"@media\s+([^{]+)\{", css):
        for bound, width, operator, ranged in _WIDTH.findall(prelude):
            if bound:
                found.add((bound, int(width)))
            else:
                value = int(ranged)
                found.add({"<": ("max", value - 1), "<=": ("max", value),
                           ">=": ("min", value), ">": ("min", value + 1)}[operator])
    return found


def _media_blocks(css):
    """Yield (width conditions, body) for each @media block, counting nested braces."""
    for opening in re.finditer(r"@media\s+([^{]+)\{", css):
        depth, index = 1, opening.end()
        while depth and index < len(css):
            depth += {"{": 1, "}": -1}.get(css[index], 0)
            index += 1
        yield _width_conditions(opening.group(0)), css[opening.end():index - 1]


class CssTokenReferenceTests(unittest.TestCase):
    def test_no_stylesheet_contains_a_migration_alias(self):
        marked = [sheet.name for sheet in sorted(WEBUI.glob("*.css"))
                  if "alias:" in sheet.read_text(encoding="utf-8")]
        self.assertEqual(marked, [], "Stylesheets must use the canonical tokens")

    def test_no_token_is_a_bare_rename_of_another(self):
        # An alias is a name that only forwards to another token, with or
        # without the phase-0 comment.  Canonical tokens hold values.
        renames = [
            f"{sheet.name}: --{name}: var(--{target})"
            for sheet in sorted(WEBUI.glob("*.css"))
            for name, target in PASS_THROUGH.findall(
                re.sub(r"/\*.*?\*/", "", sheet.read_text(encoding="utf-8"), flags=re.DOTALL))
        ]
        self.assertEqual(renames, [], "Use the canonical token instead of a renamed alias")

    def test_retired_alias_names_stay_retired(self):
        texts = {path.name: path.read_text(encoding="utf-8")
                 for path in (*sorted(WEBUI.glob("*.css")), *PAGE_FILES)}
        used = sorted(
            f"{name}: --{alias}" for name, text in texts.items() for alias in RETIRED_ALIASES
            # A custom property, not a BEM modifier such as .jf-status--off.
            if re.search(rf"(?<![\w-])--{re.escape(alias)}(?![\w-])", text)
        )
        self.assertEqual(used, [], "Phase 7 retired these aliases; use the canonical tokens")

    def test_phone_screens_use_the_same_cutover_as_skills_table_mode(self):
        script = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        media = re.search(r'window\.matchMedia\("\(max-width:\s*(\d+)px\)"\)', script)
        self.assertIsNotNone(media)
        phone = int(media[1])
        self.assertEqual(phone, 600)  # Q10, docs/redesign-build/09-open-questions-and-risks.md

        # Every phone-sized width query in the Paper and tool sheets must use the cut-over.
        # A max-width near it must equal it, and a min-width near it must be one pixel above.
        # The neighbourhood is wide enough to catch the 640px drift this guards against.
        near = range(phone - 60, phone + 61)
        for stylesheet in PAPER_SHEETS:
            css = (WEBUI / stylesheet).read_text(encoding="utf-8")
            for condition in _width_conditions(css):
                kind, width = condition
                if width not in near:
                    continue
                with self.subTest(stylesheet=stylesheet, condition=condition):
                    self.assertEqual(width, phone if kind == "max" else phone + 1)

        # The loaded script files may only use the phone cut-over or the sheet width (below 900px).
        for script_file in sorted(WEBUI.glob("*.js")):
            text = script_file.read_text(encoding="utf-8")
            for query in re.findall(r"matchMedia\(\s*[\"'`]([^\"'`]*width[^\"'`]*)[\"'`]", text):
                with self.subTest(script=script_file.name, query=query):
                    for kind, width in _width_conditions("@media " + query + " {"):
                        self.assertIn(width, {phone, phone + 1, 899, 900, 901})

        # The Sheet starts below 900px (app.js `width < 900px`), so the Paper layouts must not
        # treat exactly 900px as narrow: a 900px max-width or a 901px min-width would.
        layout = _width_conditions((WEBUI / "layout.css").read_text(encoding="utf-8"))
        self.assertIn(("max", 899), layout)
        self.assertFalse({c for c in layout if c[1] in (900, 901)}, "layout.css must use width < 900px")

        # Design System components keep their own 640px list fold (Q10). Nothing else may use it.
        system = (WEBUI / "system.css").read_text(encoding="utf-8")
        self.assertEqual({c for c in _width_conditions(system) if c[1] in near}, {("max", 640)})

        # Each phone rule below must still live in a block that uses the cut-over.
        phone_rules = {
            "layout.css": ("#app .jf-phone {", ".jf-skills-toolbar button,",
                           ".jf-grid thead, .jf-skills-hint", ".jf-trash-screen .sm-btn,",
                           ".jf-advanced { padding-inline:"),
            "styles.css": ("html { scroll-padding-bottom: calc(68px",),
            "tools.css": (".v2-tools.page .v2-tool-nav-home,",),
        }
        for stylesheet, selectors in phone_rules.items():
            css = (WEBUI / stylesheet).read_text(encoding="utf-8")
            blocks = list(_media_blocks(css))
            for selector in selectors:
                with self.subTest(stylesheet=stylesheet, selector=selector):
                    wanted = _squash(selector)
                    found = [conditions for conditions, body in blocks if wanted in _squash(body)]
                    self.assertTrue(found, "no media block contains this rule")
                    for conditions in found:
                        self.assertEqual(conditions, {("max", phone)})

    def test_all_loaded_stylesheets_resolve_their_token_names(self):
        html = (WEBUI / "index.html").read_text(encoding="utf-8")
        self.assertEqual(tuple(re.findall(r'<link rel="stylesheet" href="([^"]+)"', html)), SHEETS)
        source = "\n".join((WEBUI / name).read_text(encoding="utf-8") for name in SHEETS)
        source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
        declares = set(re.findall(r"(--[a-z][a-z0-9-]*)\s*:", source))
        templates = "\n".join(path.read_text(encoding="utf-8") for path in PAGE_FILES)
        uses = set(re.findall(r"var\(\s*(--[a-z][a-z0-9-]*)", source + templates))
        self.assertTrue(uses)
        self.assertEqual(uses - declares, set())

    def test_hex_colours_live_in_the_generated_stylesheet(self):
        hex_colour = r"#[0-9a-fA-F]{3,8}(?=[, );}]|$)"
        for name in SHEETS[1:]:
            text = (WEBUI / name).read_text(encoding="utf-8")
            text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            with self.subTest(stylesheet=name):
                self.assertNotRegex(text, hex_colour)
        for path in PAGE_FILES:
            with self.subTest(template=path.name):
                for _, style in INLINE_STYLE.findall(path.read_text(encoding="utf-8")):
                    self.assertNotRegex(style, hex_colour)
