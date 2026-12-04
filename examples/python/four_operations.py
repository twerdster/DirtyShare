#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Show open, send, receive and close with two local Python processes."""

import argparse
import json
import sys

import dirtyshare


PAYLOAD = b'{"temperature_C":23.4}'
ACK = b'ACK temperature_C=23.4'
LIMIT = 4096
TIMEOUT_MS = 5000


def exchange(role, endpoint):
    # OPEN: the receiver accepts one peer; the sender connects to it.
    if role == "receive":
        print(f"Opening listener at {endpoint}; start the sender next.",
              file=sys.stderr, flush=True)
        channel = dirtyshare.listen(endpoint, max_message_bytes=LIMIT, timeout_ms=-1)
    else:
        channel = dirtyshare.connect(endpoint, max_message_bytes=LIMIT,
                                     timeout_ms=TIMEOUT_MS)
    print(f"OPEN     {endpoint}", flush=True)

    try:
        if role == "send":
            # SEND a complete measurement message.
            channel.send(PAYLOAD, timeout_ms=TIMEOUT_MS)
            print(f"SEND     {PAYLOAD.decode()}", flush=True)
            # RECEIVE and validate the other program's acknowledgement.
            reply = channel.recv(timeout_ms=TIMEOUT_MS)
            if reply != ACK:
                raise ValueError("unexpected acknowledgement")
            print(f"RECEIVE  {reply.decode()}", flush=True)
        else:
            # The peer performs the same operations in the opposite order.
            measurement = channel.recv(timeout_ms=TIMEOUT_MS)
            if json.loads(measurement) != {"temperature_C": 23.4}:
                raise ValueError("unexpected measurement")
            print(f"RECEIVE  {measurement.decode()}", flush=True)
            channel.send(ACK, timeout_ms=TIMEOUT_MS)
            print(f"SEND     {ACK.decode()}", flush=True)
    finally:
        # CLOSE explicitly, including when an operation fails.
        channel.close()
        print("CLOSE    channel released", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("receive", "send"))
    parser.add_argument("--endpoint", default="tcp://127.0.0.1:9003",
                        help="numeric IPv4 TCP endpoint (default: %(default)s)")
    args = parser.parse_args()
    try:
        exchange(args.role, args.endpoint)
    except (dirtyshare.Error, ValueError, OSError) as error:
        print(f"Demo failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
