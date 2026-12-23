"""The loaded stylesheets must resolve every custom property."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
from pathlib import Path
import re
import unittest


WEBUI = Path(__file__).resolve().parents[1] / "sneck" / "webui"
SHEETS = tuple(re.findall(r'<link rel="stylesheet" href="([^"]+)"',
                          (WEBUI / "index.html").read_text(encoding="utf-8")))
GENERATED = "tokens.css"
INLINE_STYLE = re.compile(r"""(?<![\w-]):?style\s*=\s*(["'])(.*?)\1""", re.DOTALL)
PAGE_FILES = (WEBUI / "index.html", *sorted(WEBUI.glob("*.js")))


PAPER_SHEETS = ("layout.css", "styles.css", "tools.css")
_WIDTH = re.compile(
    r"\(\s*(?:(max|min)-width\s*:\s*(\d+)px|width\s*(<=|>=|<|>)\s*(\d+)px)\s*\)")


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


class CssTokenReferenceTests(unittest.TestCase):

    def test_phone_screens_use_the_same_cutover_as_skills_table_mode(self):
        script = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        media = re.search(r'window\.matchMedia\("\(max-width:\s*(\d+)px\)"\)', script)
        self.assertIsNotNone(media)
        phone = int(media[1])

        # Every phone-sized width query in the Paper and tool sheets must use the cut-over.
        # A max-width near it must equal it, and a min-width near it must be one pixel above.
        # The neighbourhood is wide enough to catch a 640px drift.
        near = range(phone - 60, phone + 61)
        for stylesheet in PAPER_SHEETS:
            css = (WEBUI / stylesheet).read_text(encoding="utf-8")
            with self.subTest(stylesheet=stylesheet):
                self.assertIn(("max", phone), _width_conditions(css))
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

        # The Sheet starts below 900px (table.js `width < 900px`), so the Paper layouts must not
        # treat exactly 900px as narrow: a 900px max-width or a 901px min-width would.
        layout = _width_conditions((WEBUI / "layout.css").read_text(encoding="utf-8"))
        self.assertIn(("max", 899), layout)
        self.assertFalse({c for c in layout if c[1] in (900, 901)}, "layout.css must use width < 900px")

    def test_all_loaded_stylesheets_resolve_their_token_names(self):
        self.assertIn(GENERATED, SHEETS)
        source = "\n".join((WEBUI / name).read_text(encoding="utf-8") for name in SHEETS)
        source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
        declares = set(re.findall(r"(--[a-z][a-z0-9-]*)\s*:", source))
        templates = "\n".join(path.read_text(encoding="utf-8") for path in PAGE_FILES)
        uses = set(re.findall(r"var\(\s*(--[a-z][a-z0-9-]*)", source + templates))
        self.assertTrue(uses)
        self.assertEqual(uses - declares, set())

    def test_hex_colours_live_in_the_generated_stylesheet(self):
        hex_colour = r"#[0-9a-fA-F]{3,8}(?=[, );}]|$)"
        for name in (sheet for sheet in SHEETS if sheet != GENERATED):
            text = (WEBUI / name).read_text(encoding="utf-8")
            text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            with self.subTest(stylesheet=name):
                self.assertNotRegex(text, hex_colour)
        for path in PAGE_FILES:
            with self.subTest(template=path.name):
                for _, style in INLINE_STYLE.findall(path.read_text(encoding="utf-8")):
                    self.assertNotRegex(style, hex_colour)
