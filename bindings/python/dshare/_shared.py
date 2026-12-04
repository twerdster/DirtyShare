# SPDX-License-Identifier: MIT
"""Named, offset-addressed shared bytes for cooperating macOS/Linux processes.

This is shared state, not a message queue or zero-copy API. Each read/write is
protected by a process-shared file lock; a process dying during a write can
still leave partial contents. Lock timeouts do not bound allocation/copying.
"""

from contextlib import contextmanager
import ctypes
import ctypes.util
import errno
import mmap
import os
import re
import stat
import struct
import sys
import threading
import time

from ._native import (Error, _timeout, _load_library, DS_TIMEOUT, DS_CLOSED,
                      DS_INVALID, DS_IO, DS_UNSUPPORTED, DS_PROTOCOL, DS_NOMEM)

try:
    import fcntl
except ImportError:  # Keep ordinary TCP imports usable on other platforms.
    fcntl = None

_HEADER_SIZE = 128
_MAGIC = b'DSHARE01'
_U64_MAX = (1 << 64) - 1
_MAX_SIZE = min(sys.maxsize, ctypes.c_size_t(-1).value, (1 << 63) - 1) - _HEADER_SIZE
_os_library = None


class SharedBufferError(Error):
    """Shared-buffer failure, retaining DirtyShare's machine-readable status."""
    def __init__(self, status, detail=None):
        super().__init__(status)
        descriptions = {
            DS_TIMEOUT: 'shared-buffer lock timeout',
            DS_CLOSED: 'shared buffer is closed',
            DS_INVALID: 'invalid shared-buffer argument',
            DS_IO: 'shared-memory I/O failure',
            DS_UNSUPPORTED: 'shared buffers require macOS or Linux',
            DS_PROTOCOL: 'invalid or incompatible shared-buffer metadata',
            DS_NOMEM: 'shared-buffer allocation failure',
        }
        self.detail = detail
        message = descriptions.get(status, 'shared-buffer error (%s)' % status)
        self.args = (message + (': ' + detail if detail else ''),)


def _supported():
    if fcntl is None or not (sys.platform == 'darwin' or sys.platform.startswith('linux')):
        raise SharedBufferError(DS_UNSUPPORTED)


def _name(name):
    if not isinstance(name, str) or re.fullmatch(r'[A-Za-z0-9_-]{1,63}', name) is None:
        raise ValueError('name must be 1–63 ASCII letters, digits, underscores or hyphens')
    return name


def _number(value, label):
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= _U64_MAX:
        raise ValueError('%s must be an unsigned 64-bit integer' % label)
    return value


def _capacity(size):
    size = _number(size, 'size')
    if not 1 <= size <= _MAX_SIZE:
        raise ValueError('size must be positive and at most %d' % _MAX_SIZE)
    return size


def _range(offset, size, capacity):
    offset = _number(offset, 'offset')
    size = _number(size, 'size')
    if offset > capacity or size > capacity - offset:
        raise ValueError('byte range exceeds shared-buffer capacity %d' % capacity)
    return offset, size


def _identifiers(name):
    value = 14695981039346656037
    for byte in name.encode('ascii'):
        value = ((value ^ byte) * 1099511628211) & _U64_MAX
    token = '%016x' % value
    return ('/ds_%d_%s' % (os.getuid(), token)).encode('ascii'), token


def _header(name, capacity):
    return _MAGIC + struct.pack('<Q', capacity) + name.encode('ascii').ljust(64, b'\0') + b'\0' * 48


def _storage_size(capacity):
    size = _HEADER_SIZE + capacity
    if sys.platform == 'darwin':
        page = os.sysconf('SC_PAGESIZE')
        size = ((size + page - 1) // page) * page
    return size


def _check_object(info):
    # Darwin POSIX shm descriptors expose page-rounded st_size and no file type.
    mode = stat.S_IMODE(info.st_mode)
    if info.st_uid != os.getuid() or mode != 0o600:
        raise SharedBufferError(DS_IO, 'shared-memory object has unexpected owner or permissions')
    if sys.platform.startswith('linux') and not stat.S_ISREG(info.st_mode):
        raise SharedBufferError(DS_IO, 'shared-memory object is not a regular file')


def _os_functions():
    global _os_library
    if _os_library is None:
        _supported()
        library = ctypes.CDLL(None, use_errno=True)
        if not hasattr(library, 'shm_open'):
            library = ctypes.CDLL(ctypes.util.find_library('rt') or ctypes.util.find_library('c'), use_errno=True)
        # shm_open is variadic on Darwin. Apple ARM64 passes varargs
        # differently, so describe only the fixed parameters.
        library.shm_open.argtypes = [ctypes.c_char_p, ctypes.c_int]
        library.shm_open.restype = ctypes.c_int
        library.shm_unlink.argtypes = [ctypes.c_char_p]
        library.shm_unlink.restype = ctypes.c_int
        _os_library = library
    return _os_library


def _shm_open(identifier, flags):
    descriptor = _os_functions().shm_open(identifier, flags, ctypes.c_uint(0o600))
    if descriptor < 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), identifier.decode('ascii'))
    try:
        os.set_inheritable(descriptor, False)
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _shm_unlink(identifier):
    if _os_functions().shm_unlink(identifier) != 0:
        code = ctypes.get_errno()
        if code != errno.ENOENT:
            raise OSError(code, os.strerror(code), identifier.decode('ascii'))


