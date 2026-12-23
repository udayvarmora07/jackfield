"""Plain multi-line YAML scalars in SKILL.md frontmatter.

YAML 1.2 folds a plain scalar's continuation lines with single spaces and
turns blank lines into line breaks. The parser must accept those forms without
changing nested maps and lists, and edits must preserve the folded value.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import tempfile
import unittest
from pathlib import Path

from sneck.frontmatter import (
    FrontmatterError,
    parse_frontmatter,
    split_document,
)
from sneck.loader import load_skill
from sneck.skill_create import edited_skill_text
from sneck.store import Store
from sneck.validator import validate_text


def document(frontmatter: str, body: str = "# Body\n\nInstructions.\n") -> str:
    return f"---\n{frontmatter}---\n{body}"


class PlainMultilineValueTests(unittest.TestCase):
    def parse(self, frontmatter: str, body: str = "# Body\n"):
        data, parsed_body = parse_frontmatter(document(frontmatter, body))
        self.assertEqual(parsed_body, body)
        return data

    def test_inline_start_folds_continuation_and_varying_indentation(self):
        data = self.parse(
            "name: folded\n"
            "description: One line here.\n"
            "  Second line.\n"
            "    Third line.\n"
            "  Fourth line.\n"
        )
        self.assertEqual(
            data,
            {
                "name": "folded",
                "description": "One line here. Second line. Third line. Fourth line.",
            },
        )

    def test_value_starting_on_next_line_folds(self):
        data = self.parse(
            "description:\n"
            "  One line here.\n"
            "  Second line.\n"
        )
        self.assertEqual(data, {"description": "One line here. Second line."})

    def test_blank_lines_fold_to_line_breaks(self):
        data = self.parse(
            "description: One line\n"
            "\n"
            "  Second line\n"
            "\n"
            "\n"
            "  Third line\n"
        )
        self.assertEqual(data, {"description": "One line\nSecond line\n\nThird line"})

    def test_comments_before_value_and_on_last_line_are_allowed(self):
        data = self.parse(
            "description:\n"
            "  # a note before the value\n"
            "\n"
            "  One line\n"
            "  Second line # trailing note\n"
        )
        self.assertEqual(data, {"description": "One line Second line"})

        data = self.parse(
            "description: # a note after the key\n"
            "  One line\n"
            "  Second line\n"
        )
        self.assertEqual(data, {"description": "One line Second line"})

    def test_hash_mid_word_and_colon_without_space_are_content(self):
        data = self.parse(
            "description: First\n"
            "  Second#hash\n"
            "  Third:part\n"
            "  :leading\n"
        )
        self.assertEqual(data, {"description": "First Second#hash Third:part :leading"})

    def test_coercion_happens_after_folding(self):
        data = self.parse(
            "a: true\n"
            "  story\n"
            "b: null\n"
            "  more\n"
            "c:\n"
            "  false\n"
        )
        self.assertEqual(data, {"a": "true story", "b": "null more", "c": False})

    def test_nested_mapping_and_list_under_a_key_still_parse_as_before(self):
        data = self.parse(
            "metadata:\n"
            "  owner: platform\n"
            "  description:\n"
            "    First line\n"
            "    Second line\n"
            "tags:\n"
            "  - audited\n"
            "  - rollback\n"
            "empty:\n"
            "  -\n"
        )
        self.assertEqual(
            data,
            {
                "metadata": {"owner": "platform", "description": "First line Second line"},
                "tags": ["audited", "rollback"],
                "empty": [None],
            },
        )

    def test_list_items_support_plain_multiline_scalars(self):
        data = self.parse(
            "items:\n"
            "  - first item\n"
            "    continued\n"
            "  - second item\n"
            "    with a blank\n"
            "\n"
            "    line\n"
            "bare:\n"
            "  -\n"
            "    one\n"
            "    two\n"
            "maps:\n"
            "  - key: value\n"
            "      continued\n"
            "    other: x\n"
        )
        self.assertEqual(
            data,
            {
                "items": ["first item continued", "second item with a blank\nline"],
                "bare": ["one two"],
                "maps": [{"key": "value continued", "other": "x"}],
            },
        )

    def test_continuation_that_looks_like_a_list_item_is_plain_text(self):
        data = self.parse(
            "description: One line\n"
            "  - item\n"
            "  ? question\n"
            "  [bracket]\n"
            "  [two]\n"
        )
        self.assertEqual(
            data,
            {"description": "One line - item ? question [bracket] [two]"},
        )

    def test_plain_value_starting_next_line_can_continue_like_a_list_item(self):
        data = self.parse(
            "description:\n"
            "  One line\n"
            "  - item\n"
        )
        self.assertEqual(data, {"description": "One line - item"})

    def test_end_of_block_and_indented_marker_are_content(self):
        data = self.parse(
            "description: One line\n"
            "  ---\n"
            "  Two lines\n"
            "name: demo\n"
        )
        self.assertEqual(data, {"description": "One line --- Two lines", "name": "demo"})

        parsed, body = parse_frontmatter(
            "---\ndescription: One line\n  Two lines\n---\nbody\n"
        )
        self.assertEqual(parsed, {"description": "One line Two lines"})
        self.assertEqual(body, "body\n")

    def test_quotes_are_ordinary_characters_in_plain_continuations(self):
        data = self.parse(
            "description: One\n"
            "  It's ok # note\n"
        )
        self.assertEqual(data, {"description": "One It's ok"})
        data = self.parse(
            "description:\n"
            "  It's ok # note\n"
        )
        self.assertEqual(data, {"description": "It's ok"})
        data = self.parse(
            'description: One\n'
            '  He said "hello" # note\n'
        )
        self.assertEqual(data, {"description": 'One He said "hello"'})

    def test_inline_list_mapping_uses_the_real_key_column(self):
        data = self.parse(
            "maps:\n"
            "  -   key: value\n"
            "        continued\n"
            "      other: x\n"
        )
        self.assertEqual(
            data,
            {"maps": [{"key": "value continued", "other": "x"}]},
        )

    def test_tabs_inside_content_survive_and_trailing_whitespace_is_dropped(self):
        data = self.parse(
            "description: One line\n"
            "  Two\twords  \n"
            "  Three\t\n"
        )
        self.assertEqual(data, {"description": "One line Two\twords Three"})

    def test_crlf_multiline_parses_and_split_document_keeps_prefix_bytes(self):
        text = "---\r\ndescription: One line\r\n  Second line\r\n---\r\nbody\r\n"
        parsed, body = parse_frontmatter(text)
        self.assertEqual(parsed, {"description": "One line Second line"})
        self.assertEqual(body, "body\n")
        prefix, split_body = split_document(text)
        self.assertEqual(prefix, "---\r\ndescription: One line\r\n  Second line\r\n---\r\n")
        self.assertEqual(split_body, "body\n")

    def test_loader_and_validator_accept_plain_multiline_frontmatter(self):
        text = (
            "---\n"
            "name: folded\n"
            "description: Use this skill when checking\n"
            "  plain multi-line frontmatter.\n"
            "---\n"
            "# Folded\n\nBody.\n"
        )
        result = validate_text(text)
        self.assertTrue(result.valid, [issue.message for issue in result.issues])
        self.assertEqual(
            result.data["description"],
            "Use this skill when checking plain multi-line frontmatter.",
        )
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "folded"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(text, encoding="utf-8")
            record = load_skill(skill_dir)
        self.assertFalse(record["malformed"])
        self.assertEqual(
            record["description"],
            "Use this skill when checking plain multi-line frontmatter.",
        )


class PlainMultilineRejectionTests(unittest.TestCase):
    def assert_frontmatter_error(self, frontmatter: str, pattern: str | None = None):
        text = document(frontmatter)
        if pattern is None:
            with self.assertRaises(FrontmatterError):
                parse_frontmatter(text)
        else:
            with self.assertRaisesRegex(FrontmatterError, pattern):
                parse_frontmatter(text)

    def test_colon_space_in_a_continuation_is_rejected(self):
        self.assert_frontmatter_error(
            "description: One line\n  and second: line\n", "unexpected indentation"
        )

    def test_continuation_that_looks_like_a_key_is_rejected(self):
        self.assert_frontmatter_error(
            "description: One line\n  key: value\n", "unexpected indentation"
        )
        self.assert_frontmatter_error(
            "description:\n  One line\n  key: value\n"
        )

    def test_trailing_colon_on_a_continuation_is_rejected(self):
        self.assert_frontmatter_error(
            "description: One line\n  and second:\n", "unexpected indentation"
        )

    def test_comment_line_inside_a_multiline_scalar_is_rejected(self):
        self.assert_frontmatter_error(
            "description: One line\n  # note\n  Second line\n",
            "unexpected indentation",
        )

    def test_comment_on_first_line_stops_continuation(self):
        self.assert_frontmatter_error(
            "description: One line # note\n  Second line\n",
            "unexpected indentation",
        )

    def test_comment_on_a_continuation_stops_further_continuation(self):
        self.assert_frontmatter_error(
            "description: One line\n  Second line # note\n  Third line\n",
            "unexpected indentation",
        )

    def test_tab_indented_continuations_are_rejected(self):
        self.assert_frontmatter_error(
            "description: One line\n  \tSecond line\n", "unexpected indentation"
        )
        self.assert_frontmatter_error(
            "description: One line\n\tSecond line\n", "malformed mapping line"
        )
        self.assert_frontmatter_error(
            "description:\n  \tSecond line\n", "malformed mapping line"
        )

    def test_continuation_after_quoted_or_flow_value_is_rejected(self):
        self.assert_frontmatter_error(
            'description: "One line"\n  Second line\n', "unexpected indentation"
        )
        self.assert_frontmatter_error(
            "description: [one, two]\n  Second line\n", "unexpected indentation"
        )

    def test_continuation_comment_with_quotes_ends_the_scalar(self):
        self.assert_frontmatter_error(
            "description: One\n  It's ok # note\n  Two\n",
            "unexpected indentation",
        )
        self.assert_frontmatter_error(
            'description: say "hello # world"\n  Second\n',
            "unexpected indentation",
        )
        self.assert_frontmatter_error(
            "items:\n  - One\n    It's ok # note\n    Two\n",
            "unexpected indentation",
        )

    def test_inline_list_mapping_rejects_continuation_at_key_column(self):
        self.assert_frontmatter_error(
            "maps:\n  -   key: value\n      continued\n",
            "malformed mapping line",
        )

    def test_colon_space_on_first_line_stops_multiline_continuation(self):
        self.assert_frontmatter_error(
            "description: One line: two\n  Second line\n", "unexpected indentation"
        )


class PlainInlineCommentTests(unittest.TestCase):
    def parse(self, frontmatter: str, body: str = "# Body\n"):
        data, parsed_body = parse_frontmatter(document(frontmatter, body))
        self.assertEqual(parsed_body, body)
        return data

    def test_quotes_are_ordinary_characters_in_single_line_plain_values(self):
        cases = {
            "description: It's ok # note\n": {"description": "It's ok"},
            'description: say "hello # world"\n': {"description": 'say "hello'},
            "description: a ' quote # note\n": {"description": "a ' quote"},
            'description: a " quote # note\n': {"description": 'a " quote'},
            "description: a#b # note\n": {"description": "a#b"},
            "items:\n  - It's ok # note\n": {"items": ["It's ok"]},
        }
        for frontmatter, expected in cases.items():
            with self.subTest(frontmatter=frontmatter):
                self.assertEqual(self.parse(frontmatter), expected)

    def test_quoted_and_flow_values_keep_hashes_inside_quotes(self):
        cases = {
            'description: "quoted # not comment"\n': {"description": "quoted # not comment"},
            "description: 'quoted # not comment'\n": {"description": "quoted # not comment"},
            'description: [a, "b # c"]\n': {"description": ["a", "b # c"]},
            'description: {a: "b # c"}\n': {"description": {"a": "b # c"}},
        }
        for frontmatter, expected in cases.items():
            with self.subTest(frontmatter=frontmatter):
                self.assertEqual(self.parse(frontmatter), expected)

    def test_comment_on_first_line_with_quotes_stops_continuation(self):
        with self.assertRaisesRegex(FrontmatterError, "unexpected indentation"):
            parse_frontmatter(document("description: It's ok # note\n  Second\n"))


class PlainMultilineEditTests(unittest.TestCase):
    INLINE = (
        "---\n"
        "name: folded\n"
        "description: One line here.\n"
        "  Second line.\n"
        "license: MIT\n"
        "custom:\n"
        "  keep: true\n"
        "---\n"
        "# Body\n\nOriginal.\n"
    )
    NEXT_LINE = (
        "---\n"
        "name: folded\n"
        "description:\n"
        "  One line here.\n"
        "  Second line.\n"
        "license: MIT\n"
        "custom:\n"
        "  keep: true\n"
        "---\n"
        "# Body\n\nOriginal.\n"
    )
    FOLDED = "One line here. Second line."

    def test_noop_edit_keeps_the_original_text_verbatim(self):
        for source in (self.INLINE, self.NEXT_LINE):
            with self.subTest(source=source):
                self.assertEqual(
                    edited_skill_text(source, "folded"),
                    (source, False),
                )
                self.assertEqual(
                    edited_skill_text(
                        source,
                        "folded",
                        description=self.FOLDED,
                        license="MIT",
                        body="# Body\n\nOriginal.\n",
                    ),
                    (source, False),
                )

    def test_body_only_edit_keeps_the_folded_description(self):
        for source in (self.INLINE, self.NEXT_LINE):
            with self.subTest(source=source):
                content, changed = edited_skill_text(
                    source, "folded", body="# Changed\n"
                )
                self.assertTrue(changed)
                data, body = parse_frontmatter(content)
                self.assertEqual(data["description"], self.FOLDED)
                self.assertEqual(data["license"], "MIT")
                self.assertEqual(data["custom"], {"keep": True})
                self.assertEqual(body, "# Changed\n")

    def test_body_only_edit_does_not_save_plain_comment_text(self):
        source = (
            "---\n"
            "name: folded\n"
            "description: One\n"
            "  It's ok # note\n"
            "---\n"
            "# Body\n"
        )
        content, changed = edited_skill_text(source, "folded", body="# Changed\n")
        self.assertTrue(changed)
        data, body = parse_frontmatter(content)
        self.assertEqual(data["description"], "One It's ok")
        self.assertEqual(body, "# Changed\n")

    def test_description_only_edit_replaces_it_and_keeps_other_fields(self):
        content, changed = edited_skill_text(
            self.NEXT_LINE, "folded", description="A" * 40
        )
        self.assertTrue(changed)
        data, body = parse_frontmatter(content)
        self.assertEqual(data["description"], "A" * 40)
        self.assertEqual(data["license"], "MIT")
        self.assertEqual(data["custom"], {"keep": True})
        self.assertEqual(body, "# Body\n\nOriginal.\n")

    def test_other_field_edit_preserves_the_folded_description(self):
        content, changed = edited_skill_text(
            self.INLINE, "folded", license="Apache-2.0"
        )
        self.assertTrue(changed)
        data, body = parse_frontmatter(content)
        self.assertEqual(data["description"], self.FOLDED)
        self.assertEqual(data["license"], "Apache-2.0")
        self.assertEqual(body, "# Body\n\nOriginal.\n")


class PlainMultilineStoreEditTests(unittest.TestCase):
    SOURCE = (
        "---\n"
        "name: folded\n"
        "description:\n"
        "  One line here.\n"
        "  Second line.\n"
        "license: MIT\n"
        "custom:\n"
        "  keep: true\n"
        "---\n"
        "# Body\n\nOriginal.\n"
    )
    FOLDED = "One line here. Second line."

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        previous = os.environ.get("SNECK_DATA")
        os.environ["SNECK_DATA"] = self.tmp.name
        self.addCleanup(self._restore_env, previous)
        self.store = Store()
        self.store.init_db()

    @staticmethod
    def _restore_env(previous):
        if previous is None:
            os.environ.pop("SNECK_DATA", None)
        else:
            os.environ["SNECK_DATA"] = previous

    def add_source(self) -> Path:
        source = Path(self.tmp.name) / "incoming" / "folded"
        source.mkdir(parents=True)
        (source / "SKILL.md").write_text(self.SOURCE, encoding="utf-8")
        self.store.add(source)
        return self.store.skills_dir / "folded" / "SKILL.md"

    def test_store_edit_keeps_bytes_on_noop_and_preserves_description_on_changes(self):
        path = self.add_source()
        original = path.read_bytes()

        receipt = self.store.edit("folded")
        self.assertFalse(receipt["changed"])
        self.assertEqual(path.read_bytes(), original)

        self.store.edit("folded", body="# Changed\n")
        changed = path.read_bytes()
        data, body = parse_frontmatter(changed.decode("utf-8"))
        self.assertEqual(data["description"], self.FOLDED)
        self.assertEqual(data["license"], "MIT")
        self.assertEqual(data["custom"], {"keep": True})
        self.assertEqual(body, "# Changed\n")

        self.store.edit("folded", license="Apache-2.0")
        data, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        self.assertEqual(data["description"], self.FOLDED)
        self.assertEqual(data["license"], "Apache-2.0")
        self.assertEqual(body, "# Changed\n")

        self.store.edit("folded", description="A new description for the skill.")
        data, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        self.assertEqual(data["description"], "A new description for the skill.")
        self.assertEqual(data["license"], "Apache-2.0")
        self.assertEqual(body, "# Changed\n")

        before_noop = path.read_bytes()
        receipt = self.store.edit(
            "folded",
            description="A new description for the skill.",
            license="Apache-2.0",
            body="# Changed\n",
        )
        self.assertFalse(receipt["changed"])
        self.assertEqual(path.read_bytes(), before_noop)


if __name__ == "__main__":
    unittest.main()
