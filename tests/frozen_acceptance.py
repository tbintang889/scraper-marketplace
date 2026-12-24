"""Smoke ZIP/EXE di mesin developer, BUKAN acceptance komputer tanpa Python.

python -m tests.frozen_acceptance [--live]
--live mengakses satu halaman OLX + satu ronde Tokopedia, tanpa login/profil asli.
Artefak ekstraksi/log/hasil dipertahankan di temp opencode untuk pemeriksaan.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import http.client
import io
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit
import zipfile

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--archive', default=str(ROOT / 'dist' / 'ScraperKendaraan-windows-x64.zip'))
    args = parser.parse_args()
    archive = Path(args.archive).resolve()
    temp_root = Path(os.environ['LOCALAPPDATA']) / 'Temp' / 'opencode'
    temp_root.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix='Frozen acceptance ruang é ', dir=temp_root))
    report = {'environment': 'development machine, NOT clean no-Python acceptance',
              'workspace': str(workspace), 'archive': str(archive),
              'live_requested': args.live, 'checks': [], 'jobs': []}
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
        assert bundle.testzip() is None
        assert not any(part in {'.env', 'Cookies', 'olx_profile', 'tokopedia_profile', 'outputs', '.local-browsers'}
                       for name in names for part in name.split('/'))
        bundle.extractall(workspace)
    app = workspace / 'ScraperKendaraan'
    exe = app / 'ScraperKendaraan.exe'
    assert exe.is_file()
    # Lingkungan worker tidak mengambil konfigurasi/akun dari shell developer.
    config_names = {'LOCATION', 'CATEGORY', 'SEARCH_KEYWORDS', 'OUTPUT_CSV', 'MAX_PAGES', 'MAX_RETRIES',
                    'PAGE_DELAY', 'RETRY_WAIT', 'DETAIL_DELAY', 'MAX_DETAIL_ITEMS', 'MIN_PRICE',
                    'MAX_PRICE', 'CSV_ALLOW_FALLBACK', 'REQUIRE_PHONE', 'CHROME_PATH'}
    env = {key: value for key, value in os.environ.items()
           if key not in config_names and not key.startswith(('OLX_', 'TOKOPEDIA_', 'PYTHON', '_PYI_'))}
    env['PATH'] = str(Path(os.environ['WINDIR']) / 'System32')
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    baseline = ('LOCATION=surabaya-kota_g4000216\nCATEGORY=motor-bekas_c200\nSEARCH_KEYWORDS=\n'
                'MAX_PAGES=1\nMAX_DETAIL_ITEMS=2\nOLX_EMAIL=\nOLX_PASSWORD=\n'
                'TOKOPEDIA_LOCATION=Surabaya\nTOKOPEDIA_SEARCH_KEYWORDS=honda vario 125 bekas surabaya\n'
                'TOKOPEDIA_MAX_SCROLLS=1\nTOKOPEDIA_MAX_DETAIL_ITEMS=2\n')
    config = app / '.env'
    config.write_text(baseline, encoding='utf-8')
    process, stream, origin = None, None, None

    def request(method, path, payload=None):
        target = urlsplit(origin)
        connection = http.client.HTTPConnection(target.hostname, target.port, timeout=15)
        headers = {}
        if payload is not None:
            headers = {'Origin': origin, 'X-CSRF-Token': defaults['csrf_token'], 'Content-Type': 'application/json'}
        try:
            connection.request(method, path, json.dumps(payload) if payload is not None else None, headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def start(label):
        nonlocal process, stream, origin
        stream = (workspace / f'{label}.log').open('w+', encoding='utf-8')
        process = subprocess.Popen([str(exe)], cwd=workspace, env=env, stdout=stream, stderr=stream,
                                   creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            stream.seek(0)
            text = stream.read()
            match = re.search(r'Dashboard: (http://127\.0\.0\.1:\d+)', text)
            if match:
                origin = match.group(1)
                return
            assert process.poll() is None, f'EXE berhenti; periksa {stream.name}'
            time.sleep(.1)
        raise TimeoutError('EXE belum siap; periksa log')

    def stop():
        nonlocal process, stream
        if process is not None and process.poll() is None:
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT)
                assert process.wait(timeout=30) == 0
            except subprocess.TimeoutExpired:
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True, timeout=15)
                raise
        if stream is not None:
            stream.close()
            stream = None

    def submit(settings):
        code, raw = request('POST', '/api/jobs', settings)
        assert code == 202, raw
        return json.loads(raw)

    def finish(job):
        deadline = time.monotonic() + 360
        while time.monotonic() < deadline:
            code, raw = request('GET', '/api/jobs/' + job['id'])
            assert code == 200
            final = json.loads(raw)
            if final['status'] != 'running':
                return final
            time.sleep(.5)
        raise TimeoutError('Worker tidak selesai dalam 360 detik')

    try:
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 8000))
            occupied.listen()
            start('startup')
        assert urlsplit(origin).port != 8000, 'Fallback port tidak digunakan'
        report['checks'].append('ZIP extraction with spaces/non-ASCII; sanitized PATH; busy8000 fallback')
        defaults = json.loads(request('GET', '/api/defaults')[1])
        for path in ('/', '/app.js', '/style.css'):
            assert request('GET', path)[0] == 200
        report['checks'].append('EXE serves dashboard and local assets')
        if args.live:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
                report['browser_version'] = browser.version
                try:
                    tab = browser.new_page(accept_downloads=True)
                    tab.goto(origin)
                    expect(tab.get_by_role('button', name='Mulai scraping', exact=True)).to_be_enabled()
                    for market in ('olx', 'tokopedia'):
                        settings = defaults['settings'][market].copy()
                        settings.update(max_rounds=1, max_detail_items=2, min_price=None, max_price=None,
                                        keywords='' if market == 'olx' else 'honda vario 125 bekas surabaya')
                        if market == 'tokopedia':
                            settings['min_price'] = 999999999999
                        if market == 'olx':
                            barrier = threading.Barrier(2)
                            def simultaneous_start(_):
                                barrier.wait()
                                return request('POST', '/api/jobs', settings)
                            with ThreadPoolExecutor(max_workers=2) as executor:
                                replies = list(executor.map(simultaneous_start, range(2)))
                            assert sorted(code for code, _ in replies) == [202, 409]
                            job = json.loads(next(raw for code, raw in replies if code == 202))
                        else:
                            job = submit(settings)
                        assert request('GET', f'/api/jobs/{job["id"]}/rows')[0] == 409
                        # Refresh recovery: job started via API is restored while running.
                        tab.reload()
                        expect(tab.locator('#job-status')).to_contain_text('berjalan')
                        expect(tab.locator('#start-button')).to_be_disabled()
                        final = finish(job)
                        assert final['status'] == 'succeeded', final
                        code, raw = request('GET', f'/api/jobs/{job["id"]}/download')
                        output = app / 'outputs' / job['id'] / 'results.csv'
                        assert code == 200 and raw == output.read_bytes()
                        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
                        assert len(reader.fieldnames) == 27 and 'description' not in reader.fieldnames
                        rows = list(reader)
                        page = json.loads(request('GET', f'/api/jobs/{job["id"]}/rows')[1])
                        assert page['total'] == len(rows) == final['row_count']
                        if market == 'tokopedia':
                            assert not rows, 'Filter harga ekstrem seharusnya kosong'
                        # Tab stays open: completion and results must appear without reload.
                        expect(tab.locator('#job-status')).to_contain_text('Selesai', timeout=15000)
                        expect(tab.locator('#results-body tr')).to_have_count(min(50, len(rows)), timeout=15000)
                        with tab.expect_download() as pending:
                            tab.get_by_role('link', name='Unduh CSV', exact=True).click()
                        assert Path(pending.value.path()).read_bytes() == raw
                        report['jobs'].append({'marketplace': market, 'id': job['id'],
                                               'status': final['status'], 'rows': len(rows),
                                               'columns': 27, 'download_identical': True})
                        print(json.dumps(report['jobs'][-1]), flush=True)
                    report['checks'].append('both real EXE workers; two-request conflict; refresh recovery; no-reload completion; empty filter; CSV/table/download')
                    # Tambahkan konfigurasi worker invalid yang belum ada di env parent.
                    config.write_text(baseline + 'PAGE_DELAY=invalid\n', encoding='utf-8')
                    failed = finish(submit(defaults['settings']['olx']))
                    assert failed['status'] == 'failed'
                    for suffix in ('rows', 'download'):
                        assert request('GET', f'/api/jobs/{failed["id"]}/{suffix}')[0] == 409
                    tab.reload()
                    expect(tab.locator('#job-status')).to_contain_text('gagal')
                    expect(tab.locator('#results-body tr')).to_have_count(0)
                    expect(tab.get_by_role('link', name='Unduh CSV', exact=True)).to_be_hidden()
                    config.write_text(baseline, encoding='utf-8')
                    report['checks'].append('failed job after success cannot show stale results')
                finally:
                    browser.close()
        saved = {p: p.read_bytes() for p in (app / 'outputs').glob('*/results.csv')}
        stop()
        start('restart')
        defaults = json.loads(request('GET', '/api/defaults')[1])
        assert json.loads(request('GET', '/api/jobs/current')[1]) is None
        assert config.read_text(encoding='utf-8') == baseline
        assert all(path.read_bytes() == raw for path, raw in saved.items())
        assert not (app / '_internal' / 'outputs').exists()
        if args.live:
            assert (app / 'olx_profile').is_dir() and (app / 'tokopedia_profile').is_dir()
            assert not (app / '_internal' / 'olx_profile').exists()
        stop()
        leftovers = subprocess.run([
            'powershell', '-NoProfile', '-Command',
            "Get-CimInstance Win32_Process | Where-Object { $_.Name -in @('chrome.exe','msedge.exe','ScraperKendaraan.exe') -and $_.CommandLine -and $_.CommandLine.Contains($env:ACCEPTANCE_APP_PATH) } | Select-Object ProcessId,Name | ConvertTo-Json"
        ], env=dict(os.environ, ACCEPTANCE_APP_PATH=str(app)), capture_output=True, text=True, timeout=30)
        assert leftovers.returncode == 0 and not leftovers.stdout.strip(), leftovers.stdout
        report['checks'].append('normal shutdown/restart; config/profiles/outputs beside EXE persist; no matching owned processes')
        report['result'] = 'PASS development-machine smoke; clean no-Python acceptance PENDING'
    except BaseException as error:
        report['result'] = 'FAIL: ' + type(error).__name__ + ': ' + str(error)
        raise
    finally:
        stop()
        (workspace / 'proof.json').write_text(json.dumps(report, indent=2, ensure_ascii=True), encoding='utf-8')
        print('Bukti:', workspace / 'proof.json', flush=True)
    print(report['result'], flush=True)


if __name__ == '__main__':
    main()