def _open_lock(token):
    directory = '/tmp/dirtyshare-%d' % os.getuid()
    try:
        os.mkdir(directory, 0o700)
    except FileExistsError:
        pass
    info = os.lstat(directory)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise SharedBufferError(DS_IO, 'lock directory must be a private directory owned by this user')
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(directory_fd)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise SharedBufferError(DS_IO, 'lock directory changed while opening it')
        descriptor = os.open(token + '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC,
                             0o600, dir_fd=directory_fd)
        try:
            info = os.fstat(descriptor)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise SharedBufferError(DS_IO, 'lock file has unexpected type, owner, permissions or links')
        except BaseException:
            os.close(descriptor)
            raise
        return descriptor
    finally:
        os.close(directory_fd)


@contextmanager
def _locked(descriptor, exclusive, timeout_ms):
    operation = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
    expires = None if timeout_ms < 0 else time.monotonic() + timeout_ms / 1000
    attempted = False
    while True:
        if attempted and expires is not None and time.monotonic() >= expires:
            raise SharedBufferError(DS_TIMEOUT)
        attempted = True
        try:
            fcntl.flock(descriptor, operation | fcntl.LOCK_NB)
            break
        except OSError as error:
            if error.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
                raise
            remaining = None if expires is None else expires - time.monotonic()
            if remaining is not None and remaining <= 0:
                raise SharedBufferError(DS_TIMEOUT) from None
            if error.errno != errno.EINTR:
                time.sleep(.001 if remaining is None else min(.001, remaining))
    try:
        yield
    finally:
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
                break
            except OSError as error:
                if error.errno != errno.EINTR:
                    raise


def _failure(error):
    if isinstance(error, MemoryError):
        return SharedBufferError(DS_NOMEM)
    return SharedBufferError(DS_IO, str(error))


def unlink_shared(name, timeout_ms=5000):
    """Remove a name after peers finish; existing mappings stay valid.

    Missing names succeed. The stable empty lock sidecar is deliberately kept.
    """
    _supported()
    name = _name(name)
    timeout_ms = _timeout(timeout_ms)
    identifier, token = _identifiers(name)
    lock_fd = descriptor = -1
    try:
        lock_fd = _open_lock(token)
        with _locked(lock_fd, True, timeout_ms):
            try:
                descriptor = _shm_open(identifier, os.O_RDWR)
            except FileNotFoundError:
                return
            info = os.fstat(descriptor)
            _check_object(info)
            if info.st_size >= _HEADER_SIZE:
                with mmap.mmap(descriptor, _HEADER_SIZE, access=mmap.ACCESS_READ) as mapping:
                    header = mapping[:_HEADER_SIZE]
                if header[:8] == _MAGIC and header[16:80] != name.encode('ascii').ljust(64, b'\0'):
                    raise SharedBufferError(DS_PROTOCOL, 'logical name does not match; object was not removed')
            _shm_unlink(identifier)
    except (OSError, MemoryError) as error:
        raise _failure(error) from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        if lock_fd >= 0:
            os.close(lock_fd)


