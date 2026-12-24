# Dashboard Scraper dan Distribusi Windows EXE — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: gunakan `executing-plans` untuk mengerjakan task berurutan. Gunakan `subagent-driven-development` hanya jika pengguna memilih delegasi. Checkbox menandai pekerjaan yang sudah dibuktikan, bukan sekadar kode yang sudah ditulis.

**Goal:** pengguna menjalankan scraper OLX/Tokopedia melalui dashboard lokal, menyaring harga, menyimpan CSV tanpa deskripsi, melihat hasil tersimpan, dan memakai aplikasi Windows tanpa instalasi Python.

**Architecture:** pertahankan `BaseScraper` dan subclass marketplace. Server standard library menjalankan satu subprocess worker melalui entry point aplikasi yang sama; worker menyimpan CSV sebelum server mempublikasikan hasil. HTML/CSS/JavaScript lokal menjadi UI, lalu PyInstaller mengemas aplikasi portable `onedir`.

**Tech Stack:** Python 3.10+ (sesuai syntax proyek), Playwright, pandas, `unittest`, `http.server`, `subprocess`, HTML/CSS/JavaScript, PyInstaller sebagai dependency build saja.

**Spec:** bagian “Desain yang disepakati” dalam dokumen ini merangkum persetujuan percakapan; dokumen ini menjadi spesifikasi sekaligus rencana eksekusi mandiri.

**Tanggal / urutan:** 2026-12-23 / 01.
**Status:** Fase 1–8 memiliki bukti pada ledger. Kandidat ZIP/EXE Fase 9 sudah tersedia dan smoke EXE live di mesin developer lulus; audit ulang artefak serta review akhir dicatat di bawah. Run sebelumnya lulus 61 tes offline + 4 tes browser; verifikasi pracommit berikutnya mengalami satu kegagalan tes launcher (lihat catatan di bawah). **Fase 10 belum selesai: acceptance Windows bersih tanpa Python belum tersedia; paket belum dinyatakan siap distribusi.** PATH bersih di mesin developer tidak menggantikan gate ini.

## Global Constraints

- TDD wajib untuk perubahan perilaku Python: RED → GREEN → REFACTOR. Buktikan RED disebabkan perilaku yang belum ada, bukan kesalahan setup/syntax.
- Catat per task: perintah tes, alasan kegagalan RED, hasil GREEN, dan hasil regresi. Jangan mengarang hasil pengujian.
- Tidak menambah dependency runtime; gunakan standard library dan dependency terpasang. PyInstaller hanya untuk build.
- Pertahankan CLI lama, Chrome/Edge sistem via CDP, browser terlihat, serta profil persisten.
- Jangan mengubah mekanisme login, reveal kontak, atau penanganan proteksi marketplace dalam pekerjaan ini.
- Jangan mengubah atau membundel `.env`, cookie, profil browser, CSV lama, maupun data pribadi pengembang.
- Pengaturan dashboard berlaku per job melalui environment subprocess, tidak menulis ulang `.env`.
- Server hanya lokal `127.0.0.1`; bukan layanan jaringan/publik.
- Satu job aktif per server. Jangan menjalankan CLI atau instance aplikasi lain dengan profil marketplace yang sama secara bersamaan; sampaikan batas ini pada UI dan petunjuk.
- Tidak ada commit/push otomatis. Jika pengguna meminta commit, buat commit terfokus setelah task terverifikasi dan stage hanya file terkait.

## Review Focus

1. Nol hasil tetap sukses: CSV berheader 27 kolom, hasil kosong yang jelas; diuji Task 1.2 dan 4.1.
2. Simpan gagal/CSV rusak tidak boleh sukses atau mengambil hasil run sebelumnya; diuji Task 1.2, 3.2, dan 6.1.
3. Dua request serentak hanya boleh membuat satu worker; diuji Task 3.2 dan 6.1.
4. Listing berisi HTML atau URL berbahaya tidak boleh dieksekusi; diuji acceptance browser Task 5.2 dan 6.2.
5. Manipulasi request/path dan mode frozen tidak boleh membuka file/command sembarang atau kehilangan data persisten; diuji Task 4.2, 8.1, dan 10.1.

---

## Desain yang Disepakati

### Hasil dan rentang harga

- Hapus `description` dari ekspor kedua marketplace: 28 menjadi 27 kolom, urutan kolom lain tetap.
- Tokopedia tetap membaca deskripsi sementara untuk `extract_phones()`, tetapi deskripsi tidak masuk CSV/tabel.
- Harga minimum/maksimum berupa integer rupiah nonnegatif; kosong berarti tanpa batas. Minimum tidak boleh melebihi maksimum; batas inklusif. Boolean dan pecahan bukan integer harga yang sah.
- Jika filter aktif, item tanpa harga dilewati. Tanpa filter, perilaku item tanpa harga tetap seperti sekarang.
- Filter bersama dijalankan setelah semua listing terkumpul, sebelum detail dan sebelum pemilihan `max_detail_items`.
- Filter ini lokal, bukan parameter filter resmi marketplace; halaman/scroll tetap membatasi cakupan. Harga listing bisa merupakan DP/cicilan, bukan harga tunai penuh.
- Tetap gunakan quoting CSV yang benar untuk koma, kutip, dan newline pada kolom lain. Jangan parsing CSV memakai `split(',')`.

### Dashboard dan penyimpanan

- Form: marketplace, keyword, lokasi, kategori OLX, halaman/scroll, batas detail, minimum/maksimum harga, dan opsi acak.
- Keyword Tokopedia wajib; OLX boleh kosong karena memiliki URL kategori utama. Lokasi OLX berupa slug, Tokopedia berupa nama kota sesuai filter yang sudah ada.
- Default aman dibaca server tanpa mengekspos email/password. Hanya field konfigurasi yang diizinkan dikirim ke browser.
- Status final job: `running`, `succeeded`, `failed`; tidak ada persentase palsu.
- Sukses hanya jika worker keluar 0, CSV job tersedia, dan header serta isinya dapat dibaca.
- Simpan ke `outputs/<job_id>/results.csv`, baru tampilkan hasil dan aktifkan unduhan. Unduhan menyajikan file tersebut, bukan ekspor ulang tabel.
- Tabel 50 baris per halaman, maksimum API 100; kolom tampilan: judul, harga, tahun, lokasi, penjual, nomor HP, tautan listing. CSV tetap memuat 27 kolom.
- Refresh dapat memulihkan job selama server masih hidup. Tidak ada histori setelah restart; file output tetap tersedia di disk.
- Tidak ada tombol batal, database, akun dashboard, hosting publik, tray icon, service, scheduler, atau installer pada versi pertama.

### Aplikasi EXE

- Distribusi ZIP portable berisi `ScraperKendaraan.exe`, `_internal/`, `.env.example`, dan `PETUNJUK.txt`.
- Pilih PyInstaller `onedir`; pengguna mengekstrak seluruh ZIP dan tidak memisahkan EXE dari folder pendukung.
- Mode normal membuka server dan browser. Mode internal `--run-scraper olx|tokopedia` menjalankan worker saja.
- Browser dibuka sesudah server siap. Coba port 8000; jika terpakai, pilih port lokal kosong dan tampilkan URL sebenarnya.
- Pengguna tidak membutuhkan Python, tetapi tetap membutuhkan Chrome/Edge dan akses internet.
- Aset bundle terpisah dari data pengguna. `.env`, `outputs/`, dan profil persisten berada di sebelah EXE; mode source memakai direktori proyek.
- Ekstrak ke folder writable, bukan Program Files. Jangan otomatis memindahkan/menghapus profil lama.
- Terminal tetap terlihat untuk URL, error startup, dan penutupan aplikasi. Menutup tab tidak menghentikan server.

### Alternatif yang Dipertimbangkan

