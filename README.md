# Scraper Kendaraan OLX & Tokopedia

Script otomatisasi *web scraping* menggunakan **Python**, **Playwright**, dan **Pandas** untuk mengambil data iklan kendaraan dari OLX dan Tokopedia, mengambil detail produk + kontak penjual (OLX; Tokopedia dari nomor di deskripsi), menghapus duplikat berdasarkan URL, dan menyimpannya ke format CSV.

## Struktur Proyek
- `scraper_core.py` — Helper netral + `BaseScraper` (alur Chrome CDP → login → listing → keyword → detail → CSV) + skema kolom bersama (`DETAIL_FIELDS`, `CSV_COLUMNS`).
- `scraper_olx.py` — Bagian spesifik OLX: login, parsing kartu listing, detail `window.__APP`, kontak penjual (`enrich_contact`), dan `main()`.
- `scraper_tokopedia.py` — Bagian spesifik Tokopedia: filter lokasi resmi, infinite scroll, parsing kartu & detail PDP, dan `main()`.
- `launcher.py` — Entry point dashboard lokal dan worker source/frozen.
- `web_server.py` / `web/` — API lokal, satu job aktif, serta form/status/tabel/unduhan.
- `app_paths.py` — Pemisahan aset aplikasi dan data persisten (`.env`, profil, `outputs/`).
- `tests/` — Tes otomatis offline; `tests/browser_dashboard.py` adalah acceptance UI terpisah.
- `.env.example` / `.env` — Konfigurasi OLX (`LOCATION`, dsb.) dan Tokopedia (`TOKOPEDIA_*`).
- `test_olx.py` — Skrip uji coba lama untuk satu URL pencarian (belum mengikuti `.env`).
- `sample_olx.csv` — Keluaran OLX; `sample_tokopedia.csv` — keluaran Tokopedia (kolom sama).
- `AGENTS.md` — Catatan teknis & pelajaran penting (CDP/anti-bot, parsing, kontak) untuk developer/agent.
- `README.md` — Dokumentasi instalasi dan cara menjalankan proyek.

## Cara Instalasi
1. Pastikan **Python 3.10+** dan **Google Chrome** (atau Microsoft Edge) sudah terpasang. Gunakan interpreter yang sama untuk instalasi dependency dan menjalankan aplikasi.
2. Instal *library* yang dibutuhkan:
   ```bash
    python -m pip install playwright pandas
   ```
3. Tidak perlu `playwright install chromium` — scraper memakai Chrome sistem lewat CDP. Tidak ada dependency tambahan untuk membaca `.env`.

## Konfigurasi `.env`
Salin `.env.example` menjadi `.env`, lalu sesuaikan:

| Variabel | Keterangan | Contoh |
|---|---|---|
| `LOCATION` | Slug lokasi OLX (area pencarian) | `surabaya-kota_g4000216` |
| `CATEGORY` | Kategori unit OLX: `motor-bekas`, `mobil-bekas`, `mobil-baru` (slug resmi lama `motor-bekas_c200`, `mobil-bekas_c198`, `mobil-baru_c197` tetap diterima). `motor-baru` ditolak karena belum tersedia resmi di OLX | `motor-bekas` |
| `SEARCH_KEYWORDS` | Keyword tambahan, pisahkan koma; dijalankan setelah URL utama | `motor bekas,Motor` |
| `OUTPUT_CSV` | Nama file hasil | `sample_olx.csv` |
| `MIN_PRICE` / `MAX_PRICE` | Rupiah utuh nonnegatif; kosong berarti tanpa batas | `5000000` / `15000000` |
| `CSV_ALLOW_FALLBACK` | `1` mencoba file backup bila simpan CLI gagal; `0` langsung gagal. Dashboard selalu memakai `0` | `1` |
| `REQUIRE_PHONE` | `1` hanya menyimpan baris dengan minimal satu nomor HP valid di `seller_phone`; `0` menyimpan semua. Filter setelah detail, sebelum simpan; batas detail tidak ditambah | `0` |
| `MAX_PAGES` | Batas halaman per URL | `3` |
| `MAX_RETRIES` | Percobaan ulang saat gagal/blokir | `3` |
| `PAGE_DELAY` | Jeda acak antar halaman (detik, `min,max`) | `5,9` |
| `RETRY_WAIT` | Jeda saat kena blokir OLX (`min,max`) | `25,50` |
| `DETAIL_DELAY` | Jeda acak antar halaman detail (`min,max`) | `1,3` |
| `MAX_DETAIL_ITEMS` | Batas detail (`none`/`all` = semua; kosong memakai default 10; `0` tanpa detail) | `10` |
| `OLX_EMAIL` / `OLX_PASSWORD` | Akun OLX agar nomor penjual bisa di-reveal; kosongkan untuk tanpa login | — |

