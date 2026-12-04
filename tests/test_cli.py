#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import base64
import json
import os
from pathlib import Path
import queue
import select
import socket
import struct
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


def finish(process, timeout=8):
    try:
        output, errors = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise
    return process.returncode, output, errors.decode()


def reap(process):
    if process.poll() is None:
        process.kill()
        process.communicate(timeout=5)


# 32 KiB: large enough to be a realistic frame, small enough to remain queued
# in default loopback socket buffers while the peer deliberately reads late.
LATE_PAYLOAD = bytes(range(256)) * 128


def wire(payload):
    return b"DS01" + struct.pack("<I", len(payload)) + payload


def read_frame(peer):
    def exact(count):
        output = bytearray()
        while len(output) < count:
            data = peer.recv(count - len(output))
            if not data:
                raise EOFError("EOF after %d of %d bytes" % (len(output), count))
            output.extend(data)
        return bytes(output)
    header = exact(8)
    if header[:4] != b"DS01":
        raise AssertionError("bad magic %r" % header[:4])
    return exact(struct.unpack("<I", header[4:])[0])


def wait_queued(peer, count, timeout=5):
    """Wait until count bytes are queued at peer without consuming them.

    Bounded by an absolute monotonic deadline: a short queued prefix stays
    readable, so select alone would spin forever, and EOF is reported
    explicitly instead of being re-polled.
    """
    deadline = time.monotonic() + timeout
    queued = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError("only %d of %d bytes queued after %.1f s"
                                 % (queued, count, timeout))
        readable, _, _ = select.select([peer], [], [], remaining)
        if not readable:
            continue
        data = peer.recv(count, socket.MSG_PEEK)
        if not data:
            raise EOFError("peer closed with 0 of %d bytes queued" % count)
        queued = len(data)
        if queued >= count:
            return
        # The prefix remains readable; back off briefly rather than spin.
        time.sleep(min(0.01, max(0.0, deadline - time.monotonic())))


def connected_pair():
    server, _ = listener()
    with server:
        client = socket.create_connection(server.getsockname(), timeout=5)
        peer, _ = server.accept()
    peer.settimeout(5)
    return client, peer


