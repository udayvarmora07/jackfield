"""Property tests for the parsers that read untrusted input.

Hypothesis generates the inputs. These tests are outside ``tests/`` on
purpose: the regular suite stays stdlib-only, and only the CI ``property``
job and developers who install ``requirements-property.txt`` run them::

    python3 -m pip install --require-hashes -r requirements-property.txt
    HYPOTHESIS_PROFILE=ci python3 -m unittest discover -s property_tests

Profiles: ``ci`` (pull requests: fixed seed, a few hundred examples per test)
and ``nightly`` (the weekly schedule: random seeds, many more examples).
When a run fails, Hypothesis prints the shrunk input. Add it to the test as an
``@example(...)`` and add a plain stdlib regression test in ``tests/`` before
fixing the bug, so the stdlib suite guards it from then on.
"""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from hypothesis import HealthCheck, assume, example, given, settings, strategies as st

from skillsmgr import archive, frontmatter, names, path_safety, search
from skillsmgr.errors import StoreError

settings.register_profile(
    "ci", max_examples=300, deadline=None, derandomize=True, database=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile(
    "nightly", max_examples=5000, deadline=None, database=None, print_blob=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("dev", max_examples=200, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))

# Any text a file could hold, except lone surrogates (not valid UTF-8).
TEXT = st.text(st.characters(exclude_categories=("Cs",)), max_size=40)
LINE_TEXT = st.text(st.characters(exclude_categories=("Cs",), exclude_characters="\r"), max_size=200)
KEY = st.from_regex(r"[a-z][a-z0-9_-]{0,15}", fullmatch=True)
SCALAR = TEXT
VALUE = st.one_of(
    SCALAR,
    st.lists(SCALAR, max_size=4),
    st.dictionaries(KEY, SCALAR, max_size=3),
)
MAPPING = st.dictionaries(KEY, VALUE, max_size=6)


class FrontmatterProperties(unittest.TestCase):
    @given(MAPPING, LINE_TEXT)
    def test_a_dumped_mapping_parses_back_to_itself_with_the_body_intact(self, data, body):
        try:
            block = frontmatter.dump_frontmatter(data)
        except ValueError:
            # Refusing a value it cannot represent is allowed; writing one it
            # cannot read back is not.
            assume(False)
        parsed, rest = frontmatter.parse_frontmatter(block + body)
        self.assertEqual(parsed, data)
        self.assertEqual(rest, body)

    @given(st.one_of(LINE_TEXT, LINE_TEXT.map(lambda text: "---\n" + text),
                     st.tuples(LINE_TEXT, LINE_TEXT).map(lambda p: f"---\n{p[0]}\n---\n{p[1]}")))
    @example("---\nkey: |\n---\n")
    def test_any_text_either_parses_or_raises_frontmatter_error(self, text):
        try:
            data, body = frontmatter.parse_frontmatter(text)
        except frontmatter.FrontmatterError:
            return
        self.assertIsInstance(data, dict)
        self.assertIsInstance(body, str)


class ArchiveMemberProperties(unittest.TestCase):
    MEMBER = st.one_of(
        TEXT,
        st.lists(st.sampled_from(["..", ".", "", "a", "b.md", "SKILL.md", "c:", "\\x", " "]),
                 min_size=1, max_size=5).map("/".join),
    )

    @given(MEMBER)
    @example("a/../b")
    @example("C:/x")
    def test_an_accepted_member_name_is_relative_normal_and_stable(self, name):
        try:
            normalized = archive.normalize_member_name(name)
        except archive.ArchiveError:
            return
        self.assertFalse(normalized.startswith("/"))
        self.assertNotIn("\\", normalized)
        self.assertNotIn("\x00", normalized)
        self.assertNotRegex(normalized, r"^[A-Za-z]:")
        for part in normalized.split("/"):
            self.assertNotIn(part, ("", ".", ".."))
        self.assertEqual(archive.normalize_member_name(normalized), normalized)


class PathContainmentProperties(unittest.TestCase):
    PART = st.one_of(
        st.sampled_from(["..", ".", "inside", "escape", "inside/..", "../outside",
                         "escape/..", "inside/../../outside", "/etc", "C:\\x", "a\\b"]),
        TEXT,
    )

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        base = Path(cls._tmp.name).resolve()
        cls.root = base / "root"
        cls.outside = base / "outside"
        (cls.root / "inside").mkdir(parents=True)
        cls.outside.mkdir()
        try:
            (cls.root / "escape").symlink_to(cls.outside, target_is_directory=True)
        except OSError:
            pass  # No symlink privilege (Windows); the lexical cases still run.

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @given(st.lists(PART, min_size=1, max_size=3))
    @settings(suppress_health_check=[HealthCheck.filter_too_much, HealthCheck.too_slow])
    def test_a_contained_path_never_leaves_its_root(self, parts):
        try:
            result = path_safety.contained_path(self.root, *parts)
        except ValueError:
            return
        self.assertTrue(result.is_relative_to(self.root), result)
        self.assertFalse(result.is_relative_to(self.outside), result)

    @given(TEXT)
    @example("..")
    @example("con")
    def test_a_skill_path_is_a_direct_child_named_by_the_name_rule(self, name):
        try:
            result = path_safety.safe_skill_path(self.root, name)
        except (ValueError, StoreError):
            return
        self.assertRegex(name, names.NAME_RE)
        self.assertEqual(result.parent, self.root)
        self.assertEqual(result.name, name)


class SearchProperties(unittest.TestCase):
    NAME = st.from_regex(r"[a-z0-9]{1,8}(-[a-z0-9]{1,8}){0,2}", fullmatch=True)
    RECORD = st.fixed_dictionaries({"name": NAME, "description": TEXT, "category": TEXT, "body": TEXT})

    @given(st.lists(RECORD, max_size=8), st.text(max_size=60))
    def test_ranking_is_sorted_positive_or_refuses_cleanly(self, records, term):
        try:
            ranked = search.rank_results(records, term)
        except search.SearchLimitError:
            self.assertGreater(term.count("*"), 0)
            return
        scores = [score for _record, score in ranked]
        self.assertTrue(all(score > 0 for score in scores))
        keys = [(-score, record["name"].lower()) for record, score in ranked]
        self.assertEqual(keys, sorted(keys))

    @given(st.lists(RECORD, min_size=1, max_size=8), st.data())
    def test_a_literal_term_inside_a_name_always_finds_that_record(self, records, data):
        record = data.draw(st.sampled_from(records))
        start = data.draw(st.integers(0, len(record["name"]) - 1))
        end = data.draw(st.integers(start + 1, len(record["name"])))
        term = record["name"][start:end]
        ranked = search.rank_results(records, term)
        self.assertIn(record["name"], [found["name"] for found, _score in ranked])

    @given(NAME)
    def test_an_exact_name_scores_highest(self, name):
        ranked = search.rank_results([{"name": name}], name.upper())
        self.assertEqual(ranked[0][1], 100)


if __name__ == "__main__":
    unittest.main()