- HTML pembaca CSV saja: paling kecil, tetapi tidak memenuhi kebutuhan menjalankan scraper dari halaman; tidak dipilih.
- HTML + server Python lokal: memakai scraper existing dan standard library; dipilih.
- Framework frontend/database: tidak diperlukan untuk satu pengguna dan satu job; tidak dipilih.
- EXE onefile: distribusi satu file, tetapi mengekstrak dependency saat startup dan menyulitkan pemisahan data; pilih ZIP onedir.

## Peta File

| File | Tanggung jawab |
|---|---|
| `scraper_core.py` | Skema CSV, filter harga bersama, kontrak keberhasilan simpan |
| `scraper_olx.py`, `scraper_tokopedia.py` | Konfigurasi harga, detail tanpa ekspor deskripsi, path persisten |
| `web_server.py` (baru) | Validasi setting, job tunggal, HTTP/API, pembacaan CSV |
| `launcher.py` (baru) | Dispatch dashboard/worker, startup browser, cleanup |
| `app_paths.py` (baru) | Lokasi aset dan data source/frozen |
| `web/index.html`, `web/app.js`, `web/style.css` (baru) | Form, status, tabel, unduhan |
| `tests/__init__.py` (baru) | Memungkinkan pemanggilan modul tes terarah |
| `tests/test_scraper_core.py`, `tests/test_scraper_details.py` (baru) | Skema, harga, simpan, fallback nomor |
| `tests/test_web_server.py`, `tests/test_launcher.py`, `tests/test_app_paths.py` (baru) | Job/API, dispatch, path |
| `ScraperKendaraan.spec`, `build.ps1`, `requirements-build.txt`, `PETUNJUK.txt` (baru) | Packaging dan petunjuk distribusi |
| `.env.example`, `.gitignore`, `README.md`, `AGENTS.md` | Konfigurasi dan dokumentasi |

Jangan menghapus/mengubah `test_olx.py`; itu skrip live lama, bukan suite regresi. Jalankan discovery hanya di `tests/`.

## Pola TDD Setiap Task

1. Tulis tes dengan nama/kasus yang disebutkan task.
2. Jalankan perintah tes task dan catat RED yang relevan.
3. Implementasikan kontrak minimum task.
4. Jalankan ulang sampai GREEN.
5. Refactor bila perlu; jalankan `python -m unittest discover -s tests -v` sebagai regresi.

Checklist task di bawah mengikuti pola ini. Tes UI manual dan acceptance EXE adalah bukti tambahan, bukan pengganti tes perilaku Python.

---

## Fase 1 — Kontrak CSV

### Task 1.1 — Hapus deskripsi ekspor, pertahankan ekstraksi nomor

**Files:** modifikasi core dan kedua scraper; buat `tests/__init__.py`, `tests/test_scraper_core.py`, `tests/test_scraper_details.py`.
**Interfaces:** `CSV_COLUMNS` berisi 27 nama unik tanpa `description`; `extract_detail(page) -> dict` tidak mengembalikan deskripsi, tetapi nomor Tokopedia tetap dihitung dari deskripsi.

- [x] RED: `test_csv_schema_has_27_columns_without_description`; assert jumlah 27, urutan selain deskripsi sama dengan skema lama.
- [x] RED: `test_tokopedia_phone_survives_description_removal`; fake page memberi deskripsi `WA 0813-3333-4444`, assert `seller_phone == '+6281333334444'` dan `description` tidak ada pada detail.
- [x] Run: `python -m unittest tests.test_scraper_core tests.test_scraper_details -v`; RED 3 kegagalan karena description masih diekspor/dikembalikan.
- [x] Hapus field dari skema dan return detail OLX/Tokopedia; pertahankan pembacaan deskripsi Tokopedia.
- [x] GREEN dan regresi; 3 tes lulus, termasuk round-trip koma, kutip, newline dan nomor HP melalui CSV reader.

### Task 1.2 — Kontrak penyimpanan yang dapat dipercaya

**Files:** `scraper_core.py`, `tests/test_scraper_core.py`.
**Interfaces:** `save_rows(rows, columns, output_csv, *, allow_fallback: bool = True) -> pd.DataFrame`; DataFrame sukses memiliki `attrs['output_csv']` berisi path aktual. `BaseScraper.allow_csv_fallback = True` diteruskan ke fungsi ini.

- [x] RED: tes sukses utama, fallback sukses, kedua tujuan gagal harus raise, fallback nonaktif harus raise, dan CSV kosong tetap memiliki 27 header.
- [x] Run: `python -m unittest discover -s tests -v`; RED 4 failure dan 1 error (parameter allow_fallback belum tersedia), 4 tes existing/karakterisasi lulus.
- [x] Pertahankan return DataFrame dan fallback CLI; jangan menelan error ketika semua penulisan gagal. Catat path hanya setelah sukses.
- [x] GREEN dan regresi; 9 tes lulus, pesan sukses tidak muncul ketika seluruh penulisan gagal, flag BaseScraper diteruskan ke penyimpanan nyata.

**Ruling Fase 1:** tes penyimpanan dipisah ke `tests/test_csv_saving.py` agar skema dan kegagalan I/O tetap terfokus; command regresi memakai discovery seluruh `tests/`. Pembuatan nama fallback memakai `Path.with_name`, bukan replace seluruh path, agar direktori bernama `.csv` tidak ikut berubah. Tidak ada commit atau pengujian marketplace langsung.

## Fase 2 — Rentang Harga Bersama

### Task 2.1 — Validasi dan filter sebelum detail

**Files:** `scraper_core.py`, `tests/test_scraper_core.py`.
**Interfaces:** `validate_price_range(min_price: int | None, max_price: int | None) -> None`; `filter_rows_by_price(rows: list[dict], min_price: int | None, max_price: int | None) -> list[dict]`; atribut BaseScraper `min_price`, `max_price`, default `None`.

- [x] RED: tes tanpa batas; hanya minimum/maksimum; batas `5000000` dan `15000000` ikut; harga di luar batas ditolak; harga None mengikuti aturan filter.
- [x] RED: negatif, boolean, float, dan minimum lebih besar dari maksimum menghasilkan `ValueError`.
- [x] RED: dengan fake browser, buktikan validasi terjadi sebelum membuka Chrome dan detail hanya menerima hasil filter; batas detail dihitung setelah filter.
- [x] Run: `python -m unittest tests.test_price_filter -v`; RED 2 failure integrasi dan 13 error subtest karena helper belum ada.
- [x] Implementasi di core; panggil setelah seluruh listing terkumpul, sebelum detail. Jangan ubah penghentian pagination berdasarkan hasil filter.
- [x] GREEN dan regresi; 13/13 tes saat Task 2.1 selesai, log jumlah sebelum/sesudah filter.

### Task 2.2 — Konfigurasi marketplace dan CLI

**Files:** kedua scraper, `.env.example`, `tests/test_scraper_core.py`.
**Interfaces:** `MIN_PRICE`, `MAX_PRICE`, `TOKOPEDIA_MIN_PRICE`, `TOKOPEDIA_MAX_PRICE` kosong berarti None; hanya integer rupiah nonnegatif diterima. `CSV_ALLOW_FALLBACK` default `1`, dashboard memakai `0`; nilai selain `0`/`1` ditolak.

- [x] RED: tes environment kosong, valid, format salah, dan konfigurasi kedua marketplace; gunakan environment terisolasi tanpa membaca kredensial asli.
- [x] Run: `python -m unittest tests.test_price_config -v`; RED 40 failure subtest karena environment belum dibaca/divalidasi; default existing sudah lulus sebagai tes karakterisasi.
- [x] Hubungkan konfigurasi pada atribut scraper; helper `env_price` hanya menerima digit ASCII setelah trim, kosong menjadi None; `env_bool` menerima 0/1 saja.
- [x] GREEN dan regresi; `python -m unittest discover -s tests -v`: 17/17 PASS; kedua CLI `--help` dan py_compile ketiga scraper exit 0.

