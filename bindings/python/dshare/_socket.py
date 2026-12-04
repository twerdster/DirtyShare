# SPDX-License-Identifier: MIT
"""Standard-library DS01 framing over numeric IPv4 TCP.

I/O deadlines exclude handle-lock waiting and initial argument validation. They
span all header/payload socket operations, without resetting on each fragment.
Return-value allocation is not an I/O deadline guarantee.
"""
import errno
import ipaddress
import select
import socket
import struct
import threading
import time

from ._native import (
    Error, BufferTooSmall, DS_TIMEOUT, DS_BUFFER_SMALL, DS_TOO_LARGE, DS_CLOSED,
    DS_INVALID, DS_IO, DS_UNSUPPORTED, DS_PROTOCOL, _U32_MAX, _u32, _timeout,
)

_MAGIC = b'DS01'
_CONNECTING = {errno.EINPROGRESS, errno.EALREADY, errno.EWOULDBLOCK, errno.EINTR,
               getattr(errno, 'WSAEWOULDBLOCK', errno.EWOULDBLOCK),
               getattr(errno, 'WSAEINPROGRESS', errno.EINPROGRESS)}


class _Deadline:
    def __init__(self, timeout_ms):
        self.poll = timeout_ms == 0
        self.expires = None if timeout_ms < 0 else time.monotonic() + timeout_ms / 1000

    def remaining(self):
        if self.expires is None:
            return None
        return max(0.0, self.expires - time.monotonic())

    def expired(self):
        # Poll permits immediately available I/O, including a whole queued frame.
        return not self.poll and self.expires is not None and time.monotonic() >= self.expires


def _endpoint(endpoint):
    if not isinstance(endpoint, str) or '\x00' in endpoint:
        raise ValueError('endpoint must be a string without NUL characters')
    if not endpoint.startswith('tcp://'):
        raise Error(DS_UNSUPPORTED)
    address = endpoint[6:]
    if address.count(':') != 1:
        raise Error(DS_INVALID)
    host, port = address.split(':')
    try:
        host = str(ipaddress.IPv4Address(host))
    except ipaddress.AddressValueError:
        raise Error(DS_UNSUPPORTED) from None
    if not port or not port.isascii() or not port.isdecimal():
        raise Error(DS_INVALID)
    port = port.lstrip('0') or '0'
    if len(port) > 5 or not 1 <= int(port) <= 65535:
        raise Error(DS_INVALID)
    return host, int(port)


def _wait(sock, writing, deadline):
    while True:
        try:
            readable, writable, _ = select.select(
                [] if writing else [sock], [sock] if writing else [], [], deadline.remaining())
            if readable or writable:
                return
            raise Error(DS_TIMEOUT)
        except InterruptedError:
            if deadline.expired():
                raise Error(DS_TIMEOUT) from None
        except (OSError, ValueError) as exc:
            raise Error(DS_IO) from exc


def _prepare(sock):
    sock.setblocking(False)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


