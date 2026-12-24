"""Validasi pengaturan dan pengelola worker dashboard lokal."""

import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import threading
from urllib.parse import parse_qs, urlsplit
import uuid

import scraper_core
import app_paths
from launcher import build_worker_command
from scraper_core import CSV_COLUMNS, validate_price_range


FIELDS = {
    'marketplace', 'keywords', 'location', 'category', 'max_rounds',
    'max_detail_items', 'min_price', 'max_price', 'random_pages', 'require_phone',
}
REQUIRED_FIELDS = FIELDS - {'require_phone'}
CATEGORY_CODES = ('motor-bekas', 'mobil-bekas', 'mobil-baru', 'motor-baru')
OLX_LEGACY_CATEGORIES = {
    'motor-bekas_c200': 'motor-bekas',
    'mobil-bekas_c198': 'mobil-bekas',
    'mobil-baru_c197': 'mobil-baru',
}


def validate_settings(payload: dict) -> dict:
    if not isinstance(payload, dict) or not REQUIRED_FIELDS <= set(payload) <= FIELDS:
        raise ValueError('Field pengaturan tidak lengkap atau tidak dikenal')
    result = payload.copy()
    result.setdefault('require_phone', False)
    for name in ('marketplace', 'keywords', 'location', 'category'):
        value = result[name]
        if not isinstance(value, str) or len(value) > 2000 or '\x00' in value:
            raise ValueError(f'{name} harus teks maksimal 2000 karakter tanpa NUL')
        result[name] = value.strip()
    if result['marketplace'] not in ('olx', 'tokopedia'):
        raise ValueError('Marketplace tidak dikenal')
    if not result['location']:
        raise ValueError('Lokasi wajib diisi')
    if not result['category']:
        raise ValueError('Kategori kendaraan wajib diisi')
    if result['category'] not in CATEGORY_CODES:
        raise ValueError('Kategori kendaraan tidak dikenal')
    if result['marketplace'] == 'olx' and result['category'] == 'motor-baru':
        raise ValueError('Motor baru belum tersedia di OLX')
    if result['marketplace'] == 'tokopedia' and not any(k.strip() for k in result['keywords'].split(',')):
        raise ValueError('Keyword Tokopedia wajib diisi')
    if type(result['max_rounds']) is not int or result['max_rounds'] < 1:
        raise ValueError('Jumlah halaman/scroll harus integer minimal 1')
    limit = result['max_detail_items']
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError('Batas detail harus integer nonnegatif atau kosong')
    if type(result['random_pages']) is not bool:
        raise ValueError('Opsi acak harus boolean')
    if type(result['require_phone']) is not bool:
        raise ValueError('Opsi nomor wajib harus boolean')
    validate_price_range(result['min_price'], result['max_price'])
    return result


def build_scraper_env(settings: dict, output_csv: Path) -> dict[str, str]:
    settings = validate_settings(settings)
    env = os.environ.copy()
    prefix = '' if settings['marketplace'] == 'olx' else 'TOKOPEDIA_'
    values = {
        'SEARCH_KEYWORDS': settings['keywords'], 'LOCATION': settings['location'],
        'CATEGORY': settings['category'],
        'OUTPUT_CSV': str(output_csv),
        'MIN_PRICE': '' if settings['min_price'] is None else str(settings['min_price']),
        'MAX_PRICE': '' if settings['max_price'] is None else str(settings['max_price']),
        'MAX_DETAIL_ITEMS': 'all' if settings['max_detail_items'] is None else str(settings['max_detail_items']),
        'REQUIRE_PHONE': '1' if settings['require_phone'] else '0',
    }
    values['MAX_PAGES' if not prefix else 'MAX_SCROLLS'] = str(settings['max_rounds'])
    env.update({prefix + key: value for key, value in values.items()})
    env['CSV_ALLOW_FALLBACK'] = '0'
    return env


