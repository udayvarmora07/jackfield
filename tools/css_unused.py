"""List class selectors without a token reference in Jackfield's UI source."""

import argparse
import json
from pathlib import Path
import re


UI = Path(__file__).resolve().parents[1] / "skillsmgr" / "webui"
SHEETS = ("styles.css", "tools.css", "layout.css")
# system.css is the approved component bundle: its unused classes are reported
# but never feed the coverage inventory (--rules).
REPORT_ONLY = ("system.css",)
# domain.js emits Markdown alignment classes. The other prefixes come from
# Vue status and square templates in screen-why.js and ui-table.js.
DYNAMIC_PREFIXES = ("md-align-", "is-", "jf-status--", "jf-square--")
CSS_LITERAL = r"/\*.*?\*/|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\""
CSS_TOKEN = re.compile(CSS_LITERAL + r"|[()\[\]{};]", re.S)
CSS_LITERAL_PATTERN = re.compile(CSS_LITERAL, re.S)
CLASS = re.compile(r"\.(-?[_a-zA-Z][\w-]*)")
SOURCE_TOKEN = re.compile(r"[\w-]+")
# Strings and template literals are matched first so a "//" inside one is kept.
SOURCE_COMMENT = re.compile(
    r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|/\*.*?\*/|//[^\n]*|<!--.*?-->""", re.S)


def rules(text):
    start = nesting = 0
    stack = []
    for match in CSS_TOKEN.finditer(text):
        token = match[0]
        if token.startswith("/*") and not text[start:match.start()].strip():
            start = match.end()
        if token in ("(", "["):
            nesting += 1
        if token in (")", "]"):
            nesting -= 1
        if nesting or token not in ("{", "}", ";"):
            continue
        if token == "{":
            prelude = text[start:match.start()]
            selector = prelude.strip()
            offset = start + len(prelude) - len(prelude.lstrip())
            kind = selector.split(maxsplit=1)[0] if selector else ""
            if kind.startswith("@") or (stack and stack[-1] is False):
                stack.append(kind in ("@media", "@supports", "@container", "@layer", "@scope"))
            else:
                stack.append((selector, offset))
        if token == "}":
            block = stack.pop()
            if isinstance(block, tuple):
                selector, offset = block
                yield {
                    "selector": selector,
                    "line": text.count("\n", 0, offset) + 1,
                    "start": len(text[:offset].encode("utf-16-le")) // 2,
                    "end": len(text[:match.end()].encode("utf-16-le")) // 2,
                }
        start = match.end()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rules", action="store_true", help="emit selector ranges for Chromium coverage")
    args = parser.parse_args()
    inventory = {name: list(rules((UI / name).read_bytes().decode("utf-8"))) for name in SHEETS}
    if args.rules:
        print(json.dumps(inventory))
        return
    for name in REPORT_ONLY:
        inventory[name] = list(rules((UI / name).read_bytes().decode("utf-8")))
    sources = [UI / "index.html", *sorted(UI.glob("*.js"))]
    references = set()
    for source in sources:
        text = SOURCE_COMMENT.sub(lambda m: m[1] or " ", source.read_text(encoding="utf-8"))
        references.update(SOURCE_TOKEN.findall(text))
    for name, entries in inventory.items():
        classes = sorted({
            cls for entry in entries
            for cls in CLASS.findall(CSS_LITERAL_PATTERN.sub(" ", entry["selector"]))
        })
        for cls in classes:
            if cls not in references and not cls.startswith(DYNAMIC_PREFIXES):
                print(f"{name}\t.{cls}")


if __name__ == "__main__":
    main()
