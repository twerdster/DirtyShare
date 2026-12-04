"""MIT-licensed ctypes bindings; load the separately built dshare C library.

Channel methods serialize access to their handle. A blocked operation must finish
before close can run; use finite operation timeouts when cancellation matters.
"""

import ctypes
import ctypes.util
import os
from pathlib import Path
import threading

__version__ = "0.1.0.dev0"
DS_CONNECT, DS_LISTEN = 0, 1
DS_OK = 0
DS_TIMEOUT, DS_BUFFER_SMALL, DS_TOO_LARGE, DS_CLOSED = -1, -2, -3, -4
DS_INVALID, DS_IO, DS_UNSUPPORTED, DS_PROTOCOL, DS_NOMEM = -5, -6, -7, -8, -9
_U32_MAX = (1 << 32) - 1
_STATUS = {
    DS_TIMEOUT: "idle timeout", DS_BUFFER_SMALL: "receive buffer too small",
    DS_TOO_LARGE: "message exceeds configured maximum", DS_CLOSED: "channel closed",
    DS_INVALID: "invalid argument", DS_IO: "socket I/O failure",
    DS_UNSUPPORTED: "unsupported endpoint or transport", DS_PROTOCOL: "invalid framing",
    DS_NOMEM: "allocation failure",
}
_library = None
_library_lock = threading.Lock()


class Error(RuntimeError):
    """A DirtyShare status. status is the stable machine-readable value.

    detail optionally explains this occurrence (endpoint form, sizes, OS
    error, framing bytes) and is appended to the message. It never contains
    message payload data. OS failures are also chained as __cause__.
    """
    def __init__(self, status, required=0, *, detail=None):
        self.status = status
        self.required = required
        self.detail = detail
        message = _STATUS.get(status, "unknown dshare error (%s)" % status)
        super().__init__("%s: %s" % (message, detail) if detail else message)


_ENDPOINT_FORM = "expected tcp://A.B.C.D:PORT with a numeric IPv4 address, e.g. tcp://127.0.0.1:7001"


def _endpoint_detail(endpoint, problem):
    shown = endpoint if len(endpoint) <= 80 else endpoint[:77] + "..."
    return "%s; %s; got %r" % (problem, _ENDPOINT_FORM, shown)


def _size_detail(size, maximum, incoming):
    if incoming:
        return ("incoming header declares %d bytes; this receiver's max_message_bytes is %d "
                "(both peers must allow the size)" % (size, maximum))
    return "message is %d bytes; max_message_bytes is %d" % (size, maximum)


class BufferTooSmall(Error):
    """The next message remains pending; required gives its byte length."""


def _check(status, required=0):
    if status != DS_OK:
        raise (BufferTooSmall if status == DS_BUFFER_SMALL else Error)(status, required)


def _u32(value, name, positive=False):
    if not isinstance(value, int) or isinstance(value, bool) or not (int(positive) <= value <= _U32_MAX):
        raise ValueError("%s must be %s unsigned 32-bit integer" % (name, "a positive" if positive else "an"))
    return value


def _timeout(value):
    if not isinstance(value, int) or isinstance(value, bool) or not (-1 <= value <= (1 << 31) - 1):
        raise ValueError("timeout_ms must be -1 or a nonnegative signed 32-bit integer")
    return value


def _load_library():
    global _library
    with _library_lock:
        if _library is not None:
            return _library
        explicit = os.environ.get("DSHARE_LIBRARY")
        if explicit:
            candidates = [explicit]
        else:
            project = Path(__file__).resolve().parents[3]
            candidates = [str(project / "build" / name) for name in
                          ("libdshare.dylib", "libdshare.so", "dshare.dll")]
            found = ctypes.util.find_library("dshare")
            if found:
                candidates.append(found)
        errors = []
        for candidate in candidates:
            try:
                library = ctypes.CDLL(candidate)  # Releases the GIL around C calls.
                library.ds_open.argtypes = [ctypes.c_char_p, ctypes.c_uint32,
                    ctypes.c_uint32, ctypes.c_int32, ctypes.POINTER(ctypes.c_void_p)]
                library.ds_open.restype = ctypes.c_int32
                library.ds_send.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                    ctypes.c_uint32, ctypes.c_int32]
                library.ds_send.restype = ctypes.c_int32
                library.ds_recv.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                    ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_int32]
                library.ds_recv.restype = ctypes.c_int32
                library.ds_close.argtypes = [ctypes.c_void_p]
                library.ds_close.restype = None
                _library = library
                return library
            except (OSError, AttributeError) as exc:
                errors.append("%s: %s" % (candidate, exc))
        raise OSError("Build libdshare and set DSHARE_LIBRARY to its path. " + "; ".join(errors))


