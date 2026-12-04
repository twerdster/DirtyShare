# SPDX-License-Identifier: MIT
"""Loopback-only HTTP gateway. The browser talks HTTP; Python owns TCP peers."""
import base64
import binascii
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import secrets
import socket
from socketserver import TCPServer
import threading
import time
from urllib.parse import unquote, urlsplit
import webbrowser

from .. import Channel, Error, __version__

MAX_BODY = 2 * 1024 * 1024
MAX_MESSAGE = 1024 * 1024
MAX_TIMEOUT = 5000
MAX_CHANNELS = 16
TOKEN_PLACEHOLDER = "{{DIRTYSHARE_TOKEN}}"


class RequestError(Exception):
    def __init__(self, message, http_status=400):
        super().__init__(message)
        self.http_status = http_status


def _integer(value, name, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise RequestError("%s must be an integer from %d to %d" % (name, minimum, maximum))
    return value


def _timeout(body):
    return _integer(body.get("timeout_ms", MAX_TIMEOUT), "timeout_ms", 0, MAX_TIMEOUT)


def _decoded(body):
    data = body.get("data")
    if not isinstance(data, str):
        raise RequestError("data must be a string")
    encoding = body.get("encoding", "utf8")
    try:
        if encoding == "utf8":
            payload = data.encode("utf-8")
        elif encoding == "hex":
            payload = bytes.fromhex(data)
        elif encoding == "base64":
            payload = base64.b64decode(data, validate=True)
        else:
            raise RequestError("encoding must be utf8, hex, or base64")
    except (ValueError, UnicodeError, binascii.Error) as error:
        raise RequestError("invalid %s data" % encoding) from error
    if len(payload) > MAX_MESSAGE:
        raise RequestError("message exceeds the 1 MiB web limit", 413)
    return payload


def _received(payload):
    result = {"bytes": len(payload), "data_base64": base64.b64encode(payload).decode("ascii")}
    try:
        result["text"] = payload.decode("utf-8")
    except UnicodeDecodeError:
        pass
    return result


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.channels = {}
        self.closing = False

    def status(self):
        with self.lock:
            channels = [dict(item[1]) for item in self.channels.values()]
        return {"version": __version__, "backend": "python", "channels": channels,
                "limits": {"max_message_bytes": MAX_MESSAGE, "max_body_bytes": MAX_BODY,
                           "max_timeout_ms": MAX_TIMEOUT}}

    def channel(self, body):
        identifier = body.get("channel_id")
        if not isinstance(identifier, str):
            raise RequestError("channel_id must be a string")
        with self.lock:
            entry = self.channels.get(identifier)
        if entry is None:
            raise RequestError("unknown channel", 404)
        return entry

    def operation(self, body, callback):
        entry = self.channel(body)
        if not entry[2].acquire(blocking=False):
            raise RequestError("channel is busy; wait for its current operation", 409)
        try:
            return callback(entry[0])
        finally:
            entry[2].release()

    def open(self, body):
        endpoint = body.get("endpoint")
        role = body.get("role", "connect")
        if not isinstance(endpoint, str) or len(endpoint) > 128:
            raise RequestError("endpoint must be a numeric IPv4 TCP address")
        if role not in ("connect", "listen"):
            raise RequestError("role must be connect or listen")
        maximum = _integer(body.get("max_message_bytes", MAX_MESSAGE), "max_message_bytes", 1, MAX_MESSAGE)
        timeout = _timeout(body)
        with self.lock:
            if self.closing:
                raise RequestError("server is shutting down", 503)
            if len(self.channels) >= MAX_CHANNELS:
                raise RequestError("close an existing channel before opening another", 409)
        opener = Channel.connect if role == "connect" else Channel.listen
        channel = opener(endpoint, max_message_bytes=maximum, timeout_ms=timeout)
        identifier = secrets.token_urlsafe(12)
        metadata = {"id": identifier, "endpoint": endpoint, "role": role}
        with self.lock:
            if self.closing or len(self.channels) >= MAX_CHANNELS:
                channel.close()
                raise RequestError("channel limit reached or server shutting down", 503)
            self.channels[identifier] = (channel, metadata, threading.Lock())
        return {"channel": dict(metadata)}

    def close(self, body):
        identifier = body.get("channel_id")
        if not isinstance(identifier, str):
            raise RequestError("channel_id must be a string")
        with self.lock:
            entry = self.channels.get(identifier)
        if entry is None:
            raise RequestError("unknown channel", 404)
        if not entry[2].acquire(blocking=False):
            raise RequestError("channel is busy; wait for its current operation", 409)
        try:
            with self.lock:
                self.channels.pop(identifier, None)
            entry[0].close()
        finally:
            entry[2].release()
        return {"closed": True}

    def close_all(self):
        with self.lock:
            self.closing = True
            channels = list(self.channels.values())
            self.channels.clear()
        for entry in channels:
            entry[0].close()

    def demo(self, body):
        # Real IPv4 TCP sockets plus the same DS01 framing used by other peers.
        payload = _decoded({"data": body.get("data"), "encoding": "utf8"})
        start = time.monotonic()
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sender = receiver = None
        try:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            client = socket.create_connection(listener.getsockname(), timeout=5)
            try:
                accepted, _ = listener.accept()
            except BaseException:
                client.close()
                raise
            sender = Channel._from_socket(client, max_message_bytes=MAX_MESSAGE)
            receiver = Channel._from_socket(accepted, max_message_bytes=MAX_MESSAGE)
            # Concurrent receive prevents the full payload from blocking a send
            # when the local socket buffer is smaller than the message.
            result = []
            failure = []
            def receive():
                try:
                    incoming = receiver.recv(timeout_ms=MAX_TIMEOUT)
                    result.append(incoming)
                    receiver.send(incoming, timeout_ms=MAX_TIMEOUT)
                except BaseException as error:
                    failure.append(error)
            thread = threading.Thread(target=receive, daemon=True)
            thread.start()
            sender.send(payload, timeout_ms=MAX_TIMEOUT)
            echoed = sender.recv(timeout_ms=MAX_TIMEOUT)
            thread.join(6)
            if thread.is_alive():
                raise RequestError("demo receive did not finish", 504)
            if failure:
                raise failure[0]
            received = result[0]
            if received != payload or echoed != payload:
                raise RequestError("demo payload mismatch", 500)
            output = _received(echoed)
            output.update(sent=len(payload), received=len(received),
                          duration_ms=(time.monotonic() - start) * 1000)
            return output
        finally:
            listener.close()
            if sender is not None:
                sender.close()
            if receiver is not None:
                receiver.close()


class Gateway(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, host, port, static_dir=None):
        if host not in ("127.0.0.1", "localhost"):
            raise ValueError("the web gateway can bind only to 127.0.0.1 or localhost")
        if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
            raise ValueError("port must be between 0 and 65535")
        self.state = State()
        self.token = secrets.token_urlsafe(32)
        self.static_dir = Path(static_dir) if static_dir else Path(__file__).parent / "static"
        super().__init__((host, port), Handler)
        port = self.server_address[1]
        self.authorities = {"127.0.0.1:%d" % port, "localhost:%d" % port}
        self.origins = {"http://" + authority for authority in self.authorities}
        self.url = "http://127.0.0.1:%d/" % port

    def server_bind(self):
        # HTTPServer resolves a display name with getfqdn(), which can block on
        # system DNS even for loopback. This local gateway needs only its address.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def server_close(self):
        self.state.close_all()
        super().server_close()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address


class Handler(BaseHTTPRequestHandler):
    server_version = "DirtyShare"
    sys_version = ""

    def log_message(self, *_):
        # Keep payloads, tokens, and peer endpoints out of access logs.
        pass

    def _check_origin(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0].lower() not in self.server.authorities:
            raise RequestError("unrecognized Host", 403)
        origins = self.headers.get_all("Origin", [])
        if len(origins) > 1 or (origins and origins[0] not in self.server.origins):
            raise RequestError("cross-origin request rejected", 403)

    def _headers(self, status, content_type, length):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()

    def _json(self, status, body):
        data = json.dumps(body, ensure_ascii=True).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(data))
        self.wfile.write(data)

    def _error(self, error):
        if isinstance(error, RequestError):
            status, body = error.http_status, {"message": str(error)}
        elif isinstance(error, Error):
            status, body = 409, {"message": str(error), "status": error.status}
        elif isinstance(error, (ValueError, UnicodeError)):
            status, body = 400, {"message": "invalid request data"}
        else:
            status, body = 500, {"message": "local gateway operation failed"}
        self._json(status, {"error": body})

    def do_GET(self):
        try:
            self._check_origin()
            path = urlsplit(self.path).path
            if path == "/api/status":
                self._json(200, self.server.state.status())
                return
            if path.startswith("/api/"):
                raise RequestError("unknown API route", 404)
            name = unquote(path).lstrip("/") or "index.html"
            if name.startswith("static/"):
                name = name[7:]
            root = self.server.static_dir.resolve()
            resource = (root / name).resolve()
            if root not in resource.parents or not resource.is_file() or any(part.startswith(".") for part in Path(name).parts):
                raise RequestError("asset not found", 404)
            data = resource.read_bytes()
            content_type = mimetypes.guess_type(str(resource))[0] or "application/octet-stream"
            if content_type == "text/html":
                data = data.decode("utf-8").replace(TOKEN_PLACEHOLDER, self.server.token).encode("utf-8")
            self._headers(200, content_type, len(data))
            self.wfile.write(data)
        except Exception as error:
            self._error(error)

    def _body(self):
        if self.headers.get("Transfer-Encoding"):
            raise RequestError("chunked request bodies are not accepted")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1:
            raise RequestError("Content-Length is required")
        try:
            size = int(lengths[0])
        except ValueError as error:
            raise RequestError("invalid Content-Length") from error
        if size < 0:
            raise RequestError("invalid Content-Length")
        if size > MAX_BODY:
            raise RequestError("request body exceeds 2 MiB", 413)
        if self.headers.get_content_type() != "application/json":
            raise RequestError("Content-Type must be application/json", 415)
        self.connection.settimeout(5)
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise RequestError("incomplete request body")
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError) as error:
            raise RequestError("body must be valid JSON") from error
        if not isinstance(body, dict):
            raise RequestError("body must be a JSON object")
        return body

    def do_POST(self):
        try:
            self._check_origin()
            tokens = self.headers.get_all("X-DirtyShare-Token", [])
            if len(tokens) != 1 or not tokens[0].isascii() or not hmac.compare_digest(tokens[0], self.server.token):
                raise RequestError("missing or invalid session token", 403)
            body = self._body()
            path = urlsplit(self.path).path
            state = self.server.state
            if path == "/api/channel/open":
                result = state.open(body)
            elif path == "/api/channel/close":
                result = state.close(body)
            elif path == "/api/channel/send":
                payload, timeout = _decoded(body), _timeout(body)
                start = time.monotonic()
                state.operation(body, lambda channel: channel.send(payload, timeout_ms=timeout))
                result = {"bytes": len(payload), "duration_ms": (time.monotonic() - start) * 1000}
            elif path == "/api/channel/recv":
                timeout = _timeout(body)
                start = time.monotonic()
                payload = state.operation(body, lambda channel: channel.recv(timeout_ms=timeout))
                result = _received(payload)
                result["duration_ms"] = (time.monotonic() - start) * 1000
            elif path == "/api/demo":
                result = state.demo(body)
            else:
                raise RequestError("unknown API route", 404)
            self._json(200, result)
        except Exception as error:
            self._error(error)

    def _unsupported(self):
        self._error(RequestError("method is not supported", 405))

    do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = _unsupported


def create_server(host="127.0.0.1", port=8765, static_dir=None):
    return Gateway(host, port, static_dir=static_dir)


def run(host="127.0.0.1", port=8765, open_browser=True):
    server = create_server(host, port)
    print("DirtyShare web: " + server.url, flush=True)
    if open_browser:
        webbrowser.open(server.url, new=2)
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()
