"""Copy rules for the web UI."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path


WEBUI = Path(__file__).resolve().parent.parent / "sneck" / "webui"


class VisibleCopy(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.parts = []
        self.feed(markup)

    def handle_data(self, data):
        self.parts.append(re.sub(r"\{\{.*?\}\}", "", data))

    def handle_starttag(self, tag, attrs):
        self.parts.extend(value for name, value in attrs
                          if name in {"aria-label", "placeholder", "title"} and value)


class PaperCopyTests(unittest.TestCase):
    def test_internal_errors_and_ids_stay_out_of_visible_copy(self):
        html = (WEBUI / "index.html").read_text(encoding="utf-8")
        copy = " ".join(VisibleCopy(html).parts)
        self.assertNotRegex(copy, r"\[Errno\b|\b(?:Traceback|StoreError|SkillNotFound|claude-code|project-local|api/v1)\b")
        self.assertNotRegex(copy, r"\\[dDwWsS]|\(\?:|\[[A-Za-z0-9]-[A-Za-z0-9]\]")

    def test_palette_action_labels_start_with_verbs(self):
        js = (WEBUI / "palette.js").read_text(encoding="utf-8")
        actions = js.split("const actions = [", 1)[1].split("];", 1)[0]
        labels = re.findall(r'label: "([^"]+)"', actions)
        self.assertTrue(labels)
        verbs = {"Fix", "Show", "Download", "Switch", "Refresh", "Add", "Search",
                 "Close", "Dismiss", "Undo", "Keep", "Discard"}
        conventional_labels = {"New skill", "Keyboard shortcuts"}
        for label in labels:
            with self.subTest(label=label):
                self.assertTrue(label in conventional_labels or label.split()[0] in verbs)
