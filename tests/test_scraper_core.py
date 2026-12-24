import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from scraper_core import CSV_COLUMNS, save_rows


EXPECTED_COLUMNS = [
    'source', 'title', 'price', 'year', 'location', 'posted_at', 'url', 'image_url',
    'category_id', 'brand', 'model', 'transmission', 'mileage', 'body_type',
    'engine_capacity', 'documents', 'ownership_status', 'seller_type', 'seller_id',
    'seller_name', 'seller_profile_url', 'seller_phone', 'seller_email',
    'seller_verified', 'seller_bio', 'seller_about', 'seller_address',
]


class CsvSchemaTests(unittest.TestCase):
    def test_csv_schema_has_27_columns_without_description(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'results.csv'
            with redirect_stdout(io.StringIO()):
                save_rows([], CSV_COLUMNS, str(output))
            with output.open(encoding='utf-8-sig', newline='') as stream:
                self.assertEqual(next(csv.reader(stream)), EXPECTED_COLUMNS)

    def test_csv_round_trip_preserves_punctuation_and_phone(self):
        row = {
            'url': 'https://example.com/item/1', 'price': 5000000,
            'title': 'Motor, "bagus"\nsiap pakai',
            'seller_address': 'Jalan A, "Blok B"\nSurabaya',
            'seller_phone': '+6281333334444',
            'description': 'Tidak boleh diekspor',
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'results.csv'
            with redirect_stdout(io.StringIO()):
                save_rows([row], CSV_COLUMNS, str(output))
            with output.open(encoding='utf-8-sig', newline='') as stream:
                saved = list(csv.DictReader(stream))
            self.assertEqual(len(saved), 1)
            for field in ('title', 'seller_address', 'seller_phone'):
                self.assertEqual(saved[0][field], row[field])
            self.assertNotIn('description', saved[0])
