"""Scraper iklan kendaraan Tokopedia (marketplace kedua; alur umum di scraper_core)."""

import os
import random
import re
import time
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit

import app_paths

from scraper_core import (
    CSV_COLUMNS,
    DETAIL_FIELDS,
    BaseScraper,
    clean_price,
    dismiss_notification_popup,
    env_bool,
    env_price,
    env_int,
    env_optional_int,
    extract_year,
    extract_phones,
    filter_vehicle_unit_rows,
    load_env_file,
    parse_args,
)

load_env_file()

TOKOPEDIA_SEARCH_KEYWORDS = [
    keyword.strip()
    for keyword in os.environ.get("TOKOPEDIA_SEARCH_KEYWORDS", "").split(",")
    if keyword.strip()
]
TOKOPEDIA_LOCATION = os.environ.get("TOKOPEDIA_LOCATION", "Surabaya").strip()
TOKOPEDIA_OUTPUT_CSV = os.environ.get("TOKOPEDIA_OUTPUT_CSV", "sample_tokopedia.csv")
TOKOPEDIA_MIN_PRICE = env_price("TOKOPEDIA_MIN_PRICE")
TOKOPEDIA_MAX_PRICE = env_price("TOKOPEDIA_MAX_PRICE")
CSV_ALLOW_FALLBACK = env_bool("CSV_ALLOW_FALLBACK", True)
TOKOPEDIA_REQUIRE_PHONE = env_bool("TOKOPEDIA_REQUIRE_PHONE", False)
TOKOPEDIA_MAX_SCROLLS = env_int("TOKOPEDIA_MAX_SCROLLS", 3)
TOKOPEDIA_MAX_DETAIL_ITEMS = env_optional_int("TOKOPEDIA_MAX_DETAIL_ITEMS", 10)

TOKOPEDIA_CATEGORY_DEFINITIONS = {
    "motor-bekas": ("/p/otomotif/sepeda-motor-bekas", "2", "motor", "bekas"),
    "motor-baru": ("/p/otomotif/sepeda-motor", "1", "motor", "baru"),
    "mobil-bekas": ("/p/otomotif/mobil-bekas", "2", "mobil", "bekas"),
    "mobil-baru": ("/p/otomotif/mobil", "1", "mobil", "baru"),
}
TOKOPEDIA_CATEGORY = (os.environ.get("TOKOPEDIA_CATEGORY", "motor-bekas").strip() or "motor-bekas")
if TOKOPEDIA_CATEGORY not in TOKOPEDIA_CATEGORY_DEFINITIONS:
    raise ValueError("Kategori Tokopedia tidak didukung atau belum terverifikasi")
CATEGORY_PATH, CATEGORY_CONDITION, VEHICLE_TYPE, CONDITION = (
    TOKOPEDIA_CATEGORY_DEFINITIONS[TOKOPEDIA_CATEGORY]
)
SEARCH_BASE = f"https://www.tokopedia.com{CATEGORY_PATH}"

PRODUCT_HREFS_JS = r"""() => [...document.querySelectorAll('a[href]')]
  .map(a => a.getAttribute('href') || '')
  .filter(h => h.startsWith('https://www.tokopedia.com/') && h.split('/').length >= 5
    && !h.includes('/search') && !h.includes('/help') && !h.includes('/about')
    && !h.includes('seller.tokopedia') && !h.includes('tokopedia.com/mobile-apps'))"""

META_LINE_RE = re.compile(r"(hemat\b|bisa cod|bonus|terjual|gratis ongkir|cashback|diskon)", re.I)


def build_search_urls(keywords: list[str]) -> list[str]:
    return [
        f"{SEARCH_BASE}?st=product&q={quote_plus(k)}&condition={CATEGORY_CONDITION}"
        for k in keywords
    ]


def _is_meta_line(line: str) -> bool:
    return (
        bool(re.fullmatch(r"\d+%", line))
        or bool(re.fullmatch(r"\d+(\.\d+)?", line))
        or bool(re.match(r"^Rp\s*[\d.]+", line))
        or bool(META_LINE_RE.search(line))
    )