class JobManager:
    def __init__(self, root: Path | None = None):
        self.root = (root or app_paths.data_dir()).resolve()
        self._lock = threading.Lock()
        self._jobs = {}
        self._current = None
        self._process = None
        self._thread = None
        self._closed = False

    def start_job(self, settings: dict) -> dict:
        settings = validate_settings(settings)
        with self._lock:
            if self._closed or (self._current and self._jobs[self._current]['status'] == 'running'):
                raise RuntimeError('Scraper sedang berjalan atau aplikasi sudah ditutup')
            job_id = uuid.uuid4().hex
            job = {'id': job_id, 'status': 'running', 'message': 'Scraping sedang berjalan'}
            self._jobs[job_id] = job
            self._current = job_id
            output = self.root / 'outputs' / job_id / 'results.csv'
            try:
                output.parent.mkdir(parents=True, exist_ok=False)
                process = subprocess.Popen(
                    build_worker_command(settings['marketplace'], settings['random_pages']),
                    env=build_scraper_env(settings, output), cwd=str(self.root), shell=False,
                    **({'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {}),
                )
            except OSError:
                job.update(status='failed', message='Tidak dapat memulai worker atau membuat file hasil')
                return job.copy()
            self._process = process
            self._thread = threading.Thread(target=self._monitor, args=(job_id, process, output), daemon=True)
            self._thread.start()
            return job.copy()

    def _monitor(self, job_id, process, output):
        try:
            if process.wait() != 0:
                raise ValueError('Worker gagal')
            with output.open(encoding='utf-8-sig', newline='') as stream:
                reader = csv.reader(stream, strict=True)
                if next(reader, None) != CSV_COLUMNS:
                    raise ValueError('Header CSV tidak sesuai')
                count = 0
                for row in reader:
                    if len(row) != len(CSV_COLUMNS):
                        raise ValueError('Jumlah field CSV tidak sesuai')
                    count += 1
            update = dict(status='succeeded', row_count=count, message='Hasil berhasil disimpan')
        except (OSError, ValueError, csv.Error):
            update = dict(status='failed', message='Worker gagal atau file hasil tidak valid')
        with self._lock:
            self._jobs[job_id].update(update)

    def get_job(self, job_id: str) -> dict:
        with self._lock:
            return self._jobs[job_id].copy()

    def current_job(self) -> dict | None:
        with self._lock:
            return self._jobs[self._current].copy() if self._current else None

    def result_path(self, job_id: str) -> Path:
        job = self.get_job(job_id)
        if job['status'] != 'succeeded':
            raise RuntimeError('Hasil belum tersedia')
        return self.root / 'outputs' / job['id'] / 'results.csv'

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            process, thread = self._process, self._thread
        if process is not None and process.poll() is None:
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT if os.name == 'nt' else signal.SIGINT)
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                if os.name == 'nt' and process.poll() is None:
                    try:
                        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True, timeout=10)
                    except (OSError, subprocess.TimeoutExpired):
                        print('Tidak dapat menutup process tree worker; periksa proses aplikasi di Task Manager.')
            if process.poll() is None:
                process.terminate()
        if thread is not None:
            thread.join(timeout=15)


def dashboard_defaults() -> dict:
    scraper_core.load_env_file()
    raw_olx = os.environ.get('CATEGORY', '').strip()
    if raw_olx in CATEGORY_CODES and raw_olx != 'motor-baru':
        olx_category = raw_olx
    else:
        olx_category = OLX_LEGACY_CATEGORIES.get(raw_olx, 'motor-bekas')
    raw_tokopedia = os.environ.get('TOKOPEDIA_CATEGORY', '').strip()
    tokopedia_category = raw_tokopedia if raw_tokopedia in CATEGORY_CODES else 'motor-bekas'
    defaults = {}
    for market, prefix in (('olx', ''), ('tokopedia', 'TOKOPEDIA_')):
        defaults[market] = {
            'marketplace': market,
            'keywords': os.environ.get(prefix + 'SEARCH_KEYWORDS', ''),
            'location': os.environ.get(prefix + 'LOCATION',
                                       'surabaya-kota_g4000216' if market == 'olx' else 'Surabaya'),
            'category': olx_category if market == 'olx' else tokopedia_category,
            'max_rounds': scraper_core.env_int(prefix + ('MAX_PAGES' if market == 'olx' else 'MAX_SCROLLS'), 3),
            'max_detail_items': scraper_core.env_optional_int(prefix + 'MAX_DETAIL_ITEMS', 10),
            'min_price': scraper_core.env_price(prefix + 'MIN_PRICE'),
            'max_price': scraper_core.env_price(prefix + 'MAX_PRICE'),
            'random_pages': False,
            'require_phone': scraper_core.env_bool(prefix + 'REQUIRE_PHONE', False),
        }
    return defaults


