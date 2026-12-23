"""Characterization pins for ``resync``/``db rebuild`` on a hostile tree.

The golden snapshot below was recorded from the pre-optimisation implementation.
It pins every persisted column except the two timestamps (which legitimately
change on every run), the returned ``added``/``updated``/``removed`` counts and
``doctor()``'s report.  A shortcut that changes any answer -- including husk
handling, non-UTF-8 documents, symlinks or the trash rule -- fails here.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from sneck.loader import load_skill, load_skill_index
from sneck.store import Store

# Recorded from the original (pre-optimisation) store.py/loader.py.
EXPECTED_REBUILD = json.loads(r"""{
  "counts": {
    "added": 12,
    "removed": 0,
    "updated": 0
  },
  "doctor": {
    "conflicting_documents": [
      "conflict"
    ],
    "data_dir": "<BASE>/data",
    "db_integrity": "ok",
    "db_rows": 12,
    "dirs": {
      "backups": "<BASE>/data/backups",
      "db": "<BASE>/data/sneck.db",
      "skills": "<BASE>/data/skills",
      "templates": "<BASE>/data/templates",
      "trash": "<BASE>/data/trash"
    },
    "filesystem_index_drift": [],
    "incomplete_transactions": [
      "skills/parked.sneck-stage"
    ],
    "ok": false,
    "orphan_dirs": [
      ".hidden-husk",
      "husk-plain"
    ],
    "repair": [],
    "skills_on_disk": 14,
    "stale_rows": [],
    "stale_snapshots": [],
    "templates_count": 0,
    "temporary_files": [
      "skills/parked.sneck-stage"
    ],
    "transaction_artifacts": [
      "skills/parked.sneck-stage"
    ],
    "trash_count": 1,
    "undecodable_documents": [
      ".hidden-husk",
      "husk-plain",
      "non-utf8"
    ]
  },
  "rows": [
    {
      "body": "Target body\n",
      "category": "uncategorized",
      "description": "Target",
      "disabled": 0,
      "license": null,
      "name": "alias-link",
      "status": "active",
      "version": null
    },
    {
      "body": "Target body\n",
      "category": "uncategorized",
      "description": "Target",
      "disabled": 0,
      "license": null,
      "name": "alias-target",
      "status": "active",
      "version": null
    },
    {
      "body": "active body\n",
      "category": "uncategorized",
      "description": "Active one",
      "disabled": 0,
      "license": null,
      "name": "conflict",
      "status": "active",
      "version": null
    },
    {
      "body": "CRLF body.\n",
      "category": "uncategorized",
      "description": "CRLF skill",
      "disabled": 0,
      "license": null,
      "name": "crlf",
      "status": "active",
      "version": null
    },
    {
      "body": "Current body\n",
      "category": "stable",
      "description": "Current skill",
      "disabled": 0,
      "license": "Apache-2.0",
      "name": "current-row",
      "status": "active",
      "version": "2.0"
    },
    {
      "body": "Disabled body\n",
      "category": "uncategorized",
      "description": "Disabled skill",
      "disabled": 1,
      "license": null,
      "name": "disabled-one",
      "status": "active",
      "version": null
    },
    {
      "body": "---\nname: [unclosed\ndescription: x\n---\nbroken body",
      "category": "uncategorized",
      "description": "",
      "disabled": 0,
      "license": null,
      "name": "malformed-fm",
      "status": "active",
      "version": null
    },
    {
      "body": "body�\n",
      "category": "uncategorized",
      "description": "",
      "disabled": 0,
      "license": null,
      "name": "non-utf8",
      "status": "active",
      "version": null
    },
    {
      "body": "Simple body.",
      "category": "uncategorized",
      "description": "Bee",
      "disabled": 0,
      "license": null,
      "name": "normal-b",
      "status": "active",
      "version": null
    },
    {
      "body": "Accent body\n",
      "category": "uncategorized",
      "description": "Accent name",
      "disabled": 0,
      "license": null,
      "name": "nön-ascii",
      "status": "active",
      "version": null
    },
    {
      "body": "Live again body\n",
      "category": "uncategorized",
      "description": "Live again",
      "disabled": 0,
      "license": null,
      "name": "revived",
      "status": "active",
      "version": null
    },
    {
      "body": "NEW body\n",
      "category": "newcat",
      "description": "NEW description",
      "disabled": 0,
      "license": "MIT",
      "name": "updated-row",
      "status": "active",
      "version": "9.9"
    }
  ]
}
""")


EXPECTED = json.loads(r"""{
  "counts": {
    "added": 9,
    "removed": 3,
    "updated": 2
  },
  "doctor": {
    "conflicting_documents": [
      "conflict"
    ],
    "data_dir": "<BASE>/data",
    "db_integrity": "ok",
    "db_rows": 13,
    "dirs": {
      "backups": "<BASE>/data/backups",
      "db": "<BASE>/data/sneck.db",
      "skills": "<BASE>/data/skills",
      "templates": "<BASE>/data/templates",
      "trash": "<BASE>/data/trash"
    },
    "filesystem_index_drift": [],
    "incomplete_transactions": [
      "skills/parked.sneck-stage"
    ],
    "ok": false,
    "orphan_dirs": [
      ".hidden-husk",
      "husk-plain"
    ],
    "repair": [],
    "skills_on_disk": 14,
    "stale_rows": [],
    "stale_snapshots": [],
    "templates_count": 0,
    "temporary_files": [
      "skills/parked.sneck-stage"
    ],
    "transaction_artifacts": [
      "skills/parked.sneck-stage"
    ],
    "trash_count": 1,
    "undecodable_documents": [
      ".hidden-husk",
      "husk-plain",
      "non-utf8"
    ]
  },
  "rows": [
    {
      "body": "Target body\n",
      "category": "uncategorized",
      "description": "Target",
      "disabled": 0,
      "license": null,
      "name": "alias-link",
      "status": "active",
      "version": null
    },
    {
      "body": "Target body\n",
      "category": "uncategorized",
      "description": "Target",
      "disabled": 0,
      "license": null,
      "name": "alias-target",
      "status": "active",
      "version": null
    },
    {
      "body": "active body\n",
      "category": "uncategorized",
      "description": "Active one",
      "disabled": 0,
      "license": null,
      "name": "conflict",
      "status": "active",
      "version": null
    },
    {
      "body": "CRLF body.\n",
      "category": "uncategorized",
      "description": "CRLF skill",
      "disabled": 0,
      "license": null,
      "name": "crlf",
      "status": "active",
      "version": null
    },
    {
      "body": "Current body\n",
      "category": "stable",
      "description": "Current skill",
      "disabled": 0,
      "license": "Apache-2.0",
      "name": "current-row",
      "status": "active",
      "version": "2.0"
    },
    {
      "body": "Disabled body\n",
      "category": "uncategorized",
      "description": "Disabled skill",
      "disabled": 1,
      "license": null,
      "name": "disabled-one",
      "status": "active",
      "version": null
    },
    {
      "body": "---\nname: [unclosed\ndescription: x\n---\nbroken body",
      "category": "uncategorized",
      "description": "",
      "disabled": 0,
      "license": null,
      "name": "malformed-fm",
      "status": "active",
      "version": null
    },
    {
      "body": "body�\n",
      "category": "uncategorized",
      "description": "",
      "disabled": 0,
      "license": null,
      "name": "non-utf8",
      "status": "active",
      "version": null
    },
    {
      "body": "Simple body.",
      "category": "uncategorized",
      "description": "Bee",
      "disabled": 0,
      "license": null,
      "name": "normal-b",
      "status": "active",
      "version": null
    },
    {
      "body": "Accent body\n",
      "category": "uncategorized",
      "description": "Accent name",
      "disabled": 0,
      "license": null,
      "name": "nön-ascii",
      "status": "active",
      "version": null
    },
    {
      "body": "Live again body\n",
      "category": "uncategorized",
      "description": "Live again",
      "disabled": 0,
      "license": null,
      "name": "revived",
      "status": "active",
      "version": null
    },
    {
      "body": "Kept",
      "category": "uncategorized",
      "description": "Kept",
      "disabled": 0,
      "license": null,
      "name": "trashed-kept",
      "status": "trashed",
      "version": null
    },
    {
      "body": "NEW body\n",
      "category": "newcat",
      "description": "NEW description",
      "disabled": 0,
      "license": "MIT",
      "name": "updated-row",
      "status": "active",
      "version": "9.9"
    }
  ]
}
""")


def _doc(name: str, description: str, *, license: str = "", version: str = "",
         category: str = "", body: str = "Body") -> str:
    lines = [f"name: {name}", f"description: {description}"]
    if license:
        lines.append(f"license: {license}")
    if version:
        lines.append(f"version: {version}")
    if category:
        lines.extend(("metadata:", f"  category: {category}"))
    return "---\n" + "\n".join(lines) + "\n---\n" + body + "\n"


def _seed_row(conn: sqlite3.Connection, name: str, description: str, body: str,
              *, status: str = "active", category: str = "uncategorized",
              license: str | None = None, version: str | None = None,
              disabled: int = 0) -> None:
    conn.execute(
        "INSERT INTO skills (name, status, description, body, category, license, "
        "version, disabled, added_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
        "'2020-01-01T00:00:00Z', '2020-01-01T00:00:00Z')",
        (name, status, description, body, category, license, version, disabled),
    )


def build(base: Path) -> Store:
    """A tree with every case the resync scan/SQL has to get exactly right."""
    store = Store(data_dir=base / "data")
    store.init_db()
    skills = store.skills_dir

    def skill(name: str, text: str, *, disabled: bool = False) -> Path:
        directory = skills / name
        directory.mkdir(parents=True, exist_ok=True)
        filename = "SKILL.md.disabled" if disabled else "SKILL.md"
        (directory / filename).write_text(text, encoding="utf-8")
        return directory

    skill("alias-target", _doc("alias-target", "Target", body="Target body"))
    os.symlink(skills / "alias-target", skills / "alias-link")
    skill("conflict", _doc("conflict", "Active one", body="active body"))
    (skills / "conflict" / "SKILL.md.disabled").write_text(
        _doc("conflict", "Disabled one", body="disabled body"), encoding="utf-8")
    skill("crlf", "---\r\nname: crlf\r\ndescription: CRLF skill\r\n---\r\nCRLF body.\r\n")
    skill("current-row", _doc("current-row", "Current skill", license="Apache-2.0",
                              version="2.0", category="stable", body="Current body"))
    skill("disabled-one", _doc("disabled-one", "Disabled skill", body="Disabled body"),
          disabled=True)
    skill("malformed-fm", "---\nname: [unclosed\ndescription: x\n---\nbroken body")
    (skills / "non-utf8").mkdir()
    (skills / "non-utf8" / "SKILL.md").write_bytes(
        b"---\nname: non-utf8\ndescription: caf\xe9\n---\nbody\xff\n")
    skill("nön-ascii", _doc("nön-ascii", "Accent name", body="Accent body"))
    skill("normal-b", "---\nname: normal-b\ndescription: Bee\n---\nSimple body.")
    # A trashed row with no trash copy but a live document: the upsert must
    # reactivate it before the trash rule is considered.
    skill("revived", _doc("revived", "Live again", body="Live again body"))
    skill("updated-row", _doc("updated-row", "NEW description", category="newcat",
                              license="MIT", version="9.9", body="NEW body"))
    # Husk directories: an addressable name, a dot-name (loader's own keep-husk
    # path) and a transaction artifact that must be filtered out entirely.
    (skills / "husk-plain").mkdir()
    (skills / ".hidden-husk").mkdir()
    (skills / "parked.sneck-stage").mkdir()

    # Pre-existing index state: current, to-update, stale, husk-backed and two
    # trashed rows (one with a trash copy, one without).
    with closing(sqlite3.connect(store.db_path)) as conn:
        current = load_skill(skills / "current-row")
        _seed_row(conn, "current-row", current["description"], current["body"],
                  category=current["category"], license=current["license"],
                  version=current["version"], disabled=current["disabled"])
        _seed_row(conn, "updated-row", "OLD description", "OLD body")
        _seed_row(conn, "stale-row", "Gone", "Gone")
        _seed_row(conn, "husk-row", "Husk", "Husk")
        _seed_row(conn, "trashed-kept", "Kept", "Kept", status="trashed")
        _seed_row(conn, "trashed-lost", "Lost", "Lost", status="trashed")
        _seed_row(conn, "revived", "Old", "Old", status="trashed")
        conn.commit()
    trash_copy = store.trash_dir / "trashed-kept-2020-01-01_00-00-00Z"
    trash_copy.mkdir(parents=True, exist_ok=True)
    return store


def _normalize(value, base: Path):
    if isinstance(value, str):
        return value.replace(str(base), "<BASE>").replace(os.sep, "/")
    if isinstance(value, list):
        return [_normalize(item, base) for item in value]
    if isinstance(value, dict):
        return {
            key: _normalize(item, base)
            for key, item in value.items()
            if key not in ("size_bytes", "db_bytes")
        }
    return value


def snapshot(store: Store, base: Path, counts: dict) -> dict:
    """All persisted columns except timestamps, the counts and the doctor report."""
    with closing(sqlite3.connect(store.db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = [
            dict(row) for row in conn.execute(
                "SELECT name, status, description, body, category, license, "
                "version, disabled FROM skills ORDER BY name"
            )
        ]
    return {
        "counts": counts,
        "rows": rows,
        "doctor": _normalize(store.doctor(), base),
    }


class ResyncCharacterization(unittest.TestCase):
    def test_resync_snapshot(self):
        with tempfile.TemporaryDirectory(prefix="sneck-resync-char-") as temp:
            base = Path(temp)
            store = build(base)
            counts = store.resync()
            self.assertEqual(snapshot(store, base, counts), EXPECTED)

    def test_index_only_loader_matches_the_full_loader_on_every_field_it_persists(self):
        fields = ("name", "disabled", "document_missing", "description", "body",
                  "category", "license", "version")
        with tempfile.TemporaryDirectory(prefix="sneck-resync-equiv-") as temp:
            base = Path(temp)
            store = Store(data_dir=base / "data")
            skills = store.skills_dir
            cases = {
                "healthy": _doc("healthy", "Healthy", license="ISC", version="3",
                                category="ops", body="Healthy body"),
                "disabled": _doc("disabled", "Disabled", body="Disabled body"),
                "broken": "---\nname: [oops\ndescription: x\n---\nbroken",
            }
            for name, text in cases.items():
                directory = skills / name
                directory.mkdir(parents=True)
                filename = "SKILL.md.disabled" if name == "disabled" else "SKILL.md"
                (directory / filename).write_text(text, encoding="utf-8")
            (skills / "bytes").mkdir()
            (skills / "bytes" / "SKILL.md").write_bytes(b"---\nname: bytes\ndescription: \xff\n---\nbody\n")
            (skills / "husk").mkdir()
            (skills / "outside.txt").write_text("outside\n", encoding="utf-8")
            (skills / "escaped").mkdir()
            os.symlink(skills / "outside.txt", skills / "escaped" / "SKILL.md")
            (skills / "dangling").mkdir()
            os.symlink(skills / "nothing.txt", skills / "dangling" / "SKILL.md")
            unreadable = skills / "unreadable"
            unreadable.mkdir()
            unreadable_file = unreadable / "SKILL.md"
            unreadable_file.write_text(_doc("unreadable", "Unreadable"), encoding="utf-8")
            unreadable_file.chmod(0)
            for directory in sorted(skills.iterdir()):
                if not directory.is_dir():
                    continue
                with self.subTest(directory=directory.name):
                    full = load_skill(directory, include_husks=True, reuse=False)
                    lite = load_skill_index(directory, include_husks=True)
                    self.assertEqual(
                        {key: lite.get(key) for key in fields},
                        {key: full.get(key) for key in fields},
                    )

    def test_db_rebuild_snapshot(self):
        with tempfile.TemporaryDirectory(prefix="sneck-resync-char-") as temp:
            base = Path(temp)
            store = build(base)
            counts = store.db_rebuild()
            self.assertEqual(snapshot(store, base, counts), EXPECTED_REBUILD)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="sneck-resync-golden-") as temp:
        base = Path(temp)
        store = build(base)
        print(json.dumps(snapshot(store, base, store.resync()),
                         indent=2, sort_keys=True, ensure_ascii=False))
