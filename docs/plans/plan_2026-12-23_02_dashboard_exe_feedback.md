# Perbaikan Dashboard EXE dan Filter Nomor HP — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: gunakan `executing-plans` untuk implementasi berurutan; `subagent-driven-development` hanya jika pengguna memilih delegasi. Kerjakan task dengan checkbox dan bukti RED → GREEN → regresi, bukan berdasarkan asumsi.

**Goal:** pengguna EXE mencari unit motor/mobil baru maupun bekas tanpa tercampur aksesoris, melihat proses dan penyelesaian tanpa reload, mendapat informasi penjual/kontak OLX yang tersedia, dan dapat menyimpan hanya listing bernomor HP.

**Architecture:** pertahankan dashboard lokal, satu subprocess worker, `BaseScraper`, dan profil Chrome/Edge persisten via CDP. Perbaiki status di frontend, ekstraksi kontak di lapisan OLX, serta filter final bersama di core; konfigurasi per job diteruskan melalui environment. Paket baru dibuat ke lokasi terpisah tanpa menyentuh distribusi yang sudah dipakai.

**Tech Stack:** Python, stdlib HTTP/subprocess/csv, pandas, Playwright, HTML/CSS/JavaScript, unittest, PyInstaller onedir; tanpa dependency runtime baru.

**Spec:** bagian “Desain yang disepakati” di dokumen ini, berdasarkan persetujuan percakapan. Acuan arsitektur sebelumnya: `docs/plans/plan_2026-12-23_01_dashboard_scraper_exe.md`.

**Status:** eksekusi langsung disetujui pengguna pada branch `feat/dashboard-scraper-exe`; tanpa commit/push/PR otomatis. Gate kategori, live test dan acceptance tetap berlaku.

## Global Constraints

- TDD wajib: tulis tes, buktikan gagal karena perilaku yang dituju, implementasi minimum, lalu regresi. Tes karakterisasi yang sudah lulus tidak boleh dicatat sebagai RED.
- Pertahankan 27 kolom CSV tanpa description, pagination/filter lokasi resmi, filter harga sebelum detail, dan batas detail existing. Pembatasan kategori unit harus bekerja bersama keyword/lokasi, bukan menggantikannya.
- Jangan mengubah `.env`, profil, cookie, CSV lama, maupun `dist/ScraperKendaraan` milik pengguna.
- Browser scraper tetap Chrome/Edge sistem yang terlihat, profil persisten dan terpisah dari browser dashboard. Jangan mengganti dengan browser headless/bawaan Playwright untuk scraping.
- Gunakan akses kontak yang tersedia untuk sesi pengguna melalui mekanisme normal. Jangan melewati OTP, CAPTCHA, penolakan akses, atau proteksi marketplace.
- Pertahankan loopback/Host/Origin/CSRF, CSP, allowlist aset, body limit 16384 byte, satu job per server, output unik, serta validasi CSV sebelum publikasi.
- Tidak ada persentase progres palsu, WebSocket, database, framework frontend, login otomatis baru, atau migrasi profil otomatis.
- Live test marketplace dan pemakaian kredensial/profil perlu izin terpisah. Persetujuan membuat plan bukan izin live test.
- Build baru tidak membundel data pribadi. Smoke di mesin developer bukan bukti acceptance komputer tanpa Python.
- Rencana ini memperluas lingkup kontak dari plan 01 sesuai permintaan baru; batas keamanan dan penyimpanan plan 01 tetap berlaku.

## Review Focus

1. Browser dashboard tidak mendukung `AbortSignal.timeout`, request terputus, atau respons terlambat: tampilkan kondisi yang benar, jangan diam atau menggandakan POST; Task 1–2.
2. Sesi OLX tersimpan tetapi email/password tidak diisi, login kedaluwarsa, atau penjual menyembunyikan nomor: ambil yang tersedia dan jangan mengklaim kontak pasti ada; Task 3.
3. State detail tidak lengkap atau berisi beberapa iklan: jangan menempelkan identitas/nomor penjual iklan lain; Task 3.
4. Filter nomor aktif dengan batas detail 0, batas terbatas, nomor kosong/tidak valid, atau seluruh hasil gugur: hormati batas, simpan CSV kosong berheader dan tampilkan sukses nol hasil; Task 4–5.
5. Distribusi tujuan sudah berisi data atau ZIP lama, jalur spasi/non-ASCII, serta penutupan worker: jangan overwrite data atau meninggalkan proses milik aplikasi; Task 6.

Tambahan cakupan dari pengguna: pencarian `vario` tidak boleh dianggap relevan hanya karena mengandung keyword. Aksesoris, sparepart, jasa, miniatur, dan produk non-unit lain berada di luar fokus. Pengujian kategori dan risiko salah menolak unit dimiliki Task 3A.

---

## Desain yang Disepakati

### Pengalaman pengguna

- Dua jendela/fungsi tetap terpisah: dashboard memakai browser default; scraper memakai profil Chrome/Edge khusus. Jelaskan ini di dashboard dan petunjuk agar tidak dianggap membuka dua scraper.
- Setelah klik Mulai: loading terlihat, tombol berubah menjadi “Memulai…”, lalu “Sedang scraping…”, dan tidak bisa diklik ulang selama submit/running.
- Area status tetap terlihat, mengumumkan perubahan secara aksesibel, dan kembali ke kondisi selesai/gagal yang jelas. Animasi menghormati `prefers-reduced-motion`.
- Status job diperiksa setiap 2 detik setelah request sebelumnya selesai; hasil dan unduhan muncul otomatis setelah server mengonfirmasi sukses. Tidak menampilkan hasil lama untuk job baru/gagal.
- Koneksi putus tidak berarti job berhenti. Lanjutkan pemulihan melalui GET status/current, bukan mengirim ulang POST. Untuk kegagalan jaringan/timeout GET ketika running, coba ulang tiap 2 detik hingga 3 kegagalan berturut-turut, lalu hentikan polling dan tampilkan tombol hubungkan lagi. Respons sukses mereset hitungan; HTTP 4xx atau body tidak valid langsung masuk kondisi offline tanpa retry otomatis.
- Penyebab keharusan reload pada EXE belum terbukti. Perubahan polling wajib didahului reproduksi, bukan mengganti mekanisme yang sudah bekerja secara spekulatif.

