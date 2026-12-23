"""Fast paths of the hygiene report and name lookups answer exactly like the slow ones."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

from sneck import cli, context, doctor, hygiene, hygiene_base, loader, path_safety, scopes, validator, webapp
from sneck.atomic_io import STAGE_MARKER, TMP_MARKER, is_temporary_file, is_transaction_artifact
from sneck.content_memo import ContentMemo
from sneck.errors import StoreError
from sneck.store import Store


def _document(name: str, body: str, description: str = "Use when testing the fast paths") -> str:
    return f"---\nname: {name}\ndescription: {description}\n---\n{body}\n"


class _Home(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        env = patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                         SNECK_DATA=str(self.root / "data"))
        env.start()
        self.addCleanup(env.stop)
        self.store = Store()
        token = context.ACTIVE_STORE.set(self.store)
        self.addCleanup(context.ACTIVE_STORE.reset, token)

    def skill(self, folder: str, name: str, body: str = "# Steps\nCheck it.", **fields) -> Path:
        path = self.home / folder / "skills" / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "SKILL.md").write_text(_document(name, body, **fields), encoding="utf-8")
        return path

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--no-color", *args])
        return code, out.getvalue(), err.getvalue()


class ReferenceCheckTests(_Home):
    BODY = "\n".join((
        "[a](references/here.md) [b](references/gone.md) [c](../outside.md) [d](references/here.md.)",
        "[e](%2e%2e/outside.md) [f](/etc/hosts) [g](references/../references/here.md) [h](https://x.y/z)",
        "[i](file:///tmp/x) [j](references/link-in.md) [k](references/link-out.md) [l](loop/x.md) [m](.)",
        "[n](references/here.md/child) [o](a\x00b) [p](#top) [q](references/dangling.md) [r](references/link-out.md.)",
        "Read references/here.md and scripts/none.py and assets/../../outside.md.",
    ))

    def build(self) -> Path:
        path = self.skill(".claude", "refs", self.BODY)
        (path / "references").mkdir()
        (path / "references" / "here.md").write_text("x")
        (path.parent / "outside.md").write_text("x")
        try:
            (path / "references" / "link-in.md").symlink_to("here.md")
            (path / "references" / "link-out.md").symlink_to(path.parent / "outside.md")
            (path / "references" / "dangling.md").symlink_to("nowhere.md")
            (path / "loop").symlink_to("loop")
        except OSError as exc:  # Windows without the symlink privilege
            self.skipTest(str(exc))
        return path

    def test_the_quick_disk_check_agrees_with_a_full_resolve(self):
        path = self.build()
        quick = validator.validate_skill("refs", path).issues
        with patch.object(validator, "_plain_candidate_state", return_value=None):
            full = validator.validate_skill("refs", path).issues
        self.assertEqual(quick, full)
        text = "\n".join(issue.message for issue in quick)
        self.assertIn("'references/gone.md' does not exist", text)
        self.assertIn("'../outside.md' escapes", text)
        self.assertIn("'references/link-out.md' escapes", text)
        if os.name == "posix":  # Windows drops a trailing dot, so there it names the link itself
            self.assertIn("'references/link-out.md.' does not exist", text)
        self.assertNotIn("'references/here.md'", text)
        self.assertNotIn("'references/link-in.md'", text)

    def test_reused_text_checks_equal_a_fresh_validation(self):
        path = self.build()
        for _ in range(2):
            self.assertEqual(validator.validate_skill_issues("refs", path),
                             validator.validate_skill("refs", path).issues)

    def test_a_deleted_reference_is_seen_although_the_text_did_not_change(self):
        path = self.skill(".claude", "live", "[a](references/here.md)")
        (path / "references").mkdir()
        target = path / "references" / "here.md"
        target.write_text("x")
        self.assertFalse(any("here.md" in i.message for i in validator.validate_skill_issues("live", path)))
        target.unlink()
        self.assertTrue(any("does not exist" in i.message for i in validator.validate_skill_issues("live", path)))

    def test_an_edit_is_never_answered_from_the_old_text(self):
        path = self.skill(".claude", "edited", "text")
        validator.validate_skill_issues("edited", path)
        stat = (path / "SKILL.md").stat()
        (path / "SKILL.md").write_text(_document("edited", "").replace("name: edited", "name: Edited"), encoding="utf-8")
        os.utime(path / "SKILL.md", ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(validator.validate_skill_issues("edited", path),
                         validator.validate_skill("edited", path).issues)

    def test_missing_unreadable_and_malformed_documents_match(self):
        empty = self.home / "empty"
        empty.mkdir()
        binary = self.skill(".claude", "binary")
        (binary / "SKILL.md").write_bytes(b"\xff\xfe\x00")
        broken = self.skill(".claude", "broken")
        (broken / "SKILL.md").write_text("---\nname: [unclosed\n---\n[a](gone.md)\n")
        for path in (empty, binary, broken):
            with self.subTest(path=path.name):
                self.assertEqual(validator.validate_skill_issues(path.name, path),
                                 validator.validate_skill(path.name, path).issues)


class ContentMemoTests(unittest.TestCase):
    def test_it_is_bounded_and_keeps_the_most_recent(self):
        memo, calls = ContentMemo(2), []
        for text in ("a", "b", "a", "c", "a", "b"):
            memo.get(text, lambda text=text: calls.append(text) or text)
        self.assertEqual(calls, ["a", "b", "c", "b"])
        self.assertEqual(len(memo), 2)

    def test_extra_keys_and_lone_surrogates_are_separate(self):
        memo = ContentMemo(8)
        self.assertEqual([memo.get("\ud800", lambda: 1, "x"), memo.get("\ud800", lambda: 2, "y")], [1, 2])


class SimilarSkillTests(unittest.TestCase):
    @staticmethod
    def row(name, scope, body="# Steps\nOne", description="Use when formatting markdown tables neatly"):
        return {"name": name, "scope": scope, "path": f"/nowhere/{scope}/{name}",
                "description": description, "body": body}

    def test_copies_of_one_skill_do_not_use_the_pair_budget(self):
        rows = [self.row("format-tables", scope) for scope in "abcdefgh"]
        rows += [self.row("format-table", "a", body="# Steps\nTwo")]
        result = hygiene.near_duplicate_candidates(rows, max_pairs=1)
        self.assertFalse(result["candidate_pairs_truncated"])
        self.assertEqual(result["candidate_pairs_scored"], 1)
        self.assertEqual(len(result["candidates"]), 8)

    def test_different_copies_of_one_name_are_not_similar_skills(self):
        rows = [self.row("format-tables", "a"), self.row("format-tables", "b", body="# Other\nTwo")]
        self.assertEqual(hygiene.near_duplicate_candidates(rows)["candidates"], [])

    def test_a_repeated_library_returns_the_same_answer_without_sharing_it(self):
        rows = [self.row("format-tables", "a"), self.row("format-table", "a", body="# Steps\nTwo")]
        first = hygiene.near_duplicate_candidates(rows)
        first["candidates"][0]["similarity"] = -1
        self.assertGreater(hygiene.near_duplicate_candidates(rows)["candidates"][0]["similarity"], 0)

    def test_the_pair_limit_is_part_of_the_reuse_key(self):
        rows = [self.row(f"format-tables-{index}", "a", body=str(index)) for index in range(6)]
        self.assertFalse(hygiene.near_duplicate_candidates(rows)["candidate_pairs_truncated"])
        self.assertTrue(hygiene.near_duplicate_candidates(rows, max_pairs=2)["candidate_pairs_truncated"])


class HintsTests(_Home):
    def setUp(self):
        super().setUp()
        self.skill(".claude", "format-tables", "# Steps\nOne", description="Use when formatting markdown tables neatly")
        self.skill(".claude", "format-table", "# Steps\nTwo", description="Use when formatting markdown tables neatly")
        self.skill(".agents", "only-shared")

    def test_hints_equal_the_same_parts_of_the_full_report(self):
        full = doctor.doctor_report(self.store, "all", hygiene=True)["hygiene"]
        hints = doctor.hygiene_hints_report(self.store, "all")["hygiene"]
        near = [f for f in full["findings"] if f["category"] == "near-duplicate"]
        self.assertTrue(near)
        self.assertEqual(json.dumps(hints["findings"]), json.dumps(near))
        self.assertEqual(hints["claude_listing"], full["claude_listing"])

    def test_hints_validate_no_document(self):
        with patch.object(validator, "validate_skill_issues") as validate:
            doctor.hygiene_hints_report(self.store, "all")
        validate.assert_not_called()

    def test_hints_work_on_an_empty_library(self):
        for folder in (".claude", ".agents"):
            for document in (self.home / folder).rglob("SKILL.md"):
                document.unlink()
        self.assertEqual(doctor.hygiene_hints_report(self.store, "all")["hygiene"]["findings"], [])

    def test_the_web_query_is_checked(self):
        ask = lambda **qs: webapp._doctor_response(self.store, {k: [v] for k, v in qs.items()})  # noqa: E731
        self.assertEqual(ask(scope="all", hygiene="1", hints="1")["hygiene"]["view"], "hints")
        for bad in ({"hints": "1"}, {"hints": "1", "hygiene": "1", "project": "/tmp"},
                    {"hints": "1", "hygiene": "1", "scope": "nope"}):
            with self.subTest(bad=bad), self.assertRaises(StoreError):
                ask(**bad)

    def test_a_full_similar_skills_search_does_not_hide_what_claude_cannot_see(self):
        with patch.object(hygiene, "MAX_NEAR_RESULTS", 1), \
             patch.object(hygiene.near_duplicate_candidates, "__kwdefaults__", {"max_pairs": 1, "max_results": 1}):
            for index in range(4):
                self.skill(".claude", f"format-tables-{index}", str(index),
                           description="Use when formatting markdown tables neatly")
            report = doctor.doctor_report(self.store, "all", hygiene=True)["hygiene"]
        self.assertTrue(any(row["section"] == "near-duplicate" for row in report["degraded"]))
        self.assertEqual(report["agents_bridge"]["state"], "observed")
        self.assertEqual([row["name"] for row in report["agents_bridge"]["missing"]], ["only-shared"])


class PresenceTests(_Home):
    def setUp(self):
        super().setUp()
        self.skill(".claude", "alpha")
        self.skill(".agents", "alpha")
        disabled = self.skill(".agents", "off")
        (disabled / "SKILL.md").rename(disabled / "SKILL.md.disabled")
        (self.home / ".agents" / "skills" / "no-document").mkdir()
        (self.home / ".agents" / "skills" / ".system").mkdir()
        self.skill(".codex", "beta")

    def test_counts_match_a_full_scan(self):
        full = {row["id"]: row["count"] for row in scopes.list_scopes()}
        with patch.object(scopes, "scan_global", side_effect=AssertionError), \
             patch.object(loader, "load_skill", side_effect=AssertionError("read a document")):
            rows = scopes.list_scopes(counts_only=True)
        self.assertEqual({row["id"]: row["count"] for row in rows}, full)
        self.assertTrue(all("tokens" not in row for row in rows))

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "needs POSIX permissions")
    def test_a_locked_skill_folder_still_counts(self):
        locked = self.home / ".claude" / "skills" / "alpha"
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        self.test_counts_match_a_full_scan()

    def test_find_skill_picks_the_scope_a_merged_list_would(self):
        for name in ("alpha", "off", "beta"):
            expected = next(row["scope"] for row in scopes.list_all() if row["name"] == name)
            self.assertEqual(scopes.find_skill(name)["scope"], expected)
        self.assertEqual(scopes.scopes_holding("no-document"), [])

    def test_a_library_miss_names_the_agent_that_has_the_skill(self):
        code, _out, err = self.run_cli("view", "alpha")
        self.assertEqual(code, 1)
        self.assertIn("it is in agents, claude-code (add --scope agents)", err)
        self.assertEqual(self.run_cli("view", "alpha", "--scope", "agents")[0], 0)
        code, _out, err = self.run_cli("disable", "alpha")
        self.assertEqual(code, 1)
        self.assertIn("sneck webui", err)

    def test_other_misses_keep_their_message(self):
        self.assertNotIn("it is in", self.run_cli("view", "missing")[2])
        self.assertNotIn("it is in", self.run_cli("restore", "alpha")[2])

    def test_validate_all_on_an_empty_library_does_not_suggest_itself(self):
        self.store.init_db()
        self.store.skills_dir.mkdir(parents=True, exist_ok=True)
        code, _out, err = self.run_cli("validate", "--all")
        self.assertEqual(code, 1)
        self.assertIn("--path DIR", err)
        self.assertNotIn("--all", err)


class SharedWorkTests(_Home):
    def test_a_remembered_path_equals_the_full_lookup(self):
        folder = self.skill(".agents", "real")
        plain = str(folder)
        paths = [plain, plain + "/", plain + "/../real", "/" + plain, str(folder / "absent"), "~", "relative", "/", ""]
        try:
            (folder.parent / "link").symlink_to(folder, target_is_directory=True)
            (self.root / "other").symlink_to(folder.parent, target_is_directory=True)
            (folder.parent / "loop").symlink_to(folder.parent / "loop")
        except OSError:
            self.skipTest("symlinks are not available")
        paths += [str(folder.parent / "link"), str(self.root / "other/real"), str(self.root / "other/link"),
                  str(folder.parent / "loop"), str(folder.parent / "loop/below")]
        token = hygiene_base.RESOLVED_IDENTITIES.set({})
        self.addCleanup(hygiene_base.RESOLVED_IDENTITIES.reset, token)
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(hygiene_base._resolve_identity(path), hygiene_base.memoized_identity(path))

    def test_a_very_deep_path_does_not_exhaust_the_stack(self):
        token = hygiene_base.RESOLVED_IDENTITIES.set({})
        self.addCleanup(hygiene_base.RESOLVED_IDENTITIES.reset, token)
        for depth in (60, 70, 1500):
            path = str(self.root) + "/a" * depth
            with self.subTest(depth=depth):
                self.assertEqual(hygiene_base._resolve_identity(path), hygiene_base.memoized_identity(path))

    def test_instructions_are_normalized_once_and_again_after_an_edit(self):
        body = "# Steps for the reuse test\n\nCheck it.\n"
        self.skill(".agents", "first", body)
        self.skill(".agents", "second", body + "  \n")

        def duplicates():
            report = doctor.hygiene_evidence(self.store, "agents")
            return [sorted(row["name"] for row in item["instances"]) for item in report["findings"]
                    if item["category"] == "exact-instruction-duplicate"]

        self.assertEqual([["first", "second"]], duplicates())
        with patch.object(hygiene, "normalize_instruction_body",
                          wraps=hygiene.normalize_instruction_body) as normalize:
            self.assertEqual([["first", "second"]], duplicates())
            normalize.assert_not_called()
            document = self.home / ".agents/skills/second/SKILL.md"
            document.write_text(_document("second", "# Something else\n"), encoding="utf-8")
            self.assertEqual([], duplicates())
            self.assertEqual(1, normalize.call_count)

    def _scans_of(self, scope_id):
        real, seen = scopes.scan_scope, []

        def counting(scope, **options):
            seen.append(scope)
            return real(scope, **options)

        with patch.object(scopes, "scan_scope", side_effect=counting):
            report = doctor.doctor_report(self.store, "all", hygiene=True)
        return seen.count(scope_id), report

    def test_the_full_report_reads_a_clean_scope_once(self):
        self.skill(".agents", "same")
        self.skill(".claude", "same")
        scans, report = self._scans_of("agents")
        self.assertEqual(1, scans)
        plain = doctor.doctor_report(self.store, "all")
        self.assertEqual(plain["scopes"], report["scopes"])
        self.assertEqual(plain["duplicates"], report["duplicates"])
        self.assertEqual(["same"], [row["name"] for row in report["duplicates"]])

    def test_a_scope_read_with_problems_is_read_again(self):
        self.skill(".agents", "same")
        real = scopes.scan_agent_root

        def troubled(scope, **options):
            if options.get("collector") is not None and scope.id == "agents":
                options["collector"].append({"section": "scope-scan", "reason": "candidate could not be inspected"})
                return []
            return real(scope, **options)

        with patch.object(scopes, "scan_agent_root", side_effect=troubled):
            scans, report = self._scans_of("agents")
        self.assertEqual(2, scans)
        self.assertEqual([1], [row["count"] for row in report["scopes"] if row["id"] == "agents"])


class ContainmentSpellingTests(unittest.TestCase):
    """``parts_below`` gives ``pathlib``'s answer without rebuilding every parent."""

    TARGETS = ("/a", "/a/b", "/a/b/c", "/ab", "/ab/c", "/A/b", "//a/b", "/", "a", "a/b", ".", "/a/../b", "/a/b c",
               "/a/b\n", "/a/\udcff")
    ROOTS = ("/a", "/a/b", "/", "//a", ".", "a", "/a/b/c/d", "/a/b c")

    def test_every_pair_matches_pathlib(self):
        for root in map(Path, self.ROOTS):
            for target in map(Path, self.TARGETS):
                with self.subTest(target=str(target), root=str(root)):
                    expected = target.relative_to(root).parts if target.is_relative_to(root) else None
                    self.assertEqual(expected, path_safety.parts_below(target, root))

    def test_a_platform_that_ignores_case_keeps_the_pathlib_rule(self):
        target, root = PureWindowsPath("C:/Skills/Demo/x"), PureWindowsPath("c:/skills")
        with patch.object(path_safety.os, "name", "nt"):
            self.assertEqual(("Demo", "x"), path_safety.parts_below(target, root))
            self.assertIsNone(path_safety.parts_below(target, PureWindowsPath("c:/skill")))


