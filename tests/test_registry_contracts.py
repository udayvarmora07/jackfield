"""Hermetic contracts for registry reads, snapshots, cache, and provenance."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import io
import os
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from sneck import install, registry
from sneck.errors import StoreError


def _files():
    return [
        {"path": "SKILL.md", "contents": "---\nname: demo\ndescription: Demo.\n---\n# Demo\n"},
        {"path": "references/readme.txt", "contents": "reference\n"},
    ]


def _snapshot():
    files = _files()
    return {"id": "owner/repo/demo", "files": files, "hash": registry.registry_snapshot_hash(files)}


class Response:
    def __init__(self, payload, *, status=200, content_type="application/json",
                 cache_control="max-age=300", final_url=None):
        self.body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.status = status
        self.headers = {"Content-Type": content_type, "Cache-Control": cache_control}
        self.final_url = final_url
        self.closed = False

    def read(self, limit=-1):
        return self.body if limit < 0 else self.body[:limit]

    def getcode(self):
        return self.status

    def geturl(self):
        return self.final_url or "https://skills.sh/api/v1/skills"

    def close(self):
        self.closed = True


class RegistryClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.responses = []
        self.requests = []

        def opener(request, timeout):
            self.requests.append((request, timeout))
            if not self.responses:
                raise AssertionError("unexpected network request")
            return self.responses.pop(0)

        self.opener = opener
        self.client = registry.RegistryClient(self.tmp.name, opener=opener, token="secret")

    def test_browse_auth_and_url_contract(self):
        self.responses.append(Response({"data": [], "pagination": {"page": 0}}))
        result = self.client.browse(page=2, per_page=7, view="trending")
        request, timeout = self.requests[0]
        self.assertEqual(result["data"], [])
        self.assertIn("page=2", request.full_url)
        self.assertIn("per_page=7", request.full_url)
        self.assertIn("view=trending", request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertGreater(timeout, 0)

    def test_bad_tokens_are_refused_before_any_request(self):
        from sneck.webapp import _error_payload

        fakes = ("fake-token-REGLEAKPARTA1\nREGLEAKPARTB2",
                 "fake-token-REGLEAKPARTA1…REGLEAKPARTB2")
        for fake in fakes:
            for source in ("constructor", "environment"):
                with self.subTest(source=source, fake=fake[:12]):
                    self.requests = []
                    if source == "constructor":
                        client = registry.RegistryClient(self.tmp.name, opener=self.opener, token=fake)
                        patcher = patch.dict(os.environ, {}, clear=True)
                    else:
                        client = registry.RegistryClient(self.tmp.name, opener=self.opener)
                        patcher = patch.dict(os.environ, {"SNECK_REGISTRY_TOKEN": fake}, clear=True)
                    stderr = io.StringIO()
                    with patcher, redirect_stderr(stderr), \
                            self.assertRaises(registry.RegistryError) as caught:
                        client.browse()
                    body = json.dumps(_error_payload(400, caught.exception))
                    for text in (str(caught.exception), repr(caught.exception), body):
                        self.assertNotIn(fake, text)
                        self.assertNotIn("REGLEAKPARTA1", text)
                        self.assertNotIn("REGLEAKPARTB2", text)
                    self.assertIn("registry token", str(caught.exception))
                    self.assertEqual(stderr.getvalue(), "")
                    self.assertEqual(self.requests, [])

    def test_search_and_curated_validate_inputs(self):
        for operation in (
            lambda: self.client.search("x"),
            lambda: self.client.search("ok", limit=201),
            lambda: self.client.browse(view="popular"),
        ):
            with self.subTest(operation=operation):
                with self.assertRaises(registry.RegistryError):
                    operation()
        self.responses.append(Response({"data": []}))
        self.assertEqual(self.client.curated()["data"], [])

    def test_detail_and_fetch_use_encoded_registry_paths(self):
        """Per-skill reads use the PUBLIC /api/download route.

        skills.sh moved /api/v1/skills behind project OIDC, so the only
        unauthenticated per-skill route is /api/download/{source}/{slug}.
        """
        self.responses.append(Response(
            _snapshot(), final_url="https://skills.sh/api/download/owner/repo/demo"
        ))
        self.client.detail("https://skills.sh/owner/repo/demo?utm=1")
        result = self.client.fetch("owner/repo/demo")
        self.assertEqual(result["registry_hash"], result["hash"])
        self.assertNotEqual(result["snapshot_hash"], result["hash"])
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(
            self.requests[0][0].full_url,
            "https://skills.sh/api/download/owner/repo/demo",
        )

    def test_public_download_hash_is_retained_but_never_claimed_verified(self):
        """The download route's `hash` uses an undocumented upstream algorithm.

        It must not be asserted as verified, and must not be silently dropped
        either -- it is kept as provenance with an explicit false marker.
        """
        files = _files()
        upstream = "f" * 64                      # plausible, but not our digest
        payload = {"id": "owner/repo/demo", "files": files, "hash": upstream}
        self.responses.append(Response(
            payload, final_url="https://skills.sh/api/download/owner/repo/demo"))
        result = self.client.fetch("owner/repo/demo")

        self.assertFalse(result["hash_verified"])
        self.assertFalse(result["upstream_hash_verified"])
        self.assertEqual(result["upstream_hash"], upstream)
        # Integrity still rests on the manager's own framed digest.
        self.assertEqual(result["registry_hash"], registry.registry_snapshot_hash(files))
        self.assertEqual(result["snapshot_hash"], registry.snapshot_hash(files))
        # Re-validation (what the commit path does) must stay stable.
        again = registry.validate_snapshot(result, verify_upstream_hash=False)
        self.assertEqual(again["snapshot_hash"], result["snapshot_hash"])
        # The upstream digest is never the manager's content identity.
        self.assertNotEqual(result["registry_hash"], upstream)

    def test_search_reads_the_public_route_and_normalizes_its_envelope(self):
        self.responses.append(Response({
            "query": "pdf", "searchType": "fuzzy", "searchVersion": "algolia",
            "skills": [
                {"id": "a/b/c", "source": "a/b", "skillId": "c", "name": "c",
                 "installs": 5},
                {"id": "a/b/c", "source": "a/b", "skillId": "c", "name": "c",
                 "installs": 5},                     # duplicate id: deduped
                {"id": "d/e/f", "source": "d/e", "skillId": "f", "name": "f",
                 "installs": 1},
            ],
        }, final_url="https://skills.sh/api/search"))
        result = self.client.search("pdf")
        url = self.requests[0][0].full_url
        self.assertTrue(url.startswith("https://skills.sh/api/search?"), url)
        self.assertNotIn("/api/v1/", url)
        self.assertEqual([row["id"] for row in result["data"]], ["a/b/c", "d/e/f"])
        self.assertEqual(result["data"][0]["url"], "https://skills.sh/a/b/c")
        self.assertEqual(result["query"], "pdf")

    def test_search_limit_is_applied_client_side(self):
        """The public route honours limit but ignores paging; the client owns the cap."""
        rows = [{"id": f"o/r/s{index}", "source": "o/r", "skillId": f"s{index}",
                 "name": f"s{index}", "installs": index} for index in range(20)]
        self.responses.append(Response({"skills": rows},
                                       final_url="https://skills.sh/api/search"))
        result = self.client.search("pdf", limit=3)
        self.assertEqual(len(result["data"]), 3)
        self.assertTrue(result["truncated"])
        self.assertIn("limit=3", self.requests[0][0].full_url)

    def test_authenticated_only_routes_fail_with_an_actionable_message(self):
        """browse/curated have no public equivalent: say so, do not surface a bare 401."""
        anonymous = registry.RegistryClient(self.tmp.name, opener=self.opener)
        for operation, label in ((anonymous.browse, "leaderboard"),
                                 (anonymous.curated, "curated feed")):
            with self.subTest(operation=label):
                with self.assertRaises(registry.RegistryError) as ctx:
                    operation()
                message = str(ctx.exception)
                self.assertIn("requires a skills.sh project token", message)
                self.assertIn("search", message)
                self.assertIn("fetch", message)
        # Nothing was requested: the guard fails before any network call.
        self.assertEqual(self.requests, [])
        # With a token the route is still reachable.
        self.responses.append(Response({"data": []}))
        self.assertEqual(self.client.browse()["data"], [])

    def test_cache_hit_and_stale_fallback_are_explicit(self):
        clock = [1000.0]
        offline = []

        def opener(request, timeout):
            if offline:
                raise URLError("offline")
            return self.opener(request, timeout)

        client = registry.RegistryClient(
            self.tmp.name, opener=opener, token="secret", now=lambda: clock[0]
        )
        self.responses.append(Response({"data": []}, cache_control="max-age=10"))
        self.assertEqual(client.browse()["_registry"]["cache_state"], "miss")
        self.assertEqual(client.browse()["_registry"]["cache_state"], "fresh")
        self.assertEqual(len(self.requests), 1)
        clock[0] = 1011.0
        self.responses.append(Response({"data": ["fresh"]}, cache_control="max-age=10"))
        self.assertEqual(client.browse()["_registry"]["cache_state"], "refreshed")
        clock[0] = 1022.0
        offline.append(True)
        self.assertEqual(client.browse(allow_stale=True)["_registry"], {
            "cache_state": "stale", "stale": True,
            "url": "https://skills.sh/api/v1/skills?page=0&per_page=100&view=all-time",
        })

    def test_rate_limit_closes_the_response_before_reporting_the_error(self):
        body = io.BytesIO(b"rate limited")
        error = HTTPError("https://skills.sh/api/search", 429, "rate limited", {"Retry-After": "3"}, body)

        def opener(request, timeout):
            raise error

        client = registry.RegistryClient(self.tmp.name, opener=opener)
        with self.assertRaisesRegex(registry.RegistryError, "HTTP 429; retry after 3s"):
            client.search("demo")
        self.assertTrue(body.closed)

    def test_cache_is_private_and_never_contains_token(self):
        self.responses.append(Response({"data": []}))
        self.client.browse()
        cache_dir = Path(self.tmp.name) / registry.REGISTRY_CACHE_DIRNAME
        if os.name == "posix":  # Windows has no owner/group/other mode bits
            self.assertEqual(cache_dir.stat().st_mode & 0o777, 0o700)
        cache = next(cache_dir.glob("*.json"))
        if os.name == "posix":  # Windows has no owner/group/other mode bits
            self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("secret", cache.read_text(encoding="utf-8"))

    def test_cache_isolated_by_auth_scope(self):
        # Use a public operation (search) so this isolates the cache scope rather
        # than the leaderboard's token requirement.
        private = {"skills": [{"id": "o/r/private", "source": "o/r", "skillId": "private"}]}
        public = {"skills": [{"id": "o/r/public", "source": "o/r", "skillId": "public"}]}
        self.responses.append(Response(private))
        self.client.search("shared")
        anonymous = registry.RegistryClient(self.tmp.name, opener=self.opener)
        self.responses.append(Response(public))
        self.assertEqual(
            [row["id"] for row in anonymous.search("shared")["data"]], ["o/r/public"]
        )
        self.assertEqual(len(self.requests), 2)

    def test_http_json_size_and_redirect_fail_closed(self):
        self.responses.append(Response({"error": "bad"}, status=401))
        with self.assertRaisesRegex(registry.RegistryError, "HTTP 401"):
            self.client.browse()
        self.responses.append(Response({"data": []}, content_type="text/html"))
        with self.assertRaisesRegex(registry.RegistryError, "not JSON"):
            self.client.browse()
        self.responses.append(Response({"data": []}, final_url="https://evil.example/api/v1/skills"))
        with self.assertRaisesRegex(registry.RegistryError, "skills.sh HTTPS"):
            self.client.browse()

    def test_snapshot_validation_rejects_bad_hash_paths_and_limits(self):
        for path in ("../escape", "references//readme.txt", "references/./readme.txt", "references/readme.txt/"):
            with self.subTest(path=path), self.assertRaises(registry.RegistryError):
                registry.validate_snapshot({"files": [{"path": "SKILL.md", "contents": "x"}, {"path": path, "contents": "x"}]})
        with self.assertRaises(registry.RegistryError):
            registry.validate_snapshot({"files": [{"path": "SKILL.md", "contents": "x"}], "hash": "0" * 64})
        with self.assertRaises(registry.RegistryError):
            registry.validate_snapshot({"files": [{"path": "SKILL.md", "contents": "x"}, {"path": "SKILL.md", "contents": "y"}]})
        with self.assertRaises(registry.RegistryError):
            registry.validate_snapshot({"files": [{"path": "SKILL.md", "contents": "x" * (registry.MAX_FILE_BYTES + 1)}]})

    def test_expected_hash_and_materialization(self):
        self.responses.append(Response(_snapshot()))
        result = self.client.fetch("owner/repo/demo", expected_hash=registry.registry_snapshot_hash(_files()))
        with tempfile.TemporaryDirectory() as staging:
            root = registry.materialize_snapshot(result, staging)
            self.assertEqual((root / "SKILL.md").read_text(encoding="utf-8"), _files()[0]["contents"])
            self.assertEqual((root / "references/readme.txt").read_text(encoding="utf-8"), "reference\n")
            if os.name == "posix":  # Windows has no owner/group/other mode bits
                self.assertEqual((root / "SKILL.md").stat().st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(registry.RegistryError, "expected_hash"):
            self.client.fetch("owner/repo/demo", expected_hash="a" * 64)

    def test_materialization_rejects_existing_symlink(self):
        with tempfile.TemporaryDirectory() as staging:
            root = Path(staging)
            (root / "outside").mkdir()
            (root / "references").symlink_to(root / "outside", target_is_directory=True)
            with self.assertRaises(registry.RegistryError):
                registry.materialize_snapshot(_snapshot(), root)

    def test_materialization_rejects_symlink_file(self):
        with tempfile.TemporaryDirectory() as staging:
            root = Path(staging)
            outside = root / "outside.txt"
            outside.write_text("keep", encoding="utf-8")
            (root / "SKILL.md").symlink_to(outside)
            with self.assertRaises(registry.RegistryError):
                registry.materialize_snapshot(_snapshot(), root)
            self.assertEqual(outside.read_text(encoding="utf-8"), "keep")

    def test_provenance_round_trip_is_credential_free(self):
        self.responses.append(Response(_snapshot()))
        snapshot = self.client.fetch("owner/repo/demo")
        provenance = registry.provenance_for_snapshot(snapshot)
        with tempfile.TemporaryDirectory() as skill_dir:
            registry.materialize_snapshot(snapshot, skill_dir)
            path = registry.write_provenance(skill_dir, provenance)
            self.assertEqual(path.name, registry.PROVENANCE_FILENAME)
            loaded = registry.read_provenance(skill_dir)
            self.assertEqual(loaded["local_snapshot_hash"], snapshot["snapshot_hash"])
            self.assertNotIn("secret", path.read_text(encoding="utf-8"))
            if os.name == "posix":  # Windows has no owner/group/other mode bits
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_public_view_of_a_review_omits_file_contents(self):
        snapshot = registry.validate_snapshot(_snapshot())
        snapshot.update({
            "id": "owner/repo/demo",
            "source": "owner/repo",
            "slug": "demo",
            "api_url": "https://skills.sh/api/v1/skills/owner/repo/demo",
            "_registry": {"cache_state": "miss", "stale": False},
        })
        review = registry.write_registry_review(
            self.tmp.name,
            snapshot,
            {"validation": {"valid": True}, "risk": {"findings": []}},
        )
        loaded = registry.read_registry_review(self.tmp.name, review["review_id"])
        self.assertEqual(loaded["snapshot"]["slug"], "demo")
        self.assertNotIn("contents", str(registry.registry_review_public(loaded)))

    def test_provenance_rejects_unsafe_or_malformed_sidecars(self):
        with tempfile.TemporaryDirectory() as skill_dir:
            sidecar = Path(skill_dir) / registry.PROVENANCE_FILENAME
            sidecar.write_text(json.dumps({"version": 1, "kind": "skills.sh", "token": "x"}), encoding="utf-8")
            with self.assertRaises(registry.RegistryError):
                registry.read_provenance(skill_dir)
            valid = registry.provenance_for_snapshot(_snapshot())
            valid["page_url"] = "https://skills.sh/owner/repo/demo?token=secret"
            with self.assertRaises(registry.RegistryError):
                registry.write_provenance(skill_dir, valid)
            sidecar.write_text(json.dumps({
                "version": 1, "kind": "skills.sh", "id": "owner/repo/demo",
                "source": "owner/repo", "slug": "demo",
                "api_url": "https://skills.sh/api/v1/skills/owner/repo/demo",
                "local_snapshot_hash": "a" * 64, "hash_verified": False,
                "files": [{"path": "SKILL.md", "sha256": "b" * 64, "bytes": 1},
                          {"path": "SKILL.md", "sha256": "c" * 64, "bytes": 1}],
            }), encoding="utf-8")
            with self.assertRaises(registry.RegistryError):
                registry.read_provenance(skill_dir)
            sidecar.write_text("not json", encoding="utf-8")
            with self.assertRaises(registry.RegistryError):
                registry.read_provenance(skill_dir)

    def test_loader_exposes_valid_provenance_and_marks_drift(self):
        from sneck.loader import load_skill

        snapshot = registry.validate_snapshot(_snapshot())
        snapshot.update({
            "id": "owner/repo/demo",
            "source": "owner/repo",
            "slug": "demo",
            "api_url": "https://skills.sh/api/download/owner/repo/demo",
            "_registry": {"cache_state": "miss"},
        })
        provenance = registry.provenance_for_snapshot(snapshot)
        with tempfile.TemporaryDirectory() as skill_dir:
            root = registry.materialize_snapshot(snapshot, skill_dir)
            registry.write_provenance(root, provenance)
            loaded = load_skill(root)
            self.assertEqual(loaded["registry_provenance"]["id"], "owner/repo/demo")
            (root / "references" / "readme.txt").write_text("changed\n", encoding="utf-8")
            drifted = load_skill(root)
            self.assertTrue(drifted["malformed"])
            self.assertIn("registry_provenance_error", drifted)


class ReadRegistryTests(unittest.TestCase):
    def test_unsupported_operation_is_refused(self):
        for operation in ("fetch", "bogus"):
            with self.subTest(operation=operation):
                with self.assertRaises(StoreError) as caught:
                    install.read_registry(object(), operation, {}, False)
                self.assertIn("unsupported registry operation", str(caught.exception))


class UrlPolicyTests(unittest.TestCase):
    def test_only_https_skills_sh_api_urls_are_accepted(self):
        for url in (
            "http://skills.sh/api/v1/skills",
            "https://evil.example/api/v1/skills",
            "https://skills.sh:8443/api/v1/skills",
            "https://skills.sh/not-api",
        ):
            with self.subTest(url=url):
                with self.assertRaises(registry.RegistryError):
                    registry.registry_url(url)


if __name__ == "__main__":
    unittest.main()
