#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import sys
from dshare import Channel

endpoint = sys.argv[1] if len(sys.argv) > 1 else "tcp://127.0.0.1:7001"
with Channel.listen(endpoint) as channel:
    sys.stdout.buffer.write(channel.recv() + b"\n")