def _link(case: unittest.TestCase, link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:  # Windows without the symlink privilege
        case.skipTest(f"symlinks are not available: {exc}")


class LinkedSkillScanTests(_Home):
    def scan(self) -> list[dict]:
        scope = next(scope for scope in scopes.known_scopes() if scope.id == "claude-code")
        return scopes.scan_agent_root(scope, link_roots=scopes.peer_link_roots(scope))

    def test_many_linked_skills_do_not_rebuild_parent_paths(self):
        (self.home / ".claude" / "skills").mkdir(parents=True)
        for number in range(12):
            target = self.skill(".agents", f"skill-{number}")
            _link(self, self.home / ".claude" / "skills" / target.name, target)
        checks = []
        real = Path.is_relative_to

        def counted(path, *other):
            checks.append(path)
            return real(path, *other)

        with patch.object(Path, "is_relative_to", counted):
            rows = self.scan()
        self.assertEqual(12, sum(1 for row in rows if row.get("link_followed")))
        if os.name == "posix":
            self.assertLess(len(checks), 12)

    def test_a_folder_whose_name_starts_like_a_managed_one_is_not_followed(self):
        real = self.skill(".agents", "real")
        lookalike = self.home / ".agents" / "skills-private" / "demo"
        lookalike.mkdir(parents=True)
        (lookalike / "SKILL.md").write_text(_document("demo", "secret body"), encoding="utf-8")
        (self.home / ".claude" / "skills").mkdir(parents=True)
        _link(self, self.home / ".claude" / "skills" / "allowed", real)
        _link(self, self.home / ".claude" / "skills" / "demo", lookalike)
        good, bad = self.scan()
        self.assertTrue(good["link_followed"])
        self.assertFalse(bad.get("link_followed"))
        self.assertTrue(bad["malformed"])
        self.assertNotIn("secret body", json.dumps(bad))


class LeftoverFileTests(_Home):
    STAGE, TMP = f".demo{STAGE_MARKER}", f".demo{TMP_MARKER}"

    def test_leftovers_are_found_as_before(self):
        data = self.store.data_dir
        self.store.create("demo", "Use when testing leftovers")
        outside = self.root / "outside"
        outside.mkdir()
        trashed = data / "trash" / "demo-2026-12-12_00-00-00Z"
        folders = (data, data / "skills" / "demo" / "refs", data / "trash", trashed, trashed / "deep",
                   data / "trash" / "kept" / "x", data / "skills" / "trash" / "demo-2026-12-12_00-00-00Z", outside)
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / self.STAGE).mkdir()
            (folder / self.TMP).write_text("x", encoding="utf-8")
        _link(self, data / "skills" / "demo" / "linked", outside)
        _link(self, data / "skills" / "demo" / f".gone{TMP_MARKER}", outside / "nothing")

        def expected(matches):
            found = (path.relative_to(data) for path in data.rglob("*") if matches(path.name))
            return sorted(str(path) for path in found if path.parts[:2] != ("trash", trashed.name))

        report = self.store.doctor()
        self.assertEqual(expected(is_transaction_artifact), report["transaction_artifacts"])
        self.assertEqual(expected(is_temporary_file), report["temporary_files"])
        self.assertEqual(5, len(report["transaction_artifacts"]))
        self.assertEqual(11, len(report["temporary_files"]))

    def test_the_check_does_not_build_a_path_for_every_file(self):
        self.store.create("demo", "Use when testing leftovers")
        refs = self.store.data_dir / "skills" / "demo" / "refs"
        refs.mkdir()
        for number in range(60):
            (refs / f"{number}.md").write_text("x", encoding="utf-8")
        calls = []
        real = Path.relative_to

        def counted(path, *other, **options):
            calls.append(path)
            return real(path, *other, **options)

        with patch.object(Path, "relative_to", counted):
            self.store.doctor()
        self.assertLess(len(calls), 60)


if __name__ == "__main__":
    unittest.main()
