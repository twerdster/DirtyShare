#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Send simulated measurements to a second process over one DirtyShare channel."""

import argparse
import json
import math
import sys

import dirtyshare


MAX_MESSAGE_BYTES = 4096
OPERATION_TIMEOUT_MS = 5000


def send_json(channel, message):
    channel.send(json.dumps(message, allow_nan=False).encode("utf-8"),
                 timeout_ms=OPERATION_TIMEOUT_MS)


def recv_json(channel):
    return json.loads(channel.recv(timeout_ms=OPERATION_TIMEOUT_MS).decode("utf-8"))


def send(endpoint, count):
    with dirtyshare.connect(endpoint, max_message_bytes=MAX_MESSAGE_BYTES,
                            timeout_ms=OPERATION_TIMEOUT_MS) as channel:
        for seq in range(count):
            # Simulated acquisition time and values, not a real sensor or clock.
            send_json(channel, {"type": "sample", "seq": seq, "t_s": seq / 100,
                                "value": round(1.5 + 0.1 * math.sin(seq), 6),
                                "unit": "V"})
        send_json(channel, {"type": "end", "count": count})
        acknowledgement = recv_json(channel)
        if (acknowledgement != {"type": "ack", "count": count}
                or type(acknowledgement.get("count")) is not int):
            raise ValueError("receiver did not acknowledge the complete stream")
    print(f"Receiver acknowledged {count} samples.", flush=True)


def receive(endpoint, count):
    # This message announces the attempt; bind/accept happen inside listen().
    print(f"Opening listener at {endpoint}; waiting for one peer (Ctrl+C to stop).",
          file=sys.stderr, flush=True)
    with dirtyshare.listen(endpoint, max_message_bytes=MAX_MESSAGE_BYTES,
                           timeout_ms=-1) as channel:
        previous_time = -1.0
        for expected_seq in range(count):
            sample = recv_json(channel)
            if (not isinstance(sample, dict) or sample.get("type") != "sample"
                    or type(sample.get("seq")) is not int
                    or sample["seq"] != expected_seq or sample.get("unit") != "V"):
                raise ValueError(f"expected sample {expected_seq} with unit V")
            for field in ("t_s", "value"):
                value = sample.get(field)
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise ValueError(f"sample {expected_seq}: invalid {field}")
            if sample["t_s"] < 0 or sample["t_s"] < previous_time:
                raise ValueError("sample timestamps must be nonnegative and ordered")
            previous_time = sample["t_s"]
            print(json.dumps(sample, allow_nan=False), flush=True)
        end = recv_json(channel)
        if (end != {"type": "end", "count": count}
                or type(end.get("count")) is not int):
            raise ValueError(f"expected end marker for {count} samples")
        # The ack means validation and stdout writes finished, not disk durability.
        send_json(channel, {"type": "ack", "count": count})
    print(f"Validated {count} samples; acknowledgement sent.", file=sys.stderr,
          flush=True)


def sample_count(value):
    count = int(value)
    if not 1 <= count <= 10000:
        raise argparse.ArgumentTypeError("count must be between 1 and 10000")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("receive", "send"))
    parser.add_argument("--endpoint", default="tcp://127.0.0.1:9001",
                        help="numeric IPv4 TCP endpoint (default: %(default)s)")
    parser.add_argument("--count", type=sample_count, default=5,
                        help="expected sample count on both peers (default: %(default)s)")
    args = parser.parse_args()
    try:
        (receive if args.role == "receive" else send)(args.endpoint, args.count)
    except (dirtyshare.Error, ValueError, OverflowError, OSError) as error:
        print(f"lab stream failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
