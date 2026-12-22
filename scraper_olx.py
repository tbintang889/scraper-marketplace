import argparse
import os
import random
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit

import pandas as pd
from playwright.sync_api import sync_playwright


def load_env_file() -> None:
    env_path = Path(__file__).with_name(".env")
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


def env_pair(name: str, default: tuple[int, int]) -> tuple[int, int]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    low, high = (int(part.strip()) for part in raw.split(","))
    return low, high


load_env_file()

# Lokasi & kategori OLX (slug ada di URL OLX). Ganti LOCATION untuk area lain.
LOCATION = os.environ.get("LOCATION", "surabaya-kota_g4000216")
CITY_HINT = LOCATION.split("-")[0].upper()
CATEGORY = os.environ.get("CATEGORY", "motor-bekas_c200")
SEARCH_BASE = f"https://www.olx.co.id/{LOCATION}/{CATEGORY}"
URLS = [SEARCH_BASE]

# Keyword pencarian khusus, dijalankan SETELAH semua URL di atas selesai.
SEARCH_KEYWORDS = [
    keyword.strip()
    for keyword in os.environ.get("SEARCH_KEYWORDS", "").split(",")
    if keyword.strip()
]

OUTPUT_CSV = os.environ.get("OUTPUT_CSV", "sample_olx.csv")
MAX_PAGES = env_int("MAX_PAGES", 3)
MAX_RETRIES = env_int("MAX_RETRIES", 3)
PAGE_DELAY = env_pair("PAGE_DELAY", (5, 9))      # jeda acak antar halaman (detik)
RETRY_WAIT = env_pair("RETRY_WAIT", (25, 50))    # jeda saat kena blokir OLX (detik)
DETAIL_DELAY = env_pair("DETAIL_DELAY", (1, 3))  # jeda acak antar detail produk (detik)

# Batas jumlah item yang diambil detailnya (None = semua item)
MAX_DETAIL_ITEMS = env_optional_int("MAX_DETAIL_ITEMS", 10)

# Isi akun OLX agar tombol "Tampilkan nomor" bisa reveal nomor penjual.
# Kosongkan jika tidak mau login (seller_phone akan kosong).
OLX_EMAIL = os.environ.get("OLX_EMAIL", "")
OLX_PASSWORD = os.environ.get("OLX_PASSWORD", "")

# Kolom detail produk + kontak (diambil dari halaman detail tiap item)
DETAIL_FIELDS = [
    "description", "category_id", "brand", "model", "transmission", "mileage",
    "body_type", "engine_capacity", "documents", "ownership_status",
    "seller_type", "seller_id", "seller_name", "seller_profile_url",
    "seller_phone", "seller_email", "seller_verified", "seller_bio",
    "seller_about", "seller_address",
]

CSV_COLUMNS = [
    "source", "title", "price", "year", "location", "posted_at", "url", "image_url",
    *DETAIL_FIELDS,
]

