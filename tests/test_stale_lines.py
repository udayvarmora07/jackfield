"""Out-of-date instruction lines: the check, and the report the Needs attention page reads."""
from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from sneck import project_lines, stale_lines, tracking, webapp
from sneck.errors import StoreError
from sneck.store import Store


class _Project(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "app"
        self.root.mkdir(mode=0o700)

    def write(self, path, text="x"):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def stale(self, text, **options):
        facts = stale_lines.ProjectFacts(self.root, **options)
        rows = stale_lines.stale_references([{"layer": "project", "label": "AGENTS.md", "text": text}], facts)
        return [row["reference"] for row in rows]


class StaleLineTests(_Project):
    def test_missing_files_scripts_and_targets_are_found(self):
        self.write("docs/real.md")
        self.write("package.json", '{"scripts": {"test": "x"}}')
        self.write("Makefile", "VERSION := 1\nbuild test: docs\n\techo $(X): done\n")
        text = ("- Read `docs/real.md`, then `docs/gone.md`.\n- `npm test`, `npm run lint`, `make build`, `make ship`.\n"
                "- `python3 scripts/gone.py` and `gone.py`.\n")
        self.assertEqual(self.stale(text), ["docs/gone.md", "npm run lint", "make ship", "python3 scripts/gone.py", "gone.py"])

    def test_things_that_only_look_like_paths_are_left_out(self):
        self.write("src/a.py")
        spans = ("origin/main", "owner/repo", "text/html", "Asia/Kolkata", "4.2/5", "n/a", "@scope/package", "0.0.0.0/0",
                 "SKILL.md", "mcp.json", "kebab-case.ts", "../outside.md", "/etc/hosts", "yarn eslint", "bun run x.ts",
                 "npm install", "make -C sub all", "src/<name>.py", "node_modules/x/index.js", "src/YYYY-MM-DD.md")
        self.assertEqual(self.stale("".join(f"- Use `{span}` here.\n" for span in spans)), [])

    def test_lines_that_do_not_claim_the_file_exists_are_left_out(self):
        self.write("src/a.py")
        self.write(".gitignore", "# local\n/src/cache/\n*.log\n")
        self.write("src/.gitignore", "private\n")
        text = ("- Group by feature (e.g. `src/users.ts`).\n- `src/old.py` was removed.\n- Save the plan to `src/plan.md`.\n"
                "- Prefer `src/a.py`, not `src/helpers.py`.\n- Never commit `src/secret.key`.\n- Read `src/local.md` if it exists.\n"
                "- See `src/cache/x.json`, `src/run.log` and `src/private/k.txt`.\n")
        self.assertEqual(self.stale(text), [])
        self.assertEqual(self.stale("- The parser is `src/examples/gone.py`.\n"), ["src/examples/gone.py"])

    def test_a_path_or_script_in_a_subfolder_counts_as_present(self):
        self.write("web/src/ui/button.tsx")
        self.write("web/package.json", '{"scripts": {"verify": "x"}, "devDependencies": {"eslint": "9"}}')
        (self.root / "src").mkdir()
        self.assertEqual(self.stale("- `src/ui/button.tsx`, `src/ui/button`, `npm run verify`, `pnpm run eslint`.\n"), [])

    def test_unknown_facts_stay_silent(self):
        self.write("docs/a.md")
        self.write("package.json", "{broken")
        self.write("Makefile", "include more.mk\nbuild:\n")
        self.assertEqual(self.stale("- `npm run lint`, `make ship`.\n"), [])
        self.write("Makefile", "%.o: %.c\n")
        self.assertEqual(self.stale("- `make ship`.\n"), [])
        text = "- `docs/gone.md`.\n"
        self.assertEqual(self.stale(text), ["docs/gone.md"])
        self.assertEqual(self.stale(text, max_entries=1), [])

    def test_a_copy_of_the_same_instructions_is_reported_once(self):
        (self.root / "docs").mkdir()
        sources = [{"layer": "project", "label": name, "text": "`docs/gone.md`"} for name in ("CLAUDE.md", "AGENTS.md")]
        self.assertEqual(len(stale_lines.stale_references(sources, stale_lines.ProjectFacts(self.root))), 1)

    def test_nothing_is_read_when_no_line_needs_it(self):
        with mock.patch.object(os, "walk", side_effect=AssertionError("walked")):
            self.assertEqual(self.stale("- Be brief.\n- Use `git status`.\n"), [])

    def test_hostile_text_does_not_stall_the_check(self):
        (self.root / "docs").mkdir()
        self.write("Makefile", " " * 200_000 + "\n" + "a" * 50_000 + "$" * 50_000 + "\n")
        started = time.monotonic()
        self.stale("not " * 30_000 + "`docs/a`" * 5_000 + "\n" + "`make x` " * 5_000)
        self.assertLess(time.monotonic() - started, 10)


class ProjectReportTests(_Project):
    def setUp(self):
        super().setUp()
        self.store = Store(self.root.parent / "data")

    def track(self, *folders, showing=None):
        document = tracking.default_document()
        document["projects"] = {"folders": [str(folder) for folder in folders], "showing": showing}
        path = tracking.settings_path(self.store.data_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document), encoding="utf-8")

    def report(self):
        return webapp._doctor_response(self.store, {"scope": ["all"], "hygiene": ["1"], "lines": ["1"]})["hygiene"]["projects"]

    def test_each_tracked_project_is_reported_with_its_own_lines(self):
        self.write("docs/a.md")
        self.write("AGENTS.md", "- Read `docs/gone.md`.\n")
        plain = self.root.parent / "plain"
        plain.mkdir()
        self.track(self.root, plain, self.root.parent / "deleted")
        app, second, deleted = self.report()
        self.assertEqual((app["name"], app["status"], app["not_checked"]), ("app", "ok", None))
        self.assertEqual([(row["source"], row["line"], row["reference"]) for row in app["lines"]], [("AGENTS.md", 1, "docs/gone.md")])
        self.assertEqual((second["lines"], second["not_checked"]), ([], None))
        self.assertEqual((deleted["status"], deleted["lines"], deleted["not_checked"]), ("missing", [], None))

    def test_without_tracked_projects_there_is_nothing_to_report(self):
        self.track()
        self.assertEqual(self.report(), [])

    @unittest.skipIf(os.name == "nt", "needs symbolic links")
    def test_a_link_inside_names_the_real_file_and_one_outside_is_not_read(self):
        self.write("docs/a.md")
        self.write("AGENTS.md", "- Read `docs/gone.md`.\n")
        (self.root / "CLAUDE.md").symlink_to("AGENTS.md")
        self.track(self.root)
        self.assertEqual([row["source"] for row in self.report()[0]["lines"]], ["AGENTS.md"])
        secret = self.root.parent / "secret.md"
        secret.write_text("- Read `docs/secret-name.md`.\n", encoding="utf-8")
        (self.root / "CLAUDE.md").unlink()
        (self.root / "CLAUDE.md").symlink_to(secret)
        row = self.report()[0]
        self.assertNotIn("secret-name", json.dumps(row))
        self.assertIn("couldn’t all be read", row["not_checked"])

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "needs a folder this user cannot open")
    def test_a_folder_nobody_may_open_stops_neither_its_project_nor_the_others(self):
        other = self.root.parent / "other"
        other.mkdir()
        (other / "AGENTS.md").write_text("Run `npm run gone`.\n", encoding="utf-8")
        self.write("AGENTS.md", "- Read `locked/sub/a.py`.\n")
        self.track(self.root, other)
        for name, message in (("locked", "folders couldn’t be read"), (".claude", "couldn’t all be read")):
            with self.subTest(folder=name):
                folder = self.root / name
                folder.mkdir()
                folder.chmod(0)
                try:
                    locked, fine = self.report()
                finally:
                    folder.chmod(0o700)
                    folder.rmdir()
                self.assertEqual(locked["lines"], [])
                self.assertIn(message, locked["not_checked"])
                self.assertEqual([row["reference"] for row in fine["lines"]], ["npm run gone"])

    def test_all_projects_share_one_limit_and_say_when_it_is_reached(self):
        for name in ("one", "two"):
            base = self.root.parent / name
            (base / "docs").mkdir(parents=True)
            (base / "AGENTS.md").write_text("`docs/gone.md`", encoding="utf-8")
        self.track(self.root.parent / "one", self.root.parent / "two")
        with mock.patch.object(project_lines, "MAX_ENTRIES", 3):
            first, second = self.report()
        self.assertEqual((len(first["lines"]), first["not_checked"]), (1, None))
        self.assertEqual(second["lines"], [])
        self.assertIn("too many files", second["not_checked"])

    def test_the_web_query_is_checked(self):
        for bad in ({"scope": ["claude-code"], "hygiene": ["1"], "lines": ["1"]}, {"scope": ["all"], "lines": ["1"]},
                    {"scope": ["all"], "hygiene": ["1"], "lines": ["1"], "code": ["1"]},
                    {"scope": ["all"], "hygiene": ["1"], "lines": ["1"], "project": [str(self.root)]}):
            with self.subTest(bad), self.assertRaises(StoreError):
                webapp._doctor_response(self.store, bad)

    def test_the_check_changes_no_file(self):
        self.write("docs/a.md")
        self.write("AGENTS.md", "`docs/gone.md`")
        self.track(self.root)
        before = sorted((str(p), p.stat().st_mtime_ns) for p in self.root.rglob("*"))
        self.report()
        self.assertEqual(before, sorted((str(p), p.stat().st_mtime_ns) for p in self.root.rglob("*")))


if __name__ == "__main__":
    unittest.main()