def create_server(host: str, port: int, manager: JobManager) -> ThreadingHTTPServer:
    if host != '127.0.0.1':
        raise ValueError('Server hanya boleh memakai 127.0.0.1')
    defaults = dashboard_defaults()
    token = secrets.token_urlsafe(32)
    assets = app_paths.asset_dir() / 'web'
    asset_routes = {'/': ('index.html', 'text/html; charset=utf-8'),
                    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                    '/style.css': ('style.css', 'text/css; charset=utf-8')}

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, format, *args):
            # Request pengguna tidak perlu masuk log; log worker tetap di terminal.
            pass

        def reply(self, status, body, content_type='application/json; charset=utf-8', **headers):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=True).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy',
                             "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header('Connection', 'close')
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.close_connection = True
            self.wfile.write(body)

        def send_error(self, code, message=None, explain=None):
            self.reply(code, {'error': 'Request tidak dapat diproses'})

        def valid_host(self):
            expected = f'127.0.0.1:{self.server.server_port}'
            if self.headers.get_all('Host', []) != [expected]:
                self.reply(403, {'error': 'Host tidak diizinkan'})
                return False
            return True

        def do_GET(self):
            if not self.valid_host():
                return
            try:
                self.get_route()
            except KeyError:
                self.reply(404, {'error': 'Halaman atau job tidak ditemukan'})
            except (RuntimeError, OSError, UnicodeError, csv.Error):
                self.reply(409, {'error': 'Hasil belum tersedia atau tidak dapat dibaca'})
            except ValueError:
                self.reply(400, {'error': 'Parameter tidak valid'})

        def get_route(self):
            url = urlsplit(self.path)
            if url.scheme or url.netloc:
                raise KeyError
            path = url.path
            if path == '/api/defaults':
                self.reply(200, {'settings': defaults, 'csrf_token': token})
            elif path == '/api/jobs/current':
                self.reply(200, manager.current_job())
            elif path in asset_routes:
                filename, mime = asset_routes[path]
                try:
                    body = (assets / filename).read_bytes()
                except FileNotFoundError:
                    raise KeyError from None
                self.reply(200, body, mime)
            else:
                match = re.fullmatch(r'/api/jobs/([0-9a-f]{32})(?:/(rows|download))?', path)
                if match is None:
                    raise KeyError
                job_id, action = match.groups()
                if action is None:
                    self.reply(200, manager.get_job(job_id))
                else:
                    output = manager.result_path(job_id)
                    if action == 'download':
                        self.reply(200, output.read_bytes(), 'text/csv; charset=utf-8',
                                   **{'Content-Disposition': 'attachment; filename="results.csv"'})
                    else:
                        self.rows(output, url.query)

        def rows(self, output, query):
            params = parse_qs(query, keep_blank_values=True)
            if set(params) - {'offset', 'limit'} or any(len(v) != 1 for v in params.values()):
                raise ValueError
            offset, limit = params.get('offset', ['0'])[0], params.get('limit', ['50'])[0]
            if not re.fullmatch(r'[0-9]+', offset) or not re.fullmatch(r'[0-9]+', limit):
                raise ValueError
            offset, limit = int(offset), int(limit)
            if not 1 <= limit <= 100:
                raise ValueError
            page, total = [], 0
            with output.open(encoding='utf-8-sig', newline='') as stream:
                reader = csv.DictReader(stream, strict=True)
                if reader.fieldnames != CSV_COLUMNS:
                    raise RuntimeError
                for row in reader:
                    if None in row or any(value is None for value in row.values()):
                        raise RuntimeError
                    if offset <= total < offset + limit:
                        page.append(row)
                    total += 1
            self.reply(200, dict(columns=CSV_COLUMNS, rows=page, total=total, offset=offset, limit=limit))

        def do_POST(self):
            if not self.valid_host():
                return
            origin = f'http://127.0.0.1:{self.server.server_port}'
            tokens = self.headers.get_all('X-CSRF-Token', [])
            if (self.headers.get_all('Origin', []) != [origin] or len(tokens) != 1
                    or not secrets.compare_digest(tokens[0].encode('utf-8'), token.encode('utf-8'))):
                self.reply(403, {'error': 'Origin atau token tidak diizinkan'})
                return
            if self.path != '/api/jobs':
                self.reply(404, {'error': 'Endpoint tidak ditemukan'})
                return
            lengths = self.headers.get_all('Content-Length', [])
            if (len(lengths) != 1 or not re.fullmatch(r'[0-9]+', lengths[0])
                    or 'Transfer-Encoding' in self.headers):
                self.reply(400, {'error': 'Ukuran request tidak valid'})
                return
            try:
                size = int(lengths[0])
            except ValueError:
                size = 16385
            if size > 16384:
                self.reply(413, {'error': 'Request terlalu besar'})
                return
            try:
                body = self.rfile.read(size)
                if len(body) != size:
                    raise ValueError
                payload = json.loads(body.decode('utf-8'))
                job = manager.start_job(payload)
            except (ValueError, UnicodeError, RecursionError, TimeoutError):
                self.reply(400, {'error': 'JSON atau pengaturan tidak valid'})
            except RuntimeError:
                self.reply(409, {'error': 'Scraper sedang berjalan atau aplikasi sudah ditutup'})
            else:
                self.reply(202, job)

    return ThreadingHTTPServer((host, port), Handler)
