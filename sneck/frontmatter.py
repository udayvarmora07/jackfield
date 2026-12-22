"""Minimal, dependency-free YAML frontmatter parser and dumper.

Handles the YAML subset used in SKILL.md frontmatter. Coercion is
string-oriented: true/false/yes/no/on/off become bool, null/~ become None,
and everything else, numbers included, stays a string.
"""

from __future__ import annotations

import re

__all__ = ["FrontmatterError", "parse_frontmatter", "dump_frontmatter", "split_document"]

_DOC_MARKER = re.compile(r"^---(?:\s+#.*)?$")
_INLINE_COMMENT_RE = re.compile(r"(?:^|[ \t])#")
_KEY_SEPARATOR_RE = re.compile(r":(?:[ \t]|$)")
_PLAIN_COLON_BREAK_RE = re.compile(r":(?:[ \t]|$)")
_PLAIN_FORBIDDEN_FIRST = frozenset(",[]{}#&*!|>'\"%@`")


def _inline_comment_hash(s: str) -> int | None:
    """Index of the first comment ``#`` outside quotes, else ``None``."""
    match = _INLINE_COMMENT_RE.search(s)
    if match is None:
        return None
    # The match is either '^#' or '<space/tab>#', so '#' is its last character.
    return match.end() - 1

MAX_DOCUMENT_CHARS = 512 * 1024
MAX_KEYS = 200
MAX_COLLECTION_ITEMS = 200
MAX_SCALAR_LENGTH = 16 * 1024
MAX_NESTING_DEPTH = 64


class FrontmatterError(ValueError):
    """Raised when frontmatter text cannot be parsed."""


def _fold_separator(previous: str, current: str) -> str:
    if previous.startswith((" ", "\t")) or current.startswith((" ", "\t")):
        return "\n"
    return " "


_TRUE_WORDS = {"true", "yes", "on"}
_FALSE_WORDS = {"false", "no", "off"}
_NULL_WORDS = {"null", "~"}


def _find_closing_marker(lines: list[str]) -> int | None:
    """Find the first unindented marker; block scalar contents are indented."""
    for i in range(1, len(lines)):
        raw = lines[i]
        if raw.startswith(" "):
            continue
        stripped = raw.strip()
        if stripped.startswith("---") and _DOC_MARKER.match(stripped):
            return i
    return None


