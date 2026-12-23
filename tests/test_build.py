"""Uji alur build PowerShell dengan compiler fixture, tanpa membuat EXE besar."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == 'nt', 'Script build Windows')
class BuildTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue((ROOT / 'build.ps1').is_file(), 'Pipeline build portable belum ada')
        self.temp = tempfile.TemporaryDirectory(prefix='build fixture é ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copyfile(ROOT / 'build.ps1', self.root / 'build.ps1')
        (self.root / '.env.example').write_text('OLX_EMAIL=\nOLX_PASSWORD=\n', encoding='utf-8')
        (self.root / 'PETUNJUK.txt').write_text('Petunjuk fixture', encoding='utf-8')
        (self.root / 'ScraperKendaraan.spec').write_text('# fixture', encoding='utf-8')
        (self.root / '.env').write_text('private-fixture', encoding='utf-8')
        (self.root / 'olx_profile').mkdir()
        (self.root / 'olx_profile' / 'Cookies').write_text('private-fixture', encoding='utf-8')
        driver = self.root / 'fake_python.py'
        driver.write_text('''import os, pathlib, sys
root = pathlib.Path(__file__).parent
args = sys.argv[1:]
with (root / 'commands.log').open('a') as log: log.write(repr(args) + '\\n')
if args[:2] == ['-m', 'unittest']:
    print('fixture suite')
    raise SystemExit(7 if os.environ.get('FIXTURE_FAIL') == 'tests' else 0)
if args[:2] == ['-m', 'PyInstaller']:
    if os.environ.get('FIXTURE_FAIL') == 'compiler': raise SystemExit(8)
    app = root / 'dist' / 'ScraperKendaraan'
    (app / '_internal').mkdir(parents=True)
    (app / 'ScraperKendaraan.exe').write_bytes(b'fixture-exe')
    (app / '_internal' / 'runtime.dll').write_bytes(b'fixture-runtime')
    if os.environ.get('FIXTURE_FAIL') == 'secret': (app / '.env').write_text('private-fixture')
elif args[0] == '-c':
    print('fixture build info Windows AMD64; Python3.15; pandas3.1.2; Playwright1.66.1; PyInstaller6.22.3')
''', encoding='utf-8')
        self.python = self.root / 'fake-python.cmd'
        self.python.write_text(f'@"{sys.executable}" "%~dp0fake_python.py" %*\n@exit /b %errorlevel%\n', encoding='ascii')

    def run_build(self, failure=''):
        return subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                               str(self.root / 'build.ps1'), '-Python', str(self.python)],
                              cwd=self.root, env=dict(os.environ, FIXTURE_FAIL=failure),
                              capture_output=True, text=True, errors='replace', timeout=30)

    def test_success_zips_only_portable_payload_including_dot_template(self):
        result = self.run_build()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        archive = self.root / 'dist' / 'ScraperKendaraan-windows-x64.zip'
        with zipfile.ZipFile(archive) as bundle:
            names = bundle.namelist()
            self.assertIn('ScraperKendaraan/.env.example', names)
            self.assertIn('ScraperKendaraan/PETUNJUK.txt', names)
            self.assertIn('ScraperKendaraan/BUILD-INFO.txt', names)
            self.assertIn('ScraperKendaraan/ScraperKendaraan.exe', names)
            self.assertTrue(any('/_internal/' in name for name in names))
            self.assertFalse(any(part in ('.env', 'Cookies', 'olx_profile', 'outputs')
                                 for name in names for part in name.split('/')))
        commands = (self.root / 'commands.log').read_text()
        self.assertLess(commands.index("['-m', 'unittest'"), commands.index("['-m', 'PyInstaller'"))

    def test_test_or_compiler_failure_stops_without_zip(self):
        for failure in ('tests', 'compiler'):
            with self.subTest(failure=failure):
                result = self.run_build(failure)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.root / 'dist' / 'ScraperKendaraan-windows-x64.zip').exists())
                if failure == 'tests':
                    self.assertNotIn("['-m', 'PyInstaller'", (self.root / 'commands.log').read_text())

    def test_unexpected_sensitive_payload_is_not_archived(self):
        result = self.run_build('secret')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / 'dist' / 'ScraperKendaraan-windows-x64.zip').exists())

    def test_existing_distribution_is_never_overwritten(self):
        output = self.root / 'dist' / 'ScraperKendaraan'
        output.mkdir(parents=True)
        keep = output / 'user-data.txt'
        keep.write_text('keep', encoding='utf-8')
        result = self.run_build()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(keep.read_text(), 'keep')
        self.assertFalse((self.root / 'commands.log').exists())
