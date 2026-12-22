"""Freshness and JSON-shape pins for the warm read endpoints.

Each endpoint is checked against an authoritative scan performed after the
document/token caches are cleared, and repeated unchanged requests must produce
byte-identical JSON.  Edits between requests cover same-size same-mtime body
writes (content-hash freshness), store edits, mirrored copies, additions,
renames and deletions.
"""

from __future__ import annotations

import datetime
import hashlib
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from skillsmgr import __version__, catalog, clock, context, document_cache, inventory, scopes, tokens
from skillsmgr.cli_output import home_display
from skillsmgr.frontmatter import parse_frontmatter
from skillsmgr.store import Store
from skillsmgr.webapp import WebAppServer


class _FrozenClock:
    moment = "2026-12-20T12:00:00"

    def __enter__(self):
        class Frozen(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.datetime.fromisoformat(_FrozenClock.moment).replace(tzinfo=tz)

        self._patch = mock.patch.object(clock, "datetime", Frozen)
        self._patch.start()
        return self

    def __exit__(self, *exc):
        self._patch.stop()


class WarmEndpointCharacterization(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="sneck-warm-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.home = self.base / "home"
        self.data = self.base / "data"
        self.home.mkdir()
        self.data.mkdir()
        self._cwd = os.getcwd()
        self.addCleanup(os.chdir, self._cwd)
        os.chdir(self.base)
        env = mock.patch.dict(os.environ, {
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "SNECK_DATA": str(self.data),
            "JACKFIELD_DATA": "",
            "SKILLS_MANAGER_DATA": "",
        })
        env.start()
        self.addCleanup(env.stop)
        self.clock = _FrozenClock()
        self.clock.__enter__()
        self.addCleanup(self.clock.__exit__)
        context.set_active_store(None)
        self.addCleanup(context.set_active_store, None)
        self.store = Store(data_dir=self.data / "sneck")
        self.store.init_db()
        context.set_active_store(self.store)
        document_cache.clear_document_cache()
        tokens.clear_token_cache()
        self.addCleanup(document_cache.clear_document_cache)
        self.addCleanup(tokens.clear_token_cache)

        self.store.create("alpha", "Alpha description", body="old body words\n")
        self.store.create("beta", "Beta description", body="beta body\n")
        self.mirror("alpha", ".claude/skills")
        self.mirror("beta", ".claude/skills")
        self.mirror("alpha", ".codex/skills")
        self.server = WebAppServer(self.store, host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def mirror(self, name: str, folder: str) -> Path:
        destination = self.home / folder / name
        shutil.copytree(self.store.skills_dir / name, destination)
        return destination

    def get(self, path: str) -> tuple[int, bytes, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=30)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            connection.close()

    def get_json(self, path: str):
        status, body, headers = self.get(path)
        self.assertEqual(status, 200, body[:300])
        return json.loads(body), headers

    def snapshot(self) -> dict:
        scopes_value, _ = self.get_json("/api/scopes")
        skills_value, skills_headers = self.get_json("/api/skills?scope=all&body=0")
        stats_value, _ = self.get_json("/api/stats")
        self.assertEqual(skills_headers["X-Total-Count"], str(len(skills_value)))
        return {"scopes": scopes_value, "skills": skills_value, "stats": stats_value}

    def fresh_expected(self) -> dict:
        # Clear process caches so the oracle reads every current document from disk.
        document_cache.clear_document_cache()
        tokens.clear_token_cache()
        expected_scopes = scopes.list_scopes()
        document_cache.clear_document_cache()
        tokens.clear_token_cache()
        expected_skills = scopes.rows_for_scope("all")
        catalog.enrich_rows(expected_skills, data_dir=self.store.data_dir)
        for row in expected_skills:
            for key in ("body", "portable_frontmatter", "frontmatter_extensions"):
                row.pop(key, None)
        document_cache.clear_document_cache()
        tokens.clear_token_cache()
        expected_stats = self.store.stats()
        expected_stats.update(inventory.stats_summary("claude"))
        expected_stats["about"] = {
            "version": __version__,
            "data_dir": home_display(str(self.store.data_dir)),
        }
        return {
            "scopes": expected_scopes,
            "skills": expected_skills,
            "stats": expected_stats,
        }

    def assert_matches_fresh(self) -> dict:
        snapshot = self.snapshot()
        self.assertEqual(snapshot, self.fresh_expected())
        return snapshot

    @staticmethod
    def rows_by_key(skills: list[dict]) -> dict[tuple[str, str], dict]:
        return {(row["scope"], row["name"]): row for row in skills}

    @staticmethod
    def scope_rows(summary: list[dict]) -> dict[str, dict]:
        return {row["id"]: row for row in summary}

    def test_unchanged_requests_pin_json_and_match_fresh_scans(self):
        first_raw = {
            path: self.get(path)[1]
            for path in ("/api/scopes", "/api/skills?scope=all&body=0", "/api/stats")
        }
        second_raw = {
            path: self.get(path)[1]
            for path in ("/api/scopes", "/api/skills?scope=all&body=0", "/api/stats")
        }
        self.assertEqual(first_raw, second_raw, "unchanged reads must be byte-stable")
        snapshot = self.assert_matches_fresh()

        scopes_by_id = self.scope_rows(snapshot["scopes"])
        self.assertEqual(scopes_by_id["global"]["count"], 2)
        self.assertEqual(scopes_by_id["claude-code"]["count"], 2)
        self.assertEqual(scopes_by_id["codex"]["count"], 1)
        self.assertEqual(snapshot["stats"]["total"], 2)
        self.assertEqual(snapshot["stats"]["active"], 2)
        self.assertEqual(snapshot["stats"]["all_total"], 5)
        expected_size = sum(
            path.stat().st_size for path in self.store.skills_dir.rglob("*") if path.is_file()
        )
        self.assertEqual(snapshot["stats"]["size_bytes"], expected_size)

        rows = self.rows_by_key(snapshot["skills"])
        self.assertEqual(
            set(rows),
            {
                ("global", "alpha"), ("global", "beta"),
                ("claude-code", "alpha"), ("claude-code", "beta"),
                ("codex", "alpha"),
            },
        )
        alpha_path = self.store.skills_dir / "alpha" / "SKILL.md"
        alpha_text = alpha_path.read_text(encoding="utf-8")
        global_alpha = rows[("global", "alpha")]
        self.assertEqual(global_alpha["content_hash"], hashlib.sha256(alpha_text.encode()).hexdigest())
        self.assertEqual(global_alpha["description"], "Alpha description")
        self.assertEqual(global_alpha["tokens"], tokens.estimate(alpha_text)["tokens"])
        for row in snapshot["skills"]:
            self.assertNotIn("body", row)
            self.assertNotIn("portable_frontmatter", row)
            self.assertNotIn("frontmatter_extensions", row)
        # The canonical sum of scope tokens is the merged summary's token total.
        self.assertEqual(
            sum(row["tokens"] for row in snapshot["scopes"]),
            sum(row["tokens"] for row in snapshot["skills"]),
        )

    def test_same_size_same_mtime_body_edit_and_store_edit_are_reobserved(self):
        before = self.assert_matches_fresh()
        before_row = self.rows_by_key(before["skills"])[("global", "alpha")]

        sample = self.store.skills_dir / "alpha" / "SKILL.md"
        text = sample.read_text(encoding="utf-8")
        _frontmatter, body = parse_frontmatter(text)
        self.assertEqual(body, "old body words\n")
        new_body = " ".join(["w"] * (len(body) // 2))
        new_body = new_body[: len(body) - 2].ljust(len(body) - 2, "w") + "!\n"
        self.assertEqual(len(new_body), len(body))
        new_text = text[: len(text) - len(body)] + new_body
        old_stat = sample.stat()
        sample.write_bytes(new_text.encode("utf-8"))
        os.utime(sample, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
        after_stat = sample.stat()
        self.assertEqual(after_stat.st_size, old_stat.st_size)
        self.assertEqual(after_stat.st_mtime_ns, old_stat.st_mtime_ns)

        edited = self.assert_matches_fresh()
        row = self.rows_by_key(edited["skills"])[("global", "alpha")]
        self.assertEqual(row["content_hash"], hashlib.sha256(new_text.encode()).hexdigest())
        self.assertNotEqual(row["content_hash"], before_row["content_hash"])
        self.assertEqual(row["tokens"], tokens.estimate(new_text)["tokens"])
        self.assertNotEqual(row["tokens"], before_row["tokens"])

        self.store.edit("alpha", description="Alpha edited", body="edited body by store\n")
        edited_store = self.assert_matches_fresh()
        new_disk = sample.read_text(encoding="utf-8")
        global_row = self.rows_by_key(edited_store["skills"])[("global", "alpha")]
        self.assertEqual(global_row["description"], "Alpha edited")
        self.assertEqual(global_row["content_hash"], hashlib.sha256(new_disk.encode()).hexdigest())
        self.assertEqual(global_row["tokens"], tokens.estimate(new_disk)["tokens"])
        self.assertEqual(
            self.scope_rows(edited_store["scopes"])["global"]["tokens"],
            sum(
                row["tokens"]
                for row in edited_store["skills"]
                if row["scope"] == "global"
            ),
        )

    def test_mirror_edits_add_rename_delete_and_global_edits_are_reobserved(self):
        initial = self.assert_matches_fresh()
        initial_total = initial["stats"]["all_total"]

        # Change one mirrored copy on disk.
        mirror_path = self.home / ".claude" / "skills" / "alpha" / "SKILL.md"
        mirror_text = mirror_path.read_text(encoding="utf-8").replace(
            "description: Alpha description", "description: Mirrored Alpha edited"
        ).replace("old body words", "mirror body words")
        mirror_path.write_text(mirror_text, encoding="utf-8")
        mirrored = self.assert_matches_fresh()
        mirror_row = self.rows_by_key(mirrored["skills"])[("claude-code", "alpha")]
        self.assertEqual(mirror_row["description"], "Mirrored Alpha edited")
        self.assertEqual(
            mirror_row["content_hash"], hashlib.sha256(mirror_text.encode()).hexdigest()
        )
        self.assertEqual(
            self.rows_by_key(mirrored["skills"])[("global", "alpha")]["content_hash"],
            self.rows_by_key(initial["skills"])[("global", "alpha")]["content_hash"],
        )

        # Add a skill directly in an agent scope (no index row involved).
        added_dir = self.home / ".claude" / "skills" / "added"
        added_dir.mkdir()
        added_text = "---\nname: added\ndescription: Added in mirror\n---\nadded body\n"
        (added_dir / "SKILL.md").write_text(added_text, encoding="utf-8")
        added = self.assert_matches_fresh()
        self.assertIn(("claude-code", "added"), self.rows_by_key(added["skills"]))
        self.assertEqual(self.scope_rows(added["scopes"])["claude-code"]["count"], 3)
        self.assertEqual(added["stats"]["all_total"], initial_total + 1)

        # Rename that mirrored folder and its frontmatter name.
        renamed_dir = self.home / ".claude" / "skills" / "added-renamed"
        added_dir.rename(renamed_dir)
        renamed_text = added_text.replace("name: added", "name: added-renamed")
        (renamed_dir / "SKILL.md").write_text(renamed_text, encoding="utf-8")
        renamed = self.assert_matches_fresh()
        rows = self.rows_by_key(renamed["skills"])
        self.assertNotIn(("claude-code", "added"), rows)
        self.assertIn(("claude-code", "added-renamed"), rows)
        self.assertEqual(
            rows[("claude-code", "added-renamed")]["content_hash"],
            hashlib.sha256(renamed_text.encode()).hexdigest(),
        )
        self.assertEqual(renamed["stats"]["all_total"], initial_total + 1)

        # Delete a mirrored copy: its scope survives with zero rows.
        shutil.rmtree(self.home / ".codex" / "skills" / "alpha")
        deleted_mirror = self.assert_matches_fresh()
        self.assertNotIn(("codex", "alpha"), self.rows_by_key(deleted_mirror["skills"]))
        self.assertEqual(self.scope_rows(deleted_mirror["scopes"])["codex"]["count"], 0)
        self.assertEqual(deleted_mirror["stats"]["all_total"], initial_total)

        # Rename a global skill on disk and resync the index: the new path key
        # must be parsed, not served from the old folder's cache entry.
        old_dir = self.store.skills_dir / "alpha"
        new_dir = self.store.skills_dir / "alpha-renamed"
        global_text = (old_dir / "SKILL.md").read_text(encoding="utf-8").replace(
            "name: alpha", "name: alpha-renamed"
        )
        (old_dir / "SKILL.md").write_text(global_text, encoding="utf-8")
        old_dir.rename(new_dir)
        self.store.resync()
        renamed_global = self.assert_matches_fresh()
        rows = self.rows_by_key(renamed_global["skills"])
        self.assertNotIn(("global", "alpha"), rows)
        self.assertIn(("global", "alpha-renamed"), rows)
        self.assertEqual(
            rows[("global", "alpha-renamed")]["content_hash"],
            hashlib.sha256(global_text.encode()).hexdigest(),
        )

        # Store delete + create update the index and the scope counts together.
        self.store.remove("beta")
        self.store.create("gamma", "Gamma description", body="gamma body\n")
        final = self.assert_matches_fresh()
        rows = self.rows_by_key(final["skills"])
        self.assertNotIn(("global", "beta"), rows)
        self.assertIn(("global", "gamma"), rows)
        self.assertEqual(final["stats"]["active"], 2)
        self.assertEqual(final["stats"]["trashed"], 1)
        self.assertEqual(final["stats"]["total"], 3)
        self.assertEqual(self.scope_rows(final["scopes"])["global"]["count"], 2)


class SkillsTreeSizeTests(unittest.TestCase):
    def test_skills_tree_size_matches_the_is_file_sum_on_links_and_nesting(self):
        from skillsmgr import store as store_module

        with tempfile.TemporaryDirectory(prefix="sneck-size-") as tmp:
            root = Path(tmp)
            tree = root / "skills"
            (tree / "one" / "nested").mkdir(parents=True)
            (tree / "one" / "SKILL.md").write_bytes(b"a" * 7)
            (tree / "one" / "nested" / "extra.txt").write_bytes(b"b" * 11)
            (tree / "dotfile").write_bytes(b"c" * 3)
            outside = root / "outside"
            outside.mkdir()
            (outside / "big").write_bytes(b"d" * 13)
            (tree / "one" / "link-file").symlink_to(outside / "big")
            (tree / "one" / "link-dir").symlink_to(outside, target_is_directory=True)
            (tree / "broken").symlink_to(root / "missing")
            expected = sum(
                path.stat().st_size for path in tree.rglob("*") if path.is_file()
            )
            self.assertEqual(store_module._skills_tree_size(tree), expected)
            self.assertEqual(store_module._skills_tree_size(root / "absent"), 0)
            regular = root / "not-a-dir"
            regular.write_text("x", encoding="utf-8")
            self.assertEqual(store_module._skills_tree_size(regular), 0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
