"""A repeated member in a JavaScript object silently replaces the first one.

``node --check`` accepts it. A second ``readerVerdict`` once replaced the
sentence on every skill page with its raw object.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import re
import unittest
from pathlib import Path

WEBUI = Path(__file__).resolve().parents[1] / "sneck" / "webui"
MEMBER = re.compile(r"^( +)(?:async )?(?:\*)?([A-Za-z_$][\w$]*)\([^;]*\) \{")
KEYWORDS = {"if", "for", "while", "switch", "catch", "function", "return", "else", "do", "try", "await"}


def duplicates(source: str) -> list[str]:
    """Names defined twice at one indentation inside one enclosing block."""
    seen: dict[tuple[int, int, str], int] = {}
    parents: list[tuple[int, int]] = [(-1, 0)]
    found = []
    for number, line in enumerate(source.splitlines(), 1):
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        while parents[-1][0] >= indent:
            parents.pop()
        match = MEMBER.match(line)
        if match and match.group(2) not in KEYWORDS:
            key = (parents[-1][1], indent, match.group(2))
            if key in seen:
                found.append(f"{match.group(2)} at lines {seen[key]} and {number}")
            seen[key] = number
        # Only a line that opens a block can enclose members.
        if line.rstrip().endswith(("{", "(", "[")):
            parents.append((indent, number))
    return found


class DuplicateMemberTests(unittest.TestCase):
    def test_the_check_finds_a_repeated_member(self):
        source = "const x = {\n  computed: {\n    a() { return 1; },\n    b() { return 2; },\n    a() {\n      return 3;\n    },\n  },\n  methods: {\n    a() { return 4; },\n  },\n};\n"
        self.assertEqual(duplicates(source), ["a at lines 3 and 5"])

    def test_no_script_defines_a_member_twice(self):
        for path in sorted(WEBUI.glob("*.js")):
            if path.name.startswith("vue"):
                continue
            with self.subTest(script=path.name):
                self.assertEqual(duplicates(path.read_text(encoding="utf-8")), [])


if __name__ == "__main__":
    unittest.main()
