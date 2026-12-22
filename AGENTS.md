# AGENTS.md — Catatan Kerja & Skill Proyek Scraper Kendaraan (OLX + Tokopedia)

Dokumen ini berisi pelajaran penting dari pengembangan scraper agar agent/developer berikutnya tidak mengulang kesalahan yang sama.

## Perintah Penting

```bash
pip install playwright pandas    # dependency (tanpa python-dotenv / requests)
python scraper_olx.py                # run normal OLX (halaman urut 1..MAX_PAGES)
python scraper_olx.py --random-pages # urutan halaman OLX diacak tiap URL
python scraper_tokopedia.py          # run Tokopedia (scroll sesuai TOKOPEDIA_MAX_SCROLLS)
python -m py_compile scraper_core.py scraper_olx.py scraper_tokopedia.py
```

Repo git lokal ada (tidak ada index CodeGraph); `.env`, `__pycache__/`, `olx_profile/`, `tokopedia_profile/` masuk `.gitignore`.

## Arsitektur Singkat

- `scraper_core.py` — helper netral (`.env`, Chrome CDP, `page_url`, `is_blocked`, `reveal_phone`, `fetch_seller_contact`, `save_rows`, `parse_args`) + skema kolom bersama (`DETAIL_FIELDS`, `CSV_COLUMNS`) + `BaseScraper` yang memegang alur `run()`: Chrome CDP → login → URL utama → keyword → detail → simpan CSV. Hook `enrich_contact(page, detail, phone_by_seller)` default no-op.
- `scraper_olx.py` — konfigurasi `.env` OLX (level modul, tetap bisa diakses `import scraper_olx as s`) + `OlxScraper(BaseScraper)` berisi `login()`, `parse_listing_item()`, `extract_detail()`, `search_urls()`, `enrich_contact()` (kontak + reveal nomor).
- `scraper_tokopedia.py` — konfigurasi `TOKOPEDIA_*` + `TokopediaScraper(BaseScraper)` berisi `parse_listing_item()`, `extract_detail()`, `_apply_location_filter()`, `scrape_page()` (infinite scroll); tanpa login, nomor HP hanya fallback dari deskripsi/judul.
- Marketplace baru = subclass `BaseScraper` baru di file `scraper_<nama>.py`; jangan menaruh konfigurasi marketplace di core.

1. `.env` dibaca oleh `load_env_file()` (parser stdlib, tanpa dependency) memakai `os.environ.setdefault`.
2. `LOCATION` + `CATEGORY` membentuk satu URL dasar: `https://www.olx.co.id/{LOCATION}/{CATEGORY}` (`URLS = [SEARCH_BASE]`).
3. Login OLX via `OlxScraper.login(page)` jika `OLX_EMAIL`/`OLX_PASSWORD` terisi.
4. `BaseScraper.scrape_page()` mengambil halaman lewat `?page=N` (`page_url()`), bukan tombol "Muat lainnya" (tombol tidak bereaksi di automation). Jika `--random-pages`, nomor halaman 1..`MAX_PAGES` diacak per URL.
5. Setelah semua `URLS` selesai, `OlxScraper.search_urls()` (dari `build_search_urls(SEARCH_KEYWORDS)`) dijalankan (keyword search wajib setelah URL utama).
6. `BaseScraper.enrich_rows_with_detail()` mengambil detail untuk `MAX_DETAIL_ITEMS` item pertama (None = semua), dengan cache `phone_by_seller` per `seller_id`.
7. `save_rows()` dedupe berdasarkan `url`, reindex ke `CSV_COLUMNS`, simpan ke `OUTPUT_CSV` (UTF-8-SIG).

## Aturan Kritis (Jangan Diubah Tanpa Alasan)

### 1. Chrome asli via CDP — wajib untuk nomor penjual
- `p.chromium.launch()` / Playwright bawaan memicu deteksi bot Akamai: `GET /api/users/{id}?source=adpv` selalu **403 Access Denied**, sehingga nomor tidak pernah muncul.
- Solusi yang sudah terbukti: `launch_chrome_cdp(p, profile_dir, start_url)` menjalankan Chrome/Edge sistem dengan `--remote-debugging-port` + `--user-data-dir`, lalu `p.chromium.connect_over_cdp(...)`.
- `profile_dir` OLX = `olx_profile/` di folder proyek dan **persisten** (tidak dihapus saat close) agar sesi login tersimpan antar run. Jangan pindah ke profile temp tanpa alasan.
- `headless=False` (jendela Chrome harus terlihat). Headless diblokir OLX.
- Jangan kembali ke `p.chromium.launch` atau `context.add_init_script` untuk mengakali `navigator.webdriver`; itu tidak menembus Akamai.
- Cleanup wajib lewat `finally: close_chrome_cdp(browser, proc)` (tutup browser + matikan proses Chrome, profile TIDAK dihapus).
- Lokasi Chrome dicari di `CHROME_PATH`, `Program Files`, `Program Files (x86)`, lalu Edge.

