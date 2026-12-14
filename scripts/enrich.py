#!/usr/bin/env python3
"""STEP 2: Enrich every company from its own website (free, no keys).

  python3 enrich.py --in raw.csv --out enriched.csv

For each website it reads the home page + likely contact/about/team pages and adds:
  emails, phones, socials (Instagram, Facebook, LinkedIn, TikTok, YouTube, X),
  tech signals (Meta pixel, Google Ads tag, analytics, booking/chat widgets, site builder),
  website health (https, mobile-ready, copyright year, load time) and a 0-100 site_score
  (low score = weak website = great reason to reach out).
"""
import argparse, html, re, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from common import http_get, read_csv, write_csv, domain_of, norm_url, is_role

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}")
OBF_RE = re.compile(r"([A-Za-z0-9._%+-]+)\s*(?:\[at\]|\(at\)|\sat\s)\s*([A-Za-z0-9-]+)\s*(?:\[dot\]|\(dot\)|\sdot\s)\s*([A-Za-z]{2,24})", re.I)
PHONE_RE = re.compile(r"(?:tel:|\+)\s?[\d][\d\s().-]{7,18}\d")
PLATFORM_DOMAINS = ("godaddy.com", "wix.com", "wixpress.com", "squarespace.com", "wordpress.com", "wpengine.com", "shopify.com", "sentry.io", "leadrouter.com", "example.com", "domain.com", "email.com", "yourdomain.com", "yoursite.com", "company.com", "mysite.com", "sentry-next.wixpress.com")
BAD_EMAIL_END = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js", ".wixpress.com", "sentry.io", "example.com", "domain.com", "email.com", "yourdomain.com")
SOCIAL = {
    "instagram": r"instagram\.com/(?!p/|reel/|explore/|accounts/)([A-Za-z0-9_.]{2,30})",
    "facebook": r"facebook\.com/(?!sharer|tr\?|plugins|dialog)([A-Za-z0-9_.\-]{2,60})",
    "linkedin": r"linkedin\.com/(company|in)/([A-Za-z0-9_\-%]{2,80})",
    "tiktok": r"tiktok\.com/@([A-Za-z0-9_.]{2,30})",
    "youtube": r"youtube\.com/(@[A-Za-z0-9_.\-]{2,40}|channel/[A-Za-z0-9_\-]{10,40}|c/[A-Za-z0-9_\-]{2,40})",
    "x_twitter": r"(?:twitter|x)\.com/(?!share|intent|home)([A-Za-z0-9_]{2,15})",
}
SIGNALS = {
    "meta_pixel": r"connect\.facebook\.net|fbq\(",
    "google_ads": r"googleadservices|gtag\(['\"]config['\"],\s*['\"]AW-|AW-\d{6,}",
    "analytics": r"googletagmanager\.com|google-analytics\.com|gtag\(",
    "booking_widget": r"calendly\.com|acuityscheduling|cal\.com/|youcanbook|squareup\.com/appointments|booksy|vagaro|leadconnectorhq|msgsndr",
    "chat_widget": r"intercom|drift\.com|tawk\.to|crisp\.chat|livechat|tidio|hubspot.*conversations|zendesk",
    "has_form": r"<form",
}
BUILDERS = {"wix": "wix.com|wixstatic", "squarespace": "squarespace", "wordpress": "wp-content|wordpress",
            "shopify": "cdn.shopify|myshopify", "webflow": "webflow", "godaddy": "godaddy|secureserver",
            "gohighlevel": "leadconnectorhq|msgsndr|highlevel", "framer": "framer.com|framerusercontent"}
SUBPAGES = re.compile(r'href=["\']([^"\']*(?:contact|about|team|our-team|staff|people|leadership|agents|meet)[^"\']*)["\']', re.I)