def launch_chrome_cdp(p):
    """Jalankan Chrome asli lalu attach via CDP.

    Playwright launch() memicu deteksi bot Akamai (endpoint ?source=adpv 403),
    sedangkan Chrome yang dijalankan normal + connect_over_cdp lolos.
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
    profile = str(Path(__file__).parent / "olx_profile")
    Path(profile).mkdir(exist_ok=True)
    proc = subprocess.Popen(
        [
            chrome,
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--window-size=1400,1000",
            "about:blank",
        ]
    )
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
    page.goto("https://www.olx.co.id/", wait_until="domcontentloaded", timeout=60000)
    time.sleep(2)
    return browser, page, proc, profile


def close_chrome_cdp(browser, proc, profile: str) -> None:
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
    # shutil.rmtree(profile, ignore_errors=True)


def clean_price(raw_text: str):
    digits = re.sub(r"\D", "", raw_text or "")
    return int(digits) if digits else None


def extract_year(parts: list[str], title: str) -> str:
    for p in parts:
        cleaned = p.strip()
        if re.fullmatch(r"(19|20)\d{2}", cleaned):
            return cleaned
    match = re.search(r"\b(19|20)\d{2}\b", title or "")
    return match.group(0) if match else ""


def is_location_line(text: str) -> bool:
    up = text.upper()
    return any(k in up for k in ["KOTA", "KAB", CITY_HINT]) or (
        "," in text and len(text) < 60
    )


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


def parse_listing_item(item) -> dict:
    href = item.get_attribute("href") or ""
    full_url = href if href.startswith("http") else f"https://www.olx.co.id{href}"

    lines = [line.strip() for line in item.inner_text().splitlines() if line.strip()]

    price_val = None
    for line in lines:
        if "RP" in line.upper() and "BLN" not in line.upper() and "JT/BLN" not in line.upper():
            price_val = clean_price(line)
            if price_val:
                break

    if price_val is None:
        for line in lines:
            if "RP" in line.upper():
                price_val = clean_price(line)
                if price_val:
                    break

    location = ""
    for line in lines:
        if any(k in line.upper() for k in ("KOTA", "KAB", CITY_HINT)):
            location = line
            break
    if not location:
        for line in lines:
            if is_location_line(line):
                location = line
                break

    posted_at = ""
    for line in reversed(lines):
        if is_posted_line(line):
            posted_at = line
            break

    # Pilih kandidat judul yang bukan harga/cicilan, bukan tahun saja, bukan lokasi, dan bukan waktu posting
    candidates = []
    for line in lines:
        up = line.upper()
        if line == location or line == posted_at:
            continue
        if re.fullmatch(r"(19|20)\d{2}", line):
            continue
        if "CICILAN" in up or "/BLN" in up:
            continue
        if up.startswith("RP ") and re.sub(r"[^\d]", "", line).isdigit():
            continue
        candidates.append(line)

    title = max(candidates, key=len) if candidates else ""
    year = extract_year(lines, title)

    img = item.locator("img").first
    image_url = img.get_attribute("src") if img.count() > 0 else ""

    return {
        "source": "OLX",
        "title": title,
        "price": price_val,
        "year": year,
        "location": location,
        "posted_at": posted_at,
        "url": full_url,
        "image_url": image_url or "",
    }


def build_search_urls(keywords: list[str]) -> list[str]:
    """URL pencarian keyword di lokasi sesuai LOCATION."""
    return [f"{SEARCH_BASE}?q={quote_plus(k)}" for k in keywords]


def scrape_page(
    page, url: str, rows: list, seen_urls: set, random_pages: bool = False
) -> None:
    """Buka URL OLX per halaman (?page=N) dan parse listing unik ke rows.

    Tombol 'Muat lainnya' OLX tidak bereaksi saat diklik lewat automation, jadi
    pagination diambil langsung lewat parameter ?page=N.
    """
    page_nums = list(range(1, MAX_PAGES + 1))
    if random_pages:
        random.shuffle(page_nums)
    for page_num in page_nums:
        target = page_url(url, page_num)
        print(f"  [hal {page_num}] {target}")

        loaded = False
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                page.goto(target, wait_until="domcontentloaded", timeout=60000)
                time.sleep(random.uniform(*PAGE_DELAY))
                if is_blocked(page):
                    wait = random.uniform(*RETRY_WAIT) * attempt
                    print(f"  Terblokir OLX, tunggu {wait:.0f}s lalu coba lagi ({attempt}/{MAX_RETRIES})")
                    time.sleep(wait)
                    continue
                loaded = True
                break
            except Exception as e:
                print(f"  Gagal buka halaman (percobaan {attempt}): {e}")
                time.sleep(random.uniform(*RETRY_WAIT))
        if not loaded:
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
                    row = parse_listing_item(links.nth(i))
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


def extract_detail(page) -> dict:
    """Ambil detail produk + kontak dari state window.__APP di halaman item."""
    return page.evaluate(r"""() => {
      const scripts = [...document.querySelectorAll('script')].map(e => e.textContent || '');
      const raw = scripts.find(t => t.includes('window.__APP'));
      if (!raw) return {};
      let app;
      try {
        const src = raw.slice(raw.indexOf('window.__APP') + 'window.__APP'.length)
          .trim().replace(/^=\s*/, '').replace(/;?\s*$/, '');
        app = new Function('return ' + src + ';')();
      } catch (e) { return {}; }
      const itemsEl = (((app || {}).states || {}).items || {}).elements || {};
      const ad = itemsEl[Object.keys(itemsEl)[0]];
      if (!ad) return {};
      const usersEl = (((app || {}).states || {}).users || {}).elements || {};
      const user = usersEl[String(ad.user_id)] || {};
      const params = {};
      for (const p of (ad.parameters || [])) {
        if (p.type === 'multi') params[p.key] = (p.values || []).map(v => v.value_name || v.formatted_value).join(', ');
        else params[p.key] = p.value_name || p.formatted_value || p.value || '';
      }
      const addr = user.showroom_address || {};
      return {
        description: ad.description || '',
        category_id: ad.category_id || '',
        brand: params['make'] || '',
        model: params['m_tipe'] || '',
        transmission: params['m_transmission'] || '',
        mileage: params['mileage'] || '',
        body_type: params['m_body'] || '',
        engine_capacity: params['m_engine_capacity'] || '',
        documents: params['document_availability'] || '',
        ownership_status: params['ownership_status'] || '',
        seller_type: params['m_seller_type'] || '',
        seller_id: user.id || '',
        seller_name: user.name || '',
        seller_profile_url: user.id ? 'https://www.olx.co.id/profile/' + user.id : '',
        seller_phone: '',
        seller_email: '',
        seller_verified: user.verification_status || '',
        seller_bio: user.bio || '',
        seller_about: '',
        seller_address: [addr.addressLine1, addr.locality, addr.city].filter(Boolean).join(', '),
      };
    }""")


PHONE_RE = re.compile(r"(?:\+62|62|0)8[0-9][0-9\s\-]{7,14}")


def login_olx(page) -> bool:
    """Login OLX pakai OLX_EMAIL/OLX_PASSWORD (best-effort; bisa butuh OTP)."""
    if not (OLX_EMAIL and OLX_PASSWORD):
        return False
    print(f"Login OLX sebagai {OLX_EMAIL}...")
    try:
        page.goto("https://www.olx.co.id/account", wait_until="domcontentloaded", timeout=60000)
        time.sleep(3)
        dismiss_notification_popup(page)

        email_input = page.locator(
            "input#email_input_field, input[name='email'], input[type='email']"
        ).first
        for _ in range(3):
            email_btn = page.get_by_role("button", name=re.compile(r"email", re.I))
            if email_btn.count() > 0:
                try:
                    email_btn.first.click(timeout=5000)
                except Exception:
                    pass
            time.sleep(2)
            dismiss_notification_popup(page)
            try:
                email_input.wait_for(state="visible", timeout=3000)
                break
            except Exception:
                continue
        email_input.fill(OLX_EMAIL)
        page.get_by_role("button", name=re.compile(r"lanjut", re.I)).first.click()
        time.sleep(3)

        privacy = page.locator("input#data_privacy_tnc, input[name='data_privacy']")
        if privacy.count() > 0 and not privacy.first.is_checked():
            privacy.first.check(force=True)
            time.sleep(1)

        pwd = page.locator("input[type='password']")
        if pwd.count() > 0:
            pwd.first.fill(OLX_PASSWORD)
            page.get_by_role("button", name=re.compile(r"lanjut|masuk|login", re.I)).first.click()
            time.sleep(5)

        logged_in = page.get_by_role("button", name=re.compile(r"login", re.I)).count() == 0
        print(f"  Login {'berhasil' if logged_in else 'belum berhasil (mungkin butuh OTP/verifikasi)'}")
        return logged_in
    except Exception as e:
        print(f"  Login gagal: {e}")
        return False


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


def fetch_detail(page, row: dict, phone_by_seller: dict | None = None) -> dict:
    """Buka halaman detail satu item, kembalikan dict detail (kosong jika gagal)."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            page.goto(row["url"], wait_until="domcontentloaded", timeout=60000)
            time.sleep(random.uniform(*DETAIL_DELAY))
            if is_blocked(page):
                wait = random.uniform(*RETRY_WAIT) * attempt
                print(f"    Terblokir saat ambil detail, tunggu {wait:.0f}s ({attempt}/{MAX_RETRIES})")
                time.sleep(wait)
                continue
            detail = extract_detail(page)
            if detail:
                contact = fetch_seller_contact(page, detail.get("seller_id", ""))
                detail["seller_email"] = contact.get("email", "")
                detail["seller_about"] = contact.get("about", "")
                if not detail.get("seller_phone"):
                    detail["seller_phone"] = contact.get("phone", "")
                known_phone = (phone_by_seller or {}).get(detail.get("seller_id", ""))
                if known_phone:
                    detail["seller_phone"] = known_phone
                elif not detail.get("seller_phone") and OLX_EMAIL and OLX_PASSWORD:
                    detail["seller_phone"] = reveal_phone(page)
            return detail
        except Exception as e:
            print(f"    Gagal ambil detail (percobaan {attempt}): {e}")
            time.sleep(random.uniform(*RETRY_WAIT))
    return {}


