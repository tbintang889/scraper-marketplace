import csv
import tempfile
import subprocess
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from scraper_core import CSV_COLUMNS
from tests.test_web_server import settings


class ControlledProcess:
    def __init__(self):
        self.finished = threading.Event()
        self.code = 0
        self.pid = 123456789

    def wait(self, timeout=None):
        if not self.finished.wait(timeout or 5):
            raise TimeoutError('test worker did not finish')
        return self.code

    def poll(self):
        return self.code if self.finished.is_set() else None

    def terminate(self):
        self.code = 1
        self.finished.set()

    def send_signal(self, sig):
        self.terminate()


class JobTests(unittest.TestCase):
    def test_manager_available(self):
        from web_server import JobManager
        self.assertTrue(callable(JobManager))

    def exercise(self, kind):
        from web_server import JobManager
        process = ControlledProcess()
        with tempfile.TemporaryDirectory() as directory:
            manager = JobManager(Path(directory))
            with patch('web_server.subprocess.Popen', return_value=process):
                job = manager.start_job(settings())
                output = Path(directory) / 'outputs' / job['id'] / 'results.csv'
                if kind == 'nonzero':
                    process.code = 1
                elif kind != 'missing':
                    with output.open('w', encoding='utf-8-sig', newline='') as stream:
                        writer = csv.writer(stream)
                        writer.writerow(['wrong'] if kind == 'header' else CSV_COLUMNS)
                        if kind == 'short':
                            writer.writerow(['too few'])
                        if kind == 'malformed':
                            stream.write('"unterminated')
                        if kind == 'valid':
                            writer.writerow([''] * len(CSV_COLUMNS))
                process.finished.set()
                manager.shutdown()
            final = manager.get_job(job['id'])
            self.assertEqual(final['status'], 'succeeded' if kind in ('valid', 'empty') else 'failed')
            if final['status'] == 'succeeded':
                self.assertEqual(final['row_count'], 1 if kind == 'valid' else 0)
            self.assertNotIn(directory, str(final))
            return final

    def test_exit_and_csv_validation(self):
        for kind in ('valid', 'empty', 'nonzero', 'missing', 'header', 'short', 'malformed'):
            with self.subTest(kind=kind):
                self.exercise(kind)

    def test_concurrent_start_only_one_worker(self):
        from web_server import JobManager
        process = ControlledProcess()
        with tempfile.TemporaryDirectory() as directory:
            manager = JobManager(Path(directory))
            barrier = threading.Barrier(2)
            def start():
                barrier.wait()
                try:
                    return manager.start_job(settings())['status']
                except RuntimeError:
                    return 'conflict'
            with patch('web_server.subprocess.Popen', return_value=process) as popen:
                with ThreadPoolExecutor(max_workers=2) as executor:
                    results = list(executor.map(lambda _: start(), range(2)))
                self.assertCountEqual(results, ['running', 'conflict'])
                self.assertEqual(popen.call_count, 1)
                kwargs = popen.call_args.kwargs
                self.assertFalse(kwargs['shell'])
                self.assertEqual(kwargs['env']['CSV_ALLOW_FALLBACK'], '0')
                self.assertNotIn('stdout', kwargs)
                process.finished.set()
                manager.shutdown()

    def test_start_failure_is_safe_and_allows_retry_without_reusing_output(self):
        from web_server import JobManager
        with tempfile.TemporaryDirectory() as directory:
            manager = JobManager(Path(directory))
            self.assertIsNone(manager.current_job())
            with patch('web_server.subprocess.Popen', side_effect=OSError('password=secret')):
                first = manager.start_job(settings())
                second = manager.start_job(settings())
            self.assertEqual(first['status'], 'failed')
            self.assertNotEqual(first['id'], second['id'])
            self.assertNotIn('secret', str(first))
            with self.assertRaises(KeyError):
                manager.get_job('../unknown')
            manager.shutdown()

    def test_shutdown_terminates_worker_and_rejects_new_jobs(self):
        from web_server import JobManager
        process = ControlledProcess()
        with tempfile.TemporaryDirectory() as directory:
            manager = JobManager(Path(directory))
            with patch('web_server.subprocess.Popen', return_value=process), patch('web_server.subprocess.run'):
                manager.start_job(settings())
                manager.shutdown()
            self.assertTrue(process.finished.is_set())
            with self.assertRaises(RuntimeError):
                manager.start_job(settings())

    def test_shutdown_attempts_cooperative_signal_before_force_killing_owned_tree(self):
        from web_server import JobManager
        events = []
        class StubbornProcess(ControlledProcess):
            def send_signal(self, sig):
                events.append('signal')
            def wait(self, timeout=None):
                if timeout is not None and not self.finished.is_set():
                    raise subprocess.TimeoutExpired('worker', timeout)
                return super().wait(timeout)
        process = StubbornProcess()
        def taskkill(command, **kwargs):
            events.append(command)
            process.terminate()
        with tempfile.TemporaryDirectory() as directory:
            manager = JobManager(Path(directory))
            with patch('web_server.subprocess.Popen', return_value=process), \
                    patch('web_server.subprocess.run', side_effect=taskkill):
                manager.start_job(settings())
                manager.shutdown()
        self.assertEqual(events, ['signal', ['taskkill', '/PID', str(process.pid), '/T', '/F']])