### Penjual dan nomor

- Nama/identitas penjual harus berasal dari iklan detail yang sedang dibuka. Gunakan ID penjual iklan sebagai fallback bila object user tidak lengkap; jangan mengambil object iklan pertama tanpa mencocokkan iklan aktif.
- Perbaiki gating yang sekarang mensyaratkan kredensial terisi sebelum mencoba tombol nomor, meskipun sesi tersimpan mungkin sudah login. Jangan menganggap tidak adanya tombol login saja sebagai bukti sesi valid.
- Gunakan kontak yang tersedia, cache per seller ID, dan fallback tombol normal yang sudah ada. Kegagalan login/akses/nomor tidak tersedia tidak diubah menjadi nomor rekaan atau nomor dari bagian halaman yang tidak terkait.
- Batas detail tetap berlaku: 0 tanpa detail, N hanya N listing, kosong form semua. Jelaskan bahwa nama/nomor dapat kosong untuk listing yang tidak diperiksa.
- Tidak menjamin semua penjual punya nomor; Tokopedia tetap hanya mengambil nomor yang ditulis di judul/deskripsi.

### Opsi nomor wajib

- Checkbox “Hanya simpan yang memiliki nomor HP”, default mati. Nama JSON: `require_phone`, tipe boolean.
- Konfigurasi CLI/env: `REQUIRE_PHONE=0` untuk OLX dan `TOKOPEDIA_REQUIRE_PHONE=0` untuk Tokopedia; hanya 0/1, memakai `env_bool` existing.
- Untuk kompatibilitas payload lama, field `require_phone` boleh tidak dikirim dan dinormalisasi menjadi false. Field asing lain tetap ditolak; defaults API selalu menyertakan boolean ini.
- Filter dilakukan setelah enrichment dan sebelum `save_rows`, bukan hanya menyembunyikan baris di tabel. Tabel dan unduhan menunjuk file hasil tersaring yang sama.
- Baris lolos bila setidaknya satu nomor valid ditemukan pada `seller_phone` menggunakan validator/helper nomor existing. Jangan mengubah format kolom CSV existing secara massal; nilai tersimpan tetap dipertahankan.
- Filter tidak memperluas batas detail atau terus scraping sampai kuota nomor tertentu. Dengan batas 0 hasil tersaring nol; beri penjelasan pada form. Nol hasil tetap sukses dengan header 27 kolom.

### Tambahan kebutuhan: hanya unit kendaraan (motor/mobil, baru/bekas)

- Berlaku untuk kedua marketplace yang saat ini didukung: OLX dan Tokopedia; bukan penambahan marketplace baru.
- Keyword seperti `vario` harus dipadukan dengan kategori resmi unit kendaraan. Kategori induk “Otomotif” saja belum cukup jika mencakup sparepart/aksesoris.
- Cakupan mencakup motor dan mobil, kondisi baru dan bekas. Jangan mengunci semua pencarian ke `motor-bekas_c200`, jangan menambahkan kata “bekas” ke semua keyword, dan jangan memakai harga sebagai bukti bahwa produk adalah unit.
- Pendekatan yang diusulkan untuk ditinjau sebelum implementasi: pilihan Jenis kendaraan (Motor/Mobil/Keduanya) dan Kondisi (Baru/Bekas/Semua), dipetakan ke kategori/filter resmi tiap marketplace. Semua kombinasi harus dibuktikan tersedia sebelum UI menjanjikannya; jangan menebak slug/ID/parameter.
- Utamakan kategori resmi dan bukti kategori produk. Daftar larangan kata dalam judul saja tidak cukup: “Vario bekas bonus helm, ban baru” tetap merupakan kandidat unit, sedangkan “Ban Vario” bukan.
- Jangan diam-diam kembali ke pencarian semua produk ketika filter unit gagal atau tidak tersedia. Laporkan kategori tidak dapat diterapkan; bila marketplace tidak menyediakan kategori unit yang dibutuhkan, sampaikan keterbatasan dan minta persetujuan pendekatan alternatif sebelum mengimplementasikannya.
- Bila penentuan kategori ternyata membutuhkan detail tiap produk, putuskan dampaknya pada batas detail bersama pengguna sebelum implementasi; jangan mengambil semua detail diam-diam atau mengklaim listing yang belum diperiksa sudah terverifikasi sebagai unit.
- Ini perluasan plan atas permintaan pengguna. Pemetaan kategori aktual dan bentuk UI di atas belum merupakan hasil pemeriksaan live atau desain implementasi final; Task 3A dimulai dari investigasi lalu persetujuan hasilnya.

### Paket baru dan alternatif

- Dipilih: perbaikan pada arsitektur existing + build di direktori baru. Paling kecil dan mempertahankan profil/hasil lama.
- Tidak dipilih: menyatukan dashboard dan scraper dalam satu profil/browser otomatis; memperumit kepemilikan dan cleanup serta berisiko mengganggu sesi pengguna.
- Tidak dipilih: merombak menjadi aplikasi desktop/WebSocket; polling existing cukup jika akar gangguannya diperbaiki.
- Tambahkan parameter build `-OutputRoot` dengan default `dist`; gunakan target baru `dist-feedback-20261223`. Folder aplikasi dan ZIP target yang sudah ada tetap menyebabkan penolakan build, bukan dihapus/ditimpa.
- Paket baru tidak membawa profil lama. Penggunaan sesi lama membutuhkan pemindahan/salinan secara sadar setelah aplikasi ditutup dan izin pengguna, bukan bagian otomatis pekerjaan ini.

## Peta File

