"""Pure checks for splitting an instruction file into sections and sorting them.

Everything here uses synthetic text. The module under test reads no file.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import random
import re
import time
import unittest
from unittest import mock

from sneck import rule_sections as rs
from sneck.names import NAME_RE, validate_skill_name
from sneck.frontmatter import dump_frontmatter
from sneck.validator import validate_text


def lines_of(text: str) -> list[str]:
    return rs.split_lines(text)


def covers_every_line(text: str, sections: list[dict]) -> bool:
    total = len(lines_of(text))
    expected = 1
    for section in sections:
        if section["start"] != expected or section["end"] < section["start"]:
            return False
        expected = section["end"] + 1
    return expected == total + 1


class SplitLinesTests(unittest.TestCase):
    def test_line_endings_are_counted_like_the_contradiction_check(self):
        self.assertEqual(lines_of("a\r\nb\rc\nd"), ["a", "b", "c", "d"])
        self.assertEqual(lines_of("a\n"), ["a"])
        self.assertEqual(lines_of("a\n\n"), ["a", ""])
        self.assertEqual(lines_of(""), [])

    def test_unicode_separators_do_not_start_a_new_line(self):
        self.assertEqual(len(lines_of("a\u2028b\x0cc\x0bd\u0085e")), 1)


class SplitTests(unittest.TestCase):
    def split(self, text):
        sections = rs.split_sections(text)
        self.assertTrue(covers_every_line(text, sections), sections)
        return sections

    def test_empty_text_has_no_sections(self):
        self.assertEqual(rs.split_sections(""), [])

    def test_text_without_headings_is_one_section(self):
        sections = self.split("Use tabs.\nNever force push.\n")
        self.assertEqual(len(sections), 1)
        self.assertEqual((sections[0]["kind"], sections[0]["heading"], sections[0]["level"]), ("preamble", "", 0))
        self.assertEqual((sections[0]["start"], sections[0]["end"]), (1, 2))

    def test_text_before_the_first_heading_is_a_section(self):
        sections = self.split("Intro line\n\n# One\nbody\n## Two\nmore\n")
        self.assertEqual([s["heading"] for s in sections], ["", "One", "Two"])
        self.assertEqual([(s["start"], s["end"]) for s in sections], [(1, 2), (3, 4), (5, 6)])

    def test_a_heading_on_line_one_has_no_preamble(self):
        sections = self.split("# One\nbody\n")
        self.assertEqual([s["kind"] for s in sections], ["atx"])

    def test_blank_lines_before_the_first_heading_join_that_section(self):
        sections = self.split("\n\n# One\nbody\n")
        self.assertEqual(len(sections), 1)
        self.assertEqual((sections[0]["start"], sections[0]["end"]), (1, 4))
        self.assertEqual(sections[0]["heading"], "One")

    def test_crlf_and_cr_split_like_lf(self):
        lf = "# A\nx\n## B\ny\n"
        base = [(s["heading"], s["start"], s["end"]) for s in self.split(lf)]
        for variant in (lf.replace("\n", "\r\n"), lf.replace("\n", "\r")):
            with self.subTest(variant=variant[:6]):
                self.assertEqual([(s["heading"], s["start"], s["end"]) for s in self.split(variant)], base)

    def test_the_final_newline_adds_no_line(self):
        self.assertEqual(self.split("# A\nx\n")[-1]["end"], 2)
        self.assertEqual(self.split("# A\nx")[-1]["end"], 2)
        self.assertEqual(self.split("# A\nx\n\n")[-1]["end"], 3)

    def test_nested_headings_split_flat_and_keep_their_path(self):
        sections = self.split("# Project\n## Build\n### Steps\nx\n## Deploy\n# Other\n")
        self.assertEqual([s["level"] for s in sections], [1, 2, 3, 2, 1])
        self.assertEqual(sections[2]["path"], ["Project", "Build", "Steps"])
        self.assertEqual(sections[3]["path"], ["Project", "Deploy"])
        self.assertEqual(sections[4]["path"], ["Other"])

    def test_a_skipped_level_still_nests_under_the_nearest_parent(self):
        sections = self.split("# A\n#### D\n## B\n")
        self.assertEqual(sections[1]["path"], ["A", "D"])
        self.assertEqual(sections[2]["path"], ["A", "B"])

    def test_duplicate_headings_are_separate_sections_and_marked(self):
        sections = self.split("## Notes\na\n## Notes\nb\n# Top\n## Notes\nc\n")
        self.assertEqual([s["index"] for s in sections], [1, 2, 3, 4])
        self.assertEqual([s["duplicate"] for s in sections], [False, True, False, False])

    def test_setext_headings(self):
        sections = self.split("Title\n=====\ntext\n\nSub title\n---\nmore\n")
        self.assertEqual([(s["heading"], s["level"], s["kind"]) for s in sections],
                         [("Title", 1, "setext"), ("Sub title", 2, "setext")])
        self.assertEqual(sections[0]["heading_lines"], 2)
        self.assertEqual((sections[0]["start"], sections[0]["end"]), (1, 4))

    def test_a_rule_after_a_blank_line_is_not_a_heading(self):
        self.assertEqual(len(self.split("one\n\n---\ntwo\n")), 1)

    def test_a_list_item_or_table_row_before_dashes_is_not_a_heading(self):
        self.assertEqual(len(self.split("- item\n---\n")), 1)
        self.assertEqual(len(self.split("| a | b |\n|---|---|\n")), 1)
        self.assertEqual(len(self.split("> quote\n===\n")), 1)

    def test_one_dash_is_not_an_underline(self):
        self.assertEqual(len(self.split("word\n-\n")), 1)

    def test_a_multi_line_paragraph_before_an_underline_is_one_heading(self):
        sections = self.split("intro\n\nfirst words\nsecond words\n===\nbody\n")
        self.assertEqual([s["heading"] for s in sections], ["", "first words second words"])
        self.assertEqual(sections[1]["start"], 3)

    def test_hash_inside_fences_is_not_a_heading(self):
        text = "# Real\n```bash\n# comment\n## also not\n```\n~~~\n# tilde\n~~~\n## Next\n"
        sections = self.split(text)
        self.assertEqual([s["heading"] for s in sections], ["Real", "Next"])

    def test_a_longer_closing_fence_and_a_wrong_closer(self):
        text = "# A\n```\n# x\n~~~\n# still code\n````\n# B\n"
        self.assertEqual([s["heading"] for s in self.split(text)], ["A", "B"])

    def test_an_unclosed_fence_swallows_the_rest(self):
        text = "# A\n```\n# x\n## y\n"
        sections = self.split(text)
        self.assertEqual([s["heading"] for s in sections], ["A"])

    def test_front_matter_is_part_of_the_opening_text(self):
        text = "---\nname: x\n# yaml comment\ndescription: y\n---\n\n# Real\nbody\n"
        sections = self.split(text)
        self.assertEqual([s["heading"] for s in sections], ["", "Real"])
        self.assertEqual((sections[0]["start"], sections[0]["end"]), (1, 6))
        self.assertTrue(sections[0]["front_matter"])
        self.assertFalse(sections[1]["front_matter"])

    def test_front_matter_end_is_not_a_setext_underline(self):
        sections = self.split("---\nname: x\n---\nplain text\n")
        self.assertEqual(len(sections), 1)

    def test_an_unclosed_front_matter_is_not_front_matter(self):
        sections = self.split("---\n# Real\nbody\n")
        self.assertEqual([s["heading"] for s in sections], ["", "Real"])
        self.assertFalse(sections[0]["front_matter"])

    def test_hashtags_and_indented_code_are_not_headings(self):
        sections = self.split("#hashtag\n    # indented code\n\\# escaped\n")
        self.assertEqual([s["kind"] for s in sections], ["preamble"])

    def test_atx_closing_hashes_and_spaces_are_trimmed(self):
        sections = self.split("## Title ##   \n###   Spaced   \n   # Indented three\n")
        self.assertEqual([s["heading"] for s in sections], ["Title", "Spaced", "Indented three"])

    def test_an_empty_heading_has_a_stand_in_title(self):
        sections = self.split("##\nbody\n")
        self.assertEqual(sections[0]["heading"], "Untitled heading")
        self.assertEqual(sections[0]["kind"], "atx")

    def test_headings_inside_html_comments_are_ignored(self):
        text = "# A\n<!--\n# hidden\n-->\n<!-- # one line -->\n# B\n"
        self.assertEqual([s["heading"] for s in self.split(text)], ["A", "B"])

    def test_import_lines_are_text_not_headings(self):
        text = "@AGENTS.md\n@docs/rules.md\n# Local\n"
        sections = self.split(text)
        self.assertEqual([s["heading"] for s in sections], ["", "Local"])

    def test_every_line_is_kept_for_shuffled_markdown(self):
        pieces = ["# H", "## h2", "Setext", "===", "---", "```", "~~~", "text", "", "<!--", "-->", "- item",
                  "1. one", "@file.md", "    code", "|a|b|", ">q", "#tag", "\u2028", "#", "\x00"]
        rng = random.Random(7)
        for _ in range(400):
            text = rng.choice(["\n", "\r\n"]).join(rng.choice(pieces) for _ in range(rng.randint(1, 30)))
            self.split(text)

    def test_sections_report_their_own_line_counts(self):
        sections = self.split("# A\nx\ny\n# B\n")
        self.assertEqual([s["end"] - s["start"] + 1 for s in sections], [3, 1])

    def test_section_text_is_the_exact_slice(self):
        text = "intro\n# A\nx\n\n# B\ny\n"
        sections = rs.split_sections(text)
        self.assertEqual(rs.section_text(text, sections[1]), "# A\nx\n\n")
        self.assertEqual("".join(rs.section_text(text, s) for s in sections), text)

    def test_section_text_keeps_the_original_line_endings_out(self):
        text = "# A\r\nx\r\n# B\r\ny\r\n"
        sections = rs.split_sections(text)
        self.assertEqual(rs.section_text(text, sections[0]), "# A\nx\n")


class SortTests(unittest.TestCase):
    def one(self, text, index=0):
        return rs.analyse(text)[index]

    def test_there_are_exactly_three_answers_with_fixed_labels(self):
        self.assertEqual(rs.LABELS, {"keep": "Keep as a rule", "skill": "Could be a skill", "decide": "You decide"})

    def test_a_short_prohibition_stays(self):
        row = self.one("## Safety\nNever commit secrets.\nDo not force push to main.\n")
        self.assertEqual(row["answer"], "keep")

    def test_a_rule_heading_with_a_longer_list_stays(self):
        rules = "".join(f"- Always keep rule number {n} in mind when you write code for this project.\n"
                        for n in range(14))
        row = self.one("## Code style\n" + rules)
        self.assertEqual(row["answer"], "keep")
        self.assertIn("rules", row["reason"].lower())

    def test_a_long_numbered_procedure_could_be_a_skill(self):
        steps = "".join(f"{n}. Run step {n} of the release and check the output carefully.\n" for n in range(1, 9))
        row = self.one("## Release\n" + steps)
        self.assertEqual(row["answer"], "skill")
        self.assertIn("step", row["reason"].lower())

    def test_commands_in_several_code_blocks_could_be_a_skill(self):
        body = "".join(f"First do this.\n\n```bash\nmake step{n}\nmake check{n}\nmake ship{n}\n```\n\n" for n in range(3))
        row = self.one("## How to deploy\n" + body)
        self.assertEqual(row["answer"], "skill")

    def test_a_when_you_heading_with_steps_could_be_a_skill(self):
        steps = "".join(f"{n}. Do thing {n} and then look at what changed in the working tree.\n" for n in range(1, 6))
        row = self.one("## When you add a database migration\n" + steps + "\nCheck it twice, then merge.\n" * 4)
        self.assertEqual(row["answer"], "skill")

    def test_a_short_procedure_stays_because_it_saves_little(self):
        row = self.one("## Release\n1. Tag it.\n2. Push the tag.\n3. Wait for CI.\n")
        self.assertEqual(row["answer"], "keep")
        self.assertIn("short", row["reason"].lower())

    def test_a_long_procedure_full_of_prohibitions_is_left_to_you(self):
        steps = "".join(f"{n}. Never skip step {n}; you must run it before the next one.\n" for n in range(1, 11))
        row = self.one("## Deploy\n" + steps)
        self.assertEqual(row["answer"], "decide")

    def test_mixed_text_is_left_to_you(self):
        prose = "".join("This section talks about how the team likes to work and why it matters here.\n"
                        for _ in range(14))
        row = self.one("## Notes\n" + prose)
        self.assertEqual(row["answer"], "decide")
        self.assertTrue(row["reason"])

    def test_a_heading_with_nothing_under_it_stays(self):
        row = self.one("## Empty\n\n")
        self.assertEqual(row["answer"], "keep")
        self.assertIn("nothing", row["reason"].lower())

    def test_a_section_that_only_pulls_in_other_files_is_left_to_you(self):
        row = self.one("@AGENTS.md\n@docs/more.md\n")
        self.assertEqual(row["answer"], "decide")
        self.assertEqual(row["imports"], 2)
        self.assertIn("other file", row["reason"])

    def test_numbered_lines_inside_code_do_not_count_as_steps(self):
        text = "## Notes\n```text\n" + "".join(f"{n}. in code\n" for n in range(1, 10)) + "```\n"
        row = self.one(text)
        self.assertNotEqual(row["answer"], "skill")

    def test_heading_words_alone_never_make_a_skill(self):
        row = self.one("## Deploy and release\n" + "A plain sentence about releases.\n" * 40)
        self.assertNotEqual(row["answer"], "skill")

    def test_every_row_has_one_plain_reason_and_evidence_inside_the_section(self):
        text = "Preamble.\n## Release\n" + "".join(f"{n}. Run step {n} and read what it prints.\n" for n in range(1, 10)) \
            + "## Safety\nNever delete user data.\n"
        rows = rs.analyse(text)
        for row in rows:
            with self.subTest(heading=row["heading"]):
                self.assertIn(row["answer"], rs.LABELS)
                self.assertEqual(row["answer_label"], rs.LABELS[row["answer"]])
                self.assertIsInstance(row["reason"], str)
                self.assertTrue(row["reason"].endswith("."))
                self.assertNotIn("\n", row["reason"])
                self.assertLessEqual(len(row["evidence"]), rs.MAX_EVIDENCE)
                for item in row["evidence"]:
                    self.assertTrue(row["start"] <= item["line"] <= row["end"])
                    self.assertTrue(item["text"])
                    self.assertLessEqual(len(item["text"]), rs.MAX_EVIDENCE_TEXT)

    def test_evidence_lines_point_at_the_real_lines(self):
        text = "x\n## Release\n" + "".join(f"{n}. Run step {n} and read what it prints.\n" for n in range(1, 10))
        row = rs.analyse(text)[1]
        all_lines = lines_of(text)
        for item in row["evidence"]:
            self.assertIn(item["text"][:20], all_lines[item["line"] - 1])

    def test_evidence_text_is_cleaned_of_control_and_direction_characters(self):
        row = self.one("## Safety\nNever \x1b[2Kdo \u202eevil\u202c this.\n")
        text = " ".join(item["text"] for item in row["evidence"])
        self.assertTrue(text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\u202e", text)

    def test_long_evidence_lines_are_cut(self):
        row = self.one("## Safety\nNever " + "x" * 500 + "\n")
        self.assertTrue(all(len(item["text"]) <= rs.MAX_EVIDENCE_TEXT for item in row["evidence"]))

    def test_reasons_never_blame_certify_or_use_fancy_dashes(self):
        samples = ["## Safety\nNever x.\n", "## Release\n" + "1. step here and now.\n" * 12,
                   "## Notes\n" + "A line of prose that says little at all.\n" * 12, "@a.md\n", "## E\n"]
        seen = set()
        for text in samples:
            for row in rs.analyse(text):
                seen.add(row["reason"])
        for reason in seen:
            self.assertNotRegex(reason, r"[—–]")
            self.assertNotRegex(reason, r"\b(safe|unsafe|dangerous|loaded|bad)\b")
            self.assertNotIn("'", reason)

    def test_the_same_text_gives_the_same_answers(self):
        text = "# A\n" + "1. one step\n" * 12 + "## B\nNever do that.\n"
        self.assertEqual(rs.analyse(text), rs.analyse(text))

    def test_token_and_line_counts_come_from_the_existing_estimator(self):
        from sneck import tokens
        text = "## A\n" + "word " * 100 + "\n"
        row = rs.analyse(text)[0]
        self.assertEqual(row["tokens"], tokens.count_tokens(rs.section_text(text, row))[0])
        self.assertEqual(row["lines"], 2)

    def test_many_sections_stay_fast(self):
        text = "".join(f"## Section {n}\n" + "1. step\n" * 4 for n in range(1500))
        self.assertEqual(len(rs.analyse(text)), 1500)


class DraftTests(unittest.TestCase):
    def test_names_are_valid_for_awkward_headings(self):
        headings = ["Deploy", "How to Release v2.1 (beta)!", "Café résumé", "日本語", "   ", "A" * 300, "---", "con",
                    "COM1", "1", "Set up: Docker & Compose", "ünïcödé-NAME", "a--b", "-lead-", "x" * 63 + " y"]
        for heading in headings:
            with self.subTest(heading=heading[:30]):
                name = rs.suggest_name(heading, 3)
                self.assertRegex(name, NAME_RE)
                self.assertLessEqual(len(name), 64)
                validate_skill_name(name)

    def test_the_name_follows_the_heading(self):
        self.assertEqual(rs.suggest_name("How to Release v2.1 (beta)!", 1), "how-to-release-v2-1-beta")
        self.assertEqual(rs.suggest_name("Café résumé", 1), "cafe-resume")

    def test_a_heading_with_no_usable_letters_gets_a_numbered_name(self):
        self.assertEqual(rs.suggest_name("日本語", 7), "moved-rules-7")
        self.assertEqual(rs.suggest_name("", 2), "moved-rules-2")

    def test_the_draft_has_a_use_when_description_that_asks_for_a_finish(self):
        text = "## Release steps\n1. Tag.\n2. Push.\n"
        section = rs.split_sections(text)[0]
        draft = rs.build_draft(text, section)
        self.assertTrue(draft["description"].startswith("Use when ..."))
        self.assertIn("finish", draft["description"].lower())
        self.assertNotIn("\n", draft["description"])
        self.assertLessEqual(len(draft["description"]), 1024)
        self.assertEqual(draft["name"], "release-steps")

    def test_the_body_is_the_section_text(self):
        text = "intro\n\n## Release steps\n1. Tag.\n2. Push.\n\n## Next\nx\n"
        section = rs.split_sections(text)[1]
        draft = rs.build_draft(text, section)
        self.assertEqual(draft["body"], "## Release steps\n1. Tag.\n2. Push.\n")

    def test_a_hostile_heading_cannot_break_the_description(self):
        for heading in ["x\ny: z", "a: b", "\x1b[31m red", "---", "{{ 7*7 }}", "Use when\rnow", "q" * 900]:
            with self.subTest(heading=heading[:20]):
                text = f"## {heading}\nbody\n" if "\n" not in heading and "\r" not in heading else f"## {heading.splitlines()[0]}\nbody\n"
                section = rs.split_sections(text)[0]
                draft = rs.build_draft(text, section)
                self.assertNotRegex(draft["description"], r"[\x00-\x1f\x7f]")
                self.assertLessEqual(len(draft["description"]), 1024)

    def test_the_drafted_document_passes_the_validator_without_errors(self):
        text = "## Release steps\n" + "".join(f"{n}. Do step {n}.\n" for n in range(1, 8))
        draft = rs.build_draft(text, rs.split_sections(text)[0])
        document = dump_frontmatter({"name": draft["name"], "description": draft["description"]}) + draft["body"]
        result = validate_text(document, draft["name"])
        self.assertEqual(result.errors, [])

    def test_the_pointer_is_one_plain_line_that_names_the_skill(self):
        pointer = rs.suggest_pointer("Release steps", "release-steps")
        self.assertEqual(pointer, "Release steps: use the release-steps skill.")
        self.assertNotIn("\n", rs.suggest_pointer("x\ny" * 90, "n"))
        self.assertLessEqual(len(rs.suggest_pointer("w " * 200, "name")), 160)

    def test_the_opening_text_has_a_pointer_that_does_not_use_an_empty_heading(self):
        self.assertTrue(rs.suggest_pointer("", "moved-rules-1").startswith("Opening text:"))

    def test_the_range_sentence(self):
        self.assertEqual(rs.range_sentence("~/project/CLAUDE.md", 40, 92),
                         "Lines 40-92 of ~/project/CLAUDE.md can go once the skill works.")
        self.assertEqual(rs.range_sentence("~/p/AGENTS.md", 5, 5),
                         "Line 5 of ~/p/AGENTS.md can go once the skill works.")


class DigestTests(unittest.TestCase):
    def test_digest_is_a_sha256_of_the_bytes(self):
        import hashlib
        self.assertEqual(rs.digest(b"abc"), hashlib.sha256(b"abc").hexdigest())
        self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", rs.digest(b"")))



class HostileTextTests(unittest.TestCase):
    def test_long_runs_of_blanks_and_marks_stay_fast(self):
        size = 250_000
        started = time.process_time()
        for text in ("# a" + " " * size + "b\n", "# a" + " #" * (size // 2) + "x\n", "# a " + "#" * size + "x\n",
                     "# " + "\t" * size + "#\n", "a\n" + "=" * size + "x\n", " " * size + "x\n"):
            self.assertEqual(len(rs.analyse(text)), 1, text[:10])
        self.assertLess(time.process_time() - started, 5)

    def test_a_file_of_headings_is_refused_before_it_is_analysed(self):
        with mock.patch.object(rs.tokens, "count_tokens", side_effect=AssertionError("analysed")):
            with self.assertRaises(rs.TooManySections):
                rs.analyse("#\n" * 130_000, 150)

    def test_closing_marks_are_dropped_only_after_a_blank(self):
        for line, wanted in (("# Deploy ##", "Deploy"), ("# C#", "C#"), ("# Use C# #", "Use C#"), ("## ##", ""),
                             ("#  Two  words  ", "Two  words"), ("# a#b ###  ", "a#b")):
            self.assertEqual(rs._find_headings([line], 0)[0]["text"], wanted, line)


if __name__ == "__main__":
    unittest.main()
