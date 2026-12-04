#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the default stdlib backend, raw frames, and optional native interop."""
import contextlib
import os
from pathlib import Path
import queue
import select
import socket
import struct
import subprocess
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bindings/python'))
import dshare
from dshare import _native


def wire(payload):
    return b'DS01' + struct.pack('<I', len(payload)) + payload


def read_exact(peer, count):
    output = bytearray()
    while len(output) < count:
        data = peer.recv(count - len(output))
        if not data:
            raise AssertionError('unexpected EOF')
        output.extend(data)
    return bytes(output)


def wait_for_queued_bytes(channel, count, timeout=1):
    """Synchronize poll preconditions without consuming the receiver's bytes.

    sendall only acknowledges the sender's local socket buffer. Readability
    guarantees at least one byte, so peek until the complete intended prefix is
    queued before testing an immediate nonblocking receive.
    """
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError('receiver did not queue %d bytes' % count)
        readable, _, _ = select.select([channel._socket], [], [], remaining)
        if not readable:
            raise AssertionError('receiver did not become readable')
        try:
            queued = channel._socket.recv(count, socket.MSG_PEEK)
        except BlockingIOError:
            continue
        if not queued:
            raise AssertionError('unexpected EOF while waiting for bytes')
        if len(queued) == count:
            return


@contextlib.contextmanager
def pair(maximum=1048576, native=False):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        endpoint = 'tcp://127.0.0.1:%d' % listener.getsockname()[1]
        factory = dshare.native_connect if native else dshare.connect
        with factory(endpoint, max_message_bytes=maximum) as channel:
            peer, _ = listener.accept()
            with peer:
                peer.settimeout(2)
                yield channel, peer