| File | Lingkup |
|---|---|
| `web/app.js`, `web/index.html`, `web/style.css` | Loading, pemulihan status, penjelasan browser/batas detail, checkbox |
| `web_server.py` | Normalisasi/validasi require_phone, defaults, environment worker |
| `scraper_core.py` | Filter nomor bersama, atribut BaseScraper, pemanggilan sebelum simpan |
| `scraper_olx.py` | Identitas penjual iklan aktif, penggunaan sesi kontak, konfigurasi opsi |
| `scraper_tokopedia.py` | Konfigurasi opsi tanpa menghapus fallback deskripsi |
| `tests/browser_dashboard.py` | Reproduksi frontend, loading, tanpa reload, recovery, checkbox |
| `tests/test_scraper_details.py`, `tests/browser_olx_details.py` (baru) | Orkestrasi kontak Python dan eksekusi JS ekstraksi pada HTML sintetis lokal |
| `tests/test_phone_filter.py` (baru), `tests/test_price_config.py` | Filter, urutan run, konfigurasi kedua marketplace |
| `tests/test_vehicle_categories.py` (baru), `tests/fixtures/vehicle_categories/` (baru) | Kontrak kategori unit, URL/filter, fixture kategori dan kasus unit vs aksesoris |
| `tests/test_web_server.py`, `tests/test_jobs.py` | Payload, env, API/worker integration |
| `build.ps1`, `tests/test_build.py` | OutputRoot terpisah dan guard anti-overwrite |
| `tests/frozen_acceptance.py` | Pilihan ZIP eksplisit dan pembuktian tampilan selesai tanpa reload |
| `.env.example`, `README.md`, `PETUNJUK.txt`, `AGENTS.md` | Kontrak opsi, batas data, penggunaan/build dan pelajaran terverifikasi |

`launcher.py`, `app_paths.py`, dan `ScraperKendaraan.spec` tidak diubah kecuali reproduksi Task 1 membuktikan masalah di sana; dokumentasikan alasan perluasan scope dahulu.

## Task 1 — Diagnosis alur EXE sebelum memperbaiki polling

**Files:** `tests/browser_dashboard.py`; catatan bukti dalam plan ini. Baca `launcher.py`, `web_server.py`, `web/app.js`, `app_paths.py` dan bundel tanpa mengubah distribusi pengguna.

**Interfaces:** GET `/api/jobs/current`, GET `/api/jobs/<id>`, POST `/api/jobs`; status running/succeeded/failed existing dipertahankan.

- [x] Jalankan baseline `python -m unittest discover -s tests -v` dan `python -m unittest tests.browser_dashboard -v`; catat hasil sebenarnya.
- [x] Bandingkan isi aset source dengan `_internal/web` EXE yang dilaporkan; periksa versi browser dashboard, console error, request POST/status/rows, dan apakah API final sukses sementara tampilan tetap running. Jangan menyalin raw data penjual/credential ke plan. (SHA256 ketiga aset source = bundle lama; versi browser/console pengguna tidak tersedia — dicatat di tabel bukti.)
- [x] Reproduksi lokal dengan worker simulasi: klik sekali, selesaikan worker tanpa reload, assert status Selesai, tabel, unduhan dan tombol aktif. Tambahkan kasus respons lambat, koneksi putus ketika running, dan `AbortSignal.timeout` tidak tersedia. Catat mana yang gagal/mana yang sudah lulus.
- [x] Rumuskan akar masalah berdasarkan bukti batas UI → API → worker → CSV. Jika hanya terjadi pada EXE, reproduksi pada salinan paket terisolasi tanpa menjalankan marketplace; jangan menyatakan masalah terselesaikan hanya dari suite source.
- [x] Catat hasil diagnosis sebagai prasyarat Task 2; jangan membuat perubahan backend polling bila API terbukti benar.

## Task 2 — Loading jelas dan penyelesaian otomatis

**Files:** `web/app.js`, `web/index.html`, `web/style.css`, `tests/browser_dashboard.py`; `PETUNJUK.txt` untuk penjelasan dua browser.

**Interfaces:** pertahankan fungsi frontend `api(path, options = {})`, `controls()`, `showJob(current)`, `connect()` dan revision guard. Tidak menambah endpoint/progres persentase.

- [x] RED: tambah tes loading tampak ketika POST sengaja ditunda, tombol disabled mencegah POST kedua, label berubah Memulai/Sedang scraping, dan indikator berhenti saat sukses/gagal/offline.
- [x] RED: tambah tes transisi running → sukses beserta rows/download tanpa `page.reload()`, running → gagal tanpa hasil lama, dan GET status gagal sementara lalu pulih tanpa POST ulang. Simulasikan respons lama yang datang setelah revision berubah dan assert diabaikan.
- [x] Run `python -m unittest tests.browser_dashboard -v`; catat RED yang benar dan tes karakterisasi yang tetap lulus.
- [x] Implementasikan indikator, label tombol dan `aria-busy`; pertahankan status `aria-live`, fokus keyboard dan reduced motion. Jelaskan dua browser dan batas detail pada UI.
- [x] Perbaiki akar masalah Task 1. Jika browser tanpa timeout API terbukti relevan, gunakan `AbortController` + timer yang dibersihkan dalam finally di helper `api`; timeout tetap 15000 ms. Terapkan retry GET sesuai desain (2 detik, maksimal 3 kegagalan jaringan/timeout berturut-turut), tes reset hitungan setelah sukses serta penghentian pada HTTP 4xx/body invalid/status terminal. Jangan retry POST otomatis.
- [x] GREEN: command browser yang sama, termasuk mobile 390 px, keyboard, putus/pulih koneksi, dua tab, dan fixture HTML/URL berbahaya existing. Catat hasil dan regresi offline.

## Task 3 — Identitas penjual dan kontak OLX yang tersedia

**Files:** `scraper_olx.py`, `tests/test_scraper_details.py`, `tests/browser_olx_details.py` (baru); helper core kontak hanya diubah jika diagnosis membuktikan bug di sana, disertai tes langsung.

**Interfaces:** pertahankan `OlxScraper.extract_detail(page) -> dict`, `enrich_contact(page, detail: dict, phone_by_seller: dict | None = None) -> None`; cache nomor tetap per seller ID.