URL utama OLX dibentuk otomatis dari `LOCATION` dan kategori unit terverifikasi: `https://www.olx.co.id/{LOCATION}/{slug}`; keyword memakai `?q=...` di kategori yang sama. Ganti `LOCATION` untuk pindah area (harus slug OLX yang valid). Nilai kategori lain ditolak sebelum browser dijalankan.

Variabel Tokopedia (prefix sendiri, tidak bentrok dengan OLX):

| Variabel | Keterangan | Contoh |
|---|---|---|
| `TOKOPEDIA_SEARCH_KEYWORDS` | Keyword pencarian, pisahkan koma | `motor bekas surabaya,honda vario 125 bekas surabaya` |
| `TOKOPEDIA_LOCATION` | Nama kota persis seperti opsi filter "Lokasi" resmi Tokopedia (diterapkan otomatis, mis. `Surabaya` → URL `fcity=252`) | `Surabaya` |
| `TOKOPEDIA_CATEGORY` | Kategori unit: `motor-bekas`, `motor-baru`, `mobil-bekas`, `mobil-baru`; dipetakan ke leaf resmi dan filter kondisi (`condition=1/2`) | `motor-bekas` |
| `TOKOPEDIA_MAX_SCROLLS` | Jumlah scroll (infinite scroll) per pencarian | `3` |
| `TOKOPEDIA_MAX_DETAIL_ITEMS` | Batas detail (`none`/`all` = semua; kosong memakai default 10; `0` tanpa detail) | `10` |
| `TOKOPEDIA_OUTPUT_CSV` | Nama file CSV Tokopedia (kolom sama dengan OLX) | `sample_tokopedia.csv` |
| `TOKOPEDIA_MIN_PRICE` / `TOKOPEDIA_MAX_PRICE` | Rentang harga lokal Tokopedia, aturan sama seperti OLX | kosong |
| `TOKOPEDIA_REQUIRE_PHONE` | `1` hanya menyimpan baris dengan nomor HP valid hasil fallback deskripsi/judul; `0` menyimpan semua | `0` |

Harga tidak menerima titik/koma, pecahan, nilai negatif, atau minimum di atas maksimum. Batas inklusif; saat filter aktif, listing tanpa harga dilewati. Filter dilakukan setelah listing semua URL/keyword terkumpul, **sebelum detail dan batas detail**, bukan filter harga resmi marketplace. Harga bisa berupa DP/cicilan, bukan harga tunai; halaman/scroll membatasi cakupan pencarian.

Kategori unit memakai kategori resmi marketplace ditambah validasi listing lokal sebelum detail: judul harus menunjukkan tipe kendaraan dan kondisi yang dipilih, sedangkan layanan/miniatur/sparepart/aksesoris (mis. ban, velg, cover, helm, oli, jasa servis) ditolak. Kata bonus seperti “Vario bekas bonus helm, ban baru” tetap lolos. Validasi ini berbasis judul sehingga bukan jaminan sempurna: listing unit dengan judul tidak lazim bisa tertolak, dan listing yang belum diambil detailnya hanya lolos validasi listing. Jika URL kategori/kondisi gagal diterapkan, scraper berhenti dengan error dan tidak beralih diam-diam ke pencarian umum.

## Cara Menjalankan

### Dashboard lokal

```bash
python launcher.py
```

