# Scraper Kendaraan OLX & Tokopedia

Script otomatisasi *web scraping* menggunakan **Python**, **Playwright**, dan **Pandas** untuk mengambil data iklan kendaraan dari OLX dan Tokopedia, mengambil detail produk + kontak penjual (OLX; Tokopedia dari nomor di deskripsi), menghapus duplikat berdasarkan URL, dan menyimpannya ke format CSV.

## Struktur Proyek
- `scraper_core.py` — Helper netral + `BaseScraper` (alur Chrome CDP → login → listing → keyword → detail → CSV) + skema kolom bersama (`DETAIL_FIELDS`, `CSV_COLUMNS`).
- `scraper_olx.py` — Bagian spesifik OLX: login, parsing kartu listing, detail `window.__APP`, kontak penjual (`enrich_contact`), dan `main()`.
- `scraper_tokopedia.py` — Bagian spesifik Tokopedia: filter lokasi resmi, infinite scroll, parsing kartu & detail PDP, dan `main()`.
- `.env.example` / `.env` — Konfigurasi OLX (`LOCATION`, dsb.) dan Tokopedia (`TOKOPEDIA_*`).
- `test_olx.py` — Skrip uji coba lama untuk satu URL pencarian (belum mengikuti `.env`).
- `sample_olx.csv` — Keluaran OLX; `sample_tokopedia.csv` — keluaran Tokopedia (kolom sama).
- `AGENTS.md` — Catatan teknis & pelajaran penting (CDP/anti-bot, parsing, kontak) untuk developer/agent.
- `README.md` — Dokumentasi instalasi dan cara menjalankan proyek.

## Cara Instalasi
1. Pastikan **Python 3** dan **Google Chrome** (atau Microsoft Edge) sudah terpasang.
2. Instal *library* yang dibutuhkan:
   ```bash
   pip install playwright pandas
   ```
3. Tidak perlu `playwright install chromium` — scraper memakai Chrome sistem lewat CDP. Tidak ada dependency tambahan untuk membaca `.env`.

## Konfigurasi `.env`
Salin `.env.example` menjadi `.env`, lalu sesuaikan:

| Variabel | Keterangan | Contoh |
|---|---|---|
| `LOCATION` | Slug lokasi OLX (area pencarian) | `surabaya-kota_g4000216` |
| `CATEGORY` | Slug kategori | `motor-bekas_c200` |
| `SEARCH_KEYWORDS` | Keyword tambahan, pisahkan koma; dijalankan setelah URL utama | `motor bekas,Motor` |
| `OUTPUT_CSV` | Nama file hasil | `sample_olx.csv` |
| `MAX_PAGES` | Batas halaman per URL | `3` |
| `MAX_RETRIES` | Percobaan ulang saat gagal/blokir | `3` |
| `PAGE_DELAY` | Jeda acak antar halaman (detik, `min,max`) | `5,9` |
| `RETRY_WAIT` | Jeda saat kena blokir OLX (`min,max`) | `25,50` |
| `DETAIL_DELAY` | Jeda acak antar halaman detail (`min,max`) | `1,3` |
| `MAX_DETAIL_ITEMS` | Jumlah item yang diambil detailnya (`none`/`all` = semua) | `10` |
| `OLX_EMAIL` / `OLX_PASSWORD` | Akun OLX agar nomor penjual bisa di-reveal; kosongkan untuk tanpa login | — |

URL utama OLX dibentuk otomatis dari `LOCATION` dan `CATEGORY`: `https://www.olx.co.id/{LOCATION}/{CATEGORY}`. Ganti `LOCATION` untuk pindah area (harus slug OLX yang valid).

Variabel Tokopedia (prefix sendiri, tidak bentrok dengan OLX):

| Variabel | Keterangan | Contoh |
|---|---|---|
| `TOKOPEDIA_SEARCH_KEYWORDS` | Keyword pencarian, pisahkan koma | `motor bekas surabaya,honda vario 125 bekas surabaya` |
| `TOKOPEDIA_LOCATION` | Nama kota persis seperti opsi filter "Lokasi" resmi Tokopedia (diterapkan otomatis, mis. `Surabaya` → URL `fcity=252`) | `Surabaya` |
| `TOKOPEDIA_MAX_SCROLLS` | Jumlah scroll (infinite scroll) per pencarian | `3` |
| `TOKOPEDIA_MAX_DETAIL_ITEMS` | Jumlah item yang diambil detailnya (`none`/`all` = semua) | `10` |
| `TOKOPEDIA_OUTPUT_CSV` | Nama file CSV Tokopedia (kolom sama dengan OLX) | `sample_tokopedia.csv` |