class _BufferMethods:
    @classmethod
    def create(cls, name, size=1048576, timeout_ms=5000):
        return cls(name, create=True, size=size, timeout_ms=timeout_ms)

    @classmethod
    def open(cls, name, timeout_ms=5000):
        return cls(name, create=False, timeout_ms=timeout_ms)

    @property
    def size(self):
        return self._size

    @property
    def name(self):
        return self._name

    def _check_pid(self):
        if self._pid != os.getpid():
            raise SharedBufferError(DS_INVALID, 'open a fresh handle after fork')

    @contextmanager
    def _operation(self):
        self._check_pid()  # Do this before touching a possibly inherited lock.
        with self._mutex:
            if self._closed:
                raise SharedBufferError(DS_CLOSED)
            yield

    def write(self, data, offset=0, timeout_ms=5000):
        """Copy bytes into a range. A successful call is not a notification."""
        timeout_ms = _timeout(timeout_ms)
        source = memoryview(data)
        view = None
        try:
            with self._operation():
                offset, size = _range(offset, source.nbytes, self._size)
                view = source.cast('B') if source.c_contiguous else memoryview(source.tobytes())
                self._write_locked(view, offset, timeout_ms, data)
        except (OSError, MemoryError) as error:
            raise _failure(error) from error
        finally:
            if view is not None:
                view.release()
            source.release()

    def read(self, size=None, offset=0, timeout_ms=5000):
        """Copy a range to bytes; omitted size reads through the buffer end."""
        timeout_ms = _timeout(timeout_ms)
        try:
            with self._operation():
                offset = _number(offset, 'offset')
                if offset > self._size:
                    raise ValueError('offset exceeds shared-buffer capacity')
                offset, size = _range(offset, self._size - offset if size is None else size, self._size)
                return self._read_locked(size, offset, timeout_ms)
        except (OSError, MemoryError) as error:
            raise _failure(error) from error

    def read_into(self, buffer, offset=0, timeout_ms=5000):
        """Copy a range into an existing writable contiguous buffer."""
        timeout_ms = _timeout(timeout_ms)
        destination = memoryview(buffer)
        view = None
        try:
            if destination.readonly or not destination.c_contiguous:
                raise TypeError('buffer must be writable and C-contiguous')
            view = destination.cast('B')
            with self._operation():
                offset, size = _range(offset, view.nbytes, self._size)
                self._read_into_locked(view, offset, timeout_ms)
            return size
        except (OSError, MemoryError) as error:
            raise _failure(error) from error
        finally:
            if view is not None:
                view.release()
            destination.release()

    def close(self):
        """Detach this handle, without unlinking the name. Idempotent."""
        if getattr(self, '_closed', True):
            return
        # Child cleanup must not wait on a thread lock inherited from a parent.
        if self._pid != os.getpid():
            self._detach()
            self._closed = True
            return
        with self._mutex:
            if not self._closed:
                self._detach()
                self._closed = True

    def __enter__(self):
        with self._operation():
            return self

    def __exit__(self, *_):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


class SharedBuffer(_BufferMethods):
    """Persistent named shared bytes using OS facilities, without libdshare.

    Open a separate handle in each process. Cooperating callers get coherent
    individual reads/writes; several calls do not form a transaction. Explicitly
    unlink after peers finish. No queue, notification or buffer-view API exists.
    """
    def __init__(self, name, *, create=False, size=1048576, timeout_ms=5000):
        self._closed = True
        self._mapping = None
        self._fd = self._lock_fd = -1
        _supported()
        self._name = _name(name)
        if not isinstance(create, bool):
            raise ValueError('create must be a bool')
        capacity = _capacity(size) if create else 0
        timeout_ms = _timeout(timeout_ms)
        self._pid = os.getpid()
        self._mutex = threading.Lock()
        self._size = 0
        identifier, token = _identifiers(self._name)
        created = False
        try:
            self._lock_fd = _open_lock(token)
            with _locked(self._lock_fd, True, timeout_ms):
                try:
                    self._fd = _shm_open(identifier, os.O_RDWR | (os.O_CREAT | os.O_EXCL if create else 0))
                    created = create
                    if create:
                        os.ftruncate(self._fd, _HEADER_SIZE + capacity)
                    info = os.fstat(self._fd)
                    _check_object(info)
                    if info.st_size < _HEADER_SIZE:
                        raise SharedBufferError(DS_PROTOCOL, 'object is shorter than its header')
                    if create:
                        if info.st_size != _storage_size(capacity):
                            raise SharedBufferError(DS_PROTOCOL, 'unexpected shared-memory size')
                        self._mapping = mmap.mmap(self._fd, _HEADER_SIZE + capacity, access=mmap.ACCESS_WRITE)
                        self._mapping[:_HEADER_SIZE] = _header(self._name, capacity)
                    else:
                        with mmap.mmap(self._fd, _HEADER_SIZE, access=mmap.ACCESS_READ) as mapping:
                            header = mapping[:_HEADER_SIZE]
                        capacity = struct.unpack_from('<Q', header, 8)[0]
                        if (header[:8] != _MAGIC or not 1 <= capacity <= _MAX_SIZE
                                or header[16:80] != self._name.encode('ascii').ljust(64, b'\0')
                                or header[80:] != b'\0' * 48
                                or info.st_size != _storage_size(capacity)):
                            raise SharedBufferError(DS_PROTOCOL)
                        self._mapping = mmap.mmap(self._fd, _HEADER_SIZE + capacity, access=mmap.ACCESS_WRITE)
                    self._size = capacity
                except BaseException:
                    if created:
                        try:
                            _shm_unlink(identifier)
                        except OSError:
                            pass
                    raise
            self._closed = False
        except BaseException as error:
            self._detach()
            if isinstance(error, (OSError, MemoryError)):
                raise _failure(error) from error
            raise

    def _write_locked(self, view, offset, timeout_ms, source):
        with _locked(self._lock_fd, True, timeout_ms):
            self._mapping[_HEADER_SIZE + offset:_HEADER_SIZE + offset + view.nbytes] = view

    def _read_locked(self, size, offset, timeout_ms):
        with _locked(self._lock_fd, False, timeout_ms):
            return self._mapping[_HEADER_SIZE + offset:_HEADER_SIZE + offset + size]

    def _read_into_locked(self, view, offset, timeout_ms):
        with _locked(self._lock_fd, False, timeout_ms):
            source = memoryview(self._mapping)[_HEADER_SIZE + offset:_HEADER_SIZE + offset + view.nbytes]
            try:
                view[:] = source
            finally:
                source.release()

    def _detach(self):
        if self._mapping is not None:
            self._mapping.close()
            self._mapping = None
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1
        if self._lock_fd >= 0:
            os.close(self._lock_fd)
            self._lock_fd = -1

    def unlink(self, timeout_ms=5000):
        self._check_pid()
        with self._mutex:
            unlink_shared(self._name, timeout_ms)


