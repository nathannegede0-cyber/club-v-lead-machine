"""Shared helpers. Python 3.9+ standard library only. No API keys, no paid services.

Optional upgrades are used automatically when installed (never required):
  phonenumbers  -> stricter phone validation + E.164 formatting
  dnspython     -> MX/TXT lookups straight from DNS (otherwise DNS-over-HTTPS is used)
  playwright    -> Google Maps source (scripts/gmaps_search.py)
"""
import csv, difflib, html, json, os, re, ssl, threading, time, unicodedata, urllib.parse, urllib.request

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
CTX = ssl.create_default_context()

try:
    import phonenumbers  # optional
except Exception:  # pragma: no cover
    phonenumbers = None


def http_get(url, timeout=15, accept="text/html,*/*", data=None, headers=None, max_bytes=2_000_000):
    """GET (or POST if data) a URL. Returns (status, final_url, text). Never raises.
    status 0 = network error, -1 = SSL certificate error."""
    h = {"User-Agent": UA, "Accept": accept, "Accept-Language": "en-US,en;q=0.9"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            raw = r.read(max_bytes)
            enc = r.headers.get_content_charset() or "utf-8"
            _TL.headers = dict(r.headers)
            return r.status, r.geturl(), raw.decode(enc, "replace")
    except urllib.error.HTTPError as e:
        return e.code, url, ""
    except urllib.error.URLError as e:
        if isinstance(getattr(e, "reason", None), ssl.SSLError) or "CERTIFICATE" in str(e).upper():
            return -1, url, ""
        return 0, url, ""
    except Exception:
        return 0, url, ""


_TL = threading.local()


def last_headers():
    """Response headers of the last successful http_get in THIS thread."""
    return getattr(_TL, "headers", {}) or {}


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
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


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def domain_of(url):
    if not url:
        return ""
    url = url.strip()
    if "@" in url and "/" not in url:
        url = url.split("@", 1)[1]
    if "://" not in url:
        url = "http://" + url
    host = urllib.parse.urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def norm_url(url):
    url = (url or "").strip()
    if not url:
        return ""
    url = url if url.startswith("http") else "https://" + url
    # drop tracking junk (utm_*) that Google Maps adds
    p = urllib.parse.urlparse(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query) if not k.lower().startswith("utm_")]
    return urllib.parse.urlunparse(p._replace(query=urllib.parse.urlencode(q), fragment=""))


ROLE_WORDS = {"info", "contact", "hello", "hi", "admin", "office", "sales", "support", "help", "team", "enquiries", "inquiries",
              "enquiry", "inquiry", "booking", "bookings", "reservations", "marketing", "careers", "jobs", "hr", "billing",
              "accounts", "accounting", "noreply", "no-reply", "donotreply", "webmaster", "mail", "service", "customerservice",
              "recruiting", "leasing", "residents", "owners", "press", "media", "privacy", "legal", "compliance", "orders",
              "events", "general", "reception", "frontdesk", "front.desk", "appointments", "appointment", "schedule",
              "scheduling", "newpatients", "patients", "care", "concierge", "studio", "shop", "store", "welcome", "ask",
              "questions", "feedback", "listings", "rentals", "lettings", "property", "properties", "realestate", "online"}


def is_role(email):
    local = (email or "").split("@")[0].lower().split("+")[0]
    return local in ROLE_WORDS or re.sub(r"[\d._-]+$", "", local) in ROLE_WORDS


def polite_sleep(seconds=1.0):
    time.sleep(seconds)


# ---------- text helpers ----------
BLOCK_TAGS = re.compile(r"<(?:/?(?:p|div|br|li|h[1-6]|tr|td|th|section|article|header|footer|span|a|strong|b|figcaption|dd|dt))\b[^>]*>", re.I)


def html_to_lines(page):
    """Strip HTML into clean text lines (keeps block boundaries, used for name/title detection)."""
    page = re.sub(r"(?is)<(script|style|noscript|svg|template)[^>]*>.*?</\1>", " ", page)
    page = BLOCK_TAGS.sub("\n", page)
    page = re.sub(r"<[^>]+>", " ", page)
    page = html.unescape(page)
    lines = [re.sub(r"\s+", " ", l).strip(" |•·-–—,") for l in page.split("\n")]
    return [l for l in lines if l]