**Ruling Fase 2:** tes harga dan konfigurasi dipisah ke `tests/test_price_filter.py` dan `tests/test_price_config.py` agar tes skema tidak membesar; suite tetap discovery `tests/`. Konfigurasi angka salah ditolak saat import, rentang terbalik ditolak oleh `run()` sebelum browser dibuka. Filter tidak menambah parameter marketplace atau mengubah pagination. Tidak ada perubahan `.env` asli, commit, atau live test.

## Fase 3 — Pengaturan dan Worker

### Task 3.1 — Validasi form dan environment per job

**Files:** buat `web_server.py`, `tests/test_web_server.py`.
**Interfaces:** `validate_settings(payload: dict) -> dict`; `build_scraper_env(settings: dict, output_csv: Path) -> dict[str, str]`.

Payload yang diizinkan: `marketplace`, `keywords`, `location`, `category`, `max_rounds`, `max_detail_items`, `min_price`, `max_price`, `random_pages`. Marketplace `olx|tokopedia`; angka harus bertipe integer JSON, bukan boolean; `max_rounds >= 1`; `max_detail_items` null atau integer >= 0; harga null atau integer sesuai Task 2.1; `random_pages` boolean. Teks di-strip, panjang tiap field maksimum 2000 karakter; lokasi wajib, kategori wajib untuk OLX, keyword wajib untuk Tokopedia.

- [ ] RED: payload valid kedua marketplace, field asing, marketplace asing, rentang salah, tipe salah, dan path output dari pengguna ditolak.
- [ ] Run: `python -m unittest tests.test_web_server -v`.
- [ ] Buat environment salinan untuk worker; override hanya konfigurasi yang diizinkan, output server-generated, dan `CSV_ALLOW_FALLBACK=0`; jangan memodifikasi environment proses utama atau `.env`.
- [ ] GREEN dan regresi; pastikan email/password tidak masuk respons API.

### Task 3.2 — Job tunggal dan verifikasi hasil

**Files:** `web_server.py`, `.gitignore`, `tests/test_web_server.py`.
**Interfaces:** `JobManager.start_job(settings: dict) -> dict`; `get_job(job_id: str) -> dict`; `current_job() -> dict | None`; `shutdown() -> None`. Status publik berisi id, status, jumlah baris setelah sukses, dan pesan aman; bukan path absolut, command, credential, atau raw log.

- [ ] RED: dua start serentak hanya satu sukses; start kedua konflik; Popen gagal; exit nonzero; file hilang; header salah; CSV rusak; hasil kosong sukses.
- [ ] Run: `python -m unittest tests.test_web_server -v`.
- [ ] Lock pemilihan job aktif; gunakan worker thread untuk menunggu subprocess tanpa memblokir HTTP.
- [ ] Output unik `outputs/<job_id>/results.csv`; abaikan `outputs/` di Git. Jangan menimpa CSV lama.
- [ ] Gunakan command Task 3.3, `shell=False`, argumen list, cwd direktori data; jangan PIPE stdout/stderr tanpa pembaca karena dapat deadlock. Tampilkan log hanya di terminal lokal, bukan API.
- [ ] Beri sukses hanya setelah exit 0 dan seluruh CSV dapat diparse dengan header persis `CSV_COLUMNS`; CSV parser mode strict dan jumlah field setiap record harus sesuai header.
- [ ] GREEN dan regresi; tes file run sebelumnya tidak pernah dipakai untuk job baru.

### Task 3.3 — Entry point source dan frozen

**Files:** buat `launcher.py`, `tests/test_launcher.py`; hubungkan `web_server.py`.
**Interfaces:** `build_worker_command(marketplace: str, random_pages: bool) -> list[str]`; `main(argv: list[str] | None = None) -> int`.

- [ ] RED: source command menggunakan `sys.executable` dan path absolut `launcher.py`; frozen command memakai EXE yang sama; hanya marketplace allowlist diterima.
- [ ] RED: mode `--run-scraper olx|tokopedia` tidak memulai server/browser; `--random-pages` diteruskan; error worker menghasilkan exit nonzero.
- [ ] Run: `python -m unittest tests.test_launcher -v`.
- [ ] Implementasikan dispatch; impor scraper di dalam cabang worker setelah environment tersedia. Mode normal mengimpor server secara lazy agar tidak ada circular import saat modul dimuat.
- [ ] GREEN dan regresi; CLI scraper langsung tetap tersedia.

## Fase 4 — API Lokal

### Task 4.1 — Endpoint status, hasil, dan unduhan

**Files:** `web_server.py`, `tests/test_web_server.py`.
**Interfaces:** `create_server(host: str, port: int, manager: JobManager) -> ThreadingHTTPServer`; GET `/`, `/api/defaults`, `/api/jobs/current`, `/api/jobs/<id>`, `/api/jobs/<id>/rows?offset=0&limit=50`, `/api/jobs/<id>/download`; POST `/api/jobs`.

- [x] RED: uji lewat HTTP server di port sementara; start 202; invalid 400; unknown 404; job aktif/belum siap 409; create/get/current/rows/download sukses.
- [x] RED: offset nonnegatif, limit 1..100; nomor HP dan field teks tetap string; hasil kosong memiliki total 0 dan rows kosong.
- [x] Run: `python -m unittest tests.test_web_server -v`.
- [x] Baca CSV menggunakan `csv.DictReader` UTF-8-SIG; rows response `{columns, rows, total, offset, limit}`; paginasi dilakukan server. Unduh file job asli dengan Content-Disposition attachment.
- [x] Defaults hanya allowlist konfigurasi; jangan import modul marketplace di server untuk mengambil default. Baca `.env` melalui helper existing dan pilih field aman; integrasi path Task 8.1 masih ditunda sesuai ruling di bawah.
- [x] GREEN dan regresi; tidak ada data final sebelum job sukses.

### Task 4.2 — Trust boundary server

**Files:** `web_server.py`, `tests/test_web_server.py`.

- [x] RED: POST tanpa token/Origin yang sesuai ditolak; Host asing ditolak; body >16384 byte menghasilkan 413; JSON rusak 400; path traversal/unknown job tidak membaca file.
- [x] Run: `python -m unittest tests.test_web_server -v`.
- [x] Bind hanya loopback; validasi Host persis alamat/port server; POST mewajibkan Origin dashboard dan header `X-CSRF-Token` acak per server. Token tersedia dari `/api/defaults` same-origin; jangan aktifkan CORS.
- [x] Sajikan aset dari allowlist `/`, `/app.js`, `/style.css`, bukan direktori proyek; gunakan ID job yang tersimpan untuk unduhan, bukan path request.
- [x] Tambahkan CSP same-origin, `X-Content-Type-Options: nosniff`, dan no-store untuk API yang memuat hasil.
- [x] GREEN dan regresi; error API aman tanpa traceback/credential/path internal.

**Ledger Fase 4 (2026-12-23):** lingkup hanya Task 4.1–4.2; tidak menjalankan fase selanjutnya atau mengklaim bukti RED fase sebelumnya.

