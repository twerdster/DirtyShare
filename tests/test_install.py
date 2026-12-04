#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Install a built wheel outside the checkout and exercise CLI + packaged web UI."""
import argparse
import base64
import json
import os
from pathlib import Path
import queue
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument('--wheel', required=True, type=Path)
options, extra = parser.parse_known_args()
WHEEL = options.wheel.resolve()


class InstalledWheelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix='dirtyshare-installed-')
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.work = Path(cls.temporary.name)
        cls.venv = cls.work / 'venv'
        cls.environment = os.environ.copy()
        for name in ['PYTHONPATH', 'PYTHONHOME', 'DSHARE_LIBRARY', 'DSHARE_LIB_DIR', 'DSHARE_BUILD_DIR']:
            cls.environment.pop(name, None)
        subprocess.run([sys.executable, '-m', 'venv', str(cls.venv)], check=True,
                       capture_output=True, timeout=60, env=cls.environment)
        binary = cls.venv / ('Scripts' if os.name == 'nt' else 'bin')
        cls.python = binary / ('python.exe' if os.name == 'nt' else 'python')
        cls.cli = binary / ('dirtyshare.exe' if os.name == 'nt' else 'dirtyshare')
        subprocess.run([str(cls.python), '-m', 'pip', 'install', '--no-index', '--no-deps', str(WHEEL)],
                       check=True, capture_output=True, timeout=60, cwd=cls.work, env=cls.environment)

    def command(self, args):
        return subprocess.run([str(self.cli)] + args, cwd=self.work, env=self.environment,
                              capture_output=True, timeout=12)

    def test_imports_and_assets_from_installed_environment(self):
        script = """
from pathlib import Path
import dirtyshare, dshare, importlib.metadata
assert str(Path(dirtyshare.__file__).resolve()).startswith(str(Path(__import__('sys').prefix).resolve()))
assert importlib.metadata.version('dirtyshare') == dirtyshare.__version__
assert dirtyshare.Channel.__module__ == 'dshare._socket'
root = Path(dshare.__file__).parent / 'web' / 'static'
for name in ['index.html', 'styles.css', 'app.js', 'logo.png']:
    assert (root / name).is_file(), name
print(dirtyshare.__version__)
"""
        result = subprocess.run([str(self.python), '-I', '-c', script], cwd=self.work,
                                env=self.environment, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b'web', self.command(['--help']).stdout)

    def test_installed_cli_sends_binary_frame(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); listener.listen(1); listener.settimeout(5)
            endpoint = 'tcp://127.0.0.1:%d' % listener.getsockname()[1]
            result = self.command(['send', endpoint, '00ff6869', '--encoding', 'hex'])
            self.assertEqual(result.returncode, 0, result.stderr)
            peer, _ = listener.accept()
            with peer:
                peer.settimeout(5)
                frame = bytearray()
                while len(frame) < 12:
                    part = peer.recv(12 - len(frame))
                    self.assertTrue(part)
                    frame.extend(part)
                self.assertEqual(bytes(frame), b'DS01' + struct.pack('<I', 4) + b'\x00\xffhi')

    @unittest.skipUnless(sys.platform == 'darwin' or sys.platform.startswith('linux'),
                         'shared buffers require macOS or Linux')
    def test_installed_shared_buffer_without_native_library(self):
        script = """
import os, subprocess, sys, uuid
from dirtyshare import SharedBuffer
name = 'installed_' + uuid.uuid4().hex
owner = SharedBuffer.create(name, size=64)
try:
    owner.write(b'\\x00\\xfflab', offset=7)
    peer = '''from dirtyshare import SharedBuffer
import sys
with SharedBuffer.open(sys.argv[1]) as shared:
    assert shared.read(5, offset=7) == b'\\\\x00\\\\xfflab'
    shared.write(b'ACK', offset=32)
'''
    subprocess.run([sys.executable, '-I', '-c', peer, name], check=True, timeout=5)
    result = bytearray(3)
    assert owner.read_into(result, offset=32) == 3
    assert result == b'ACK'
finally:
    owner.close()
    owner.unlink()
"""
        result = subprocess.run([str(self.python), '-I', '-c', script], cwd=self.work,
                                env=self.environment, capture_output=True, timeout=12)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_installed_cli_receives_exact_binary(self):
        payload = b'\x00\xfffrom an external peer\x80'
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); listener.listen(1); listener.settimeout(5)
            endpoint = 'tcp://127.0.0.1:%d' % listener.getsockname()[1]
            process = subprocess.Popen([str(self.cli), 'recv', endpoint, '--connect', '--format', 'raw'],
                                       cwd=self.work, env=self.environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                peer, _ = listener.accept()
                with peer:
                    peer.sendall(b'DS01' + struct.pack('<I', len(payload)) + payload)
                output, errors = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, errors)
                self.assertEqual(output, payload)
            finally:
                if process.poll() is None:
                    process.kill(); process.communicate()

    def test_installed_web_assets_and_real_echo(self):
        process = subprocess.Popen([str(self.cli), 'web', '--port', '0', '--no-browser'],
                                   cwd=self.work, env=self.environment, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        lines = queue.Queue()
        reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
        reader.start()

        def stop():
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            reader.join(timeout=5)

        try:
            line = ''
            try:
                line = lines.get(timeout=10)
                match = re.search(r'http://127\.0\.0\.1:\d+/', line)
                if match is None:
                    raise ValueError('startup output did not contain the web URL')
            except (queue.Empty, ValueError) as error:
                status = process.poll()
                stop()
                # Reap the child and join its reader before draining either pipe.
                # communicate() here would race the active stdout reader.
                output = line
                if not reader.is_alive():
                    while not lines.empty():
                        output += lines.get_nowait()
                    output += process.stdout.read()
                else:
                    output += '<stdout reader did not stop>'
                errors = process.stderr.read()
                reason = 'no startup line within 10 seconds' if isinstance(error, queue.Empty) else str(error)
                self.fail('Web startup failed: %s; status before cleanup=%r, final=%r; stdout=%r; stderr=%r'
                          % (reason, status, process.returncode, output, errors))
            url = match.group(0)
            with urllib.request.urlopen(url, timeout=5) as response:
                html = response.read().decode()
            token = re.search(r'name="dirtyshare-token" content="([^"]+)"', html).group(1)
            self.assertNotIn('{{DIRTYSHARE_TOKEN}}', html)
            for asset in ['styles.css', 'app.js', 'logo.png']:
                with urllib.request.urlopen(url + asset, timeout=5) as response:
                    self.assertGreater(len(response.read()), 10)
            payload = 'installed wheel 🕺'
            request = urllib.request.Request(url + 'api/demo',
                data=json.dumps({'data': payload}).encode(),
                headers={'Content-Type': 'application/json', 'X-DirtyShare-Token': token}, method='POST')
            with urllib.request.urlopen(request, timeout=10) as response:
                result = json.load(response)
            self.assertEqual(base64.b64decode(result['data_base64']), payload.encode())
        finally:
            stop()
            process.stdout.close(); process.stderr.close()


if __name__ == '__main__':
    unittest.main(argv=[__file__] + extra, verbosity=2)
