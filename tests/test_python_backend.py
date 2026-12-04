#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the default stdlib backend, raw frames, and optional native interop."""
import contextlib
import errno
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


def closed_endpoint():
    with socket.socket() as temporary:
        temporary.bind(('127.0.0.1', 0))
        return 'tcp://127.0.0.1:%d' % temporary.getsockname()[1]


class DiagnosticTests(unittest.TestCase):
    """Trial setup mistakes keep their status but explain the specific problem."""
    def error(self, expected, operation):
        with self.assertRaises(dshare.Error) as caught:
            operation()
        self.assertEqual(caught.exception.status, expected)
        return caught.exception

    def test_refused_connect_keeps_os_cause_and_hint(self):
        endpoint = closed_endpoint()
        error = self.error(dshare.DS_IO, lambda: dshare.connect(endpoint))
        self.assertIsInstance(error.__cause__, ConnectionRefusedError)
        self.assertIn(endpoint[6:], str(error))
        self.assertIn(os.strerror(errno.ECONNREFUSED), str(error))
        self.assertIn('accepts only one peer', str(error))

    def test_listen_port_in_use_keeps_os_cause(self):
        with socket.socket() as holder:
            holder.bind(('127.0.0.1', 0))
            holder.listen(1)
            endpoint = 'tcp://127.0.0.1:%d' % holder.getsockname()[1]
            error = self.error(dshare.DS_IO, lambda: dshare.listen(endpoint, timeout_ms=0))
        self.assertEqual(error.__cause__.errno, errno.EADDRINUSE)
        self.assertIn('listen on ' + endpoint[6:], str(error))

    def test_open_timeout_names_endpoint_and_bound(self):
        endpoint = closed_endpoint()
        error = self.error(dshare.DS_TIMEOUT, lambda: dshare.listen(endpoint, timeout_ms=0))
        self.assertIn('no peer connected within 0 ms', str(error))

    def test_endpoint_errors_show_expected_form(self):
        for endpoint, status, problem in [
                ('tcp://localhost:9000', dshare.DS_UNSUPPORTED, 'localhost are not resolved'),
                ('127.0.0.1:9000', dshare.DS_UNSUPPORTED, 'only tcp://'),
                ('tcp://127.0.0.1', dshare.DS_INVALID, 'exactly one colon'),
                ('tcp://127.0.0.1:65536', dshare.DS_INVALID, '1 to 65535')]:
            with self.subTest(endpoint=endpoint):
                error = self.error(status, lambda: dshare.connect(endpoint))
                self.assertIn(problem, str(error))
                self.assertIn('tcp://127.0.0.1:7001', str(error))
                self.assertIn(repr(endpoint), str(error))
        long_endpoint = 'tcp://' + 'x' * 500 + ':1'
        error = self.error(dshare.DS_UNSUPPORTED, lambda: dshare.connect(long_endpoint))
        self.assertLess(len(str(error)), 400)

    def test_sizes_reported_without_payload(self):
        with pair(16) as (channel, peer):
            error = self.error(dshare.DS_TOO_LARGE, lambda: channel.send(b'SECRET-PAYLOAD-17'))
            self.assertIn('message is 17 bytes; max_message_bytes is 16', str(error))
            self.assertNotIn('SECRET', str(error))
            peer.sendall(b'DS01' + struct.pack('<I', 5000) + b'SECRET')
            error = self.error(dshare.DS_TOO_LARGE, lambda: channel.recv())
            self.assertIn('declares 5000 bytes', str(error))
            self.assertIn('max_message_bytes is 16', str(error))
            self.assertNotIn('SECRET', str(error))
            self.assertNotIn(b'SECRET'.hex(), str(error).replace(' ', ''))

    def test_invalid_framing_shows_only_magic_bytes(self):
        with pair() as (channel, peer):
            peer.sendall(b'GET /secret-path HTTP/1.1\r\n\r\n')
            error = self.error(dshare.DS_PROTOCOL, lambda: channel.recv())
        self.assertIn('received 47 45 54 20', str(error))
        self.assertIn('44 53 30 31', str(error))
        self.assertNotIn('secret', str(error))
        self.assertNotIn('2f 73 65', str(error))  # '/se' from bytes 4-6

    def test_receive_reset_keeps_os_cause(self):
        with pair() as (channel, peer):
            peer.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
            peer.close()  # abortive close sends a reset
            error = self.error(dshare.DS_IO, lambda: channel.recv())
        self.assertIsInstance(error.__cause__, ConnectionResetError)
        self.assertIn('receive failed', str(error))

    def test_error_compatibility(self):
        error = dshare.Error(dshare.DS_IO)
        self.assertEqual((str(error), error.status, error.required, error.detail),
                         ('socket I/O failure', dshare.DS_IO, 0, None))
        small = dshare.BufferTooSmall(dshare.DS_BUFFER_SMALL, 9)
        self.assertEqual((small.required, str(small)), (9, 'receive buffer too small'))


class NativeInteropTests(unittest.TestCase):
    def test_native_endpoint_and_size_details(self):
        error = PythonBackendTests.status(self, dshare.DS_UNSUPPORTED,
                                          lambda: dshare.native_connect('tcp://localhost:9'))
        self.assertIn('tcp://127.0.0.1:7001', str(error))
        error = PythonBackendTests.status(self, dshare.DS_INVALID,
                                          lambda: dshare.native_connect('tcp://127.0.0.1'))
        self.assertIn("got 'tcp://127.0.0.1'", str(error))
        with pair(4, native=True) as (channel, _):
            error = PythonBackendTests.status(self, dshare.DS_TOO_LARGE,
                                              lambda: channel.send(b'12345'))
        self.assertIn('message is 5 bytes; max_message_bytes is 4', str(error))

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