- Pre-flight: Task 4.1 memakai `JobManager`/validasi/worker Fase 3 existing; baseline `python -m unittest discover -s tests -v` → exit 0, 31/31 PASS. Task 4.2 membatasi semua route Task 4.1; token ada pada defaults, Host/Origin memakai port aktual dari bind sementara.
- RED bersama 4.1–4.2: `python -m unittest tests.test_web_server -v` → exit 1, 12 FAIL HTTP karena `create_server` belum tersedia; 5 tes settings existing PASS.
- Task 4.1: complete — command yang sama → exit 0, 17/17 PASS; HTTP nyata dengan manager/CSV nyata dan subprocess tiruan, tanpa browser/internet. Termasuk kutip/koma/newline, nomor +62, harga berawalan nol, pagination, kosong, failed/running, dan unduhan byte-identik.
- Task 4.2: complete — command yang sama → exit 0, 17/17 PASS; batas body, JSON/UTF-8 rusak, Host/Origin/token, traversal, allowlist aset, security headers dan safe error terbukti lewat HTTP.
- Regresi: `python -m unittest discover -s tests -v` → exit 0, 43/43 PASS. `python -m py_compile web_server.py launcher.py` → exit 0.
- Kompatibilitas: `python scraper_olx.py --help` dan `python scraper_tokopedia.py --help` → keduanya exit 0. Tidak ada live scrape, perubahan `.env` asli, sample CSV, profil, atau dependency baru.
- Ruling: lanjut di checkout branch wajib `feat/dashboard-scraper-exe` yang memuat perubahan fase sebelumnya belum di-commit — memindah ke worktree baru akan kehilangan dependensi uncommitted; tidak reset, pindah branch, commit atau push. Biaya jika salah: isolasi task bergantung pada review file terarah, bukan commit terpisah.
- Ruling: Task 8.1 ternyata belum tersedia meski urutan plan mengharapkannya sebelum Fase 3 — Fase 4 memakai helper `.env` existing dan path aset source, tidak memperluas permintaan ke path frozen. Biaya jika salah: server ini belum siap distribusi EXE; Task 8.1 tetap gate sebelum build.
- Ruling: route aset sudah siap tetapi `web/` baru dibuat pada Fase 5 — tes memakai aset fixture sementara dan file aset yang belum ada menghasilkan 404 aman. Biaya jika salah: dashboard belum dapat dipakai pengguna sampai Fase 5 dan startup Task 8.2 selesai.
- Final review Fase 4: reviewer independen tidak menemukan Critical/Important/Minor. Reviewer menjalankan 22 tes terarah dan 43 tes regresi dengan summary OK. Ruling atas bagian yang ditunda reviewer: keamanan rendering/aksesibilitas menjadi Fase 5; startup/path frozen menjadi Fase 8; distribusi/live marketplace tetap acceptance berikutnya. Bukti RED historis tidak disimpulkan ulang dari source. Biaya jika salah: belum ada bukti aplikasi end-to-end atau EXE/no-Python, dan tidak ada klaim kesiapan distribusi.

## Fase 5 — Dashboard HTML

### Task 5.1 — Form dan aksesibilitas

**Files:** buat `web/index.html`, `web/style.css`.

- [x] Buat form sesuai kontrak Task 3.1, label terhubung, fokus keyboard terlihat, pesan kesalahan dekat field, serta area status `aria-live`.
- [x] Field marketplace menampilkan halaman vs scroll dan kategori khusus OLX; bantu pengguna dengan contoh slug OLX/nama kota Tokopedia.
- [x] Kosong batas detail berarti semua; jelaskan 0 berarti tanpa detail, input rupiah tanpa separator, dan harga listing bisa berupa DP/cicilan.
- [x] Gunakan aset lokal tanpa CDN; layout desktop/mobile, tabel dapat digeser horizontal.
- [x] Periksa label, navigasi keyboard, lebar mobile, dan field dinamis; inspeksi screenshot desktop/mobile serta tes browser nyata dicatat di ledger, bukan klaim unit test atau uji screen reader manual.

### Task 5.2 — Submit, polling, tabel, unduhan

**Files:** buat `web/app.js`; sesuaikan HTML/CSS.

- [x] Ambil defaults/token, submit job, nonaktifkan Mulai saat running; server tetap sumber kebenaran untuk konflik.
- [x] Poll setiap 2 detik dengan request berikutnya dijadwalkan setelah request sebelumnya selesai; hentikan pada status terminal. Refresh mengambil current job.
- [x] Setelah sukses, ambil rows dan aktifkan unduhan; format rupiah hanya pada tampilan, bukan mengubah file CSV.
- [x] Render teks memakai `textContent`; tautan hanya http/https dengan `rel=noopener noreferrer`; jangan muat image eksternal otomatis.
- [x] Tangani kosong, error input, jaringan putus, job gagal, dan server tidak terjangkau. Jangan tampilkan hasil lama sebagai hasil job berjalan/gagal.
- [x] Tes browser dengan fixture `<img src=x onerror=alert(1)>`, URL `javascript:alert(1)`, dua tab, refresh, dan putus koneksi; teks tidak berjalan dan tidak ada worker ganda.

**Ledger Fase 5 (2026-12-23):** Task 5.1–5.2; desain existing tetap HTML/CSS/JavaScript lokal, tanpa framework/CDN/dependency baru.

- Pre-flight: form mengikuti payload Fase 3; UI memakai defaults `{settings: {olx, tokopedia}, csrf_token}` dan endpoint Fase 4. Server tetap otoritas satu worker dan status sukses setelah CSV valid. Tidak ada perubahan backend/launcher pada fase ini.
- RED: `python -m unittest tests.browser_dashboard -v` → exit 1, 4 FAIL; Chrome sistem membuka HTTP nyata tetapi `/` masih 404 dan tombol Mulai belum tersedia.
- Task 5.1: complete — label/helper, field marketplace dinamis, error dekat field, fokus error/Tab, status live, viewport 390px tanpa overflow halaman; tes browser GREEN dan inspeksi visual screenshot desktop 1440px/mobile 390px.
- Task 5.2: complete — command browser yang sama → exit 0, 4/4 PASS; worker tiruan tetapi server, manager, CSV, browser dan unduhan nyata. Mencakup 51 baris/paginasi 50, kutip/teks HTML sebagai teks, URL javascript ditolak, tidak ada elemen image/dialog, nomor +62, rupiah, byte CSV identik, dua tab hanya satu worker, refresh running, hasil kosong, gagal setelah sukses dan offline/retry tanpa POST ulang.
- Regresi: `python -m unittest discover -s tests -v` → exit 0, 43/43 PASS; `node --check web/app.js` → exit 0.
- Bukti visual sementara: `C:\Users\Toshiba\AppData\Local\Temp\opencode\dashboard-desktop.png` dan `dashboard-mobile.png`, dibuka dan diperiksa; panel/label terbaca, layout mobile satu kolom. Keyboard diuji lewat Playwright, belum melalui screen reader atau perangkat mobile fisik.
- Ruling: tes browser ditempatkan di `tests/browser_dashboard.py` dan dijalankan eksplisit — discovery `tests/test_*.py` tetap tidak membutuhkan browser sesuai kontrak suite offline. Biaya jika salah: pengujian UI harus dijalankan terpisah dan dapat skip bila Chrome/Edge sistem tidak ditemukan.
- Ruling: memakai desain/plan yang sudah disepakati, melanjutkan branch fitur existing tanpa commit atau worktree baru — tidak mengulang keputusan stack/tampilan sebagai proses terpisah. Biaya jika salah: desain visual memakai keputusan implementer (hijau netral, desktop dua kolom/mobile satu kolom), bukan mockup baru yang disetujui tersendiri.
- Ruling: wiring mode normal `python launcher.py` tetap Task 8.2, bukan perluasan Fase 5 — browser acceptance memulai `create_server` langsung dengan fixture. Biaya jika salah: halaman/API sudah teruji, tetapi perintah launcher normal belum bisa membuka dashboard; tidak mengklaim source smoke test Fase 6.2 atau kesiapan distribusi.
- Final review Fase 5: reviewer independen menyatakan Ship, tanpa temuan Critical/Important/Minor; `node --check` juga dijalankan reviewer. Reviewer tidak dapat mengulang tes browser karena interpreter sesinya tidak memuat Playwright; bukan bukti tes browser independen.
- Verifikasi akhir executor setelah review: `python -m unittest tests.browser_dashboard -v` → exit 0, 4/4 PASS (19.778 detik); `python -m unittest discover -s tests -v` → exit 0, 43/43 PASS (7.460 detik). Chrome sistem 153.0.8010.48, profil automation terisolasi, tidak memakai profil marketplace.
- Screenshot hasil terisi juga diperiksa: `dashboard-results-desktop.png` / `dashboard-results-mobile.png` pada direktori temp yang sama; kolom tabel mobile bergeser di dalam panel, bukan membuat halaman melebar.
- Final Ruling: bagian yang tidak dinilai reviewer (startup/path frozen, packaging, live marketplace dan data asli) tetap di luar fase UI — tidak menyentuh kredensial/profil/CSV pengguna untuk melengkapi review. Biaya jika salah: bukti saat ini hanya alur UI dengan worker fixture; live scraping, distribusi dan aksesibilitas screen reader belum terbukti. Tidak ada minor yang ditunda dari review ini.

