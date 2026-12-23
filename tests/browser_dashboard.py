"""Acceptance UI lokal (Chrome/Edge sistem), terpisah dari suite unit offline.

Run: python -m unittest tests.browser_dashboard -v
"""

import csv
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from scraper_core import CSV_COLUMNS
from tests.test_jobs import ControlledProcess
from web_server import JobManager, create_server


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
        self.start = self.page.get_by_role('button', name='Mulai scraping', exact=True)
        expect(self.start).to_be_enabled()

    def worker(self, *args, **kwargs):
        process = ControlledProcess()
        self.processes.append(process)
        self.addCleanup(process.finished.set)
        return process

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
        self.page.get_by_label('Marketplace', exact=True).select_option('tokopedia')
        expect(self.page.get_by_label('Lokasi', exact=True)).to_have_value('Surabaya')
        expect(self.page.get_by_label('Scroll', exact=True)).to_be_visible()
        expect(self.page.get_by_label('Kategori OLX', exact=True)).to_be_hidden()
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
        other_start = second.get_by_role('button', name='Mulai scraping', exact=True)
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
