import random
import re
import time
import pandas as pd
from playwright.sync_api import sync_playwright

URL = "https://www.olx.co.id/items/q-yamaha-xsr"
OUTPUT_CSV = "sample_olx.csv"
MAX_ROUNDS = 6


def clean_price(raw_text: str):
    digits = re.sub(r"\D", "", raw_text or "")
    return int(digits) if digits else None


def extract_year(parts: list[str], title: str) -> str:
    for p in parts:
        if re.fullmatch(r"(19|20)\d{2}", p.strip()):
            return p.strip()
    match = re.search(r"\b(19|20)\d{2}\b", title or "")
    return match.group(0) if match else ""


def dismiss_notification_popup(page) -> None:
    try:
        btn = page.get_by_role("button", name=re.compile(r"tidak dulu", re.I))
        if btn.count() > 0 and btn.first.is_visible():
            btn.first.click()
            time.sleep(random.uniform(1, 2))
    except Exception:
        pass


def load_more_listings(page, max_rounds: int = MAX_ROUNDS) -> None:
    for putaran in range(max_rounds):
        page.mouse.wheel(0, 1400)
        time.sleep(random.uniform(2, 5))

        tombol_muat = page.get_by_role("button", name=re.compile(r"muat lainnya", re.I))
        if tombol_muat.count() == 0:
            tombol_muat = page.locator("button:has-text('Muat lainnya')")

        try:
            if tombol_muat.count() > 0 and tombol_muat.first.is_visible():
                tombol_muat.first.scroll_into_view_if_needed()
                tombol_muat.first.click()
                print(f"Klik 'Muat lainnya' pada putaran ke-{putaran + 1}")
                time.sleep(random.uniform(2, 5))
            else:
                print("Tombol 'Muat lainnya' tidak terlihat lagi, loop dihentikan.")
                break
        except Exception as e:
            print(f"Lewati klik tombol di putaran {putaran + 1}: {e}")


def parse_listing_item(item) -> dict:
    href = item.get_attribute("href") or ""
    full_url = href if href.startswith("http") else f"https://www.olx.co.id{href}"

    raw_lines = [line.strip() for line in item.inner_text().splitlines() if line.strip()]
    price_raw = raw_lines[0] if len(raw_lines) > 0 else ""
    year_raw = raw_lines[1] if len(raw_lines) > 1 else ""
    title = raw_lines[2] if len(raw_lines) > 2 else ""
    location = raw_lines[3] if len(raw_lines) > 3 else ""
    posted_at = raw_lines[4] if len(raw_lines) > 4 else ""

    img = item.locator("img").first
    image_url = img.get_attribute("src") if img.count() > 0 else ""

    return {
        "source": "OLX",
        "title": title,
        "price": clean_price(price_raw),
        "year": extract_year([year_raw], title),
        "location": location,
        "posted_at": posted_at,
        "url": full_url,
        "image_url": image_url or "",
    }


def main() -> None:
    rows = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)

        time.sleep(random.uniform(3, 5))
        dismiss_notification_popup(page)

        page.mouse.wheel(0, 1000)
        time.sleep(random.uniform(2, 3))

        load_more_listings(page, max_rounds=MAX_ROUNDS)

        links = page.locator("a[href*='/item/']")
        total = links.count()

        for i in range(total):
            try:
                rows.append(parse_listing_item(links.nth(i)))
            except Exception as e:
                print(f"Lewati item ke-{i} karena error: {e}")
                continue

        browser.close()

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[df["url"] != ""].drop_duplicates(subset=["url"], keep="first")

    df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")
    print(f"Berhasil simpan {len(df)} baris ke {OUTPUT_CSV}")
    if not df.empty:
        print(df[["title", "price", "year", "location"]].head(5))


if __name__ == "__main__":
    main()