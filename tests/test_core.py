#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""C ABI integration tests against real TCP peers and malformed raw frames."""
import argparse
import contextlib
import ctypes as C
import socket
import struct
import threading
import time
import unittest

parser = argparse.ArgumentParser()
parser.add_argument('--library', required=True)
args, remaining = parser.parse_known_args()
lib = C.CDLL(args.library)
lib.ds_open.argtypes = [C.c_char_p, C.c_uint32, C.c_uint32, C.c_int32, C.POINTER(C.c_void_p)]
lib.ds_open.restype = C.c_int32
lib.ds_send.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32, C.c_int32]
lib.ds_send.restype = C.c_int32
lib.ds_recv.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32, C.POINTER(C.c_uint32), C.c_int32]
lib.ds_recv.restype = C.c_int32
lib.ds_close.argtypes = [C.c_void_p]
lib.ds_close.restype = None
OK, TIMEOUT, SMALL, LARGE, CLOSED, INVALID, IO, UNSUPPORTED, PROTOCOL, NOMEM = range(0, -10, -1)


def wire(data):
    return b'DS01' + struct.pack('<I', len(data)) + data


def read_exact(peer, count):
    result = bytearray()
    while len(result) < count:
        chunk = peer.recv(count - len(result))
        if not chunk:
            raise AssertionError('Unexpected EOF')
        result.extend(chunk)
    return bytes(result)


@contextlib.contextmanager
def pair(maximum=1048576):
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(1)
    channel = C.c_void_p()
    peer = None
    try:
        endpoint = ('tcp://127.0.0.1:%d' % listener.getsockname()[1]).encode()
        status = lib.ds_open(endpoint, 0, maximum, 1000, C.byref(channel))
        if status != OK:
            raise AssertionError('ds_open failed: %d' % status)
        peer, _ = listener.accept()
        peer.settimeout(1)
        yield channel, peer
    finally:
        lib.ds_close(channel)
        if peer is not None:
            peer.close()
        listener.close()


def receive(channel, capacity, timeout=1000):
    output = C.create_string_buffer(capacity) if capacity else None
    size = C.c_uint32(123)
    status = lib.ds_recv(channel, output, capacity, C.byref(size), timeout)
    return status, size.value, output.raw[:size.value] if status == OK and output is not None else b''