class Channel:
    """One TCP peer; serialize operations and never reconnect automatically.

    Idle timeouts preserve the channel. Timeout after any frame bytes have been
    consumed/sent closes it, including a header retained by BufferTooSmall.
    """
    def __init__(self, endpoint, *, listen=False, max_message_bytes=1024 * 1024,
                 timeout_ms=5000):
        self._socket = None
        self._pending = None
        self._lock = threading.Lock()
        self.max_message_bytes = _u32(max_message_bytes, 'max_message_bytes', positive=True)
        address = _endpoint(endpoint)
        deadline = _Deadline(_timeout(timeout_ms))
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        except OSError as exc:
            raise Error(DS_IO) from exc
        try:
            _prepare(sock)
            if listen:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(address)
                sock.listen(1)
                while True:
                    if deadline.expired():
                        raise Error(DS_TIMEOUT)
                    try:
                        accepted, _ = sock.accept()
                        break
                    except BlockingIOError:
                        _wait(sock, False, deadline)
                    except InterruptedError:
                        continue
                sock.close()
                sock = accepted
                _prepare(sock)
            else:
                status = sock.connect_ex(address)
                if status != 0:
                    if status not in _CONNECTING:
                        raise Error(DS_IO)
                    _wait(sock, True, deadline)
                    if sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) != 0:
                        raise Error(DS_IO)
            self._socket = sock
        except Error:
            sock.close()
            raise
        except OSError as exc:
            sock.close()
            raise Error(DS_IO) from exc

    @classmethod
    def _from_socket(cls, sock, *, max_message_bytes=1024 * 1024):
        """Internal: own a connected IPv4 TCP socket after successful return.

        This local-demo hook is not a public stability promise. The supplied
        socket becomes nonblocking; ownership transfers only on success.
        """
        maximum = _u32(max_message_bytes, 'max_message_bytes', positive=True)
        if not isinstance(sock, socket.socket) or sock.family != socket.AF_INET:
            raise Error(DS_UNSUPPORTED)
        try:
            if sock.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_STREAM:
                raise Error(DS_UNSUPPORTED)
            sock.getpeername()
            _prepare(sock)
        except OSError as exc:
            raise Error(DS_IO) from exc
        channel = cls.__new__(cls)
        channel._socket = sock
        channel._pending = None
        channel._lock = threading.Lock()
        channel.max_message_bytes = maximum
        return channel

    @classmethod
    def connect(cls, endpoint, **options):
        return cls(endpoint, listen=False, **options)

    @classmethod
    def listen(cls, endpoint, **options):
        return cls(endpoint, listen=True, **options)

    def _check_open(self):
        if self._socket is None:
            raise Error(DS_CLOSED)

    def _invalidate(self):
        if self._socket is not None:
            self._socket.close()
            self._socket = None
        self._pending = None

    def _transfer(self, view, writing, deadline, progress):
        offset = 0
        while offset < len(view):
            if deadline.expired():
                if progress:
                    self._invalidate()
                    raise Error(DS_CLOSED)
                raise Error(DS_TIMEOUT)
            try:
                if writing:
                    count = self._socket.send(view[offset:])
                else:
                    count = self._socket.recv_into(view[offset:])
                if count == 0:
                    self._invalidate()
                    raise Error(DS_CLOSED)
                offset += count
                progress += count
            except InterruptedError:
                continue
            except BlockingIOError:
                try:
                    _wait(self._socket, writing, deadline)
                except Error as exc:
                    if exc.status == DS_TIMEOUT and not progress:
                        raise
                    self._invalidate()
                    raise Error(DS_CLOSED if exc.status == DS_TIMEOUT else DS_IO) from exc
            except OSError as exc:
                self._invalidate()
                raise Error(DS_IO) from exc
        return progress

    def send(self, data, timeout_ms=5000):
        """Send a bytes-like frame; success permits reuse without a peer ack."""
        timeout_ms = _timeout(timeout_ms)
        try:
            view = memoryview(data)
        except TypeError as exc:
            raise TypeError('data must support the buffer protocol') from exc
        if view.nbytes > min(_U32_MAX, self.max_message_bytes):
            raise Error(DS_TOO_LARGE)
        # Validate size before any copy. Contiguous buffers need no copy.
        view = view.cast('B') if view.c_contiguous else memoryview(view.tobytes())
        with self._lock:
            self._check_open()
            deadline = _Deadline(timeout_ms)
            header = memoryview(_MAGIC + struct.pack('<I', view.nbytes))
            progress = self._transfer(header, True, deadline, 0)
            self._transfer(view, True, deadline, progress)

    def _read_header(self, deadline):
        if self._pending is None:
            header = bytearray(8)
            self._transfer(memoryview(header), False, deadline, 0)
            if header[:4] != _MAGIC:
                self._invalidate()
                raise Error(DS_PROTOCOL)
            size = struct.unpack_from('<I', header, 4)[0]
            if size > self.max_message_bytes:
                self._invalidate()
                raise Error(DS_TOO_LARGE)
            self._pending = size
        return self._pending

    def recv_into(self, buffer, timeout_ms=5000):
        """Fill a writable contiguous buffer; retain a frame when too small."""
        timeout_ms = _timeout(timeout_ms)
        view = memoryview(buffer)
        if view.readonly or not view.c_contiguous:
            raise TypeError('buffer must be writable and C-contiguous')
        view = view.cast('B')
        _u32(view.nbytes, 'capacity')
        with self._lock:
            self._check_open()
            deadline = _Deadline(timeout_ms)
            size = self._read_header(deadline)
            if view.nbytes < size:
                raise BufferTooSmall(DS_BUFFER_SMALL, size)
            self._transfer(view[:size], False, deadline, 8)
            self._pending = None
            return size

    def recv(self, timeout_ms=5000):
        """Return a frame, allocating only its validated payload length."""
        timeout_ms = _timeout(timeout_ms)
        with self._lock:
            self._check_open()
            deadline = _Deadline(timeout_ms)
            size = self._read_header(deadline)
            payload = bytearray(size)
            self._transfer(memoryview(payload), False, deadline, 8)
            self._pending = None
            return bytes(payload)

    def _finish_after_send(self, timeout_ms):
        """Internal one-shot CLI teardown; close() is unchanged.

        Half-close, then discard inbound bytes until the peer closes or the
        bound expires (-1 waits forever). 0 does not wait: it makes at most one
        nonblocking read of up to 64 KiB, so more queued data can remain and a
        reset is still possible. Every read attempt, including one interrupted
        by a signal, is followed by the absolute expiry check, so repeated
        interruptions cannot extend a finite bound. Closing a TCP socket with
        unread inbound data can send a reset that discards data the peer has
        not read yet, including the message just sent. Returns (peer_closed,
        discarded_bytes) and always closes the channel. A peer reset raises Error(DS_IO) with the OS error as cause.
        Neither outcome proves that the peer application read or processed
        anything; only an application acknowledgement can.
        """
        timeout_ms = _timeout(timeout_ms)
        with self._lock:
            self._check_open()
            sock = self._socket
            expires = None if timeout_ms < 0 else time.monotonic() + timeout_ms / 1000
            scratch = bytearray(65536)
            discarded = 0
            try:
                sock.shutdown(socket.SHUT_WR)
                while True:
                    try:
                        count = sock.recv_into(scratch)
                    except (InterruptedError, BlockingIOError):
                        # Never retry without the expiry check below.
                        count = None
                    if count == 0:
                        return True, discarded
                    if count:
                        discarded += count
                    remaining = None if expires is None else expires - time.monotonic()
                    if remaining is not None and remaining <= 0:
                        # Also bounds a peer that sends continuously.
                        return False, discarded
                    if count is None:
                        try:
                            select.select([sock], [], [], remaining)
                        except InterruptedError:
                            pass
            except OSError as exc:
                raise Error(DS_IO) from exc
            finally:
                self._invalidate()

    def close(self):
        with self._lock:
            self._invalidate()

    def __enter__(self):
        self._check_open()
        return self

    def __exit__(self, *_):
        self.close()

    def __del__(self):
        # An in-flight method retains self; do not lock during finalization.
        sock = getattr(self, '_socket', None)
        if sock is not None:
            sock.close()


def connect(endpoint, **options):
    return Channel.connect(endpoint, **options)


def listen(endpoint, **options):
    return Channel.listen(endpoint, **options)
