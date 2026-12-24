"""Scraper iklan kendaraan OLX (bagian spesifik OLX; alur umum ada di scraper_core)."""

import os
import re
import time
from urllib.parse import quote_plus, urlsplit

import app_paths

from scraper_core import (
    CSV_COLUMNS,
    DETAIL_FIELDS,
    BaseScraper,
    clean_price,
    close_chrome_cdp,
    dismiss_notification_popup,
    env_bool,
    env_price,
    env_int,
    env_optional_int,
    env_pair,
    extract_year,
    fetch_seller_contact,
    filter_vehicle_unit_rows,
    is_location_line,
    is_posted_line,
    launch_chrome_cdp,
    load_env_file,
    parse_args,
    reveal_phone,
)

load_env_file()

# Lokasi & kategori OLX (slug resmi ada di URL OLX). Ganti LOCATION untuk area lain.
LOCATION = os.environ.get("LOCATION", "surabaya-kota_g4000216")
CITY_HINT = LOCATION.split("-")[0].upper()
CATEGORY_DEFINITIONS = {
    "motor-bekas": ("motor-bekas_c200", "motor", "bekas"),
    "mobil-bekas": ("mobil-bekas_c198", "mobil", "bekas"),
    "mobil-baru": ("mobil-baru_c197", "mobil", "baru"),
}
LEGACY_CATEGORY_SLUGS = {
    slug: code for code, (slug, _, _) in CATEGORY_DEFINITIONS.items()
}


def resolve_category(raw_category: str) -> tuple[str, str, str, str]:
    raw = (raw_category or "").strip() or "motor-bekas"
    if raw in CATEGORY_DEFINITIONS:
        code = raw
    elif raw in LEGACY_CATEGORY_SLUGS:
        code = LEGACY_CATEGORY_SLUGS[raw]
    else:
        raise ValueError("Kategori OLX tidak didukung atau belum terverifikasi")
    slug, vehicle_type, condition = CATEGORY_DEFINITIONS[code]
    return code, slug, vehicle_type, condition


CATEGORY_CODE, CATEGORY, VEHICLE_TYPE, CONDITION = resolve_category(
    os.environ.get("CATEGORY", "motor-bekas")
)
SEARCH_BASE = f"https://www.olx.co.id/{LOCATION}/{CATEGORY}"
URLS = [SEARCH_BASE]

# Keyword pencarian khusus, dijalankan SETELAH semua URL di atas selesai.
SEARCH_KEYWORDS = [
    keyword.strip()
    for keyword in os.environ.get("SEARCH_KEYWORDS", "").split(",")
    if keyword.strip()
]

OUTPUT_CSV = os.environ.get("OUTPUT_CSV", "sample_olx.csv")
MIN_PRICE = env_price("MIN_PRICE")
MAX_PRICE = env_price("MAX_PRICE")
CSV_ALLOW_FALLBACK = env_bool("CSV_ALLOW_FALLBACK", True)
REQUIRE_PHONE = env_bool("REQUIRE_PHONE", False)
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


def build_search_urls(keywords: list[str]) -> list[str]:
    """URL pencarian keyword di lokasi sesuai LOCATION."""
    return [f"{SEARCH_BASE}?q={quote_plus(k)}" for k in keywords]


