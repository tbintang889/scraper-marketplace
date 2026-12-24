"""Tes ekstraksi JS detail OLX pada fixture lokal dengan Chrome/Edge sistem.

Run: python -m unittest tests.browser_olx_details -v
"""

import importlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright


# Import konfigurasi tanpa membaca .env/kredensial pengguna.
with patch.dict(os.environ, {}, clear=True), patch('scraper_core.load_env_file'):
    OlxScraper = importlib.import_module('scraper_olx').OlxScraper


def app_state(ads, users):
    return {'states': {
        'items': {'elements': ads},
        'users': {'elements': users},
    }}


def html_with_state(state):
    return ('<!doctype html><html><body><script>'
            f'window.__APP = {json.dumps(state)};'
            '</script></body></html>')


class OlxDetailFixtureTests(unittest.TestCase):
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
        self.context = self.browser.new_context()
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()

    def goto_fixture(self, filename, state=None):
        path = Path(self.temp.name) / filename
        html = ('<!doctype html><html><body>tanpa state</body></html>'
                if state is None else html_with_state(state))
        path.write_text(html, encoding='utf-8')
        self.page.goto(path.as_uri())

    def test_active_ad_is_url_matched_not_first(self):
        ads = {
            '222': {'id': 222, 'user_id': 200, 'category_id': 201,
                    'parameters': [{'key': 'make', 'value_name': 'Yamaha'}]},
            '111': {'id': 111, 'user_id': 100, 'category_id': 200,
                    'parameters': [{'key': 'make', 'value_name': 'Honda'}]},
        }
        users = {
            '100': {'id': 100, 'name': 'Penjual Aktif', 'verification_status': 'verified'},
            '200': {'id': 200, 'name': 'Penjual Lain'},
        }
        self.goto_fixture('honda-vario-iid-111.html', app_state(ads, users))
        detail = OlxScraper().extract_detail(self.page)
        self.assertEqual(detail['seller_id'], '100')
        self.assertEqual(detail['seller_name'], 'Penjual Aktif')
        self.assertEqual(detail['seller_profile_url'], 'https://www.olx.co.id/profile/100')
        self.assertEqual(detail['brand'], 'Honda')
        self.assertEqual(detail['category_id'], 200)

    def test_empty_user_falls_back_to_ad_user_id(self):
        ads = {'111': {'id': 111, 'user_id': 100, 'category_id': 200}}
        self.goto_fixture('item-iid-111.html', app_state(ads, {}))
        detail = OlxScraper().extract_detail(self.page)
        self.assertEqual(detail['seller_id'], '100')
        self.assertEqual(detail['seller_profile_url'], 'https://www.olx.co.id/profile/100')
        self.assertEqual(detail['seller_name'], '')

    def test_url_without_matching_ad_returns_empty(self):
        ads = {'222': {'id': 222, 'user_id': 200, 'category_id': 201}}
        users = {'200': {'id': 200, 'name': 'Penjual Lain'}}
        self.goto_fixture('item-iid-111.html', app_state(ads, users))
        self.assertEqual(OlxScraper().extract_detail(self.page), {})

    def test_missing_state_returns_empty(self):
        self.goto_fixture('item-iid-111.html', None)
        self.assertEqual(OlxScraper().extract_detail(self.page), {})
