# SPDX-License-Identifier: MIT
"""TCP messages and named shared buffers using standard-library OS facilities.

NativeChannel/native_connect/native_listen and NativeSharedBuffer explicitly use
the separately built C library. TCP backends share DS01 framing; SharedBuffer
uses a distinct named-byte-array format. Channel operations serialize; I/O
timeouts begin after acquiring the handle lock. close waits for an active
operation; use finite timeouts when cancellation matters. Shared-buffer timeouts
bound file-lock contention, not allocation, copying or handle-lock waiting.
"""
from ._native import (
    __version__, Error, BufferTooSmall,
    DS_CONNECT, DS_LISTEN, DS_OK, DS_TIMEOUT, DS_BUFFER_SMALL, DS_TOO_LARGE,
    DS_CLOSED, DS_INVALID, DS_IO, DS_UNSUPPORTED, DS_PROTOCOL, DS_NOMEM,
    Channel as NativeChannel, connect as native_connect, listen as native_listen,
)
from ._socket import Channel, connect, listen
from ._shared import SharedBuffer, NativeSharedBuffer, SharedBufferError, unlink_shared

__all__ = [
    'SharedBuffer', 'NativeSharedBuffer', 'SharedBufferError', 'unlink_shared',
    'Channel', 'connect', 'listen', 'NativeChannel', 'native_connect',
    'native_listen', 'Error', 'BufferTooSmall', 'DS_CONNECT', 'DS_LISTEN',
    'DS_OK', 'DS_TIMEOUT', 'DS_BUFFER_SMALL', 'DS_TOO_LARGE', 'DS_CLOSED',
    'DS_INVALID', 'DS_IO', 'DS_UNSUPPORTED', 'DS_PROTOCOL', 'DS_NOMEM',
]
