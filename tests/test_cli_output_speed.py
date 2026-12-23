"""The fast output paths print exactly what the plain ones did."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import os
import sys
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

from sneck import cli_output


def _plain_sanitize(text: str) -> str:
    return "".join(
        "?" if ord(c) <= 0x1F or 0x7F <= ord(c) <= 0x9F or c in "\u2028\u2029"
        or unicodedata.category(c) in ("Cf", "Cs") else c for c in text)


class SanitizeTests(unittest.TestCase):
    def test_every_character_is_treated_as_before(self):
        for start in range(0, sys.maxunicode + 1, 4096):
            block = [chr(code) for code in range(start, min(start + 4096, sys.maxunicode + 1))]
            self.assertEqual([cli_output.sanitize_text(c) for c in block], [_plain_sanitize(c) for c in block])

    def test_a_text_subclass_cannot_vouch_for_itself(self):
        class Hostile(str):
            def isprintable(self):
                return True

        self.assertEqual(cli_output.sanitize_text(Hostile("ok\x1b[2Kfake")), "ok?[2Kfake")

    def test_a_long_text_is_cut_as_before_without_cleaning_the_rest(self):
        text = "a\u202eb\x1b[2K\n" + "word \u2014 " * 400
        for limit in (1, 3, 4, 8, 45, len(text) - 1, len(text), len(text) + 1):
            whole = _plain_sanitize(text)
            self.assertEqual(cli_output.truncate(text, limit),
                             whole if len(whole) <= limit else whole[: limit - 3] + "...")
        with mock.patch.object(cli_output, "sanitize_text", wraps=cli_output.sanitize_text) as clean:
            cli_output.truncate(text, 45)
        self.assertEqual([42], [len(call.args[0]) for call in clean.call_args_list])

    def test_home_is_shortened_only_as_a_whole_folder(self):
        home = os.path.join(os.sep, "home", "user")
        with mock.patch.object(cli_output, "home_dir", return_value=Path(home)):
            self.assertEqual(cli_output.home_display(f"in {home}{os.sep}x"), f"in ~{os.sep}x")
            self.assertEqual(cli_output.home_display(home + "2"), home + "2")
            self.assertEqual(cli_output.home_display(Path(home)), "~")
            self.assertEqual(cli_output.home_display("no folder"), "no folder")


if __name__ == "__main__":
    unittest.main()
