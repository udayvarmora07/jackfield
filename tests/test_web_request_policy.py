"""The request-security policy, called directly (SEC-1).

The web tests reach ``validate_request`` through HTTP, which never pinned its
exact decisions: the weekly mutation run (2026-12-12) left most of its
mutants alive. These tests state the policy one rule at a time, with the
status and the reason each refusal must carry.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import unittest

from sneck.web_security import RequestError, is_loopback_host, url_host, validate_request

HOSTS = {"127.0.0.1:8765", "localhost:8765"}
ORIGINS = {"http://127.0.0.1:8765", "http://localhost:8765"}


def _refusal(headers: dict) -> tuple[int, str]:
    try:
        validate_request(headers, HOSTS, ORIGINS)
    except RequestError as exc:
        return exc.status, str(exc)
    return 0, ""


class RequestPolicyTests(unittest.TestCase):
    def test_a_known_host_with_no_browser_headers_is_allowed(self):
        self.assertEqual(_refusal({"Host": "127.0.0.1:8765"}), (0, ""))

    def test_a_missing_or_unknown_host_is_refused(self):
        for headers in ({}, {"Host": "evil.example:8765"}, {"Host": "127.0.0.1:9999"}, {"Host": " 127.0.0.1:8765"}):
            with self.subTest(headers=headers):
                self.assertEqual(_refusal(headers), (403, "invalid Host header"))

    def test_cross_site_fetch_metadata_is_refused_in_any_case_or_padding(self):
        for value in ("cross-site", "Cross-Site", "  CROSS-SITE "):
            with self.subTest(value=value):
                self.assertEqual(_refusal({"Host": "localhost:8765", "Sec-Fetch-Site": value}),
                                 (403, "cross-origin request rejected"))
        for value in ("same-origin", "same-site", "none", ""):
            with self.subTest(value=value):
                self.assertEqual(_refusal({"Host": "localhost:8765", "Sec-Fetch-Site": value}), (0, ""))

    def test_an_origin_must_be_an_allowed_origin_exactly(self):
        allowed = ("http://127.0.0.1:8765", "http://127.0.0.1:8765/", "http://localhost:8765")
        for origin in allowed:
            with self.subTest(origin=origin):
                self.assertEqual(_refusal({"Host": "localhost:8765", "Origin": origin}), (0, ""))
        refused = ("http://evil.example", "https://127.0.0.1:8765", "http://127.0.0.1:8765/path",
                   "127.0.0.1:8765", "null", "http://127.0.0.1:87650")
        for origin in refused:
            with self.subTest(origin=origin):
                self.assertEqual(_refusal({"Host": "localhost:8765", "Origin": origin}),
                                 (403, "cross-origin request rejected"))

    def test_a_referer_is_judged_by_its_scheme_and_host_only(self):
        for referer in ("http://127.0.0.1:8765/#/skills", "http://localhost:8765/api/skills?x=1"):
            with self.subTest(referer=referer):
                self.assertEqual(_refusal({"Host": "localhost:8765", "Referer": referer}), (0, ""))
        for referer in ("http://evil.example/http://127.0.0.1:8765", "https://localhost:8765/",
                        "/relative/path", "localhost:8765/x"):
            with self.subTest(referer=referer):
                self.assertEqual(_refusal({"Host": "localhost:8765", "Referer": referer}),
                                 (403, "cross-origin request rejected"))

    def test_both_origin_and_referer_must_pass(self):
        good, bad = "http://localhost:8765", "http://evil.example"
        self.assertEqual(_refusal({"Host": "localhost:8765", "Origin": good, "Referer": bad + "/x"})[0], 403)
        self.assertEqual(_refusal({"Host": "localhost:8765", "Origin": bad, "Referer": good + "/x"})[0], 403)
        self.assertEqual(_refusal({"Host": "localhost:8765", "Origin": good, "Referer": good + "/x"})[0], 0)

    def test_empty_origin_and_referer_count_as_absent(self):
        self.assertEqual(_refusal({"Host": "localhost:8765", "Origin": "", "Referer": ""}), (0, ""))

    def test_the_host_check_runs_before_the_origin_check(self):
        self.assertEqual(_refusal({"Host": "evil.example", "Origin": "http://evil.example"}),
                         (403, "invalid Host header"))


class LoopbackHelperTests(unittest.TestCase):
    def test_loopback_names_and_addresses(self):
        for host in ("localhost", " LOCALHOST ", "127.0.0.1", "127.8.9.10", "::1"):
            with self.subTest(host=host):
                self.assertTrue(is_loopback_host(host))
        for host in ("0.0.0.0", "192.168.1.1", "::", "localhost.evil.example", "", "[::1]"):
            with self.subTest(host=host):
                self.assertFalse(is_loopback_host(host))

    def test_url_host_brackets_only_ipv6(self):
        self.assertEqual(url_host("::1"), "[::1]")
        self.assertEqual(url_host("127.0.0.1"), "127.0.0.1")
        self.assertEqual(url_host("localhost"), "localhost")


if __name__ == "__main__":
    unittest.main()


_TCP_HEADER = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
_LOCAL, _REMOTE = "0100007F:9C40", "0100007F:0050"  # 127.0.0.1:40000 -> 127.0.0.1:80


class PeerOwnershipGapTests(unittest.TestCase):
    """Cases the mutation run showed the peer-user tests were not pinning."""

    def setUp(self):
        import tempfile
        from pathlib import Path

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _table(self, name: str, body: str) -> str:
        path = self.dir / name
        path.write_text(body, encoding="ascii")
        return str(path)

    def _owner(self, *tables: str):
        from sneck.web_security import connection_owner_uid

        return connection_owner_uid(("127.0.0.1", 40000), ("127.0.0.1", 80), tables=tables)

    def test_an_empty_table_means_unknown(self):
        self.assertIsNone(self._owner(self._table("empty", "")))

    def test_a_short_row_is_skipped_and_an_eight_field_row_is_read(self):
        short = self._table("short", _TCP_HEADER + f"0: {_LOCAL} {_REMOTE} 01 0 0 0\n")
        self.assertIsNone(self._owner(short))
        exact = self._table("exact", _TCP_HEADER + f"0: {_LOCAL} {_REMOTE} 01 0 0 0 4242\n")
        self.assertEqual(self._owner(exact), 4242)

    def test_an_unreadable_table_does_not_stop_the_search(self):
        found = self._table("tcp6", _TCP_HEADER + f"0: {_LOCAL} {_REMOTE} 01 0 0 0 777 0 1\n")
        self.assertEqual(self._owner(str(self.dir / "missing"), found), 777)

    def test_every_ipv6_word_uses_exactly_four_bytes(self):
        from sneck.web_security import _proc_address

        self.assertEqual(_proc_address("2001:db8:ff00::1", 80),
                         "B80D0120000000FF0000000001000000:0050")
        self.assertEqual(_proc_address("127.0.0.1", 80), "0100007F:0050")
        self.assertIsNone(_proc_address("not-an-address", 80))

    def test_another_users_connection_is_refused_with_its_reason(self):
        import os
        from unittest import mock
        from sneck import web_security

        if not hasattr(os, "getuid"):
            self.skipTest("no POSIX user ids")
        with mock.patch.object(web_security, "connection_owner_uid", return_value=os.getuid() + 1):
            with self.assertRaises(RequestError) as caught:
                web_security.require_same_user(("127.0.0.1", 1), ("127.0.0.1", 2))
        self.assertEqual((caught.exception.status, str(caught.exception)),
                         (403, "connection belongs to another local user"))
