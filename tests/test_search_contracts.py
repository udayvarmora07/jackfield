"""Hermetic search complexity, ranking, and adapter contract regressions."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import contextlib
import io
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from sneck import context
from sneck import cli, scopes
from sneck.search import MAX_SEARCH_LENGTH, compile_wildcard, rank_results, score_match
from sneck.store import Store, StoreError
from sneck.webapp import WebAppServer


class SearchContractCase(unittest.TestCase):
    """Use isolated global and agent roots for every search contract."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old_home = os.environ.get("HOME")
        self.old_data = os.environ.get("SNECK_DATA")
        os.environ["HOME"] = self.tmp.name
        os.environ["SNECK_DATA"] = str(Path(self.tmp.name) / "data")
        self.store = Store()
        self.store.init_db()
        context.set_active_store(self.store)
        self.addCleanup(context.set_active_store, None)
        self.addCleanup(self._restore_environment)

    def _restore_environment(self) -> None:
        if self.old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.old_home
        if self.old_data is None:
            os.environ.pop("SNECK_DATA", None)
        else:
            os.environ["SNECK_DATA"] = self.old_data

    def add_global_fixtures(self) -> None:
        self.store.create("zeta", "Exact zeta skill", body="ordinary body")
        self.store.create("a-zeta", "Prefix zeta skill", body="ordinary body")
        self.store.create(
            "global-body",
            "Global body fixture",
            body="A distinctive needle appears only in this body.",
        )
        self.store.create(
            "global-description",
            "A distinctive needle appears in this description",
            body="ordinary body",
        )
        self.store.create("deploy-global", "Global deployment skill")

    def add_agent_fixtures(self) -> None:
        scopes.create_skill(
            "agents",
            "agent-body",
            "Agent body fixture",
            body="A distinctive needle appears only in the agent body.",
        )
        scopes.create_skill("agents", "agent-alpha", "Agent alpha skill", body="ordinary body")
        scopes.create_skill("agents", "deploy-agent", "Agent deployment skill")


class WildcardComplexityTests(SearchContractCase):
    def test_repeated_stars_are_collapsed_and_alternating_stars_are_bounded(self):
        repeated = compile_wildcard("a" + "*" * 198 + "b")
        self.assertTrue(repeated.fullmatch("a value between b"))

        with self.assertRaisesRegex(ValueError, r"too many '\*'"):
            compile_wildcard("*a" * 11)
        with self.assertRaisesRegex(ValueError, r"too many '\*'"):
            compile_wildcard("*?" * 11)

    def test_query_length_and_star_caps_have_clean_store_and_scope_errors(self):
        self.add_global_fixtures()
        for query in ("x" * 201, "*a" * 11):
            with self.subTest(query=query):
                with self.assertRaises(StoreError) as store_error:
                    self.store.search(query)
                self.assertNotIn("Traceback", str(store_error.exception))
                with self.assertRaises(StoreError) as scope_error:
                    scopes.search_all(query, scope_id="all")
                self.assertNotIn("Traceback", str(scope_error.exception))

    def test_boundary_length_and_star_count_are_accepted(self):
        self.assertIsNotNone(compile_wildcard("x" * 200))
        self.assertIsNotNone(compile_wildcard("*a" * 10))