1. Buka URL yang dicetak di terminal (browser biasanya terbuka otomatis). Server hanya di `127.0.0.1`, mencoba port 8000 lalu port kosong bila terpakai.
2. Pilih marketplace, kategori kendaraan (Motor/Mobil Baru/Bekas), lokasi, keyword dan batas pencarian. OLX memakai slug lokasi dan belum mendukung Motor Baru; Tokopedia memakai nama kota dan keyword wajib. Nilai awal berasal dari konfigurasi aman, bukan kredensial.
3. Di form, batas detail **kosong = semua**, `0` = tanpa detail. Ini berbeda dengan nilai kosong `.env` yang memakai default 10. Opsi acak mengacak urutan halaman OLX atau jumlah ronde scroll Tokopedia. Centang **Hanya simpan yang memiliki nomor HP** (`require_phone`, default mati) untuk menyimpan dan menampilkan hanya baris dengan minimal satu nomor HP valid; filter berjalan setelah batas detail, tidak menambah batas detail, dan batas detail `0` menghasilkan CSV kosong berheader. Peringatan tampil bila opsi ini dicentang dengan batas detail `0`.
4. Klik **Mulai scraping**. Chrome/Edge scraper harus tetap terlihat. Dashboard hanya mengubah environment worker untuk job itu; tidak menulis ulang `.env`.
5. **Simpan dahulu → periksa CSV → tampilkan.** Hanya worker exit 0 dengan CSV valid yang dinyatakan sukses. Hasil kosong (termasuk karena filter nomor) tetap sukses dengan header 27 kolom dan unduhan tersedia. Job gagal tidak menampilkan hasil job lama sebagai hasil baru.
6. Tabel menampilkan 50 baris per halaman. **Unduh CSV** mengambil file job asli yang sama dengan tabel, bukan ekspor ulang tabel.

File dashboard: `outputs/<job_id>/results.csv`. Refresh memulihkan job selama server yang sama masih hidup. Setelah restart tidak ada histori di dashboard, tetapi file output tetap tersedia di disk. Hapus/pindahkan data hanya secara manual bila memang diinginkan.

**Satu job aktif per server. Jalankan hanya satu instance aplikasi; jangan jalankan CLI/instance lain bersamaan dengan profil marketplace yang sama.** Lock tidak berlaku lintas instance. Login OLX memakai `OLX_EMAIL`/`OLX_PASSWORD` di `.env` atau sesi existing `olx_profile/`; dashboard tidak menyediakan input kredensial. Tokopedia tanpa login, nomor hanya bila ditulis penjual.

Biarkan terminal terbuka. Menutup tab **tidak** menghentikan server. Untuk berhenti normal tekan **Ctrl+C** di terminal; worker diberi kesempatan cleanup, lalu Windows memakai fallback process-tree khusus worker milik aplikasi jika perlu. End Task, crash, atau listrik mati tidak menjamin cleanup. Saat koneksi terputus gunakan **Coba hubungkan lagi**, jangan langsung menjalankan instance baru.

### CLI lama

```bash
python scraper_olx.py                 # urutan halaman normal (1..MAX_PAGES)
python scraper_olx.py --random-pages  # urutan halaman diacak tiap URL
python scraper_tokopedia.py           # jumlah scroll sesuai TOKOPEDIA_MAX_SCROLLS
python scraper_tokopedia.py --random-pages  # jumlah scroll diacak 1..MAX_SCROLLS
```
- `--random-pages` berguna agar item yang masuk daftar `MAX_DETAIL_ITEMS` bervariasi antar run.
- Biarkan jendela Chrome terbuka sampai proses selesai; hasil otomatis tersimpan ke `OUTPUT_CSV` / `TOKOPEDIA_OUTPUT_CSV`.
- Login OLX dijalankan otomatis di awal bila kredensial diisi; Tokopedia tidak perlu login.
- Jika `python` tidak dikenali di Windows, gunakan path `python.exe` atau aktifkan virtual environment.
- Path relatif output CLI dihitung dari folder proyek (bukan current working directory); file absolut tetap dipakai apa adanya. CLI dapat menimpa file output dengan nama sama; gunakan nama baru jika ingin mempertahankan hasil lama. Kegagalan seluruh tujuan simpan menghasilkan error, bukan sukses palsu.

### Lokasi data dan distribusi

Mode source memakai folder proyek untuk `.env`, `outputs/` dan profil persisten. Mode frozen dirancang menaruh data di sebelah EXE, dengan aset di bundle `_internal/`; jangan memindahkan/menghapus profil existing secara otomatis. Gunakan folder writable, bukan Program Files. `.env` dan folder profil memuat kredensial/cookie: jangan commit, upload, atau bagikan. Environment sistem yang sudah terisi mengalahkan nilai `.env`.

ZIP/EXE Windows x64 tersedia sebagai **kandidat uji**, tetapi acceptance di komputer bersih tanpa Python **masih tertunda**. Keberhasilan build atau smoke test mesin development bukan bukti lulus distribusi. Ekstrak seluruh ZIP dan jangan pisahkan EXE dari `_internal/`. Unsigned EXE dapat memunculkan SmartScreen; jangan menonaktifkan antivirus untuk mengakalinya.

### Build portable Windows x64 (developer)

```powershell
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\build.ps1
powershell -ExecutionPolicy Bypass -File .\build.ps1 -OutputRoot dist-feedback-20261223
```