class PythonBackendTests(unittest.TestCase):
    def status(self, expected, operation):
        with self.assertRaises(dshare.Error) as caught:
            operation()
        self.assertEqual(caught.exception.status, expected)
        return caught.exception

    def test_default_works_with_missing_native_library(self):
        code = '''import dshare,socket
with socket.socket() as listener:
 listener.bind(('127.0.0.1',0));listener.listen(1)
 with dshare.connect('tcp://127.0.0.1:%d'%listener.getsockname()[1]) as channel:
  peer,_=listener.accept()
  with peer:
   channel.send(b'ok')
   assert peer.recv(8)==b'DS01\\x02\\x00\\x00\\x00'
   assert peer.recv(2)==b'ok'
assert dshare.Channel is not dshare.NativeChannel
assert dshare.Error is dshare._native.Error
'''
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'bindings/python'), DSHARE_LIBRARY='/missing/dshare/library')
        result = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr.decode())

    def test_binary_empty_and_bytes_like_send(self):
        with pair() as (channel, peer):
            for payload in [b'\x00\xffhello', b'', bytearray(b'bytearray'), memoryview(b'abcdef')[::2]]:
                expected = bytes(payload)
                channel.send(payload)
                self.assertEqual(read_exact(peer, len(expected) + 8), wire(expected))
                peer.sendall(wire(expected))
                self.assertEqual(channel.recv(), expected)

    def test_small_buffer_retains_header_and_next_frame(self):
        with pair() as (channel, peer):
            peer.sendall(wire(b'pending') + wire(b'next'))
            error = self.status(dshare.DS_BUFFER_SMALL, lambda: channel.recv_into(bytearray(2)))
            self.assertIsInstance(error, dshare.BufferTooSmall)
            self.assertEqual(error.required, 7)
            self.assertEqual(self.status(dshare.DS_BUFFER_SMALL, lambda: channel.recv_into(bytearray())).required, 7)
            self.assertEqual(channel.recv(), b'pending')
            output = bytearray(12)
            self.assertEqual(channel.recv_into(output), 4)
            self.assertEqual(output[:4], b'next')

    def test_fragmented_header_and_payload(self):
        with pair() as (channel, peer):
            failures = []
            def fragment():
                try:
                    for byte in wire(b'fragmented'):
                        peer.sendall(bytes([byte]))
                        time.sleep(.001)
                except Exception as exc:
                    failures.append(exc)
            worker = threading.Thread(target=fragment)
            worker.start()
            try:
                self.assertEqual(channel.recv(timeout_ms=1000), b'fragmented')
            finally:
                worker.join(2)
            self.assertFalse(worker.is_alive())
            self.assertFalse(failures)

    def test_whole_frame_deadline_not_per_fragment(self):
        with pair() as (channel, peer):
            peer.sendall(b'DS')
            start = time.monotonic()
            self.status(dshare.DS_CLOSED, lambda: channel.recv(timeout_ms=20))
            self.assertLess(time.monotonic() - start, .5)
            self.status(dshare.DS_CLOSED, lambda: channel.recv())

    def test_idle_timeout_and_poll_are_retryable(self):
        with pair() as (channel, peer):
            self.status(dshare.DS_TIMEOUT, lambda: channel.recv(timeout_ms=0))
            self.status(dshare.DS_TIMEOUT, lambda: channel.recv(timeout_ms=20))
            peer.sendall(wire(b'after'))
            self.assertEqual(channel.recv(), b'after')
            # Bytes queued before the call can be consumed by a poll operation.
            peer.sendall(wire(b''))
            wait_for_queued_bytes(channel, 8)
            self.assertEqual(channel.recv(timeout_ms=0), b'')

    def test_poll_partial_header_closes(self):
        with pair() as (channel, peer):
            peer.sendall(b'DS')
            wait_for_queued_bytes(channel, 2)
            self.status(dshare.DS_CLOSED, lambda: channel.recv(timeout_ms=0))
            self.status(dshare.DS_CLOSED, lambda: channel.send(b'no replay'))

    def test_pending_header_payload_timeout_closes(self):
        with pair() as (channel, peer):
            peer.sendall(b'DS01' + struct.pack('<I', 5))
            self.status(dshare.DS_BUFFER_SMALL, lambda: channel.recv_into(bytearray()))
            self.status(dshare.DS_CLOSED, lambda: channel.recv(timeout_ms=20))

    def test_partial_send_timeout_closes(self):
        with pair(32 * 1024 * 1024) as (channel, peer):
            peer.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            payload = bytearray(32 * 1024 * 1024)
            self.status(dshare.DS_CLOSED, lambda: channel.send(payload, timeout_ms=20))
            self.status(dshare.DS_CLOSED, lambda: channel.send(b'no replay'))

    def test_oversize_send_preserves_channel_incoming_closes(self):
        with pair(4) as (channel, peer):
            self.status(dshare.DS_TOO_LARGE, lambda: channel.send(b'12345'))
            channel.send(b'1234')
            self.assertEqual(read_exact(peer, 12), wire(b'1234'))
            peer.sendall(b'DS01' + struct.pack('<I', 5))
            self.status(dshare.DS_TOO_LARGE, lambda: channel.recv())
            self.status(dshare.DS_CLOSED, lambda: channel.recv())

    def test_bad_magic_eof_and_truncated_body(self):
        for frame, expected in [(b'BAD!' + b'\x00' * 4, dshare.DS_PROTOCOL),
                                (b'', dshare.DS_CLOSED),
                                (wire(b'hello')[:-2], dshare.DS_CLOSED)]:
            with self.subTest(frame=frame), pair() as (channel, peer):
                peer.sendall(frame)
                peer.shutdown(socket.SHUT_WR)
                self.status(expected, lambda: channel.recv())

    def test_maximum_header_is_bounded_without_allocation(self):
        with pair(0xffffffff) as (channel, peer):
            peer.sendall(b'DS01' + struct.pack('<I', 0xffffffff))
            error = self.status(dshare.DS_BUFFER_SMALL, lambda: channel.recv_into(bytearray()))
            self.assertEqual(error.required, 0xffffffff)

    def test_validation_and_close(self):
        for endpoint in ['shm://test', 'tcp://localhost:5555', 'tcp://127.0.0.1:0', 'tcp://127.0.0.1:65536']:
            with self.assertRaises(dshare.Error):
                dshare.connect(endpoint)
        for maximum in [0, -1, True, 1 << 32]:
            with self.assertRaises(ValueError):
                dshare.connect('tcp://127.0.0.1:5555', max_message_bytes=maximum)
        with pair() as (channel, peer):
            with self.assertRaises(TypeError):
                channel.send('text needs encoding')
            with self.assertRaises(TypeError):
                channel.recv_into(b'read only')
            with self.assertRaises(TypeError):
                channel.recv_into(memoryview(bytearray(8))[::2])
            with self.assertRaises(ValueError):
                channel.send(b'', timeout_ms=-2)
            channel.close()
            channel.close()
            self.status(dshare.DS_CLOSED, lambda: channel.recv())

    def test_listen_and_private_accepted_socket(self):
        # Public listen is blocking until its one peer arrives.
        with socket.socket() as temporary:
            temporary.bind(('127.0.0.1', 0))
            port = temporary.getsockname()[1]
        endpoint = 'tcp://127.0.0.1:%d' % port
        results = queue.Queue()
        def listen():
            try:
                with dshare.listen(endpoint, timeout_ms=1000) as channel:
                    results.put(channel.recv())
            except BaseException as exc:
                results.put(exc)
        worker = threading.Thread(target=listen)
        worker.start()
        deadline = time.monotonic() + 1
        while True:
            try:
                channel = dshare.connect(endpoint, timeout_ms=100)
                break
            except dshare.Error:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.005)
        with channel:
            channel.send(b'listening')
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results.get(timeout=1), b'listening')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); listener.listen(1)
            raw = socket.create_connection(listener.getsockname())
            accepted, _ = listener.accept()
            with dshare.Channel._from_socket(accepted) as channel, raw:
                raw.sendall(wire(b'demo'))
                self.assertEqual(channel.recv(), b'demo')


class NativeInteropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            _native._load_library()
        except OSError as exc:
            raise unittest.SkipTest('optional C library unavailable: %s' % exc)

    def test_pure_client_native_listener_bidirectional(self):
        self.exchange(pure_client=True)

    def test_native_client_pure_listener_bidirectional(self):
        self.exchange(pure_client=False)

    def exchange(self, pure_client):
        with socket.socket() as temporary:
            temporary.bind(('127.0.0.1', 0))
            endpoint = 'tcp://127.0.0.1:%d' % temporary.getsockname()[1]
        listen = dshare.native_listen if pure_client else dshare.listen
        connect = dshare.connect if pure_client else dshare.native_connect
        results = queue.Queue()
        payloads = [b'\x00native\xff', b'']
        def server():
            try:
                received = []
                with listen(endpoint, timeout_ms=1000) as channel:
                    for _ in payloads:
                        payload = channel.recv(timeout_ms=1000)
                        received.append(payload)
                        channel.send(payload[::-1], timeout_ms=1000)
                results.put(received)
            except BaseException as exc:
                results.put(exc)
        worker = threading.Thread(target=server)
        worker.start()
        deadline = time.monotonic() + 1
        while True:
            try:
                client = connect(endpoint, timeout_ms=100)
                break
            except dshare.Error as exc:
                if exc.status != dshare.DS_IO or time.monotonic() >= deadline:
                    raise
                time.sleep(.005)
        try:
            with client:
                for payload in payloads:
                    client.send(payload, timeout_ms=1000)
                    self.assertEqual(client.recv(timeout_ms=1000), payload[::-1])
        finally:
            worker.join(2)
        self.assertFalse(worker.is_alive())
        result = results.get(timeout=1)
        if isinstance(result, BaseException):
            raise result
        self.assertEqual(result, payloads)


if __name__ == '__main__':
    unittest.main(verbosity=2)
