"""Uji alur build PowerShell dengan compiler fixture, tanpa membuat EXE besar."""

import ast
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
    distpath = root / 'dist'
    if '--distpath' in args:
        distpath = pathlib.Path(args[args.index('--distpath') + 1])
        if not distpath.is_absolute(): distpath = root / distpath
    app = distpath / 'ScraperKendaraan'
    (app / '_internal').mkdir(parents=True)
    (app / 'ScraperKendaraan.exe').write_bytes(b'fixture-exe')
    (app / '_internal' / 'runtime.dll').write_bytes(b'fixture-runtime')
    if os.environ.get('FIXTURE_FAIL') == 'secret': (app / '.env').write_text('private-fixture')
elif args[0] == '-c':
    print('fixture build info Windows AMD64; Python3.15; pandas3.1.2; Playwright1.66.1; PyInstaller6.22.3')
''', encoding='utf-8')
        self.python = self.root / 'fake-python.cmd'
        self.python.write_text(f'@"{sys.executable}" "%~dp0fake_python.py" %*\n@exit /b %errorlevel%\n', encoding='ascii')

    def run_build(self, failure='', output_root=None):
        command = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                   str(self.root / 'build.ps1'), '-Python', str(self.python)]
        if output_root is not None:
            command += ['-OutputRoot', str(output_root)]
        return subprocess.run(command, cwd=self.root, env=dict(os.environ, FIXTURE_FAIL=failure),
                              capture_output=True, text=True, errors='replace', timeout=30)

    def commands(self):
        path = self.root / 'commands.log'
        return [ast.literal_eval(line) for line in path.read_text().splitlines()]

    def pyinstaller_distpath(self):
        command = next(args for args in self.commands() if args[:2] == ['-m', 'PyInstaller'])
        self.assertIn('--distpath', command)
        value = Path(command[command.index('--distpath') + 1])
        return value if value.is_absolute() else self.root / value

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
        self.assertEqual(self.pyinstaller_distpath().resolve(), (self.root / 'dist').resolve())

    def test_output_root_uses_same_target_for_distpath_audit_and_zip(self):
        old_dist = self.root / 'dist'
        old_app = old_dist / 'ScraperKendaraan'
        old_app.mkdir(parents=True)
        sentinel = old_app / 'user-data.txt'
        sentinel.write_text('keep', encoding='utf-8')
        target = self.root / 'dist-baru ruang é'
        result = self.run_build(output_root=target)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep')
        self.assertFalse((old_dist / 'ScraperKendaraan-windows-x64.zip').exists())
        app = target / 'ScraperKendaraan'
        self.assertEqual(self.pyinstaller_distpath().resolve(), target.resolve())
        self.assertTrue((app / 'ScraperKendaraan.exe').is_file())
        archive = target / 'ScraperKendaraan-windows-x64.zip'
        with zipfile.ZipFile(archive) as bundle:
            names = bundle.namelist()
            self.assertIn('ScraperKendaraan/ScraperKendaraan.exe', names)
            self.assertIn('ScraperKendaraan/.env.example', names)
            self.assertTrue(any('/_internal/' in name for name in names))
        self.assertIn('dist-baru ruang', result.stdout)

    def test_output_root_existing_app_or_zip_refuses_before_compile(self):
        for kind in ('app', 'zip'):
            with self.subTest(kind=kind):
                target = self.root / f'dist-existing-{kind} é'
                target.mkdir(parents=True)
                if kind == 'app':
                    keep = target / 'ScraperKendaraan' / 'user-data.txt'
                    keep.parent.mkdir()
                    keep.write_text('keep', encoding='utf-8')
                else:
                    keep = target / 'ScraperKendaraan-windows-x64.zip'
                    keep.write_bytes(b'old-zip')
                log = self.root / 'commands.log'
                if log.exists():
                    log.unlink()
                result = self.run_build(output_root=target)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(log.exists())
                if kind == 'app':
                    self.assertEqual(keep.read_text(encoding='utf-8'), 'keep')
                else:
                    self.assertEqual(keep.read_bytes(), b'old-zip')

    def test_output_root_suite_or_compiler_failure_leaves_no_target_zip(self):
        for failure in ('tests', 'compiler'):
            with self.subTest(failure=failure):
                target = self.root / f'dist-fail-{failure} é'
                log = self.root / 'commands.log'
                if log.exists():
                    log.unlink()
                result = self.run_build(failure, output_root=target)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((target / 'ScraperKendaraan-windows-x64.zip').exists())
                self.assertFalse((target / 'ScraperKendaraan').exists())
                if failure == 'tests':
                    self.assertNotIn("['-m', 'PyInstaller'", log.read_text())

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
