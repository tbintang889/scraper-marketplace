"""Acceptance UI lokal (Chrome/Edge sistem), terpisah dari suite unit offline.

Run: python -m unittest tests.browser_dashboard -v
"""

import csv
import io
import json
import re
import os
from contextlib import redirect_stdout
from pathlib import Path
import runpy
import tempfile
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from scraper_core import CSV_COLUMNS
from tests.test_jobs import ControlledProcess
from web_server import JobManager, create_server


ROOT = Path(__file__).resolve().parents[1]
PHONE_LABEL = 'Hanya simpan yang memiliki nomor HP'
FIXTURE_LISTINGS = [
    {'title': 'Honda Vario 125 2018 Bekas', 'url': 'https://example.test/a', 'price': 12000000},
    {'title': 'Honda Beat Matic 2020 Bekas', 'url': 'https://example.test/b', 'price': 9000000},
    {'title': 'Yamaha NMAX 155 Bekas', 'url': 'https://example.test/c', 'price': 25000000},
]
FIXTURE_DETAILS = {
    'https://example.test/a': {'seller_id': 'seller-a', 'seller_phone': '+6281333334444'},
    'https://example.test/b': {'seller_id': 'seller-b', 'seller_phone': ''},
    'https://example.test/c': {'seller_id': 'seller-c', 'seller_phone': '+628123456789'},
}


def run_real_olx_scraper(env, rows, details, detail_urls=None):
    """Jalankan BaseScraper.run + filter nomor nyata dengan browser dipalsukan."""
    with patch.dict(os.environ, env, clear=True), \
            patch('scraper_core.load_env_file'), \
            patch('scraper_core.sync_playwright'), \
            patch('scraper_core.launch_chrome_cdp', return_value=(None, None, None)), \
            patch('scraper_core.close_chrome_cdp'), \
            patch('scraper_core.time.sleep'), redirect_stdout(io.StringIO()):
        namespace = runpy.run_path(str(ROOT / 'scraper_olx.py'))
        scraper = namespace['OlxScraper']()
        scraper.page_delay = (0, 0)
        scraper.detail_delay = (0, 0)

        def scrape_fixture(page, url, collected, seen_urls, random_pages=False):
            for row in rows:
                if row['url'] not in seen_urls:
                    seen_urls.add(row['url'])
                    collected.append(dict(row))

        def tracked_fetch(page, row, phone_by_seller=None):
            if detail_urls is not None:
                detail_urls.append(row['url'])
            return dict(details[row['url']])

        scraper.scrape_page = scrape_fixture
        scraper.fetch_detail = tracked_fetch
        scraper.run()


class BrowserProcess(ControlledProcess):
    def wait(self, timeout=None):
        # Browser retries intentionally take longer than the unit fake's 5s.
        return super().wait(60 if timeout is None else timeout)


class DashboardBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        candidates = [os.environ.get('CHROME_PATH', ''),
                      r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                      r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe']
        executable = next((p for p in candidates if p and Path(p).is_file()), None)
        if not executable:
            raise unittest.SkipTest('Chrome/Edge sistem tidak ditemukan')
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(executable_path=executable, headless=True)
        print(f'Local acceptance browser: {cls.browser.version}')

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.processes = []
        self.manager = JobManager(self.root)
        self.addCleanup(self.manager.shutdown)
        with patch('scraper_core.load_env_file'), patch.dict(os.environ, {
            'LOCATION': 'surabaya-kota_g4000216', 'CATEGORY': 'motor-bekas_c200',
            'SEARCH_KEYWORDS': '', 'MAX_PAGES': '1', 'MAX_DETAIL_ITEMS': '0',
            'TOKOPEDIA_LOCATION': 'Surabaya', 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario',
            'TOKOPEDIA_MAX_SCROLLS': '1', 'TOKOPEDIA_MAX_DETAIL_ITEMS': 'all',
        }, clear=True):
            self.server = create_server('127.0.0.1', 0, self.manager)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.popen = patch('web_server.subprocess.Popen', side_effect=self.worker)
        self.popen.start()
        self.addCleanup(self.popen.stop)
        self.context = self.browser.new_context(accept_downloads=True)
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.dialogs = []
        self.page.on('dialog', lambda dialog: (self.dialogs.append(dialog.message), dialog.dismiss()))
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.page.goto(self.url)
        self.start = self.page.locator('#start-button')
        expect(self.start).to_be_enabled()

    def worker(self, *args, **kwargs):
        process = BrowserProcess()
        process.env = kwargs.get('env', {})
        self.processes.append(process)
        self.addCleanup(process.finished.set)
        return process

    def finish_with_real_scraper(self):
        job = self.manager.current_job()
        process = self.processes[-1]
        output = self.root / 'outputs' / job['id'] / 'results.csv'
        run_real_olx_scraper(process.env, FIXTURE_LISTINGS, FIXTURE_DETAILS)
        process.code = 0
        process.finished.set()
        self.manager._thread.join(timeout=5)
        return job['id'], output

    def read_csv_rows(self, path):
        with path.open(encoding='utf-8-sig', newline='') as stream:
            return list(csv.DictReader(stream))

    def stop_server(self):
        self.server.shutdown()
        self.thread.join(timeout=5)

    def finish(self, rows=None, failed=False):
        job = self.manager.current_job()
        if not failed:
            output = self.root / 'outputs' / job['id'] / 'results.csv'
            with output.open('w', encoding='utf-8-sig', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
                writer.writeheader()
                writer.writerows(rows or [])
        self.processes[-1].code = 1 if failed else 0
        self.processes[-1].finished.set()
        self.manager._thread.join(timeout=5)
        return job['id']

    def test_form_defaults_market_switch_validation_and_mobile(self):
        expect(self.page.get_by_label('Lokasi', exact=True)).to_have_value('surabaya-kota_g4000216')
        expect(self.page.get_by_label('Halaman', exact=True)).to_have_value('1')
        expect(self.page.get_by_label('Kategori kendaraan', exact=True)).to_have_value('motor-bekas')
        self.page.get_by_label('Kategori kendaraan', exact=True).select_option('motor-baru')
        self.start.click()
        expect(self.page.locator('#category-error')).to_contain_text('Motor baru')
        expect(self.page.get_by_label('Kategori kendaraan', exact=True)).to_be_focused()
        self.assertIsNone(self.manager.current_job())
        self.page.get_by_label('Kategori kendaraan', exact=True).select_option('motor-bekas')
        self.page.get_by_label('Marketplace', exact=True).select_option('tokopedia')
        expect(self.page.get_by_label('Lokasi', exact=True)).to_have_value('Surabaya')
        expect(self.page.get_by_label('Scroll', exact=True)).to_be_visible()
        expect(self.page.get_by_label('Kategori kendaraan', exact=True)).to_be_visible()
        expect(self.page.get_by_label('Kategori kendaraan', exact=True)).to_have_value('motor-bekas')
        self.page.get_by_label('Kategori kendaraan', exact=True).select_option('motor-baru')
        expect(self.page.get_by_label('Batas detail', exact=True)).to_have_value('')
        self.page.get_by_label('Keyword', exact=True).fill('  ')
        self.start.click()
        expect(self.page.locator('#keywords-error')).to_contain_text('wajib')
        expect(self.page.get_by_label('Keyword', exact=True)).to_be_focused()
        self.assertIsNone(self.manager.current_job())
        self.page.get_by_label('Keyword', exact=True).fill('vario')
        self.page.get_by_label('Harga minimum', exact=True).fill('200')
        self.page.get_by_label('Harga maksimum', exact=True).fill('100')
        self.start.click()
        expect(self.page.locator('#max_price-error')).to_contain_text('minimum')
        self.page.set_viewport_size({'width': 390, 'height': 844})
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        self.assertTrue(self.page.locator('#job-status').get_attribute('aria-live'))
        self.page.get_by_label('Harga minimum', exact=True).focus()
        self.page.keyboard.press('Tab')
        expect(self.page.get_by_label('Harga maksimum', exact=True)).to_be_focused()

    def test_require_phone_checkbox_defaults_boolean_submit_and_locking(self):
        checkbox = self.page.get_by_label(PHONE_LABEL, exact=True)
        expect(checkbox).not_to_be_checked()
        payloads = []

        def capture(request):
            if request.method == 'POST' and request.url.endswith('/api/jobs'):
                payloads.append(request.post_data_json)

        self.page.on('request', capture)
        self.start.click()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        expect(checkbox).to_be_disabled()
        self.assertEqual(payloads[-1]['require_phone'], False)
        self.finish([{'title': 'unit bernomor', 'seller_phone': '+6281333334444'}])
        expect(self.start).to_be_enabled()
        expect(checkbox).to_be_enabled()
        checkbox.check()
        expect(checkbox).to_be_checked()
        self.start.click()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        expect(checkbox).to_be_disabled()
        self.assertEqual(payloads[-1]['require_phone'], True)
        self.finish([])
        expect(self.start).to_be_enabled()
        expect(checkbox).to_be_enabled()

    def test_require_phone_defaults_are_boolean_when_switching_marketplace(self):
        def override_defaults(route):
            data = route.fetch().json()
            data['settings']['olx']['require_phone'] = True
            data['settings']['tokopedia']['require_phone'] = False
            data['settings']['olx']['random_pages'] = True
            route.fulfill(status=200, content_type='application/json', body=json.dumps(data))

        self.page.route('**/api/defaults', override_defaults)
        self.page.reload()
        expect(self.start).to_be_enabled()
        checkbox = self.page.get_by_label(PHONE_LABEL, exact=True)
        random_pages = self.page.get_by_label('Acak halaman / jumlah scroll', exact=True)
        expect(checkbox).to_be_checked()
        expect(random_pages).to_be_checked()
        self.page.get_by_label('Marketplace', exact=True).select_option('tokopedia')
        expect(checkbox).not_to_be_checked()
        expect(random_pages).not_to_be_checked()
        self.page.get_by_label('Marketplace', exact=True).select_option('olx')
        expect(checkbox).to_be_checked()
        expect(random_pages).to_be_checked()

    def test_require_phone_filter_changes_table_and_download_from_real_scraper(self):
        self.page.get_by_label('Batas detail', exact=True).fill('2')
        detail_urls = []

        def finish_job():
            expect(self.page.locator('#job-status')).to_contain_text('berjalan')
            process = self.processes[-1]
            self.assertEqual(process.env['MAX_DETAIL_ITEMS'], '2')
            job = self.manager.current_job()
            output = self.root / 'outputs' / job['id'] / 'results.csv'
            run_real_olx_scraper(process.env, FIXTURE_LISTINGS, FIXTURE_DETAILS, detail_urls)
            process.code = 0
            process.finished.set()
            self.manager._thread.join(timeout=5)
            return job['id'], output

        # Filter off: real run keeps all rows, including listings without a phone.
        self.start.click()
        job_id, output = finish_job()
        self.assertEqual(detail_urls, ['https://example.test/a', 'https://example.test/b'])
        rows = self.read_csv_rows(output)
        self.assertEqual([row['title'] for row in rows], [item['title'] for item in FIXTURE_LISTINGS])
        self.assertEqual([row['seller_phone'] for row in rows], ['+6281333334444', '', ''])
        expect(self.page.locator('#job-status')).to_contain_text('Selesai', timeout=10000)
        expect(self.page.locator('#results-body tr')).to_have_count(3)
        expect(self.page.locator('#results-body')).to_contain_text('Honda Beat Matic 2020 Bekas')
        with self.page.expect_download() as download:
            self.page.get_by_role('link', name='Unduh CSV', exact=True).click()
        self.assertEqual(Path(download.value.path()).read_bytes(), output.read_bytes())

        # Filter on: same listings and detail limit, real pipeline filters before save.
        detail_urls.clear()
        self.page.get_by_label(PHONE_LABEL, exact=True).check()
        self.start.click()
        job_id, output = finish_job()
        self.assertEqual(detail_urls, ['https://example.test/a', 'https://example.test/b'])
        rows = self.read_csv_rows(output)
        self.assertEqual([row['title'] for row in rows], ['Honda Vario 125 2018 Bekas'])
        self.assertEqual(rows[0]['seller_phone'], '+6281333334444')
        expect(self.page.locator('#job-status')).to_contain_text('Selesai', timeout=10000)
        expect(self.page.locator('#results-body tr')).to_have_count(1)
        expect(self.page.locator('#results-body')).to_contain_text('Honda Vario 125 2018 Bekas')
        expect(self.page.locator('#results-body')).not_to_contain_text('Honda Beat Matic 2020 Bekas')
        with self.page.expect_download() as download:
            self.page.get_by_role('link', name='Unduh CSV', exact=True).click()
        self.assertEqual(Path(download.value.path()).read_bytes(), output.read_bytes())

    def test_require_phone_with_zero_detail_limit_warns_and_keeps_empty_download(self):
        self.start.click()
        self.finish([{'title': 'hasil lama'}])
        expect(self.page.locator('#results-body')).to_contain_text('hasil lama', timeout=10000)
        self.page.get_by_label(PHONE_LABEL, exact=True).check()
        warning = self.page.locator('#require-phone-warning')
        expect(warning).to_be_visible()
        expect(warning).to_contain_text('Batas detail 0')
        expect(warning).to_contain_text('tidak ditambah')
        self.start.click()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        process = self.processes[-1]
        self.assertEqual(process.env['REQUIRE_PHONE'], '1')
        self.assertEqual(process.env['MAX_DETAIL_ITEMS'], '0')
        job_id, output = self.finish_with_real_scraper()
        expect(self.page.locator('#job-status')).to_contain_text('Selesai', timeout=10000)
        self.assertEqual(self.read_csv_rows(output), [])
        with output.open(encoding='utf-8-sig', newline='') as stream:
            self.assertEqual(next(csv.reader(stream)), CSV_COLUMNS)
        expect(self.page.locator('#results-note')).to_contain_text('Tidak ada hasil')
        expect(self.page.locator('#results-body')).not_to_contain_text('hasil lama')
        expect(self.page.locator('#table-wrap')).to_be_hidden()
        with self.page.expect_download() as download:
            self.page.get_by_role('link', name='Unduh CSV', exact=True).click()
        downloaded = Path(download.value.path()).read_bytes()
        self.assertEqual(downloaded, output.read_bytes())
        with io.StringIO(downloaded.decode('utf-8-sig')) as stream:
            reader = csv.reader(stream)
            self.assertEqual(next(reader), CSV_COLUMNS)
            self.assertEqual(list(reader), [])

    def test_completes_without_reload_after_delayed_status_response(self):
        pending = []
        self.page.route(re.compile(r'/api/jobs/[0-9a-f]{32}$'), lambda route: pending.append(route))
        self.start.click()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        self.page.wait_for_timeout(2200)
        self.assertEqual(len(pending), 1)
        self.finish([{'title': 'unit lokal'}])
        # The delayed GET still sees running; the next poll must fetch terminal state.
        pending.pop().fulfill(json={**self.manager.current_job(), 'status': 'running'})
        self.page.unroute(re.compile(r'/api/jobs/[0-9a-f]{32}$'))
        expect(self.page.locator('#job-status')).to_contain_text('Selesai', timeout=10000)
        expect(self.page.locator('#results-body')).to_contain_text('unit lokal')
        expect(self.page.locator('#download-link')).to_be_visible()
        expect(self.start).to_be_enabled()

    def test_status_recovers_from_one_network_failure_without_resubmitting(self):
        calls = []

        def status_route(route):
            calls.append(route.request.url)
            if len(calls) == 1:
                route.abort('connectionfailed')
            else:
                route.continue_()

        self.page.route(re.compile(r'/api/jobs/[0-9a-f]{32}$'), status_route)
        self.start.click()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        self.finish([{'title': 'pulih otomatis'}])
        expect(self.page.locator('#results-body')).to_contain_text('pulih otomatis', timeout=12000)
        self.assertEqual(len(self.processes), 1)

    def test_polling_works_without_abortsignal_timeout(self):
        self.start.click()
        self.page.evaluate('AbortSignal.timeout = undefined')
        self.finish([{'title': 'browser kompatibel'}])
        expect(self.page.locator('#job-status')).to_contain_text('Selesai', timeout=10000)
        expect(self.page.locator('#results-body')).to_contain_text('browser kompatibel')
        expect(self.start).to_be_enabled()

    def test_loading_disables_duplicate_submit_and_stops_at_success(self):
        pending = []
        self.page.route('**/api/jobs', lambda route: pending.append(route))
        self.start.click()
        expect(self.start).to_have_text('Memulai…')
        expect(self.start).to_be_disabled()
        expect(self.page.locator('#loading-indicator')).to_be_visible()
        expect(self.page.locator('#settings-form')).to_have_attribute('aria-busy', 'true')
        self.page.locator('#settings-form').dispatch_event('submit')
        self.assertEqual(len(pending), 1)
        pending.pop().continue_()
        expect(self.start).to_have_text('Sedang scraping…')
        self.assertEqual(len(self.processes), 1)
        self.finish([])
        expect(self.start).to_have_text('Mulai scraping', timeout=10000)
        expect(self.page.locator('#loading-indicator')).to_be_hidden()
        expect(self.page.locator('#settings-form')).to_have_attribute('aria-busy', 'false')
        self.page.emulate_media(reduced_motion='reduce')
        self.assertEqual(self.page.locator('#loading-indicator').evaluate(
            'el => getComputedStyle(el).animationName'), 'none')

    def test_three_network_failures_stop_polling_and_manual_get_recovers(self):
        calls = []
        self.page.route(re.compile(r'/api/jobs/[0-9a-f]{32}$'),
                        lambda route: (calls.append(route.request.url), route.abort()))
        self.start.click()
        expect(self.page.locator('#retry-button')).to_be_visible(timeout=12000)
        self.assertEqual(len(calls), 3)
        expect(self.page.locator('#loading-indicator')).to_be_hidden()
        self.page.wait_for_timeout(2300)
        self.assertEqual(len(calls), 3)
        self.page.unroute(re.compile(r'/api/jobs/[0-9a-f]{32}$'))
        self.finish([{'title': 'recovery GET'}])
        self.page.locator('#retry-button').click()
        expect(self.page.locator('#results-body')).to_contain_text('recovery GET')
        self.assertEqual(len(self.processes), 1)

    def test_successful_poll_resets_failure_count(self):
        calls = []

        def status_route(route):
            calls.append(route.request.url)
            if len(calls) in (1, 2, 4, 5):
                route.abort()
            elif len(calls) == 3:
                route.continue_()
            else:
                self.finish([{'title': 'counter reset'}])
                route.continue_()

        self.page.route(re.compile(r'/api/jobs/[0-9a-f]{32}$'), status_route)
        self.start.click()
        expect(self.page.locator('#results-body')).to_contain_text('counter reset', timeout=20000)
        self.assertEqual(len(calls), 6)
        self.page.wait_for_timeout(2300)
        self.assertEqual(len(calls), 6)

    def test_http_and_invalid_status_stop_without_retry(self):
        for response in ({'status': 403, 'json': {'error': 'Tidak diizinkan'}},
                         {'status': 200, 'body': 'not json'},
                         {'status': 200, 'json': {'status': 'unknown'}},
                         {'status': 200, 'body': 'null'}):
            with self.subTest(response=response):
                self.page.reload()
                expect(self.start).to_be_enabled()
                calls = []
                self.page.route(re.compile(r'/api/jobs/[0-9a-f]{32}$'),
                                lambda route: (calls.append(1), route.fulfill(**response)))
                self.start.click()
                expect(self.page.locator('#retry-button')).to_be_visible(timeout=6000)
                expect(self.page.locator('#loading-indicator')).to_be_hidden()
                self.page.wait_for_timeout(2300)
                self.assertEqual(len(calls), 1)
                self.finish(failed=True)
                self.page.unroute(re.compile(r'/api/jobs/[0-9a-f]{32}$'))

    def test_status_timeout_is_aborted_and_retried_without_post(self):
        self.page.add_init_script('''
            const original = window.setTimeout;
            window.setTimeout = (fn, ms, ...args) => original(fn, ms === 15000 ? 150 : ms, ...args);
        ''')
        self.page.reload()
        expect(self.start).to_be_enabled()
        pending = []

        def status_route(route):
            pending.append(route)
            if len(pending) > 1:
                route.continue_()

        self.page.route(re.compile(r'/api/jobs/[0-9a-f]{32}$'), status_route)
        self.start.click()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        self.finish([{'title': 'timeout pulih'}])
        expect(self.page.locator('#results-body')).to_contain_text('timeout pulih', timeout=10000)
        self.assertEqual(len(pending), 2)
        self.assertEqual(len(self.processes), 1)

    def test_old_status_response_cannot_replace_reconnected_terminal_job(self):
        pending = []
        self.page.route(re.compile(r'/api/jobs/[0-9a-f]{32}$'), lambda route: pending.append(route))
        self.start.click()
        self.page.wait_for_timeout(2200)
        self.assertEqual(len(pending), 1)
        old = self.manager.current_job()
        self.finish([{'title': 'terminal terbaru'}])
        # Simulate a reconnect while an older GET remains in flight.
        self.page.locator('#retry-button').dispatch_event('click')
        expect(self.page.locator('#results-body')).to_contain_text('terminal terbaru')
        pending.pop().fulfill(json=old)
        self.page.wait_for_timeout(2300)
        expect(self.page.locator('#job-status')).to_contain_text('Selesai')
        expect(self.page.locator('#results-body')).to_contain_text('terminal terbaru')
        self.assertEqual(len(pending), 0)

    def test_submit_refresh_safe_render_pagination_and_original_download(self):
        self.start.click()
        expect(self.start).to_be_disabled()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        self.page.reload()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        expect(self.start).to_be_disabled()
        rows = [{'title': '<img src=x onerror=alert(1)>', 'price': '15000000',
                 'seller_phone': '+6281333334444', 'url': 'javascript:alert(1)'}]
        rows += [{'title': f'Motor {n}', 'url': 'https://www.olx.co.id/item/test'} for n in range(50)]
        job_id = self.finish(rows)
        expect(self.page.locator('#results-body tr')).to_have_count(50, timeout=10000)
        expect(self.page.locator('#results-body tr').first).to_contain_text('<img src=x onerror=alert(1)>')
        expect(self.page.locator('#results-body tr').first).to_contain_text('+6281333334444')
        expect(self.page.locator('#results-body tr').first).to_contain_text('15.000.000')
        self.assertEqual(self.page.locator('#results-body img').count(), 0)
        self.assertEqual(self.page.locator('#results-body tr').first.locator('a').count(), 0)
        self.assertEqual(self.dialogs, [])
        link = self.page.locator('#results-body a').first
        self.assertEqual(link.get_attribute('href'), 'https://www.olx.co.id/item/test')
        self.assertEqual(set(link.get_attribute('rel').split()), {'noopener', 'noreferrer'})
        self.page.get_by_role('button', name='Berikutnya', exact=True).click()
        expect(self.page.locator('#results-body tr')).to_have_count(1)
        expect(self.page.locator('#results-body')).to_contain_text('Motor 49')
        with self.page.expect_download() as download:
            self.page.get_by_role('link', name='Unduh CSV', exact=True).click()
        self.assertEqual(Path(download.value.path()).read_bytes(),
                         (self.root / 'outputs' / job_id / 'results.csv').read_bytes())
        self.page.set_viewport_size({'width': 390, 'height': 844})
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth <= innerWidth'))

    def test_two_tabs_conflict_empty_and_failure_clear_old_results(self):
        second = self.context.new_page()
        second.goto(self.url)
        other_start = second.locator('#start-button')
        expect(other_start).to_be_enabled()
        self.start.click()
        expect(self.page.locator('#job-status')).to_contain_text('berjalan')
        other_start.click()
        expect(second.locator('#job-status')).to_contain_text('berjalan')
        expect(other_start).to_be_disabled()
        self.assertEqual(len(self.processes), 1)
        self.finish([])
        expect(self.page.locator('#results-note')).to_contain_text('Tidak ada hasil', timeout=10000)
        expect(self.start).to_be_enabled()
        self.start.click()
        expect(self.page.get_by_role('link', name='Unduh CSV', exact=True)).to_be_hidden()
        self.finish([{'title': 'hasil lama'}])
        expect(self.page.locator('#results-body')).to_contain_text('hasil lama', timeout=10000)
        self.start.click()
        expect(self.page.locator('#results-body')).not_to_contain_text('hasil lama')
        self.finish(failed=True)
        expect(self.page.locator('#job-status')).to_contain_text('gagal', timeout=10000)
        expect(self.page.locator('#loading-indicator')).to_be_hidden()
        expect(self.page.get_by_role('link', name='Unduh CSV', exact=True)).to_be_hidden()
        expect(self.page.locator('#results-body tr')).to_have_count(0)

    def test_network_loss_hides_results_and_retry_recovers_current_job(self):
        self.start.click()
        self.finish([{'title': 'tersimpan'}])
        expect(self.page.locator('#results-body')).to_contain_text('tersimpan', timeout=10000)
        self.context.set_offline(True)
        self.start.click()
        expect(self.page.locator('#job-status')).to_contain_text('Koneksi')
        expect(self.start).to_be_disabled()
        expect(self.page.locator('#results-body tr')).to_have_count(0)
        expect(self.page.get_by_role('link', name='Unduh CSV', exact=True)).to_be_hidden()
        self.context.set_offline(False)
        self.page.get_by_role('button', name='Coba hubungkan lagi', exact=True).click()
        expect(self.page.locator('#results-body')).to_contain_text('tersimpan')
        self.assertEqual(len(self.processes), 1)
