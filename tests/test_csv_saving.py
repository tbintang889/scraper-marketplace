import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from scraper_core import BaseScraper, CSV_COLUMNS, save_rows
from tests.test_scraper_core import EXPECTED_COLUMNS


class CsvSavingTests(unittest.TestCase):
    def test_primary_save_reports_actual_path(self):
        with tempfile.TemporaryDirectory() as directory:
            output = str(Path(directory) / 'results.csv')
            with redirect_stdout(io.StringIO()):
                result = save_rows([], CSV_COLUMNS, output)
            self.assertEqual(result.attrs.get('output_csv'), output)
            self.assertTrue(Path(output).is_file())

    def test_failed_primary_uses_fallback_and_reports_path(self):
        original = pd.DataFrame.to_csv
        with tempfile.TemporaryDirectory() as directory:
            output = str(Path(directory) / 'results.csv')
            fallback = str(Path(directory) / 'results_backup_123.csv')

            def write(frame, path, **kwargs):
                if str(path) == output:
                    raise PermissionError('locked')
                return original(frame, path, **kwargs)

            with patch.object(pd.DataFrame, 'to_csv', write), patch('scraper_core.time.time', return_value=123), redirect_stdout(io.StringIO()):
                result = save_rows([], CSV_COLUMNS, output)
            self.assertEqual(result.attrs.get('output_csv'), fallback)
            with open(fallback, encoding='utf-8-sig', newline='') as stream:
                self.assertEqual(next(csv.reader(stream)), EXPECTED_COLUMNS)

    def test_both_writes_failing_raise_without_success_message(self):
        log = io.StringIO()
        with patch.object(pd.DataFrame, 'to_csv', side_effect=PermissionError('locked')), redirect_stdout(log):
            with self.assertRaises(PermissionError):
                save_rows([], CSV_COLUMNS, 'results.csv')
        self.assertNotIn('Selesai!', log.getvalue())
        self.assertNotIn('Disimpan ke fallback:', log.getvalue())

    def test_disabled_fallback_does_not_write_another_file(self):
        with tempfile.TemporaryDirectory() as directory:
            output = str(Path(directory) / 'missing' / 'results.csv')
            log = io.StringIO()
            with redirect_stdout(log):
                with self.assertRaises(OSError):
                    save_rows([], CSV_COLUMNS, output, allow_fallback=False)
            self.assertEqual(list(Path(directory).rglob('*.csv')), [])
            self.assertNotIn('Fallback', log.getvalue())

    def test_empty_save_has_header_and_no_records(self):
        with tempfile.TemporaryDirectory() as directory:
            output = str(Path(directory) / 'results.csv')
            with redirect_stdout(io.StringIO()):
                result = save_rows([], CSV_COLUMNS, output)
            with open(output, encoding='utf-8-sig', newline='') as stream:
                self.assertEqual(list(csv.reader(stream)), [EXPECTED_COLUMNS])
            self.assertTrue(result.empty)

    def test_run_forwards_disabled_fallback_to_real_save(self):
        scraper = BaseScraper()
        scraper.csv_columns = CSV_COLUMNS
        scraper.allow_csv_fallback = False
        with tempfile.TemporaryDirectory() as directory:
            scraper.output_csv = str(Path(directory) / 'missing' / 'results.csv')
            with patch('scraper_core.sync_playwright'), patch('scraper_core.launch_chrome_cdp', return_value=(None, None, None)), patch('scraper_core.close_chrome_cdp'), redirect_stdout(io.StringIO()):
                with self.assertRaises(OSError):
                    scraper.run()
