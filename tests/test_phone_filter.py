import csv
import io
import os
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scraper_core import CSV_COLUMNS, filter_rows_by_phone


ROOT = Path(__file__).resolve().parents[1]
LOCATION = 'surabaya-kota_g4000216'


def configured_scraper(marketplace, settings):
    with patch.dict(os.environ, settings, clear=True), patch('scraper_core.load_env_file'):
        namespace = runpy.run_path(str(ROOT / f'scraper_{marketplace}.py'))
    return namespace['OlxScraper' if marketplace == 'olx' else 'TokopediaScraper']()


class PhoneFilterTests(unittest.TestCase):
    def test_disabled_filter_preserves_rows(self):
        rows = [{'title': 'Tanpa detail', 'seller_phone': ''},
                {'title': 'Dengan nomor', 'seller_phone': '0813-3333-4444'}]
        result = filter_rows_by_phone(rows, False)
        self.assertEqual(result, rows)

    def test_enabled_filter_accepts_any_valid_phone_and_preserves_values(self):
        accepted = [
            '+6281333334444', '0813-3333-4444', 'WA 0813-3333-4444',
            '+6281333334444, +628123456789', 'nomor salah 123, 0813 3333 4444',
        ]
        for index, value in enumerate(accepted):
            with self.subTest(value=value):
                rows = [{'title': f'unit {index}', 'seller_phone': value}]
                filtered = filter_rows_by_phone(rows, True)
                self.assertEqual(filtered, rows)
                self.assertEqual(filtered[0]['seller_phone'], value)

    def test_enabled_filter_rejects_missing_invalid_and_too_short_phones(self):
        rejected = [None, '', '   ', 'tidak ada nomor', '0813', '0813-3333',
                    '12345', 'Rp 8.500.000', '+6281']
        for value in rejected:
            with self.subTest(value=value):
                self.assertEqual(filter_rows_by_phone([{'seller_phone': value}], True), [])

    def test_enabled_filter_does_not_mutate_input_rows(self):
        rows = [{'seller_phone': '0813-3333-4444'}, {'seller_phone': ''}]
        filtered = filter_rows_by_phone(rows, True)
        self.assertEqual(filtered, [{'seller_phone': '0813-3333-4444'}])
        self.assertEqual(rows, [{'seller_phone': '0813-3333-4444'}, {'seller_phone': ''}])


class PhoneFilterRunTests(unittest.TestCase):
    def test_run_filters_after_price_detail_limit_and_before_save(self):
        fixture_rows = [
            {'title': 'Honda Vario 125 2018 Bekas', 'url': 'https://example.test/a', 'price': 12000000},
            {'title': 'Honda Beat Matic 2020 Bekas', 'url': 'https://example.test/b', 'price': 9000000},
            {'title': 'Yamaha NMAX 155 Bekas', 'url': 'https://example.test/c', 'price': 25000000},
        ]
        for market, env in [
            ('olx', {'LOCATION': LOCATION, 'CATEGORY': 'motor-bekas', 'REQUIRE_PHONE': '1'}),
            ('tokopedia', {'TOKOPEDIA_CATEGORY': 'motor-bekas', 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario',
                           'TOKOPEDIA_REQUIRE_PHONE': '1'}),
        ]:
            with self.subTest(market=market), tempfile.TemporaryDirectory() as directory:
                scraper = configured_scraper(market, env)
                output = Path(directory) / 'results.csv'
                scraper.output_csv = str(output)
                scraper.min_price = 10000000
                scraper.max_price = 20000000
                scraper.max_detail_items = 1
                scraper.require_phone = True
                scraper.page_delay = (0, 0)
                detail_urls = []

                def scrape_fixture(page, url, rows, seen_urls, random_pages=False):
                    for row in fixture_rows:
                        if row['url'] not in seen_urls:
                            seen_urls.add(row['url'])
                            rows.append(dict(row))

                def fake_detail(page, row, phone_by_seller=None):
                    detail_urls.append(row['url'])
                    return {'seller_phone': '+6281333334444' if row['url'].endswith('/a') else ''}

                scraper.scrape_page = scrape_fixture
                scraper.fetch_detail = fake_detail
                with patch('scraper_core.sync_playwright'), \
                        patch('scraper_core.launch_chrome_cdp', return_value=(None, None, None)), \
                        patch('scraper_core.close_chrome_cdp'), \
                        patch('scraper_core.time.sleep'), redirect_stdout(io.StringIO()):
                    result = scraper.run()
                with output.open(encoding='utf-8-sig', newline='') as stream:
                    saved = list(csv.DictReader(stream))
                self.assertEqual(detail_urls, ['https://example.test/a'])
                self.assertEqual(scraper.max_detail_items, 1)
                self.assertEqual([row['title'] for row in saved], ['Honda Vario 125 2018 Bekas'])
                self.assertEqual(result['title'].tolist(), ['Honda Vario 125 2018 Bekas'])

    def test_run_with_zero_detail_limit_filters_to_empty_csv_with_header(self):
        scraper = configured_scraper('olx', {
            'LOCATION': LOCATION, 'CATEGORY': 'motor-bekas', 'SEARCH_KEYWORDS': '',
        })
        scraper.max_detail_items = 0
        scraper.require_phone = True
        scraper.page_delay = (0, 0)

        def scrape_fixture(page, url, rows, seen_urls, random_pages=False):
            rows.append({'title': 'Honda Vario 125 2018 Bekas',
                         'url': 'https://example.test/a', 'price': 12000000})

        scraper.scrape_page = scrape_fixture
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'results.csv'
            scraper.output_csv = str(output)
            with patch('scraper_core.sync_playwright'), \
                    patch('scraper_core.launch_chrome_cdp', return_value=(None, None, None)), \
                    patch('scraper_core.close_chrome_cdp'), \
                    patch('scraper_core.time.sleep'), redirect_stdout(io.StringIO()):
                result = scraper.run()
            with output.open(encoding='utf-8-sig', newline='') as stream:
                reader = csv.reader(stream)
                self.assertEqual(next(reader), CSV_COLUMNS)
                self.assertEqual(list(reader), [])
            self.assertEqual(len(result), 0)

    def test_run_closes_browser_when_save_fails(self):
        scraper = configured_scraper('olx', {
            'LOCATION': LOCATION, 'CATEGORY': 'motor-bekas', 'SEARCH_KEYWORDS': '',
            'REQUIRE_PHONE': '1',
        })
        scraper.output_csv = 'unused.csv'
        scraper.max_detail_items = 0
        scraper.page_delay = (0, 0)
        scraper.scrape_page = lambda page, url, rows, seen_urls, random_pages=False: rows.append({
            'title': 'Honda Vario 125 2018 Bekas', 'url': 'https://example.test/a', 'price': 12000000,
        })
        with patch('scraper_core.sync_playwright'), \
                patch('scraper_core.launch_chrome_cdp', return_value=(None, None, None)), \
                patch('scraper_core.close_chrome_cdp') as close, \
                patch('scraper_core.time.sleep'), \
                patch('scraper_core.save_rows', side_effect=OSError('disk penuh')), \
                redirect_stdout(io.StringIO()):
            with self.assertRaises(OSError):
                scraper.run()
        close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