def _normalize_crlf(text: str) -> str:
    """Only an all-CRLF document is normalized; a lone or mixed CR is content."""
    if "\r" not in text or "\n" not in text:
        # Neither line ending can be a CRLF line, so nothing to normalize.
        return text
    lines = text.split("\n")
    body = lines[:-1] if lines and lines[-1] == "" else lines
    if body and all(line.endswith("\r") for line in body):
        return text.replace("\r\n", "\n")
    return text


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Split *text* into ``(frontmatter_dict, body)``.

    Without a leading ``---`` marker returns ``({}, text)``; an unclosed block
    raises ``FrontmatterError``.
    """
    if text.startswith("\ufeff"):
        text = text[1:]
    text = _normalize_crlf(text)
    if len(text) > MAX_DOCUMENT_CHARS:
        raise FrontmatterError(
            f"frontmatter document is too large (max {MAX_DOCUMENT_CHARS} characters)"
        )
    first_nl = text.find("\n")
    first_line = text if first_nl < 0 else text[:first_nl]
    if not _DOC_MARKER.match(first_line.strip()):
        return {}, text
    lines = text.split("\n")
    end = _find_closing_marker(lines)
    if end is None:
        raise FrontmatterError(
            "frontmatter block is missing its closing '---' marker"
        )
    yaml_lines = lines[1:end]
    body = "\n".join(lines[end + 1 :])
    data = _Parser(yaml_lines).parse_document()
    return data, body


class _Parser:
    def __init__(self, lines: list[str]):
        self.lines = lines
        self.n = len(lines)
        self.keys_seen = 0
        self.collection_items = 0

    def _check_depth(self, depth: int) -> None:
        if depth > MAX_NESTING_DEPTH:
            raise FrontmatterError(
                f"frontmatter nesting is too deep (max {MAX_NESTING_DEPTH} levels)"
            )

    def _check_key(self) -> None:
        self.keys_seen += 1
        if self.keys_seen > MAX_KEYS:
            raise FrontmatterError(f"frontmatter has too many keys (max {MAX_KEYS})")

    def _check_item(self) -> None:
        self.collection_items += 1
        if self.collection_items > MAX_COLLECTION_ITEMS:
            raise FrontmatterError(
                f"frontmatter has too many collection items (max {MAX_COLLECTION_ITEMS})"
            )

    @staticmethod
    def _check_scalar(value: str) -> str:
        if len(value) > MAX_SCALAR_LENGTH:
            raise FrontmatterError(
                f"frontmatter scalar is too long (max {MAX_SCALAR_LENGTH} characters)"
            )
        _reject_surrogates(value)
        return value

    @staticmethod
    def _indent(line: str) -> int:
        return len(line) - len(line.lstrip(" "))

    @staticmethod
    def _is_blank(line: str) -> bool:
        return line.strip() == ""

    @staticmethod
    def _is_comment(line: str) -> bool:
        return line.lstrip().startswith("#")

    @staticmethod
    def _is_list_marker(stripped: str) -> bool:
        return stripped == "-" or stripped.startswith("- ")

    @staticmethod
    def _plain_start_ok(content: str) -> bool:
        """First line is a YAML 1.2 plain scalar rather than a node indicator."""
        if not content or (":" in content and _PLAIN_COLON_BREAK_RE.search(content)):
            return False
        first = content[0]
        if first in _PLAIN_FORBIDDEN_FIRST:
            return False
        if first in "?:-":
            return len(content) > 1 and content[1] not in " \t"
        return True

    @staticmethod
    def _is_blank_value(rest: str) -> bool:
        if not rest:
            return True
        if not rest[0].isspace() and rest[0] != "#":
            return False
        return _Parser._strip_inline_comment(rest).strip() == ""

    def _skip_noise(self, idx: int) -> int:
        while idx < self.n:
            line = self.lines[idx]
            if line and not line[0].isspace() and line[0] != "#":
                break
            if self._is_blank(line) or self._is_comment(line):
                idx += 1
            else:
                break
        return idx

    def parse_document(self) -> dict:
        idx = self._skip_noise(0)
        if idx >= self.n:
            return {}
        stripped = self.lines[idx].strip()
        if self._is_list_marker(stripped):
            # Callers expect a dict.
            raise FrontmatterError(
                "frontmatter root must be a mapping of keys, not a sequence"
            )
        data, _ = self._parse_mapping(idx, 0, 0)
        return data

    def _parse_mapping(self, idx: int, indent: int, depth: int) -> tuple[dict, int]:
        self._check_depth(depth)
        data: dict = {}
        while True:
            idx = self._skip_noise(idx)
            if idx >= self.n:
                break
            line = self.lines[idx]
            if line and not line[0].isspace():
                ind = 0
                stripped = line.rstrip()
            else:
                ind = self._indent(line)
                stripped = line.strip()
            if ind < indent:
                break
            if ind > indent:
                raise FrontmatterError(
                    f"line {idx + 1}: unexpected indentation: {line!r}"
                )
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
            _store_mapping_value(data, key, value, idx)
        return data, idx

    def _parse_inline_mapping(
        self, idx: int, indent: int, first_rest: str, depth: int
    ) -> tuple[dict, int]:
        """Continuation keys sit at *indent*."""
        data: dict = {}
        key, rest, ok = self._split_key(first_rest)
        if not ok:
            raise FrontmatterError(
                f"line {idx + 1}: malformed list-item mapping: {first_rest!r}"
            )
        self._check_depth(depth)
        self._check_key()
        value, idx = self._parse_value(idx, indent, rest, depth)
        _store_mapping_value(data, key, value, idx)
        while True:
            idx = self._skip_noise(idx)
            if idx >= self.n:
                break
            line = self.lines[idx]
            if line and not line[0].isspace() and not line[-1].isspace():
                ind = 0
                stripped = line
            else:
                ind = self._indent(line)
                stripped = line.strip()
            if ind < indent:
                break
            if ind > indent:
                raise FrontmatterError(
                    f"line {idx + 1}: unexpected indentation: {line!r}"
                )
            if self._is_list_marker(stripped):
                raise FrontmatterError(
                    f"line {idx + 1}: expected mapping key, found list item: {line!r}"
                )
            key, rest, ok = self._split_key(stripped)
            if not ok:
                raise FrontmatterError(
                    f"line {idx + 1}: malformed mapping line: {line!r}"
                )
            idx += 1
            self._check_key()
            value, idx = self._parse_value(idx, indent, rest, depth)
            _store_mapping_value(data, key, value, idx)
        return data, idx

    def _parse_block_list(self, idx: int, indent: int, depth: int = 0) -> tuple[list, int]:
        self._check_depth(depth)
        items = []
        while True:
            idx = self._skip_noise(idx)
            if idx >= self.n:
                break
            line = self.lines[idx]
            ind = self._indent(line)
            if ind < indent:
                break
            if ind > indent:
                raise FrontmatterError(
                    f"line {idx + 1}: unexpected indentation: {line!r}"
                )
            stripped = line.strip()
            if not self._is_list_marker(stripped):
                break
            after_dash = stripped[1:]
            rest = after_dash.lstrip()
            key_indent = indent + 1 + len(after_dash) - len(rest)
            idx += 1
            self._check_item()
            item, idx = self._parse_list_item(idx, indent, rest, depth, key_indent)
            items.append(item)
        return items, idx

    def _parse_list_item(
        self, idx: int, indent: int, rest: str, depth: int, key_indent: int
    ) -> tuple[object, int]:
        if rest == "":
            return self._parse_bare_list_item(idx, indent, depth)
        if rest[0] in "|>":
            return self._parse_block_scalar(
                idx, indent, self._strip_inline_comment(rest)
            )
        if self._looks_like_key(rest):
            return self._parse_inline_mapping(idx, key_indent, rest, depth + 1)
        return self._parse_list_scalar(idx, indent, rest, depth)

    def _parse_bare_list_item(
        self, idx: int, indent: int, depth: int
    ) -> tuple[object, int]:
        nested = self._skip_noise(idx)
        if nested >= self.n:
            return None, nested
        if self._indent(self.lines[nested]) <= indent:
            return None, nested
        return self._parse_nested_or_plain(nested, indent, depth)

    def _parse_list_scalar(
        self, idx: int, parent_indent: int, rest: str, depth: int
    ) -> tuple[object, int]:
        if rest.lstrip().startswith(("'", '"', "[", "{")):
            return self._parse_inline(rest), idx
        visible_raw = self._strip_plain_comment(rest)
        visible = visible_raw.strip()
        if visible == "":
            return self._parse_bare_list_item(idx, parent_indent, depth)
        if visible_raw != rest or not self._plain_start_ok(visible):
            return self._parse_inline(rest), idx
        folded, next_idx = self._collect_plain_continuation(
            idx, parent_indent, [visible]
        )
        return self._coerce(folded), next_idx

    def _parse_value(
        self, idx: int, parent_indent: int, rest: str, depth: int
    ) -> tuple[object, int]:
        if self._is_blank_value(rest):
            nested = self._skip_noise(idx)
            if nested < self.n and self._indent(self.lines[nested]) > parent_indent:
                return self._parse_nested_or_plain(nested, parent_indent, depth)
            return None, idx
        if rest[0] in "|>":
            header = self._strip_inline_comment(rest)
            value, idx = self._parse_block_scalar(idx, parent_indent, header)
            return value, idx
        return self._parse_inline_scalar(idx, parent_indent, rest)

    def _parse_nested_or_plain(
        self, idx: int, parent_indent: int, depth: int
    ) -> tuple[object, int]:
        line = self.lines[idx]
        stripped = line.strip()
        if (self._plain_start_ok(stripped)
                and not line[self._indent(line):].startswith("\t")):
            return self._parse_plain_node(idx, parent_indent)
        return self._parse_nested(idx, parent_indent, depth + 1)

    def _parse_inline_scalar(
        self, idx: int, parent_indent: int, rest: str
    ) -> tuple[object, int]:
        if rest.lstrip().startswith(("'", '"', "[", "{")):
            return self._parse_inline(rest), idx
        visible_raw = self._strip_plain_comment(rest)
        visible = visible_raw.strip()
        if visible == "":
            return None, idx
        if idx == self.n or (self.lines[idx] and self.lines[idx][0] not in " \t"):
            return self._coerce(visible), idx
        if visible_raw != rest or not self._plain_start_ok(visible):
            # A comment or a node indicator prevents plain-scalar folding.
            return self._coerce(visible), idx
        folded, next_idx = self._collect_plain_continuation(
            idx, parent_indent, [visible]
        )
        return self._coerce(folded), next_idx

    def _parse_plain_node(
        self, idx: int, parent_indent: int
    ) -> tuple[object, int]:
        line = self.lines[idx]
        visible_raw = self._strip_plain_comment(line)
        if visible_raw and not visible_raw[0].isspace() and not visible_raw[-1].isspace():
            content = visible_raw
        else:
            content = visible_raw.strip()
        next_idx = idx + 1
        if visible_raw != line:
            return self._coerce(content), next_idx
        if next_idx < self.n and self.lines[next_idx] and self.lines[next_idx][0] not in " \t":
            return self._coerce(content), next_idx
        folded, next_idx = self._collect_plain_continuation(
            next_idx, parent_indent, [content]
        )
        return self._coerce(folded), next_idx

    def _collect_plain_continuation(
        self, idx: int, parent_indent: int, parts: list[str]
    ) -> tuple[str, int]:
        pending_blanks = 0
        while idx < self.n:
            line = self.lines[idx]
            if line.strip() == "":
                if "\t" in line:
                    break
                pending_blanks += 1
                idx += 1
                continue
            ind = self._indent(line)
            if ind <= parent_indent:
                break
            if line[ind:].startswith("\t"):
                break
            visible_raw = self._strip_plain_comment(line)
            content = visible_raw.strip()
            if not content or _PLAIN_COLON_BREAK_RE.search(content):
                break
            if pending_blanks:
                parts.extend([""] * pending_blanks)
                pending_blanks = 0
            parts.append(content)
            idx += 1
            if visible_raw != line:
                break
        return self._fold(parts), idx

    def _parse_nested(self, idx: int, parent_indent: int, depth: int) -> tuple[object, int]:
        self._check_depth(depth)
        line = self.lines[idx]
        ind = self._indent(line)
        if ind <= parent_indent:
            return None, idx
        if self._is_list_marker(line.strip()):
            return self._parse_block_list(idx, ind, depth)
        return self._parse_mapping(idx, ind, depth)

    def _parse_block_scalar(
        self, idx: int, parent_indent: int, header: str
    ) -> tuple[str, int]:
        style = header[0]
        info = header[1:].strip()
        chomp = "clip"
        explicit_indent: int | None = None
        if info:
            m = re.match(r"^([1-9])(.*)$", info)
            if m:
                explicit_indent = int(m.group(1))
                info = m.group(2)
            if info:
                first = info[0]
                if first == "-":
                    chomp = "strip"
                elif first == "+":
                    chomp = "keep"

        raw: list[str] = []
        i = idx
        while i < self.n:
            line = self.lines[i]
            if self._is_blank(line):
            # A whitespace-only line is content, not a blank line.
                raw.append("" if line == "" else line)
                i += 1
                continue
            if self._indent(line) <= parent_indent:
                break
            raw.append(line)
            i += 1

        if explicit_indent is not None:
            content_indent = parent_indent + explicit_indent
        else:
            non_blank = [self._indent(l) for l in raw if l.strip() != ""]
            content_indent = min(non_blank) if non_blank else parent_indent + 1

        parts = []
        for line in raw:
            if line == "":
                parts.append("")
            else:
                parts.append(line[content_indent:] if len(line) >= content_indent else "")

        if style == "|":
            result = "\n".join(parts)
        else:
            result = self._fold(parts)

        if chomp == "strip":
            result = result.rstrip("\n")
        elif chomp == "clip":
            stripped = result.rstrip("\n")
            result = stripped + "\n" if stripped else ""
        else:
            result = result + "\n" if raw else ""
        return self._check_scalar(result), i

    @staticmethod
    def _fold(parts: list[str]) -> str:
        """YAML folding: a newline between ordinary lines becomes a space; more-indented lines keep their breaks."""
        result = ""
        for index, part in enumerate(parts):
            if part == "":
                result += "\n"
                continue
            if index > 0 and parts[index - 1] != "":
                result += _fold_separator(parts[index - 1], part)
            result += part
        return result

    def _strip_value_comment(self, s: str) -> str:
        if s.lstrip().startswith(("'", '"', "[", "{")):
            return self._strip_inline_comment(s)
        return self._strip_plain_comment(s)

    def _parse_inline(self, s: str) -> object:
        s = self._strip_value_comment(s).strip()
        if s == "":
            return None
        if s[0] == "'":
            return self._parse_single_quoted(s)
        if s[0] == '"':
            return self._parse_double_quoted(s)
        if s[0] == "[":
            self._check_flow_depth(s)
            return self._parse_flow_list(s)
        if s[0] == "{":
            self._check_flow_depth(s)
            return self._parse_flow_map(s)
        return self._coerce(s)

    @staticmethod
    def _check_flow_depth(s: str) -> None:
        depth = 0
        maximum = 0
        for char in s:
            if char in "[{":
                depth += 1
                maximum = max(maximum, depth)
            elif char in "]}":
                depth -= 1
        if maximum > MAX_NESTING_DEPTH:
            raise FrontmatterError(
                f"frontmatter nesting is too deep (max {MAX_NESTING_DEPTH} levels)"
            )

    def _coerce(self, s: str) -> object:
        if len(s) <= 5:
            low = s.lower()
            if low in _TRUE_WORDS:
                return True
            if low in _FALSE_WORDS:
                return False
            if low in _NULL_WORDS:
                return None
        return self._check_scalar(s)

    def _find_flow_end(self, s: str, i: int) -> int:
        depth = 1
        quote = None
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
                elif c in "[{":
                    depth += 1
                elif c in "]}":
                    depth -= 1
                    if depth == 0:
                        return i
            i += 1
        raise FrontmatterError(f"unterminated flow collection: {s!r}")

    def _split_flow(self, inner: str) -> list[str]:
        parts = []
        quote = None
        depth = 0
        current: list[str] = []
        i = 0
        n = len(inner)
        while i < n:
            c = inner[i]
            if quote:
                current.append(c)
                if quote == "'":
                    if c == "'":
                        if i + 1 < n and inner[i + 1] == "'":
                            current.append(inner[i + 1])
                            i += 2
                            continue
                        quote = None
                else:
                    if c == "\\":
                        if i + 1 < n:
                            current.append(inner[i + 1])
                            i += 2
                            continue
                    if c == '"':
                        quote = None
            else:
                if c in "'\"":
                    quote = c
                    current.append(c)
                elif c in "[{":
                    depth += 1
                    current.append(c)
                elif c in "]}":
                    depth -= 1
                    current.append(c)
                elif c == "," and depth == 0:
                    parts.append("".join(current))
                    current = []
                else:
                    current.append(c)
            i += 1
        if quote:
            raise FrontmatterError("unterminated quote in flow collection")
        parts.append("".join(current))
        return parts

    def _parse_flow_list(self, s: str) -> list:
        if (
            len(s) >= 2 and s.endswith("]")
            and not any(char in s[1:-1] for char in "'\"[]{}\n\r")
        ):
            out = []
            for part in s[1:-1].split(","):
                p = part.strip()
                if p:
                    self._check_item()
                    if "#" not in p and p[0] not in "'\"[{":
                        out.append(self._coerce(p))
                    else:
                        out.append(self._parse_inline(p))
            return out
        end = self._find_flow_end(s, 1)
        trailing = s[end + 1 :].strip()
        if trailing:
            raise FrontmatterError(
                f"unexpected content after ']': {s!r}"
            )
        out = []
        for part in self._split_flow(s[1:end]):
            p = part.strip()
            if p:
                self._check_item()
                out.append(self._parse_inline(p))
        return out

    def _parse_flow_map(self, s: str) -> dict:
        end = self._find_flow_end(s, 1)
        trailing = s[end + 1 :].strip()
        if trailing:
            raise FrontmatterError(f"unexpected content after '}}': {s!r}")
        data: dict = {}
        for part in self._split_flow(s[1:end]):
            p = part.strip()
            if not p:
                continue
            key, rest, ok = self._split_key(p)
            if not ok:
                raise FrontmatterError(f"malformed flow mapping entry: {p!r}")
            self._check_key()
            _store_flow_value(data, key, rest, self._parse_inline)
        return data

    def _parse_single_quoted(self, s: str) -> str:
        result = []
        i = 1
        n = len(s)
        while i < n:
            c = s[i]
            if c == "'":
                if i + 1 < n and s[i + 1] == "'":
                    result.append("'")
                    i += 2
                    continue
                trailing = s[i + 1 :].strip()
                if trailing:
                    raise FrontmatterError(
                        f"unexpected content after quoted string: {s!r}"
                    )
                return self._check_scalar("".join(result))
            result.append(c)
            i += 1
        raise FrontmatterError(f"unterminated single-quoted string: {s!r}")

    _ESCAPES = {
        "n": "\n",
        "t": "\t",
        "r": "\r",
        "0": "\0",
        "a": "\a",
        "b": "\b",
        "f": "\f",
        "v": "\v",
        "e": "\x1b",
        '"': '"',
        "\\": "\\",
        "/": "/",
        " ": " ",
        "N": "\u0085",
        "_": "\u00a0",
        "L": "\u2028",
        "P": "\u2029",
    }

    def _parse_double_quoted(self, s: str) -> str:
        result = []
        i = 1
        n = len(s)
        while i < n:
            c = s[i]
            if c == "\\":
                if i + 1 >= n:
                    raise FrontmatterError(
                        f"trailing backslash in double-quoted string: {s!r}"
                    )
                e = s[i + 1]
                if e in "xUu" and i + 2 < n:
                    if e == "x":
                        width, digits = 2, s[i + 2 : i + 4]
                    elif e == "u":
                        width, digits = 4, s[i + 2 : i + 6]
                    else:
                        width, digits = 8, s[i + 2 : i + 10]
                    if len(digits) == width and _is_hex(digits):
                        result.append(_decode_escape(digits))
                        i += 2 + width
                        continue
                if e in self._ESCAPES:
                    result.append(self._ESCAPES[e])
                    i += 2
                else:
                    result.append(e)
                    i += 2
            elif c == '"':
                trailing = s[i + 1 :].strip()
                if trailing:
                    raise FrontmatterError(
                        f"unexpected content after quoted string: {s!r}"
                    )
                return self._check_scalar("".join(result))
            else:
                result.append(c)
                i += 1
        raise FrontmatterError(f"unterminated double-quoted string: {s!r}")

    def _split_key(self, s: str) -> tuple[str | None, str, bool]:
        """Split ``key: rest`` at the first top-level colon followed by whitespace or end of line."""
        colon = s.find(":")
        if colon != -1:
            prefix = s[:colon]
            if "'" not in prefix and '"' not in prefix:
                if colon + 1 >= len(s) or s[colon + 1] in " \t":
                    if prefix and not prefix[0].isspace() and not prefix[-1].isspace():
                        key = prefix
                    else:
                        key = self._clean_key(prefix)
                    return key, s[colon + 1:].lstrip(), True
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
                        return self._clean_key(s[:i]), s[i + 1:].lstrip(), True
            i += 1
        return None, "", False

    def _looks_like_key(self, s: str) -> bool:
        _, _, ok = self._split_key(s)
        return ok

    def _clean_key(self, key: str) -> str:
        key = key.strip()
        if len(key) >= 2 and key[0] == key[-1] and key[0] in "'\"":
            try:
                if key[0] == "'":
                    return self._parse_single_quoted(key)
                return self._parse_double_quoted(key)
            except FrontmatterError:
                return key[1:-1]
        return key

    @staticmethod
    def _strip_plain_comment(s: str) -> str:
        """Comments in a plain scalar start at # at column zero or after white space."""
        if "#" not in s:
            return s
        index = _inline_comment_hash(s)
        return s if index is None else s[:index]

    @staticmethod
    def _strip_inline_comment(s: str) -> str:
        if "#" not in s:
            return s
        if "'" not in s and '"' not in s:
            index = _inline_comment_hash(s)
            return s if index is None else s[:index]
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


