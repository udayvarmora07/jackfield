"""A skill directory holds exactly one of ``SKILL.md`` and ``SKILL.md.disabled``.

With both present a toggle renames one over the other and destroys it, so every
write path refuses that state.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import json
import os
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from sneck import context
from sneck import scopes
from sneck.store import SkillNotFound, Store, StoreError

ACTIVE = "SKILL.md"
DISABLED = "SKILL.md.disabled"

EXPECTED_MESSAGE = (
    "skill '{name}' has both SKILL.md and SKILL.md.disabled{scope_clause}; "
    "remove one of the two documents first"
)


def _doc(name: str) -> str:
    return f"---\nname: {name}\ndescription: probe document\n---\n\nbody\n"


class InvariantHomeTestCase(unittest.TestCase):
    """Isolated HOME *and* data root, so scope scans never reach the real home."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self._saved = {
            key: os.environ.get(key)
            for key in ("SNECK_DATA", "XDG_DATA_HOME", "HOME")
        }
        self.addCleanup(self._restore_env)
        os.environ["HOME"] = str(self.root / "home")
        os.environ["SNECK_DATA"] = str(self.root / "data")
        (self.root / "home").mkdir(parents=True, exist_ok=True)
        self.store = Store()
        context.set_active_store(self.store)
        self.addCleanup(context.set_active_store, None)
        self.store.init_db()

    def _restore_env(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    # -- fixtures -------------------------------------------------------
    def _global_dir(self, name: str) -> Path:
        d = self.store.skills_dir / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _mixed_global(self, name: str) -> Path:
        d = self._global_dir(name)
        (d / ACTIVE).write_text(_doc(name), encoding="utf-8")
        (d / DISABLED).write_text(_doc(name), encoding="utf-8")
        self.store.resync()
        return d

    def _mixed_scope(self, scope_id: str, name: str) -> Path:
        scopes.create_skill(scope_id, name, "probe document")
        d = Path(scopes.scope_by_id(scope_id).base) / name
        (d / DISABLED).write_text(_doc(name), encoding="utf-8")
        return d


class TestToggleRefusals(InvariantHomeTestCase):
    """A scope toggle also names the scope, to say which copy is ambiguous."""

    def _template(self, name: str, scope_id: str | None) -> str:
        clause = f" in scope '{scope_id}'" if scope_id else ""
        return EXPECTED_MESSAGE.format(name=name, scope_clause=clause)

    def test_the_store_toggle_message_does_not_name_a_scope(self):
        d = self._mixed_global("storem")
        for enable in (False, True):
            with self.subTest(enable=enable):
                call = (
                    self.store.enable if enable else self.store.disable
                )
                with self.assertRaises(StoreError) as ctx:
                    call("storem")
                self.assertEqual(str(ctx.exception), self._template("storem", None))
                self.assertTrue((d / ACTIVE).is_file())
                self.assertTrue((d / DISABLED).is_file())

    def test_the_scope_toggle_message_names_the_scope(self):
        for scope_id in ("agents", "claude-code", "gemini"):
            with self.subTest(scope=scope_id):
                d = self._mixed_scope(scope_id, "scopem")
                for enable in (False, True):
                    with self.subTest(enable=enable):
                        with self.assertRaises(StoreError) as ctx:
                            scopes.toggle_skill(scope_id, "scopem", enable=enable)
                        self.assertEqual(
                            str(ctx.exception),
                            self._template("scopem", scope_id),
                        )
                        self.assertTrue((d / ACTIVE).is_file())
                        self.assertTrue((d / DISABLED).is_file())

    def test_add_still_refuses_a_mixed_source_with_the_store_wording(self):
        src = self.root / "mixed"
        src.mkdir()
        (src / ACTIVE).write_text(_doc("mixed"), encoding="utf-8")
        (src / DISABLED).write_text(_doc("mixed"), encoding="utf-8")
        with self.assertRaises(StoreError) as ctx:
            self.store.add(src)
        self.assertEqual(str(ctx.exception), self._template("mixed", None))
        self.assertFalse((self.store.skills_dir / "mixed").exists())


class TestBothTogglesAgreeOnEveryReachableState(InvariantHomeTestCase):
    def _verdict(self, files, enable, in_scope, name):
        """Build *files* exactly in one root and return the toggle's verdict.

        The same skill ``name`` is used on both sides of a comparison because
        the two roots are disjoint, so the messages are directly comparable.
        """
        if in_scope:
            scopes.create_skill("agents", name, "probe document")
            d = Path(scopes.scope_by_id("agents").base) / name
        else:
            d = self._global_dir(name)
        # create_skill always writes SKILL.md, so start from a known-empty
        # directory and place exactly the documents under test.
        for f in (ACTIVE, DISABLED):
            if (d / f).exists():
                (d / f).unlink()
        for f in files:
            (d / f).write_text(_doc(name), encoding="utf-8")
        self.store.resync()
        call = (
            (lambda: scopes.toggle_skill("agents", name, enable=enable))
            if in_scope
            else (
                lambda: self.store.enable(name)
                if enable
                else self.store.disable(name)
            )
        )
        try:
            call()
        except StoreError as exc:
            return ("StoreError", str(exc))
        except SkillNotFound as exc:
            return ("SkillNotFound", str(exc))
        return ("ok", "")

    def test_store_and_scope_toggles_agree_for_every_state(self):
        for files in ([ACTIVE], [DISABLED], [ACTIVE, DISABLED], []):
            for enable in (False, True):
                tag = "".join("a" if f == ACTIVE else "d" for f in files) or "none"
                flag = "on" if enable else "off"
                name = f"probe-{tag}-{flag}"
                with self.subTest(files=files, enable=enable):
                    gs = self._verdict(files, enable, False, name)
                    ss = self._verdict(files, enable, True, name)
                    # Same verdict; the only difference is the scope clause.
                    self.assertEqual(
                        (ss[0], ss[1].replace(" in scope 'agents'", "")), gs
                    )
                    if len(files) == 2:
                        self.assertEqual(gs[0], "StoreError")


class TestSyncCannotCreateTheStateEveryOtherPathRefuses(InvariantHomeTestCase):
    def _mixed_source_in_agents(self, name: str) -> Path:
        src = Path(scopes.scope_by_id("agents").base) / name
        src.mkdir(parents=True, exist_ok=True)
        (src / ACTIVE).write_text(_doc(name), encoding="utf-8")
        (src / DISABLED).write_text(_doc(name), encoding="utf-8")
        return src

    def test_sync_refuses_a_mixed_source(self):
        self._mixed_source_in_agents("mixedsrc")
        with self.assertRaises(StoreError) as ctx:
            scopes.sync_skill("mixedsrc", "agents", ["claude-code"], force=True)
        self.assertIn("both SKILL.md and SKILL.md.disabled", str(ctx.exception))
        self.assertFalse((Path(scopes.scope_by_id("claude-code").base) / "mixedsrc").exists())

    def test_sync_still_copies_a_clean_skill(self):
        scopes.create_skill("agents", "clean", "probe document")
        out = scopes.sync_skill("clean", "agents", ["claude-code"], force=True)
        self.assertIn("claude-code", out["synced"])
        dest = Path(scopes.scope_by_id("claude-code").base) / "clean"
        self.assertTrue((dest / ACTIVE).is_file())
        self.assertFalse((dest / DISABLED).exists())


class TestImportStillRefusesAMixedMember(InvariantHomeTestCase):
    """Import words the refusal differently but still raises ``StoreError``."""

    def _tar(self, names, name="imp"):
        path = self.root / "a.tar.gz"
        manifest = {
            "app": "sneck",
            "version": "1.0.2",
            "created": "2026-10-06T00:00:00Z",
            "full": False,
            "skills": [
                {
                    "name": name,
                    "description": "probe",
                    "license": None,
                    "version": None,
                    "category": "uncategorized",
                    "content_hash": None,
                }
            ],
        }
        with tarfile.open(path, "w:gz") as tf:
            for fn in names:
                payload = _doc(name).encode("utf-8")
                info = tarfile.TarInfo(f"skills/{name}/{fn}")
                info.size = len(payload)
                tf.addfile(info, io.BytesIO(payload))
            blob = json.dumps(manifest).encode("utf-8")
            info = tarfile.TarInfo("manifest.json")
            info.size = len(blob)
            tf.addfile(info, io.BytesIO(blob))
        return path

    def test_tar_import_refuses_a_mixed_skill_as_store_error(self):
        with self.assertRaises(StoreError) as ctx:
            self.store.import_(self._tar([ACTIVE, DISABLED]))
        self.assertIn("both enabled and disabled documents", str(ctx.exception))
        self.assertFalse((self.store.skills_dir / "imp").exists())

    def test_zip_import_refuses_a_mixed_skill_as_store_error(self):
        path = self.root / "a.zip"
        manifest = json.dumps(
            {
                "app": "sneck",
                "version": "1.0.2",
                "created": "2026-10-06T00:00:00Z",
                "full": False,
                "skills": [
                    {
                        "name": "imp",
                        "description": "probe",
                        "license": None,
                        "version": None,
                        "category": "uncategorized",
                        "content_hash": None,
                    }
                ],
            }
        )
        with zipfile.ZipFile(path, "w") as zf:
            for fn in (ACTIVE, DISABLED):
                zf.writestr(f"skills/imp/{fn}", _doc("imp"))
            zf.writestr("manifest.json", manifest)
        with self.assertRaises(StoreError) as ctx:
            self.store.import_(path)
        self.assertIn("both enabled and disabled documents", str(ctx.exception))
        self.assertFalse((self.store.skills_dir / "imp").exists())


if __name__ == "__main__":  # pragma: no cover
    unittest.main()