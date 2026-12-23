import importlib
import unittest
from unittest.mock import patch


# Import konfigurasi tanpa membaca .env/kredensial pengguna.
with patch('scraper_core.load_env_file'):
    TokopediaScraper = importlib.import_module('scraper_tokopedia').TokopediaScraper


class TokopediaDetailTests(unittest.TestCase):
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
