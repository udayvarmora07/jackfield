"""A deleted skill answers 404, and a bind failure is a StoreError."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import shutil
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sneck.store import Store, StoreError
from sneck.webapp import WebAppServer


def _has_ipv6_loopback() -> bool:
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
    except OSError:
        return False
    return True


class RestErrorContractTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._saved = {k: os.environ.get(k) for k in ("SNECK_DATA", "HOME")}
        self.addCleanup(self._restore)
        home = Path(self._tmp.name) / "home"
        home.mkdir(mode=0o700)
        os.environ["HOME"] = str(home)
        os.environ["SNECK_DATA"] = str(Path(self._tmp.name) / "data")
        self.store = Store()
        self.store.init_db()

    def _restore(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def serve(self):
        server = WebAppServer(self.store, port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return server

    def get(self, server, path):
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.port}{path}",
            headers={"Host": f"127.0.0.1:{server.port}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()


class DeletedSkillTests(RestErrorContractTestCase):
    def setUp(self):
        super().setUp()
        self.store.create("gone", "a skill whose directory will disappear")
        self.store.create("kept", "a skill that stays")
        shutil.rmtree(self.store.skills_dir / "gone")
        self.server = self.serve()

    def test_the_deleted_skill_is_a_404_without_its_body_and_is_not_listed(self):
        status, body = self.get(self.server, "/api/skills/gone")
        self.assertEqual(404, status)
        self.assertIn("error", json.loads(body))
        self.assertNotIn(b"# gone", body)
        listed = json.loads(self.get(self.server, "/api/skills")[1])
        self.assertEqual(["kept"], [r["name"] for r in listed])

class BindHostTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._saved = {k: os.environ.get(k) for k in ("SNECK_DATA", "HOME")}
        self.addCleanup(self._restore)
        home = Path(self._tmp.name) / "home"
        home.mkdir(mode=0o700)
        os.environ["HOME"] = str(home)
        os.environ["SNECK_DATA"] = str(Path(self._tmp.name) / "data")

    def _restore(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _bind(self, host):
        server = WebAppServer(Store(), host=host, port=0)
        try:
            return server, server.httpd.server_address[0]
        finally:
            server.httpd.server_close()

    def test_a_trailing_space_is_normalised_rather_than_bound_verbatim(self):
        server, bound = self._bind("127.0.0.1 ")
        self.assertEqual("127.0.0.1", bound)

    @unittest.skipUnless(_has_ipv6_loopback(), "this host has no IPv6 loopback")
    def test_the_ipv6_loopback_serves_and_still_checks_the_host_header(self):
        server = WebAppServer(Store(), host="::1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        self.assertEqual(f"http://[::1]:{server.port}/", server.url)
        with urllib.request.urlopen(f"{server.url}api/skills", timeout=30) as response:
            self.assertEqual(200, response.status)
        foreign = urllib.request.Request(
            f"{server.url}api/skills", headers={"Host": f"attacker.example:{server.port}"})
        with self.assertRaises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(foreign, timeout=30)
        self.assertEqual(403, refused.exception.code)

    def test_a_bind_failure_is_a_store_error_not_a_raw_gaierror(self):
        for host in ("127.0.0.1 ", "::1", "nonexistent.invalid"):
            with self.subTest(host=host):
                try:
                    self._bind(host)
                except StoreError as exc:
                    self.assertNotIsInstance(exc, OSError)
                except Exception as exc:  # noqa: BLE001 - the point of the test
                    self.fail(
                        f"host={host!r} raised {type(exc).__name__}: {exc}"
                    )

if __name__ == "__main__":  # pragma: no cover
    unittest.main()