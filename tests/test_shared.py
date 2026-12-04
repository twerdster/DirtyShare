#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Actual-process checks for the portable named shared-buffer contract."""
import argparse
import ctypes
import ctypes.util
import fcntl
import multiprocessing as mp
import mmap
import os
from pathlib import Path
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bindings/python'))
import dirtyshare as ds

OPTIONS = None
BACKENDS = None


def backend(name):
    return ds.NativeSharedBuffer if name == 'native' else ds.SharedBuffer


def names_for(name):
    value = 14695981039346656037
    for byte in name.encode('ascii'):
        value = ((value ^ byte) * 1099511628211) & ((1 << 64) - 1)
    digest = '%016x' % value
    return ('/ds_%d_%s' % (os.getuid(), digest)).encode(), Path('/tmp/dirtyshare-%d/%s.lock' % (os.getuid(), digest))


def library():
    lib = ctypes.CDLL(None, use_errno=True)
    if not hasattr(lib, 'shm_open'):
        lib = ctypes.CDLL(ctypes.util.find_library('rt'), use_errno=True)
    lib.shm_open.argtypes = [ctypes.c_char_p, ctypes.c_int]  # Darwin declares a variadic mode argument.
    lib.shm_open.restype = ctypes.c_int
    return lib


def raw_fd(name):
    fd = library().shm_open(names_for(name)[0], os.O_RDWR, 0)
    if fd < 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    return fd


def worker_exchange(connection, which, name):
    try:
        with backend(which).open(name) as buffer:
            original = buffer.read(size=16, offset=17)
            buffer.write(original[::-1], offset=65)
        connection.send(('ok', original))
    except BaseException as error:
        connection.send(('error', repr(error)))
    finally:
        connection.close()


def worker_pattern(connection, which, name):
    try:
        with backend(which).open(name) as buffer:
            patterns = (b'A' * buffer.size, b'B' * buffer.size)
            connection.send('ready')
            if connection.recv() != 'go':
                raise ValueError('missing start')
            index = 0
            deadline = time.monotonic() + 8
            while True:
                buffer.write(patterns[index % 2])
                index += 1
                if index == 1:
                    connection.send('writing')
                if connection.poll():
                    if connection.recv() != 'stop':
                        raise ValueError('missing stop')
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError('reader did not finish within8seconds')
        connection.send(('ok', index))
    except BaseException as error:
        connection.send(('error', repr(error)))
    finally:
        connection.close()


def worker_lock(connection, name):
    descriptor = None
    try:
        descriptor = os.open(names_for(name)[1], os.O_RDWR)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        connection.send('locked')
        connection.recv()
    finally:
        if descriptor is not None:
            os.close(descriptor)
        connection.close()


def worker_inherited(connection, buffer):
    try:
        buffer.read(1)
    except Exception as error:
        connection.send(('rejected', type(error).__name__))
    else:
        connection.send(('unexpected-success', None))
    finally:
        connection.close()


