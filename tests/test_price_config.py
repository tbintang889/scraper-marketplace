import os
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def configured_scraper(marketplace, settings):
    with patch.dict(os.environ, settings, clear=True), patch('scraper_core.load_env_file'):
        namespace = runpy.run_path(str(ROOT / f'scraper_{marketplace}.py'))
    return namespace['OlxScraper' if marketplace == 'olx' else 'TokopediaScraper']()


class PriceConfigTests(unittest.TestCase):
    def test_empty_prices_and_default_fallback(self):
        for market, prefix in [('olx', ''), ('tokopedia', 'TOKOPEDIA_')]:
            for settings in ({}, {prefix + 'MIN_PRICE': ' ', prefix + 'MAX_PRICE': ''}):
                with self.subTest(market=market, settings=settings):
                    scraper = configured_scraper(market, settings)
                    self.assertIsNone(scraper.min_price)
                    self.assertIsNone(scraper.max_price)
                    self.assertTrue(scraper.allow_csv_fallback)

    def test_marketplace_specific_prices_and_explicit_fallback(self):
        for market, prefix in [('olx', ''), ('tokopedia', 'TOKOPEDIA_')]:
            for flag, expected in [('0', False), ('1', True)]:
                with self.subTest(market=market, flag=flag):
                    scraper = configured_scraper(market, {
                        'MIN_PRICE': '1', 'MAX_PRICE': '2',
                        prefix + 'MIN_PRICE': ' 5000000 ', prefix + 'MAX_PRICE': '15000000',
                        'CSV_ALLOW_FALLBACK': flag,
                    })
                    self.assertEqual((scraper.min_price, scraper.max_price), (5000000, 15000000))
                    self.assertIs(scraper.allow_csv_fallback, expected)

    def test_invalid_price_environment_rejected(self):
        for market, prefix in [('olx', ''), ('tokopedia', 'TOKOPEDIA_')]:
            for field in ('MIN_PRICE', 'MAX_PRICE'):
                for raw in ('all', 'none', '-1', '1.5', 'True', '5_000', '5,000'):
                    with self.subTest(market=market, field=field, raw=raw):
                        with self.assertRaises(ValueError):
                            configured_scraper(market, {prefix + field: raw})

    def test_invalid_fallback_environment_rejected(self):
        for market in ('olx', 'tokopedia'):
            for raw in ('', 'true', '2', 'yes'):
                with self.subTest(market=market, raw=raw):
                    with self.assertRaises(ValueError):
                        configured_scraper(market, {'CSV_ALLOW_FALLBACK': raw})

    def test_require_phone_default_and_explicit_flags(self):
        for market, prefix in [('olx', ''), ('tokopedia', 'TOKOPEDIA_')]:
            with self.subTest(market=market, raw='missing'):
                self.assertIs(configured_scraper(market, {}).require_phone, False)
            for raw, expected in [('0', False), ('1', True)]:
                with self.subTest(market=market, raw=raw):
                    scraper = configured_scraper(market, {prefix + 'REQUIRE_PHONE': raw})
                    self.assertIs(scraper.require_phone, expected)

    def test_invalid_require_phone_environment_rejected(self):
        for market, prefix in [('olx', ''), ('tokopedia', 'TOKOPEDIA_')]:
            for raw in ('', 'true', 'false', '2', 'yes'):
                with self.subTest(market=market, raw=raw):
                    with self.assertRaises(ValueError):
                        configured_scraper(market, {prefix + 'REQUIRE_PHONE': raw})