- [x] RED Python: sesi tersimpan tanpa email/password tetap dapat mencoba reveal normal bila API belum memberikan nomor; nomor existing/API/cache tidak ditimpa kosong; seller ID kosong tidak membuat cache lintas seller; API/reveal gagal tidak menghasilkan nomor palsu. Patch load_env_file agar tidak membaca akun asli.
- [x] RED browser lokal: fixture HTML `window.__APP` dengan dua iklan (iklan aktif bukan pertama), user lengkap, user kosong tetapi ad.user_id tersedia, dan state hilang. Jalankan JS ekstraksi sebenarnya, bukan fake evaluate yang langsung mengembalikan jawaban. Assert ID/nama/profile URL hanya milik iklan aktif; state hilang aman kosong.
- [x] Run `python -m unittest tests.test_scraper_details tests.browser_olx_details -v`; catat RED dan fixture tanpa internet. Gunakan Chrome/Edge sistem untuk tes lokal, bukan profil pengguna.
- [x] Cocokkan iklan dengan ID URL detail yang sedang dibuka sebelum membaca penjual; gunakan ad.user_id sebagai fallback ID. Jangan menambahkan selector/fallback format state baru tanpa fixture yang membuktikannya.
- [x] Hapus ketergantungan keberadaan email/password untuk percobaan reveal pada detail, tanpa memaksa login atau melanjutkan melewati penolakan akses. Pertahankan cache dan cleanup. Pastikan sumber nomor terkait penjual aktif, bukan pencarian angka sembarang pada konten rekomendasi. (Batasan: reveal_phone tetap mencari di body setelah klik tombol normal; selector DOM lebih sempit tidak ditambah karena belum ada fixture halaman nyata.)
- [x] GREEN command yang sama, regresi offline dan browser dashboard. Catat bahwa ini bukti fixture, bukan bukti nomor live berhasil.

## Task 3A — Kategori unit motor/mobil baru dan bekas di kedua marketplace

**Files:** kedua scraper, `scraper_core.py` (hook filter unit; tanpa slug/ID marketplace), `web_server.py`, `web/index.html`, `web/app.js`; tes `tests/test_vehicle_categories.py` (baru), `tests/fixtures/vehicle_categories/` (baru), `tests/browser_dashboard.py`, `tests/test_web_server.py`; dokumentasi `.env.example`, `README.md`, `PETUNJUK.txt`.

**Interfaces existing yang ditelusuri:** `build_search_urls(keywords: list[str]) -> list[str]` pada masing-masing scraper, `OlxScraper.urls/search_urls()`, `TokopediaScraper.scrape_page()` dan `_with_fcity()`, serta pengaturan kategori/default/env di server. Nama field/parameter baru baru dikunci setelah pemetaan resmi diketahui; task ini tidak mengizinkan implementer menebak ID kategori.