### 2. Login & reveal nomor
- Popup notifikasi ("Tidak Dulu Ya") bisa menutupi tombol; `dismiss_notification_popup(page)` klik via JS. `OlxScraper.login()` retry klik tombol email hingga input email terlihat; jika sesi di `olx_profile/` masih aktif (tanpa tombol login & input password) langsung dianggap sudah login.
- `fetch_seller_contact(page, seller_id)` mencoba `/api/users/{id}?source=adpv` dulu (berisi `phone` saat login), fallback `/api/users/{id}` untuk email/about. Ambil `phone`, `contact_mail_list[0]`, `about`.
- Fallback `reveal_phone(page)`: hapus `iframe[id^='moe-onsite-campaign']` + `div.oD_Fv`, unlock `body` overflow, JS click leaf `Tampilkan nomor`, lalu polling `PHONE_RE` dari body/tel/wa link. Jangan andalkan `locator.click()` biasa karena tertutup overlay MoEngage.
- Phone di-cache per `seller_id` agar seller yang sama tidak perlu reveal ulang dan baris duplikat tetap terisi.

### 3. Detail produk
- Detail diambil dari state inline `window.__APP` lewat `new Function` di `OlxScraper.extract_detail()` — bukan scraping DOM.
- Kolom detail/kontak ada di `DETAIL_FIELDS`; urutan akhir CSV = `CSV_COLUMNS`. Jika menambah field, update `DETAIL_FIELDS`, `extract_detail`, dan pastikan `reindex` tetap jalan.

### 4. Parsing kartu listing
- `OlxScraper.parse_listing_item()` memilih baris lokasi dengan prioritas kata kunci `KOTA`, `KAB`, atau `CITY_HINT` (diambil dari `LOCATION.split("-")[0]`), baru fallback `is_location_line(line, CITY_HINT)` (baris ber-koma < 60 char). Ini mencegah title/location tertukar.
- Judul = kandidat terpanjang yang bukan harga/tahun/lokasi/waktu posting.
- Masih ada kemungkinan quirk kalau format kartu OLX berubah; cek `location` di CSV setelah run.

### 5. .env & keamanan
- Semua konfigurasi ada di `.env`; template di `.env.example` (tanpa kredensial).
- `.env` berisi kredensial OLX plaintext — jangan dikirim/di-commit ke publik.
- `olx_profile/` menyimpan cookie sesi login OLX — jangan dibagikan/di-commit juga.
- Variabel: `LOCATION`, `CATEGORY`, `SEARCH_KEYWORDS` (pisah koma), `OUTPUT_CSV`, `MAX_PAGES`, `MAX_RETRIES`, `PAGE_DELAY` (`min,max`), `RETRY_WAIT`, `DETAIL_DELAY`, `MAX_DETAIL_ITEMS` (`none`/`all` = semua), `OLX_EMAIL`, `OLX_PASSWORD`.
- `LOCATION` harus slug OLX valid (contoh `surabaya-kota_g4000216`). Mengganti `LOCATION` mengganti area pencarian sekaligus `CITY_HINT`.
- Variabel Tokopedia: `TOKOPEDIA_SEARCH_KEYWORDS`, `TOKOPEDIA_LOCATION`, `TOKOPEDIA_MAX_SCROLLS`, `TOKOPEDIA_MAX_DETAIL_ITEMS`, `TOKOPEDIA_OUTPUT_CSV`.
- `tokopedia_profile/` juga berisi data sesi browser (masuk `.gitignore`).