def split_document(text: str) -> tuple[str, str]:
    """``(prefix, body)``; the prefix keeps its closing marker and line endings.

    Raises :class:`FrontmatterError` without a closed frontmatter block.
    """
    _, body = parse_frontmatter(text)
    normalized = _normalize_crlf(text.removeprefix("\ufeff")).split("\n")
    end = _find_closing_marker(normalized) if _DOC_MARKER.match(normalized[0].strip()) else None
    if end is None:
        raise FrontmatterError("document has no closed frontmatter block")
    return "\n".join(text.split("\n")[: end + 1]) + "\n", body


def _store_mapping_value(data: dict, key, value, idx: int) -> None:
    if key in data:
        raise FrontmatterError(
            f"line {idx + 1}: duplicate frontmatter key: {key!r}"
        )
    data[key] = value


def _store_flow_value(data: dict, key, rest: str, parse_inline) -> None:
    if key in data:
        raise FrontmatterError(f"duplicate frontmatter key: {key!r}")
    data[key] = parse_inline(rest) if rest != "" else None

def _is_hex(s: str) -> bool:
    return all(c in "0123456789abcdefABCDEF" for c in s)


def _reject_surrogates(value: str) -> None:
    """Lone surrogates cannot be encoded as UTF-8."""
    if value.isascii():
        return
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        char = value[exc.start]
        raise FrontmatterError(
            f"frontmatter contains an unpaired surrogate (U+{ord(char):04X}), "
            "which cannot be written as UTF-8"
        ) from None


