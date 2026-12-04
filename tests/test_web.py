#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import base64
import http.client
import json
from pathlib import Path
import queue
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bindings/python"))
import dshare
from dshare.web.server import create_server, MAX_BODY, MAX_MESSAGE


class WebStartupTests(unittest.TestCase):
    def test_startup_and_real_echo_do_not_resolve_server_hostname(self):
        with patch("socket.getfqdn", side_effect=AssertionError("unexpected DNS lookup")):
            server = create_server(port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=8)
            try:
                self.assertEqual(server.server_name, "127.0.0.1")
                connection.request("POST", "/api/demo", body=json.dumps({"data": "without DNS"}),
                                   headers={"Content-Type": "application/json",
                                            "X-DirtyShare-Token": server.token})
                response = connection.getresponse()
                result = json.loads(response.read())
                self.assertEqual(response.status, 200, result)
                self.assertEqual(base64.b64decode(result["data_base64"]), b"without DNS")
            finally:
                connection.close()
                server.shutdown()
                server.server_close()
                thread.join(2)


class WebTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        Path(self.directory.name, "index.html").write_text(
            '<meta name="dirtyshare-token" content="{{DIRTYSHARE_TOKEN}}">', encoding="utf-8")
        self.server = create_server(port=0, static_dir=self.directory.name)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)
        self.directory.cleanup()

    def request(self, method, path, body=None, *, token=True, origin=None, host=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        values = dict(headers or {})
        if token:
            values["X-DirtyShare-Token"] = self.server.token if token is True else token
        if origin is not None:
            values["Origin"] = origin
        if host is not None:
            values["Host"] = host
        raw = json.dumps(body).encode() if body is not None else None
        if body is not None:
            values["Content-Type"] = "application/json"
        try:
            connection.request(method, path, body=raw, headers=values)
            response = connection.getresponse()
            data = response.read()
            return response.status, dict(response.getheaders()), data
        finally:
            connection.close()

    def api(self, path, body):
        status, _, raw = self.request("POST", path, body)
        return status, json.loads(raw)

    def test_serves_token_and_status_without_cors(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(self.server.token.encode(), body)
        self.assertNotIn(b"{{DIRTYSHARE_TOKEN}}", body)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        status, _, raw = self.request("GET", "/api/status")
        result = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(result["backend"], "python")
        self.assertEqual(result["channels"], [])

    def test_demo_uses_real_tcp_and_echoes_unicode(self):
        status, result = self.api("/api/demo", {"data": "hello λ 🕺"})
        self.assertEqual(status, 200, result)
        self.assertEqual(result["text"], "hello λ 🕺")
        self.assertEqual(result["sent"], result["received"])
        self.assertEqual(base64.b64decode(result["data_base64"]), "hello λ 🕺".encode())
        self.assertGreaterEqual(result["duration_ms"], 0)

    def test_demo_echoes_full_size_message(self):
        text = "a" * MAX_MESSAGE
        status, result = self.api("/api/demo", {"data": text})
        self.assertEqual(status, 200, result.get("error"))
        self.assertEqual(result["sent"], MAX_MESSAGE)
        self.assertEqual(result["received"], MAX_MESSAGE)
        self.assertEqual(base64.b64decode(result["data_base64"]), text.encode())

    def test_channel_connect_send_receive_close(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(5)
        results = queue.Queue()
        def peer():
            try:
                accepted, _ = listener.accept()
                with dshare.Channel._from_socket(accepted) as channel:
                    results.put(channel.recv())
                    channel.send(b"reply\xff")
            except BaseException as error:
                results.put(error)
            finally:
                listener.close()
        thread = threading.Thread(target=peer, daemon=True)
        thread.start()
        endpoint = "tcp://127.0.0.1:%d" % listener.getsockname()[1]
        status, result = self.api("/api/channel/open", {"endpoint": endpoint, "role": "connect"})
        self.assertEqual(status, 200, result)
        identifier = result["channel"]["id"]
        status, result = self.api("/api/channel/send", {"channel_id": identifier, "encoding": "hex", "data": "0011ff"})
        self.assertEqual(status, 200, result)
        self.assertEqual(result["bytes"], 3)
        status, result = self.api("/api/channel/recv", {"channel_id": identifier})
        self.assertEqual(status, 200, result)
        self.assertEqual(base64.b64decode(result["data_base64"]), b"reply\xff")
        self.assertNotIn("text", result)
        self.assertEqual(self.api("/api/channel/close", {"channel_id": identifier}), (200, {"closed": True}))
        thread.join(6)
        self.assertFalse(thread.is_alive())
        value = results.get(timeout=1)
        if isinstance(value, BaseException):
            raise value
        self.assertEqual(value, b"\x00\x11\xff")

    def test_channel_listen_and_idle_timeout(self):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        endpoint = "tcp://127.0.0.1:%d" % probe.getsockname()[1]
        probe.close()
        results = queue.Queue()
        thread = threading.Thread(target=lambda: results.put(self.api("/api/channel/open", {
            "endpoint": endpoint, "role": "listen", "timeout_ms": 2000})), daemon=True)
        thread.start()
        deadline = time.monotonic() + 2
        while True:
            try:
                client = dshare.connect(endpoint, timeout_ms=500)
                break
            except dshare.Error:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)
        try:
            thread.join(3)
            status, result = results.get(timeout=1)
            self.assertEqual(status, 200, result)
            identifier = result["channel"]["id"]
            status, result = self.api("/api/channel/recv", {"channel_id": identifier, "timeout_ms": 10})
            self.assertEqual(status, 409)
            self.assertEqual(result["error"]["status"], dshare.DS_TIMEOUT)
            client.send(b"after idle")
            status, result = self.api("/api/channel/recv", {"channel_id": identifier})
            self.assertEqual(status, 200, result)
            self.assertEqual(result["text"], "after idle")
        finally:
            client.close()

    def test_token_host_and_origin_rejections(self):
        for token in (False, "incorrect"):
            status, _, raw = self.request("POST", "/api/demo", {"data": "x"}, token=token)
            self.assertEqual(status, 403)
            self.assertIn("error", json.loads(raw))
        for method, path, body in (("POST", "/api/demo", {"data": "x"}), ("GET", "/api/status", None)):
            self.assertEqual(self.request(method, path, body, origin="https://attacker.example")[0], 403)
        self.assertEqual(self.request("GET", "/api/status", host="attacker.example:%d" % self.port)[0], 403)
        origin = "http://localhost:%d" % self.port
        self.assertEqual(self.request("POST", "/api/demo", {"data": "ok"}, origin=origin)[0], 200)

    def test_limits_and_unknown_routes_return_json(self):
        for body in ({"endpoint": "tcp://127.0.0.1:1", "max_message_bytes": MAX_MESSAGE + 1},
                     {"endpoint": "tcp://127.0.0.1:1", "timeout_ms": -1},
                     {"endpoint": "tcp://127.0.0.1:1", "timeout_ms": 5001}):
            self.assertEqual(self.api("/api/channel/open", body)[0], 400)
        self.assertEqual(self.api("/api/channel/recv", {"channel_id": "missing"})[0], 404)
        status, headers, raw = self.request("POST", "/api/demo", None,
            headers={"Content-Type": "application/json", "Content-Length": str(MAX_BODY + 1)})
        self.assertEqual(status, 413)
        self.assertIn("application/json", headers["Content-Type"])
        self.assertIn("error", json.loads(raw))
        self.assertEqual(self.request("GET", "/../cli.py")[0], 404)
        self.assertEqual(self.request("OPTIONS", "/api/status")[0], 405)
        with self.assertRaises(ValueError):
            create_server(host="0.0.0.0", port=0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
