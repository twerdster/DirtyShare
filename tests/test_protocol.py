#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the published pure-Python wire example against the native binding."""
from pathlib import Path
import importlib.util
import socket
import struct
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bindings/python'))
from dshare import _native as dshare

spec = importlib.util.spec_from_file_location('protocol_client', ROOT / 'examples/python/protocol_client.py')
protocol = importlib.util.module_from_spec(spec)
spec.loader.exec_module(protocol)


class ProtocolTests(unittest.TestCase):
    def test_pure_python_and_native_binary_empty_round_trip(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            endpoint = 'tcp://127.0.0.1:%d' % listener.getsockname()[1]
            with dshare.connect(endpoint, max_message_bytes=4096) as channel:
                peer, _ = listener.accept()
                with peer:
                    for payload in [b'\x00hello\xff\x80', b'']:
                        protocol.send(peer, payload)
                        self.assertEqual(channel.recv(), payload)
                        channel.send(payload)
                        self.assertEqual(protocol.receive(peer), payload)

    def test_fragmented_valid_frame_reaches_native_receiver(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            endpoint = 'tcp://127.0.0.1:%d' % listener.getsockname()[1]
            with dshare.connect(endpoint) as channel:
                peer, _ = listener.accept()
                with peer:
                    frame = b'DS01' + struct.pack('<I', 5) + b'hello'
                    failures = []
                    def fragment():
                        try:
                            for byte in frame:
                                peer.sendall(bytes([byte]))
                                time.sleep(.001)
                        except Exception as exc:
                            failures.append(exc)
                    worker = threading.Thread(target=fragment)
                    worker.start()
                    try:
                        self.assertEqual(channel.recv(timeout_ms=1000), b'hello')
                    finally:
                        worker.join(2)
                    self.assertFalse(worker.is_alive())
                    self.assertFalse(failures)

    def test_pure_receiver_rejects_oversize_before_payload(self):
        receiver, sender = socket.socketpair()
        with receiver, sender:
            sender.sendall(b'DS01' + struct.pack('<I', protocol.MAX_MESSAGE + 1))
            with self.assertRaisesRegex(ValueError, 'receive limit'):
                protocol.receive(receiver)


if __name__ == '__main__':
    unittest.main(verbosity=2)
