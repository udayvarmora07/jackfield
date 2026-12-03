import socket
import struct
import threading
import time
import unittest

from tools.ai_fidelity.opencode_frames import read_frame, write_frame
from tools.ai_fidelity.run import FidelityError


class FrameTests(unittest.TestCase):
    def setUp(self):
        self.sender, self.receiver = socket.socketpair()
        self.addCleanup(self.sender.close)
        self.addCleanup(self.receiver.close)

    def deadline(self):
        return time.monotonic() + 1

    def test_round_trip_and_frame_boundaries(self):
        write_frame(self.sender, b'Q', b'first', deadline=self.deadline())
        write_frame(self.sender, b'E', b'', deadline=self.deadline())
        write_frame(self.sender, b'F', b'last', deadline=self.deadline())
        allowed = {b'Q': 5, b'E': 0, b'F': 4}
        self.assertEqual(read_frame(self.receiver, allowed=allowed, deadline=self.deadline()), (b'Q', b'first'))
        self.assertEqual(read_frame(self.receiver, allowed=allowed, deadline=self.deadline()), (b'E', b''))
        self.assertEqual(read_frame(self.receiver, allowed=allowed, deadline=self.deadline()), (b'F', b'last'))
        self.sender.close()
        self.assertIsNone(read_frame(self.receiver, allowed=allowed, deadline=self.deadline()))

    def test_partial_header_and_payload_fail(self):
        for raw in (b'Q', b'Q\0\0\0', b'Q\0\0\0\x02x'):
            with self.subTest(raw=raw):
                left, right = socket.socketpair()
                with left, right:
                    left.sendall(raw)
                    left.close()
                    with self.assertRaises(FidelityError):
                        read_frame(right, allowed={b'Q': 10}, deadline=self.deadline())

    def test_invalid_headers_rejected_without_waiting_for_payload(self):
        for raw in (b'X' + struct.pack('!I', 1), b'Q' + struct.pack('!I', 11),
                    b'Q' + struct.pack('!I', 0), b'E' + struct.pack('!I', 1)):
            with self.subTest(raw=raw):
                left, right = socket.socketpair()
                with left, right:
                    left.sendall(raw)
                    with self.assertRaises(FidelityError):
                        read_frame(right, allowed={b'Q': 10, b'E': 10}, deadline=self.deadline())

    def test_fragmented_frame(self):
        def send_parts():
            for part in (b'R', b'\0\0', b'\0\x03', b'a', b'bc'):
                self.sender.sendall(part)
                time.sleep(.005)

        worker = threading.Thread(target=send_parts)
        worker.start()
        try:
            self.assertEqual(read_frame(self.receiver, allowed={b'R': 3}, deadline=self.deadline()),
                             (b'R', b'abc'))
        finally:
            worker.join()

    def test_blocked_writer_times_out(self):
        self.sender.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        with self.assertRaises(FidelityError):
            write_frame(self.sender, b'R', b'x' * (1024 * 1024),
                        deadline=time.monotonic() + .03)

    def test_timeout_and_invalid_arguments_are_generic(self):
        for operation in (
            lambda: read_frame(self.receiver, allowed={b'Q': 1}, deadline=time.monotonic() + .01),
            lambda: read_frame(self.receiver, allowed={b'Q': -1}, deadline=self.deadline()),
            lambda: write_frame(self.sender, b'Q', b'', deadline=self.deadline()),
            lambda: write_frame(self.sender, b'E', b'secret', deadline=self.deadline()),
            lambda: write_frame(self.sender, b'Q', b'x', deadline=time.monotonic() - 1),
        ):
            with self.subTest(operation=operation), self.assertRaises(FidelityError) as caught:
                operation()
            self.assertEqual(str(caught.exception), 'invalid or incomplete relay frame')


if __name__ == '__main__':
    unittest.main()
