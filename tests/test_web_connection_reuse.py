"""A connection is reused only after a complete static-file answer."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import socket
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from sneck import webapp
from sneck.store import Store
from sneck.webapp import WebAppServer
from smoke_fixtures import start_server_thread


class ConnectionReuseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = Store(Path(temp.name) / "data")
        store.init_db()
        self.server = WebAppServer(store, "127.0.0.1", 0)
        thread = start_server_thread(self.server)

        def stop():
            self.server.shutdown()
            thread.join(timeout=5)

        self.addCleanup(stop)

    def connect(self):
        connection = socket.create_connection(("127.0.0.1", self.server.port), timeout=10)
        self.addCleanup(connection.close)
        return connection, connection.makefile("rb")

    def ask(self, connection, method, path, *headers, body=b"", version="HTTP/1.1"):
        lines = [f"{method} {path} {version}", f"Host: 127.0.0.1:{self.server.port}", *headers]
        connection.sendall("\r\n".join(lines).encode() + b"\r\n\r\n" + body)

    def answer(self, reader, *, body=True):
        status = int(reader.readline().split()[1])
        headers = {}
        while (line := reader.readline().strip()):
            name, _, value = line.decode().partition(":")
            headers[name.lower()] = value.strip()
        return status, headers, reader.read(int(headers.get("content-length", 0))) if body else b""

    def assert_closed(self, reader):
        self.assertEqual(reader.read(), b"")

    def test_static_files_share_one_connection_and_an_api_read_ends_it(self):
        connection, reader = self.connect()
        self.ask(connection, "GET", "/app.js")
        status, headers, body = self.answer(reader)
        self.assertEqual(status, 200)
        self.assertNotIn("connection", headers)
        self.ask(connection, "GET", "/app.js", "If-None-Match: " + headers["etag"])
        self.assertEqual(self.answer(reader)[0], 304)
        self.ask(connection, "HEAD", "/app.js")
        status, head, _ = self.answer(reader, body=False)
        self.assertEqual((status, int(head["content-length"])), (200, len(body)))
        self.ask(connection, "GET", "/")
        self.assertIn(b'<div id="app"', self.answer(reader)[2])
        self.ask(connection, "GET", "/api/scopes")
        status, headers, _ = self.answer(reader)
        self.assertEqual((status, headers["connection"]), (200, "close"))
        self.assert_closed(reader)

    def test_a_request_that_announces_a_body_is_never_followed_by_another(self):
        hidden = b"GET /api/scopes HTTP/1.1\r\nHost: x\r\n\r\n"
        for header in (f"Content-Length: {len(hidden)}", "Content-Length: 0", "Transfer-Encoding: chunked"):
            with self.subTest(header=header), mock.patch.object(webapp, "DRAIN_SECONDS", 0.2):
                connection, reader = self.connect()
                self.ask(connection, "GET", "/app.js", header, body=hidden if "0" != header[-1] else b"")
                status, headers, _ = self.answer(reader)
                self.assertEqual((status, headers["connection"]), (200, "close"))
                try:
                    self.assert_closed(reader)
                except ConnectionResetError:
                    pass  # unread chunked bytes reset the socket; nothing was answered

    def test_refusals_and_missing_files_close(self):
        port = self.server.port
        for method, path, extra, wanted in (
            ("GET", "/missing.js", (), 404),
            ("GET", "/v2/", (), 307),
            ("OPTIONS", "/app.js", (), 405),
            ("POST", "/api/skills", ("Content-Length: 0",), 415),
            ("GET", "/app.js", ("Origin: http://evil.example",), 403),
            ("GET", "/app.js", ("Accept-Encoding: identity;q=0, gzip;q=0",), 406),
        ):
            with self.subTest(method=method, path=path, wanted=wanted):
                connection, reader = self.connect()
                self.ask(connection, method, path, *extra)
                status, headers, _ = self.answer(reader)
                self.assertEqual(status, wanted, port)
                if wanted != 406:
                    self.assertEqual(headers["connection"], "close")
                    self.assert_closed(reader)

    def test_every_request_on_a_reused_connection_is_checked(self):
        connection, reader = self.connect()
        self.ask(connection, "GET", "/app.js")
        self.answer(reader)
        connection.sendall(b"GET /api/scopes HTTP/1.1\r\nHost: evil.example\r\n\r\n")
        status, headers, _ = self.answer(reader)
        self.assertEqual((status, headers["connection"]), (403, "close"))
        self.assert_closed(reader)

    def test_older_clients_and_clients_that_ask_to_close_are_closed(self):
        for version, header in (("HTTP/1.0", "Accept: */*"), ("HTTP/1.0", "Connection: keep-alive"),
                                ("HTTP/1.1", "Connection: close")):
            with self.subTest(version=version, header=header):
                connection, reader = self.connect()
                self.ask(connection, "GET", "/app.js", header, version=version)
                self.assertEqual(self.answer(reader)[0], 200)
                self.assert_closed(reader)

    def test_a_header_the_parser_gave_up_on_ends_the_connection(self):
        hidden = b"GET /app.js HTTP/1.1\r\nHost: x\r\n\r\n"
        for bad in ("Bad Header: x", "Content-Length : 40"):
            with self.subTest(header=bad):
                connection, reader = self.connect()
                self.ask(connection, "GET", "/app.js", bad, f"Content-Length: {len(hidden)}", body=hidden)
                self.assertEqual(self.answer(reader)[1]["connection"], "close")

    def test_close_among_other_connection_options_is_honoured(self):
        connection, reader = self.connect()
        self.ask(connection, "GET", "/app.js", "Connection: TE, close")
        self.assertEqual(self.answer(reader)[1]["connection"], "close")
        self.assert_closed(reader)

    def test_a_stopped_server_answers_nothing_more(self):
        connection, reader = self.connect()
        self.ask(connection, "GET", "/app.js")
        self.assertEqual(self.answer(reader)[0], 200)
        self.server.shutdown()
        self.ask(connection, "GET", "/app.js")
        self.assert_closed(reader)

    def test_a_dropped_idle_connection_leaves_no_traceback(self):
        with mock.patch.object(self.server.httpd, "handle_error") as reported:
            connection, reader = self.connect()
            self.ask(connection, "GET", "/app.js")
            self.answer(reader)
            before = threading.active_count()
            connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            reader.close()
            connection.close()
            deadline = time.monotonic() + 5
            while threading.active_count() >= before and time.monotonic() < deadline:
                time.sleep(0.01)
            reported.assert_not_called()

    def test_an_idle_connection_is_let_go(self):
        with mock.patch.object(webapp, "IDLE_SECONDS", 0.2):
            connection, reader = self.connect()
            self.ask(connection, "GET", "/app.js")
            self.assertEqual(self.answer(reader)[0], 200)
            self.assert_closed(reader)


if __name__ == "__main__":
    unittest.main()
