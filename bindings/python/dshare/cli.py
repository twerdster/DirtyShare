# SPDX-License-Identifier: MIT
"""Small command-line interface for byte-message peers and the local web UI."""
import argparse
import base64
import binascii
import json
import sys

from . import Channel, Error, __version__

PROGRAM = "dirtyshare"


def _timeout(value):
    value = int(value)
    if not -1 <= value <= 2147483647:
        raise argparse.ArgumentTypeError("timeout must be -1 or a nonnegative int32")
    return value


def _maximum(value):
    value = int(value)
    if not 1 <= value <= 4294967295:
        raise argparse.ArgumentTypeError("maximum must be a positive uint32")
    return value


def _count(value):
    value = int(value)
    if value < 1:
        raise argparse.ArgumentTypeError("count must be positive")
    return value


def _common(parser):
    parser.add_argument("endpoint", help="numeric IPv4 endpoint, e.g. tcp://127.0.0.1:7001")
    parser.add_argument("--timeout-ms", type=_timeout, default=5000,
                        help="whole-operation timeout; -1 waits forever (default: 5000)")
    parser.add_argument("--max-message-bytes", type=_maximum, default=1048576,
                        help="maximum accepted message size (default: 1048576)")


def parser():
    result = argparse.ArgumentParser(prog=PROGRAM, description="Send bytes between one TCP peer pair.")
    result.add_argument("--version", action="version", version="%(prog)s " + __version__)
    commands = result.add_subparsers(dest="command", required=True)
    send = commands.add_parser("send", help="send one message")
    _common(send)
    send.add_argument("message", nargs="?", help="message text, hex, or base64")
    source = send.add_mutually_exclusive_group()
    source.add_argument("--file", help="send the file's raw bytes")
    source.add_argument("--stdin", action="store_true", help="read the message from stdin")
    send.add_argument("--encoding", choices=("utf8", "hex", "base64"), default="utf8")
    send.add_argument("--listen", action="store_true", help="accept one peer instead of connecting")
    send.add_argument("--close-wait-ms", type=_timeout, default=1000,
                      help="after sending, half-close and wait up to this long for the peer to "
                           "close, discarding bytes it sends; 0 does not wait, -1 waits "
                           "forever (default: 1000)")
    receive = commands.add_parser("recv", help="accept one peer and receive messages")
    _common(receive)
    receive.add_argument("--connect", action="store_true", help="connect instead of accepting one peer")
    receive.add_argument("--output", help="write exact raw message bytes to this file")
    receive.add_argument("--format", choices=("raw", "text", "hex", "base64", "json"), default="text",
                         help="stdout representation; --output always writes raw bytes")
    receive.add_argument("--count", type=_count, default=1)
    web = commands.add_parser("web", help="open the local browser interface")
    web.add_argument("--host", default="127.0.0.1", help="127.0.0.1 or localhost only")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--no-browser", action="store_true", help="print the URL without opening a browser")
    return result


def _payload(options, argument_parser):
    if options.message is not None and (options.file or options.stdin):
        argument_parser.error("MESSAGE cannot be combined with --file or --stdin")
    if options.file:
        if options.encoding != "utf8":
            argument_parser.error("--file sends raw bytes; --encoding applies to MESSAGE or --stdin")
        with open(options.file, "rb") as stream:
            value = stream.read(options.max_message_bytes + 1)
    elif options.stdin:
        # Hex uses two characters per byte; base64 uses at most four. Whitespace
        # is allowed for hex, but input is still bounded before decoding.
        limit = options.max_message_bytes * (4 if options.encoding != "utf8" else 1) + 4096
        value = sys.stdin.buffer.read(limit + 1)
        if len(value) > limit:
            raise ValueError("stdin exceeds the input limit")
    elif options.message is not None:
        value = options.message.encode("utf-8")
    else:
        argument_parser.error("provide MESSAGE, --file, or --stdin")
    if not options.file:
        if options.encoding == "hex":
            value = bytes.fromhex(value.decode("ascii"))
        elif options.encoding == "base64":
            value = base64.b64decode(value, validate=True)
    if len(value) > options.max_message_bytes:
        raise ValueError("message exceeds --max-message-bytes")
    return value


def _format(payload, kind):
    if kind == "raw":
        return payload
    if kind == "text":
        return payload.decode("utf-8").encode("utf-8") + b"\n"
    if kind == "hex":
        return payload.hex().encode("ascii") + b"\n"
    if kind == "base64":
        return base64.b64encode(payload) + b"\n"
    result = {"bytes": len(payload), "data_base64": base64.b64encode(payload).decode("ascii")}
    try:
        result["text"] = payload.decode("utf-8")
    except UnicodeDecodeError:
        pass
    return (json.dumps(result, ensure_ascii=True) + "\n").encode("utf-8")


def _finish_send(channel, close_wait_ms):
    # A plain close with unread inbound bytes can reset the connection and
    # discard the message before the peer reads it. Drain first, boundedly.
    try:
        peer_closed, discarded = channel._finish_after_send(close_wait_ms)
    except Error as error:
        raise _TeardownError(error) from error
    if not peer_closed:
        print("%s: warning: message sent, but the peer did not close within %d ms; "
              "closing anyway. Delivery is unconfirmed: if the peer still sends, a reset "
              "can discard data it has not read. Use an application acknowledgement to "
              "confirm processing." % (PROGRAM, close_wait_ms), file=sys.stderr)
    elif discarded:
        print("%s: note: discarded %d unread byte(s) sent by the peer" % (PROGRAM, discarded),
              file=sys.stderr)


class _TeardownError(Exception):
    def __init__(self, error):
        cause = error.__cause__
        super().__init__("message was sent, but the connection failed before the peer closed "
                         "(%s); the peer may not have read the message" % (cause or error))


def main(argv=None):
    arguments = parser()
    options = arguments.parse_args(argv)
    try:
        if options.command == "web":
            from .web.server import run
            run(host=options.host, port=options.port, open_browser=not options.no_browser)
            return 0
        opener = Channel.listen if (options.command == "send" and options.listen) or (
            options.command == "recv" and not options.connect) else Channel.connect
        if options.command == "send":
            payload = _payload(options, arguments)
            with opener(options.endpoint, max_message_bytes=options.max_message_bytes,
                        timeout_ms=options.timeout_ms) as channel:
                channel.send(payload, timeout_ms=options.timeout_ms)
                _finish_send(channel, options.close_wait_ms)
        else:
            stream = None if options.output else sys.stdout.buffer
            try:
                with opener(options.endpoint, max_message_bytes=options.max_message_bytes,
                            timeout_ms=options.timeout_ms) as channel:
                    for _ in range(options.count):
                        payload = channel.recv(timeout_ms=options.timeout_ms)
                        # Leave an existing destination intact if opening the
                        # channel or receiving the first message fails.
                        if stream is None:
                            stream = open(options.output, "wb")
                        stream.write(_format(payload, "raw" if options.output else options.format))
                        stream.flush()
            finally:
                if options.output and stream is not None:
                    stream.close()
        return 0
    except KeyboardInterrupt:
        return 130
    except (Error, _TeardownError, OSError, ValueError, binascii.Error) as error:
        print("%s: %s" % (PROGRAM, error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
