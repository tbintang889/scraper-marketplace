import sys
import types
import unittest
import contextlib
import errno
import io
import socket
import tempfile
from pathlib import Path
from unittest.mock import patch


class LauncherTests(unittest.TestCase):
    def test_real_windows_occupied_socket_falls_back(self):
        import launcher
        import web_server
        real_create = web_server.create_server
        ports = []
        with tempfile.TemporaryDirectory() as directory, socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            def create(host, port, manager):
                ports.append(port)
                server = real_create(host, occupied.getsockname()[1] if port == 8000 else port, manager)
                def serve():
                    raise KeyboardInterrupt
                server.serve_forever = serve
                return server
            with patch('app_paths.data_dir', return_value=Path(directory)), \
                    patch('scraper_core.load_env_file'), \
                    patch('web_server.create_server', side_effect=create), \
                    patch('webbrowser.open', return_value=True), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(launcher.main([]), 0)
        self.assertEqual(ports, [8000, 0])

    def test_source_and_frozen_commands(self):
        import launcher
        for frozen in (False, True):
            with patch.object(sys, 'frozen', frozen, create=True):
                command = launcher.build_worker_command('olx', True)
            expected = [sys.executable]
            if not frozen:
                expected.append(str(Path(launcher.__file__).resolve()))
            self.assertEqual(command, expected + ['--run-scraper', 'olx', '--random-pages'])
        with self.assertRaises(ValueError):
            launcher.build_worker_command('../other', False)

    def test_worker_runs_only_selected_scraper(self):
        import launcher
        visited = []
        class Scraper:
            def run(self, random_pages=False):
                visited.append(random_pages)
        module = types.ModuleType('scraper_olx')
        module.OlxScraper = Scraper
        with patch.dict(sys.modules, {'scraper_olx': module}), patch('webbrowser.open', side_effect=AssertionError('browser opened')):
            self.assertEqual(launcher.main(['--run-scraper', 'olx', '--random-pages']), 0)
        self.assertEqual(visited, [True])

    def test_worker_failure_returns_nonzero(self):
        import launcher
        class Scraper:
            def run(self, random_pages=False):
                raise OSError('failed')
        module = types.ModuleType('scraper_tokopedia')
        module.TokopediaScraper = Scraper
        with patch.dict(sys.modules, {'scraper_tokopedia': module}):
            self.assertEqual(launcher.main(['--run-scraper', 'tokopedia']), 1)

    def test_dashboard_opens_after_listen_and_closes_on_interrupt(self):
        import launcher
        import web_server
        servers = []
        real_create = web_server.create_server
        def create(host, port, manager):
            server = real_create(host, 0, manager)
            servers.append(server)
            server.serve_forever = lambda: (_ for _ in ()).throw(KeyboardInterrupt())
            return server
        def opened(url):
            server = servers[0]
            self.assertEqual(url, f'http://127.0.0.1:{server.server_port}')
            with socket.create_connection(server.server_address, timeout=2):
                pass
            return True
        with tempfile.TemporaryDirectory() as directory, \
                patch('app_paths.data_dir', return_value=Path(directory)), \
                patch('scraper_core.load_env_file'), patch('web_server.create_server', side_effect=create), \
                patch('webbrowser.open', side_effect=opened) as browser, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(launcher.main([]), 0)
        self.assertEqual(browser.call_count, 1)
        self.assertEqual(servers[0].fileno(), -1)

    def test_occupied_port_falls_back_and_browser_error_keeps_server(self):
        import launcher
        import web_server
        real_create = web_server.create_server
        ports, served = [], []
        def create(host, port, manager):
            ports.append(port)
            if port == 8000:
                raise OSError(errno.EADDRINUSE, 'occupied')
            server = real_create(host, port, manager)
            def serve():
                served.append(server.server_port)
                raise KeyboardInterrupt
            server.serve_forever = serve
            return server
        with tempfile.TemporaryDirectory() as directory, \
                patch('app_paths.data_dir', return_value=Path(directory)), \
                patch('scraper_core.load_env_file'), patch('web_server.create_server', side_effect=create), \
                patch('webbrowser.open', side_effect=OSError('private path')), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(launcher.main([]), 0)
        self.assertEqual(ports, [8000, 0])
        self.assertEqual(len(served), 1)
        self.assertIn(f'http://127.0.0.1:{served[0]}', output.getvalue())
        self.assertNotIn('private path', output.getvalue())

    def test_startup_failure_is_safe_and_closes_manager(self):
        import launcher
        for failure in (OSError('credential-secret'), ValueError('credential-secret')):
            with patch('app_paths.ensure_writable', side_effect=failure), \
                    patch('webbrowser.open') as browser, \
                    contextlib.redirect_stderr(io.StringIO()) as output:
                self.assertEqual(launcher.main([]), 1)
            browser.assert_not_called()
            self.assertNotIn('credential-secret', output.getvalue())