## Fase 6 — Integrasi dan Regresi

### Task 6.1 — Alur otomatis tanpa marketplace

**Files:** suite `tests/`.

- [x] RED sebelum menambah perbaikan yang ditemukan: gunakan worker/CSV tiruan untuk request → job → file tersimpan → rows → unduhan.
- [x] Uji dua job berurutan, gagal setelah sukses, CSV berkoma/kutip/newline, nomor +62, permission error, output hilang/rusak, dan hasil kosong.
- [x] Jalankan `python -m unittest discover -s tests -v`; final 56/56 PASS tanpa Chrome dan tanpa internet.
- [x] Uji bytes unduhan identik dengan file CSV job dan status/error API tidak membocorkan kredensial. Raw log hanya terminal lokal, bukan endpoint publik.

### Task 6.2 — Smoke test source dan browser

- [x] Run `python -m py_compile scraper_core.py scraper_olx.py scraper_tokopedia.py web_server.py launcher.py app_paths.py` setelah semua file terkait tersedia; exit 0.
- [x] Run `python scraper_olx.py --help` dan `python scraper_tokopedia.py --help`; keduanya exit 0.
- [x] Run `python launcher.py`; HTTP200 dan normal shutdown exit0. Refresh/save-before-show dibuktikan acceptance browser/HTTP terpisah.
- [x] Dengan izin pengguna, smoke test per marketplace: satu halaman OLX tanpa keyword tambahan/satu scroll Tokopedia, maksimal dua detail, output unik; sample lama tidak ditimpa.
- [x] Cocokkan 27 kolom, jumlah hasil API/tabel, nomor Tokopedia dari fixture, serta byte unduhan. Run live ini tanpa batas harga aktif; batas inklusif tetap dibuktikan unit test dan smoke Fase 2, bukan diklaim ulang.
- [x] Run live tidak diblokir; tidak mengubah login/reveal/proteksi marketplace. Nomor Tokopedia kosong pada dua detail live, bukan bukti fallback pada listing berisi nomor; fallback tetap dibuktikan fixture.

## Fase 7 — Dokumentasi Operasional

### Task 7.1 — Perbarui kontrak proyek

**Files:** `README.md`, `AGENTS.md`, `.env.example`, `PETUNJUK.txt`.

- [x] Dokumentasikan dashboard via `python launcher.py`, CLI lama, konfigurasi harga, skema 27 kolom, dan pembacaan deskripsi sementara Tokopedia.
- [x] Jelaskan simpan dahulu → tampilkan, folder output unik, tidak ada histori setelah restart, terminal harus tetap terbuka, dan menutup tab bukan menutup server.
- [x] Jelaskan batas satu instance/profil, login OLX via `.env`/profil existing, kebutuhan Chrome/Edge, batas DP/cicilan, dan batas cakupan halaman/scroll.
- [x] Jelaskan CSV berisi input penjual yang tidak tepercaya: impor nomor sebagai teks di Excel dan jangan mengaktifkan formula; penghapusan deskripsi tidak menghapus seluruh risiko formula CSV.
- [x] Jangan otomatis menyanitasi/mengubah nilai CSV yang sudah menjadi kontrak tanpa persetujuan perubahan format.

**Ledger Fase 6–7 + prasyarat (2026-12-23):** urutan aktual 8.1 → 8.2 → 6.1 → 6.2 → 7.1, atas persetujuan pengguna menambahkan dua prasyarat dan menjalankan live test.

