#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Create a named byte buffer, write/read ranges, then explicitly unlink it."""
import argparse
import sys
import dirtyshare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('create', 'write', 'read', 'unlink'))
    parser.add_argument('name')
    parser.add_argument('value', nargs='?', help='capacity for create, text for write, length for read')
    parser.add_argument('offset', nargs='?', type=int, default=0)
    parser.add_argument('--native', action='store_true', help='use the optional C library')
    args = parser.parse_args()
    backend = dirtyshare.NativeSharedBuffer if args.native else dirtyshare.SharedBuffer
    try:
        if args.operation == 'unlink':
            dirtyshare.unlink_shared(args.name)
        elif args.operation == 'create':
            with backend.create(args.name, size=int(args.value or 1048576)) as buffer:
                print('Created %s: %d bytes' % (args.name, buffer.size))
        else:
            with backend.open(args.name) as buffer:
                if args.operation == 'write':
                    payload = (args.value if args.value is not None else 'hello').encode('utf-8')
                    buffer.write(payload, offset=args.offset)
                    print('Wrote %d bytes at offset %d' % (len(payload), args.offset))
                else:
                    print(buffer.read(size=int(args.value or 16), offset=args.offset).hex())
    except (dirtyshare.Error, ValueError, TypeError, OSError) as error:
        print('shared buffer: %s' % error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