## Cara Menjalankan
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

## Alur Scraping
1. Login OLX (opsional tapi disarankan untuk nomor penjual).
2. Ambil daftar iklan dari URL utama per halaman (`?page=N`), dengan urutan normal/acak sesuai flag.
3. Jalankan pencarian keyword (`SEARCH_KEYWORDS`) setelah URL utama selesai.
4. Ambil detail produk + kontak penjual untuk `MAX_DETAIL_ITEMS` item pertama.
5. Dedupe berdasarkan `url`, lalu simpan ke CSV (UTF-8-SIG).

Khusus Tokopedia: buka URL search per keyword → terapkan filter "Lokasi" resmi (modal "Lihat selengkapnya", checkbox kota, Terapkan; URL hasil memuat `fcity=<id>`, dipakai ulang untuk keyword berikutnya) → scroll (infinite scroll, bukan `?page=N`) → ambil detail PDP untuk `TOKOPEDIA_MAX_DETAIL_ITEMS` item pertama. Nomor HP diambil sebagai fallback dari nomor yang ditulis penjual di deskripsi/judul dan dinormalisasi ke `+62...`.

## Format Kolom Output (`sample_olx.csv` & `sample_tokopedia.csv` — kolom sama)
- **Listing:** `source`, `title`, `price` (Int64), `year`, `location`, `posted_at`, `url`, `image_url`.
- **Detail produk:** `description`, `category_id`, `brand`, `model`, `transmission`, `mileage`, `body_type`, `engine_capacity`, `documents`, `ownership_status`.
- **Penjual/kontak:** `seller_type`, `seller_id`, `seller_name`, `seller_profile_url`, `seller_phone`, `seller_email`, `seller_verified`, `seller_bio`, `seller_about`, `seller_address`.

## Catatan & Keterbatasan
- Scraper menjalankan Chrome asli lalu attach via CDP; `playwright launch()` biasa memicu deteksi bot Akamai (nomor penjual gagal diambil).
- Nomor penjual tidak selalu tersedia (sebagian seller menyembunyikan nomor / API mengembalikan `null`).
- Nomor ditulis format `+62...`; Excel bisa membacanya sebagai angka/formula.
- Popup OLX (notifikasi/MoEngage) ditutup otomatis, tapi format kartu iklan bisa berubah sewaktu-waktu.
- Tokopedia tidak menampilkan nomor HP/email penjual (hanya Chat), jadi nomor diambil sebagai fallback dari nomor yang ditulis penjual di deskripsi/nama produk, dinormalisasi ke format `+62...` (mis. `0899 7895 858` → `+628997895858`); mayoritas item tetap kosong. `seller_email`/`seller_about` selalu kosong. Kolom lain diisi dari PDP: `ownership_status` = Kondisi (Baru/Bekas), `category_id` = kategori (jika ada), `seller_id` = username toko, `seller_profile_url` = halaman toko.
- Tokopedia memakai infinite scroll, bukan `?page=N`; `&page=2` tidak berfungsi. Filter lokasi resmi memakai parameter `fcity` (mis. `252` = Surabaya) yang diambil otomatis dari modal filter.
- Sebagian besar hasil pencarian "motor bekas" Tokopedia adalah aksesoris/sparepart, bukan unit kendaraan; pilih keyword spesifik untuk hasil unit.
- Jika terjadi error/penyesuaian lanjutan, baca `AGENTS.md` terlebih dahulu.

## Menambah Marketplace Lain
Buat file baru `scraper_<nama>.py` berisi subclass `BaseScraper` dari `scraper_core.py` (lihat `scraper_tokopedia.py` sebagai contoh), lalu override: `urls`/`search_urls()`, `start_url`, `profile_dir`, `csv_columns`, `detail_fields`, `login()`, `parse_listing_item()`, `extract_detail()`, dan bila perlu `enrich_contact()` / `scrape_page()`. Alur `run()` (Chrome CDP → login → listing → keyword → detail → simpan CSV) otomatis terpakai.
