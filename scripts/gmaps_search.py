#!/usr/bin/env python3
"""SOURCE: Google Maps, free, runs on your own computer in a hidden browser. No API key, no login.

  python3 gmaps_search.py --query "med spa" --city "Scottsdale, Arizona" --limit 40 --out gmaps.csv
  python3 gmaps_search.py --icp icp.json --limit 40 --out gmaps.csv     # every search_term x every city in your ICP

One-time setup (free, about 150 MB):
  python3 -m pip install --user playwright && python3 -m playwright install chromium

How it stays safe:
  * It only opens PUBLIC Google Maps search pages, like you would in a browser. It never logs in.
  * One page at a time, with a random 2-5 second pause between businesses (human pace).
  * Hard cap per run (--limit, default 60). If Google shows "unusual traffic" or a CAPTCHA it STOPS
    and keeps what it already has. It never tries to solve or bypass a CAPTCHA.
  * Results are business listings only (name, category, rating, reviews, phone, website, address).

Prefer a heavier tool for thousands of rows? See SKILL.md -> "Google Maps at scale" (gosom/google-maps-scraper, MIT).
"""
import argparse, json, os, random, re, sys, time, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import write_csv, norm_url  # noqa: E402

BLOCK_WORDS = ("unusual traffic", "not a robot", "/sorry/", "captcha")


def install_help():
    print("Google Maps source needs the free Playwright browser (one time, ~150 MB):\n"
          "  python3 -m pip install --user playwright && python3 -m playwright install chromium\n"
          "Skipping Google Maps for now. OpenStreetMap / your CSV still work.")


def blocked(page):
    u = page.url.lower()
    try:
        body = page.inner_text("body")[:3000].lower()
    except Exception:
        body = ""
    return any(w in u or w in body for w in BLOCK_WORDS)


def accept_consent(page):
    """EU users get a cookie wall first. Choose the most privacy-preserving option ('Reject all')."""
    if "consent." not in page.url:
        return
    for label in ("Reject all", "Alle ablehnen", "Tout refuser", "Rechazar todo"):
        btn = page.query_selector(f'button:has-text("{label}")')
        if btn:
            btn.click()
            page.wait_for_timeout(2500)
            return


def text(page, sel, attr=None):
    el = page.query_selector(sel)
    if not el:
        return ""
    try:
        return (el.get_attribute(attr) if attr else el.inner_text()) or ""
    except Exception:
        return ""


def collect_links(page, limit):
    feed = page.query_selector('div[role="feed"]')
    links, stale = [], 0
    while len(links) < limit and stale < 4:
        for a in page.query_selector_all("a.hfpxzc"):
            h = a.get_attribute("href")
            if h and h not in links:
                links.append(h)
        if not feed:
            break  # single result: Maps jumped straight to the place page
        before = len(links)
        feed.evaluate("e => e.scrollBy(0, 2500)")
        page.wait_for_timeout(random.randint(1500, 2600))
        if "reached the end of the list" in (feed.inner_text() or "").lower():
            for a in page.query_selector_all("a.hfpxzc"):
                h = a.get_attribute("href")
                if h and h not in links:
                    links.append(h)
            break
        stale = stale + 1 if len(links) == before else 0
    return links[:limit]


def place_details(page, url, query, city):
    page.goto(url, timeout=45000)
    try:
        page.wait_for_selector("h1", timeout=15000)
    except Exception:
        pass
    page.wait_for_timeout(1200)
    rating_block = text(page, "div.F7nice")
    rating = re.search(r"(\d[.,]\d)", rating_block)
    reviews = re.search(r"\(([\d,.\s]+)\)", rating_block) or \
        re.search(r"([\d,.]+)\s+reviews", text(page, '[aria-label$=" reviews"], [aria-label$=" reviews "]', "aria-label"))
    phone = text(page, 'button[data-item-id^="phone:tel:"]', "data-item-id").replace("phone:tel:", "")
    addr = text(page, 'button[data-item-id="address"]', "aria-label").replace("Address:", "").strip()
    return {
        "company": text(page, "h1").strip(),
        "website": norm_url(text(page, 'a[data-item-id="authority"]', "href")),
        "phone": phone,
        "address": addr,
        "city": city,
        "category": text(page, "button.DkEaL").strip(),
        "google_rating": rating.group(1).replace(",", ".") if rating else "",
        "google_reviews": re.sub(r"\D", "", reviews.group(1)) if reviews else "",
        "maps_url": url.split("?")[0],
        "search_query": f"{query} in {city}",
        "source": "google_maps",
    }


def search(queries, limit, headless=True):
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        install_help()
        return None
    rows, seen = [], set()
    per_query = max(5, limit // max(1, len(queries)))
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=headless)
        except Exception as e:
            print(f"Could not start the browser ({str(e)[:120]}).")
            install_help()
            return None
        ctx = browser.new_context(locale="en-US", viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        for q, city in queries:
            if len(rows) >= limit:
                break
            url = "https://www.google.com/maps/search/" + urllib.parse.quote_plus(f"{q} in {city}") + "?hl=en"
            print(f"  Maps: '{q} in {city}' ...", flush=True)
            page.goto(url, timeout=45000)
            accept_consent(page)
            page.wait_for_timeout(2500)
            if blocked(page):
                print("  Google is asking for a CAPTCHA / says unusual traffic. Stopping politely (try again tomorrow, "
                      "or use a smaller --limit). Keeping what we have.")
                break
            links = collect_links(page, min(per_query, limit - len(rows)))
            print(f"    {len(links)} listings found, opening each (human pace) ...", flush=True)
            for i, link in enumerate(links, 1):
                try:
                    r = place_details(page, link, q, city)
                except Exception as e:
                    print(f"    skip one listing ({str(e)[:60]})")
                    continue
                if blocked(page):
                    print("  Google started blocking. Stopping politely, keeping what we have.")
                    browser.close()
                    return rows
                key = (r["company"].lower(), r["phone"])
                if r["company"] and key not in seen:
                    seen.add(key)
                    rows.append(r)
                if i % 10 == 0:
                    print(f"    {i}/{len(links)}", flush=True)
                time.sleep(random.uniform(2.0, 5.0))
        browser.close()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", help='what to search, e.g. "med spa"')
    ap.add_argument("--city", help='"City, State" or "City, Country"')
    ap.add_argument("--icp", help="use search_terms x cities from your icp.json")
    ap.add_argument("--limit", type=int, default=60, help="max businesses this run (keep it under ~150/day)")
    ap.add_argument("--out", default="gmaps.csv")
    ap.add_argument("--show", action="store_true", help="show the browser window")
    a = ap.parse_args()
    if a.icp:
        icp = json.load(open(a.icp, encoding="utf-8"))
        queries = [(t, c) for c in icp["geography"]["cities"] for t in icp.get("search_terms", [])]
    elif a.query and a.city:
        queries = [(a.query, a.city)]
    else:
        ap.error("give --query and --city, or --icp")
    rows = search(queries, min(a.limit, 300), headless=not a.show)
    if rows is None:
        sys.exit(2)
    write_csv(a.out, rows)
    print(f"Saved {len(rows)} Google Maps businesses to {a.out}")


if __name__ == "__main__":
    main()