`-OutputRoot` default `dist`; nilai lain menaruh folder `ScraperKendaraan` dan ZIP di direktori target tersebut tanpa menyentuh distribusi lama. `--distpath` PyInstaller, audit payload, dan ZIP memakai target yang sama. Folder aplikasi atau ZIP yang sudah ada di target menolak build sebelum compile dan tidak dihapus/ditimpa; jalur spasi/non-ASCII didukung.

Toolchain teruji: CPython **3.15.3 x64**, PyInstaller **6.22.3**, hooks-contrib **2026.11**, pandas **3.1.2**, Playwright **1.66.1**. Versi dependency build dipin; interpreter build harus kompatibel (bukan jaminan semua versi Python 3.10+ cocok dengan pin ini). `BUILD-INFO.txt` mencatat versi aktual. Script menjalankan seluruh tes offline sebelum packaging, gagal bila native command gagal, dan memakai hook resmi pandas/Playwright. Browser Chromium tidak dibundel; driver Node/resource Playwright tetap disertakan.

Artefak: `dist/ScraperKendaraan/ScraperKendaraan.exe` dan `dist/ScraperKendaraan-windows-x64.zip`. ZIP hanya berisi folder onedir, `.env.example`, `PETUNJUK.txt`, dan `BUILD-INFO.txt`; tidak membawa `.env`, cookie, profil, CSV atau outputs pengembang. `.env.example` berada di luar `_internal/` agar dapat disalin pengguna.

**Rebuild tidak menimpa artefak existing.** Pindahkan/rename folder `dist/ScraperKendaraan` dan ZIP lama terlebih dahulu setelah mengamankan hasil/profil yang mungkin dibuat saat paket dijalankan. Script tidak menghapus data pengguna untuk mempermudah build.

Smoke paket opsional pada mesin developer: `python -m tests.frozen_acceptance` (default arsip lama `dist/ScraperKendaraan-windows-x64.zip`) atau `python -m tests.frozen_acceptance --archive <path-zip>` untuk arsip tertentu; `--live` mengakses nyata OLX/Tokopedia satu halaman/ronde dengan profil baru dan jalankan hanya dengan izin. Smoke live memverifikasi refresh saat job berjalan lalu menunggu status selesai/tabel di tab yang tetap terbuka tanpa reload tambahan. Tes mengekstrak ZIP ke temp terpisah, tidak memakai akun/profil asli. Tes ini **bukan** acceptance tanpa Python, walau PATH EXE dibersihkan dari interpreter developer. Checklist Fase10 tetap harus dijalankan di Sandbox/VM/Windows lain tanpa Python. Folder bukti smoke dapat memuat data penjual; jangan bagikan mentah.

## Alur Scraping
1. Login OLX (opsional tapi disarankan untuk nomor penjual).
2. Ambil daftar iklan dari URL utama per halaman (`?page=N`), dengan urutan normal/acak sesuai flag.
3. Jalankan pencarian keyword (`SEARCH_KEYWORDS`) setelah URL utama selesai.
4. Terapkan filter harga lokal dan validasi unit kendaraan pada judul, lalu ambil detail + kontak untuk `MAX_DETAIL_ITEMS` item pertama yang lolos.
5. Bila filter nomor aktif (`REQUIRE_PHONE=1` / `TOKOPEDIA_REQUIRE_PHONE=1` / checkbox dashboard), buang baris tanpa nomor HP valid sebelum simpan; batas detail tidak ditambah dan nilai `seller_phone` tidak ditulis ulang.
6. Dedupe berdasarkan `url`, lalu simpan CSV 27 kolom (UTF-8-SIG), tanpa deskripsi.

Khusus Tokopedia: buka URL kategori resmi + filter kondisi per keyword → terapkan filter "Lokasi" resmi (modal "Lihat selengkapnya", checkbox kota, Terapkan; URL hasil memuat `fcity=<id>` dan tetap mempertahankan kategori, `q`, serta `condition`; dipakai ulang untuk keyword berikutnya) → scroll (infinite scroll, bukan `?page=N`) → ambil detail PDP untuk `TOKOPEDIA_MAX_DETAIL_ITEMS` item pertama. Nomor HP diambil sebagai fallback dari nomor yang ditulis penjual di deskripsi/judul dan dinormalisasi ke `+62...`.