def _decode_escape(digits: str) -> str:
    """Invalid ranges raise FrontmatterError."""
    code = int(digits, 16)
    if 0xD800 <= code <= 0xDFFF:
        raise FrontmatterError(
            f"escape U+{code:04X} is an unpaired surrogate and cannot be written "
            "as UTF-8"
        )
    if code > 0x10FFFF:
        raise FrontmatterError(
            f"escape U+{code:04X} is outside the Unicode range (max U+10FFFF)"
        )
    return chr(code)


_KEYWORD_LIKE = {
    "true", "false", "yes", "no", "on", "off", "null", "~",
}


def dump_frontmatter(data: dict, /, *, key_order: list[str] | None = None) -> str:
    """Full frontmatter block with markers; unlisted keys follow *key_order* in original order."""
    if not isinstance(data, dict):
        raise TypeError("frontmatter must be a mapping")
    _check_dump_nesting(data)

    keys = list(data.keys())
    if key_order is not None:
        order = {k: i for i, k in enumerate(key_order)}
        known = [k for k in keys if k in order]
        known.sort(key=lambda k: order[k])
        keys = known + [k for k in keys if k not in order]

    _check_serialized_key_collisions(keys)
    lines = ["---"]
    for k in keys:
        _dump_kv(lines, k, data[k], 0)
    lines.append("---")
    return "\n".join(lines) + "\n"


