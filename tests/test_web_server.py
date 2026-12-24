import csv
import http.client
import json
import sys
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


def settings(**overrides):
    result = dict(marketplace='olx', keywords='', location='surabaya-kota_g4000216',
                  category='motor-bekas', max_rounds=1, max_detail_items=0,
                  min_price=5000000, max_price=15000000, random_pages=False, require_phone=False)
    result.update(overrides)
    return result


class SettingsTests(unittest.TestCase):
    def test_settings_validation_available(self):
        import web_server
        self.assertTrue(callable(web_server.validate_settings))

    def test_valid_markets_trim_text_without_mutating_input(self):
        from web_server import validate_settings
        for market in ('olx', 'tokopedia'):
            raw = settings(marketplace=market, keywords=' vario ', location=' Surabaya ')
            valid = validate_settings(raw)
            self.assertEqual(valid['keywords'], 'vario')
            self.assertEqual(valid['location'], 'Surabaya')
            self.assertEqual(raw['keywords'], ' vario ')

    def test_invalid_payloads_rejected(self):
        from web_server import validate_settings
        bad = [None, [], {}, settings(output_csv='../secret.csv'),
               settings(marketplace='other'), settings(min_price=20, max_price=10),
               settings(min_price=True), settings(max_price=1.5), settings(max_rounds=False),
               settings(max_rounds=0), settings(max_detail_items=-1),
               settings(random_pages=1), settings(location=' '), settings(category=''),
               settings(category='motor-bekas_c200'), settings(category='semua'),
               settings(marketplace='olx', category='motor-baru'),
               settings(marketplace='tokopedia', category=''),
               settings(marketplace='tokopedia', category='motor-baru_c199'),
               settings(require_phone=0), settings(require_phone=1),
               settings(require_phone='false'), settings(require_phone=None),
               settings(unknown='x'),
               settings(keywords='a' * 2001), settings(location='city\x00'),
               settings(marketplace='tokopedia', keywords=' , , ')]
        for raw in bad:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    validate_settings(raw)

    def test_environment_overrides_are_isolated_and_complete(self):
        from web_server import build_scraper_env
        for market, prefix in [('olx', ''), ('tokopedia', 'TOKOPEDIA_')]:
            with tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / 'results.csv'
                with patch.dict(os.environ, {
                    'OLX_PASSWORD': 'secret', 'MIN_PRICE': '1',
                    'CATEGORY': 'mobil-baru_c197', 'TOKOPEDIA_CATEGORY': 'motor-baru',
                    'REQUIRE_PHONE': '1', 'TOKOPEDIA_REQUIRE_PHONE': '1',
                }, clear=True):
                    env = build_scraper_env(settings(
                        marketplace=market, keywords='vario', min_price=None,
                        category='mobil-bekas', require_phone=True,
                    ), output)
                    self.assertEqual(os.environ['MIN_PRICE'], '1')
                    self.assertEqual(os.environ['CATEGORY'], 'mobil-baru_c197')
                    self.assertEqual(os.environ['REQUIRE_PHONE'], '1')
                    self.assertNotIn('CSV_ALLOW_FALLBACK', os.environ)
                self.assertEqual(env[prefix + 'MIN_PRICE'], '')
                self.assertEqual(env[prefix + 'MAX_PRICE'], '15000000')
                self.assertEqual(env[prefix + 'MAX_DETAIL_ITEMS'], '0')
                self.assertEqual(env[prefix + 'OUTPUT_CSV'], str(output))
                self.assertEqual(env['CSV_ALLOW_FALLBACK'], '0')
                self.assertEqual(env['OLX_PASSWORD'], 'secret')
                self.assertEqual(env[prefix + 'CATEGORY'], 'mobil-bekas')
                self.assertEqual(env[prefix + 'REQUIRE_PHONE'], '1')
                self.assertEqual(env[prefix + ('MAX_PAGES' if market == 'olx' else 'MAX_SCROLLS')], '1')
                self.assertEqual(env[prefix + 'SEARCH_KEYWORDS'], 'vario')

    def test_require_phone_payload_defaults_and_validation(self):
        from web_server import validate_settings
        payload = settings()
        del payload['require_phone']
        result = validate_settings(payload)
        self.assertIs(result['require_phone'], False)
        self.assertNotIn('require_phone', payload)
        self.assertIs(validate_settings(settings(require_phone=True))['require_phone'], True)

    def test_require_phone_worker_env_overrides_parent_flags_for_both_markets(self):
        from web_server import build_scraper_env
        for market, prefix in [('olx', ''), ('tokopedia', 'TOKOPEDIA_')]:
            with self.subTest(market=market), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / 'results.csv'
                with patch.dict(os.environ, {
                    'REQUIRE_PHONE': '1', 'TOKOPEDIA_REQUIRE_PHONE': '1',
                }, clear=True):
                    env = build_scraper_env(settings(
                        marketplace=market, keywords='vario', require_phone=False
                    ), output)
                    self.assertEqual(os.environ['REQUIRE_PHONE'], '1')
                    self.assertEqual(os.environ['TOKOPEDIA_REQUIRE_PHONE'], '1')
                self.assertEqual(env[prefix + 'REQUIRE_PHONE'], '0')

    def test_dashboard_defaults_include_require_phone_boolean(self):
        from web_server import dashboard_defaults
        with patch('scraper_core.load_env_file'), patch.dict(os.environ, {
            'REQUIRE_PHONE': '1', 'TOKOPEDIA_REQUIRE_PHONE': '0',
        }, clear=True):
            defaults = dashboard_defaults()
        self.assertIs(defaults['olx']['require_phone'], True)
        self.assertIs(defaults['tokopedia']['require_phone'], False)

    def test_category_validation_accepts_supported_combinations(self):
        from web_server import validate_settings
        for code in ('motor-bekas', 'mobil-bekas', 'mobil-baru'):
            self.assertEqual(validate_settings(settings(category=code))['category'], code)
        self.assertEqual(validate_settings(settings(
            marketplace='tokopedia', keywords='vario', category='motor-baru'
        ))['category'], 'motor-baru')

    def test_null_detail_limit_becomes_all(self):
        from web_server import build_scraper_env
        env = build_scraper_env(settings(max_detail_items=None), Path('results.csv'))
        self.assertEqual(env['MAX_DETAIL_ITEMS'], 'all')


