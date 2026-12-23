"""Characterization tests for scope summaries, global search and paging errors.

These pin the observable CLI/REST/doctor output on a library with the edge
cases that make the global folder scan differ from the index: disabled,
trashed, malformed, missing-document, unindexed, non-ASCII, stale and deleted
skills, plus a duplicate name in an agent scope and an empty library.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import hashlib
import http.client
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import cli, context, doctor, inventory, scopes
from sneck.store import Store
from smoke_fixtures import start_server, stop_server


def _skill_text(name: str, description: str, body: str) -> bytes:
    return (
        f"---\nname: {name}\ndescription: {description}\n---\n{body}\n"
    ).encode("utf-8")


class _LibraryCase(unittest.TestCase):
    """Isolated HOME/XDG/data roots, one shared Store and HTTP server."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="scope-search-char-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        environment = mock.patch.dict(os.environ, {
            "HOME": str(self.home),
            "SNECK_DATA": str(self.root / "data"),
            "XDG_DATA_HOME": str(self.root / "xdg-data"),
            "XDG_CONFIG_HOME": str(self.root / "xdg-config"),
        })
        environment.start()
        self.addCleanup(environment.stop)
        cwd = mock.patch.object(scopes, "working_directory", return_value=self.home)
        cwd.start()
        self.addCleanup(cwd.stop)
        self.store = Store()
        self.store.init_db()
        token = context.ACTIVE_STORE.set(self.store)
        self.addCleanup(context.ACTIVE_STORE.reset, token)
        self.server, self.thread = start_server(self.store)
        self.addCleanup(stop_server, self.server, self.thread)

    def _write_skill(self, base: Path, folder: str, name: str, description: str, body: str) -> Path:
        directory = base / folder
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "SKILL.md").write_bytes(_skill_text(name, description, body))
        return directory

    def _write_existing(self, folder: str, name: str, description: str, body: str) -> None:
        self._write_skill(self.store.skills_dir, folder, name, description, body)

    def _build_edge_library(self) -> None:
        self.store.create("alpha", "Alpha skill", body="alpha body text")
        self._write_existing("alpha", "alpha", "Alpha skill", "alpha body text")
        self.store.create("shared", "Shared global skill", body="shared global body")
        self._write_existing("shared", "shared", "Shared global skill", "shared global body")
        self.store.create("parked", "Parked skill", body="parked body")
        self._write_existing("parked", "parked", "Parked skill", "parked body")
        self.store.disable("parked")
        self.store.create("gone", "Gone skill", body="gone body")
        self.store.remove("gone")
        self.store.create("broken", "Broken skill", body="broken body")
        (self.store.skills_dir / "broken" / "SKILL.md").write_bytes(
            b"---\nname: broken\nnot valid yaml\n---\nbroken malformed live body\n"
        )
        self.store.create("stale", "Stale old description", body="stale oldneedle indexed body")
        self._write_existing("stale", "stale", "Stale old description", "stale oldneedle indexed body")
        self._write_existing("stale", "stale", "Stale new description", "stale newkettle live body")
        self.store.create("deleted", "Deleted skill", body="deleted body")
        shutil.rmtree(self.store.skills_dir / "deleted")
        (self.store.skills_dir / "husk").mkdir()
        self._write_skill(self.store.skills_dir, "unindexed", "unindexed", "Unindexed skill", "unindexed body")
        self._write_skill(self.store.skills_dir, "café", "café", "Café skill", "cafe body")
        self._write_skill(
            self.home / ".agents" / "skills", "shared", "shared", "Shared agent skill", "shared agent body"
        )

    def _expected_scope_rows(self) -> list[dict]:
        global_base = self.store.skills_dir
        agents_base = self.home / ".agents" / "skills"
        return [
            {
                "id": "global",
                "label": "Global",
                "formerly": "",
                "path": str(global_base),
                "physical_root": str(global_base.resolve()),
                "kind": "global",
                "writable": True,
                "availability": "writable",
                "recursive": False,
                "supported": True,
                "consumer": "sneck",
                "exists": True,
                "count": 7,
                "tokens": 108,
                "avg_tokens": 15,
                "max_tokens": 19,
            },
            {
                "id": "agents",
                "label": "Agents",
                "formerly": "",
                "path": str(agents_base),
                "physical_root": str(agents_base.resolve()),
                "kind": "agent",
                "writable": True,
                "availability": "writable",
                "recursive": True,
                "supported": True,
                "consumer": "shared-agent-skills",
                "exists": True,
                "count": 1,
                "tokens": 17,
                "avg_tokens": 17,
                "max_tokens": 17,
            },
        ]

    def _expected_stats_summary(self) -> dict:
        return {
            "all_total": 8,
            "all_tokens": 125,
            "all_avg_tokens": 15,
            "window": "claude",
            "window_tokens": 1_000_000,
            "all_pct_window": 0.0,
            "largest": [
                {"name": "stale", "tokens": 19, "scope": "global"},
                {"name": "shared", "tokens": 17, "scope": "agents"},
                {"name": "shared", "tokens": 17, "scope": "global"},
                {"name": "alpha", "tokens": 15, "scope": "global"},
                {"name": "broken", "tokens": 15, "scope": "global"},
            ],
            "has_tiktoken": False,
        }

    def _expected_duplicates(self) -> list[dict]:
        return [
            {
                "name": "shared",
                "scopes": ["agents", "global"],
                "count": 2,
                "descriptions_differ": True,
                "records": [
                    {
                        "scope": "agents",
                        "scope_label": "Agents",
                        "description": "Shared agent skill",
                        "disabled": False,
                        "tokens": 17,
                        "instance_state": "duplicated",
                        "instance_states": ["duplicated", "divergent"],
                        "effective_state": "unresolved",
                    },
                    {
                        "scope": "global",
                        "scope_label": "Global",
                        "description": "Shared global skill",
                        "disabled": False,
                        "tokens": 17,
                        "instance_state": "duplicated",
                        "instance_states": ["duplicated", "divergent"],
                        "effective_state": "unresolved",
                    },
                ],
            }
        ]

    def _invoke(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--data-dir", str(self.root / "data"), *argv])
        return code, out.getvalue(), err.getvalue()

    def _request(self, path: str, method: str = "GET") -> tuple[int, dict, bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            connection.request(method, path)
            response = connection.getresponse()
            data = response.read()
            headers = dict(response.getheaders())
            return response.status, headers, data
        finally:
            connection.close()

    def _get_json(self, path: str):
        status, _headers, data = self._request(path)
        self.assertEqual(status, 200, data[:300])
        return json.loads(data)

    def _stale_file_hash(self) -> str:
        return hashlib.sha256(
            _skill_text("stale", "Stale new description", "stale newkettle live body")
        ).hexdigest()

    def _assert_global_observation_shape(self, row: dict, *, include_scope: bool) -> None:
        expected_keys = {
            "name", "status", "description", "category", "license", "version",
            "disabled", "added_at", "updated_at", "addressable", "content_hash",
            "metadata_hash", "observed_at", "provenance", "portable_frontmatter",
            "frontmatter_extensions", "malformed", "decode_error", "tokens",
            "tokens_method", "tokens_pct", "chars",
        }
        if include_scope:
            expected_keys |= {"scope", "scope_label"}
        self.assertEqual(set(row), expected_keys)
        # The index still holds the old description/body after an unindexed edit.
        self.assertEqual(row["description"], "Stale old description")
        self.assertNotIn("body", row)
        # Live document observations come from the edited file, like Store.list().
        self.assertEqual(row["content_hash"], self._stale_file_hash())
        self.assertEqual(row["portable_frontmatter"]["description"], "Stale new description")
        self.assertEqual(row["tokens"], 19)
        self.assertEqual(row["chars"], 81)
        self.assertEqual(row["status"], "active")
        self.assertEqual(row["disabled"], 0)
        self.assertEqual(row["category"], "uncategorized")
        self.assertEqual(row["provenance"]["scope"], "global")
        self.assertEqual(row["provenance"]["consumer"], "sneck")
        self.assertEqual(row["provenance"]["path"], str(self.store.skills_dir / "stale"))
        self.assertRegex(row["observed_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        if include_scope:
            self.assertEqual(row["scope"], "global")
            self.assertEqual(row["scope_label"], "Global")


class EdgeLibraryCharacterization(_LibraryCase):
    def test_cli_scopes_stats_and_search_keep_edge_fixture_output(self):
        self._build_edge_library()

        code, out, err = self._invoke("scopes", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        self.assertEqual(json.loads(out), self._expected_scope_rows())

        code, out, err = self._invoke("stats", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        stats = json.loads(out)
        self.assertEqual(stats["total"], 7)
        self.assertEqual(stats["active"], 5)
        self.assertEqual(stats["disabled"], 1)
        self.assertEqual(stats["trashed"], 1)
        self.assertEqual(stats["db_rows"], 7)
        self.assertEqual(stats["categories"], {"uncategorized": 5})
        self.assertGreater(stats["size_bytes"], 0)
        self.assertGreater(stats["db_bytes"], 0)

        code, out, err = self._invoke("stats", "--scope", "all", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        self.assertEqual(
            json.loads(out),
            {"scopes": self._expected_scope_rows(), "all_total": 8},
        )

        code, out, err = self._invoke("search", "oldneedle", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        rows = json.loads(out)
        self.assertEqual([row["name"] for row in rows], ["stale"])
        self._assert_global_observation_shape(rows[0], include_scope=False)

        code, out, err = self._invoke("search", "oldneedle", "--scope", "all", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        rows = json.loads(out)
        self.assertEqual([row["name"] for row in rows], ["stale"])
        self._assert_global_observation_shape(rows[0], include_scope=True)

        code, out, err = self._invoke("search", "oldneedle")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        self.assertEqual(
            out,
            "NAME    CATEGORY        DESCRIPTION             SCORE\n"
            "stale   uncategorized   Stale old description   40\n",
        )

        code, out, err = self._invoke("search", "shared", "--scope", "all", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        self.assertEqual(
            [(row["scope"], row["name"]) for row in json.loads(out)],
            [("global", "shared"), ("agents", "shared")],
        )

        for term in ("newkettle", "gone", "deleted", "unindexed", "Unindexed skill"):
            with self.subTest(term=term):
                for scope_args in ((), ("--scope", "all")):
                    code, out, err = self._invoke("search", term, *scope_args, "--json")
                    self.assertEqual((code, err), (cli.EXIT_OK, ""))
                    self.assertEqual(json.loads(out), [])

        code, out, err = self._invoke("search", "parked", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        self.assertEqual([row["name"] for row in json.loads(out)], ["parked"])

    def test_rest_scopes_stats_search_and_doctor_keep_edge_fixture_output(self):
        self._build_edge_library()
        expected_scopes = self._expected_scope_rows()

        self.assertEqual(self._get_json("/api/scopes"), expected_scopes)
        self.assertEqual(scopes.list_scopes(records=scopes.list_all()), expected_scopes)

        stats = self._get_json("/api/stats")
        self.assertEqual(stats["scopes"], expected_scopes)
        for key, value in self._expected_stats_summary().items():
            self.assertEqual(stats[key], value, key)
        self.assertEqual(stats["total"], 7)
        self.assertEqual(stats["active"], 5)
        self.assertEqual(stats["disabled"], 1)
        self.assertEqual(stats["trashed"], 1)
        self.assertIn("about", stats)

        expected_summary = self._expected_stats_summary()
        summary = inventory.stats_summary("claude")
        self.assertEqual(summary["scopes"], expected_scopes)
        for key, value in expected_summary.items():
            self.assertEqual(summary[key], value, key)

        rows = self._get_json("/api/search?q=oldneedle")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].pop("tags"), [])
        self._assert_global_observation_shape(rows[0], include_scope=True)

        for scope in ("global", "all"):
            with self.subTest(scope=scope):
                rows = self._get_json("/api/search?q=" + "oldneedle" + "&scope=" + scope)
                self.assertEqual([row["name"] for row in rows], ["stale"])
                self.assertEqual(rows[0].pop("tags"), [])
                self._assert_global_observation_shape(rows[0], include_scope=True)

        empty_query = self._get_json("/api/search?q=")
        self.assertEqual(
            [row["name"] for row in empty_query],
            ["alpha", "broken", "parked", "shared", "stale"],
        )
        self.assertTrue(all(row["scope"] == "global" for row in empty_query))
        self.assertTrue(all("body" not in row for row in empty_query))
        self.assertTrue(all(row["tags"] == [] for row in empty_query))

        merged = self._get_json("/api/search?q=shared&scope=all")
        self.assertEqual(
            [(row["scope"], row["name"]) for row in merged],
            [("global", "shared"), ("agents", "shared")],
        )

        for term in ("newkettle", "gone", "deleted", "unindexed"):
            with self.subTest(term=term):
                self.assertEqual(self._get_json("/api/search?q=" + term), [])
                self.assertEqual(
                    self._get_json("/api/search?q=" + term + "&scope=all"), []
                )

        report = doctor.doctor_report(self.store, "all")
        self.assertEqual(report["scopes"], expected_scopes)
        self.assertEqual(report["duplicates"], self._expected_duplicates())
        self.assertFalse(
            [item for item in report.get("degraded", []) if item.get("section") == "scopes/duplicates"]
        )

        code, out, err = self._invoke("doctor", "--scope", "all", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        cli_report = json.loads(out)
        self.assertEqual(cli_report["scopes"], expected_scopes)
        self.assertEqual(cli_report["duplicates"], self._expected_duplicates())

    def test_invalid_paging_is_rejected_before_any_scan(self):
        cases = (
            ("/api/skills?limit=0", "limit must be at least 1"),
            ("/api/skills?scope=all&limit=0", "limit must be at least 1"),
            ("/api/skills?limit=abc", "limit must be a whole number"),
            ("/api/skills?scope=all&offset=abc", "offset must be a whole number"),
            ("/api/skills?limit=0&offset=abc", "limit must be at least 1"),
            ("/api/skills?scope=all&page=2", "paging parameter(s) page are not supported"),
            ("/api/skills?limit=0&body=2", "body must be 0 or 1"),
        )
        with mock.patch.object(self.store, "list", side_effect=AssertionError("unexpected scan")), \
                mock.patch.object(scopes, "list_all", side_effect=AssertionError("unexpected scan")), \
                mock.patch.object(scopes, "search_all", side_effect=AssertionError("unexpected scan")), \
                mock.patch.object(scopes, "scan_scope", side_effect=AssertionError("unexpected scan")):
            for path, message in cases:
                with self.subTest(path=path):
                    status, _headers, data = self._request(path)
                    self.assertEqual(status, 400, data[:300])
                    payload = json.loads(data)
                    self.assertEqual(payload["code"], "bad_request")
                    self.assertIn(message, payload["error"])


class EmptyLibraryCharacterization(_LibraryCase):
    def _empty_global_row(self) -> dict:
        base = self.store.skills_dir
        return {
            "id": "global",
            "label": "Global",
            "formerly": "",
            "path": str(base),
            "physical_root": str(base.resolve()),
            "kind": "global",
            "writable": True,
            "availability": "writable",
            "recursive": False,
            "supported": True,
            "consumer": "sneck",
            "exists": True,
            "count": 0,
            "tokens": 0,
            "avg_tokens": 0,
            "max_tokens": 0,
        }

    def test_empty_library_cli_rest_and_doctor_output(self):
        expected = [self._empty_global_row()]
        self.assertEqual(scopes.list_scopes(), expected)

        code, out, err = self._invoke("scopes", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        self.assertEqual(json.loads(out), expected)

        code, out, err = self._invoke("stats", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        stats = json.loads(out)
        self.assertEqual(
            {key: stats[key] for key in ("total", "active", "disabled", "trashed", "db_rows", "categories")},
            {"total": 0, "active": 0, "disabled": 0, "trashed": 0, "db_rows": 0, "categories": {}},
        )

        code, out, err = self._invoke("stats", "--scope", "all", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        self.assertEqual(json.loads(out), {"scopes": expected, "all_total": 0})

        code, out, err = self._invoke("search", "alpha", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        self.assertEqual(json.loads(out), [])

        self.assertEqual(self._get_json("/api/scopes"), expected)
        payload = self._get_json("/api/stats")
        self.assertEqual(payload["scopes"], expected)
        self.assertEqual(payload["all_total"], 0)
        self.assertEqual(payload["all_tokens"], 0)
        self.assertEqual(payload["all_avg_tokens"], 0)
        self.assertEqual(payload["window_tokens"], 1_000_000)
        self.assertEqual(payload["all_pct_window"], 0.0)
        self.assertEqual(payload["largest"], [])
        self.assertEqual(self._get_json("/api/search?q=alpha"), [])
        self.assertEqual(self._get_json("/api/search?q="), [])

        report = doctor.doctor_report(self.store, "all")
        self.assertEqual(report["scopes"], expected)
        self.assertEqual(report["duplicates"], [])
        self.assertFalse(
            [item for item in report.get("degraded", []) if item.get("section") == "scopes/duplicates"]
        )

        code, out, err = self._invoke("doctor", "--scope", "all", "--json")
        self.assertEqual((code, err), (cli.EXIT_OK, ""))
        report = json.loads(out)
        self.assertEqual(report["scopes"], expected)
        self.assertEqual(report["duplicates"], [])


if __name__ == "__main__":
    unittest.main()
