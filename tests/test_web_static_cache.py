"""Real-HTTP regressions for static revalidation, gzip and header preservation."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import gzip
import http.client
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sneck import webapp
from sneck.store import Store
from sneck.webapp import WebAppServer
from smoke_fixtures import start_server_thread

# Exact values, not just presence: the security header block must be byte-identical.
SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cross-origin-resource-policy": "same-origin",
    "content-security-policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'none'"
    ),
}
BIG_ASSET = "/static/vendor/vue.global.prod.js"  # 158 KB, comfortably above the gzip floor


class StaticCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "data")
        self.store.init_db()
        self.server = WebAppServer(self.store, "127.0.0.1", 0)
        self.thread = start_server_thread(self.server)
        self.addCleanup(self.stop)
        self.port = self.server.port

    def stop(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.httpd.server_close()

    def request(self, method, path, headers=None):
        """Return ``(status, lowercased headers, raw body)`` with no implicit Accept-Encoding.

        http.client adds ``Accept-Encoding: identity`` by default, which would
        turn every "gzip off" case into a two-token request.
        """
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            request_headers = {"Host": f"127.0.0.1:{self.port}"}
            request_headers.update(headers or {})
            for name, value in request_headers.items():
                connection.putheader(name, value)
            connection.endheaders()
            response = connection.getresponse()
            return (
                response.status,
                {name.lower(): value for name, value in response.getheaders()},
                response.read(),
            )
        finally:
            connection.close()

    def _security_headers(self, status, headers, where):
        for name, expected in SECURITY_HEADERS.items():
            self.assertEqual(headers.get(name), expected, f"{where} ({status})")

    def test_strong_etag_revalidates_a_static_asset_to_304(self):
        status, headers, body = self.request("GET", "/app.js")
        self.assertEqual(status, 200)
        self.assertTrue(body)
        etag = headers["etag"]
        self.assertTrue(etag.startswith('"') and etag.endswith('"'))
        self.assertEqual(headers["cache-control"], "no-cache")
        self.assertEqual(headers["vary"], "Accept-Encoding")
        self._security_headers(status, headers, "asset")

        for validator in (etag, "W/" + etag, '"other", ' + etag, "*"):
            with self.subTest(validator=validator):
                status, again, empty = self.request(
                    "GET", "/app.js", {"If-None-Match": validator}
                )
                self.assertEqual(status, 304)
                self.assertEqual(empty, b"")
                self.assertEqual(again["etag"], etag)
                self.assertEqual(again["cache-control"], "no-cache")
                self.assertEqual(again["vary"], "Accept-Encoding")
                self._security_headers(status, again, "304")

        status, _, fresh = self.request("GET", "/app.js", {"If-None-Match": '"stale"'})
        self.assertEqual(status, 200)
        self.assertEqual(fresh, body)
        status, _, fresh = self.request("GET", "/app.js", {"If-None-Match": '"opaque,*,tag"'})
        self.assertEqual(status, 200)
        self.assertEqual(fresh, body)

    def test_etag_changes_when_an_asset_is_replaced_with_the_same_size_and_mtime(self):
        folder = Path(self.temp.name) / "webui"
        folder.mkdir()
        asset = folder / "editable.js"
        asset.write_text("// first version\n" + "x" * 2048, encoding="utf-8")
        with mock.patch.object(webapp, "_WEBUI_DIR", folder):
            _, first, body1 = self.request("GET", "/editable.js")
            info = asset.stat()
            replacement = asset.with_suffix(".new")
            replacement.write_text("// first version\n" + "y" * 2048, encoding="utf-8")
            os.utime(replacement, ns=(info.st_atime_ns, info.st_mtime_ns))
            replacement.replace(asset)
            status, second, body2 = self.request("GET", "/editable.js")
            self.assertEqual(status, 200)
            self.assertEqual(len(body2), len(body1))
            self.assertNotEqual(second["etag"], first["etag"])
            self.assertNotEqual(body2, body1)
            status, _, _ = self.request(
                "GET", "/editable.js", {"If-None-Match": first["etag"]}
            )
            self.assertEqual(status, 200)  # the old validator no longer matches

    def test_gzip_is_opt_in_for_static_assets_and_never_used_for_json(self):
        status, plain_headers, plain = self.request("GET", BIG_ASSET)
        self.assertEqual(status, 200)
        self.assertNotIn("content-encoding", plain_headers)
        self.assertEqual(plain_headers["vary"], "Accept-Encoding")

        status, gz_headers, zipped = self.request(
            "GET", BIG_ASSET, {"Accept-Encoding": "gzip, deflate"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(gz_headers.get("content-encoding"), "gzip")
        self.assertEqual(gz_headers["vary"], "Accept-Encoding")
        self.assertEqual(gzip.decompress(zipped), plain)
        self.assertNotEqual(gz_headers["etag"], plain_headers["etag"])
        self._security_headers(status, gz_headers, "gzip asset")

        for i in range(12):
            self.store.create(
                f"gzip-fixture-{i:02d}",
                f"A synthetic skill whose description is long enough to push the list over one kilobyte, number {i}",
            )
        status, plain_json_headers, plain_json = self.request(
            "GET", "/api/skills?scope=global&body=0"
        )
        self.assertEqual(status, 200)
        self.assertGreater(len(plain_json), 1024)
        self.assertNotIn("content-encoding", plain_json_headers)
        self.assertEqual(plain_json_headers["cache-control"], "no-store")
        self.assertEqual(
            plain_json, json.dumps(json.loads(plain_json), separators=(",", ":")).encode()
        )
        status, gz_json_headers, zipped_json = self.request(
            "GET", "/api/skills?scope=global&body=0", {"Accept-Encoding": "gzip"}
        )
        # JSON is never compressed on loopback (docs/52 "Rejected"): same bytes.
        self.assertEqual(status, 200)
        self.assertNotIn("content-encoding", gz_json_headers)
        self.assertNotIn("vary", gz_json_headers)
        # Each row says when it was read, so the clock can tick between requests.
        observed = re.compile(rb'"observed_at":"[^"]*"')
        self.assertTrue(observed.search(plain_json))
        self.assertEqual(observed.sub(b"", zipped_json), observed.sub(b"", plain_json))
        self._security_headers(status, gz_json_headers, "JSON with gzip offered")

        # 911 B app.js and an empty API list stay under the 1 KB floor.
        _, small, _ = self.request("GET", "/app.js", {"Accept-Encoding": "gzip"})
        self.assertNotIn("content-encoding", small)
        _, empty_list, _ = self.request("GET", "/api/trash", {"Accept-Encoding": "gzip"})
        self.assertNotIn("content-encoding", empty_list)

    def test_head_matches_get_headers_without_a_body(self):
        for headers in ({}, {"Accept-Encoding": "gzip"}):
            with self.subTest(headers=headers):
                status, get_headers, body = self.request("GET", BIG_ASSET, headers)
                head_status, head_headers, head_body = self.request("HEAD", BIG_ASSET, headers)
                self.assertEqual((head_status, head_body), (200, b""))
                self.assertEqual(
                    head_headers.get("content-length"), str(len(body))
                )
                for name in ("etag", "cache-control", "vary", "content-encoding"):
                    self.assertEqual(head_headers.get(name), get_headers.get(name), name)
                self._security_headers(head_status, head_headers, "HEAD")

    def test_head_revalidation_has_no_body(self):
        gzip_headers = {"Accept-Encoding": "gzip"}
        _, plain_headers, _ = self.request("GET", BIG_ASSET)
        _, get_headers, _ = self.request("GET", BIG_ASSET, gzip_headers)
        etag = get_headers["etag"]
        fresh, _, _ = self.request(
            "HEAD", BIG_ASSET, {**gzip_headers, "If-None-Match": plain_headers["etag"]}
        )
        self.assertEqual(fresh, 200)
        status, headers, body = self.request(
            "HEAD", BIG_ASSET, {**gzip_headers, "If-None-Match": etag}
        )
        self.assertEqual((status, body), (304, b""))
        self.assertNotIn("content-length", headers)
        self.assertNotIn("content-type", headers)
        self.assertEqual(headers["etag"], etag)
        self._security_headers(status, headers, "HEAD 304")

    def test_gzip_quality_and_identity_exclusion(self):
        for offered, expected, compression in (
            ("gzip;q=0", 200, None),
            ("gzip;q=0.5", 200, "gzip"),
            ("gzip;q=0.5, identity;q=1", 200, None),
            ("*;q=0, gzip;q=1", 200, "gzip"),
            ("gzip;q=0, *;q=0.5", 200, None),
            ("gzip;q=0, identity;q=0", 406, None),
        ):
            with self.subTest(offered=offered):
                status, headers, _ = self.request("GET", BIG_ASSET, {"Accept-Encoding": offered})
                self.assertEqual(status, expected)
                self.assertEqual(headers.get("content-encoding"), compression)
                self.assertEqual(headers["vary"], "Accept-Encoding")
        self.assertEqual(
            webapp._static_encoding(["gzip;q=0", "identity;q=0, *;q=1"], gzip_available=True),
            None,
        )

    def test_small_and_binary_static_bodies_are_not_compressed(self):
        folder = Path(self.temp.name) / "webui2"
        folder.mkdir()
        (folder / "tiny.js").write_text("// small\n", encoding="utf-8")
        (folder / "picture.png").write_bytes(b"\x89PNG" + bytes(range(256)) * 8)
        (folder / "face.woff2").write_bytes(b"wOF2" + bytes(range(256)) * 8)
        (folder / "fav.ico").write_bytes(b"\x00\x00\x01\x00" + bytes(range(256)) * 8)
        (folder / "drawing.svg").write_text(
            "<svg>" + "<!-- padding -->" * 200 + "</svg>", encoding="utf-8"
        )
        with mock.patch.object(webapp, "_WEBUI_DIR", folder):
            for name, compressed in (
                ("tiny.js", False), ("picture.png", False), ("face.woff2", False),
                ("fav.ico", False), ("drawing.svg", True),
            ):
                with self.subTest(name=name):
                    status, headers, body = self.request(
                        "GET", "/" + name, {"Accept-Encoding": "gzip"}
                    )
                    self.assertEqual(status, 200)
                    self.assertTrue(body)
                    self.assertEqual(headers.get("content-encoding") == "gzip", compressed)
                    self.assertIn("etag", headers)
                    self.assertEqual(headers["cache-control"], "no-cache")
                    if compressed:
                        self.assertEqual(gzip.decompress(body).count(b"padding"), 200)
                    self._security_headers(status, headers, name)

    def test_security_headers_and_cache_policy_on_every_path(self):
        self.store.create("header-fixture", "A skill for header checks")
        paths = (
            ("/", "no-store"),
            ("/app.js", "no-cache"),
            ("/favicon.svg", "no-cache"),
            ("/api/skills", "no-store"),
            ("/api/skills?limit=0", "no-store"),
            ("/api/nope", "no-store"),
            ("/nope.js", None),
            ("/index.html", "no-store"),
            ("/../../pyproject.toml", None),
        )
        for path, cache in paths:
            for extra in ({}, {"Accept-Encoding": "gzip"}):
                with self.subTest(path=path, extra=extra):
                    status, headers, _ = self.request("GET", path, extra)
                    self._security_headers(status, headers, path)
                    if cache is not None:
                        self.assertEqual(headers["cache-control"], cache)
        for method, path in (("OPTIONS", "/api/skills"), ("TRACE", "/api/skills")):
            with self.subTest(method=method):
                status, headers, _ = self.request(method, path)
                self.assertEqual(status, 405)
                self._security_headers(status, headers, method)
                self.assertEqual(headers["cache-control"], "no-store")

    def test_listen_backlog_is_raised(self):
        self.assertEqual(webapp._StoreBoundHTTPServer.request_queue_size, 64)
        self.assertEqual(self.server.httpd.request_queue_size, 64)


if __name__ == "__main__":
    unittest.main()