class SharedBufferTests(unittest.TestCase):
    def setUp(self):
        self.name = 'ds_test_' + uuid.uuid4().hex
        self.addCleanup(lambda: ds.unlink_shared(self.name))

    def pair_process(self, target, *args, context='spawn'):
        parent, child = mp.get_context(context).Pipe()
        process = mp.get_context(context).Process(target=target, args=(child,) + args)
        process.start()
        child.close()
        self.addCleanup(parent.close)
        def reap():
            if process.is_alive():
                process.terminate()
            process.join(3)
            if process.is_alive():
                process.kill(); process.join(3)
        self.addCleanup(reap)
        return parent, process

    def result(self, connection, timeout=5):
        self.assertTrue(connection.poll(timeout), 'child did not report within deadline')
        return connection.recv()

    def assert_range_error(self, operation):
        with self.assertRaises((ValueError, ds.Error)):
            operation()

    def test_alias_exports(self):
        import dshare
        self.assertIs(ds.SharedBuffer, dshare.SharedBuffer)
        self.assertIs(ds.NativeSharedBuffer, dshare.NativeSharedBuffer)
        self.assertTrue(issubclass(ds.SharedBufferError, ds.Error))

    def test_zero_initialization_and_reopen(self):
        for which in BACKENDS:
            with self.subTest(backend=which):
                ds.unlink_shared(self.name)
                with backend(which).create(self.name, size=257) as buffer:
                    self.assertEqual(buffer.size, 257)
                    self.assertEqual(buffer.read(), b'\0' * 257)
                    buffer.write(b'\x00\xffrange', offset=250)
                with backend(which).open(self.name) as reader:
                    self.assertEqual(reader.read(7, offset=250), b'\x00\xffrange')
                    reader.close(); reader.close()
                    with self.assertRaises(ds.Error): reader.read(1)

    def test_zero_length_last_byte_and_read_into(self):
        for which in BACKENDS:
            with self.subTest(backend=which):
                ds.unlink_shared(self.name)
                with backend(which).create(self.name, size=32) as buffer:
                    buffer.write(b'Z', offset=31)
                    buffer.write(b'', offset=32)
                    self.assertEqual(buffer.read(0, offset=32), b'')
                    empty = bytearray()
                    self.assertEqual(buffer.read_into(empty, offset=32), 0)
                    target = bytearray(3)
                    original_id = id(target)
                    self.assertEqual(buffer.read_into(target, offset=29), 3)
                    self.assertEqual(id(target), original_id)
                    self.assertEqual(target, b'\0\0Z')
                    buffer.write(memoryview(b'a0b0c')[::2], offset=4)
                    self.assertEqual(buffer.read(3, offset=4), b'abc')

    def test_range_validation_preserves_data(self):
        for which in BACKENDS:
            with self.subTest(backend=which):
                ds.unlink_shared(self.name)
                with backend(which).create(self.name, size=8) as buffer:
                    buffer.write(b'12345678')
                    for operation in (
                        lambda: buffer.write(b'x', offset=8),
                        lambda: buffer.write(b'x', offset=-1),
                        lambda: buffer.read(9),
                        lambda: buffer.read(1, offset=8),
                        lambda: buffer.read(0, offset=9),
                        lambda: buffer.read(-1),
                        lambda: buffer.read(1, offset=1 << 64),
                        lambda: buffer.read_into(bytearray(9)),
                    ):
                        self.assert_range_error(operation)
                    self.assertEqual(buffer.read(), b'12345678')
                    with self.assertRaises(TypeError): buffer.read_into(b'readonly')
                    with self.assertRaises(TypeError): buffer.read_into(memoryview(bytearray(6))[::2])
                    with self.assertRaises(TypeError): buffer.write('encode text first')

    def test_validation_names_sizes_and_timeouts(self):
        for which in BACKENDS:
            for name in ['', 'a/b', '../bad', 'a.b', 'a b', 'μ', 'x' * 64, 'a\x00b']:
                with self.subTest(backend=which, name=name), self.assertRaises((ValueError, ds.Error)):
                    backend(which).create(name, size=8)
            for size in [0, -1, True, 1 << 64]:
                with self.subTest(backend=which, size=size), self.assertRaises((ValueError, ds.Error)):
                    backend(which).create(self.name, size=size)
            for timeout in [-2, True, 1 << 31]:
                with self.subTest(backend=which, timeout=timeout), self.assertRaises((ValueError, ds.Error)):
                    backend(which).create(self.name, size=8, timeout_ms=timeout)

    def test_create_never_replaces_existing(self):
        with ds.SharedBuffer.create(self.name, size=16) as first:
            first.write(b'keep')
            for which in BACKENDS:
                with self.subTest(backend=which), self.assertRaises(ds.Error):
                    backend(which).create(self.name, size=64)
                self.assertEqual(first.read(4), b'keep')
                with backend(which).open(self.name) as reader:
                    self.assertEqual(reader.size, 16)

    def test_missing_open_and_idempotent_unlink(self):
        ds.unlink_shared(self.name)
        ds.unlink_shared(self.name)
        for which in BACKENDS:
            with self.subTest(backend=which), self.assertRaises(ds.Error):
                backend(which).open(self.name)

    def test_unlink_detaches_name_not_live_mapping(self):
        for which in BACKENDS:
            with self.subTest(backend=which):
                ds.unlink_shared(self.name)
                first = backend(which).create(self.name, size=8)
                self.addCleanup(first.close)
                first.write(b'old')
                first.unlink()
                with self.assertRaises(ds.Error): backend(which).open(self.name)
                with ds.SharedBuffer.create(self.name, size=8) as second:
                    second.write(b'new')
                    self.assertEqual(first.read(3), b'old')
                    self.assertEqual(second.read(3), b'new')
                first.close()
                first.unlink()

    def test_fresh_processes_cross_backend(self):
        for creator in BACKENDS:
            for consumer in BACKENDS:
                with self.subTest(creator=creator, consumer=consumer):
                    ds.unlink_shared(self.name)
                    with backend(creator).create(self.name, size=128) as buffer:
                        payload = b'\x00\xffcross-process!'
                        self.assertEqual(len(payload), 16)
                        buffer.write(payload, offset=17)
                        connection, process = self.pair_process(worker_exchange, consumer, self.name)
                        self.assertEqual(self.result(connection), ('ok', payload))
                        process.join(3)
                        self.assertEqual(process.exitcode, 0)
                        self.assertEqual(buffer.read(16, offset=65), payload[::-1])

    def test_reads_do_not_tear_under_a_live_writer(self):
        size = 131072
        for creator in BACKENDS:
            for writer in BACKENDS:
                with self.subTest(reader=creator, writer=writer):
                    ds.unlink_shared(self.name)
                    with backend(creator).create(self.name, size=size) as buffer:
                        buffer.write(b'A' * size)
                        connection, process = self.pair_process(worker_pattern, writer, self.name)
                        self.assertEqual(self.result(connection), 'ready')
                        connection.send('go')
                        self.assertEqual(self.result(connection), 'writing')
                        output = bytearray(size)
                        for _ in range(200):
                            buffer.read_into(output)
                            self.assertIn(output[0], (65, 66))
                            self.assertEqual(output.count(output[0]), size)
                        connection.send('stop')
                        result = self.result(connection)
                        self.assertEqual(result[0], 'ok', result)
                        self.assertGreater(result[1], 1)
                        process.join(3)
                        self.assertEqual(process.exitcode, 0)

    def test_lock_poll_deadline_and_killed_holder(self):
        for which in BACKENDS:
            with self.subTest(backend=which):
                ds.unlink_shared(self.name)
                with backend(which).create(self.name, size=16) as buffer:
                    connection, process = self.pair_process(worker_lock, self.name)
                    self.assertEqual(self.result(connection), 'locked')
                    for timeout in (0, 30):
                        started = time.monotonic()
                        with self.assertRaises(ds.Error) as caught:
                            buffer.read(1, timeout_ms=timeout)
                        elapsed = time.monotonic() - started
                        self.assertEqual(caught.exception.status, ds.DS_TIMEOUT)
                        self.assertLess(elapsed, 1)
                        if timeout:
                            self.assertGreaterEqual(elapsed, timeout / 1000 - .005)
                    process.terminate(); process.join(3)
                    self.assertFalse(process.is_alive())
                    buffer.write(b'ok', timeout_ms=1000)
                    self.assertEqual(buffer.read(2, timeout_ms=0), b'ok')

    def test_same_process_fresh_handles_synchronize(self):
        for which in BACKENDS:
            with self.subTest(backend=which):
                ds.unlink_shared(self.name)
                with ds.SharedBuffer.create(self.name, size=16) as first, backend(which).open(self.name) as second:
                    descriptor = os.open(names_for(self.name)[1], os.O_RDWR)
                    try:
                        fcntl.flock(descriptor, fcntl.LOCK_EX)
                        with self.assertRaises(ds.Error) as caught:
                            second.write(b'no', timeout_ms=0)
                        self.assertEqual(caught.exception.status, ds.DS_TIMEOUT)
                    finally:
                        os.close(descriptor)
                    second.write(b'yes', timeout_ms=0)
                    self.assertEqual(first.read(3), b'yes')

    def test_fork_inherited_handle_is_rejected(self):
        if 'fork' not in mp.get_all_start_methods(): self.skipTest('fork unavailable')
        for which in BACKENDS:
            with self.subTest(backend=which):
                ds.unlink_shared(self.name)
                with backend(which).create(self.name, size=8) as buffer:
                    connection, process = self.pair_process(worker_inherited, buffer, context='fork')
                    result = self.result(connection)
                    self.assertEqual(result[0], 'rejected', result)
                    process.join(3)
                    self.assertEqual(process.exitcode, 0)
                    buffer.write(b'parent')
                    self.assertEqual(buffer.read(6), b'parent')

    def test_corrupt_header_and_truncated_object_rejected(self):
        mutations = [(0, b'BADMAGIC'), (8, struct.pack('<Q', 1048576)), (16, b'other\0'), (80, b'x')]
        for offset, replacement in mutations:
            with self.subTest(offset=offset):
                ds.unlink_shared(self.name)
                with ds.SharedBuffer.create(self.name, size=16): pass
                descriptor = raw_fd(self.name)
                try:
                    with mmap.mmap(descriptor, 144) as mapped:
                        original = mapped[:128]
                        mapped[offset:offset + len(replacement)] = replacement
                        try:
                            for which in BACKENDS:
                                with self.assertRaises(ds.Error) as caught: backend(which).open(self.name)
                                self.assertEqual(caught.exception.status, ds.DS_PROTOCOL)
                        finally:
                            # Ordinary unlink deliberately refuses a logical-name
                            # mismatch. Restore only this test-owned header first.
                            mapped[:128] = original
                finally: os.close(descriptor)
        ds.unlink_shared(self.name)
        descriptor = library().shm_open(names_for(self.name)[0], os.O_CREAT | os.O_EXCL | os.O_RDWR, ctypes.c_uint(0o600))
        self.assertGreaterEqual(descriptor, 0)
        # A freshly-created zero-length object is a genuinely short header on
        # both Darwin (which rounds nonzero sizes to pages) and Linux.
        os.close(descriptor)
        for which in BACKENDS:
            with self.assertRaises(ds.Error) as caught: backend(which).open(self.name)
            self.assertEqual(caught.exception.status, ds.DS_PROTOCOL)

    def test_lock_file_permissions_and_symlink_rejected(self):
        with ds.SharedBuffer.create(self.name, size=8): pass
        path = names_for(self.name)[1]
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        saved = path.with_suffix('.saved')
        path.rename(saved)
        try:
            path.symlink_to(saved)
            for which in BACKENDS:
                with self.subTest(backend=which), self.assertRaises(ds.Error): backend(which).open(self.name)
        finally:
            path.unlink()
            saved.rename(path)
        for mode in (0o644, 0o4600):
            os.chmod(path, mode)
            try:
                for which in BACKENDS:
                    with self.subTest(mode=oct(mode), backend=which), self.assertRaises(ds.Error):
                        backend(which).open(self.name)
            finally:
                os.chmod(path, 0o600)

    def test_native_c_null_write_clears_range(self):
        if 'native' not in BACKENDS: self.skipTest('native library not requested')
        from dshare._native import _load_library
        lib = _load_library()
        lib.ds_shared_open.argtypes = [ctypes.c_char_p, ctypes.c_uint64, ctypes.c_uint32, ctypes.c_int32, ctypes.POINTER(ctypes.c_void_p)]
        lib.ds_shared_open.restype = ctypes.c_int32
        lib.ds_shared_write.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_uint64, ctypes.c_int32]
        lib.ds_shared_write.restype = ctypes.c_int32
        lib.ds_shared_close.argtypes = [ctypes.c_void_p]
        lib.ds_shared_close.restype = None
        handle = ctypes.c_void_p()
        self.assertEqual(lib.ds_shared_open(self.name.encode(), 16, 1, 5000, ctypes.byref(handle)), ds.DS_OK)
        try:
            with ds.SharedBuffer.open(self.name) as buffer:
                buffer.write(b'x' * 16)
                self.assertEqual(lib.ds_shared_write(handle, 4, None, 8, 5000), ds.DS_OK)
                self.assertEqual(buffer.read(), b'xxxx' + b'\0' * 8 + b'xxxx')
                self.assertEqual(lib.ds_shared_write(handle, 15, None, 2, 5000), ds.DS_INVALID)
        finally:
            lib.ds_shared_close(handle)

    def test_native_cpp_rust_helpers(self):
        helpers = [('C', OPTIONS.c), ('C++', OPTIONS.cpp), ('Rust', OPTIONS.rust)]
        exercised = 0
        for label, executable in helpers:
            if not executable: continue
            exercised += 1
            executable = str(Path(executable).absolute())
            self.assertTrue(Path(executable).is_file(), executable)
            def run(*arguments):
                result = subprocess.run([executable] + list(arguments), capture_output=True, text=True, timeout=6)
                self.assertEqual(result.returncode, 0, '%s: %s' % (label, result.stderr))
                return result.stdout.strip()
            with self.subTest(language=label):
                ds.unlink_shared(self.name)
                run('create', self.name, '128')
                run('write', self.name, 'hello', '9')
                with ds.SharedBuffer.open(self.name) as buffer:
                    self.assertEqual(buffer.read(5, offset=9), b'hello')
                    buffer.write(b'\0\xffbytes', offset=31)
                self.assertEqual(run('read', self.name, '7', '31').splitlines()[-1], '00ff6279746573')
                run('unlink', self.name)
        if not exercised: self.skipTest('native command-line helpers not requested')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true', help='require the native shared-buffer API')
    parser.add_argument('--c', type=Path, help='C helper (explicit paths must exist)')
    parser.add_argument('--cpp', type=Path, help='C++ helper')
    parser.add_argument('--rust', type=Path, help='Rust helper')
    OPTIONS, remaining = parser.parse_known_args()
    BACKENDS = ['python']
    if OPTIONS.native or os.environ.get('DSHARE_LIBRARY'):
        # Fail before unittest starts rather than hiding a stale/missing native artifact.
        temporary = 'ds_probe_' + uuid.uuid4().hex
        with ds.NativeSharedBuffer.create(temporary, size=8) as probe:
            probe.unlink()
        BACKENDS.append('native')
    unittest.main(argv=[sys.argv[0]] + remaining, verbosity=2)