class Channel:
    """One TCP peer. listen=True accepts one connection and then stops listening."""

    def __init__(self, endpoint, *, listen=False, max_message_bytes=1024 * 1024,
                 timeout_ms=5000):
        self._handle = ctypes.c_void_p()
        self._lock = threading.Lock()
        self._lib = _load_library()
        self.max_message_bytes = _u32(max_message_bytes, "max_message_bytes", positive=True)
        if not isinstance(endpoint, str) or "\x00" in endpoint:
            raise ValueError("endpoint must be a string without NUL characters")
        status = self._lib.ds_open(endpoint.encode("utf-8"), DS_LISTEN if listen else DS_CONNECT,
                                   self.max_message_bytes, _timeout(timeout_ms),
                                   ctypes.byref(self._handle))
        if status in (DS_UNSUPPORTED, DS_INVALID):
            # The C ABI reports only a status; arguments other than the
            # endpoint were validated above, so point at the endpoint form.
            raise Error(status, detail=_endpoint_detail(endpoint, "endpoint rejected"))
        _check(status)

    @classmethod
    def connect(cls, endpoint, **options):
        return cls(endpoint, listen=False, **options)

    @classmethod
    def listen(cls, endpoint, **options):
        return cls(endpoint, listen=True, **options)

    def _check_open(self):
        if not self._handle.value:
            raise Error(DS_CLOSED)

    def send(self, data, timeout_ms=5000):
        """Copy one bytes-like message; success is not a peer acknowledgement."""
        timeout_ms = _timeout(timeout_ms)
        try:
            view = memoryview(data)
        except TypeError as exc:
            raise TypeError("data must support the buffer protocol") from exc
        if view.nbytes > min(_U32_MAX, self.max_message_bytes):
            raise Error(DS_TOO_LARGE, detail=_size_detail(
                view.nbytes, min(_U32_MAX, self.max_message_bytes), False))
        payload = view.tobytes()
        with self._lock:
            self._check_open()
            _check(self._lib.ds_send(self._handle, ctypes.c_char_p(payload), len(payload), timeout_ms))

    def recv_into(self, buffer, timeout_ms=5000):
        """Receive into a writable contiguous buffer; return the message length."""
        timeout_ms = _timeout(timeout_ms)
        view = memoryview(buffer)
        if view.readonly or not view.c_contiguous:
            raise TypeError("buffer must be writable and C-contiguous")
        view = view.cast("B")
        capacity = _u32(view.nbytes, "capacity")
        raw = (ctypes.c_ubyte * capacity).from_buffer(view) if capacity else None
        received = ctypes.c_uint32()
        with self._lock:
            self._check_open()
            status = self._lib.ds_recv(self._handle, raw, capacity,
                                       ctypes.byref(received), timeout_ms)
            _check(status, received.value)
        return received.value

    def recv(self, timeout_ms=5000):
        """Return one message as bytes, allocating the configured maximum buffer."""
        buffer = bytearray(self.max_message_bytes)
        received = self.recv_into(buffer, timeout_ms)
        return bytes(memoryview(buffer)[:received])

    def close(self):
        with self._lock:
            if self._handle.value:
                self._lib.ds_close(self._handle)
                self._handle = ctypes.c_void_p()

    def __enter__(self):
        self._check_open()
        return self

    def __exit__(self, *_):
        self.close()

    def __del__(self):
        # Construction can fail before all attributes are initialized.
        if getattr(self, "_handle", None) and self._handle.value:
            self.close()


def connect(endpoint, **options):
    return Channel.connect(endpoint, **options)


def listen(endpoint, **options):
    return Channel.listen(endpoint, **options)


__all__ = ["Channel", "Error", "BufferTooSmall", "connect", "listen"]
