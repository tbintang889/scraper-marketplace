"""Worker subprocess offline: entry point aplikasi nyata, scraper pengganti."""

from pathlib import Path
import os
import sys
import subprocess
import threading
import types
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from launcher import main
from scraper_core import CSV_COLUMNS, save_rows


class FixtureScraper:
    def run(self, random_pages=False):
        prefix = 'TOKOPEDIA_' if sys.argv[2] == 'tokopedia' else ''
        mode = os.environ[prefix + 'SEARCH_KEYWORDS']
        output = os.environ[prefix + 'OUTPUT_CSV']
        if mode == '__wait__':
            child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])
            try:
                Path(output).with_name('worker.pid').write_text(str(os.getpid()), encoding='ascii')
                Path(output).with_name('child.pid').write_text(str(child.pid), encoding='ascii')
                threading.Event().wait()
            finally:
                child.terminate()
                child.wait(timeout=5)
            return
        if mode == '__fail__':
            raise OSError('fixture-secret-must-not-reach-API')
        if mode == '__missing__':
            return
        if mode == '__malformed__':
            Path(output).write_text('wrong,header\n', encoding='utf-8')
            return
        rows = [] if mode == '__empty__' else [{
            'url': 'https://example.com/item/fixture', 'title': 'Motor, "rapi"\nbaris kedua',
            'price': 5000000, 'seller_phone': '+6281333334444',
        }]
        if mode == '__permission__':
            with patch('pandas.DataFrame.to_csv', side_effect=PermissionError('fixture permission denied')):
                save_rows(rows, CSV_COLUMNS, output, allow_fallback=False)
        else:
            save_rows(rows, CSV_COLUMNS, output, allow_fallback=False)


for marketplace, class_name in [('olx', 'OlxScraper'), ('tokopedia', 'TokopediaScraper')]:
    module = types.ModuleType('scraper_' + marketplace)
    setattr(module, class_name, FixtureScraper)
    sys.modules[module.__name__] = module

raise SystemExit(main())
