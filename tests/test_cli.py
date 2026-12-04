#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import base64
import contextlib
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bindings/python"))
import dshare


def command(*arguments, **options):
    environment = dict(os.environ, PYTHONPATH=str(ROOT / "bindings/python"))
    return subprocess.run([sys.executable, "-m", "dshare", *arguments],
                          capture_output=True, timeout=8, env=environment, **options)


def listener():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    server.settimeout(5)
    return server, "tcp://127.0.0.1:%d" % server.getsockname()[1]


class CLITests(unittest.TestCase):
    def receive_cli_send(self, arguments, expected, input_bytes=None):
        server, endpoint = listener()
        results = queue.Queue()
        def receive():
            try:
                peer, _ = server.accept()
                with dshare.Channel._from_socket(peer) as channel:
                    results.put(channel.recv())
            except BaseException as error:
                results.put(error)
            finally:
                server.close()
        thread = threading.Thread(target=receive, daemon=True)
        thread.start()
        result = command("send", endpoint, *arguments, input=input_bytes)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        thread.join(6)
        self.assertFalse(thread.is_alive())
        value = results.get(timeout=1)
        if isinstance(value, BaseException):
            raise value
        self.assertEqual(value, expected)

    def test_help_and_version(self):
        result = command("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"send", result.stdout)
        self.assertIn(b"web", result.stdout)
        self.assertIn(dshare.__version__.encode(), command("--version").stdout)

    def test_send_hex_and_stdin_base64(self):
        self.receive_cli_send(["00ff41", "--encoding", "hex"], b"\x00\xffA")
        self.receive_cli_send(["--stdin", "--encoding", "base64"], b"\x00binary\xff",
                              base64.b64encode(b"\x00binary\xff"))

    def test_send_raw_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "payload.bin"
            source.write_bytes(b"\x00\xfe\xfffile")
            self.receive_cli_send(["--file", str(source)], source.read_bytes())

    def test_recv_json_and_count(self):
        probe, endpoint = listener()
        probe.close()
        environment = dict(os.environ, PYTHONPATH=str(ROOT / "bindings/python"))
        process = subprocess.Popen([sys.executable, "-m", "dshare", "recv", endpoint,
                                    "--format", "json", "--count", "2"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
        try:
            deadline = time.monotonic() + 4
            while True:
                try:
                    channel = dshare.connect(endpoint)
                    break
                except dshare.Error:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
            with channel:
                channel.send(b"\x00\xffbinary")
                channel.send(b"")
            output, errors = process.communicate(timeout=7)
            self.assertEqual(process.returncode, 0, errors.decode())
            records = [json.loads(line) for line in output.splitlines()]
            self.assertEqual(base64.b64decode(records[0]["data_base64"]), b"\x00\xffbinary")
            self.assertNotIn("text", records[0])
            self.assertEqual(records[1]["bytes"], 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()

    def test_invalid_input_and_nonloopback_web_are_rejected(self):
        result = command("send", "tcp://127.0.0.1:1", "zz", "--encoding", "hex")
        self.assertNotEqual(result.returncode, 0)
        result = command("send", "tcp://127.0.0.1:1", "message", "--stdin")
        self.assertEqual(result.returncode, 2)
        result = command("web", "--host", "0.0.0.0", "--no-browser")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"127.0.0.1", result.stderr)

    def test_recv_output_preserves_binary_without_format_flag(self):
        server, endpoint = listener()
        payload = b"\x00\xfe\xffbinary\n"
        failure = queue.Queue()
        def send():
            try:
                peer, _ = server.accept()
                with dshare.Channel._from_socket(peer) as channel:
                    channel.send(payload)
            except BaseException as error:
                failure.put(error)
            finally:
                server.close()
        thread = threading.Thread(target=send, daemon=True)
        thread.start()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "received.bin"
            result = command("recv", endpoint, "--connect", "--output", str(output))
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            self.assertEqual(result.stdout, b"")
            self.assertEqual(output.read_bytes(), payload)
        thread.join(6)
        self.assertFalse(thread.is_alive())
        if not failure.empty():
            raise failure.get()

    def test_timeout_help_describes_per_operation_bound(self):
        result = command("send", "--help")
        text = b" ".join(result.stdout.split())
        self.assertNotIn(b"whole-operation", text)
        self.assertIn(b"for each send/receive", text)
        self.assertIn(b"not a whole-process deadline", text)

    def test_setup_errors_are_actionable(self):
        # Mistakes from a practical trial; exit status stays 1 for each.
        server, endpoint = listener()
        server.close()
        cases = [
            (["send", endpoint, "x"], ["connect to " + endpoint[6:], "Connection refused",
                                       "Start the listener first"]),
            (["send", "tcp://localhost:9000", "x"], ["numeric IPv4", "tcp://127.0.0.1:7001"]),
            (["recv", "127.0.0.1:9000"], ["only tcp://", "got '127.0.0.1:9000'"]),
            (["send", endpoint, "abcdef", "--max-message-bytes", "3"],
             ["message is 6 bytes; --max-message-bytes is 3"]),
        ]
        for arguments, expected in cases:
            with self.subTest(arguments=arguments):
                result = command(*arguments)
                self.assertEqual(result.returncode, 1, result.stderr)
                for text in expected:
                    self.assertIn(text, result.stderr.decode())

    def test_recv_reports_non_ds01_peer_bytes_only_from_header(self):
        server, endpoint = listener()
        def serve():
            with server:
                peer, _ = server.accept()
                with peer, contextlib.suppress(OSError):
                    peer.sendall(b"GET /private HTTP/1.1\r\n\r\n")
                    peer.recv(1)  # until the CLI disconnects (EOF or reset)
        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        result = command("recv", endpoint, "--connect")
        thread.join(6)
        errors = result.stderr.decode()
        self.assertEqual(result.returncode, 1, errors)
        self.assertIn("received 47 45 54 20", errors)
        self.assertNotIn("private", errors)

    def test_failed_receive_preserves_existing_output(self):
        server, endpoint = listener()
        server.close()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "existing.bin"
            output.write_bytes(b"keep existing data")
            result = command("recv", endpoint, "--connect", "--output", str(output),
                             "--timeout-ms", "100")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_bytes(), b"keep existing data")


if __name__ == "__main__":
    unittest.main(verbosity=2)