- [x] Diagnosis source: buktikan OLX menerapkan CATEGORY pada URL utama dan setiap keyword, sedangkan Tokopedia sekarang memakai `/search?st=product&q=...` tanpa kategori dan hanya membaca kategori pada detail. Catat bahwa default OLX motor bekas tidak mencakup semua kebutuhan baru/bekas dan mobil. (OLX: `CATEGORY` default `motor-bekas_c200` di `SEARCH_BASE`; `URLS=[SEARCH_BASE]` dan `build_search_urls` memakai `SEARCH_BASE` untuk tiap keyword. Tokopedia: `SEARCH_BASE=https://www.tokopedia.com/search?st=product&q=`, `build_search_urls` tanpa kategori; kategori dibaca di `extract_detail` dari PDP. Sample Tokopedia memuat `Helm Full Face`, `Telepon Kabel` di samping `Motor Sport Baru`/`Motor Listrik Bekas`.)
- [x] Investigasi kategori publik resmi kedua marketplace: cari kategori leaf unit motor/mobil dan filter kondisi, cek keberadaan baru/bekas dan kemungkinan hasil sponsor/rekomendasi di luar kategori. Catat URL/label/ID dan tanggal beserta fixture tanpa data kontak. Jika perlu browser/profil/live scraper, minta izin dulu sesuai Global Constraints. (2026-12-24, Chrome 153 sistem profil temp tanpa login. OLX: Mobil Bekas `/mobil-bekas_c198`, Mobil Baru `/mobil-baru_c197`, Motor Bekas `/motor-bekas_c200`; pohon `motor_c87` hanya Motor Bekas + Aksesoris/Helm/Spare Part (tidak ada Motor Baru), `/motor-baru` → notfound, tebakan `/motor-baru_c199` memberi feed generik non-motor (jangan dipakai). Keyword dalam kategori terbukti: `/surabaya-kota_g4000216/motor-bekas_c200/q-vario` → 20 iklan unit Vario, `/mobil-bekas_c198/q-avanza` → 20 unit Avanza; `?q=` redirect ke `/q-`. Tidak ada filter kondisi OLX terpisah. Tokopedia: filter kondisi resmi `condition=1` Baru / `condition=2` Bekas via `input[name='condition']`, bekerja di `/search?st=product&q=...` dan URL kategori. Leaf resmi: Motor Baru `/p/otomotif/sepeda-motor` → `motor-bebek-baru`, `motor-listrik-baru`, `motor-matic-baru`, `motor-sport-baru`; Motor Bekas `/p/otomotif/sepeda-motor-bekas` → `motor-bebek-bekas`, `motor-listrik-bekas`, `motor-matic-bekas`, `motor-sport-bekas`; Mobil Baru `/p/otomotif/mobil` → `mobil-hatchback-city-car-baru`, `mobil-listrik-baru`, `mobil-niaga-baru`, `mobil-suv-mpv-baru`, `mobil-sedan-baru`; Mobil Bekas `/p/otomotif/mobil-bekas` → `mobil-hatchback-city-car-bekas`, `mobil-listrik-bekas`, `mobil-niaga-bekas`, `mobil-suv-mpv-bekas`, `mobil-sedan-bekas` (kecualikan `booking-fee-*`/sepeda listrik). Category+keyword: `/p/otomotif/sepeda-motor/motor-matic-baru?q=vario` → h1 "Motor Matic Baru", 10 kartu Vario. Bukti bocor: halaman kategori resmi Tokopedia tetap memuat non-unit — `/p/otomotif/mobil-bekas` memuat roof box, cover knalpot, kunci pentil, tambal ban, kampas rem; `.../mobil-bekas?st=product&q=avanza&condition=2` memuat stir, solenoid, socket, ECU, headlamp; `.../motor-matic-baru?st=product&q=vario&condition=2` (Bekas) memuat mesin only, engsel jok, blok STD di samping unit Vario. Kategori resmi saja tidak menjamin bebas aksesoris.)
- [x] Gate desain: tampilkan hasil pemetaan dan keterbatasannya kepada pengguna. Tawarkan kategori resmi saja atau kategori resmi ditambah validasi kategori produk bila hasil sponsor tetap bocor. Rekomendasikan opsi kedua hanya bila bukti menuntutnya, dengan penjelasan pengaruh pada jumlah request/batas detail. Dapatkan persetujuan, lalu lengkapi kontrak field/API/env dan test fixture konkret pada plan sebelum mengubah kode. (Pengguna memilih **Opsi 2**: kategori resmi + validasi unit listing sebelum detail; batas detail tetap; baris tanpa detail lolos filter listing. Pengguna juga menyetujui kombinasi tanpa kategori resmi ditolak dengan pesan jelas, bukan fallback.)
- [x] Kontrak terkunci setelah persetujuan: field form/API `category` (sudah ada) menjadi enum `motor-bekas|mobil-bekas|mobil-baru|motor-baru`, wajib untuk kedua marketplace, default `motor-bekas`, tanpa opsi `semua`; OLX menolak `motor-baru` dengan error validasi. Env OLX `CATEGORY` menerima kode baru atau slug resmi lama (`motor-bekas_c200`, `mobil-bekas_c198`, `mobil-baru_c197`) dan menolak nilai lain sebelum browser; scraper OLX selalu memakai slug terverifikasi. Env Tokopedia baru `TOKOPEDIA_CATEGORY` default `motor-bekas`, menolak nilai lain sebelum browser. `build_scraper_env` menulis kode ke `CATEGORY` (OLX) / `TOKOPEDIA_CATEGORY` (Tokopedia); `dashboard_defaults` membaca kode atau memetakan slug resmi lama ke kode; `.env` pengguna tidak diubah. URL OLX `https://www.olx.co.id/{LOCATION}/{slug}` + keyword `?q=...` (paginate `?page=N`), URL keyword Tokopedia `https://www.tokopedia.com{path}?st=product&q=<kw>&condition=1|2`; `_with_fcity` wajib mempertahankan path, `q`, `condition`, dan `fcity`. `BaseScraper.filter_rows_by_unit(rows)` dipanggil setelah filter harga dan sebelum detail; default no-op; subclass memakai `filter_vehicle_unit_rows(rows, vehicle_type, condition)` generik di core (tanpa slug/ID marketplace). Klasifikasi listing: tolak layanan/miniatur/sparepart dan kata benda aksesoris di awal judul; wajib ada bukti tipe kendaraan yang cocok; tolak tipe lawan atau kondisi eksplisit lawan; kata aksesoris bonus (`Vario bekas bonus helm, ban baru`) tidak menolak. URL kategori/kondisi diverifikasi saat runtime; redirect ke pencarian umum/missing category harus error, bukan lanjut. Fixture JSON `tests/fixtures/vehicle_categories/cases.json` memuat tanggal, sumber URL resmi, dan judul listing tanpa data kontak. Dampak request: tetap 1 URL kategori per keyword (tanpa penggabungan `semua`); detail/batas detail tidak berubah.
- [x] RED setelah gate: keyword `vario`, kategori motor unit, lokasi dan kondisi tetap ada pada seluruh URL/scroll/keyword; kombinasi motor/mobil dan baru/bekas sesuai mapping terverifikasi. Assert filter lokasi `fcity` tidak hilang dan kategori tidak hilang pada URL keyword berikutnya. (tests/test_vehicle_categories.py: url OLX/Tokopedia, `condition=1/2`, `fcity`, default/penolakan nilai tak dikenal.)
- [x] RED relevansi: fixture unit motor baru, unit motor bekas, mobil baru/bekas lolos untuk pilihan yang sesuai; ban/velg/cover/sparepart Vario, jasa servis dan miniatur ditolak. Unit berjudul “Vario bekas bonus helm, ban baru” tidak boleh ditolak hanya karena kata kelengkapan. (`tests/fixtures/vehicle_categories/cases.json` + tests/test_vehicle_categories.py.)
- [x] RED keamanan cakupan: kategori resmi gagal diterapkan atau kategori produk tidak terverifikasi tidak boleh diam-diam menghasilkan pencarian umum yang dilabeli “unit saja”. Tes tidak boleh bergantung pada scraping internet saat suite offline dijalankan. (Termasuk kegagalan verifikasi setelah filter lokasi Tokopedia yang harus error, bukan ditelan.)
- [x] Run `python -m unittest tests.test_vehicle_categories tests.test_web_server -v` dan `python -m unittest tests.browser_dashboard -v`; catat kegagalan relevan sebelum implementasi. (RED task-3A-red.log: 29 tes, 24 failures + 56 errors; kegagalan URL/filter/fixture/form sebelum implementasi.)
- [x] Implementasikan mapping/penerapan kategori pada lapisan marketplace yang memilikinya; gunakan setting server/form sesuai desain yang telah disetujui. Jangan menaruh slug/ID marketplace di core bersama atau mengubah filter harga menjadi classifier unit.
- [x] GREEN command yang sama dan regresi offline; uji tabel serta CSV tidak memuat fixture aksesoris. Perbarui dokumentasi arti kategori, kondisi, dan batas jaminan relevansi. Live acceptance `vario` di setiap marketplace tetap gate berizin, bukan disimpulkan dari fixture. (GREEN: tests.test_vehicle_categories + tests.test_web_server 29 PASS; offline discover 76 PASS; browser_dashboard 13 PASS; py_compile OK. Dokumentasi .env.example/README/PETUNJUK diperbarui; live tetap gate.)

## Task 4 — Filter nomor di core dan konfigurasi worker

