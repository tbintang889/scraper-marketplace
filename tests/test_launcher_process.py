"""Smoke source/cleanup Windows dengan subprocess dan child milik fixture saja."""

import ctypes
from ctypes import wintypes
import http.client
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import urlsplit

from tests.test_web_server import settings


@unittest.skipUnless(os.name == 'nt', 'Acceptance process group Windows')
class LauncherProcessTests(unittest.TestCase):
    def test_source_http_and_normal_shutdown_preserve_unrelated_process(self):
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        fixture = Path(__file__).with_name('fixtures') / 'launcher_fixture.py'
        with tempfile.TemporaryDirectory(prefix='smoke source é ') as directory, \
                socket.socket() as ready, open(Path(directory) / 'launcher.log', 'w+', encoding='utf-8') as log:
            ready.bind(('127.0.0.1', 0))
            ready.listen()
            ready.settimeout(15)
            env = dict(os.environ, TEST_DATA_DIR=directory, TEST_READY_PORT=str(ready.getsockname()[1]))
            sentinel = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'],
                                        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            process = subprocess.Popen([sys.executable, str(fixture)], cwd=directory, env=env,
                                       creationflags=subprocess.CREATE_NEW_PROCESS_GROUP, stdout=log, stderr=log)
            try:
                with ready.accept()[0] as connection:
                    connection.settimeout(5)
                    url = urlsplit(connection.recv(1024).decode('ascii'))
                def request(method, path, body=None, headers=None):
                    client = http.client.HTTPConnection(url.hostname, url.port, timeout=5)
                    try:
                        client.request(method, path, body, headers or {})
                        response = client.getresponse()
                        return response.status, response.read()
                    finally:
                        client.close()
                code, html = request('GET', '/')
                self.assertEqual(code, 200)
                self.assertIn(b'Mulai scraping', html)
                token = json.loads(request('GET', '/api/defaults')[1])['csrf_token']
                code, body = request('POST', '/api/jobs', json.dumps(settings(keywords='__wait__')),
                                     {'Origin': f'http://{url.netloc}', 'X-CSRF-Token': token})
                self.assertEqual(code, 202)
                job_id = json.loads(body)['id']
                child_file = Path(directory) / 'outputs' / job_id / 'child.pid'
                deadline = time.monotonic() + 10
                while not child_file.exists() and time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail('Launcher berhenti sebelum worker siap')
                    # Tunggu kondisi fixture, bukan menunggu hasil agent/background tool.
                    time.sleep(.05)
                self.assertTrue(child_file.exists())
                child_pid = int(child_file.read_text(encoding='ascii'))
                child_handle = kernel.OpenProcess(0x1000, False, child_pid)
                self.assertTrue(child_handle)
                try:
                    process.send_signal(signal.CTRL_BREAK_EVENT)
                    self.assertEqual(process.wait(timeout=20), 0)
                    exit_code = wintypes.DWORD()
                    self.assertTrue(kernel.GetExitCodeProcess(child_handle, ctypes.byref(exit_code)))
                    self.assertNotEqual(exit_code.value, 259, 'Child worker masih berjalan')
                finally:
                    kernel.CloseHandle(child_handle)
                self.assertIsNone(sentinel.poll(), 'Proses yang bukan milik worker ikut dihentikan')
                self.assertTrue((Path(directory) / 'outputs' / job_id).is_dir())
            finally:
                if process.poll() is None:
                    subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True, timeout=10)
                for pid_file in (Path(directory) / 'outputs').glob('*/worker.pid'):
                    pid = int(pid_file.read_text(encoding='ascii'))
                    handle = kernel.OpenProcess(0x1000 | 0x100000, False, pid)
                    if handle:
                        try:
                            code = wintypes.DWORD()
                            if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == 259:
                                os.kill(pid, signal.CTRL_BREAK_EVENT)
                                if kernel.WaitForSingleObject(handle, 5000) != 0:
                                    subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, timeout=10)
                        finally:
                            kernel.CloseHandle(handle)
                sentinel.terminate()
                sentinel.wait(timeout=5)