### 6. Tokopedia — filter lokasi resmi & infinite scroll
- **Filter lokasi resmi wajib benar-benar diterapkan**, bukan sekadar filter teks. Caranya: buka `[data-testid='lnkSRPSeeAllLocFilter']` → cari `input[name='fcity']` di `[data-testid='divFilterLocationModal']` yang `value`-nya sama persis dengan `TOKOPEDIA_LOCATION` (huruf besar/kecil diabaikan) → klik → klik `[data-testid='btnSRPApplySeeAllFilter']` → URL berubah memuat `fcity=<id>` (mis. `fcity=252` untuk `Surabaya`). Nilai `fcity` di-cache di `self.fcity` dan ditempel ke URL keyword berikutnya lewat `_with_fcity()`.
- Parameter `fcity=Surabaya` (nama, bukan id) **tidak** memfilter apa-apa; harus id angka hasil modal.
- Pencarian Tokopedia **bukan `?page=N`** (`&page=2` menghasilkan 0 kartu). Pakai scroll: `page.mouse.wheel(0, 3000)` tiap ronde (`max_scrolls` / `TOKOPEDIA_MAX_SCROLLS`), kartu dikumpulkan per ronde dan di-dedupe lewat `seen_urls`. Dengan `--random-pages`, jumlah ronde diacak 1..`max_scrolls`.
- URL produk di kartu membawa `?extParam=...`; `parse_listing_item()` memotong query (`url.split("?", 1)[0]`) agar dedupe stabil.
- Parsing kartu: harga = baris `Rp...` pertama (harga promo), judul = baris pertama yang bukan meta (`%`, `Rp`, rating, `Hemat`/`Bisa COD`/`terjual` dll), lokasi = baris non-meta terakhir, nama toko = baris non-meta kedua-terakhir. Jika `inner_text()` kosong/judul kosong, item dilewati.
- Detail PDP diambil via DOM: `lblPDPDetailProductName` (tidak dipakai kolom), `lblPDPInfoProduk` (`Kondisi:` → `ownership_status`, `Kategori:` → `category_id`), `lblPDPDescriptionProduk` → `description` (klik `btnPDPSeeMore` dulu), `llbPDPFooterShopName` → `seller_name`, segmen pertama path URL → `seller_id`, `seller_profile_url = https://www.tokopedia.com/<seller_id>`. Kategori fallback: link breadcrumb `nav a[href*='tokopedia.com/p/']` terakhir (bukan `lnkPDPDetailBreadcrumb`, itu `<ol>` berisi Home+judul).
- Tokopedia **tidak menampilkan nomor HP/email penjual** di halaman produk/toko (tidak ada tombol "Tampilkan nomor" seperti OLX; hanya Chat Penjual). Sebagai fallback, `TokopediaScraper.extract_detail()` mengambil nomor HP yang ditulis penjual di deskripsi + nama produk lewat `extract_phones()` → `seller_phone` dinormalisasi ke `+62...` (unik, dipisah `, `). Mayoritas item tetap kosong karena penjual tidak menulis nomor. `seller_email`, `seller_about` kosong. Kolom CSV tetap sama dengan OLX (`CSV_COLUMNS` di core).
- Normalisasi nomor (`normalize_phone` di core): buang non-digit, ubah awalan `0`/`62`/`+62` → `+62`, validasi panjang lokal 9..12 digit dan diawali `8`; tolak `Rp 8.500.000` dsb. Regex kandidat `PHONE_CANDIDATE_RE` tidak melintasi newline dan mendukung pemisah spasi/strip/titik/kurung.
- Tanpa login; `email`/`password` kelas kosong sehingga `BaseScraper.run()` tidak memanggil `login()`.
- Sebagian besar hasil keyword "motor bekas" adalah aksesoris/sparepart; pilih keyword spesifik unit agar data kendaraan relevan.

## Checklist Verifikasi Setelah Mengubah Scraper

- `python -m py_compile scraper_core.py scraper_olx.py scraper_tokopedia.py`
- Cek konfigurasi: `python -c "import scraper_olx as s; print(s.URLS, s.MAX_PAGES, s.MAX_DETAIL_ITEMS)"`
- Uji flag: `python scraper_olx.py --help` dan `python scraper_tokopedia.py --help`
- Uji normalisasi nomor: `python -c "from scraper_core import extract_phones; print(extract_phones('WA 0899 7895 858 / 0813-3333-4444'))"` → `+628997895858, +6281333334444`
- Uji ringkas Tokopedia: `TOKOPEDIA_MAX_SCROLLS=1`, `TOKOPEDIA_MAX_DETAIL_ITEMS=2`, satu keyword; pastikan log menampilkan `Filter lokasi resmi aktif: <kota> (fcity=...)`, semua `location` sesuai kota, 28 kolom, dan 2 baris detail terisi `category_id`/`ownership_status`/`seller_id`/`seller_name`/`seller_profile_url` (serta `seller_phone` bila nomor ditulis penjual).
- Uji satu item (opsional): `OlxScraper().login(page)` → `fetch_detail(page, {"url": ...})` (pakai `launch_chrome_cdp(p, OlxScraper.profile_dir, OlxScraper.start_url)`); pastikan `seller_phone` terisi format `+62...`.
- Setelah run penuh: cek `sample_olx.csv` jumlah baris, semua `location` mengandung nama kota, dan hitung `seller_phone`/`seller_email`/`seller_about` yang terisi.
- Jangan menambah dependency baru bila stdlib cukup (`.env` parser sengaja manual).

## Keterbatasan Diketahui

- Nomor penjual tidak selalu tersedia: sebagian seller menyembunyikan nomor / API mengembalikan `null` (run terakhir 5/10 item detail dapat nomor).
- Nomor ditulis `+62...` di CSV; Excel bisa menganggapnya angka/formula.
- `test_olx.py` adalah skrip uji lama yang belum mengikuti konfigurasi `.env`/CDP.
- Tokopedia: `seller_email`/`seller_about`/`brand`/`model`/`transmission`/`mileage`/`body_type`/`engine_capacity`/`documents`/`seller_type`/`seller_verified`/`seller_bio`/`seller_address` kosong (tidak tersedia di halaman Tokopedia); `seller_phone` hanya terisi bila penjual menulis nomor di deskripsi/judul produk (fallback `extract_phones`, dinormalisasi `+62...`); `category_id` bisa kosong jika PDP tidak mencantumkan kategori. Sebagian hasil pencarian berupa aksesoris/sparepart.
- `MAX_PAGES` besar + delay lama membuat run penuh bisa >10 menit; output Python bisa ter-buffer saat dijalankan di background.