- Pre-flight: 6.2/7.1 memerlukan launcher normal dan path bersama yang belum ada. Pengguna memilih “Sertakan prasyarat”, bukan melewati gate. Branch tetap `feat/dashboard-scraper-exe`, perubahan existing belum di-commit dipertahankan; tidak push/commit/worktree baru.
- Task 8.1 RED: `python -m unittest tests.test_app_paths -v` → 5 FAIL karena modul path source/frozen belum ada. GREEN/regresi discovery → 48/48 PASS. `app_paths` memusatkan data/aset, `.env`, profil kedua scraper, output relatif CLI, manager default root dan aset server. Probe temp tidak menyentuh data pengguna.
- Task 8.2 RED: `python -m unittest tests.test_launcher tests.test_jobs -v` → 3 FAIL (launcher belum tersedia dan shutdown belum mencoba signal kooperatif). GREEN/regresi → 51/51 PASS. Test startup mencakup listen sebelum browser, port busy fallback, error browser tidak menghentikan server, output error aman.
- Task 6.1 RED: `python -m unittest tests.test_web_server -v` → 1 FAIL, file UTF-8 rusak menghasilkan 400 bukan 409. Root cause: `UnicodeError` adalah subclass `ValueError`, tertangkap handler parameter lebih dahulu; urutan handler diperbaiki. Fixture subprocess memakai dispatch worker aktual dan save_rows nyata, tanpa marketplace/internet. Dua job berurutan/gagal tidak mengembalikan CSV lama; permission/missing/malformed/empty teruji.
- Task 8.2 smoke proses RED: `python -m unittest tests.test_launcher_process -v` → 1 FAIL exit launcher 3221225786 saat Ctrl+Break Windows. Handler SIGBREAK hanya dipasang pada worker, bukan launcher normal; dipindahkan sebelum dispatch. GREEN: proses launcher/worker/child berhenti normal dan proses sentinel terpisah tetap hidup. Fixture child bukan Chrome; browser/profil asli tidak dipakai dalam tes offline.
- Task 6.1 complete: `python -m unittest discover -s tests -v` → exit0, 55/55 PASS (27.254 detik, termasuk source process smoke Windows). `python -m unittest tests.browser_dashboard -v` → exit0, 4/4 PASS (20.485 detik). Parser CSV, +62, koma/kutip/newline, validasi header/field/encoding, unduhan byte-identik dan safe error tetap teruji.
- Task 6.2 source: compile keenam modul exit0; kedua CLI --help exit0. Script sementara `smoke_phase6_launcher.py` menjalankan `python launcher.py` asli, browser opener normal, HTTP200 di `http://127.0.0.1:8000`, lalu Ctrl+Break exit0. Log di `C:\Users\Toshiba\AppData\Local\Temp\opencode\phase6_launcher.log`.
- Task 6.2 live: dijalankan berurutan lewat POST API → launcher worker nyata → CSV → rows/download → dashboard browser. OLX job `aa5ab3bfb0e04c0b9dab844c81d20f22`: 20 hasil, 2 detail, 2 nomor; Tokopedia job `5383c43702e846b1a588c077d74f3efd`: 89 hasil, 2 detail, 0 nomor. Filter lokasi resmi Surabaya fcity=252 tercatat. Keduanya status succeeded, 27 kolom tanpa description, total API/tabel cocok, unduhan identik file asli. Output pada `outputs/<id>/results.csv`, diverifikasi di-ignore Git. Profil login bisa diperbarui browser sesuai izin; tidak menulis `.env` atau sample lama.
- Bukti live lokal: `C:\Users\Toshiba\AppData\Local\Temp\opencode\smoke_phase6_live.py`, `phase6_live_proof.json`, `phase6_live_olx.log`, `phase6_live_tokopedia.log`, serta screenshot dengan nama `.png` senada. Log/screenshot/CSV dapat memuat data penjual/sesi, tidak disalin ke dokumen atau Git. Lingkungan Windows 11 build26100, Python3.15; Chrome sistem153 (bukti Fase5). Bukti ini bukan no-Python acceptance.
- Task 7.1 complete: README, AGENTS, .env.example dan PETUNJUK.txt diperbarui. Kontrak kosong detail form=semua berbeda dengan `.env` kosong=default10 dinyatakan eksplisit, harga lokal/DP/cakupan, satu instance/profil, save-before-show, histori, terminal, keamanan CSV, path serta batas distribusi dijelaskan. Tidak ada migrasi sample atau sanitasi nilai CSV otomatis.
- Ruling: run live ini memakai batas harga kosong sesuai defaults — tidak mengganti konfigurasi pengguna untuk memaksakan hasil positif. Biaya jika salah: bukti filter harga aktif tetap dari tes unit dan smoke Fase2, bukan pengujian live dengan detail Fase6.
- Ruling: cleanup normal diuji dengan process group/child fixture dan live run selesai biasa, bukan menghentikan paksa Chrome live milik pengguna — menghindari risiko sesi. Biaya jika salah: perilaku Chrome saat interrupt pada semua tahapan startup masih bergantung finally/forced-tree fallback; crash/End Task tidak dijamin.
- Final review: reviewer independen menemukan 1 Important pada setup CDP: Chrome sudah dibuat tetapi helper gagal sebelum mengembalikan handle, sehingga finally caller belum aktif. Tidak ada temuan lain/minor. Reviewer tidak dapat menjalankan full suite pada interpreter default-nya tanpa Playwright; tidak diklaim sebagai verifikasi independen full suite.
- Final: fixed kebocoran Chrome saat setup gagal/interupsi — `python -m unittest tests.test_chrome_cleanup -v` RED 4 FAIL subtest (connect/navigasi × timeout/KeyboardInterrupt), lalu helper membersihkan browser/process tree miliknya sebelum re-raise. Mekanisme CDP/login/reveal/proteksi dan profil persisten tidak diubah. Ini melengkapi invariant cleanup startup yang dipersyaratkan Task8.2.
- Final verification: discovery exit0 **56/56 PASS** (29.209 detik), browser suite exit0 **4/4 PASS** (21.056 detik), py_compile keenam modul exit0, node --check web/app.js exit0. Perbaikan hasil review dibuktikan tes, tidak mengulang akses marketplace/profil untuk re-review.
- Final Ruling: reviewer tidak menilai live marketplace/akun/profil/output pribadi — bukti live executor yang sudah berizin dicatat agregat di atas tanpa membagikan data sensitif. Biaya jika salah: live hanya snapshot terbatas, bukan jaminan marketplace stabil atau semua kontak tersedia.
- Final Ruling: packaging dan no-Python acceptance tetap Fase9–10, bukan scope fase6–7/prasyarat8 — tidak membuat ZIP, instal dependency build atau mengklaim siap distribusi. Biaya jika salah: source siap diuji pengguna tetapi belum ada artefak portable yang tervalidasi.

## Fase 8 — Path Persisten dan Launcher Windows

> Dependensi: kerjakan Task 8.1 sebelum pengujian integrasi source final Task 6.2 dan sebelum build. Fase diberi nomor sesuai kelompok hasil, bukan alasan untuk menunda dependensi path.

### Task 8.1 — Pisahkan aset bundle dan data pengguna

**Files:** buat `app_paths.py`, `tests/test_app_paths.py`; modifikasi core, scraper, server, launcher.
**Interfaces:** `data_dir() -> Path`; `asset_dir() -> Path`. Source: direktori proyek untuk keduanya. Frozen: data di parent `sys.executable`, aset di direktori bundle PyInstaller.

- [x] RED: source/frozen, working directory asing, folder berspasi/non-ASCII, `.env`, profil dan output tetap berada di data_dir.
- [x] Run: `python -m unittest tests.test_app_paths -v`.
- [x] Gunakan helper di load_env_file, profile_dir kedua scraper, server output, dan aset web; resolve output relatif CLI terhadap data_dir agar konsisten dengan peluncuran aplikasi.
- [x] Periksa writable dengan file temporary milik aplikasi; jika gagal, beri instruksi pindahkan ke folder writable. Jangan menghapus data pengguna.
- [x] GREEN dan regresi; source/path frozen simulasi lulus. Bundle EXE nyata masih Fase9–10.

### Task 8.2 — Startup, browser otomatis, dan shutdown

**Files:** `launcher.py`, `web_server.py`, `tests/test_launcher.py`.

- [x] RED: port 8000 terpakai memakai port kosong, browser dibuka hanya sesudah bind/listen siap, browser gagal tidak menghentikan server, worker tidak membuka browser.
- [x] RED: shutdown saat worker aktif membersihkan worker dan child fixture miliknya tanpa menyentuh proses sentinel terpisah. Chrome interrupt live tidak dipaksakan, lihat ruling ledger.
- [x] Run: `python -m unittest tests.test_launcher -v` plus test_jobs dan test_launcher_process.
- [x] Buka URL memakai `webbrowser.open`; cetak URL dan cara berhenti di terminal. Gunakan port aktual untuk Host/Origin.
- [x] Shutdown normal melalui finally memanggil manager.shutdown; hentikan hanya process tree worker milik aplikasi di Windows dengan taskkill `/PID ... /T /F` bila cleanup kooperatif tidak selesai. Pertahankan finally CDP existing untuk jalur worker normal.
- [x] GREEN dan regresi. Force-kill/OS crash tidak menjamin cleanup; tidak menjanjikan cleanup saat listrik mati/End Task.

## Fase 9 — Packaging EXE

### Task 9.1 — Build reproducible onedir

**Files:** buat `ScraperKendaraan.spec`, `build.ps1`, `requirements-build.txt`; modifikasi `.gitignore`.

- [x] Tambahkan PyInstaller versi tepat yang sudah diuji ke requirements-build; catat versi Python, pandas, dan Playwright yang digunakan dalam build.
- [x] Script PowerShell berhenti pada kegagalan tes/native command; suite offline berada sebelum packaging. Perilaku script dibuktikan tes build; lihat batas bukti invocation historis pada ledger.
- [x] Kandidat onedir dengan terminal terlihat tersedia; web assets, pandas dan driver/resource Playwright terbukti melalui smoke EXE worker nyata. Spec memakai hook bawaan, tanpa hook pengganti.
- [x] Audit ZIP tidak menemukan browser unduhan, `.env`, profile, CSV, atau outputs; artefak distribusi di-ignore Git.
- [ ] Run `python -m pip install -r requirements-build.txt`, lalu `powershell -ExecutionPolicy Bypass -File .\build.ps1`; harapan tes PASS dan `dist/ScraperKendaraan/ScraperKendaraan.exe` tersedia.
- [x] Build success hanya membuktikan packaging selesai, belum membuktikan aplikasi berjalan tanpa Python.

### Task 9.2 — Paket portable aman

**Files:** `build.ps1`, `PETUNJUK.txt`.

