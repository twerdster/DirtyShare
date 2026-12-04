#!/usr/bin/env python3
"""A dshare TCP peer using only Python's standard library, without native bindings.

Send:    python3 protocol_client.py tcp://127.0.0.1:9000 'hello'
Receive: python3 protocol_client.py tcp://127.0.0.1:9000 --receive
The other side must already be listening. Each invocation uses one connection.
"""
import argparse
import ipaddress
import socket
import struct
import time
from urllib.parse import urlsplit

MAGIC = b'DS01'
MAX_MESSAGE = 1024 * 1024


def read_exact(sock, size, deadline):
    data = bytearray()
    while len(data) < size:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('message deadline expired')
        sock.settimeout(remaining)
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError('peer closed before the complete frame arrived')
        data.extend(chunk)
    return bytes(data)


def receive(sock, timeout=5.0):
    deadline = time.monotonic() + timeout
    magic, size = struct.unpack('<4sI', read_exact(sock, 8, deadline))
    if magic != MAGIC:
        raise ValueError('unsupported frame magic/version')
    if size > MAX_MESSAGE:
        raise ValueError('message exceeds the example receive limit')
    return read_exact(sock, size, deadline)


def send(sock, payload, timeout=5.0):
    if len(payload) > MAX_MESSAGE:
        raise ValueError('message exceeds the example send limit')
    sock.settimeout(timeout)
    sock.sendall(struct.pack('<4sI', MAGIC, len(payload)) + payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('endpoint')
    parser.add_argument('message', nargs='?', default='hello from pure Python')
    parser.add_argument('--receive', action='store_true')
    args = parser.parse_args()
    endpoint = urlsplit(args.endpoint)
    if (endpoint.scheme != 'tcp' or not endpoint.hostname or not endpoint.port
            or endpoint.username or endpoint.password or endpoint.path
            or endpoint.query or endpoint.fragment):
        parser.error('expected tcp://NUMERIC_IPV4:PORT')
    try:
        ipaddress.IPv4Address(endpoint.hostname)
    except ipaddress.AddressValueError:
        parser.error('this example uses numeric IPv4 endpoints')
    with socket.create_connection((endpoint.hostname, endpoint.port), timeout=5) as sock:
        if args.receive:
            print(repr(receive(sock)))
        else:
            payload = args.message.encode('utf-8')
            send(sock, payload)
            print(f'Sent {len(payload)} bytes')


if __name__ == '__main__':
    main()