**Files:** `scraper_core.py`, kedua scraper, `web_server.py`, `tests/test_phone_filter.py` (baru), `tests/test_price_config.py`, `tests/test_web_server.py`, fixture settings `tests/test_jobs.py` jika diperlukan.

**Interfaces:** `filter_rows_by_phone(rows: list[dict], require_phone: bool) -> list[dict]`; `BaseScraper.require_phone = False`. `validate_settings(payload: dict) -> dict` menormalisasi field hilang false; `build_scraper_env(settings: dict, output_csv: Path) -> dict[str, str]` mengirim flag marketplace yang tepat.

- [x] RED: filter mati mempertahankan rows; filter aktif menerima `0813-3333-4444`, `+6281333334444`, dan daftar nomor dengan setidaknya satu valid; menolak None/kosong/whitespace/teks tanpa nomor/nomor terlalu pendek. Assert nilai kolom tidak ditulis ulang. (`tests/test_phone_filter.py`.)
- [x] RED integrasi run dengan fake browser: harga → batas detail/enrichment → filter nomor → save. Assert listing tanpa detail tidak lolos, batas 0 menghasilkan CSV kosong berheader 27 kolom, batas N tidak otomatis bertambah, cleanup tetap berjalan ketika simpan gagal. (`PhoneFilterRunTests`.)
- [x] RED config/API: default false, env 0/1 untuk kedua marketplace, nilai lain ditolak; payload hilang dinormalisasi false; tipe 0/1/string/null ditolak bila field dikirim; field asing tetap ditolak. Assert environment parent/.env tidak berubah, credential tidak masuk respons, dan flag worker tidak tertimpa `.env`. (`tests/test_price_config.py`, `tests/test_web_server.py`.)
- [x] Run `python -m unittest tests.test_phone_filter tests.test_price_config tests.test_web_server tests.test_jobs -v`; simpan bukti RED. (task-4-red.log: 37 tes, 24 failures + 26 errors.)
- [x] Implementasikan filter memakai `extract_phones`/`normalize_phone` existing, hubungkan setelah enrichment sebelum save, konfigurasi class kedua marketplace memakai env_bool, serta normalisasi/allowlist/default/env di server. Tidak menyaring hanya di server pembaca hasil.
- [x] GREEN command sama dan `python -m unittest discover -s tests -v`. Periksa `python scraper_olx.py --help` dan `python scraper_tokopedia.py --help` tetap berhasil. (GREEN command 43 PASS 23.598s; offline discover 88 PASS 44.739s; kedua --help OK; py_compile OK.)

## Task 5 — Checkbox dan hasil tabel/CSV yang konsisten

**Files:** `web/index.html`, `web/app.js`, `tests/browser_dashboard.py`, `.env.example`, `README.md`, `PETUNJUK.txt`, `AGENTS.md`.

**Interfaces:** `require_phone` checkbox dipetakan boolean melalui `readSettings()` dan `applyDefaults()`. Gunakan kontrak Task 4; unduhan tetap file asli.

- [x] RED browser: checkbox default mati, penggantian marketplace membaca defaults boolean (bukan property value), submit mengirim true/false, dan field terkunci ketika job aktif. Jangan mengubah perilaku checkbox random_pages. (`test_require_phone_checkbox_defaults_boolean_submit_and_locking`, `test_require_phone_defaults_are_boolean_when_switching_marketplace`; `random_pages` tetap dicek true/false.)
- [x] RED integrasi lokal: hasil worker nyata dalam proses tes/fake browser berisi baris bernomor dan kosong; flag aktif membuat tabel hanya baris lolos dan CSV download byte-identik dengan file tersaring. Jangan mengklaim filtering terbukti bila worker mock hanya menulis data yang sudah tersaring. (`test_require_phone_filter_changes_table_and_download_from_real_scraper`: `OlxScraper.run()` nyata + browser dipalsukan, env dari POST form; nonaktif 3 baris termasuk kosong, aktif 1 baris, batas detail 2 tidak berubah, URL detail yang diminta sama, unduhan byte-identik.)
- [x] RED nol hasil: checkbox aktif + batas detail 0 menampilkan peringatan jelas tanpa memperluas batas; hasil kosong sukses, download tetap tersedia, tidak ada hasil lama. (`test_require_phone_with_zero_detail_limit_warns_and_keeps_empty_download`: `MAX_DETAIL_ITEMS=0`, peringatan “Batas detail 0… tidak ditambah”, hasil lama hilang, CSV kosong 27 kolom.)
- [x] Run `python -m unittest tests.browser_dashboard -v`; catat RED. (RED dijalankan 4 tes baru: 4 FAIL di setUp karena default `require_phone` dari Task 4 membuat `applyDefaults()` crash tanpa elemen checkbox; log `task-5-red.log`. Full suite dicatat pada GREEN.)
- [x] Implementasikan checkbox, pembacaan boolean, teks batas detail/nomor tidak dijamin, serta dokumentasikan kedua env flags. Pertahankan label/fokus/teks aman dan fallback nomor Tokopedia. (Checkbox di fieldset sehingga terkunci saat job aktif; peringatan `role=status`; hint menyatakan batas detail tidak ditambah dan nomor tidak dijamin; `.env.example`, README, PETUNJUK, AGENTS diperbarui.)
- [x] GREEN browser dan suite offline; catat bukti tabel/download untuk filter aktif/nonaktif. (GREEN: `tests.browser_dashboard` 17 PASS 122.877s Chrome 153.0.8010.48; offline discover 88 PASS 47.775s; py_compile OK. Unduhan aktif/nonaktif byte-identik dengan `outputs/<job_id>/results.csv`.)

## Task 6 — Build baru aman dan validasi paket

**Files:** `build.ps1`, `tests/test_build.py`, `tests/frozen_acceptance.py`, `PETUNJUK.txt`; `ScraperKendaraan.spec` seharusnya tetap.

**Interfaces:** PowerShell `param([string]$Python = 'python', [string]$OutputRoot = 'dist')`; folder aplikasi `<OutputRoot>/ScraperKendaraan`, ZIP `<OutputRoot>/ScraperKendaraan-windows-x64.zip`. Smoke menerima `--archive <path>` dengan default arsip lama untuk kompatibilitas.

