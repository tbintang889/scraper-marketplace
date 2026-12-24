param([string]$Python = 'python', [string]$OutputRoot = 'dist')

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Push-Location $PSScriptRoot
try {
    $outputRootPath = if ([IO.Path]::IsPathRooted($OutputRoot)) { $OutputRoot } else { Join-Path $PSScriptRoot $OutputRoot }
    $outputRootPath = [IO.Path]::GetFullPath($outputRootPath)
    $app = Join-Path $outputRootPath 'ScraperKendaraan'
    $zip = Join-Path $outputRootPath 'ScraperKendaraan-windows-x64.zip'
    if ((Test-Path -LiteralPath $app) -or (Test-Path -LiteralPath $zip)) {
        throw 'Distribusi sudah ada. Pindahkan/rename artefak lama beserta data pengguna sebelum build ulang; tidak ditimpa otomatis.'
    }

    $info = & $Python -c "import sys,platform,importlib.metadata as m; assert sys.platform == 'win32' and platform.machine().upper() == 'AMD64' and sys.maxsize > 2**32, 'Build memerlukan Python Windows x64'; assert m.version('PyInstaller') == '6.22.3', 'Instal requirements-build.txt'; print('Python: '+sys.version); print('Platform: '+platform.platform()); [print(p+': '+m.version(p)) for p in ('PyInstaller','pyinstaller-hooks-contrib','pandas','playwright')]"
    if ($LASTEXITCODE -ne 0) { throw 'Pemeriksaan toolchain gagal.' }
    $info | Write-Output

    & $Python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Tes gagal; packaging dihentikan.' }
    & $Python -m PyInstaller --clean --noconfirm --distpath $outputRootPath ScraperKendaraan.spec
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller gagal; ZIP tidak dibuat.' }
    if (-not (Test-Path -LiteralPath (Join-Path $app 'ScraperKendaraan.exe'))) { throw 'EXE tidak ditemukan.' }

    Copy-Item -LiteralPath (Join-Path $PSScriptRoot '.env.example') -Destination $app
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'PETUNJUK.txt') -Destination $app
    @('Build lokal; bukan bukti acceptance Windows tanpa Python.', $info) | Set-Content -LiteralPath (Join-Path $app 'BUILD-INFO.txt') -Encoding UTF8

    $allowed = @('ScraperKendaraan.exe', '_internal', '.env.example', 'PETUNJUK.txt', 'BUILD-INFO.txt')
    foreach ($entry in Get-ChildItem -LiteralPath $app -Force) {
        if ($entry.Name -notin $allowed) { throw "Isi distribusi tidak diizinkan: $($entry.Name)" }
    }
    foreach ($entry in Get-ChildItem -LiteralPath $app -Recurse -Force) {
        if ($entry.Name -in @('.env', 'olx_profile', 'tokopedia_profile', 'outputs', 'Cookies', '.local-browsers', '.git') -or $entry.Extension -eq '.csv') {
            throw "Data pribadi/browser tidak boleh masuk distribusi: $($entry.Name)"
        }
        if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Symlink/junction tidak boleh masuk paket.' }
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($app, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
    Write-Output "EXE: $(Join-Path $app 'ScraperKendaraan.exe')"
    Write-Output "ZIP: $zip"
    Write-Output 'Build selesai. Tetap wajib acceptance Windows tanpa Python sebelum distribusi.'
}
finally {
    Pop-Location
}