def clean_emails(text, dom):
    text = urllib.parse.unquote(text)
    found = set(m.lower().strip(".") for m in EMAIL_RE.findall(text))
    for a, b, c in OBF_RE.findall(text):
        found.add(f"{a}@{b}.{c}".lower())
    out = []
    for e in found:
        local, edom = e.split("@", 1)
        if e.endswith(BAD_EMAIL_END) or len(e) > 80:
            continue
        if any(edom == p or edom.endswith("." + p) for p in PLATFORM_DOMAINS):
            continue  # website-builder placeholders, tracking and robot addresses
        if sum(ch.isdigit() for ch in local) > 5 or re.match(r"^[0-9a-f]{16,}$", local):
            continue  # auto-generated addresses (lead routers, hashes)
        out.append(e)
    own = [e for e in out if dom and (e.endswith("@" + dom) or e.split("@")[1].endswith("." + dom))]
    if own:
        out = own  # only keep off-domain emails when the site shows none of its own
    # best first: own domain, a real person (not info@/sales@), shorter
    return sorted(out, key=lambda e: (is_role(e), len(e), e))


def crawl(row):
    url = norm_url(row.get("website"))
    out = {}
    if not url:
        out["site_status"] = "no website"
        out["site_score"] = 0
        return {**row, **out}
    t0 = time.time()
    st, final, page = http_get(url)
    if st == 0 and url.startswith("https://"):
        st, final, page = http_get("http://" + url[8:])
    load = round(time.time() - t0, 1)
    if st != 200 or not page:
        return {**row, "site_status": f"down ({st})", "site_score": 0}
    dom = domain_of(final)
    pages = [page]
    links = []
    for m in SUBPAGES.findall(page):
        full = urllib.parse.urljoin(final, html.unescape(m))
        if domain_of(full) == dom and full not in links and "#" not in full[-2:]:
            links.append(full)
    for link in links[:4]:
        s2, _, p2 = http_get(link, timeout=10)
        if s2 == 200:
            pages.append(p2)
    blob = "\n".join(pages)
    text = html.unescape(blob)
    emails = clean_emails(text, dom)
    phones = sorted(set(re.sub(r"[^\d+]", "", p.replace("tel:", "")) for p in PHONE_RE.findall(text)))
    phones = [p for p in phones if 9 <= len(p.lstrip("+")) <= 15][:3]
    out.update({
        "domain": dom,
        "site_status": "ok",
        "emails_found": "; ".join(emails[:6]),
        "email": row.get("email") or (emails[0] if emails else ""),
        "phone": row.get("phone") or (phones[0] if phones else ""),
        "phones_found": "; ".join(phones),
        "pages_read": len(pages),
        "load_seconds": load,
    })
    for k, pat in SOCIAL.items():
        m = re.search(pat, blob, re.I)
        if m and not row.get(k):
            out[k] = "https://" + m.group(0)
    for k, pat in SIGNALS.items():
        out[k] = "yes" if re.search(pat, blob, re.I) else "no"
    out["site_builder"] = next((b for b, pat in BUILDERS.items() if re.search(pat, blob, re.I)), "custom/unknown")
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d\d)", blob, re.I)]
    out["copyright_year"] = max(years) if years else ""
    out["https"] = "yes" if final.startswith("https") else "no"
    out["mobile_ready"] = "yes" if re.search(r'name=["\']viewport', page, re.I) else "no"
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    out["site_title"] = html.unescape(title.group(1)).strip()[:120] if title else ""
    # 0-100: how strong is their website? (low = they need help = good lead for agencies)
    score = 100
    score -= 25 if out["mobile_ready"] == "no" else 0
    score -= 15 if out["https"] == "no" else 0
    score -= 15 if out["has_form"] == "no" and out["booking_widget"] == "no" else 0
    score -= 10 if out["analytics"] == "no" else 0
    score -= 10 if load > 4 else 0
    cy = out["copyright_year"]
    score -= 15 if cy and cy < time.gmtime().tm_year - 2 else 0
    score -= 10 if out["site_builder"] in ("wix", "godaddy") else 0
    out["site_score"] = max(score, 0)
    return {**row, **out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", default="enriched.csv")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    rows = read_csv(a.inp)
    print(f"Enriching {len(rows)} companies from their websites ...")
    done = []
    with ThreadPoolExecutor(a.workers) as ex:
        for i, r in enumerate(ex.map(crawl, rows), 1):
            done.append(r)
            if i % 10 == 0 or i == len(rows):
                print(f"  {i}/{len(rows)}")
    write_csv(a.out, done, ["company", "website", "email", "phone", "site_score"])
    with_email = sum(1 for r in done if r.get("email"))
    print(f"Saved {a.out}: {with_email}/{len(done)} have an email.")


if __name__ == "__main__":
    main()
