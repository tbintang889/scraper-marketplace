import csv
import io
import json
import os
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scraper_core import CSV_COLUMNS


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = json.loads(
    (Path(__file__).with_name('fixtures') / 'vehicle_categories' / 'cases.json')
    .read_text(encoding='utf-8')
)
LOCATION = 'surabaya-kota_g4000216'


def configured_scraper(marketplace, settings):
    with patch.dict(os.environ, settings, clear=True), patch('scraper_core.load_env_file'):
        namespace = runpy.run_path(str(ROOT / f'scraper_{marketplace}.py'))
    return namespace['OlxScraper' if marketplace == 'olx' else 'TokopediaScraper']()


class FakePage:
    def __init__(self, final_url):
        self.final_url = final_url
        self.url = 'about:blank'

    def goto(self, url, **kwargs):
        self.url = self.final_url

    def title(self):
        return 'ok'

    def inner_text(self, *args, **kwargs):
        return ''


class ScriptedPage(FakePage):
    def __init__(self, final_url, replies):
        super().__init__(final_url)
        self.replies = list(replies)

    def evaluate(self, script, *args):
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return reply(self, script, *args) if callable(reply) else reply


class CategoryUrlTests(unittest.TestCase):
    def test_olx_official_categories_location_and_keyword_stay_on_urls(self):
        for code, meta in FIXTURES['olx_categories'].items():
            with self.subTest(code=code):
                scraper = configured_scraper('olx', {
                    'LOCATION': LOCATION, 'CATEGORY': code, 'SEARCH_KEYWORDS': 'vario',
                })
                self.assertEqual(len(scraper.urls), 1)
                self.assertIn(f'/{LOCATION}/{meta["slug"]}', scraper.urls[0])
                keyword_urls = scraper.search_urls()
                self.assertEqual(len(keyword_urls), 1)
                parts = urlsplit(keyword_urls[0])
                self.assertIn(f'/{LOCATION}/{meta["slug"]}', parts.path)
                self.assertEqual(parse_qs(parts.query)['q'], ['vario'])

                legacy = configured_scraper('olx', {
                    'LOCATION': LOCATION, 'CATEGORY': meta['slug'], 'SEARCH_KEYWORDS': 'vario',
                })
                self.assertEqual(legacy.urls, scraper.urls)
                self.assertEqual(legacy.search_urls(), keyword_urls)

    def test_olx_default_is_motor_bekas_and_unsupported_values_fail_before_browser(self):
        scraper = configured_scraper('olx', {})
        self.assertIn('/motor-bekas_c200', scraper.urls[0])
        for raw in ('motor-baru', 'motor-baru_c199', 'motor_c87', 'semua', 'unknown'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    configured_scraper('olx', {'CATEGORY': raw})

    def test_tokopedia_official_category_condition_keyword_and_fcity_preserved(self):
        for code, meta in FIXTURES['tokopedia_categories'].items():
            with self.subTest(code=code):
                scraper = configured_scraper('tokopedia', {
                    'TOKOPEDIA_CATEGORY': code, 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario,beat',
                })
                urls = scraper.urls
                self.assertEqual(len(urls), 2)
                scraper.fcity = '252'
                for keyword, url in zip(('vario', 'beat'), urls):
                    parts = urlsplit(url)
                    self.assertEqual(parts.path, meta['path'])
                    query = parse_qs(parts.query)
                    self.assertEqual(query['q'], [keyword])
                    self.assertEqual(query['condition'], [meta['condition']])
                    filtered = urlsplit(scraper._with_fcity(url))
                    self.assertEqual(filtered.path, meta['path'])
                    filtered_query = parse_qs(filtered.query)
                    self.assertEqual(filtered_query['q'], [keyword])
                    self.assertEqual(filtered_query['condition'], [meta['condition']])
                    self.assertEqual(filtered_query['fcity'], ['252'])

    def test_tokopedia_default_and_unsupported_category_fail_before_browser(self):
        scraper = configured_scraper('tokopedia', {'TOKOPEDIA_SEARCH_KEYWORDS': 'vario'})
        parts = urlsplit(scraper.urls[0])
        self.assertEqual(parts.path, '/p/otomotif/sepeda-motor-bekas')
        self.assertEqual(parse_qs(parts.query)['condition'], ['2'])
        for raw in ('semua', 'motor-baru_c199', 'unknown', 'motor'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    configured_scraper('tokopedia', {'TOKOPEDIA_CATEGORY': raw})


class UnitRelevanceTests(unittest.TestCase):
    def test_fixture_cases_filter_by_vehicle_type_condition_and_accessory_evidence(self):
        for case in FIXTURES['cases']:
            for market in ('olx', 'tokopedia'):
                if market == 'olx' and case['category'] == 'motor-baru':
                    continue
                with self.subTest(market=market, title=case['title'], category=case['category']):
                    env = ({'LOCATION': LOCATION, 'CATEGORY': case['category']}
                           if market == 'olx'
                           else {'TOKOPEDIA_CATEGORY': case['category'], 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario'})
                    scraper = configured_scraper(market, env)
                    rows = [{'title': case['title'], 'url': 'https://example.test/item/1'}]
                    filtered = scraper.filter_rows_by_unit(rows)
                    self.assertEqual(bool(filtered), case['accept'])

    def test_run_filters_accessories_before_save_for_both_marketplaces(self):
        fixture_rows = [
            {'title': 'Honda Vario 125 2018 Bekas', 'url': 'https://example.test/unit', 'price': 12000000},
            {'title': 'Ban Vario 125 Tubeless', 'url': 'https://example.test/ban', 'price': 250000},
            {'title': 'Vario bekas bonus helm, ban baru', 'url': 'https://example.test/bonus', 'price': 11000000},
            {'title': 'Sparepart Vario 125', 'url': 'https://example.test/sparepart', 'price': 100000},
        ]
        for market, env in [
            ('olx', {'LOCATION': LOCATION, 'CATEGORY': 'motor-bekas', 'SEARCH_KEYWORDS': ''}),
            ('tokopedia', {'TOKOPEDIA_CATEGORY': 'motor-bekas', 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario'}),
        ]:
            with self.subTest(market=market), tempfile.TemporaryDirectory() as directory:
                scraper = configured_scraper(market, env)
                output = Path(directory) / 'results.csv'
                scraper.output_csv = str(output)
                scraper.max_detail_items = 0
                scraper.page_delay = (0, 0)

                def scrape_fixture(page, url, rows, seen_urls, random_pages=False):
                    for row in fixture_rows:
                        if row['url'] not in seen_urls:
                            seen_urls.add(row['url'])
                            rows.append(dict(row))

                scraper.scrape_page = scrape_fixture
                with patch('scraper_core.sync_playwright'), \
                        patch('scraper_core.launch_chrome_cdp', return_value=(None, None, None)), \
                        patch('scraper_core.close_chrome_cdp'), \
                        patch('scraper_core.time.sleep'), redirect_stdout(io.StringIO()):
                    result = scraper.run()
                with output.open(encoding='utf-8-sig', newline='') as stream:
                    saved = list(csv.DictReader(stream))
                with output.open(encoding='utf-8-sig', newline='') as stream:
                    self.assertEqual(next(csv.reader(stream)), CSV_COLUMNS)
                titles = [row['title'] for row in saved]
                self.assertEqual(titles, ['Honda Vario 125 2018 Bekas', 'Vario bekas bonus helm, ban baru'])
                self.assertEqual(result['title'].tolist(), titles)


class CategoryScopeSafetyTests(unittest.TestCase):
    def setUp(self):
        self.patches = [
            patch('scraper_core.is_blocked', return_value=False),
            patch('scraper_core.time.sleep'),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_olx_open_page_rejects_redirect_outside_category(self):
        scraper = configured_scraper('olx', {'LOCATION': LOCATION, 'CATEGORY': 'motor-bekas'})
        scraper.page_delay = (0, 0)
        valid = 'https://www.olx.co.id/surabaya-kota_g4000216/motor-bekas_c200/q-vario'
        self.assertTrue(scraper.open_page(FakePage(valid), valid))
        generic = 'https://www.olx.co.id/surabaya-kota_g4000216'
        with self.assertRaises(RuntimeError):
            scraper.open_page(FakePage(generic), valid)

    def test_tokopedia_open_page_rejects_generic_search_or_missing_condition(self):
        scraper = configured_scraper('tokopedia', {
            'TOKOPEDIA_CATEGORY': 'motor-bekas', 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario',
        })
        scraper.page_delay = (0, 0)
        valid = scraper.urls[0]
        self.assertTrue(scraper.open_page(FakePage(valid), valid))
        for generic in (
            'https://www.tokopedia.com/search?st=product&q=vario&condition=2',
            'https://www.tokopedia.com/p/otomotif/sepeda-motor-bekas?st=product&q=vario',
            'https://www.tokopedia.com/p/otomotif/mobil-bekas?st=product&q=vario&condition=2',
        ):
            with self.subTest(url=generic):
                with self.assertRaises(RuntimeError):
                    scraper.open_page(FakePage(generic), valid)

    def test_tokopedia_location_filter_cannot_drop_category_or_condition(self):
        scraper = configured_scraper('tokopedia', {
            'TOKOPEDIA_CATEGORY': 'motor-bekas', 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario',
            'TOKOPEDIA_LOCATION': 'Surabaya',
        })
        scraper.page_delay = (0, 0)
        valid = scraper.urls[0]
        page = FakePage(valid)

        def drop_category(target):
            target.url = 'https://www.tokopedia.com/search?st=product&q=vario&fcity=252'

        scraper._apply_location_filter = drop_category
        with self.assertRaises(RuntimeError):
            scraper.scrape_page(page, valid, [], set())

    def test_tokopedia_location_filter_waits_for_delayed_modal_and_sets_fcity(self):
        scraper = configured_scraper('tokopedia', {
            'TOKOPEDIA_CATEGORY': 'motor-bekas', 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario',
            'TOKOPEDIA_LOCATION': 'Surabaya',
        })
        valid = scraper.urls[0]

        def submit(page, script, *args):
            page.url = valid + '&fcity=252'
            return True

        page = ScriptedPage(valid, [True, False, True, submit])
        scraper._apply_location_filter(page)
        self.assertEqual(scraper.fcity, '252')

    def test_tokopedia_location_filter_failure_raises_instead_of_unfiltered_scrape(self):
        scraper = configured_scraper('tokopedia', {
            'TOKOPEDIA_CATEGORY': 'motor-bekas', 'TOKOPEDIA_SEARCH_KEYWORDS': 'vario',
            'TOKOPEDIA_LOCATION': 'Surabaya',
        })
        valid = scraper.urls[0]
        scenarios = {
            'missing filter UI': [False],
            'location absent': [True, False],
            'apply button absent': [True, True, False],
            'fcity absent from URL': [True, True, True],
        }
        for name, replies in scenarios.items():
            with self.subTest(name=name):
                page = ScriptedPage(valid, replies)
                with self.assertRaises(RuntimeError):
                    scraper._apply_location_filter(page)


if __name__ == '__main__':
    unittest.main()