class CoreTests(unittest.TestCase):
    def test_send_binary_and_empty_framing(self):
        with pair() as (channel, peer):
            for payload in [b'\x00\xff\x80hello\x00', b'']:
                self.assertEqual(lib.ds_send(channel, payload, len(payload), 1000), OK)
                self.assertEqual(read_exact(peer, 8 + len(payload)), wire(payload))

    def test_receive_binary_empty_and_multiple(self):
        with pair() as (channel, peer):
            messages = [b'\x00\xff\x80', b'', b'third']
            peer.sendall(b''.join(map(wire, messages)))
            for payload in messages:
                self.assertEqual(receive(channel, 32), (OK, len(payload), payload))

    def test_small_buffer_retains_frame(self):
        with pair() as (channel, peer):
            peer.sendall(wire(b'abcdef') + wire(b'next'))
            self.assertEqual(receive(channel, 2)[:2], (SMALL, 6))
            self.assertEqual(receive(channel, 0)[:2], (SMALL, 6))
            self.assertEqual(receive(channel, 6), (OK, 6, b'abcdef'))
            self.assertEqual(receive(channel, 6), (OK, 4, b'next'))

    def test_outgoing_oversize_rejected_without_close(self):
        with pair(4) as (channel, peer):
            self.assertEqual(lib.ds_send(channel, b'12345', 5, 100), LARGE)
            self.assertEqual(lib.ds_send(channel, b'1234', 4, 100), OK)
            self.assertEqual(read_exact(peer, 12), wire(b'1234'))

    def test_incoming_oversize_closes(self):
        with pair(4) as (channel, peer):
            peer.sendall(wire(b'12345'))
            self.assertEqual(receive(channel, 10)[:2], (LARGE, 0))
            self.assertEqual(receive(channel, 10)[:2], (CLOSED, 0))

    def test_exact_maximum(self):
        with pair(4096) as (channel, peer):
            payload = bytes(range(256)) * 16
            peer.sendall(wire(payload))
            self.assertEqual(receive(channel, 4096), (OK, 4096, payload))

    def test_idle_timeout_retry(self):
        with pair() as (channel, peer):
            start = time.monotonic()
            self.assertEqual(receive(channel, 16, 30)[:2], (TIMEOUT, 0))
            elapsed = time.monotonic() - start
            self.assertGreater(elapsed, .015)
            self.assertLess(elapsed, .5)
            peer.sendall(wire(b'after timeout'))
            self.assertEqual(receive(channel, 16), (OK, 13, b'after timeout'))

    def test_poll_and_forever(self):
        with pair() as (channel, peer):
            self.assertEqual(receive(channel, 16, 0)[:2], (TIMEOUT, 0))
            def delayed_send():
                time.sleep(.01)
                peer.sendall(wire(b'poll'))
            worker = threading.Thread(target=delayed_send)
            worker.start()
            self.assertEqual(receive(channel, 16, -1), (OK, 4, b'poll'))
            worker.join()

    def test_malformed_magic_closes(self):
        with pair() as (channel, peer):
            peer.sendall(b'BAD!' + struct.pack('<I', 0))
            self.assertEqual(receive(channel, 16)[:2], (PROTOCOL, 0))
            self.assertEqual(lib.ds_send(channel, b'x', 1, 100), CLOSED)

    def test_idle_eof_and_truncated_frame(self):
        for partial in [b'', b'DS0', b'DS01' + struct.pack('<I', 5) + b'ab']:
            with self.subTest(partial=partial), pair() as (channel, peer):
                peer.sendall(partial)
                peer.shutdown(socket.SHUT_WR)
                self.assertEqual(receive(channel, 16)[:2], (CLOSED, 0))

    def test_partial_header_timeout_invalidates(self):
        with pair() as (channel, peer):
            peer.sendall(b'DS')
            self.assertEqual(receive(channel, 16, 20)[:2], (CLOSED, 0))
            self.assertEqual(receive(channel, 16, 20)[:2], (CLOSED, 0))

    def test_retained_header_payload_timeout_invalidates(self):
        with pair() as (channel, peer):
            peer.sendall(b'DS01' + struct.pack('<I', 5))
            self.assertEqual(receive(channel, 0)[:2], (SMALL, 5))
            self.assertEqual(receive(channel, 5, 20)[:2], (CLOSED, 0))

    def test_partial_send_timeout_invalidates(self):
        with pair(32 * 1024 * 1024) as (channel, peer):
            peer.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            payload = C.create_string_buffer(32 * 1024 * 1024)
            self.assertEqual(lib.ds_send(channel, payload, len(payload), 20), CLOSED)
            self.assertEqual(lib.ds_send(channel, b'x', 1, 100), CLOSED)

    def test_uint32_max_length_no_wrap_or_allocation(self):
        with pair(0xffffffff) as (channel, peer):
            peer.sendall(b'DS01' + struct.pack('<I', 0xffffffff))
            self.assertEqual(receive(channel, 0)[:2], (SMALL, 0xffffffff))

    def test_invalid_args_and_endpoint_clear_out(self):
        cases = [(None, 0, 4, 0, INVALID), (b'tcp://127.0.0.1:1', 9, 4, 0, INVALID),
                 (b'tcp://127.0.0.1:1', 0, 0, 0, INVALID),
                 (b'tcp://127.0.0.1:1', 0, 4, -2, INVALID),
                 (b'shm://x', 0, 4, 0, UNSUPPORTED),
                 (b'tcp://localhost:1', 0, 4, 0, UNSUPPORTED),
                 (b'tcp://127.0.0.1:0', 0, 4, 0, INVALID),
                 (b'tcp://127.0.0.1:65536', 0, 4, 0, INVALID),
                 (b'tcp://127.0.0.1:3garbage', 0, 4, 0, INVALID)]
        for endpoint, role, maximum, timeout, expected in cases:
            output = C.c_void_p(123)
            self.assertEqual(lib.ds_open(endpoint, role, maximum, timeout, C.byref(output)), expected)
            self.assertIsNone(output.value)
        self.assertEqual(lib.ds_open(b'tcp://127.0.0.1:1', 0, 4, 0, None), INVALID)
        with pair() as (channel, _):
            required = C.c_uint32(123)
            self.assertEqual(lib.ds_send(channel, None, 1, 0), INVALID)
            self.assertEqual(lib.ds_recv(channel, None, 2, C.byref(required), 0), INVALID)
            self.assertEqual(required.value, 0)
            self.assertEqual(lib.ds_recv(channel, None, 0, None, 0), INVALID)
        lib.ds_close(None)

    def test_listen_accepts_one_and_listen_timeout(self):
        temporary = socket.socket()
        temporary.bind(('127.0.0.1', 0))
        port = temporary.getsockname()[1]
        temporary.close()
        endpoint = ('tcp://127.0.0.1:%d' % port).encode()
        opened = []
        def listen():
            channel = C.c_void_p()
            opened.append((lib.ds_open(endpoint, 1, 1024, 1000, C.byref(channel)), channel))
        worker = threading.Thread(target=listen)
        worker.start()
        peer = None
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            try:
                peer = socket.create_connection(('127.0.0.1', port), timeout=.1)
                break
            except ConnectionRefusedError:
                time.sleep(.005)
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertIsNotNone(peer)
        self.assertEqual(opened[0][0], OK)
        try:
            peer.sendall(wire(b'listener'))
            self.assertEqual(receive(opened[0][1], 32), (OK, 8, b'listener'))
            with self.assertRaises(OSError):
                extra = socket.create_connection(('127.0.0.1', port), timeout=.1)
                extra.close()
        finally:
            peer.close()
            lib.ds_close(opened[0][1])
        output = C.c_void_p(123)
        self.assertEqual(lib.ds_open(endpoint, 1, 1024, 20, C.byref(output)), TIMEOUT)
        self.assertIsNone(output.value)


if __name__ == '__main__':
    unittest.main(argv=[__file__] + remaining, verbosity=2)
