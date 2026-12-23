"""Differential tests: fast frontmatter paths match the pre-optimisation parser.

The reference parser below is the original implementation of every changed
method.  Every literal input found in the frontmatter test files plus a
deterministic fuzz corpus is parsed by both; results and error messages must
match exactly.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import ast
import random
import re
import unittest
from pathlib import Path

from sneck import frontmatter
from sneck.frontmatter import FrontmatterError, parse_frontmatter

ROOT = Path(__file__).resolve().parents[1]
_LEGACY_BLOCK_SCALAR_KEY = re.compile(r"^[^#]*:[ \t]+[|>][0-9+-]*[ \t]*(?:#.*)?$")


def _legacy_find_closing_marker(lines: list[str]) -> int | None:
    i = 1
    n = len(lines)
    while i < n:
        raw = lines[i]
        indent = len(raw) - len(raw.lstrip(" "))
        if frontmatter._DOC_MARKER.match(raw.strip()):
            if indent == 0:
                return i
            i += 1
            continue
        if _LEGACY_BLOCK_SCALAR_KEY.match(raw.rstrip()):
            header = raw.strip().split(":", 1)[1].lstrip()
            info = header[1:].strip()
            content_indent = indent + int(info[0]) if info and info[0] in "123456789" else -1
            i += 1
            while i < n:
                body = lines[i]
                if body.strip() == "":
                    i += 1
                    continue
                body_indent = len(body) - len(body.lstrip(" "))
                if body_indent <= indent:
                    break
                if content_indent < 0:
                    content_indent = body_indent
                if body_indent < content_indent:
                    break
                i += 1
            continue
        i += 1
    return None


def _legacy_normalize_crlf(text: str) -> str:
    lines = text.split("\n")
    body = lines[:-1] if lines and lines[-1] == "" else lines
    if body and all(line.endswith("\r") for line in body):
        return text.replace("\r\n", "\n")
    return text


def _legacy_parse_frontmatter(text: str) -> tuple[dict, str]:
    if text.startswith("\ufeff"):
        text = text[1:]
    text = _legacy_normalize_crlf(text)
    if len(text) > frontmatter.MAX_DOCUMENT_CHARS:
        raise FrontmatterError(
            f"frontmatter document is too large (max {frontmatter.MAX_DOCUMENT_CHARS} characters)"
        )
    lines = text.split("\n")
    if not lines or not frontmatter._DOC_MARKER.match(lines[0].strip()):
        return {}, text
    end = _legacy_find_closing_marker(lines)
    if end is None:
        raise FrontmatterError("frontmatter block is missing its closing '---' marker")
    yaml_lines = lines[1:end]
    if sum(len(line) + 1 for line in yaml_lines) > frontmatter.MAX_DOCUMENT_CHARS:
        raise FrontmatterError(
            f"frontmatter block is too large (max {frontmatter.MAX_DOCUMENT_CHARS} characters)"
        )
    body = "\n".join(lines[end + 1 :])
    data = _LegacyParser(yaml_lines).parse_document()
    return data, body


class _LegacyParser(frontmatter._Parser):
    @staticmethod
    def _check_scalar(value: str) -> str:
        if len(value) > frontmatter.MAX_SCALAR_LENGTH:
            raise FrontmatterError(
                f"frontmatter scalar is too long (max {frontmatter.MAX_SCALAR_LENGTH} characters)"
            )
        for char in value:
            if 0xD800 <= ord(char) <= 0xDFFF:
                raise FrontmatterError(
                    f"frontmatter contains an unpaired surrogate (U+{ord(char):04X}), "
                    "which cannot be written as UTF-8"
                )
        return value

    @staticmethod
    def _plain_start_ok(content: str) -> bool:
        if not content or frontmatter._PLAIN_COLON_BREAK_RE.search(content):
            return False
        first = content[0]
        if first in frontmatter._PLAIN_FORBIDDEN_FIRST:
            return False
        if first in "?:-":
            return len(content) > 1 and content[1] not in " \t"
        return True

    @staticmethod
    def _is_blank_value(rest: str) -> bool:
        return rest == "" or frontmatter._Parser._strip_inline_comment(rest).strip() == ""

    def _skip_noise(self, idx: int) -> int:
        while idx < self.n:
            line = self.lines[idx]
            if self._is_blank(line) or self._is_comment(line):
                idx += 1
            else:
                break
        return idx

    def _parse_mapping(self, idx: int, indent: int, depth: int) -> tuple[dict, int]:
        self._check_depth(depth)
        data: dict = {}
        while True:
            idx = self._skip_noise(idx)
            if idx >= self.n:
                break
            line = self.lines[idx]
            ind = self._indent(line)
            if ind < indent:
                break
            if ind > indent:
                raise FrontmatterError(f"line {idx + 1}: unexpected indentation: {line!r}")
            stripped = line.strip()
            if self._is_list_marker(stripped):
                raise FrontmatterError(
                    f"line {idx + 1}: expected mapping key, found list item: {line!r}"
                )
            key, rest, ok = self._split_key(stripped)
            if not ok:
                raise FrontmatterError(
                    f"line {idx + 1}: malformed mapping line (expected 'key: value'): {line!r}"
                )
            idx += 1
            self._check_key()
            value, idx = self._parse_value(idx, indent, rest, depth)
            frontmatter._store_mapping_value(data, key, value, idx)
        return data, idx

    def _parse_inline_mapping(
        self, idx: int, indent: int, first_rest: str, depth: int
    ) -> tuple[dict, int]:
        data: dict = {}
        key, rest, ok = self._split_key(first_rest)
        if not ok:
            raise FrontmatterError(
                f"line {idx + 1}: malformed list-item mapping: {first_rest!r}"
            )
        self._check_depth(depth)
        self._check_key()
        value, idx = self._parse_value(idx, indent, rest, depth)
        frontmatter._store_mapping_value(data, key, value, idx)
        while True:
            idx = self._skip_noise(idx)
            if idx >= self.n:
                break
            line = self.lines[idx]
            ind = self._indent(line)
            if ind < indent:
                break
            if ind > indent:
                raise FrontmatterError(f"line {idx + 1}: unexpected indentation: {line!r}")
            stripped = line.strip()
            if self._is_list_marker(stripped):
                raise FrontmatterError(
                    f"line {idx + 1}: expected mapping key, found list item: {line!r}"
                )
            key, rest, ok = self._split_key(stripped)
            if not ok:
                raise FrontmatterError(f"line {idx + 1}: malformed mapping line: {line!r}")
            idx += 1
            self._check_key()
            value, idx = self._parse_value(idx, indent, rest, depth)
            frontmatter._store_mapping_value(data, key, value, idx)
        return data, idx

    def _parse_inline_scalar(
        self, idx: int, parent_indent: int, rest: str
    ) -> tuple[object, int]:
        if rest.lstrip().startswith(("'", '"', "[", "{")):
            return self._parse_inline(rest), idx
        visible_raw = self._strip_plain_comment(rest)
        visible = visible_raw.strip()
        if visible == "":
            return None, idx
        if visible_raw != rest or not self._plain_start_ok(visible):
            return self._parse_inline(rest), idx
        folded, next_idx = self._collect_plain_continuation(idx, parent_indent, [visible])
        return self._coerce(folded), next_idx

    def _parse_plain_node(self, idx: int, parent_indent: int) -> tuple[object, int]:
        line = self.lines[idx]
        visible_raw = self._strip_plain_comment(line)
        content = visible_raw.strip()
        next_idx = idx + 1
        if visible_raw != line:
            return self._coerce(content), next_idx
        folded, next_idx = self._collect_plain_continuation(
            next_idx, parent_indent, [content]
        )
        return self._coerce(folded), next_idx

    def _coerce(self, s: str) -> object:
        low = s.lower()
        if low in frontmatter._TRUE_WORDS:
            return True
        if low in frontmatter._FALSE_WORDS:
            return False
        if low in frontmatter._NULL_WORDS:
            return None
        return self._check_scalar(s)

    def _parse_flow_list(self, s: str) -> list:
        end = self._find_flow_end(s, 1)
        trailing = s[end + 1 :].strip()
        if trailing:
            raise FrontmatterError(f"unexpected content after ']': {s!r}")
        out = []
        for part in self._split_flow(s[1:end]):
            p = part.strip()
            if p:
                self._check_item()
                out.append(self._parse_inline(p))
        return out

    def _split_key(self, s: str) -> tuple[str | None, str, bool]:
        quote = None
        i = 0
        n = len(s)
        while i < n:
            c = s[i]
            if quote:
                if quote == "'":
                    if c == "'":
                        if i + 1 < n and s[i + 1] == "'":
                            i += 2
                            continue
                        quote = None
                else:
                    if c == "\\":
                        i += 2
                        continue
                    if c == '"':
                        quote = None
            else:
                if c in "'\"":
                    quote = c
                elif c == ":":
                    if i + 1 >= n or s[i + 1] in " \t":
                        return self._clean_key(s[:i]), s[i + 1 :].lstrip(), True
            i += 1
        return None, "", False

    @staticmethod
    def _strip_plain_comment(s: str) -> str:
        for index, char in enumerate(s):
            if char == "#" and (index == 0 or s[index - 1] in " \t"):
                return s[:index]
        return s

    @staticmethod
    def _strip_inline_comment(s: str) -> str:
        out = []
        quote = None
        i = 0
        n = len(s)
        while i < n:
            c = s[i]
            if quote:
                out.append(c)
                if quote == "'":
                    if c == "'":
                        if i + 1 < n and s[i + 1] == "'":
                            out.append(s[i + 1])
                            i += 1
                        else:
                            quote = None
                else:
                    if c == "\\":
                        if i + 1 < n:
                            out.append(s[i + 1])
                            i += 1
                    elif c == '"':
                        quote = None
            else:
                if c in "'\"":
                    quote = c
                    out.append(c)
                elif c == "#" and (i == 0 or s[i - 1] in " \t"):
                    break
                else:
                    out.append(c)
            i += 1
        return "".join(out)


def _outcome(parser, text):
    try:
        return ("ok", parser(text))
    except FrontmatterError as exc:
        return ("error", str(exc))
    except Exception as exc:  # pragma: no cover - differential failure detail
        return ("exception", type(exc).__name__, str(exc))


def _frontmatter_test_inputs() -> list[str]:
    inputs: list[str] = []
    seen: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        source = path.read_text(encoding="utf-8", errors="ignore")
        if "frontmatter" not in source:
            continue
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value not in seen:
                    seen.add(node.value)
                    inputs.append(node.value)
    return inputs


def _fuzzed_inputs() -> list[str]:
    rng = random.Random(20261220)
    atoms = [
        "---", "--- #c", "name", "description", ":", ": ", "# comment", "#c",
        " # c", "'", '"', "''", '""', "[", "]", "{", "}", ",", "|", ">", "|-",
        "|2", ">+", "\\", "\t", " ", "  ", "a", "true", "False", "~", "null",
        "12", "key: value", "k: 'a # b'", 'k: "a \\" # b"', "k: a#b", "k: a #b",
        "k: [a, b, c]", "k: {a: b}", "  nested: x", "  - item", "- item",
        "k: [a, 'b, c', \"#\"]", "k: [", "k: ]", "k: a: b", "\ufeff", "\r",
        "key: |\n  block", "key: >\n  folded",
    ]
    inputs = [
        "", "x", "plain text", "---\nname: a\n---\nbody",
        "\ufeff---\r\nname: a\r\n---\r\nbody", "---\r\nname: a\n---",
        "---\nname: a\n---", "---\nname: \ud800\n---\n",
        "---\nk: 'a # b'\n---\nbody", "---\nk: [a, b, c]\n---\nbody",
        "---\nmeta:\n  tags: [a, b]\n  nested: true\n---\nbody",
        "---\nnotes: |2\n  ---\n\u00a0--- # closing marker\nbody",
        "---\nnotes: |9\n    short indent\n\t---\nbody",
        "---\nnotes: >\n \t---\n--- # closing marker\nbody",
    ]
    for _ in range(400):
        lines = []
        for _ in range(rng.randint(1, 14)):
            if rng.random() < 0.3:
                lines.append(rng.choice([
                    "key: value", "  nested: x", "  - item", "name: test",
                    "description: A thing", "k: [a, b]", "k: {a: b}",
                ]))
            else:
                lines.append("".join(rng.choice(atoms) for _ in range(rng.randint(1, 6))))
        text = "\n".join(lines)
        if rng.random() < 0.5:
            text = "---\n" + text + "\n---\nbody"
        if rng.random() < 0.15:
            text = text.replace("\n", "\r\n")
        inputs.append(text)
    return inputs


class FrontmatterFastPathDifferentialTests(unittest.TestCase):
    def setUp(self):
        self.inputs = _frontmatter_test_inputs() + _fuzzed_inputs()
        self.assertGreater(len(self.inputs), 300)

    def test_fast_parser_matches_legacy_reference_on_corpus_and_fuzz(self):
        for text in self.inputs:
            with self.subTest(text=repr(text[:120])):
                self.assertEqual(
                    _outcome(_legacy_parse_frontmatter, text),
                    _outcome(parse_frontmatter, text),
                )

    def test_fast_scalar_helpers_match_legacy_on_fuzz(self):
        rng = random.Random(7)
        chars = "ab #:'\"\\\t\r\n[]{}|>-~.,012"
        for _ in range(4000):
            value = "".join(rng.choice(chars) for _ in range(rng.randint(0, 16)))
            legacy = _LegacyParser([])
            current = frontmatter._Parser([])
            self.assertEqual(
                _LegacyParser._strip_inline_comment(value),
                frontmatter._Parser._strip_inline_comment(value),
                repr(value),
            )
            self.assertEqual(
                _LegacyParser._strip_plain_comment(value),
                frontmatter._Parser._strip_plain_comment(value),
                repr(value),
            )
            self.assertEqual(
                legacy._split_key(value),
                current._split_key(value),
                repr(value),
            )
            self.assertEqual(
                _LegacyParser._is_blank_value(value),
                frontmatter._Parser._is_blank_value(value),
                repr(value),
            )
            self.assertEqual(
                legacy._coerce(value),
                current._coerce(value),
                repr(value),
            )
            self.assertEqual(
                _legacy_normalize_crlf(value),
                frontmatter._normalize_crlf(value),
                repr(value),
            )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
