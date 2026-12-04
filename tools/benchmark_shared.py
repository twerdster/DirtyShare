#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measure two-process, cached-buffer handoff plus acknowledgement.

Shared buffers need an explicit Pipe notification after each write; TCP's frame
arrival supplies its own notification. All methods use the same Pipe for ack.
This measures that complete Python workflow, not one-way latency, peak bandwidth
or zero-copy. Both methods copy bytes, and receiver-side checking is included.
"""
import argparse
import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import platform
import random
import socket
import statistics
import struct
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bindings/python'))
import dirtyshare as ds


def factory(method):
    return ds.NativeSharedBuffer if method == 'native-shared' else ds.SharedBuffer


def recv_control(connection, timeout=10):
    if not connection.poll(timeout):
        raise TimeoutError('peer control response deadline expired')
    return connection.recv()


def receive_worker(connection, method, name, size, warmup, iterations):
    channel = None
    try:
        output = bytearray(size)
        expected = bytearray(b'Z') * size
        if method == 'tcp':
            with socket.socket() as reservation:
                reservation.bind(('127.0.0.1', 0))
                endpoint = 'tcp://127.0.0.1:%d' % reservation.getsockname()[1]
            # This announces a candidate endpoint, not listener readiness. The
            # parent retries connect only during untimed setup.
            connection.send(('opening', endpoint))
            channel = ds.listen(endpoint, max_message_bytes=size, timeout_ms=10000)
        else:
            channel = factory(method).open(name)
        connection.send(('ready', None))
        cpu_start = None
        for seq in range(warmup + iterations):
            if seq == warmup:
                cpu_start = time.process_time_ns()
            if method == 'tcp':
                received = channel.recv_into(output, timeout_ms=10000)
                if received != size:
                    raise ValueError('wrong frame length')
            else:
                if not connection.poll(10):
                    raise TimeoutError('shared-buffer notification deadline expired')
                token = connection.recv_bytes()
                if token != struct.pack('<Q', seq):
                    raise ValueError('wrong notification sequence')
                channel.read_into(output, timeout_ms=10000)
            first = struct.unpack_from('<Q', output, 0)[0]
            last = struct.unpack_from('<Q', output, size - 8)[0]
            if first != seq or last != seq:
                raise ValueError('stale or corrupt sequence markers')
            if seq == 0 or seq == warmup + iterations - 1:
                struct.pack_into('<Q', expected, 0, seq)
                struct.pack_into('<Q', expected, size - 8, seq)
                if output != expected:
                    raise ValueError('full-body correctness check failed')
            if seq == warmup + iterations - 1:
                cpu_elapsed = time.process_time_ns() - cpu_start
            connection.send_bytes(b'A')
        connection.send(('done', cpu_elapsed))
    except BaseException as error:
        try: connection.send(('error', repr(error)))
        except (OSError, EOFError, BrokenPipeError): pass
    finally:
        if channel is not None: channel.close()
        connection.close()


def percentile(samples, fraction):
    ordered = sorted(samples)
    index = min(len(ordered) - 1, int((len(ordered) - 1) * fraction + .5))
    return ordered[index]


def trial(method, size, warmup, iterations):
    name = 'ds_bench_' + uuid.uuid4().hex
    owner = None
    channel = None
    process = None
    parent, child = mp.get_context('spawn').Pipe()
    try:
        if method != 'tcp':
            owner = factory(method).create(name, size=size)
            channel = owner
        process = mp.get_context('spawn').Process(
            target=receive_worker, args=(child, method, name, size, warmup, iterations))
        process.start()
        child.close()
        response = recv_control(parent)
        if method == 'tcp':
            if response[0] != 'opening': raise RuntimeError(response)
            endpoint = response[1]
            deadline = time.monotonic() + 10
            while True:
                try:
                    channel = ds.connect(endpoint, max_message_bytes=size, timeout_ms=1000)
                    break
                except ds.Error:
                    if time.monotonic() >= deadline: raise
                    time.sleep(.002)
            response = recv_control(parent)
        if response[0] != 'ready': raise RuntimeError(response)
        payload = bytearray(b'Z') * size
        samples = []
        parent_cpu = 0
        for seq in range(warmup + iterations):
            # Prepare markers outside each measured handoff.
            struct.pack_into('<Q', payload, 0, seq)
            struct.pack_into('<Q', payload, size - 8, seq)
            cpu_before = time.process_time_ns()
            before = time.perf_counter_ns()
            if method == 'tcp':
                channel.send(payload, timeout_ms=10000)
            else:
                channel.write(payload, timeout_ms=10000)
                parent.send_bytes(struct.pack('<Q', seq))
            if not parent.poll(10): raise TimeoutError('ack deadline expired')
            acknowledgement = parent.recv_bytes()
            elapsed = time.perf_counter_ns() - before
            cpu_elapsed = time.process_time_ns() - cpu_before
            if acknowledgement != b'A':
                raise RuntimeError('peer returned an error rather than an acknowledgement: %r' % acknowledgement[:200])
            if seq >= warmup:
                samples.append(elapsed)
                parent_cpu += cpu_elapsed
        result = recv_control(parent)
        if result[0] != 'done': raise RuntimeError(result)
        process.join(5)
        if process.exitcode != 0: raise RuntimeError('receiver failed: %s' % process.exitcode)
        total_ns = sum(samples)
        return {
            'method': method, 'size_bytes': size, 'iterations': iterations, 'warmup': warmup,
            'p50_handoff_ack_us': statistics.median(samples) / 1000,
            'p99_handoff_ack_us': percentile(samples, .99) / 1000,
            'loop_payload_mib_s': size * iterations / (total_ns / 1e9) / (1024 * 1024),
            'combined_cpu_cores': (parent_cpu + result[1]) / total_ns,
            'samples_ns': samples, 'sequence_checks': warmup + iterations,
            'full_body_checks': 2,
        }
    finally:
        if process is not None and process.is_alive():
            process.terminate(); process.join(5)
            if process.is_alive(): process.kill(); process.join(5)
        if channel is not None: channel.close()
        if owner is not None: owner.unlink()
        parent.close(); child.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/shared-benchmark.json')
    parser.add_argument('--iterations', type=int, default=200)
    parser.add_argument('--warmup', type=int, default=50)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--sizes', type=int, nargs='+', default=[64, 4096, 1048576, 8388608])
    parser.add_argument('--methods', nargs='+', choices=['python-shared', 'native-shared', 'tcp'],
                        default=['python-shared', 'native-shared', 'tcp'])
    parser.add_argument('--seed', type=int, default=20261204)
    options = parser.parse_args()
    if options.iterations < 2 or options.warmup < 1 or options.repeats < 1:
        parser.error('iterations>=2, warmup>=1 and repeats>=1 are required')
    if any(size < 16 or size > 64 * 1024 * 1024 for size in options.sizes):
        parser.error('sizes must be16bytes through64MiB')
    if options.output.exists():
        parser.error('output already exists; choose a new evidence path')
    if len(set(options.methods)) != len(options.methods): parser.error('methods must be unique')
    options.output.parent.mkdir(parents=True, exist_ok=True)
    schedule = [(method, size, repeat) for repeat in range(options.repeats)
                for size in options.sizes for method in options.methods]
    random.Random(options.seed).shuffle(schedule)
    records = []
    failure = None
    try:
        for method, size, repeat in schedule:
            record = trial(method, size, options.warmup, options.iterations)
            record['repeat'] = repeat
            records.append(record)
            print('%-14s %8d bytes repeat%d p50=%9.3fus p99=%9.3fus %9.1fMiB/s cpu=%.2f' %
                  (method, size, repeat, record['p50_handoff_ack_us'], record['p99_handoff_ack_us'],
                   record['loop_payload_mib_s'], record['combined_cpu_cores']), flush=True)
    except BaseException as error:
        failure = repr(error)
        raise
    finally:
        evidence = {
            'platform': platform.platform(), 'python': sys.version, 'pid': os.getpid(),
            'seed': options.seed, 'records': records,
            'configuration': {'methods': options.methods, 'sizes': options.sizes,
                              'iterations': options.iterations, 'warmup': options.warmup, 'repeats': options.repeats},
            'completed_trials': len(records), 'expected_trials': len(schedule), 'failure': failure,
            'source_sha256': {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                              for path in [ROOT/'src/dshare_shared.c', ROOT/'bindings/python/dshare/_shared.py',
                                           ROOT/'bindings/python/dshare/_socket.py', Path(__file__).resolve()]
                              if path.is_file()},
            'methodology': 'Two spawned processes; cached reusable input/output buffers; complete handoff plus Pipe acknowledgement. Shared buffers additionally use a Pipe notification after write; TCP frame arrival is its notification. Marker preparation excluded per-transfer; parent waits and receiver validation included. First/final body validation, per-transfer first/last sequence markers. Not one-way latency, peak streaming bandwidth, zero-copy or a cross-language benchmark.',
        }
        options.output.write_text(json.dumps(evidence, indent=2) + '\n')
    print('\nMedian of per-trial statistics (not pooled percentiles):')
    for size in options.sizes:
        for method in options.methods:
            group = [r for r in records if r['method'] == method and r['size_bytes'] == size]
            if len(group) != options.repeats: continue
            print('%-14s %8d p50=%9.3fus p99=%9.3fus %9.1fMiB/s cpu=%.2f' %
                  (method, size,
                   statistics.median(r['p50_handoff_ack_us'] for r in group),
                   statistics.median(r['p99_handoff_ack_us'] for r in group),
                   statistics.median(r['loop_payload_mib_s'] for r in group),
                   statistics.median(r['combined_cpu_cores'] for r in group)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