class WildcardMatchingTests(unittest.TestCase):
    """Matching cost stays linear and keeps the plain ``.*``/``.`` meaning."""

    def test_adversarial_patterns_finish_in_bounded_time(self):
        # A child process, because a runaway match holds the GIL and cannot be
        # interrupted from this one, and SIGALRM does not exist on Windows.
        probe = r"""
from sneck.search import compile_wildcard, rank_results

def score(field, text, term):
    ranked = rank_results([{"name": "v", field: text}], term)
    return [s for _, s in ranked]

long_line = "a" * 200000
many_lines = ("a" * 1000 + "\n") * 200
assert score("description", "a" * 1024, "a*a*a*b") == []
assert score("description", "a" * 200, "a*a*a*a*b") == []
for term in ("a*b", "*b", "a*a*a*b", "a*" * 10 + "b", "*a" * 9 + "*b",
             "a?*a?*a?*b", "a\n*a*a*b"):
    for text in (long_line, many_lines):
        assert score("body", text, term) == [], term
        assert not compile_wildcard(term).fullmatch(text), term
assert score("body", long_line + "b", "a*a*a*b") == [40]
"""
        root = Path(__file__).resolve().parent.parent
        try:
            done = subprocess.run(
                [sys.executable, "-B", "-c", probe],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            self.fail("wildcard matching did not finish: backtracking is back")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_matches_agree_with_the_naive_translation(self):
        def naive(pattern):
            return re.compile(
                "".join(
                    ".*" if c == "*" else "." if c == "?" else re.escape(c)
                    for c in re.sub(r"\*+", "*", pattern)
                ),
                re.IGNORECASE,
            )

        rng = random.Random(20261203)
        for _ in range(4000):
            pattern = "".join(rng.choices("aAb.*?\n", k=rng.randint(0, 8)))
            text = "".join(rng.choices("aAbB.\n", k=rng.randint(0, 14)))
            expected, actual = naive(pattern), compile_wildcard(pattern)
            with self.subTest(pattern=pattern, text=text):
                self.assertEqual(bool(actual.search(text)), bool(expected.search(text)))
                self.assertEqual(
                    bool(actual.fullmatch(text)), bool(expected.fullmatch(text))
                )


class SearchRankingTests(SearchContractCase):
    def test_exact_ranking_is_stable_and_literal(self):
        records = [
            {"name": "my-alpha", "description": "ordinary", "body": "ordinary"},
            {"name": "Alpha", "description": "ordinary", "body": "ordinary"},
            {"name": "docs", "description": "alpha in docs", "body": "ordinary"},
            {"name": "body-hit", "description": "ordinary", "body": "alpha in body"},
            {"name": "alpha-tool", "description": "ordinary", "body": "ordinary"},
        ]
        ranked = rank_results(records, "alpha")
        self.assertEqual(
            [(record["name"], score) for record, score in ranked],
            [
                ("Alpha", 100),
                ("alpha-tool", 80),
                ("my-alpha", 70),
                ("body-hit", 40),
                ("docs", 40),
            ],
        )

    def test_body_matching_is_included_in_store_search(self):
        self.add_global_fixtures()
        self.assertEqual(
            [record["name"] for record in self.store.search("needle")],
            ["global-body", "global-description"],
        )


class SearchRecordLoadingTests(SearchContractCase):
    def test_a_global_search_does_not_fetch_each_skill(self):
        """``Store.get()`` per row re-reads every document for fields search drops."""
        self.add_global_fixtures()
        with mock.patch.object(self.store, "get", wraps=self.store.get) as get:
            rows = scopes.search_all("needle", scope_id="global")
        self.assertEqual([r["name"] for r in rows], ["global-body", "global-description"])
        get.assert_not_called()

    def test_an_unresynced_disk_edit_is_not_searchable_yet(self):
        """Bodies come from the index, so this route agrees with ``Store.search``."""
        self.add_global_fixtures()
        path = Path(self.store.skills_dir) / "global-body" / "SKILL.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn("needle", text)
        path.write_text(text.replace("needle", "kettle"), encoding="utf-8")
        self.assertEqual(scopes.search_all("kettle", scope_id="global"), [])
        self.assertEqual(
            [r["name"] for r in scopes.search_all("needle", scope_id="global")],
            ["global-body", "global-description"],
        )


class ScopeAndCliSearchTests(SearchContractCase):
    def test_global_agent_and_merged_search_match_body_and_preserve_ranking(self):
        self.add_global_fixtures()
        self.add_agent_fixtures()

        self.assertEqual(
            [record["name"] for record in scopes.search_all("needle", scope_id="global")],
            ["global-body", "global-description"],
        )
        self.assertEqual(
            [record["name"] for record in scopes.search_all("needle", scope_id="agents")],
            ["agent-body"],
        )
        merged = scopes.search_all("needle", scope_id="all")
        self.assertEqual(
            [(record["scope"], record["name"]) for record in merged],
            [("agents", "agent-body"), ("global", "global-body"), ("global", "global-description")],
        )
        self.assertEqual(
            [record["name"] for record in scopes.search_all("zeta", scope_id="global")],
            ["zeta", "a-zeta"],
        )

    def _invoke_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--data-dir", str(Path(self.tmp.name) / "data"), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_cli_global_agent_and_merged_search_are_bounded_and_clean(self):
        self.add_global_fixtures()
        self.add_agent_fixtures()

        code, out, err = self._invoke_cli(["search", "needle", "--json"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual([row["name"] for row in json.loads(out)], ["global-body", "global-description"])
        self.assertEqual(err, "")

        code, out, err = self._invoke_cli(["search", "needle", "--scope", "agents", "--json"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual([row["name"] for row in json.loads(out)], ["agent-body"])
        self.assertEqual(err, "")

        code, out, err = self._invoke_cli(["search", "needle", "--scope", "all", "--json"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(
            [(row["scope"], row["name"]) for row in json.loads(out)],
            [("agents", "agent-body"), ("global", "global-body"), ("global", "global-description")],
        )
        self.assertEqual(err, "")

        for query in ("x" * 201, "*a" * 11):
            code, out, err = self._invoke_cli(["search", query, "--json"])
            self.assertEqual(code, cli.EXIT_ERROR)
            self.assertEqual(out, "")
            self.assertNotIn("unexpected error", err.lower())
            self.assertNotIn("traceback", err.lower())

    def test_cli_search_uses_requested_data_dir_for_global_and_merged_scopes(self):
        with tempfile.TemporaryDirectory() as root:
            requested_base = Path(root) / "requested"
            other_base = Path(root) / "other"
            requested = Store(requested_base / "sneck")
            other = Store(other_base / "sneck")
            requested.init_db()
            other.init_db()
            requested.create("requested-only", "needle in requested data")
            other.create("wrong-only", "needle in another data dir")
            scopes.create_skill("agents", "agent-only", "needle in agent scope")
            context.set_active_store(other)
            self.addCleanup(context.set_active_store, self.store)

            def invoke(data_dir: Path, *extra: str):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(
                        ["--data-dir", str(data_dir), "search", "needle", "--json", *extra]
                    )
                return code, json.loads(out.getvalue()), err.getvalue()

            code, rows, err = invoke(requested_base)
            self.assertEqual(code, cli.EXIT_OK)
            self.assertEqual([row["name"] for row in rows], ["requested-only"])
            self.assertEqual(err, "")

            code, rows, err = invoke(requested_base, "--scope", "all")
            self.assertEqual(code, cli.EXIT_OK)
            self.assertEqual(
                [(row["scope"], row["name"]) for row in rows],
                [("agents", "agent-only"), ("global", "requested-only")],
            )
            self.assertEqual(err, "")


class RestSearchContractTests(SearchContractCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_global_fixtures()
        self.add_agent_fixtures()
        self.server = WebAppServer(self.store, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=5)

    def _get_json(self, path: str):
        with urllib.request.urlopen(self.server.url.rstrip("/") + path) as response:
            return response.status, json.loads(response.read())

    def _assert_http_error(self, path: str, message: str) -> None:
        with self.assertRaises(urllib.error.HTTPError) as context:
            urllib.request.urlopen(self.server.url.rstrip("/") + path)
        self.assertEqual(context.exception.code, 400)
        payload = json.loads(context.exception.read())
        self.assertEqual(payload, {"error": message, "code": "bad_request"})

    def test_rest_global_agent_and_merged_search_match_body(self):
        for scope, expected in (
            ("global", ["global-body"]),
            ("agents", ["agent-body"]),
            ("all", ["agent-body", "global-body"]),
        ):
            with self.subTest(scope=scope):
                _, rows = self._get_json(
                    "/api/search?q=" + quote("only in") + "&scope=" + scope
                )
                self.assertEqual([row["name"] for row in rows], expected)

    def test_rest_two_servers_keep_global_and_merged_search_isolated(self):
        term = "isolation-needle"
        self.store.create("server-a-only", term)
        scopes.create_skill("agents", "agent-isolation", "Agent isolation skill", body=term)

        store_b = Store(Path(self.tmp.name) / "data-b" / "sneck")
        store_b.init_db()
        store_b.create("server-b-only", term)
        server_b = WebAppServer(store_b, port=0)
        thread_b = threading.Thread(target=server_b.serve_forever, daemon=True)
        thread_b.start()

        def stop_server_b() -> None:
            server_b.shutdown()
            thread_b.join(timeout=5)

        self.addCleanup(stop_server_b)

        for server, own_global in (
            (self.server, "server-a-only"),
            (server_b, "server-b-only"),
        ):
            with self.subTest(server=own_global):
                base = server.url.rstrip("/")
                for endpoint in ("/api/search", "/api/skills"):
                    with self.subTest(endpoint=endpoint, scope="global"):
                        _, rows = self._get_json_from(
                            base + endpoint + "?scope=global&q=" + quote(term)
                        )
                        self.assertEqual([row["name"] for row in rows], [own_global])
                    with self.subTest(endpoint=endpoint, scope="all"):
                        _, rows = self._get_json_from(
                            base + endpoint + "?scope=all&q=" + quote(term)
                        )
                        self.assertEqual(
                            [(row["scope"], row["name"]) for row in rows],
                            [("agents", "agent-isolation"), ("global", own_global)],
                        )

    def _get_json_from(self, url: str):
        with urllib.request.urlopen(url) as response:
            return response.status, json.loads(response.read())

    def test_rest_query_length_and_star_complexity_return_bounded_json_errors(self):
        self._assert_http_error(
            "/api/search?q=" + quote("x" * 201),
            "search query too long",
        )
        self._assert_http_error(
            "/api/search?q=" + quote("*a" * 11),
            "wildcard pattern has too many '*' (max 10)",
        )
        self._assert_http_error(
            "/api/skills?scope=all&q=" + quote("x" * 201),
            "search query too long",
        )


class SearchRankedContractTests(SearchContractCase):
    def test_search_ranked_accepts_a_query_at_the_maximum_length(self):
        self.store.create("alpha", "Alpha skill")
        term = "a" * MAX_SEARCH_LENGTH
        try:
            rows = scopes.search_ranked(term, scope_id="global")
        except Exception as exc:
            self.fail(f"search_ranked raised {type(exc).__name__}: {exc}")
        self.assertEqual(rows, [])
        with self.assertRaises(StoreError):
            scopes.search_ranked("a" * (MAX_SEARCH_LENGTH + 1), scope_id="global")

    def test_empty_query_returns_every_row_with_score_zero(self):
        self.store.create("beta", "Beta skill")
        self.store.create("alpha", "Alpha skill")
        rows = scopes.search_ranked("", scope_id="global")
        self.assertEqual(
            [(row["name"], score) for row, score in rows],
            [("alpha", 0), ("beta", 0)],
        )

    def test_ranking_ties_use_lowercase_name_order(self):
        root = Path(scopes.scope_by_id("agents").base)
        root.mkdir(parents=True)
        for name in ("[", "a"):
            folder = root / name
            folder.mkdir()
            (folder / "SKILL.md").write_text(
                "---\nname: tie\ndescription: shared-tie-word\n---\nbody\n",
                encoding="utf-8",
            )
        rows = scopes.search_ranked("shared-tie-word", scope_id="agents")
        self.assertEqual(
            [(row["name"], score) for row, score in rows],
            [("[", 40), ("a", 40)],
        )

    def test_global_and_agent_rows_keep_the_documented_body_shape(self):
        self.store.create(
            "global-hit", "Global skill", body="search-needle in body"
        )
        scopes.create_skill(
            "agents", "agent-hit", "Agent skill", body="search-needle in body"
        )
        global_rows = scopes.search_ranked("search-needle", scope_id="global")
        self.assertEqual([row["name"] for row, _ in global_rows], ["global-hit"])
        self.assertNotIn("body", global_rows[0][0])
        agent_rows = scopes.search_ranked("search-needle", scope_id="agents")
        self.assertEqual([row["name"] for row, _ in agent_rows], ["agent-hit"])
        self.assertEqual(agent_rows[0][0].get("body"), "search-needle in body\n")

    def test_search_ranked_reads_global_rows_from_the_given_store(self):
        requested = Store(Path(self.tmp.name) / "requested")
        requested.init_db()
        requested.create("requested-only", "Requested needle skill")
        other = Store(Path(self.tmp.name) / "other")
        other.init_db()
        other.create("wrong-only", "Other needle skill")
        for scope_id in ("global", "all"):
            with self.subTest(scope=scope_id):
                with context.bound_store(other):
                    rows = scopes.search_ranked(
                        "needle", scope_id=scope_id, store=requested
                    )
                self.assertEqual(
                    [row["name"] for row, _ in rows], ["requested-only"]
                )


class SearchAllContractTests(SearchContractCase):
    def test_find_skill_defaults_to_all_scopes_and_accepts_empty_scope(self):
        scopes.create_skill("agents", "only-agent", "Agent only skill")
        for kwargs in ({}, {"scope_id": ""}):
            with self.subTest(kwargs=kwargs):
                try:
                    record = scopes.find_skill("only-agent", **kwargs)
                except Exception as exc:
                    self.fail(
                        f"find_skill('only-agent', {kwargs}) raised "
                        f"{type(exc).__name__}: {exc}"
                    )
                self.assertEqual(record.get("scope"), "agents")
                self.assertEqual(record.get("name"), "only-agent")

    def test_search_all_reads_from_the_store_it_is_given(self):
        requested = Store(Path(self.tmp.name) / "requested-all")
        requested.init_db()
        requested.create("requested-only", "Requested needle skill")
        other = Store(Path(self.tmp.name) / "other-all")
        other.init_db()
        other.create("wrong-only", "Other needle skill")
        with context.bound_store(other):
            rows = scopes.search_all(
                "needle", scope_id="global", store=requested
            )
        self.assertEqual([row["name"] for row in rows], ["requested-only"])

    def _concurrent_search_pair(self, first, second):
        original = scopes.search_ranked
        entered = threading.Event()
        release = threading.Event()
        owner_called = []
        results: dict = {}
        errors: list = []

        def blocked(*args, **kwargs):
            if not owner_called:
                owner_called.append(1)
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("test did not release the first search")
            return original(*args, **kwargs)

        def run(key, call):
            try:
                results[key] = call()
            except BaseException as exc:
                errors.append((key, exc))

        second_done = threading.Event()

        def run_second():
            try:
                results["second"] = second()
            except BaseException as exc:
                errors.append(("second", exc))
            finally:
                second_done.set()

        self.addCleanup(release.set)
        with mock.patch.object(scopes, "search_ranked", side_effect=blocked):
            first_thread = threading.Thread(target=run, args=("first", first))
            first_thread.start()
            second_thread = None
            try:
                self.assertTrue(entered.wait(5), "first search did not start")
                second_thread = threading.Thread(target=run_second)
                second_thread.start()
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and not second_done.is_set():
                    with scopes._SCOPE_READ_FLIGHTS_LOCK:
                        joined = any(
                            flight.get("waiters", 0)
                            for flight in scopes._SCOPE_READ_FLIGHTS.values()
                        )
                    if joined:
                        break
                    time.sleep(0.005)
            finally:
                release.set()
                first_thread.join(10)
                if second_thread is not None:
                    second_thread.join(10)
        self.assertFalse(
            first_thread.is_alive()
            or (second_thread is not None and second_thread.is_alive()),
            "search threads did not finish",
        )
        self.assertFalse(errors, errors)
        return results["first"], results["second"]

    def test_concurrent_searches_with_different_keys_stay_separate(self):
        self.store.create("alpha-only", "Alpha skill", body="alpha-term")
        self.store.create("beta-only", "Beta skill", body="beta-term")
        self.store.create(
            "global-hit", "Global skill", body="shared-scope-term"
        )
        scopes.create_skill(
            "agents", "agent-hit", "Agent skill", body="shared-scope-term"
        )
        store_a = Store(Path(self.tmp.name) / "search-a")
        store_a.init_db()
        store_a.create("only-a", "needle-shared description")
        store_b = Store(Path(self.tmp.name) / "search-b")
        store_b.init_db()
        store_b.create("only-b", "needle-shared description")
        cases = (
            (
                "term",
                lambda: scopes.search_all(
                    "alpha-term", scope_id="global", store=self.store
                ),
                lambda: scopes.search_all(
                    "beta-term", scope_id="global", store=self.store
                ),
                ["alpha-only"],
                ["beta-only"],
            ),
            (
                "data-root",
                lambda: scopes.search_all(
                    "needle-shared", scope_id="global", store=store_a
                ),
                lambda: scopes.search_all(
                    "needle-shared", scope_id="global", store=store_b
                ),
                ["only-a"],
                ["only-b"],
            ),
            (
                "scope",
                lambda: scopes.search_all(
                    "shared-scope-term", scope_id="global", store=self.store
                ),
                lambda: scopes.search_all(
                    "shared-scope-term", scope_id="agents", store=self.store
                ),
                ["global-hit"],
                ["agent-hit"],
            ),
        )
        for label, first_call, second_call, first_names, second_names in cases:
            with self.subTest(key=label):
                first, second = self._concurrent_search_pair(
                    first_call, second_call
                )
                self.assertEqual(
                    [row["name"] for row in first], first_names
                )
                self.assertEqual(
                    [row["name"] for row in second], second_names
                )


def _score_with_patterns_only(record: dict, term: str) -> int:
    """The ranking rule written with ignore-case patterns and no short cut."""
    pattern = "".join({"*": ".*", "?": "."}.get(char, re.escape(char)) for char in term)
    name, low = record["name"], term.lower()
    found = [bool(re.search(pattern, record[key], re.IGNORECASE)) for key in ("name", "description", "category", "body")]
    steps = (
        (name.lower() == low, 100), (re.fullmatch(pattern, name, re.IGNORECASE), 90),
        (name.lower().startswith(low), 80), (found[0], 70), (low in name.lower(), 60),
        (found[1], 40), (found[2], 30), (found[3], 40),
        (low in record["description"].lower(), 25), (low in record["body"].lower(), 25),
    )
    return next((score for hit, score in steps if hit), 0)


class PlainWordSearchTests(unittest.TestCase):
    """A plain word is found by one lowercase check with the same ranking."""

    def test_only_the_listed_characters_match_an_ascii_letter(self):
        letters = re.compile("[a-z]", re.IGNORECASE)
        special = [
            char for char in map(chr, range(128, sys.maxunicode + 1))
            if letters.search(char) or any(low.isascii() for low in char.lower())
        ]
        self.assertEqual("\u0130\u0131\u017f\u212a", "".join(special))

    def test_scores_match_the_pattern_only_rule(self):
        pieces = ["react", "React", "REACT", "skill", "\u017fkill", "\u212aey", "key", "\u0130n", "\u0131n", "in",
                  "\u2014", "stra\u00dfe", "\U0001f600", "\n", " ", ".", "a.b", "c++"]
        terms = ["react", "ReAct", "skill", "key", "in", ".", "a.b", "c++", "stra\u00dfe", "\u0130n", "\u017f",
                 "re*t", "s?ill", "k", "i", " "]
        source = random.Random(7)
        hits = 0
        for _ in range(1500):
            record = {
                key: "".join(source.choices(pieces, k=source.randrange(size)))
                for key, size in (("name", 3), ("description", 5), ("category", 2), ("body", 8))
            }
            for term in terms:
                score = score_match(record, compile_wildcard(term), term)
                self.assertEqual(_score_with_patterns_only(record, term), score, (term, record))
                hits += score > 0
        self.assertGreater(hits, 1000)

    def test_a_plain_word_never_runs_the_slow_pattern(self):
        record = {"name": "demo", "description": "one \u2014", "category": "tools", "body": "two \u2014 React"}
        for term, expected in (("react", 40), ("absent", 0)):
            matcher = compile_wildcard(term)
            with mock.patch.object(matcher, "_search") as pattern:
                self.assertEqual(expected, score_match(record, matcher, term))
            pattern.search.assert_not_called()

    def test_a_missing_word_is_not_looked_for_twice(self):
        matcher = compile_wildcard("absent")
        for text in ("one", "one \u2014"):
            with self.subTest(text=text):
                self.assertFalse(matcher.lowercase_only(text, "n"))
        self.assertTrue(matcher.lowercase_only("\u212aey", "key"))


if __name__ == "__main__":
    unittest.main()
