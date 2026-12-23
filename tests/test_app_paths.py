import contextlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scraper_core import CSV_COLUMNS, load_env_file, save_rows
from tests.test_price_config import configured_scraper


class AppPathTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('app_paths'), 'Path source/frozen belum dipusatkan')

    def test_source_and_frozen_keep_assets_separate_from_data(self):
        import app_paths
        root = Path(__file__).resolve().parents[1]
        with patch.object(sys, 'frozen', False, create=True):
            self.assertEqual(app_paths.data_dir(), root)
            self.assertEqual(app_paths.asset_dir(), root)
        with tempfile.TemporaryDirectory(prefix='aplikasi ruang é ') as directory:
            data = Path(directory)
            bundle = data / '_internal'
            with patch.object(sys, 'frozen', True, create=True), \
                    patch.object(sys, 'executable', str(data / 'ScraperKendaraan.exe')), \
                    patch.object(sys, '_MEIPASS', str(bundle), create=True):
                self.assertEqual(app_paths.data_dir(), data.resolve())
                self.assertEqual(app_paths.asset_dir(), bundle.resolve())

    def test_env_reads_data_directory_without_overriding_environment(self):
        import app_paths
        with tempfile.TemporaryDirectory(prefix='data é ') as directory:
            root = Path(directory)
            (root / '.env').write_text('TEST_NEW="nilai baru"\nTEST_KEEP=file\n', encoding='utf-8')
            with patch.object(app_paths, 'data_dir', return_value=root), \
                    patch.dict(os.environ, {'TEST_KEEP': 'environment'}, clear=True):
                load_env_file()
                self.assertEqual(os.environ['TEST_NEW'], 'nilai baru')
                self.assertEqual(os.environ['TEST_KEEP'], 'environment')

    def test_marketplace_profiles_and_relative_csv_use_data_directory(self):
        import app_paths
        with tempfile.TemporaryDirectory(prefix='data é ') as directory, tempfile.TemporaryDirectory() as foreign:
            root = Path(directory)
            with patch.object(app_paths, 'data_dir', return_value=root):
                for market in ('olx', 'tokopedia'):
                    self.assertEqual(Path(configured_scraper(market, {}).profile_dir), root / (market + '_profile'))
                old_cwd = Path.cwd()
                try:
                    os.chdir(foreign)
                    with contextlib.redirect_stdout(io.StringIO()):
                        frame = save_rows([], CSV_COLUMNS, 'relative.csv')
                finally:
                    os.chdir(old_cwd)
            self.assertEqual(Path(frame.attrs['output_csv']), root / 'relative.csv')
            self.assertTrue((root / 'relative.csv').is_file())
            self.assertFalse((Path(foreign) / 'relative.csv').exists())

    def test_manager_default_root_uses_data_directory(self):
        import app_paths
        from web_server import JobManager
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(app_paths, 'data_dir', return_value=Path(directory)):
                self.assertEqual(JobManager().root, Path(directory).resolve())

    def test_writable_probe_leaves_no_files_and_has_safe_failure(self):
        import app_paths
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            keep = root / 'keep.txt'
            keep.write_text('data pengguna', encoding='utf-8')
            with patch.object(app_paths, 'data_dir', return_value=root):
                app_paths.ensure_writable()
                self.assertEqual(list(root.iterdir()), [keep])
            with patch.object(app_paths, 'data_dir', return_value=keep):
                with self.assertRaisesRegex(OSError, 'writable'):
                    app_paths.ensure_writable()
            self.assertEqual(keep.read_text(encoding='utf-8'), 'data pengguna')
