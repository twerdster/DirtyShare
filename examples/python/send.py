#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import sys
from dshare import Channel

endpoint = sys.argv[1] if len(sys.argv) > 1 else "tcp://127.0.0.1:7001"
payload = sys.argv[2] if len(sys.argv) > 2 else "hello from Python"
with Channel.connect(endpoint) as channel:
    channel.send(payload.encode("utf-8"))
