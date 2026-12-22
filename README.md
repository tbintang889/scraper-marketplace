# Scraper Kendaraan OLX

Script otomatisasi *web scraping* menggunakan **Python**, **Playwright**, dan **Pandas** untuk mengambil data iklan kendaraan dari OLX, mengambil detail produk + kontak penjual, menghapus duplikat berdasarkan URL, dan menyimpannya ke format CSV.

## Struktur Proyek
- `scraper_olx.py` — Skrip utama *scraping*.
- `.env.example` / `.env` — Konfigurasi lokasi, kategori, keyword, batas halaman/item, delay, dan akun OLX.
- `test_olx.py` — Skrip uji coba lama untuk satu URL pencarian (belum mengikuti `.env`).
- `sample_olx.csv` — File keluaran hasil *scraping* dalam format CSV.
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

URL utama dibentuk otomatis dari `LOCATION` dan `CATEGORY`: `https://www.olx.co.id/{LOCATION}/{CATEGORY}`. Ganti `LOCATION` untuk pindah area (harus slug OLX yang valid).

## Cara Menjalankan
```bash
python scraper_olx.py                 # urutan halaman normal (1..MAX_PAGES)
python scraper_olx.py --random-pages  # urutan halaman diacak tiap URL
```
- `--random-pages` berguna agar item yang masuk daftar `MAX_DETAIL_ITEMS` bervariasi antar run.
- Biarkan jendela Chrome terbuka sampai proses selesai; hasil otomatis tersimpan ke `OUTPUT_CSV`.
- Login OLX dijalankan otomatis di awal bila kredensial diisi.
- Jika `python` tidak dikenali di Windows, gunakan path `python.exe` atau aktifkan virtual environment.

## Alur Scraping
1. Login OLX (opsional tapi disarankan untuk nomor penjual).
2. Ambil daftar iklan dari URL utama per halaman (`?page=N`), dengan urutan normal/acak sesuai flag.
3. Jalankan pencarian keyword (`SEARCH_KEYWORDS`) setelah URL utama selesai.
4. Ambil detail produk + kontak penjual untuk `MAX_DETAIL_ITEMS` item pertama.
5. Dedupe berdasarkan `url`, lalu simpan ke CSV.

## Format Kolom Output (`sample_olx.csv`)
- **Listing:** `source`, `title`, `price` (Int64), `year`, `location`, `posted_at`, `url`, `image_url`.
- **Detail produk:** `description`, `category_id`, `brand`, `model`, `transmission`, `mileage`, `body_type`, `engine_capacity`, `documents`, `ownership_status`.
- **Penjual/kontak:** `seller_type`, `seller_id`, `seller_name`, `seller_profile_url`, `seller_phone`, `seller_email`, `seller_verified`, `seller_bio`, `seller_about`, `seller_address`.

## Catatan & Keterbatasan
- Scraper menjalankan Chrome asli lalu attach via CDP; `playwright launch()` biasa memicu deteksi bot Akamai (nomor penjual gagal diambil).
- Nomor penjual tidak selalu tersedia (sebagian seller menyembunyikan nomor / API mengembalikan `null`).
- Nomor ditulis format `+62...`; Excel bisa membacanya sebagai angka/formula.
- Popup OLX (notifikasi/MoEngage) ditutup otomatis, tapi format kartu iklan bisa berubah sewaktu-waktu.
- Jika terjadi error/penyesuaian lanjutan, baca `AGENTS.md` terlebih dahulu.
