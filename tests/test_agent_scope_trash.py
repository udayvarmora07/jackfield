"""Agent-scope trash: listing, restoring, and the REST routes around them."""

from __future__ import annotations

import errno
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from skillsmgr import context
from skillsmgr import scopes
from skillsmgr.store import Store, StoreError
from skillsmgr.webapp import WebAppServer

DOCUMENT = "---\nname: demo\ndescription: Demo skill\n---\nbody\n"

OLD_STAMP = "2026-11-07_10-00-00Z"
NEW_STAMP = "2026-11-07_11-00-00Z"


class AgentScopeTrashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old_data = os.environ.get("SKILLS_MANAGER_DATA")
        cls.old_home = os.environ.get("HOME")
        cls.home = Path(cls.tmp.name) / "home"
        cls.home.mkdir(mode=0o700)
        os.chmod(cls.home, 0o700)
        os.environ["HOME"] = str(cls.home)
        os.environ["SKILLS_MANAGER_DATA"] = str(Path(cls.tmp.name) / "data")
        cls.store = Store()
        cls.store.init_db()
        cls.server = WebAppServer(cls.store, port=0)
        cls.port = cls.server.httpd.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(timeout=5)
        cls.server.httpd.server_close()
        context.set_active_store(None)
        cls.tmp.cleanup()
        if cls.old_data is None:
            os.environ.pop("SKILLS_MANAGER_DATA", None)
        else:
            os.environ["SKILLS_MANAGER_DATA"] = cls.old_data
        if cls.old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = cls.old_home

    def setUp(self):
        agent_root = self.home / ".agents"
        if agent_root.exists():
            shutil.rmtree(agent_root)
        self.skills_dir = agent_root / "skills"
        self.skills_dir.mkdir(parents=True)
        self.trash = agent_root / "trash"

    # -- helpers ---------------------------------------------------------

    def request(self, method, path, body=None, content_type="application/json"):
        raw = None if body is None else json.dumps(body).encode("utf-8")
        headers = {}
        if content_type:
            headers["Content-Type"] = content_type
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=raw,
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                payload = response.read()
                return response.status, json.loads(payload) if payload else None
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            return exc.code, json.loads(payload) if payload else None

    def write_skill(self, text=DOCUMENT, name="demo"):
        directory = self.skills_dir / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "SKILL.md").write_text(text, encoding="utf-8")
        return directory

    def write_trash_entry(self, stamp, text, name="demo", scope_id="agents"):
        directory = self.trash / f"{scope_id}__{name}-{stamp}"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "SKILL.md").write_text(text, encoding="utf-8")
        return directory

    def remove_skill(self, name="demo", scope_id="agents"):
        status, payload = self.request(
            "DELETE", f"/api/skills/{name}?scope={scope_id}&purge=0"
        )
        self.assertEqual(status, 200, payload)
        return payload

    # -- listing ---------------------------------------------------------

    def test_missing_trash_dir_lists_nothing(self):
        self.assertEqual(scopes.scope_trash_list("agents"), [])
        self.assertFalse(self.trash.exists())

    def test_unknown_and_global_scopes_are_refused(self):
        with self.assertRaises(StoreError):
            scopes.scope_trash_list("no-such-scope")
        with self.assertRaises(StoreError):
            scopes.scope_trash_list("global")

    def test_remove_then_list_then_restore_round_trips_the_bytes(self):
        original = "---\nname: demo\ndescription: Demo skill\n---\nexact bytes\n"
        self.write_skill(original)

        before = datetime.now(timezone.utc).replace(microsecond=0)
        removed = self.remove_skill()
        after = datetime.now(timezone.utc)
        self.assertTrue(removed["trash_path"])
        self.assertFalse((self.skills_dir / "demo").exists())

        status, rows = self.request("GET", "/api/trash?scope=agents")
        self.assertEqual(status, 200, rows)
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertEqual(row["name"], "demo")
        self.assertEqual(row["scope"], "agents")
        self.assertEqual(row["trash_path"], removed["trash_path"])
        trashed = datetime.strptime(row["trashed_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        self.assertTrue(before <= trashed <= after, (before, trashed, after))
        self.assertGreater(row["size_bytes"], 0)

        status, payload = self.request(
            "POST",
            "/api/trash/demo?scope=agents",
            {"trash_path": removed["trash_path"]},
        )
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["action"], "restored")
        self.assertEqual((self.skills_dir / "demo" / "SKILL.md").read_text("utf-8"), original)
        self.assertFalse(Path(removed["trash_path"]).exists())

        status, rows = self.request("GET", "/api/trash?scope=agents")
        self.assertEqual(status, 200)
        self.assertEqual(rows, [])

    def test_a_listed_copy_reports_its_size_and_the_time_it_was_trashed(self):
        entry = self.write_trash_entry(OLD_STAMP, "12345")
        (entry / "notes").mkdir()
        (entry / "notes" / "a.txt").write_bytes(b"1234567")
        try:
            (entry / "linked").symlink_to(self.home / "elsewhere")
        except OSError:
            pass  # Windows without the privilege: the sizes below still hold.
        os.utime(entry, (1_700_000_000, 1_700_000_000))
        [row] = scopes.scope_trash_list("agents")
        self.assertEqual(row["size_bytes"], 12)
        self.assertEqual(row["trashed_at"], "2026-11-07T10:00:00Z")
        self.assertEqual(row["modified"], "2023-11-14T22:13:20Z")
        self.assertNotIn("_copy", row)

    def test_unparseable_and_invalid_names_are_skipped(self):
        self.trash.mkdir(parents=True)
        self.write_trash_entry(OLD_STAMP, "valid\n")
        (self.trash / "agents__Bad-2026-11-07_12-00-00Z").mkdir()
        (self.trash / "agents__demo-not-a-timestamp").mkdir()
        (self.trash / "unrelated").mkdir()
        rows = scopes.scope_trash_list("agents")
        self.assertEqual([row["name"] for row in rows], ["demo"])

    def test_same_second_remove_does_not_reuse_a_restored_agent_trash_path(self):
        before = "---\nname: demo\ndescription: Demo skill\n---\nfirst version\n"
        after = before.replace("first version", "second version")
        endpoint = "/api/trash/demo?scope=agents"
        self.write_skill(before)
        with (
            mock.patch("skillsmgr.clock.stamp", return_value=OLD_STAMP),
            mock.patch("skillsmgr.clock.monotonic_ns", return_value=12345),
            mock.patch("skillsmgr.clock.randbelow", side_effect=[1, 2]),
        ):
            old_path = self.remove_skill()["trash_path"]
            status, payload = self.request("POST", endpoint, {"trash_path": old_path})
            self.assertEqual(status, 200, payload)
            document = self.skills_dir / "demo" / "SKILL.md"
            document.write_text(after, encoding="utf-8")
            new_path = self.remove_skill()["trash_path"]
        self.assertNotEqual(new_path, old_path)
        status, payload = self.request("POST", endpoint, {"trash_path": old_path})
        self.assertEqual(status, 400, payload)
        self.assertFalse(document.exists())
        self.assertTrue(Path(new_path).is_dir())
        status, payload = self.request("POST", endpoint, {"trash_path": new_path})
        self.assertEqual(status, 200, payload)
        self.assertEqual(document.read_text(encoding="utf-8"), after)

    def test_name_only_restore_keeps_same_second_removals_in_order(self):
        before = "---\nname: demo\ndescription: Demo skill\n---\nfirst version\n"
        after = before.replace("first version", "second version")
        with (
            mock.patch("skillsmgr.clock.stamp", return_value=OLD_STAMP),
            mock.patch("skillsmgr.clock.monotonic_ns", side_effect=[12345, 12346]),
            mock.patch("skillsmgr.clock.randbelow", side_effect=[999_999, 0]),
        ):
            self.write_skill(before)
            older = self.remove_skill()["trash_path"]
            self.write_skill(after)
            newer = self.remove_skill()["trash_path"]
        rows = scopes.scope_trash_list("agents")
        self.assertEqual([row["trash_path"] for row in rows], [newer, older])
        scopes.restore_trashed("agents", "demo")
        self.assertEqual((self.skills_dir / "demo" / "SKILL.md").read_text(encoding="utf-8"), after)
        self.assertTrue(Path(older).is_dir())

    def test_symlinked_trash_entry_is_never_listed_or_restored(self):
        target = Path(self.tmp.name) / "outside"
        target.mkdir(exist_ok=True)
        (target / "SKILL.md").write_text("outside\n", encoding="utf-8")
        self.trash.mkdir(parents=True)
        link = self.trash / f"agents__demo-{OLD_STAMP}"
        link.symlink_to(target, target_is_directory=True)

        self.assertEqual(scopes.scope_trash_list("agents"), [])

        status, payload = self.request("POST", "/api/trash/demo?scope=agents")
        self.assertEqual(status, 404, payload)
        self.assertFalse((self.skills_dir / "demo").exists())
        self.assertTrue(link.is_symlink())
        self.assertEqual((target / "SKILL.md").read_text("utf-8"), "outside\n")

    def test_symlinked_trash_root_is_refused_without_reading_or_restoring_external_entries(self):
        outside = Path(self.tmp.name) / "outside-trash"
        entry = outside / f"agents__demo-{OLD_STAMP}"
        entry.mkdir(parents=True)
        document = entry / "SKILL.md"
        document.write_text("outside trash\n", encoding="utf-8")
        self.trash.symlink_to(outside, target_is_directory=True)

        with self.assertRaises(StoreError):
            scopes.scope_trash_list("agents")
        with self.assertRaises(StoreError):
            scopes.restore_trashed("agents", "demo")

        self.assertTrue(document.is_file())
        self.assertEqual(document.read_text("utf-8"), "outside trash\n")
        self.assertFalse((self.skills_dir / "demo").exists())

    def test_remove_refuses_symlinked_trash_root_without_moving_the_skill(self):
        skill = self.write_skill()
        outside = Path(self.tmp.name) / "outside-trash"
        outside.mkdir()
        self.trash.symlink_to(outside, target_is_directory=True)

        with self.assertRaises(StoreError):
            scopes.remove_skill("agents", "demo")

        self.assertEqual((skill / "SKILL.md").read_text("utf-8"), DOCUMENT)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertTrue(self.trash.is_symlink())

    def test_restore_rechecks_selected_trash_entry_after_selection(self):
        entry = self.write_trash_entry(OLD_STAMP, "trusted trash\n")
        outside = Path(self.tmp.name) / "outside-entry"
        outside.mkdir()
        (outside / "SKILL.md").write_text("outside entry\n", encoding="utf-8")
        original_select = scopes._select_trash_entry

        def replace_after_selection(candidates, trash_path, scope_id, name):
            selected = original_select(candidates, trash_path, scope_id, name)
            entry.rename(entry.with_name(entry.name + ".saved"))
            entry.symlink_to(outside, target_is_directory=True)
            return selected

        with mock.patch.object(scopes, "_select_trash_entry", replace_after_selection):
            with self.assertRaises(StoreError):
                scopes.restore_trashed("agents", "demo")

        self.assertTrue(entry.is_symlink())
        self.assertTrue((outside / "SKILL.md").is_file())
        self.assertFalse((self.skills_dir / "demo").exists())

    def test_a_blank_trash_path_is_refused_before_anything_moves(self):
        self.write_trash_entry(OLD_STAMP, "kept\n")
        for blank in ("", "   "):
            with self.subTest(blank=blank):
                with self.assertRaisesRegex(StoreError, "^trash_path must be a non-empty string$"):
                    scopes.restore_trashed("agents", "demo", trash_path=blank)
        self.assertFalse((self.skills_dir / "demo").exists())

    def test_an_entry_swapped_for_a_link_is_named_as_changed(self):
        entry = self.write_trash_entry(OLD_STAMP, "trusted trash\n")
        outside = Path(self.tmp.name) / "outside-swap"
        outside.mkdir(exist_ok=True)
        (outside / "SKILL.md").write_text("outside\n", encoding="utf-8")
        original_select = scopes._select_trash_entry

        def swap_after_selection(candidates, trash_path, scope_id, name):
            selected = original_select(candidates, trash_path, scope_id, name)
            entry.rename(entry.with_name(entry.name + ".saved"))
            entry.symlink_to(outside, target_is_directory=True)
            return selected

        with mock.patch.object(scopes, "_select_trash_entry", swap_after_selection):
            with self.assertRaisesRegex(StoreError, "^the trashed copy of 'demo' changed; refresh and retry$"):
                scopes.restore_trashed("agents", "demo")
        self.assertFalse((self.skills_dir / "demo").exists())

    def test_a_symlinked_recovery_origin_is_never_followed(self):
        self.write_skill()
        self.remove_skill()
        [entry] = [path for path in self.trash.iterdir() if path.is_dir()]
        sidecar = entry.with_name(entry.name + scopes._TRASH_ORIGIN_SUFFIX)
        self.assertTrue(sidecar.is_file(), "removal records where the skill came from")
        copy = Path(self.tmp.name) / "origin-copy"
        copy.write_bytes(sidecar.read_bytes())
        sidecar.unlink()
        sidecar.symlink_to(copy)
        with self.assertRaisesRegex(StoreError, "^cannot safely read recovery origin metadata$"):
            scopes.restore_trashed("agents", "demo")
        self.assertFalse((self.skills_dir / "demo").exists())

    # -- cross-volume restore -------------------------------------------

    def _cross_volume_rename(self, entry, live, *, refuse_park=False):
        real_rename = os.rename

        def rename(source, destination):
            if {Path(source), Path(destination)} == {entry, live}:
                raise OSError(errno.EXDEV, "fixture cross-volume rename")
            if refuse_park and Path(source) == entry:
                raise PermissionError(errno.EACCES, "fixture park refused")
            return real_rename(source, destination)

        return mock.patch("skillsmgr.atomic_io.os.rename", side_effect=rename)

    def test_restore_across_volumes_copies_verifies_and_retires_the_original(self):
        entry = self.write_trash_entry(OLD_STAMP, "cross volume\n")
        (entry / "nested").mkdir()
        (entry / "nested" / "companion.bin").write_bytes(b"\x00\xff")
        live = self.skills_dir / "demo"
        with self._cross_volume_rename(entry, live):
            result = scopes.restore_trashed("agents", "demo")
        self.assertEqual(result["action"], "restored")
        self.assertEqual((live / "SKILL.md").read_text("utf-8"), "cross volume\n")
        self.assertEqual((live / "nested" / "companion.bin").read_bytes(), b"\x00\xff")
        self.assertFalse(entry.exists())
        self.assertEqual([p.name for p in self.skills_dir.iterdir()], ["demo"])
        self.assertEqual(list(self.trash.iterdir()), [])

    def test_cross_volume_restore_refuses_a_copy_that_does_not_match(self):
        entry = self.write_trash_entry(OLD_STAMP, "original bytes\n")
        live = self.skills_dir / "demo"
        real_copytree = shutil.copytree

        def corrupt_copy(source, destination, **kwargs):
            result = real_copytree(source, destination, **kwargs)
            (Path(destination) / "SKILL.md").write_bytes(b"truncated")
            return result

        with (
            self._cross_volume_rename(entry, live),
            mock.patch("skillsmgr.atomic_io.shutil.copytree", side_effect=corrupt_copy),
        ):
            with self.assertRaisesRegex(StoreError, "did not match"):
                scopes.restore_trashed("agents", "demo")
        self.assertEqual((entry / "SKILL.md").read_text("utf-8"), "original bytes\n")
        self.assertEqual(list(self.skills_dir.iterdir()), [])

    def test_cross_volume_restore_keeps_only_the_original_if_it_cannot_be_retired(self):
        entry = self.write_trash_entry(OLD_STAMP, "original bytes\n")
        live = self.skills_dir / "demo"
        with self._cross_volume_rename(entry, live, refuse_park=True):
            with self.assertRaisesRegex(StoreError, "could not restore 'demo'"):
                scopes.restore_trashed("agents", "demo")
        self.assertEqual((entry / "SKILL.md").read_text("utf-8"), "original bytes\n")
        self.assertEqual(list(self.skills_dir.iterdir()), [])
        scopes.restore_trashed("agents", "demo")
        self.assertEqual((live / "SKILL.md").read_text("utf-8"), "original bytes\n")

    # -- restore selection ----------------------------------------------

    def test_restore_picks_the_newest_and_an_explicit_path_picks_the_older(self):
        self.trash.mkdir(parents=True)
        older = self.write_trash_entry(OLD_STAMP, "older\n")
        newer = self.write_trash_entry(NEW_STAMP, "newer\n")

        rows = scopes.scope_trash_list("agents")
        self.assertEqual([row["trash_path"] for row in rows], [str(newer), str(older)])

        status, payload = self.request("POST", "/api/trash/demo?scope=agents")
        self.assertEqual(status, 200, payload)
        self.assertEqual(
            (self.skills_dir / "demo" / "SKILL.md").read_text("utf-8"), "newer\n"
        )
        self.assertFalse(newer.exists())
        self.assertTrue(older.exists())

        # Free the destination, then restore the older copy by exact path.
        shutil.rmtree(self.skills_dir / "demo")
        status, payload = self.request(
            "POST", "/api/trash/demo?scope=agents", {"trash_path": str(older)}
        )
        self.assertEqual(status, 200, payload)
        self.assertEqual(
            (self.skills_dir / "demo" / "SKILL.md").read_text("utf-8"), "older\n"
        )

    def test_trash_path_outside_the_listing_is_refused_and_nothing_moves(self):
        self.write_skill()
        removed = self.remove_skill()
        listed = Path(removed["trash_path"])
        self.trash.mkdir(parents=True, exist_ok=True)
        other_scope = self.write_trash_entry(OLD_STAMP, "codex copy\n", scope_id="codex")
        outside = Path(self.tmp.name) / "elsewhere"
        outside.mkdir(exist_ok=True)

        for candidate in (
            str(outside),
            str(self.trash / ".." / "skills" / "demo"),
            str(other_scope),
        ):
            status, payload = self.request(
                "POST", "/api/trash/demo?scope=agents", {"trash_path": candidate}
            )
            self.assertEqual(status, 400, (candidate, payload))

        self.assertFalse((self.skills_dir / "demo").exists())
        self.assertTrue(listed.is_dir())
        self.assertTrue(other_scope.is_dir())

    def test_existing_destination_is_refused_and_both_copies_survive(self):
        self.write_skill()
        removed = self.remove_skill()
        recreated = self.write_skill("---\nname: demo\ndescription: Newer\n---\nnew work\n")

        status, payload = self.request("POST", "/api/trash/demo?scope=agents")
        self.assertEqual(status, 400, payload)
        self.assertEqual(
            (recreated / "SKILL.md").read_text("utf-8"),
            "---\nname: demo\ndescription: Newer\n---\nnew work\n",
        )
        self.assertTrue(Path(removed["trash_path"]).is_dir())

    def test_invalid_names_are_refused_before_any_filesystem_access(self):
        self.write_skill()
        self.remove_skill()
        before = sorted(path.name for path in self.trash.iterdir())

        for bad in ("Bad", "..%2Fx"):
            status, payload = self.request("POST", f"/api/trash/{bad}?scope=agents")
            self.assertEqual(status, 400, (bad, payload))

        self.assertEqual(before, sorted(path.name for path in self.trash.iterdir()))
        self.assertFalse((self.skills_dir / "demo").exists())

    # -- library trash ----------------------------------------------------

    def test_global_trash_routes_never_list_agent_entries(self):
        self.store.create("global-demo", "Global demo skill")
        status, payload = self.request(
            "DELETE", "/api/skills/global-demo?scope=global&purge=0"
        )
        self.assertEqual(status, 200, payload)

        self.trash.mkdir(parents=True, exist_ok=True)
        self.write_trash_entry(NEW_STAMP, "agent copy\n")

        status, rows = self.request("GET", "/api/trash")
        self.assertEqual(status, 200, rows)
        names = [row["name"] for row in rows]
        self.assertIn("global-demo", names)
        self.assertNotIn("demo", names)

        status, payload = self.request("POST", "/api/trash/global-demo")
        self.assertEqual(status, 200, payload)
        self.assertTrue((self.store.skills_dir / "global-demo").is_dir())

    def test_scoped_restore_requires_json_content_type(self):
        self.write_skill()
        self.remove_skill()
        status, payload = self.request(
            "POST", "/api/trash/demo?scope=agents", content_type=None
        )
        self.assertEqual(status, 415, payload)


if __name__ == "__main__":
    unittest.main()