def enrich_rows_with_detail(page, rows: list) -> None:
    targets = rows if MAX_DETAIL_ITEMS is None else rows[:MAX_DETAIL_ITEMS]
    print(f"\nMengambil detail produk + kontak untuk {len(targets)}/{len(rows)} item...")
    for row in rows:
        for key in DETAIL_FIELDS:
            row.setdefault(key, "")
    phone_by_seller = {}
    for idx, row in enumerate(targets, start=1):
        detail = fetch_detail(page, row, phone_by_seller)
        for key in DETAIL_FIELDS:
            row[key] = detail.get(key, "")
        seller_id = row.get("seller_id", "")
        if seller_id and row.get("seller_phone"):
            phone_by_seller[seller_id] = row["seller_phone"]
        print(f"  [detail {idx}/{len(targets)}] {row.get('title', '')[:45]}")


def parse_args():
    parser = argparse.ArgumentParser(description="Scraper iklan kendaraan OLX")
    parser.add_argument(
        "--random-pages",
        action="store_true",
        help="acak urutan halaman (1..MAX_PAGES) untuk tiap URL",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    rows = []
    seen_urls = set()

    with sync_playwright() as p:
        browser, page, proc, profile = launch_chrome_cdp(p)
        try:
            # Login dulu (jika kredensial diisi) supaya nomor penjual bisa di-reveal
            if OLX_EMAIL and OLX_PASSWORD:
                login_olx(page)
                time.sleep(random.uniform(2, 4))

            # 1) Proses daftar URL utama dulu
            for idx, target_url in enumerate(URLS, start=1):
                print(f"[{idx}/{len(URLS)}] Membuka: {target_url}")
                scrape_page(
                    page, target_url, rows, seen_urls,
                    random_pages=args.random_pages,
                )
                time.sleep(random.uniform(6, 12))

            # 2) Setelah URL selesai, baru lakukan pencarian keyword di lokasi
            search_urls = build_search_urls(SEARCH_KEYWORDS)
            for idx, target_url in enumerate(search_urls, start=1):
                print(f"[SEARCH {idx}/{len(search_urls)}] Membuka: {target_url}")
                scrape_page(
                    page, target_url, rows, seen_urls,
                    random_pages=args.random_pages,
                )
                time.sleep(random.uniform(6, 12))

            # 3) Ambil detail produk + kontak untuk tiap item unik
            enrich_rows_with_detail(page, rows)
        finally:
            close_chrome_cdp(browser, proc, profile)

    df = pd.DataFrame(rows)
    print(f"\nTotal rows collected: {len(rows)}")
    if not df.empty:
        df = df[df["url"] != ""].drop_duplicates(subset=["url"], keep="first")
        df["price"] = df["price"].astype("Int64")
        print(f"Unique rows after dedup: {len(df)}")
    else:
        print("DataFrame kosong — tidak ada data terscrape.")
    df = df.reindex(columns=CSV_COLUMNS)

    try:
        df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")
        print(f"Selesai! Tersimpan di {OUTPUT_CSV}: {len(df)} baris")
    except Exception as e:
        print(f"GAGAL simpan CSV: {e}")
        # Fallback: coba simpan ke nama lain
        fallback = OUTPUT_CSV.replace(".csv", f"_backup_{int(time.time())}.csv")
        try:
            df.to_csv(fallback, index=False, encoding="utf-8-sig")
            print(f"Disimpan ke fallback: {fallback}")
        except Exception as e2:
            print(f"Fallback juga gagal: {e2}")

    if not df.empty:
        print(df[["title", "price", "year", "location"]].head(10))


if __name__ == "__main__":
    main()