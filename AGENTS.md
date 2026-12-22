# AGENTS.md — Catatan Kerja & Skill Proyek Scraper OLX

Dokumen ini berisi pelajaran penting dari pengembangan scraper agar agent/developer berikutnya tidak mengulang kesalahan yang sama.

## Perintah Penting

```bash
pip install playwright pandas    # dependency (tanpa python-dotenv / requests)
python scraper_olx.py            # run normal (halaman urut 1..MAX_PAGES)
python scraper_olx.py --random-pages   # urutan halaman diacak tiap URL
python -m py_compile scraper_olx.py    # cek sintaks sebelum run
```

Tidak ada git repo dan tidak ada index CodeGraph di proyek ini.

## Arsitektur Singkat

1. `.env` dibaca oleh `load_env_file()` (parser stdlib, tanpa dependency) memakai `os.environ.setdefault`.
2. `LOCATION` + `CATEGORY` membentuk satu URL dasar: `https://www.olx.co.id/{LOCATION}/{CATEGORY}` (`URLS = [SEARCH_BASE]`).
3. Login OLX via `login_olx(page)` jika `OLX_EMAIL`/`OLX_PASSWORD` terisi.
4. `scrape_page()` mengambil halaman lewat `?page=N` (`page_url()`), bukan tombol "Muat lainnya" (tombol tidak bereaksi di automation). Jika `--random-pages`, nomor halaman 1..`MAX_PAGES` diacak per URL.
5. Setelah semua `URLS` selesai, `build_search_urls(SEARCH_KEYWORDS)` dijalankan (keyword search wajib setelah URL utama).
6. `enrich_rows_with_detail()` mengambil detail untuk `MAX_DETAIL_ITEMS` item pertama (None = semua), dengan cache `phone_by_seller` per `seller_id`.
7. Hasil dedupe berdasarkan `url`, reindex ke `CSV_COLUMNS`, simpan ke `OUTPUT_CSV` (UTF-8-SIG).

## Aturan Kritis (Jangan Diubah Tanpa Alasan)

### 1. Chrome asli via CDP — wajib untuk nomor penjual
- `p.chromium.launch()` / Playwright bawaan memicu deteksi bot Akamai: `GET /api/users/{id}?source=adpv` selalu **403 Access Denied**, sehingga nomor tidak pernah muncul.
- Solusi yang sudah terbukti: `launch_chrome_cdp(p)` menjalankan Chrome/Edge sistem dengan `--remote-debugging-port` + `--user-data-dir` sementara, lalu `p.chromium.connect_over_cdp(...)`.
- `headless=False` (jendela Chrome harus terlihat). Headless diblokir OLX.
- Jangan kembali ke `p.chromium.launch` atau `context.add_init_script` untuk mengakali `navigator.webdriver`; itu tidak menembus Akamai.
- Cleanup wajib lewat `finally: close_chrome_cdp(browser, proc, profile)` (matikan proses + hapus profile temp).
- Lokasi Chrome dicari di `CHROME_PATH`, `Program Files`, `Program Files (x86)`, lalu Edge.

### 2. Login & reveal nomor
- Popup notifikasi ("Tidak Dulu Ya") bisa menutupi tombol; `dismiss_notification_popup(page)` klik via JS. `login_olx` retry klik tombol email hingga input email terlihat.
- `fetch_seller_contact(page, seller_id)` mencoba `/api/users/{id}?source=adpv` dulu (berisi `phone` saat login), fallback `/api/users/{id}` untuk email/about. Ambil `phone`, `contact_mail_list[0]`, `about`.
- Fallback `reveal_phone(page)`: hapus `iframe[id^='moe-onsite-campaign']` + `div.oD_Fv`, unlock `body` overflow, JS click leaf `Tampilkan nomor`, lalu polling `PHONE_RE` dari body/tel/wa link. Jangan andalkan `locator.click()` biasa karena tertutup overlay MoEngage.
- Phone di-cache per `seller_id` agar seller yang sama tidak perlu reveal ulang dan baris duplikat tetap terisi.

### 3. Detail produk
- Detail diambil dari state inline `window.__APP` lewat `new Function` di `extract_detail()` — bukan scraping DOM.
- Kolom detail/kontak ada di `DETAIL_FIELDS`; urutan akhir CSV = `CSV_COLUMNS`. Jika menambah field, update `DETAIL_FIELDS`, `extract_detail`, dan pastikan `reindex` tetap jalan.

### 4. Parsing kartu listing
- `parse_listing_item()` memilih baris lokasi dengan prioritas kata kunci `KOTA`, `KAB`, atau `CITY_HINT` (diambil dari `LOCATION.split("-")[0]`), baru fallback `is_location_line()` (baris ber-koma < 60 char). Ini mencegah title/location tertukar.
- Judul = kandidat terpanjang yang bukan harga/tahun/lokasi/waktu posting.
- Masih ada kemungkinan quirk kalau format kartu OLX berubah; cek `location` di CSV setelah run.

### 5. .env & keamanan
- Semua konfigurasi ada di `.env`; template di `.env.example` (tanpa kredensial).
- `.env` berisi kredensial OLX plaintext — jangan dikirim/di-commit ke publik.
- Variabel: `LOCATION`, `CATEGORY`, `SEARCH_KEYWORDS` (pisah koma), `OUTPUT_CSV`, `MAX_PAGES`, `MAX_RETRIES`, `PAGE_DELAY` (`min,max`), `RETRY_WAIT`, `DETAIL_DELAY`, `MAX_DETAIL_ITEMS` (`none`/`all` = semua), `OLX_EMAIL`, `OLX_PASSWORD`.
- `LOCATION` harus slug OLX valid (contoh `surabaya-kota_g4000216`). Mengganti `LOCATION` mengganti area pencarian sekaligus `CITY_HINT`.

## Checklist Verifikasi Setelah Mengubah Scraper

- `python -m py_compile scraper_olx.py`
- Cek konfigurasi: `python -c "import scraper_olx as s; print(s.URLS, s.MAX_PAGES, s.MAX_DETAIL_ITEMS)"`
- Uji flag: `python scraper_olx.py --help`
- Uji satu item (opsional): panggil `launch_chrome_cdp` → `login_olx` → `fetch_detail`; pastikan `seller_phone` terisi format `+62...`.
- Setelah run penuh: cek `sample_olx.csv` jumlah baris, semua `location` mengandung nama kota, dan hitung `seller_phone`/`seller_email`/`seller_about` yang terisi.
- Jangan menambah dependency baru bila stdlib cukup (`.env` parser sengaja manual).

## Keterbatasan Diketahui

- Nomor penjual tidak selalu tersedia: sebagian seller menyembunyikan nomor / API mengembalikan `null` (run terakhir 5/10 item detail dapat nomor).
- Nomor ditulis `+62...` di CSV; Excel bisa menganggapnya angka/formula.
- `test_olx.py` adalah skrip uji lama yang belum mengikuti konfigurasi `.env`/CDP.
- `MAX_PAGES` besar + delay lama membuat run penuh bisa >10 menit; output Python bisa ter-buffer saat dijalankan di background.