def _check_dump_nesting(data: dict) -> None:
    """Reject graphs deeper than the parser can read, before rendering hits Python's recursion limit."""
    stack = [(data, 0, False)]
    active: set[int] = set()
    while stack:
        value, depth, leaving = stack.pop()
        if not isinstance(value, (dict, list)):
            continue
        identity = id(value)
        if leaving:
            active.remove(identity)
            continue
        if depth > MAX_NESTING_DEPTH:
            raise TypeError(
                "frontmatter nesting is too deep "
                f"(max {MAX_NESTING_DEPTH} levels)"
            )
        if identity in active:
            raise TypeError("frontmatter contains a cyclic mapping or list")
        active.add(identity)
        stack.append((value, depth, True))
        children = list(value.values()) if isinstance(value, dict) else value
        stack.extend((child, depth + 1, False) for child in reversed(children))


def _dump_kv(lines: list[str], key, value, indent: int) -> None:
    prefix = " " * indent
    key_str = _format_key(key)
    if isinstance(value, dict):
        _dump_mapping_tail(lines, prefix, key_str, value, indent)
    elif isinstance(value, list):
        _dump_sequence_tail(lines, prefix, key_str, value, indent)
    else:
        lines.append(f"{prefix}{key_str}: {_dump_scalar(value, indent)}")