- [x] Sertakan `.env.example` tanpa akun serta petunjuk ekstrak penuh; jangan membuat `.env` berisi kredensial di paket.
- [x] ZIP folder onedir beserta aset pendukung, template, dan petunjuk; nama artefak `ScraperKendaraan-windows-x64.zip` dan metadata build Windows AMD64.
- [x] Periksa daftar isi ZIP: allowlist root dan nama sensitif lolos audit; template/petunjuk/aset cocok dengan source lokal. Audit ini bukan pemindaian seluruh isi biner terhadap setiap kemungkinan rahasia.
- [x] Beri tahu pengguna unsigned EXE dapat memunculkan SmartScreen; jangan meminta menonaktifkan antivirus. Signing bukan bagian versi pertama.

## Fase 10 — Acceptance Windows dan Serah Terima

### Task 10.1 — Jalankan tanpa Python

**Lingkungan:** Windows Sandbox dengan networking yang sesuai, VM, atau komputer Windows lain; Chrome/Edge tersedia. Jangan mengklaim no-Python test jika hanya dijalankan di mesin development.

- [ ] Ekstrak ke folder writable dengan spasi; jalankan EXE tanpa Python/PATH developer.
- [ ] Dashboard/aset tampil; worker kedua marketplace dapat dijalankan; missing browser memberi pesan jelas.
- [ ] Uji port 8000 terpakai, refresh, dua request, output kosong, dan job gagal tidak menampilkan hasil lama.
- [ ] Uji filter, CSV 27 kolom, urutan save-before-show, serta bytes file unduhan.
- [ ] Tutup normal, buka ulang; profil, `.env`, dan output tetap ada; tidak ada worker/Chrome milik aplikasi tertinggal setelah shutdown normal.
- [ ] Periksa data ditulis di sebelah EXE, bukan `_internal` atau folder temporary.
- [ ] Catat hasil per kasus, versi Windows/browser, serta batas live marketplace yang belum terbukti.

### Task 10.2 — Review akhir dan serah terima

- [x] Run seluruh suite dan py_compile kembali; review lingkup perubahan serta daftar file untracked tidak memuat profil/CSV/kredensial pengguna. Lihat batas audit artefak pada ledger.
- [x] Cocokkan seluruh acceptance criteria di bawah dengan bukti tes atau catatan keterbatasan pada ledger lanjutan.
- [x] Catat path ZIP/EXE, cara menjalankan, bukti tes, dan risiko tersisa. Artefak berlabel belum lulus acceptance distribusi karena lingkungan no-Python tidak tersedia.
- [x] Tidak melakukan signing berbayar, publikasi, upload, commit atau push. Persetujuan pengguna tetap wajib sebelum operasi tersebut.

### Ledger lanjutan — smoke EXE dan review akhir (2026-12-23)

- Pracommit berikutnya: discovery **60/61 PASS**, satu FAIL pada `test_source_http_and_normal_shutdown_preserve_unrelated_process` (HTTP 409, mengharapkan 202). Run tes tersebut secara terpisah juga FAIL karena child fixture belum tersedia. Pada pemeriksaan ditemukan EXE dashboard dan worker OLX aktif; hubungan sebab kegagalan belum dibuktikan. Suite browser **4/4 PASS**, compile Python dan cek JavaScript exit 0. Tidak menghentikan proses pengguna atau menyatakan suite keseluruhan green. Pengguna mengulangi permintaan commit setelah kegagalan dilaporkan; commit menyimpan kandidat saat ini, bukan menyatakan gate tes/distribusi selesai. Kegagalan launcher tetap perlu ditindaklanjuti.
- Resume pada branch `feat/dashboard-scraper-exe`; perubahan lama tetap dipertahankan tanpa commit/reset/worktree baru. Plan ini tetap menjadi ledger; tidak membuat ledger paralel yang menghilangkan catatan fase sebelumnya.
- Saat resume tidak ditemukan proses smoke/EXE aktif. Bukti tersimpan yang berhasil adalah `C:\Users\Toshiba\AppData\Local\Temp\opencode\Frozen acceptance ruang é 9d__sehd\proof.json`. Dua percobaan terdahulu mencatat kegagalan startup, bukan PASS; hasil akhir tidak menghapus kegagalan historis tersebut. Sesi lanjutan tidak mengarang penyebab atau bukti RED dari percobaan lama.
- Smoke EXE live tersimpan: Windows developer build 26100, Chrome 153.0.8010.48, PATH EXE dibersihkan, ekstraksi ke folder spasi/non-ASCII, profil baru tanpa akun asli. OLX 20 baris; Tokopedia 0 baris sesuai minimum harga ekstrem. Kedua worker succeeded, CSV 27 kolom, total API/tabel cocok dan unduhan identik. Tokopedia kosong membuktikan alur worker/filter/CSV kosong, bukan pengambilan detail Tokopedia positif pada EXE.
- Bukti smoke juga mencatat fallback port 8000 sibuk, konflik dua request (202/409), refresh saat berjalan, penolakan rows sebelum sukses, job gagal setelah sukses tanpa hasil lama, restart tanpa histori, persistensi konfigurasi/profil/output di sebelah EXE, dan tidak ada proses milik paket tersisa setelah shutdown normal. Ini bukti tersimpan dari run sebelumnya, bukan live test yang diulang sesi lanjutan.
- Audit ulang sesi lanjutan: ZIP CRC/integritas lulus, 862 entri; root tepat `ScraperKendaraan.exe`, `_internal`, `.env.example`, `PETUNJUK.txt`, `BUILD-INFO.txt`. Tidak ada nama profil/cookie/outputs/.env/browser unduhan/CSV terlarang. EXE ZIP cocok byte dengan dist dan EXE ekstraksi smoke; template, petunjuk dan tiga aset web cocok source lokal. CSV smoke tersimpan diperiksa kembali: jumlah baris sesuai proof dan semua record 27 field unik tanpa description. Tidak menampilkan data penjual atau log mentah.
- Metadata kandidat: CPython 3.15.3 x64, PyInstaller 6.22.3, hooks-contrib 2026.11, pandas 3.1.2, Playwright 1.66.1. ZIP 75.657.441 byte; SHA256 `39a1b7a41bbb244e5c5795956d63c291599e9dffddf8f75a09a601c962e197f5`. Hash adalah identitas artefak, bukan tanda tangan penerbit.
- Bukti Task 9.1 dibatasi artefak, metadata, tes script dan runtime nyata; invocation historis `pip install`/`build.ps1` tidak dijalankan ulang atau diklaim telah diamati pada sesi lanjutan. Checkbox command tersebut tetap terbuka. Rebuild tidak diperlukan untuk perubahan ledger dan tidak boleh menimpa dist yang mungkin berisi data pengguna.
- Verifikasi baru: `python -m unittest discover -s tests -v` → exit 0, **61/61 PASS** (33.280 detik); `python -m unittest tests.browser_dashboard -v` → exit 0, **4/4 PASS** (20.103 detik). Compile keenam modul, `node --check web/app.js`, kedua CLI `--help` dan `git diff --check` → exit 0. Exit Git diverifikasi melalui subprocess langsung karena wrapper terminal mengeluarkan error metadata walau perintah Git berhasil. Artefak dist dikonfirmasi di-ignore Git.
- Review akhir independen read-only seluruh perubahan tracked/untracked: tidak ada Critical/Important; satu Minor berupa status plan usang, diselesaikan sebagai pembaruan ledger yang memang termasuk Task 10.2. Reviewer tidak mengulang tes; hasil suite di atas adalah verifikasi executor, bukan tes independen reviewer. Tidak ada minor kode yang ditunda.
- Final Ruling: live marketplace, kredensial/profil dan hasil pribadi tidak diakses ulang reviewer — bukti agregat existing serta audit CSV lokal executor cukup untuk scope review. Biaya jika salah: snapshot live terbatas, bukan jaminan stabilitas marketplace/ketersediaan kontak.
- Final Ruling: Windows bersih tanpa Python tetap belum tersedia — seluruh checkbox Task 10.1 tetap terbuka; sanitized PATH di developer bukan pengganti. Biaya jika salah: kegagalan runtime di mesin bersih belum tersaring, sehingga paket tidak boleh disebut siap distribusi.
- Final Ruling: screen reader/perangkat fisik tidak dinilai reviewer — tes browser/keyboard/mobile viewport sebelumnya tetap bukti yang tersedia. Biaya jika salah: kendala aksesibilitas pada alat/perangkat nyata mungkin belum ditemukan.
- Final Ruling: bukti RED/GREEN historis tidak direkonstruksi atau ditebak — pertahankan ledger terdahulu, laporkan hanya tes baru yang benar-benar dijalankan. Biaya jika salah: kelengkapan TDD historis untuk semua task tidak dapat disimpulkan dari suite green saat ini.

