"""Inti scraper multi-marketplace: helper netral + BaseScraper.

Alur standar tiap marketplace: Chrome asli via CDP -> login -> daftar listing ->
keyword -> detail + kontak -> simpan CSV. Bagian yang beda per marketplace
di-override subclass (contoh: scraper_olx.py).
"""

import argparse
import os
import random
import re
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pandas as pd
from playwright.sync_api import sync_playwright

import app_paths

PHONE_RE = re.compile(r"(?:\+62|62|0)8[0-9][0-9\s\-]{7,14}")

# Kandidat nomor HP Indonesia: prefix 0/62/+62 (opsional tanpa 0), pemisah spasi/strip/titik.
PHONE_CANDIDATE_RE = re.compile(r"(?<![\w+])(?:\+?62|0)?8(?:[ \t.\-]?\d){7,11}(?!\d)")


def normalize_phone(raw: str) -> str:
    """Normalisasi nomor HP Indonesia ke format +62...; '' jika tidak valid."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("62"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = digits[1:]
    if not (9 <= len(digits) <= 12) or not digits.startswith("8"):
        return ""
    return f"+62{digits}"


def extract_phones(*texts: str) -> str:
    """Ambil nomor HP unik dari teks (mis. deskripsi), dinormalisasi ke +62... dan dipisah ', '."""
    found = []
    for text in texts:
        text = text or ""
        for m in PHONE_CANDIDATE_RE.finditer(text):
            # Lewati angka harga (didahului "Rp")
            if re.search(r"Rp\.?\s*$", text[max(0, m.start() - 4):m.start()], re.I):
                continue
            phone = normalize_phone(m.group(0))
            if phone and phone not in found:
                found.append(phone)
    return ", ".join(found)

# Skema kolom CSV bersama semua marketplace
DETAIL_FIELDS = [
    "category_id", "brand", "model", "transmission", "mileage",
    "body_type", "engine_capacity", "documents", "ownership_status",
    "seller_type", "seller_id", "seller_name", "seller_profile_url",
    "seller_phone", "seller_email", "seller_verified", "seller_bio",
    "seller_about", "seller_address",
]

CSV_COLUMNS = [
    "source", "title", "price", "year", "location", "posted_at", "url", "image_url",
    *DETAIL_FIELDS,
]


def load_env_file() -> None:
    env_path = app_paths.data_dir() / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def env_optional_int(name: str, default: int | None) -> int | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    if raw.lower() in ("none", "all"):
        return None
    return int(raw)


def env_price(name: str) -> int | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    if not re.fullmatch(r"[0-9]+", raw):
        raise ValueError(f"{name} harus integer rupiah nonnegatif tanpa pemisah")
    return int(raw)


def env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "1" if default else "0").strip()
    if raw not in ("0", "1"):
        raise ValueError(f"{name} harus 0 atau 1")
    return raw == "1"


def env_pair(name: str, default: tuple[int, int]) -> tuple[int, int]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    low, high = (int(part.strip()) for part in raw.split(","))
    return low, high


def launch_chrome_cdp(p, profile_dir: str, start_url: str = "about:blank"):
    """Jalankan Chrome asli lalu attach via CDP.

    Playwright launch() memicu deteksi bot Akamai (endpoint ?source=adpv 403),
    sedangkan Chrome yang dijalankan normal + connect_over_cdp lolos.
    profile_dir sengaja persisten agar sesi login tidak hilang tiap run.
    """
    chrome = next(
        (
            path
            for path in (
                os.environ.get("CHROME_PATH"),
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            )
            if path and os.path.exists(path)
        ),
        None,
    )
    if not chrome:
        raise RuntimeError("Chrome/Edge tidak ditemukan; set CHROME_PATH")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    Path(profile_dir).mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [
            chrome,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--window-size=1400,1000",
            "about:blank",
        ]
    )
    browser = None
    try:
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                time.sleep(0.3)
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        context = browser.contexts[0]
        page = context.pages[0] if context.pages else context.new_page()
        if start_url and start_url != "about:blank":
            page.goto(start_url, wait_until="domcontentloaded", timeout=60000)
            time.sleep(2)
        return browser, page, proc
    except BaseException:
        # Caller belum menerima handle; setup yang diinterupsi tetap harus cleanup.
        close_chrome_cdp(browser, proc)
        raise


def close_chrome_cdp(browser, proc) -> None:
    try:
        browser.close()
    except Exception:
        pass
    try:
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            timeout=10,
        )
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass


def clean_price(raw_text: str):
    digits = re.sub(r"\D", "", raw_text or "")
    return int(digits) if digits else None


def validate_price_range(min_price: int | None, max_price: int | None) -> None:
    for value in (min_price, max_price):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("Batas harga harus integer rupiah nonnegatif atau kosong")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValueError("Harga minimum tidak boleh melebihi maksimum")


def filter_rows_by_price(
    rows: list[dict], min_price: int | None, max_price: int | None
) -> list[dict]:
    validate_price_range(min_price, max_price)
    if min_price is None and max_price is None:
        return rows
    return [
        row for row in rows
        if row.get("price") is not None
        and (min_price is None or row["price"] >= min_price)
        and (max_price is None or row["price"] <= max_price)
    ]


_MOTOR_MODELS = (
    "vario", "beat", "scoopy", "genio", "supra", "revo", "jupiter", "mx", "lagenda",
    "satria", "sonic", "smash", "shogun", "axelo", "address", "nex", "nmax", "aerox",
    "xmax", "r15", "r25", "crf", "pcx", "adv", "cbr", "tiger", "pulsar", "dominar",
    "vespa", "primavera", "sprint", "benelli", "motobi", "bebek", "matic",
)
_MOBIL_MODELS = (
    "avanza", "xenia", "ertiga", "innova", "rush", "terios", "raize", "ayla", "sigra",
    "agya", "calya", "brio", "jazz", "city", "civic", "yaris", "vios", "camry", "corolla",
    "altis", "fortuner", "hilux", "pajero", "xpander", "livina", "x-trail", "xtrail",
    "kick", "march", "juke", "carry", "apv", "strada", "triton", "grandmax", "luxio",
    "traga", "granmax", "bj40", "wuling", "air ev", "binguo", "cloud", "alvez", "confero",
    "cortez", "formo", "sierra", "creta", "venue", "i10", "i20", "xcent", "kona", "ioniq",
    "stargazer", "santafe", "tucson", "rio", "picanto", "sonet", "seltos", "carens",
    "sportage", "carnival", "mazda2", "mazda3", "biante", "mobilio", "brv", "hrv", "hr-v",
    "crv", "cr-v", "forester", "spin", "orlando", "captiva", "trax", "ranger", "everest",
    "ecosport", "glory", "suv", "mpv", "sedan", "hatchback", "pickup", "pick up", "minibus",
    "double cabin",
)
_MOTOR_TYPE_RE = re.compile(r"(?<![a-z0-9])(?:motor|sepeda motor|skuter|moped)(?![a-z0-9])", re.I)
_MOBIL_TYPE_RE = re.compile(r"(?<![a-z0-9])(?:mobil|car|suv|mpv|sedan|hatchback|pickup|pick up|minibus)(?![a-z0-9])", re.I)


def _terms_re(terms: tuple[str, ...]) -> re.Pattern:
    pattern = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.compile(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])", re.I)


_MOTOR_MODEL_RE = _terms_re(_MOTOR_MODELS)
_MOBIL_MODEL_RE = _terms_re(_MOBIL_MODELS)
_NON_UNIT_RE = re.compile(
    r"(?<![a-z0-9])(?:miniatur|diecast|die-cast|mainan|spare\s*part|onderdil|suku\s*cadang"
    r"|jasa\s*servis|bengkel|mesin\s*only|only\s*mesin|hanya\s*mesin|mesin\s*saja)(?![a-z0-9])",
    re.I,
)
_LEADING_NOISE_RE = re.compile(
    r"^(?:(?:dijual|jual|ready|stok|stock|obral|promo|murah|termurah)\b[\s:,-]*)+", re.I
)
_ACCESSORY_HEAD_RE = re.compile(
    r"^(?:ban|velg|rim|pelek|cover|sarung|helm|oli|aki|accu|knalpot|kenalpot|spion|lampu|jok|body"
    r"|fairing|rem|kampas|cakram|shock|shockbreaker|engsel|blok|ecu|solenoid|socket|headlamp|head"
    r"|stir|roof\s*box|tangki|fender|bemper|bumper|grill|kaca|wiper|audio|radio|karpet|tali"
    r"|rantai|gir|gigi|rasio|piston|noken|koil|busi|karburator|klakson|filter|bearing|kaliper|tromol"
    r"|master|piringan|selang|kabel|v-?belt|seragam|jaket|tas|tenda|parkir|kunci|toolkit"
    r"|dongkrak|jasa|servis|miniatur|diecast|mainan|breket|bracket|rangka|frame|sasis"
    r"|kruk|crankshaft|setang|seher)(?![a-z0-9])",
    re.I,
)
_NEW_BARU_ACCESSORY_RE = re.compile(
    r"(?:bonus|gratis|free|dikasih|dapat|plus|include|termasuk|ban|helm|oli|aki|accu|cat|plat"
    r"|pajak|surat|stnk|kunci|lampu|knalpot|velg|rem|jok|cover|body|fairing|spion|mesin|tali"
    r"|rantai|gir|busi|shock)(?![a-z0-9])",
    re.I,
)


def _has_unit_new_condition(text: str) -> bool:
    for match in re.finditer(r"(?<![a-z0-9])baru(?![a-z0-9])", text):
        clause = re.split(r"[;,.]", text[:match.start()])[-1]
        recent = " ".join(re.findall(r"[a-z0-9-]+", clause)[-4:])
        if recent and _NEW_BARU_ACCESSORY_RE.search(recent):
            continue
        if re.match(r"\s+(?:servis|ganti|beli|turun|cuci|isi|pasang)\b", text[match.end():]):
            continue
        return True
    return False


def is_vehicle_unit_title(title: str, vehicle_type: str, condition: str) -> bool:
    if vehicle_type not in ("motor", "mobil") or condition not in ("baru", "bekas"):
        raise ValueError("Kategori unit kendaraan tidak dikenal")
    text = " ".join(str(title or "").lower().split())
    if not text or _NON_UNIT_RE.search(text):
        return False
    if _ACCESSORY_HEAD_RE.match(_LEADING_NOISE_RE.sub("", text).strip()):
        return False
    motor_model, mobil_model = bool(_MOTOR_MODEL_RE.search(text)), bool(_MOBIL_MODEL_RE.search(text))
    if motor_model != mobil_model:
        detected = "motor" if motor_model else "mobil"
    else:
        motor_word, mobil_word = bool(_MOTOR_TYPE_RE.search(text)), bool(_MOBIL_TYPE_RE.search(text))
        if motor_word == mobil_word:
            return False
        detected = "motor" if motor_word else "mobil"
    if detected != vehicle_type:
        return False
    if condition == "baru":
        return not re.search(r"(?<![a-z0-9])bekas(?![a-z0-9])", text)
    return not _has_unit_new_condition(text)


def filter_vehicle_unit_rows(rows: list[dict], vehicle_type: str, condition: str) -> list[dict]:
    if vehicle_type not in ("motor", "mobil") or condition not in ("baru", "bekas"):
        raise ValueError("Kategori unit kendaraan tidak dikenal")
    return [row for row in rows if is_vehicle_unit_title(row.get("title", ""), vehicle_type, condition)]


def filter_rows_by_phone(rows: list[dict], require_phone: bool) -> list[dict]:
    if not require_phone:
        return rows
    return [row for row in rows if extract_phones(row.get("seller_phone") or "")]


def extract_year(parts: list[str], title: str) -> str:
    for p in parts:
        cleaned = p.strip()
        if re.fullmatch(r"(19|20)\d{2}", cleaned):
            return cleaned
    match = re.search(r"\b(19|20)\d{2}\b", title or "")
    return match.group(0) if match else ""


def is_location_line(text: str, hint: str = "") -> bool:
    up = text.upper()
    keys = ["KOTA", "KAB"] + ([hint.upper()] if hint else [])
    return any(k in up for k in keys) or ("," in text and len(text) < 60)


def is_posted_line(text: str) -> bool:
    up = text.upper()
    return (
        "YANG LALU" in up
        or up in {"HARI INI", "KEMARIN"}
        or bool(re.fullmatch(r"\d{1,2}\s+(JAN|FEB|MAR|APR|MEI|JUN|JUL|AGU|SEP|OKT|NOV|DES)", up))
    )


def dismiss_notification_popup(page) -> None:
    try:
        clicked = page.evaluate(r"""() => {
          const btns = [...document.querySelectorAll('button,[role=button],a')];
          const b = btns.find(e => /tidak\s+dulu/i.test((e.innerText || '').trim()));
          if (b) { b.click(); return true; }
          return false;
        }""")
        if clicked:
            time.sleep(random.uniform(1, 2))
    except Exception:
        pass


def is_blocked(page) -> bool:
    """OLX menampilkan halaman 'Ada yang tidak beres' saat mendeteksi bot."""
    try:
        if page.title().strip().lower() == "error":
            return True
        body = page.inner_text("body", timeout=3000).lower()
        return "aktivitas yang tidak biasa" in body or "kesalahan koneksi" in body
    except Exception:
        return False


def page_url(url: str, page_num: int) -> str:
    """Tambahkan ?page=N ke URL tanpa merusak query yang sudah ada."""
    if page_num <= 1:
        return url
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query["page"] = str(page_num)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def reveal_phone(page) -> str:
    """Klik 'Tampilkan nomor' di halaman detail lalu ambil nomor yang muncul."""
    try:
        page.evaluate(r"""() => {
          for (const f of document.querySelectorAll("iframe[id^='moe-onsite-campaign']")) f.remove();
          for (const o of document.querySelectorAll("div.oD_Fv")) o.remove();
          document.body.style.setProperty('overflow', 'auto', 'important');
          const label = [...document.querySelectorAll('div,span,button')]
            .find(e => e.children.length === 0 && /^tampilkan\s+nomor$/i.test((e.innerText || '').trim()));
          if (label) {
            label.scrollIntoView({block: 'center'});
            label.click();
          }
        }""")
    except Exception:
        pass

    for _ in range(10):
        time.sleep(1)
        try:
            m = PHONE_RE.search(page.inner_text("body"))
            if m:
                return re.sub(r"\s+", " ", m.group(0)).strip(" -")
            links = page.eval_on_selector_all(
                "a[href]", "els => els.map(e => e.getAttribute('href') || '')"
            )
            for h in links:
                if any(k in h.lower() for k in ("tel:", "wa.me", "whatsapp")):
                    m = PHONE_RE.search(h)
                    if m:
                        return m.group(0).strip(" -")
        except Exception:
            pass
    return ""


def fetch_seller_contact(page, seller_id: str) -> dict:
    """Ambil kontak penjual dari API user OLX (source=adpv berisi nomor saat login)."""
    if not seller_id:
        return {}
    for suffix in ("?source=adpv", ""):
        try:
            data = page.evaluate(r"""async ([uid, suffix]) => {
              try {
                const r = await fetch('/api/users/' + uid + suffix, {
                  credentials: 'include',
                  headers: {'accept': 'application/json'},
                });
                if (!r.ok) return null;
                const d = (await r.json()).data || {};
                return {
                  phone: d.phone || '',
                  email: (d.contact_mail_list || [])[0] || '',
                  about: d.about || '',
                };
              } catch (e) { return null; }
            }""", [seller_id, suffix])
        except Exception:
            data = None
        if data:
            return data
    return {}


def save_rows(
    rows: list, columns: list, output_csv: str, *, allow_fallback: bool = True
) -> pd.DataFrame:
    """Dedupe berdasarkan url, rapikan kolom, lalu simpan CSV (UTF-8-SIG)."""
    output_csv = str(app_paths.data_dir() / output_csv)
    df = pd.DataFrame(rows)
    print(f"\nTotal rows collected: {len(rows)}")
    if not df.empty:
        df = df[df["url"] != ""].drop_duplicates(subset=["url"], keep="first")
        df["price"] = df["price"].astype("Int64")
        print(f"Unique rows after dedup: {len(df)}")
    else:
        print("DataFrame kosong — tidak ada data terscrape.")
    df = df.reindex(columns=columns)

    saved_path = output_csv
    try:
        df.to_csv(output_csv, index=False, encoding="utf-8-sig")
    except Exception as e:
        print(f"GAGAL simpan CSV: {e}")
        if not allow_fallback:
            raise
        path = Path(output_csv)
        saved_path = str(path.with_name(f"{path.stem}_backup_{int(time.time())}{path.suffix}"))
        try:
            df.to_csv(saved_path, index=False, encoding="utf-8-sig")
            print(f"Disimpan ke fallback: {saved_path}")
        except Exception as e2:
            print(f"Fallback juga gagal: {e2}")
            raise

    df.attrs["output_csv"] = str(saved_path)
    print(f"Selesai! Tersimpan di {saved_path}: {len(df)} baris")

    preview = [c for c in ("title", "price", "year", "location") if c in df.columns]
    if not df.empty and preview:
        print(df[preview].head(10))
    return df


def parse_args(description: str = "Scraper marketplace"):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--random-pages",
        action="store_true",
        help="acak urutan halaman (1..MAX_PAGES) untuk tiap URL",
    )
    return parser.parse_args()


class BaseScraper:
    """Template alur scraping; subclass mengisi bagian spesifik marketplace."""

    name = "base"
    start_url = "about:blank"
    profile_dir = ""
    email = ""
    password = ""

    urls: list[str] = []
    output_csv = "output.csv"
    allow_csv_fallback = True
    csv_columns: list[str] = []
    detail_fields: list[str] = []

    min_price: int | None = None
    max_price: int | None = None
    require_phone = False
    max_pages = 3
    max_retries = 3
    page_delay = (5, 9)      # jeda acak antar halaman (detik)
    retry_wait = (25, 50)    # jeda saat kena blokir (detik)
    detail_delay = (1, 3)    # jeda acak antar detail produk (detik)
    max_detail_items: int | None = 10  # None = semua item

    # --- hook yang wajib diisi subclass ---
    def search_urls(self) -> list[str]:
        return []

    def login(self, page) -> bool:
        return False

    def parse_listing_item(self, item) -> dict:
        raise NotImplementedError

    def extract_detail(self, page) -> dict:
        raise NotImplementedError

    # --- alur umum ---
    def enrich_contact(self, page, detail: dict, phone_by_seller: dict | None = None) -> None:
        """Hook kontak penjual; default kosong untuk marketplace tanpa kontak publik."""
        return None

    def filter_rows_by_unit(self, rows: list[dict]) -> list[dict]:
        """Hook validasi unit kendaraan; default tidak menyaring."""
        return rows

    def open_page(self, page, url: str) -> bool:
        """Buka URL dengan retry saat terblokir/gagal; True jika berhasil dimuat."""
        for attempt in range(1, self.max_retries + 1):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                time.sleep(random.uniform(*self.page_delay))
                if is_blocked(page):
                    wait = random.uniform(*self.retry_wait) * attempt
                    print(f"  Terblokir {self.name}, tunggu {wait:.0f}s lalu coba lagi ({attempt}/{self.max_retries})")
                    time.sleep(wait)
                    continue
                return True
            except Exception as e:
                print(f"  Gagal buka halaman (percobaan {attempt}): {e}")
                time.sleep(random.uniform(*self.retry_wait))
        return False

    def scrape_page(self, page, url: str, rows: list, seen_urls: set, random_pages: bool = False) -> None:
        """Buka URL per halaman (?page=N) dan parse listing unik ke rows.

        Tombol 'Muat lainnya' OLX tidak bereaksi saat diklik lewat automation, jadi
        pagination diambil langsung lewat parameter ?page=N.
        """
        page_nums = list(range(1, self.max_pages + 1))
        if random_pages:
            random.shuffle(page_nums)
        for page_num in page_nums:
            target = page_url(url, page_num)
            print(f"  [hal {page_num}] {target}")

            if not self.open_page(page, target):
                print("  Halaman tetap terblokir, hentikan URL ini.")
                break

            try:
                dismiss_notification_popup(page)

                links = page.locator("a[href*='/item/']")
                total = links.count()
                print(f"  Ditemukan {total} elemen link /item/")

                new_count = 0
                for i in range(total):
                    try:
                        row = self.parse_listing_item(links.nth(i))
                    except Exception as e:
                        print(f"  Lewati item ke-{i}: {e}")
                        continue
                    if row["url"] in seen_urls:
                        continue
                    seen_urls.add(row["url"])
                    rows.append(row)
                    new_count += 1

                print(f"  {new_count} item baru (total {len(rows)})")
                if total == 0 or new_count == 0:
                    break
            except Exception as e:
                print(f"  Gagal memproses URL {target}: {e}")
                break

    def fetch_detail(self, page, row: dict, phone_by_seller: dict | None = None) -> dict:
        """Buka halaman detail satu item, kembalikan dict detail (kosong jika gagal)."""
        for attempt in range(1, self.max_retries + 1):
            try:
                page.goto(row["url"], wait_until="domcontentloaded", timeout=60000)
                time.sleep(random.uniform(*self.detail_delay))
                if is_blocked(page):
                    wait = random.uniform(*self.retry_wait) * attempt
                    print(f"    Terblokir saat ambil detail, tunggu {wait:.0f}s ({attempt}/{self.max_retries})")
                    time.sleep(wait)
                    continue
                detail = self.extract_detail(page)
                if detail:
                    self.enrich_contact(page, detail, phone_by_seller)
                return detail
            except Exception as e:
                print(f"    Gagal ambil detail (percobaan {attempt}): {e}")
                time.sleep(random.uniform(*self.retry_wait))
        return {}

    def enrich_rows_with_detail(self, page, rows: list) -> None:
        targets = rows if self.max_detail_items is None else rows[: self.max_detail_items]
        print(f"\nMengambil detail produk + kontak untuk {len(targets)}/{len(rows)} item...")
        for row in rows:
            for key in self.detail_fields:
                row.setdefault(key, "")
        phone_by_seller = {}
        for idx, row in enumerate(targets, start=1):
            detail = self.fetch_detail(page, row, phone_by_seller)
            for key in self.detail_fields:
                row[key] = detail.get(key, "")
            seller_id = row.get("seller_id", "")
            if seller_id and row.get("seller_phone"):
                phone_by_seller[seller_id] = row["seller_phone"]
            print(f"  [detail {idx}/{len(targets)}] {row.get('title', '')[:45]}")

    def run(self, random_pages: bool = False) -> pd.DataFrame:
        validate_price_range(self.min_price, self.max_price)
        rows = []
        seen_urls = set()

        with sync_playwright() as p:
            browser, page, proc = launch_chrome_cdp(p, self.profile_dir, self.start_url)
            try:
                # Login dulu (jika kredensial diisi) supaya nomor penjual bisa di-reveal
                if self.email and self.password:
                    self.login(page)
                    time.sleep(random.uniform(2, 4))

                # 1) Proses daftar URL utama dulu
                for idx, target_url in enumerate(self.urls, start=1):
                    print(f"[{idx}/{len(self.urls)}] Membuka: {target_url}")
                    self.scrape_page(page, target_url, rows, seen_urls, random_pages)
                    time.sleep(random.uniform(6, 12))

                # 2) Setelah URL selesai, baru lakukan pencarian keyword
                search_urls = self.search_urls()
                for idx, target_url in enumerate(search_urls, start=1):
                    print(f"[SEARCH {idx}/{len(search_urls)}] Membuka: {target_url}")
                    self.scrape_page(page, target_url, rows, seen_urls, random_pages)
                    time.sleep(random.uniform(6, 12))

                before_filter = len(rows)
                rows = filter_rows_by_price(rows, self.min_price, self.max_price)
                print(f"\nFilter harga: {before_filter} -> {len(rows)} item")
                before_unit = len(rows)
                rows = self.filter_rows_by_unit(rows)
                print(f"Filter unit kendaraan: {before_unit} -> {len(rows)} item")

                # 3) Ambil detail produk + kontak untuk tiap item unik yang lolos filter
                self.enrich_rows_with_detail(page, rows)
                before_phone = len(rows)
                rows = filter_rows_by_phone(rows, self.require_phone)
                print(f"Filter nomor HP: {before_phone} -> {len(rows)} item")
            finally:
                close_chrome_cdp(browser, proc)

        return save_rows(
            rows, self.csv_columns, self.output_csv,
            allow_fallback=self.allow_csv_fallback,
        )