def ascii_fold(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()


COMPANY_STOP = {"the", "and", "of", "llc", "inc", "ltd", "co", "corp", "company", "group", "pllc", "pc", "pa", "llp",
                "fzco", "fze", "dmcc", "gmbh", "sa", "srl", "bv", "plc", "&", "-", "l.l.c", "l.l.c."}


def name_key(name):
    """Normalize a company name for fuzzy matching."""
    s = ascii_fold(name).lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(w for w in s.split() if w not in COMPANY_STOP)


def similar(a, b):
    a, b = name_key(a), name_key(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def domain_matches_company(domain, company, site_title=""):
    """yes / partial / no : does the website domain plausibly belong to this company name?"""
    if not domain or not company:
        return ""
    label = domain.split(".")[0].replace("-", "")
    key = name_key(company)
    squashed = key.replace(" ", "")
    if not squashed:
        return ""
    if squashed in label or label in squashed or difflib.SequenceMatcher(None, squashed, label).ratio() >= 0.75:
        return "yes"
    words = [w for w in key.split() if len(w) >= 4]
    if any(w in label for w in words):
        return "partial" if len(words) > 1 else "yes"
    initials = "".join(w[0] for w in key.split())
    if len(initials) >= 2 and label.startswith(initials):
        return "partial"
    if site_title and similar(company, site_title.split("|")[0].split(" - ")[0]) >= 0.6:
        return "partial"
    return "no"


# ---------- phones ----------
def normalize_phone(raw, region="US"):
    """Return (e164, valid_flag) where valid_flag is 'yes' / 'no' / ''. Uses phonenumbers if installed."""
    raw = (raw or "").strip()
    if not raw:
        return "", ""
    raw = raw.replace("tel:", "").replace("phone:", "")
    region = (region or "US").upper()
    if phonenumbers:
        try:
            n = phonenumbers.parse(raw, region)
            e164 = phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164)
            return e164, "yes" if phonenumbers.is_valid_number(n) else "no"
        except Exception:
            return re.sub(r"[^\d+]", "", raw), "no"
    digits = re.sub(r"\D", "", raw)
    plus = raw.strip().startswith("+") or raw.strip().startswith("00")
    if raw.strip().startswith("00"):
        digits = digits[2:]
    if plus:
        e164 = "+" + digits
    elif region in ("US", "CA") and len(digits) == 10:
        e164 = "+1" + digits
    elif region in ("US", "CA") and len(digits) == 11 and digits.startswith("1"):
        e164 = "+" + digits
    else:
        cc = {"AE": "971", "GB": "44", "UK": "44", "AU": "61", "DE": "49", "FR": "33", "ES": "34", "IT": "39", "NL": "31",
              "IN": "91", "SA": "966", "QA": "974", "ZA": "27", "NZ": "64", "IE": "353", "SG": "65", "ET": "251"}.get(region)
        e164 = ("+" + cc + digits.lstrip("0")) if cc else digits
    n = len(e164.lstrip("+"))
    ok = 8 <= n <= 15 and len(set(digits)) > 2
    if e164.startswith("+1") and n == 11:
        ok = ok and e164[2] not in "01" and e164[5] not in "01"  # NANP area/exchange codes never start 0/1
    return e164, "yes" if ok else "no"


def phone_key(raw, region="US"):
    e, _ = normalize_phone(raw, region)
    return re.sub(r"\D", "", e)[-9:] if e else ""


# ---------- DNS (DNS-over-HTTPS fallback, dnspython if present) ----------
try:
    import dns.resolver as _dnsr  # optional
except Exception:  # pragma: no cover
    _dnsr = None

_DNS_CACHE = {}


def dns_query(name, rtype):
    """Returns ('ok', [answers]) / ('nxdomain', []) / ('error', [])."""
    key = (name.lower(), rtype)
    if key in _DNS_CACHE:
        return _DNS_CACHE[key]
    res = ("error", [])
    if _dnsr:
        try:
            ans = _dnsr.resolve(name, rtype, lifetime=8)
            res = ("ok", [a.to_text() for a in ans])
        except _dnsr.NXDOMAIN:
            res = ("nxdomain", [])
        except (_dnsr.NoAnswer, _dnsr.NoNameservers):
            res = ("ok", [])
        except Exception:
            res = ("error", [])
    if res[0] == "error":
        code = {"MX": 15, "A": 1, "TXT": 16, "AAAA": 28}[rtype]
        for base in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
            st, _, txt = http_get(f"{base}?name={urllib.parse.quote(name)}&type={rtype}", accept="application/dns-json", timeout=10)
            if st == 200 and txt:
                try:
                    data = json.loads(txt)
                except ValueError:
                    continue
                if data.get("Status") == 3:
                    res = ("nxdomain", [])
                else:
                    res = ("ok", [a["data"] for a in data.get("Answer", []) if a.get("type") == code])
                break
    _DNS_CACHE[key] = res
    return res


def icp_region(icp):
    return ((icp or {}).get("geography", {}) or {}).get("country_code") or "US"


def find_icp(path=None):
    """Locate the user's icp.json: explicit path, ./icp.json in the workspace, else None."""
    for p in [path, os.path.join(os.getcwd(), "icp.json")]:
        if p and os.path.exists(p):
            return os.path.abspath(p)
    return None