class InterruptingSocket:
    """Real socket whose recv_into is always interrupted (EINTR).

    Python normally retries EINTR itself (PEP 475), so this models the narrow
    case where InterruptedError escapes. The call cap turns an unbounded retry
    loop into a prompt failure instead of a hung test.
    """
    def __init__(self, real, cap=10000):
        self.real, self.cap, self.calls = real, cap, 0

    def recv_into(self, buffer):
        self.calls += 1
        if self.calls > self.cap:
            raise AssertionError("recv_into retried %d times past the bound" % self.cap)
        raise InterruptedError(4, "Interrupted system call")

    def shutdown(self, how):
        self.real.shutdown(how)

    def fileno(self):
        return self.real.fileno()

    def close(self):
        self.real.close()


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

    # One-shot send teardown. Trial: a peer that sent a command first lost the
    # CLI's already-sent frame to a connection reset while the CLI exited 0.
    def send_file(self, payload, *arguments):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        source = Path(directory.name) / "payload.bin"
        source.write_bytes(payload)
        server, endpoint = listener()
        environment = dict(os.environ, PYTHONPATH=str(ROOT / "bindings/python"))
        with server:
            process = subprocess.Popen(
                [sys.executable, "-m", "dshare", "send", endpoint, "--file", str(source),
                 *arguments],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
            self.addCleanup(reap, process)
            peer, _ = server.accept()
        peer.settimeout(5)
        return process, peer

    def test_send_survives_unread_peer_message_when_peer_reads_late(self):
        # Deterministic worst case: the peer reads only after the CLI exited.
        # Before the fix this lost the frame to ECONNRESET in 20/20 local runs.
        # The whole frame must sit in socket buffers until the peer reads, so
        # keep it small enough for conservative default buffer sizes.
        payload = LATE_PAYLOAD
        process, peer = self.send_file(payload)  # default bound
        with peer:
            peer.sendall(wire(b'{"cmd":"acquire"}'))
            code, _, errors = finish(process)
            self.assertEqual(read_frame(peer), payload)
            self.assertEqual(peer.recv(1), b"")  # orderly FIN, not a reset
        self.assertEqual(code, 0, errors)
        self.assertIn("did not close within 1000 ms", errors)
        self.assertIn("Delivery is unconfirmed", errors)

    def test_send_listen_survives_unread_peer_message_when_peer_reads_late(self):
        # The original trial role: `send --listen --file`, and a controller
        # that connects, sends its request first and reads the result later.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        source = Path(directory.name) / "frame.bin"
        source.write_bytes(LATE_PAYLOAD)
        probe, endpoint = listener()
        address = probe.getsockname()
        probe.close()
        environment = dict(os.environ, PYTHONPATH=str(ROOT / "bindings/python"))
        process = subprocess.Popen(
            [sys.executable, "-m", "dshare", "send", endpoint, "--listen", "--file",
             str(source)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
        self.addCleanup(reap, process)
        deadline = time.monotonic() + 5
        while True:
            try:
                peer = socket.create_connection(address, timeout=1)
                break
            except OSError:
                if time.monotonic() >= deadline or process.poll() is not None:
                    raise
                time.sleep(0.02)
        peer.settimeout(5)
        with peer:
            peer.sendall(wire(b'{"cmd":"acquire","n":1}'))
            code, _, errors = finish(process)
            self.assertEqual(read_frame(peer), LATE_PAYLOAD)
            self.assertEqual(peer.recv(1), b"")
        self.assertEqual(code, 0, errors)
        self.assertIn("did not close within 1000 ms", errors)

    def test_teardown_interrupted_reads_respect_bound(self):
        # Repeated InterruptedError must not evade the absolute expiry,
        # including a zero bound. Old code retried without checking it.
        for bound in (0, 200):
            with self.subTest(close_wait_ms=bound):
                client, peer = connected_pair()
                with peer:
                    channel = dshare.Channel._from_socket(client)
                    fake = InterruptingSocket(channel._socket)
                    channel._socket = fake
                    started = time.monotonic()
                    self.assertEqual(channel._finish_after_send(bound), (False, 0))
                    self.assertLess(time.monotonic() - started, 2)
                    self.assertLessEqual(fake.calls, 1 if bound == 0 else 100)
                    self.assertEqual(peer.recv(1), b"")  # half-closed, then closed
                    with self.assertRaises(dshare.Error):
                        channel.send(b"x")

    def test_wait_queued_helper_is_bounded(self):
        client, peer = connected_pair()
        with client, peer:
            client.sendall(b"abc")  # a short prefix stays readable
            started = time.monotonic()
            with self.assertRaisesRegex(AssertionError, "only 3 of 14"):
                wait_queued(peer, 14, timeout=0.3)
            self.assertLess(time.monotonic() - started, 2)
            client.sendall(b"x" * 11)
            wait_queued(peer, 14)
            self.assertEqual(len(peer.recv(14)), 14)
            client.close()
            started = time.monotonic()
            with self.assertRaises(EOFError):
                wait_queued(peer, 1)
            self.assertLess(time.monotonic() - started, 2)

    def test_send_returns_when_peer_closes_and_minus_one_waits(self):
        process, peer = self.send_file(b"result", "--close-wait-ms", "-1")
        with peer:
            peer.sendall(wire(b"command"))
            self.assertEqual(read_frame(peer), b"result")
            self.assertEqual(peer.recv(1), b"")  # sender half-closed
            # -1 must keep waiting while the peer remains open.
            with self.assertRaises(subprocess.TimeoutExpired):
                process.wait(0.3)
        code, _, errors = finish(process)
        self.assertEqual(code, 0, errors)
        self.assertIn("discarded 15 unread byte(s)", errors)
        self.assertNotIn("warning", errors)

    def test_send_clean_peer_close_does_not_wait_for_bound(self):
        process, peer = self.send_file(b"x", "--close-wait-ms", "60000")
        with peer:
            self.assertEqual(read_frame(peer), b"x")
        started = time.monotonic()
        code, output, errors = finish(process)
        self.assertEqual((code, output, errors), (0, b"", ""))
        self.assertLess(time.monotonic() - started, 30)

    def test_send_close_wait_bounds_continuously_sending_peer(self):
        process, peer = self.send_file(b"payload", "--close-wait-ms", "300")
        stop = threading.Event()
        def pump():
            try:
                while not stop.is_set():
                    peer.sendall(wire(b"telemetry" * 100))
            except OSError:
                pass
        thread = threading.Thread(target=pump, daemon=True)
        try:
            thread.start()
            self.assertEqual(read_frame(peer), b"payload")
            code, _, errors = finish(process)
        finally:
            stop.set()
            try:
                peer.shutdown(socket.SHUT_RDWR)  # wakes a blocked sendall
            except OSError:
                pass
            thread.join(7)
            peer.close()
        self.assertFalse(thread.is_alive(), "continuous-pump worker did not terminate")
        self.assertEqual(code, 0, errors)
        self.assertIn("did not close within 300 ms", errors)

    def test_send_close_wait_zero_half_closes_without_waiting(self):
        process, peer = self.send_file(b"zero", "--close-wait-ms", "0")
        with peer:
            code, _, errors = finish(process)
            self.assertEqual(read_frame(peer), b"zero")
            self.assertEqual(peer.recv(1), b"")
        self.assertEqual(code, 0, errors)
        self.assertIn("did not close within 0 ms", errors)

    def test_send_reports_peer_reset_after_send(self):
        # The peer closes with the frame unread, which resets the connection.
        process, peer = self.send_file(b"unread")
        wait_queued(peer, 14)
        peer.close()
        code, _, errors = finish(process)
        self.assertEqual(code, 1, errors)
        self.assertIn("message was sent, but the connection failed", errors)
        self.assertIn("may not have read the message", errors)

    def test_close_wait_validation(self):
        result = command("send", "tcp://127.0.0.1:1", "x", "--close-wait-ms", "-2")
        self.assertEqual(result.returncode, 2)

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