- [x] RED build fixture: default unchanged; OutputRoot terpisah diteruskan ke PyInstaller `--distpath`, audit payload dan ZIP menggunakan target yang sama. Sentinel pada dist lama tidak berubah; target aplikasi atau ZIP yang sudah ada menolak sebelum compile. Uji jalur spasi/non-ASCII dan suite/compiler gagal tanpa ZIP.
- [x] Run `python -m unittest tests.test_build -v`; catat RED, lalu implementasikan parameter dan validasi target tanpa recursive delete/overwrite. Perbarui compiler fixture agar menghormati distpath. (RED `task-6-red.log`: 7 tes, 3 FAIL — `--distpath` tidak ada, `-OutputRoot` diabaikan dan dist default dipakai. `build.ps1` sekarang `param([string]$Python = 'python', [string]$OutputRoot = 'dist')`, path target di-resolve penuh, guard existing sebelum compile, `--distpath $outputRootPath`; fixture compiler mengikuti `--distpath`.)
- [x] GREEN build fixture dan suite offline. Jalankan py_compile untuk core, kedua scraper, server, launcher dan app_paths. (GREEN: `tests.test_build` 7 PASS 13.290s; offline discover 91 PASS 47.658s; `py_compile` termasuk `tests/frozen_acceptance.py` OK.)
- [x] Ubah smoke agar memilih arsip eksplisit. Pada jalur live existing, hapus ketergantungan reload untuk menyaksikan transisi final: tunggu status selesai/tabel di tab yang tetap terbuka; pisahkan tes refresh recovery agar masih tercakup. Jalur non-live tidak menjalankan marketplace. (`--archive` default arsip lama; sanitasi env menambah `REQUIRE_PHONE`; live: reload hanya saat running sebagai refresh recovery, lalu `expect` Selesai/tabel tanpa reload; `--help` OK.)
- [x] Setelah mendapat persetujuan eksekusi/build, jalankan `powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -OutputRoot dist-feedback-20261223`. Jika target sudah ada, berhenti dan pilih lokasi baru dengan persetujuan; jangan menimpa. (Build `dist-feedback-20261223` sukses; acceptance live menemukan race intermiten filter lokasi Tokopedia. Perbaikan polling/fail-closed diuji dan build ulang ke target baru `dist-feedback-20261224` tanpa menimpa target lama atau `dist/`.)
- [x] Jalankan `python -m tests.frozen_acceptance --archive dist-feedback-20261223/ScraperKendaraan-windows-x64.zip` untuk smoke non-live. Verifikasi aset baru, endpoint/defaults, folder data di sebelah EXE, dan penutupan normal; distribusi lama tetap utuh. (Smoke non-live PASS untuk `20261223` dan final `20261224`; ekstraksi spasi/non-ASCII, fallback port 8000, aset, folder data di sebelah EXE, restart, dan cleanup OK.)
- [x] Gate izin terpisah: acceptance EXE end-to-end OLX dengan 1 halaman dan 1–2 detail, profil test terpisah dan konfigurasi output baru. Verifikasi loading, selesai tanpa reload, penjual/nomor bila tersedia, filter aktif/nonaktif, CSV 27 kolom dan cleanup. Jangan menggunakan akun/profil lama tanpa izin eksplisit. (Final `20261224` live acceptance PASS dua kali berturut-turut: OLX 6 baris, Tokopedia 0 baris karena filter harga ekstrem, keduanya 27 kolom dan unduhan identik; recovery saat running, selesai tanpa reload, konflik dua POST, job gagal tanpa hasil lama, cleanup tanpa proses tertinggal. Cek EXE tambahan filter nomor pada batas detail 0: nonaktif 6 baris, aktif 0 baris, CSV 27 kolom dan unduhan identik. Dari 6 baris OLX, 2 baris berisi detail penjual; tidak ada nomor HP ditemukan pada run tanpa login ini. Uji lanjutan dengan kredensial `.env` dan profil temp: login berhasil, 2 detail terisi, 1 nomor penjual valid ditemukan; tanpa login klik “Tampilkan nomor” memunculkan modal login sehingga nomor memang tidak tersedia.)
- [ ] Gate terpisah lagi: Windows tanpa Python. Jika mesin tidak tersedia, tandai PENDING, bukan PASS. (PENDING: mesin developer ini memiliki Python; smoke di atas bukan bukti acceptance komputer tanpa Python.)
- [x] Update ledger: lokasi paket baru, tes yang lulus/gagal, keterbatasan live/no-Python dan kontak yang masih tidak tersedia. Jangan commit/push/PR tanpa permintaan pengguna.

## Bukti Awal dan Ledger Eksekusi

**Bukti sebelum plan:** `python -m unittest tests.browser_dashboard -v` menghasilkan 4/4 PASS (20.357 s), worker simulasi, tanpa marketplace. Ini membuktikan baseline UI source, bukan menyelesaikan keluhan EXE. Pemeriksaan metadata menunjukkan EXE serta aset bundle bertanggal 23 Desember 2026; kesamaan isi belum dibuktikan hanya dari ukuran/waktu file.

**Temuan kode, bukan bukti live:** launcher membuka browser default; core membuka Chrome/Edge profil khusus. Frontend sudah memiliki polling 2 detik. Batas detail default 10 dan 0 melewati enrichment. OLX sekarang memakai object iklan pertama, seller_id hanya dari object user, dan reveal digating email/password. Distribusi pengguna memiliki folder profil dan output; jangan overwrite.