def _dump_mapping_tail(lines: list[str], prefix: str, key_str: str, value: dict, indent: int) -> None:
    if not value:
        lines.append(f"{prefix}{key_str}: {{}}")
        return
    _check_serialized_key_collisions(value.keys())
    lines.append(f"{prefix}{key_str}:")
    for key, item in value.items():
        _dump_kv(lines, key, item, indent + 2)


def _dump_sequence_tail(lines: list[str], prefix: str, key_str: str, value: list, indent: int) -> None:
    if not value or _all_scalars_and_scalar_lists(value):
        lines.append(f"{prefix}{key_str}: {_format_flow_list(value)}")
        return
    lines.append(f"{prefix}{key_str}:")
    for item in value:
        _dump_list_item(lines, item, indent + 2)


def _dump_sequence_element_value(item, indent: int) -> list[str]:
    if not isinstance(item, dict):
        raise TypeError("scalar sequence elements are handled by _dump_sequence_element")
    if not item:
        return ["{}"]
    parts: list[str] = []
    items = list(item.items())
    _check_serialized_key_collisions(key for key, _ in items)
    first_key, first_value = items[0]
    parts.append(f"{_format_key(first_key)}: {_dump_scalar_value_nested(first_value, indent + 2)}")
    for key, value in items[1:]:
        inner: list[str] = []
        _dump_kv(inner, key, value, indent + 2)
        parts.extend(line[indent + 2 :] for line in inner)
    return parts