class TokopediaScraper(BaseScraper):
    name = "Tokopedia"
    start_url = "https://www.tokopedia.com/"
    profile_dir = str(app_paths.data_dir() / "tokopedia_profile")
    email = ""
    password = ""
    category_path = CATEGORY_PATH
    category_condition = CATEGORY_CONDITION
    vehicle_type = VEHICLE_TYPE
    condition = CONDITION

    urls = build_search_urls(TOKOPEDIA_SEARCH_KEYWORDS)
    location = TOKOPEDIA_LOCATION
    output_csv = TOKOPEDIA_OUTPUT_CSV
    min_price = TOKOPEDIA_MIN_PRICE
    max_price = TOKOPEDIA_MAX_PRICE
    require_phone = TOKOPEDIA_REQUIRE_PHONE
    allow_csv_fallback = CSV_ALLOW_FALLBACK
    csv_columns = CSV_COLUMNS
    detail_fields = DETAIL_FIELDS

    max_scrolls = TOKOPEDIA_MAX_SCROLLS
    scroll_delay = (2, 3)
    page_delay = (3, 5)
    retry_wait = (15, 30)
    detail_delay = (2, 4)
    max_detail_items = TOKOPEDIA_MAX_DETAIL_ITEMS
    fcity = ""

    def filter_rows_by_unit(self, rows: list[dict]) -> list[dict]:
        return filter_vehicle_unit_rows(rows, self.vehicle_type, self.condition)

    def _verify_category_url(self, url: str) -> None:
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query))
        if (parts.path.rstrip("/") != self.category_path.rstrip("/")
                or query.get("condition") != self.category_condition):
            raise RuntimeError(
                "Kategori/kondisi resmi Tokopedia tidak diterapkan pada halaman; "
                "hentikan agar tidak mengambil pencarian umum"
            )

    def open_page(self, page, url: str) -> bool:
        ok = super().open_page(page, url)
        if ok:
            self._verify_category_url(getattr(page, "url", "") or url)
        return ok

    def parse_listing_item(self, item) -> dict:
        href = item.get_attribute("href") or ""
        full_url = href if href.startswith("http") else f"https://www.tokopedia.com{href}"
        url = full_url.split("?", 1)[0].split("#", 1)[0]
        lines = [line.strip() for line in item.inner_text().splitlines() if line.strip()]

        price = None
        title = ""
        for line in lines:
            if re.match(r"^Rp\s*[\d.]+", line):
                if price is None:
                    price = clean_price(line)
                continue
            if not title and not _is_meta_line(line):
                title = line

        tail = [line for line in lines if not _is_meta_line(line)]
        if len(tail) >= 3:
            location, seller_name = tail[-2], tail[-1]
        elif len(tail) == 2:
            location, seller_name = self.location, tail[-1]
        else:
            location, seller_name = self.location, ""

        img = item.locator("img").first
        image_url = img.get_attribute("src") if img.count() > 0 else ""

        return {
            "source": "Tokopedia",
            "title": title,
            "price": price,
            "year": extract_year(lines, title),
            "location": location,
            "posted_at": "",
            "url": url,
            "image_url": image_url or "",
            "seller_name": seller_name,
        }

    def extract_detail(self, page) -> dict:
        try:
            page.evaluate("() => { const b = document.querySelector(\"[data-testid='btnPDPSeeMore']\"); if (b) b.click(); }")
            time.sleep(0.6)
        except Exception:
            pass
        data = page.evaluate(r"""() => {
          const txt = (sel) => { const e = document.querySelector(sel); return e ? (e.innerText || '').trim() : ''; };
          const info = txt("[data-testid='lblPDPInfoProduk']");
          const kv = {};
          for (const line of info.split('\n')) {
            const i = line.indexOf(':');
            if (i > 0) kv[line.slice(0, i).trim().toLowerCase()] = line.slice(i + 1).trim();
          }
          const cats = [...document.querySelectorAll("nav a[href*='tokopedia.com/p/']")]
            .map(e => (e.innerText || '').replace(/\s+/g, ' ').trim()).filter(Boolean);
          const path = location.pathname.split('/').filter(Boolean);
          return {
            product_name: txt("[data-testid='lblPDPDetailProductName']"),
            description: txt("[data-testid='lblPDPDescriptionProduk']"),
            category: kv['kategori'] || cats[cats.length - 1] || '',
            condition: kv['kondisi'] || '',
            seller_name: txt("[data-testid='llbPDPFooterShopName']"),
            seller_id: path[0] || '',
          };
        }""")
        seller_name = data.get("seller_name", "")
        if not seller_name:
            # fallback dari judul tab: "Jual ... - Kota X - Nama Toko | Tokopedia"
            head = page.title().split("|")[0].strip()
            parts = [p.strip() for p in head.split(" - ") if p.strip()]
            if len(parts) >= 2:
                seller_name = parts[-1]
        seller_id = data.get("seller_id", "")
        description = re.sub(r"^Deskripsi Produk", "", data.get("description", "")).strip()
        seller_phone = extract_phones(description, data.get("product_name", ""))
        return {
            "category_id": data.get("category", ""),
            "brand": "",
            "model": "",
            "transmission": "",
            "mileage": "",
            "body_type": "",
            "engine_capacity": "",
            "documents": "",
            "ownership_status": data.get("condition", ""),
            "seller_type": "",
            "seller_id": seller_id,
            "seller_name": seller_name,
            "seller_profile_url": f"https://www.tokopedia.com/{seller_id}" if seller_id else "",
            "seller_phone": seller_phone,
            "seller_email": "",
            "seller_verified": "",
            "seller_bio": "",
            "seller_about": "",
            "seller_address": "",
        }

    def _with_fcity(self, url: str) -> str:
        if not self.fcity:
            return url
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query))
        query["fcity"] = self.fcity
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

    @staticmethod
    def _poll_js(page, script: str, arg=None, attempts: int = 4, delay: float = 1):
        for attempt in range(attempts):
            try:
                result = page.evaluate(script, arg) if arg is not None else page.evaluate(script)
            except Exception:
                result = None
            if result:
                return result
            if attempt < attempts - 1:
                time.sleep(delay)
        return None

    def _apply_location_filter(self, page) -> None:
        """Pakai filter 'Lokasi' resmi Tokopedia; URL hasilnya memuat fcity (id kota)."""
        clicked = selected = False
        for _ in range(4):
            clicked = bool(self._poll_js(page, r"""() => {
              const link = document.querySelector("[data-testid='btnCL2ShowAllLokasi']");
              if (!link) return false;
              link.click();
              return true;
            }""", attempts=1))
            if clicked:
                selected = bool(self._poll_js(page, r"""(name) => {
                  const modal = document.querySelector("[data-testid='filter-modal']");
                  if (!modal) return false;
                  const inp = [...modal.querySelectorAll("input[name='fcity']")]
                    .find(i => (i.value || '').trim().toLowerCase() === name.toLowerCase());
                  if (!inp) return false;
                  inp.click();
                  return true;
                }""", self.location, attempts=5))
                if selected:
                    break
            time.sleep(1)
        if not clicked:
            raise RuntimeError(
                "Filter lokasi resmi Tokopedia tidak tersedia; hentikan agar tidak mengambil lokasi lain"
            )
        if not selected:
            raise RuntimeError(
                f"Lokasi '{self.location}' tidak ada di filter resmi Tokopedia; hentikan agar tidak mengambil lokasi lain"
            )
        submitted = self._poll_js(page, r"""() => {
          const btn = document.querySelector("[data-testid='filter-submit']");
          if (!btn) return false;
          btn.click();
          return true;
        }""", attempts=5)
        if not submitted:
            raise RuntimeError("Tombol terapkan filter lokasi resmi Tokopedia tidak tersedia; hentikan")
        fcity = ""
        for attempt in range(10):
            fcity = dict(parse_qsl(urlsplit(page.url).query)).get("fcity", "")
            if fcity:
                break
            if attempt < 9:
                time.sleep(1)
        if not fcity:
            raise RuntimeError("Filter lokasi diterapkan tetapi fcity tidak terbaca dari URL; hentikan")
        self.fcity = fcity
        print(f"  Filter lokasi resmi aktif: {self.location} (fcity={fcity})")

    def _collect_cards(self, page, rows: list, seen_urls: set) -> int:
        hrefs = page.evaluate(PRODUCT_HREFS_JS)
        new_count = 0
        for href in dict.fromkeys(hrefs):
            norm = href.split("?", 1)[0].split("#", 1)[0]
            if norm in seen_urls:
                continue
            try:
                item = page.locator(f'a[href="{href}"]').first
                row = self.parse_listing_item(item)
            except Exception as e:
                print(f"  Lewati item: {e}")
                continue
            if not row["title"] or row["url"] in seen_urls:
                continue
            seen_urls.add(row["url"])
            rows.append(row)
            new_count += 1
        return new_count

    def scrape_page(self, page, url: str, rows: list, seen_urls: set, random_pages: bool = False) -> None:
        """Buka search Tokopedia, terapkan filter lokasi resmi, lalu scroll (infinite scroll)."""
        target = self._with_fcity(url)
        print(f"  [search] {target}")
        if not self.open_page(page, target):
            print("  Halaman tetap terblokir, hentikan URL ini.")
            return
        dismiss_notification_popup(page)
        if self.location and not self.fcity:
            self._apply_location_filter(page)
            self._verify_category_url(getattr(page, "url", "") or target)
        try:
            rounds = random.randint(1, self.max_scrolls) if random_pages else self.max_scrolls
            new_count = self._collect_cards(page, rows, seen_urls)
            for _ in range(rounds):
                page.mouse.wheel(0, 3000)
                time.sleep(random.uniform(*self.scroll_delay))
                new_count += self._collect_cards(page, rows, seen_urls)
            print(f"  {new_count} item baru (total {len(rows)})")
        except Exception as e:
            print(f"  Gagal memproses URL {target}: {e}")


def main() -> None:
    args = parse_args("Scraper iklan kendaraan Tokopedia")
    TokopediaScraper().run(random_pages=args.random_pages)


if __name__ == "__main__":
    main()
