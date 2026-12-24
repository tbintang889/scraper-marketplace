import importlib
import os
import unittest
from unittest.mock import patch


# Import konfigurasi tanpa membaca .env/kredensial pengguna.
with patch('scraper_core.load_env_file'):
    TokopediaScraper = importlib.import_module('scraper_tokopedia').TokopediaScraper

with patch.dict(os.environ, {}, clear=True), patch('scraper_core.load_env_file'):
    OlxScraper = importlib.import_module('scraper_olx').OlxScraper


class OlxContactTests(unittest.TestCase):
    def setUp(self):
        self.scraper = OlxScraper()
        self.scraper.email = ''
        self.scraper.password = ''

    def test_saved_session_without_credentials_attempts_normal_reveal(self):
        page = object()
        detail = {'seller_id': '123', 'seller_phone': '', 'seller_email': '', 'seller_about': ''}
        with patch('scraper_olx.fetch_seller_contact', return_value={}) as api, \
                patch('scraper_olx.reveal_phone', return_value='+628123456789') as reveal:
            self.scraper.enrich_contact(page, detail, {})
        api.assert_called_once_with(page, '123')
        reveal.assert_called_once_with(page)
        self.assertEqual(detail['seller_phone'], '+628123456789')

    def test_existing_phone_not_overwritten_by_empty_api_or_reveal(self):
        page = object()
        detail = {'seller_id': '123', 'seller_phone': '+62811111111',
                  'seller_email': 'lama@example.test', 'seller_about': 'lama'}
        with patch('scraper_olx.fetch_seller_contact',
                   return_value={'phone': '', 'email': '', 'about': ''}), \
                patch('scraper_olx.reveal_phone', return_value='+62899999999') as reveal:
            self.scraper.enrich_contact(page, detail, {})
        self.assertEqual(detail['seller_phone'], '+62811111111')
        self.assertEqual(detail['seller_email'], 'lama@example.test')
        self.assertEqual(detail['seller_about'], 'lama')
        reveal.assert_not_called()

    def test_api_phone_used_and_cache_takes_priority(self):
        page = object()
        detail = {'seller_id': '123', 'seller_phone': '', 'seller_email': '', 'seller_about': ''}
        with patch('scraper_olx.fetch_seller_contact',
                   return_value={'phone': '+62822222222'}), \
                patch('scraper_olx.reveal_phone') as reveal:
            self.scraper.enrich_contact(page, detail, {})
        self.assertEqual(detail['seller_phone'], '+62822222222')
        reveal.assert_not_called()

        detail2 = {'seller_id': '123', 'seller_phone': '', 'seller_email': '', 'seller_about': ''}
        with patch('scraper_olx.fetch_seller_contact', return_value={'phone': ''}), \
                patch('scraper_olx.reveal_phone') as reveal:
            self.scraper.enrich_contact(page, detail2, {'123': '+62833333333'})
        self.assertEqual(detail2['seller_phone'], '+62833333333')
        reveal.assert_not_called()

    def test_empty_seller_id_does_not_use_cross_seller_cache(self):
        page = object()
        detail = {'seller_id': '', 'seller_phone': '', 'seller_email': '', 'seller_about': ''}
        cache = {'': '+62899999999'}
        with patch('scraper_olx.fetch_seller_contact', return_value={}), \
                patch('scraper_olx.reveal_phone', return_value=''):
            self.scraper.enrich_contact(page, detail, cache)
        self.assertEqual(detail['seller_phone'], '')
        self.assertEqual(cache, {'': '+62899999999'})

    def test_failed_api_and_reveal_do_not_invent_phone(self):
        page = object()
        detail = {'seller_id': '123', 'seller_phone': '', 'seller_email': '', 'seller_about': ''}
        with patch('scraper_olx.fetch_seller_contact', return_value={}), \
                patch('scraper_olx.reveal_phone', return_value=''):
            self.scraper.enrich_contact(page, detail, {})
        self.assertEqual(detail['seller_phone'], '')


class TokopediaListingTests(unittest.TestCase):
    class FakeImage:
        def count(self):
            return 0

    class FakeItem:
        def __init__(self, lines):
            self.lines = lines
            self.image = TokopediaListingTests.FakeImage()

        def get_attribute(self, name):
            return '/toko/produk?extParam=abc'

        def inner_text(self):
            return '\n'.join(self.lines)

        def locator(self, selector):
            class Locator:
                first = self.image
            return Locator()

    def test_listing_reads_location_then_seller_name_from_current_card_text(self):
        scraper = TokopediaScraper()
        row = scraper.parse_listing_item(self.FakeItem([
            'Honda Vario 125 2018 Bekas', 'Rp12.500.000', 'Surabaya', 'Toko Motor',
        ]))
        self.assertEqual(row['title'], 'Honda Vario 125 2018 Bekas')
        self.assertEqual(row['location'], 'Surabaya')
        self.assertEqual(row['seller_name'], 'Toko Motor')
        self.assertEqual(row['url'], 'https://www.tokopedia.com/toko/produk')

    def test_filtered_listing_without_city_line_uses_configured_location(self):
        scraper = TokopediaScraper()
        scraper.location = 'Surabaya'
        row = scraper.parse_listing_item(self.FakeItem([
            'Honda Vario 125 2018 Bekas', 'Rp12.500.000', 'Toko Motor',
        ]))
        self.assertEqual(row['location'], 'Surabaya')
        self.assertEqual(row['seller_name'], 'Toko Motor')

    def test_tokopedia_phone_survives_description_removal(self):
        class ProductPage:
            def evaluate(self, script):
                if 'btnPDPSeeMore' in script:
                    return None
                return {
                    'product_name': 'Honda Vario',
                    'description': 'Deskripsi Produk\nWA 0813-3333-4444',
                    'category': 'Motor', 'condition': 'Bekas',
                    'seller_name': 'Toko Motor', 'seller_id': 'toko-motor',
                }

        with patch('scraper_tokopedia.time.sleep'):
            detail = TokopediaScraper().extract_detail(ProductPage())
        self.assertEqual(detail['seller_phone'], '+6281333334444')
        self.assertEqual(detail['seller_name'], 'Toko Motor')
        self.assertNotIn('description', detail)