def _dump_scalar_value_nested(value, indent: int) -> str:
    """Empty collections stay inline so they parse back to the same value."""
    if isinstance(value, dict):
        if not value:
            return "{}"
        pad = " " * (indent + 2)
        sub: list[str] = []
        for key, item in value.items():
            _dump_kv(sub, key, item, indent + 2)
        return "\n" + "\n".join(pad + line[(indent + 2) :] for line in sub)
    if isinstance(value, list):
        if not value:
            return "[]"
        pad = " " * (indent + 2)
        sub = []
        for item in value:
            _dump_list_item(sub, item, indent + 2)
        return "\n" + "\n".join(pad + line[(indent + 2) :] for line in sub)
    return _dump_scalar(value, indent)


def _dump_list_item(lines: list[str], item, indent: int) -> None:
    _dump_sequence_element(lines, "- ", item, indent)


def _dump_sequence_element(lines: list[str], marker: str, item, indent: int) -> None:
    prefix = " " * indent
    if isinstance(item, dict):
        parts = _dump_sequence_element_value(item, indent)
        lines.append(f"{prefix}{marker}{parts[0]}")
        lines.extend(f"{prefix}  {part}" for part in parts[1:])
        return
    if isinstance(item, list):
        if not item or _all_scalars(item):
            lines.append(f"{prefix}{marker}{_format_flow_list(item)}")
            return
        lines.append(f"{prefix}{marker.rstrip()}")
        for sub in item:
            _dump_sequence_element(lines, "- ", sub, indent + 2)
        return
    lines.append(f"{prefix}{marker}{_dump_scalar(item, indent)}")


def _all_scalars(items: list) -> bool:
    return all(not isinstance(i, (dict, list)) for i in items)


def _all_scalars_and_scalar_lists(items: list) -> bool:
    def flowable(item) -> bool:
        if isinstance(item, dict):
            return False
        if isinstance(item, list):
            return all(flowable(i) for i in item)
        return True

    return all(flowable(i) for i in items)


def _dump_scalar(value, indent: int) -> str:
    return _render_block_scalar(value, indent)


def _render_block_scalar(value, indent: int) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (dict, list)):
        raise TypeError(
            "cannot inline a mapping or list as a block scalar; "
            "emit it as a nested block instead"
        )
    s = str(value)
    if "\n" in s:
        if s.strip() == "":
    # A block scalar cannot hold a value of only whitespace and newlines.
            return _double_quote(s)
        return _block_scalar(s, indent)
    return _quote_if_needed(s)


def _dump_flow_scalar(value) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return str(value)
    return _quote_flow_text(str(value))


_FLOW_QUOTE_CHARS = (",", "[", "]", "{", "}", "'", '"', "#")


def _quote_flow_text(s: str) -> str:
    if "\n" in s:
        escaped = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    quoted = _quote_if_needed(s)
    if quoted == s and any(c in s for c in _FLOW_QUOTE_CHARS):
        return _single_quote(s)
    return quoted


