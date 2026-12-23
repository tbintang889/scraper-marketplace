import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import scraper_core as core


class PriceFilterTests(unittest.TestCase):
    def test_inclusive_bounds_and_missing_prices(self):
        rows = [{'price': price} for price in (None, 0, 4999999, 5000000, 15000000, 15000001)]
        cases = [
            (None, None, [None, 0, 4999999, 5000000, 15000000, 15000001]),
            (5000000, None, [5000000, 15000000, 15000001]),
            (None, 5000000, [0, 4999999, 5000000]),
            (5000000, 15000000, [5000000, 15000000]),
            (0, 0, [0]),
        ]
        for low, high, expected in cases:
            with self.subTest(low=low, high=high):
                result = core.filter_rows_by_price(rows, low, high)
                self.assertEqual([row['price'] for row in result], expected)

    def test_invalid_range_rejected(self):
        for low, high in [(-1, None), (None, -1), (True, None), (None, False),
                          (1.5, None), (None, 1.0), ('5', None), (10, 5)]:
            with self.subTest(low=low, high=high):
                with self.assertRaises(ValueError):
                    core.validate_price_range(low, high)

    def test_invalid_range_fails_before_browser_start(self):
        scraper = core.BaseScraper()
        scraper.min_price, scraper.max_price = 10, 5
        with patch('scraper_core.sync_playwright', side_effect=AssertionError('browser started')):
            with self.assertRaises(ValueError):
                scraper.run()

    def test_run_filters_all_urls_before_detail_limit(self):
        class FixtureScraper(core.BaseScraper):
            urls = ['main']
            min_price = 5000000
            max_price = 15000000
            max_detail_items = 1
            csv_columns = ['url', 'price', 'seller_name']
            detail_fields = ['seller_name']

            def search_urls(self):
                return ['keyword']

            def scrape_page(self, page, url, rows, seen_urls, random_pages=False):
                if url == 'main':
                    rows.extend([{'url': 'cheap', 'price': 1}, {'url': 'match', 'price': 5000000}])
                else:
                    rows.append({'url': 'keyword-match', 'price': 15000000})

            def fetch_detail(self, page, row, phone_by_seller=None):
                self.visited.append(row['url'])
                return {'seller_name': 'Seller'}

        scraper = FixtureScraper()
        scraper.visited = []
        with tempfile.TemporaryDirectory() as directory:
            scraper.output_csv = str(Path(directory) / 'results.csv')
            with patch('scraper_core.sync_playwright'), patch('scraper_core.launch_chrome_cdp', return_value=(None, None, None)), patch('scraper_core.close_chrome_cdp'), patch('scraper_core.time.sleep'), redirect_stdout(io.StringIO()):
                result = scraper.run()
        self.assertEqual(result['url'].tolist(), ['match', 'keyword-match'])
        self.assertEqual(scraper.visited, ['match'])
        self.assertEqual(result['seller_name'].tolist(), ['Seller', ''])
