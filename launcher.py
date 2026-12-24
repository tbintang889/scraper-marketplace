"""Entry point yang sama untuk dashboard dan worker source/frozen."""

import argparse
import errno
from pathlib import Path
import signal
import sys


MARKETPLACES = ('olx', 'tokopedia')


def run_dashboard() -> int:
    import app_paths
    import webbrowser
    from web_server import JobManager, create_server

    manager, server = None, None
    try:
        app_paths.ensure_writable()
        manager = JobManager()
        try:
            server = create_server('127.0.0.1', 8000, manager)
        except OSError as error:
            # Windows SO_EXCLUSIVEADDRUSE dapat melaporkan port sibuk sebagai 10013.
            if error.errno != errno.EADDRINUSE and getattr(error, 'winerror', None) != 10013:
                raise
            server = create_server('127.0.0.1', 0, manager)
        url = f'http://127.0.0.1:{server.server_port}'
        print(f'Dashboard: {url}', flush=True)
        print('Biarkan terminal terbuka. Tekan Ctrl+C untuk menghentikan aplikasi.', flush=True)
        try:
            if not webbrowser.open(url):
                print('Browser tidak terbuka otomatis; buka URL di atas secara manual.', flush=True)
        except (OSError, webbrowser.Error):
            print('Browser tidak terbuka otomatis; buka URL di atas secara manual.', flush=True)
        server.serve_forever()
        return 0
    except KeyboardInterrupt:
        print('\nMenutup dashboard dan worker milik aplikasi…', flush=True)
        return 0
    except (OSError, ValueError):
        print('Dashboard gagal dimulai. Periksa konfigurasi dan port; pindahkan aplikasi ke folder writable, bukan Program Files.', file=sys.stderr)
        return 1
    finally:
        if server is not None:
            server.server_close()
        if manager is not None:
            manager.shutdown()


def build_worker_command(marketplace: str, random_pages: bool) -> list[str]:
    if marketplace not in MARKETPLACES:
        raise ValueError('Marketplace tidak dikenal')
    command = [sys.executable]
    if not getattr(sys, 'frozen', False):
        command.append(str(Path(__file__).resolve()))
    command.extend(['--run-scraper', marketplace])
    if random_pages:
        command.append('--random-pages')
    return command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Scraper Kendaraan')
    parser.add_argument('--run-scraper', choices=MARKETPLACES)
    parser.add_argument('--random-pages', action='store_true')
    args = parser.parse_args(argv)
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    if not args.run_scraper:
        return run_dashboard()
    try:
        if args.run_scraper == 'olx':
            from scraper_olx import OlxScraper
            scraper = OlxScraper()
        else:
            from scraper_tokopedia import TokopediaScraper
            scraper = TokopediaScraper()
        scraper.run(random_pages=args.random_pages)
        return 0
    except KeyboardInterrupt:
        print('Worker dihentikan; cleanup browser dijalankan.', file=sys.stderr)
        return 130
    except Exception:
        print('Worker gagal; periksa konfigurasi, browser, dan izin penyimpanan.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