| Task | RED: perintah + kegagalan relevan | GREEN/regresi | Status/risiko tersisa |
|---|---|---|---|
| 1 Diagnosis EXE | Browser 7 tes: 2 FAIL (GET jaringan sekali; AbortSignal.timeout hilang), 5 PASS | Baseline offline 61 PASS (32.213s), browser 4 PASS (22.963s), Chrome 153.0.8010.48 | SHA256 ketiga aset bundle identik source. Respons status lambat + sukses/tabel/download tanpa reload PASS. Root cause fixture: catch langsung offline dan pemanggilan timeout API tanpa fallback. API/CSV final sukses, UI offline. Versi browser pengguna/console dan acceptance paket baru belum tersedia; keluhan spesifik pengguna tetap terbuka. Backend polling tidak diubah. |
| 2 Loading/status | 7 tes browser: 2 FAIL diagnosis (network GET, AbortSignal.timeout hilang) + 5 PASS; RED tambahan test task-2-red.log | Browser 13 PASS (94.778s), offline 61 PASS (32.271s) | Backend polling tidak diubah. Root cause frontend diperbaiki via AbortController + validasi terminal + retry GET. Keluhan EXE pengguna tetap terbuka sampai acceptance paket baru. |
| 3 Penjual/kontak | 5 FAIL dari 10 tes (2 Python: reveal tanpa kredensial, cache seller ID kosong; 3 browser: iklan aktif bukan pertama, fallback ad.user_id, URL tanpa iklan cocok); task-3-red.log | 10 PASS (3.154s) task-3-green.log; offline 66 PASS (29.671s); browser dashboard 13 PASS (94.736s); py_compile OK | Fixture lokal, bukan bukti nomor live. seller_id dinormalisasi string; iklan dicocokkan via -iid- URL; gating kredensial dihapus dari enrich_contact. reveal_phone masih memindai body setelah klik tombol normal. Live tetap gate izin. |
| 3A Kategori unit | RED task-3A-red.log: 29 tes, 24 failures + 56 errors (URL/filter kategori, default/penolakan, fixture unit vs aksesoris, form) | GREEN: tests.test_vehicle_categories + tests.test_web_server 29 PASS (26.261s); offline discover 76 PASS (54.348s); browser_dashboard 13 PASS (102.182s); py_compile OK | Opsi 2 disetujui: kategori resmi + validasi unit judul sebelum detail; batas detail tetap; kombinasi tak didukung ditolak; kategori gagal error tanpa fallback diam-diam. Fixture offline, bukan bukti live `vario`; judul tidak lazim bisa tertolak. |
| 4 Filter core/API | RED task-4-red.log: 37 tes, 24 failures + 26 errors (filter unit, integrasi run, config/API/payload) | GREEN target 43 PASS (23.598s); offline discover 88 PASS (44.739s); CLI --help OK; py_compile OK | Filter setelah enrichment sebelum save; batas detail tidak diperluas; flag `REQUIRE_PHONE`/`TOKOPEDIA_REQUIRE_PHONE` boolean, payload lama tanpa field dinormalisasi false. |
| 5 Checkbox/hasil | RED task-5-red.log: 4 tes baru FAIL di setUp (elemen checkbox `require_phone` belum ada; `applyDefaults` crash) | GREEN browser 17 PASS (122.877s, Chrome 153.0.8010.48); offline discover 88 PASS (47.775s); py_compile OK | Checkbox default mati, default boolean saat ganti marketplace, payload true/false, terkunci saat job aktif. Integrasi memakai `OlxScraper.run()` nyata: nonaktif 3 baris (termasuk kosong), aktif 1 baris pada batas detail 2 tanpa ekspansi; unduhan byte-identik. Nol hasil + peringatan batas detail 0, CSV kosong 27 kolom tetap dapat diunduh. |
| 6 Build/acceptance | RED task-6-red.log: 7 tes build, 3 FAIL (`--distpath`/`-OutputRoot` belum ada); live Tokopedia: selector lokasi lama tidak ada sehingga lanjut tanpa filter, aksesori bocor, lokasi/toko tertukar (live-fix-red.log); race modal lokasi (live-filter-race-red.log) | `tests.test_build` 7 PASS (13.290s); offline discover 91→95 PASS (49.276s); py_compile OK; live source OLX 28 baris & Tokopedia 4 baris; `frozen_acceptance` non-live + live PASS pada final `dist-feedback-20261224` (2 live berturut-turut); cek filter HP EXE nonaktif 6 / aktif 0 baris | Live Tokopedia diperbaiki: selector UI saat ini (`btnCL2ShowAllLokasi`/`filter-modal`/`filter-submit`), gagal fail-closed, polling modal, parsa lokasi-toko, ekstra aksesori; docs diperbarui. Build `20261223` dan final `20261224` terpisah, `dist/` lama utuh. No-Python acceptance PENDING; live tanpa login menemukan 0 nomor HP; tes/browser offline hijau. |

## Kriteria Selesai

- Keluhan reload direproduksi/dijelaskan dan transisi final terbukti tanpa reload pada paket baru; bila belum terbukti, laporkan terbuka.
- Loading/tombol/status konsisten, koneksi pulih tanpa membuat job ganda, hasil lama tidak bocor.
- Ekstraksi fixture mengikat penjual ke iklan aktif; sesi tersimpan tidak ditolak hanya karena field kredensial kosong. Nomor tidak dijamin bila OLX tidak menyediakannya.
- Checkbox memfilter data sebelum simpan untuk kedua marketplace, menghormati batas detail, dan tabel/CSV konsisten termasuk nol hasil.
- Pencarian kategori unit motor/mobil mencakup baru/bekas sesuai pilihan yang didukung; fixture aksesoris/sparepart tidak masuk tabel/CSV, keyword/lokasi tetap diterapkan, dan kategori gagal tidak diam-diam memperluas pencarian. Kombinasi yang belum didukung dilaporkan, bukan dijanjikan.
- Suite offline/browser lulus; RED/GREEN dicatat per task; build baru terpisah dan data lama utuh.
- Tidak mengklaim live berhasil atau siap distribusi tanpa bukti acceptance yang sesuai.

## Handoff

Rekomendasi: eksekusi **langsung/Native** berurutan dalam sesi yang sama karena task saling bergantung dan perubahan tetap memakai arsitektur existing. Task 3A menambahkan gate investigasi kategori dan persetujuan desain detail sebelum implementasi kategori. Pengguna meninjau plan dahulu; belum ada izin implementasi dari permintaan membuat plan ini. Delegasi hanya bila pengguna memilihnya. Tidak ada commit otomatis.