## Format Kolom Output (27 kolom yang sama untuk kedua marketplace)
- **Listing:** `source`, `title`, `price` (Int64), `year`, `location`, `posted_at`, `url`, `image_url`.
- **Detail produk:** `category_id`, `brand`, `model`, `transmission`, `mileage`, `body_type`, `engine_capacity`, `documents`, `ownership_status`.
- **Penjual/kontak:** `seller_type`, `seller_id`, `seller_name`, `seller_profile_url`, `seller_phone`, `seller_email`, `seller_verified`, `seller_bio`, `seller_about`, `seller_address`.

`description` tidak diekspor ke CSV/tabel. Tokopedia tetap membaca deskripsi sementara untuk ekstraksi nomor HP. File sample lama tidak dimigrasikan atau ditimpa oleh dashboard. Gunakan parser CSV (`csv.DictReader`, bukan `split(',')`): nilai bisa mengandung koma, kutip dan newline.

## Catatan & Keterbatasan
- Scraper menjalankan Chrome asli lalu attach via CDP; `playwright launch()` biasa memicu deteksi bot Akamai (nomor penjual gagal diambil).
- Nomor penjual tidak selalu tersedia (sebagian seller menyembunyikan nomor / API mengembalikan `null`). Filter nomor hanya memeriksa hasil dalam batas detail yang dipilih; batas detail `0` atau `N` kecil dapat membuat hasil tersaring nol meskipun listing bernomor ada di luar batas, dan batas tidak diperluas otomatis.
- **CSV adalah data penjual yang tidak tepercaya.** Impor kolom nomor HP sebagai **teks** di Excel agar `+62...` terjaga dan jangan aktifkan formula dari data penjual. Nilai lain bisa diawali `=`, `+`, `-` atau `@`; penghapusan deskripsi tidak menghilangkan risiko formula CSV. Aplikasi tidak otomatis mengubah/menyanitasi nilai CSV; quoting CSV bukan perlindungan formula spreadsheet.
- Popup OLX (notifikasi/MoEngage) ditutup otomatis, tapi format kartu iklan bisa berubah sewaktu-waktu.
- Tokopedia tidak menampilkan nomor HP/email penjual (hanya Chat), jadi nomor diambil sebagai fallback dari nomor yang ditulis penjual di deskripsi/nama produk, dinormalisasi ke format `+62...` (mis. `0899 7895 858` → `+628997895858`); mayoritas item tetap kosong. `seller_email`/`seller_about` selalu kosong. Kolom lain diisi dari PDP: `ownership_status` = Kondisi (Baru/Bekas), `category_id` = kategori (jika ada), `seller_id` = username toko, `seller_profile_url` = halaman toko.
- Tokopedia memakai infinite scroll, bukan `?page=N`; `&page=2` tidak berfungsi. Filter lokasi resmi memakai parameter `fcity` (mis. `252` = Surabaya) yang diambil otomatis dari modal filter.
- Kategori resmi saja (terutama Tokopedia) masih dapat memuat aksesoris/sparepart; scraper menambahkan validasi unit berbasis judul sebelum detail, tetapi tetap gunakan keyword spesifik dan periksa hasil. OLX belum menyediakan kategori Motor Baru resmi.
- Jika terjadi error/penyesuaian lanjutan, baca `AGENTS.md` terlebih dahulu.

## Menambah Marketplace Lain
Buat file baru `scraper_<nama>.py` berisi subclass `BaseScraper` dari `scraper_core.py` (lihat `scraper_tokopedia.py` sebagai contoh), lalu override: `urls`/`search_urls()`, `start_url`, `profile_dir`, `csv_columns`, `detail_fields`, `login()`, `parse_listing_item()`, `extract_detail()`, dan bila perlu `enrich_contact()` / `scrape_page()`. Alur `run()` (Chrome CDP → login → listing → keyword → detail → simpan CSV) otomatis terpakai.

## Verifikasi

```bash
python -m unittest discover -s tests -v
python -m unittest tests.browser_dashboard -v
python -m py_compile scraper_core.py scraper_olx.py scraper_tokopedia.py web_server.py launcher.py app_paths.py
```

Discovery `tests/` memakai fixture offline tanpa Chrome/internet; tes proses Windows otomatis dilewati di OS lain. Acceptance browser terpisah memakai Chrome/Edge sistem dengan profil automation terisolasi, bukan profil login marketplace. Jika browser tidak ditemukan, suite browser skip, bukan bukti UI lulus. Jangan menjalankan discovery dari root (`test_olx.py` adalah skrip live lama). Bukti per fase dan keterbatasan live ada di `docs/plans/plan_2026-12-23_01_dashboard_scraper_exe.md`.
