"""Shared helpers. Python 3.9+ standard library only. No API keys, no paid services."""
import csv, json, re, ssl, time, urllib.parse, urllib.request

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
CTX = ssl.create_default_context()


def http_get(url, timeout=15, accept="text/html,*/*", data=None, headers=None):
    """GET (or POST if data) a URL. Returns (status, final_url, text). Never raises."""
    h = {"User-Agent": UA, "Accept": accept, "Accept-Language": "en-US,en;q=0.9"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            raw = r.read(2_000_000)
            enc = r.headers.get_content_charset() or "utf-8"
            return r.status, r.geturl(), raw.decode(enc, "replace")
    except urllib.error.HTTPError as e:
        return e.code, url, ""
    except Exception:
        return 0, url, ""


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, first_cols=None):
    cols = list(first_cols or [])
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def domain_of(url):
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    host = urllib.parse.urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def norm_url(url):
    url = (url or "").strip()
    if not url:
        return ""
    return url if url.startswith("http") else "https://" + url


ROLE_WORDS = {"info", "contact", "hello", "hi", "admin", "office", "sales", "support", "help", "team", "enquiries", "inquiries",
              "booking", "bookings", "reservations", "marketing", "careers", "jobs", "hr", "billing", "accounts", "accounting",
              "noreply", "no-reply", "webmaster", "mail", "service", "customerservice", "recruiting", "leasing", "residents",
              "owners", "press", "media", "privacy", "legal", "compliance", "orders", "events", "general", "reception"}


def is_role(email):
    return (email or "").split("@")[0].lower().split("+")[0] in ROLE_WORDS


def polite_sleep(seconds=1.0):
    time.sleep(seconds)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