class HttpApiTests(unittest.TestCase):
    def setUp(self):
        import web_server
        self.assertTrue(callable(getattr(web_server, 'create_server', None)),
                        'Endpoint HTTP create_server belum diimplementasikan')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        assets = self.root / 'web'
        assets.mkdir()
        for name, text in [('index.html', '<h1>Dashboard fixture</h1>'),
                           ('app.js', '"use strict";'), ('style.css', 'body {}')]:
            (assets / name).write_text(text, encoding='utf-8')
        self.manager = web_server.JobManager(self.root)
        self.addCleanup(self.manager.shutdown)
        with patch('app_paths.asset_dir', return_value=self.root), \
                patch('scraper_core.load_env_file'), patch.dict(os.environ, {
                    'LOCATION': 'kota-test', 'CATEGORY': 'motor-bekas_c200',
                    'SEARCH_KEYWORDS': 'vario', 'MAX_PAGES': '2',
                    'MIN_PRICE': '', 'MAX_PRICE': '15000000',
                    'TOKOPEDIA_LOCATION': 'Surabaya', 'TOKOPEDIA_SEARCH_KEYWORDS': 'motor',
                    'TOKOPEDIA_CATEGORY': 'mobil-baru',
                    'TOKOPEDIA_MAX_SCROLLS': '3', 'TOKOPEDIA_MAX_DETAIL_ITEMS': 'all',
                    'OLX_EMAIL': 'private@example.com', 'OLX_PASSWORD': 'never-publish',
                    'OUTPUT_CSV': 'private.csv',
                }, clear=True):
            self.server = web_server.create_server('127.0.0.1', 0, self.manager)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.origin = 'http://127.0.0.1:' + str(self.server.server_port)
        status, _, body = self.request('GET', '/api/defaults')
        self.assertEqual(status, 200)
        self.defaults = json.loads(body)
        self.headers = {'Origin': self.origin, 'X-CSRF-Token': self.defaults['csrf_token']}

    def stop_server(self):
        self.server.shutdown()
        self.thread.join(timeout=5)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def start_job(self):
        from tests.test_jobs import ControlledProcess
        self.process = ControlledProcess()
        self.addCleanup(self.process.finished.set)
        with patch('web_server.subprocess.Popen', return_value=self.process):
            status, _, body = self.request('POST', '/api/jobs', json.dumps(settings()), self.headers)
        self.assertEqual(status, 202)
        self.job = json.loads(body)
        return self.job

    def finish_job(self, rows):
        from scraper_core import CSV_COLUMNS
        self.output = self.root / 'outputs' / self.job['id'] / 'results.csv'
        with self.output.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        self.process.finished.set()
        self.manager._thread.join(timeout=5)
        self.assertEqual(self.manager.get_job(self.job['id'])['status'], 'succeeded')

    def test_defaults_allowlist_and_current_initially_empty(self):
        self.assertEqual(set(self.defaults), {'settings', 'csrf_token'})
        self.assertEqual(set(self.defaults['settings']), {'olx', 'tokopedia'})
        for value in self.defaults['settings'].values():
            self.assertEqual(set(value), set(settings()))
        self.assertEqual(self.defaults['settings']['olx']['location'], 'kota-test')
        self.assertEqual(self.defaults['settings']['olx']['category'], 'motor-bekas')
        self.assertEqual(self.defaults['settings']['tokopedia']['category'], 'mobil-baru')
        self.assertIs(self.defaults['settings']['olx']['require_phone'], False)
        self.assertIs(self.defaults['settings']['tokopedia']['require_phone'], False)
        self.assertEqual(self.defaults['settings']['olx']['max_rounds'], 2)
        self.assertIsNone(self.defaults['settings']['tokopedia']['max_detail_items'])
        self.assertNotIn('never-publish', str(self.defaults))
        self.assertNotIn('private', str(self.defaults))
        self.assertEqual(json.loads(self.request('GET', '/api/jobs/current')[2]), None)

    def test_create_get_current_and_conflict_until_results_ready(self):
        job = self.start_job()
        base = '/api/jobs/' + job['id']
        for path in (base, '/api/jobs/current'):
            status, _, body = self.request('GET', path)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)['id'], job['id'])
        for path in (base + '/rows', base + '/download'):
            self.assertEqual(self.request('GET', path)[0], 409)
        self.assertEqual(self.request('POST', '/api/jobs', json.dumps(settings()), self.headers)[0], 409)

    def test_invalid_settings_and_unknown_routes(self):
        self.assertEqual(self.request('POST', '/api/jobs', json.dumps(settings(max_rounds=False)), self.headers)[0], 400)
        for path in ('/api/jobs/unknown', '/api/jobs/unknown/rows', '/api/jobs/unknown/download', '/unknown'):
            self.assertEqual(self.request('GET', path)[0], 404)
        self.assertIsNone(self.manager.current_job())

    def test_rows_paginate_strings_and_download_original_bytes(self):
        from scraper_core import CSV_COLUMNS
        self.start_job()
        self.finish_job([{'title': 'Kutip "motor",\nbaru', 'seller_phone': '+6281333334444', 'price': '05000000'},
                         {'title': '<img src=x onerror=alert(1)>', 'url': 'javascript:alert(1)'},
                         {'title': 'akhir'}])
        base = '/api/jobs/' + self.job['id']
        status, _, body = self.request('GET', base + '/rows?offset=0&limit=1')
        self.assertEqual(status, 200)
        page = json.loads(body)
        self.assertEqual(page['columns'], CSV_COLUMNS)
        self.assertEqual((page['total'], page['offset'], page['limit']), (3, 0, 1))
        self.assertEqual(page['rows'][0]['title'], 'Kutip "motor",\nbaru')
        self.assertEqual(page['rows'][0]['seller_phone'], '+6281333334444')
        self.assertEqual(page['rows'][0]['price'], '05000000')
        page = json.loads(self.request('GET', base + '/rows?offset=1&limit=2')[2])
        self.assertEqual([row['title'] for row in page['rows']], ['<img src=x onerror=alert(1)>', 'akhir'])
        self.assertEqual(json.loads(self.request('GET', base + '/rows?offset=99')[2])['rows'], [])
        status, headers, body = self.request('GET', base + '/download')
        self.assertEqual(status, 200)
        self.assertEqual(body, self.output.read_bytes())
        self.assertIn('attachment;', headers['Content-Disposition'])

    def test_empty_results_and_pagination_boundaries(self):
        self.start_job()
        self.finish_job([])
        base = '/api/jobs/' + self.job['id'] + '/rows'
        status, _, body = self.request('GET', base)
        self.assertEqual(status, 200)
        page = json.loads(body)
        self.assertEqual((page['total'], page['rows'], page['offset'], page['limit']), (0, [], 0, 50))
        self.assertEqual(self.request('GET', base + '?limit=100')[0], 200)
        for query in ('offset=-1', 'offset=x', 'offset=1.5', 'limit=0', 'limit=101', 'limit=true',
                      'limit=', 'offset=0&offset=1'):
            self.assertEqual(self.request('GET', base + '?' + query)[0], 400, query)

    def test_failed_job_never_exposes_results(self):
        self.start_job()
        self.process.code = 1
        self.process.finished.set()
        self.manager._thread.join(timeout=5)
        for suffix in ('/rows', '/download'):
            self.assertEqual(self.request('GET', '/api/jobs/' + self.job['id'] + suffix)[0], 409)

    def test_post_requires_exact_origin_and_token(self):
        for headers in ({}, {'Origin': self.origin}, {'X-CSRF-Token': self.headers['X-CSRF-Token']},
                        dict(self.headers, Origin='http://evil.example'),
                        dict(self.headers, Origin=self.origin + '/'),
                        dict(self.headers, **{'X-CSRF-Token': 'wrong'})):
            self.assertEqual(self.request('POST', '/api/jobs', json.dumps(settings()), headers)[0], 403)
        self.assertIsNone(self.manager.current_job())

    def test_foreign_host_is_rejected(self):
        for host in ('evil.example', 'localhost:' + str(self.server.server_port), '127.0.0.1:1'):
            self.assertEqual(self.request('GET', '/api/defaults', headers={'Host': host})[0], 403)

    def test_body_limit_and_malformed_json(self):
        self.assertEqual(self.request('POST', '/api/jobs', ' ' * 16385, self.headers)[0], 413)
        for body in ('{', '[]', 'null', b'\xff', '{"max_rounds":NaN}'):
            self.assertEqual(self.request('POST', '/api/jobs', body, self.headers)[0], 400)
        for length in ('-1', 'abc'):
            headers = dict(self.headers, **{'Content-Length': length})
            self.assertEqual(self.request('POST', '/api/jobs', '', headers)[0], 400)

    def test_asset_allowlist_and_path_traversal(self):
        (self.root / 'secret.txt').write_text('never-publish', encoding='utf-8')
        for path, mime in (('/', 'text/html'), ('/app.js', 'javascript'), ('/style.css', 'text/css')):
            status, headers, body = self.request('GET', path)
            self.assertEqual(status, 200)
            self.assertIn(mime, headers['Content-Type'])
        for path in ('/../secret.txt', '/%2e%2e/secret.txt', '/.env', '/scraper_core.py',
                     '/api/jobs/../../secret.txt/download', '/api/jobs/%2e%2e/download'):
            status, _, body = self.request('GET', path)
            self.assertEqual(status, 404)
            self.assertNotIn(b'never-publish', body)

    def test_security_headers_and_safe_missing_result_error(self):
        self.start_job()
        self.finish_job([])
        self.output.unlink()
        for path in ('/api/defaults', '/api/jobs/current', '/api/jobs/' + self.job['id'] + '/rows',
                     '/api/jobs/' + self.job['id'] + '/download', '/unknown', '/'):
            status, headers, body = self.request('GET', path)
            self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
            self.assertIn("default-src 'self'", headers['Content-Security-Policy'])
            self.assertNotIn('Access-Control-Allow-Origin', headers)
            if path.startswith('/api/'):
                self.assertEqual(headers['Cache-Control'], 'no-store')
            self.assertNotIn(str(self.root).encode(), body)
            self.assertNotIn(b'Traceback', body)
            if path.endswith(('/rows', '/download')):
                self.assertEqual(status, 409)

    def test_server_refuses_non_loopback_binding(self):
        from web_server import create_server
        for host in ('0.0.0.0', '192.0.2.1', 'localhost', ''):
            with self.assertRaises(ValueError):
                create_server(host, 0, self.manager)

    def test_sequential_jobs_never_publish_previous_csv_as_new_result(self):
        self.start_job()
        first_id = self.job['id']
        self.finish_job([{'title': 'hasil pertama'}])
        old_bytes = self.output.read_bytes()
        self.start_job()
        second_id = self.job['id']
        self.assertNotEqual(first_id, second_id)
        self.process.code = 1
        self.process.finished.set()
        self.manager._thread.join(timeout=5)
        for action in ('rows', 'download'):
            self.assertEqual(self.request('GET', f'/api/jobs/{second_id}/{action}')[0], 409)
        self.assertEqual(self.request('GET', f'/api/jobs/{first_id}/download')[2], old_bytes)
        self.assertEqual(json.loads(self.request('GET', '/api/jobs/current')[2])['id'], second_id)

    def test_unreadable_or_corrupted_saved_results_have_safe_conflict_response(self):
        self.start_job()
        self.finish_job([])
        base = '/api/jobs/' + self.job['id']
        with patch('pathlib.Path.open', side_effect=PermissionError('credential-secret ' + str(self.root))):
            for action in ('rows', 'download'):
                code, _, body = self.request('GET', base + '/' + action)
                self.assertEqual(code, 409)
                self.assertNotIn(b'credential-secret', body)
                self.assertNotIn(str(self.root).encode(), body)
        from scraper_core import CSV_COLUMNS
        for raw in (b'wrong,header\n', (','.join(CSV_COLUMNS) + '\nshort\n').encode(),
                    (','.join(CSV_COLUMNS) + '\n"unterminated').encode(), b'\xff\xfe'):
            self.output.write_bytes(raw)
            self.assertEqual(self.request('GET', base + '/rows')[0], 409, raw[:30])

    def test_real_worker_entrypoint_round_trip_and_failure_modes(self):
        fixture = Path(__file__).with_name('fixtures') / 'worker_fixture.py'
        def command(marketplace, random_pages):
            return [sys.executable, str(fixture), '--run-scraper', marketplace] + (['--random-pages'] if random_pages else [])
        for market, mode, expected in [('olx', 'valid', 'succeeded'), ('tokopedia', '__empty__', 'succeeded'),
                                       ('olx', '__fail__', 'failed'), ('olx', '__permission__', 'failed'),
                                       ('olx', '__missing__', 'failed'), ('olx', '__malformed__', 'failed')]:
            with self.subTest(market=market, mode=mode), patch('web_server.build_worker_command', side_effect=command):
                code, _, body = self.request('POST', '/api/jobs', json.dumps(settings(marketplace=market, keywords=mode)), self.headers)
                self.assertEqual(code, 202)
                job_id = json.loads(body)['id']
                self.manager._thread.join(timeout=20)
                final = json.loads(self.request('GET', '/api/jobs/' + job_id)[2])
                self.assertEqual(final['status'], expected)
                self.assertNotIn('fixture-secret', str(final))
                path = '/api/jobs/' + job_id
                if expected == 'failed':
                    self.assertEqual(self.request('GET', path + '/download')[0], 409)
                else:
                    page = json.loads(self.request('GET', path + '/rows')[2])
                    self.assertEqual(page['total'], 0 if mode == '__empty__' else 1)
                    if page['rows']:
                        self.assertEqual(page['rows'][0]['title'], 'Motor, "rapi"\nbaris kedua')
                        self.assertEqual(page['rows'][0]['seller_phone'], '+6281333334444')
                    output = self.root / 'outputs' / job_id / 'results.csv'
                    self.assertEqual(self.request('GET', path + '/download')[2], output.read_bytes())