def _format_flow_list(items: list) -> str:
    return "[" + ", ".join(_format_flow_item(i, 1) for i in items) + "]"


def _format_flow_item(item, depth: int) -> str:
    """The flow grammar cannot hold mappings, so they raise."""
    if isinstance(item, dict):
        raise TypeError(
            "cannot serialize a mapping inside a flow (bracket) list: "
            f"{item!r} (mappings are emitted as block sequence items instead)"
        )
    if isinstance(item, list):
        if depth >= MAX_NESTING_DEPTH:
            raise TypeError(
                f"flow list nesting exceeds the parser limit ({MAX_NESTING_DEPTH})"
            )
        return "[" + ", ".join(_format_flow_item(i, depth + 1) for i in item) + "]"
    return _dump_flow_scalar(item)


def _needs_indent_indicator(lines: list[str]) -> bool:
    """True when the parser's min-indent heuristic would eat the value's own indentation."""
    content = [line for line in lines if line.strip() != ""]
    return bool(content) and all(line[:1] in (" ", "\t") for line in content)


def _block_scalar_header(s: str) -> tuple[str, str]:
    if not s.endswith("\n"):
        return "|", "-"
    if s == s.rstrip("\n") + "\n":
        return "|", ""
    return "|", "+"


def _block_scalar_lines(s: str, chomp: str) -> list[str]:
    """A trailing newline is carried by a trailing empty line."""
    content = s.rstrip("\n") if chomp else s
    lines = content.split("\n") if content != "" else []
    if chomp == "+":
        lines += [""] * (len(s) - len(s.rstrip("\n")) - 1)
    return lines


def _block_scalar(s: str, indent: int) -> str:
    pad = " " * (indent + 2)
    style, chomp = _block_scalar_header(s)
    lines = _block_scalar_lines(s, chomp)
# The parser reads the indentation digit before the chomping indicator.
    indicator = "2" if _needs_indent_indicator(lines) else ""
    header = f"{style}{indicator}{chomp}"
# Padding an empty line would make it whitespace-only, which the parser keeps as content.
    body = "\n".join((pad + line) if line != "" else "" for line in lines)
    return f"{header}\n{body}"


_DOUBLE_QUOTE_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
    "\x85": "\\N",
    "\xa0": "\\_",
    "\u2028": "\\L",
    "\u2029": "\\P",
}


def _double_quote(s: str) -> str:
    """For values a block scalar cannot express (whitespace and newlines only)."""
    out = ['"']
    for char in s:
        escaped = _DOUBLE_QUOTE_ESCAPES.get(char)
        if escaped is not None:
            out.append(escaped)
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\x{ord(char):02x}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def _quote_if_needed(s: str) -> str:
    if s == "":
        return "''"
    if s.lower() in _KEYWORD_LIKE:
        return _single_quote(s)
    if s != s.strip():
        return _single_quote(s)
    if _KEY_SEPARATOR_RE.search(s):
        return _single_quote(s)
    # The parser starts an inline comment at '#' after a space or a tab.
    if _INLINE_COMMENT_RE.search(s):
        return _single_quote(s)
    if s.startswith(("#", "-", "?", "!", "&", "*", "[", "]", "{", "}",
                     ",", "`", "%", "@", "'", '"', "|", ">", ": ", ":",
                     "~", "=")):
        return _single_quote(s)
    return s


# The parser reads a bare quote or flow indicator mid-key as a quoted token.
_QUOTE_KEY_CHARS = ("'", '"', "[", "]", "{", "}", "(", ")")


def _reject_unwritable_key(k: str) -> None:
    """Reject a mapping key this parser cannot read back."""
    if any(0xD800 <= ord(char) <= 0xDFFF for char in k):
        raise ValueError(
            f"frontmatter key {k!r} contains a surrogate and cannot be "
            "written as a mapping key"
        )


def _format_key(key) -> str:
    k = str(key)
    _reject_unwritable_key(k)
    return _format_key_text(k)


def _format_key_text(k: str) -> str:
    if (any(ord(char) < 0x20 or ord(char) == 0x7F for char in k)
            or any(char in "\u0085\u00a0\u2028\u2029" for char in k)):
        return _double_quote(k)
    needs_quotes = (
        k == ""
        or k != k.strip()
        or k.startswith("-")
        or any(marker in k for marker in (":", "#", *_QUOTE_KEY_CHARS))
    )
    return _single_quote(k) if needs_quotes else k


def _check_serialized_key_collisions(keys) -> None:
    rendered: dict[str, object] = {}
    for key in keys:
        key_text = _format_key(key)
        if key_text in rendered:
            raise ValueError(
                "duplicate frontmatter key after serialization: "
                f"{rendered[key_text]!r} and {key!r} both render as {key_text!r}"
            )
        rendered[key_text] = key


def _single_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"