def _native_library():
    library = _load_library()
    try:
        library.ds_shared_open.argtypes = [ctypes.c_char_p, ctypes.c_uint64, ctypes.c_uint32,
                                          ctypes.c_int32, ctypes.POINTER(ctypes.c_void_p)]
        library.ds_shared_open.restype = ctypes.c_int32
        library.ds_shared_size.argtypes = [ctypes.c_void_p]
        library.ds_shared_size.restype = ctypes.c_uint64
        for name in ('ds_shared_read', 'ds_shared_write'):
            function = getattr(library, name)
            function.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p,
                                 ctypes.c_uint64, ctypes.c_int32]
            function.restype = ctypes.c_int32
        library.ds_shared_close.argtypes = [ctypes.c_void_p]
        library.ds_shared_close.restype = None
        library.ds_shared_unlink.argtypes = [ctypes.c_char_p, ctypes.c_int32]
        library.ds_shared_unlink.restype = ctypes.c_int32
    except AttributeError as error:
        raise OSError('rebuild libdshare with shared-buffer support') from error
    return library


def _native_check(status):
    if status:
        raise SharedBufferError(status)


class NativeSharedBuffer(_BufferMethods):
    """The same shared-buffer API using the optional dshare C library."""
    def __init__(self, name, *, create=False, size=1048576, timeout_ms=5000):
        self._closed = True
        self._handle = ctypes.c_void_p()
        _supported()
        self._name = _name(name)
        if not isinstance(create, bool):
            raise ValueError('create must be a bool')
        capacity = _capacity(size) if create else 0
        timeout_ms = _timeout(timeout_ms)
        self._pid = os.getpid()
        self._mutex = threading.Lock()
        self._size = 0
        self._lib = _native_library()
        _native_check(self._lib.ds_shared_open(self._name.encode('ascii'), capacity, int(create),
                                              timeout_ms, ctypes.byref(self._handle)))
        self._size = self._lib.ds_shared_size(self._handle)
        if not 1 <= self._size <= _MAX_SIZE:
            self._detach()
            raise SharedBufferError(DS_PROTOCOL)
        self._closed = False

    def _write_locked(self, view, offset, timeout_ms, source):
        if not view.nbytes:
            raw = None
        elif isinstance(source, bytes):
            raw = ctypes.c_char_p(source)
        elif not view.readonly:
            raw = (ctypes.c_ubyte * view.nbytes).from_buffer(view)
        else:
            # Readonly slices have no writable ctypes address. Keep this one
            # conversion alive for the duration of the GIL-releasing C call.
            payload = view.tobytes()
            raw = ctypes.c_char_p(payload)
        _native_check(self._lib.ds_shared_write(self._handle, offset, raw, view.nbytes, timeout_ms))

    def _read_locked(self, size, offset, timeout_ms):
        buffer = bytearray(size)
        view = memoryview(buffer)
        try:
            self._read_into_locked(view, offset, timeout_ms)
        finally:
            view.release()
        return bytes(buffer)

    def _read_into_locked(self, view, offset, timeout_ms):
        raw = (ctypes.c_ubyte * view.nbytes).from_buffer(view) if view.nbytes else None
        _native_check(self._lib.ds_shared_read(self._handle, offset, raw, view.nbytes, timeout_ms))

    def _detach(self):
        if self._handle.value:
            self._lib.ds_shared_close(self._handle)
            self._handle = ctypes.c_void_p()

    def unlink(self, timeout_ms=5000):
        self._check_pid()
        with self._mutex:
            _native_check(self._lib.ds_shared_unlink(self._name.encode('ascii'), _timeout(timeout_ms)))