| Kriteria serah terima | Bukti / batas |
|---|---|
| TDD dan suite otomatis | Ledger RED/GREEN fase sebelumnya + 61 tes offline baru lulus; tidak mengklaim bukti RED historis tambahan. |
| CSV 27 kolom, fallback nomor Tokopedia | Suite skema/detail/CSV lulus; CSV smoke EXE diperiksa ulang. Fallback nomor diuji fixture, bukan detail live EXE Tokopedia. |
| Filter inklusif sebelum detail | Tes harga/config/integrasi lulus; EXE Tokopedia membuktikan hasil kosong dengan filter ekstrem. |
| Satu job, batas lokal, isolasi konfigurasi | Tes job/API/HTTP/browser lulus; smoke EXE konflik 202/409. |
| Simpan sebelum tampil dan kegagalan aman | Suite CSV/HTTP/browser dan bukti smoke job gagal setelah sukses. |
| CLI, profil dan CDP | Kedua CLI help lulus; live source sebelumnya dan worker EXE nyata tersimpan; interrupt paksa/crash tidak dijamin. |
| ZIP portable dan tanpa Python | Audit kandidat lulus; **Task 10.1 belum dijalankan, belum siap distribusi**. |
| Dokumentasi dan risiko | README/PETUNJUK memuat DP/cicilan, formula CSV, SmartScreen, satu instance/profil, dan batas marketplace. |

Kandidat uji: `dist/ScraperKendaraan-windows-x64.zip` dan `dist/ScraperKendaraan/ScraperKendaraan.exe`. Ekstrak seluruh ZIP ke folder writable, lalu jalankan EXE bersama `_internal`; Chrome/Edge dan internet tetap diperlukan. Jangan membagikan folder ekstraksi smoke yang memuat profil/output penjual. Gate berikutnya tetap checklist Task 10.1 di Sandbox/VM/Windows lain tanpa Python, bukan build atau live run berulang di mesin developer.

## Urutan Eksekusi dan Gate

1. Fase 1 → Fase 2: skema dan filter lulus regresi.
2. Task 8.1: path bersama siap sebelum server/worker bergantung pada output dan aset.
3. Fase 3 → Fase 4 → Fase 5: worker dan trust boundary selesai sebelum menjalankan input UI nyata.
4. Task 8.2 → Fase 6 → Fase 7: startup, integrasi, dan dokumentasi source terverifikasi.
5. Fase 9 → Fase 10: build baru boleh disebut siap distribusi setelah acceptance Windows.

Jangan melewati gate karena hanya UI terlihat benar atau file EXE berhasil dibuat.

## Definition of Done

- [ ] TDD tercatat untuk perubahan perilaku Python; semua suite otomatis lulus tanpa internet/browser.
- [ ] Skema ekspor 27 kolom tanpa description; fallback nomor Tokopedia tetap bekerja.
- [ ] Filter harga inklusif dan tervalidasi, sebelum detail dan batas detail.
- [ ] Dashboard lokal menjalankan satu job; konfigurasi/credential tidak bocor atau mengubah `.env`.
- [ ] CSV tersimpan dan valid sebelum tabel/unduhan muncul; kegagalan tidak ditandai sukses.
- [ ] CLI lama, profil persisten, dan Chrome CDP tetap berfungsi.
- [ ] ZIP portable tidak berisi data pribadi; aplikasi terbukti berjalan tanpa Python, atau kekurangan bukti dilaporkan eksplisit.
- [ ] Dokumentasi, hasil tes, dan risiko DP/cicilan, formula CSV, SmartScreen, serta keterbatasan marketplace diserahkan.

## Catatan Eksekusi

Isi saat implementasi; jangan mengisi hasil sebelum menjalankan pengujian.

| Task | Bukti RED | Bukti GREEN/regresi | Hasil manual/risiko |
|---|---|---|---|
| 1.1 | 3 FAIL: description masih ada pada header/hasil | 3/3 PASS; kemudian regresi 9/9 PASS | Nomor Tokopedia +6281333334444 tetap terbaca dari fixture |
| 1.2 | 4 FAIL + 1 ERROR: error simpan ditelan, attrs belum ada, flag belum tersedia | `python -m unittest discover -s tests -v`: 9/9 PASS | CSV temporary; tidak mengubah sample, profil, atau kredensial |
| 2.1 | 2 FAIL + 13 ERROR subtest: helper belum ada, browser dimulai sebelum validasi, listing belum difilter | discovery: 13/13 PASS | Fixture main + keyword membuktikan batas detail setelah filter |
| 2.2 | 40 FAIL subtest: harga/fallback environment diabaikan | discovery: 17/17 PASS; kedua --help dan py_compile exit 0 | Environment tes diisolasi; `.env` asli tidak dibaca oleh tes konfigurasi |
| Live filter OLX | — | Playwright + Chrome CDP: rentang 5000000–15000000, 20 listing → 6 CSV, 14 ditolak; assert seluruh harga tersimpan dalam rentang PASS | Harga lolos: 12500000, 9000000, 5250000, 8599000, 9500000, 10500000; 27 kolom |
| Live filter Tokopedia | — | Playwright + Chrome CDP: rentang 100000–300000, 90 listing → 18 CSV, 72 ditolak; assert seluruh harga tersimpan dalam rentang PASS | Filter lokasi Surabaya fcity=252 aktif; harga tepat maksimum 300000 ikut; hasil aksesori, bukan bukti relevansi kendaraan |

### Bukti smoke test harga melalui browser nyata

- Dijalankan atas permintaan pengguna setelah Fase 2, satu halaman OLX dan satu ronde scroll Tokopedia, detail/kontak dinonaktifkan (`MAX_DETAIL_ITEMS=0`); tidak mengubah `.env` atau CSV sample. Profil Chrome existing dapat diperbarui browser saat digunakan.
- OLX memakai rentang Rp5–15 juta. Tokopedia pertama memakai Rp5–15 juta: 90 listing ditolak seluruhnya, sehingga belum membuktikan kasus hasil positif. Uji ulang Rp100–300 ribu menghasilkan 18 hasil dan 72 penolakan, termasuk batas atas Rp300 ribu.
- Artefak lokal sementara: `C:\Users\Toshiba\AppData\Local\Temp\opencode\live_price_olx.csv`, `live_price_olx_proof.json`, `live_price_tokopedia.csv`, `live_price_tokopedia_proof.json` dalam direktori yang sama. Script audit: `verify_live_price_range.py` pada direktori tersebut. Artefak sementara tidak masuk Git dan dapat dibersihkan OS.
- Audit membungkus helper filter asli untuk mencatat harga sebelum/sesudah, menjalankan `scraper.run()` nyata, lalu membaca CSV memakai `csv.DictReader` dan mengassert jumlah baris, 27 header tanpa deskripsi, serta semua harga berada dalam batas.
- Lingkup bukti: integrasi browser → parsing listing → filter → CSV. Pengambilan detail/kontak tidak diuji dalam smoke test ini.