class OlxScraper(BaseScraper):
    name = "OLX"
    start_url = "https://www.olx.co.id/"
    # Profile persisten: sesi login tidak hilang tiap run
    profile_dir = str(app_paths.data_dir() / "olx_profile")
    email = OLX_EMAIL
    password = OLX_PASSWORD
    category_slug = CATEGORY
    vehicle_type = VEHICLE_TYPE
    condition = CONDITION

    urls = URLS
    output_csv = OUTPUT_CSV
    min_price = MIN_PRICE
    max_price = MAX_PRICE
    require_phone = REQUIRE_PHONE
    allow_csv_fallback = CSV_ALLOW_FALLBACK
    csv_columns = CSV_COLUMNS
    detail_fields = DETAIL_FIELDS

    max_pages = MAX_PAGES
    max_retries = MAX_RETRIES
    page_delay = PAGE_DELAY
    retry_wait = RETRY_WAIT
    detail_delay = DETAIL_DELAY
    max_detail_items = MAX_DETAIL_ITEMS

    def search_urls(self) -> list[str]:
        return build_search_urls(SEARCH_KEYWORDS)

    def filter_rows_by_unit(self, rows: list[dict]) -> list[dict]:
        return filter_vehicle_unit_rows(rows, self.vehicle_type, self.condition)

    def _verify_category_url(self, url: str) -> None:
        segments = [segment for segment in urlsplit(url).path.split("/") if segment]
        if self.category_slug not in segments:
            raise RuntimeError(
                "Kategori resmi OLX tidak diterapkan pada halaman; hentikan agar tidak mengambil pencarian umum"
            )

    def open_page(self, page, url: str) -> bool:
        ok = super().open_page(page, url)
        if ok:
            self._verify_category_url(getattr(page, "url", "") or url)
        return ok

    def parse_listing_item(self, item) -> dict:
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
                if is_location_line(line, CITY_HINT):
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

    def extract_detail(self, page) -> dict:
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
          const match = String(location.href).match(/-iid-(\d+)/);
          const activeId = match ? match[1] : '';
          if (!activeId) return {};
          const ad = itemsEl[activeId];
          if (!ad) return {};
          const usersEl = (((app || {}).states || {}).users || {}).elements || {};
          const user = usersEl[String(ad.user_id)] || {};
          const sellerId = String(user.id || ad.user_id || '');
          const params = {};
          for (const p of (ad.parameters || [])) {
            if (p.type === 'multi') params[p.key] = (p.values || []).map(v => v.value_name || v.formatted_value).join(', ');
            else params[p.key] = p.value_name || p.formatted_value || p.value || '';
          }
          const addr = user.showroom_address || {};
          return {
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
            seller_id: sellerId,
            seller_name: user.name || '',
            seller_profile_url: sellerId ? 'https://www.olx.co.id/profile/' + sellerId : '',
            seller_phone: '',
            seller_email: '',
            seller_verified: user.verification_status || '',
            seller_bio: user.bio || '',
            seller_about: '',
            seller_address: [addr.addressLine1, addr.locality, addr.city].filter(Boolean).join(', '),
          };
        }""")

    def enrich_contact(self, page, detail: dict, phone_by_seller: dict | None = None) -> None:
        seller_id = str(detail.get("seller_id") or "")
        contact = fetch_seller_contact(page, seller_id)
        detail["seller_email"] = contact.get("email", "") or detail.get("seller_email", "")
        detail["seller_about"] = contact.get("about", "") or detail.get("seller_about", "")
        detail["seller_phone"] = detail.get("seller_phone", "") or contact.get("phone", "")
        known_phone = (phone_by_seller or {}).get(seller_id) if seller_id else None
        if known_phone:
            detail["seller_phone"] = known_phone
        elif not detail["seller_phone"]:
            detail["seller_phone"] = reveal_phone(page)

    def login(self, page) -> bool:
        """Login OLX pakai OLX_EMAIL/OLX_PASSWORD (best-effort; bisa butuh OTP)."""
        if not (self.email and self.password):
            return False
        print(f"Login OLX sebagai {self.email}...")
        try:
            page.goto("https://www.olx.co.id/account", wait_until="domcontentloaded", timeout=60000)
            time.sleep(3)
            dismiss_notification_popup(page)

            # Profile persisten: sesi login lama bisa masih aktif (input email tidak muncul)
            login_btn = page.get_by_role("button", name=re.compile(r"login", re.I))
            if login_btn.count() == 0 and page.locator("input[type='password']").count() == 0:
                print("  Sudah login (sesi tersimpan)")
                return True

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
            email_input.fill(self.email)
            page.get_by_role("button", name=re.compile(r"lanjut", re.I)).first.click()
            time.sleep(3)

            privacy = page.locator("input#data_privacy_tnc, input[name='data_privacy']")
            if privacy.count() > 0 and not privacy.first.is_checked():
                privacy.first.check(force=True)
                time.sleep(1)

            pwd = page.locator("input[type='password']")
            if pwd.count() > 0:
                pwd.first.fill(self.password)
                page.get_by_role("button", name=re.compile(r"lanjut|masuk|login", re.I)).first.click()
                time.sleep(5)

            logged_in = page.get_by_role("button", name=re.compile(r"login", re.I)).count() == 0
            print(f"  Login {'berhasil' if logged_in else 'belum berhasil (mungkin butuh OTP/verifikasi)'}")
            return logged_in
        except Exception as e:
            print(f"  Login gagal: {e}")
            return False


def main() -> None:
    args = parse_args("Scraper iklan kendaraan OLX")
    OlxScraper().run(random_pages=args.random_pages)


if __name__ == "__main__":
    main()
