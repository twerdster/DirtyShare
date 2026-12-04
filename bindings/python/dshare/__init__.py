# SPDX-License-Identifier: MIT
"""Framed TCP messages using Python's standard library by default.

NativeChannel/native_connect/native_listen optionally use the separately built C
library. Both backends share errors, statuses and wire format. Channel operations
serialize; I/O timeouts begin after acquiring the handle lock. close waits for an
active operation; use finite timeouts when cancellation matters.
"""
from ._native import (
    __version__, Error, BufferTooSmall,
    DS_CONNECT, DS_LISTEN, DS_OK, DS_TIMEOUT, DS_BUFFER_SMALL, DS_TOO_LARGE,
    DS_CLOSED, DS_INVALID, DS_IO, DS_UNSUPPORTED, DS_PROTOCOL, DS_NOMEM,
    Channel as NativeChannel, connect as native_connect, listen as native_listen,
)
from ._socket import Channel, connect, listen

__all__ = [
    'Channel', 'connect', 'listen', 'NativeChannel', 'native_connect',
    'native_listen', 'Error', 'BufferTooSmall', 'DS_CONNECT', 'DS_LISTEN',
    'DS_OK', 'DS_TIMEOUT', 'DS_BUFFER_SMALL', 'DS_TOO_LARGE', 'DS_CLOSED',
    'DS_INVALID', 'DS_IO', 'DS_UNSUPPORTED', 'DS_PROTOCOL', 'DS_NOMEM',
]
