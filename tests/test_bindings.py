#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Real localhost bindings tests. Build CMake and Cargo examples first.

DSHARE_LIBRARY selects the shared library; DSHARE_BUILD_DIR locates C++
executables (default project/build). No third-party Python packages required.
Rust/C++ integration tests skip if their built examples are absent.
"""
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bindings/python"))
from dshare import _native as dshare

BUILD = Path(os.environ.get("DSHARE_BUILD_DIR", str(ROOT / "build")))
RUST = ROOT / "bindings/rust/target/debug/examples"


def endpoint():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return "tcp://127.0.0.1:%d" % sock.getsockname()[1]


def connect_retry(address, **options):
    deadline = time.monotonic() + 5
    while True:
        try:
            return dshare.connect(address, **options)
        except dshare.Error as error:
            if error.status != dshare.DS_IO or time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def start_server(address, operation, **options):
    results = queue.Queue()
    def run():
        try:
            with dshare.listen(address, **options) as channel:
                results.put((True, operation(channel)))
        except BaseException as error:
            results.put((False, error))
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, results


def finish_server(test, thread, results):
    thread.join(7)
    test.assertFalse(thread.is_alive(), "server did not finish")
    ok, value = results.get(timeout=1)
    if not ok:
        raise value
    return value


def run_sender(command, address, payload):
    # A failed initial connect is retried while the receiver starts. Every
    # attempt is a fresh process/connection; no successful message is replayed.
    deadline = time.monotonic() + 4
    while True:
        result = subprocess.run([str(command), address, payload], capture_output=True, timeout=7)
        if result.returncode == 0:
            return
        if time.monotonic() >= deadline:
            raise AssertionError(result.stderr.decode("utf-8", "replace"))
        time.sleep(0.02)


class PythonBindingTests(unittest.TestCase):
    def test_binary_empty_and_request_reply(self):
        address = endpoint()
        payload = b"\x00\xff\x00binary" * 257
        def receive(channel):
            first, second = channel.recv(), channel.recv()
            channel.send(first[::-1])
            return first, second
        thread, results = start_server(address, receive)
        with connect_retry(address) as channel:
            channel.send(payload)
            channel.send(b"")
            self.assertEqual(channel.recv(), payload[::-1])
        self.assertEqual(finish_server(self, thread, results), (payload, b""))

    def test_small_buffer_retains_frame(self):
        address = endpoint()
        def receive(channel):
            with self.assertRaises(dshare.BufferTooSmall) as caught:
                channel.recv_into(bytearray(2))
            self.assertEqual(caught.exception.required, 8)
            return channel.recv()
        thread, results = start_server(address, receive)
        with connect_retry(address) as channel:
            channel.send(b"retained")
        self.assertEqual(finish_server(self, thread, results), b"retained")

    def test_idle_timeout_is_retryable_and_close_is_idempotent(self):
        address = endpoint()
        gate = threading.Event()
        def receive(channel):
            gate.wait(3)
            channel.send(b"after timeout")
        thread, results = start_server(address, receive)
        channel = connect_retry(address)
        try:
            with self.assertRaises(dshare.Error) as caught:
                channel.recv(timeout_ms=20)
            self.assertEqual(caught.exception.status, dshare.DS_TIMEOUT)
            gate.set()
            self.assertEqual(channel.recv(), b"after timeout")
        finally:
            channel.close()
            channel.close()
            gate.set()
        with self.assertRaises(dshare.Error) as caught:
            channel.send(b"closed")
        self.assertEqual(caught.exception.status, dshare.DS_CLOSED)
        finish_server(self, thread, results)

    def test_outgoing_limit_rejection_leaves_channel_open(self):
        address = endpoint()
        thread, results = start_server(address, lambda ch: ch.recv(), max_message_bytes=8)
        with connect_retry(address, max_message_bytes=8) as channel:
            with self.assertRaises(dshare.Error) as caught:
                channel.send(b"too long!")
            self.assertEqual(caught.exception.status, dshare.DS_TOO_LARGE)
            channel.send(b"fits")
        self.assertEqual(finish_server(self, thread, results), b"fits")


class CrossLanguageTests(unittest.TestCase):
    def sender_to_python(self, executable, expected):
        if not executable.is_file():
            self.skipTest("build example first: %s" % executable)
        address = endpoint()
        thread, results = start_server(address, lambda channel: channel.recv())
        run_sender(executable, address, expected)
        self.assertEqual(finish_server(self, thread, results), expected.encode("utf-8"))

    def python_to_receiver(self, executable, payload):
        if not executable.is_file():
            self.skipTest("build example first: %s" % executable)
        address = endpoint()
        process = subprocess.Popen([str(executable), address], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            with connect_retry(address) as channel:
                channel.send(payload)
            output, errors = process.communicate(timeout=7)
            self.assertEqual(process.returncode, 0, errors.decode("utf-8", "replace"))
            self.assertEqual(output, payload + b"\n")
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()

    def test_cpp_to_python(self):
        self.sender_to_python(BUILD / "dshare_cpp_send", "C++ to Python")

    def test_python_to_cpp(self):
        self.python_to_receiver(BUILD / "dshare_cpp_receive", b"Python\x00to\xffC++")

    def test_rust_to_python(self):
        self.sender_to_python(RUST / "send", "Rust to Python")

    def test_python_to_rust(self):
        self.python_to_receiver(RUST / "receive", b"Python\x00to\xffRust")


if __name__ == "__main__":
    unittest.main(verbosity=2)
