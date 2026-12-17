#!/usr/bin/env python3
"""ENRICH every company from its own website (free, no keys).

  python3 enrich.py --in merged.csv --out enriched.csv --icp icp.json

Reads the home page + up to 6 inner pages (contact, about, team, careers, listings) and adds:
  * contacts      : every email on the site (personal first), phones in E.164 format, socials
  * decision maker: name + title from team/about pages and schema.org data, ranked by YOUR target titles,
                    plus their likely email (copied from the company's real pattern when one is visible)
  * tech signals  : Meta pixel, Google Ads, Tag Manager, TikTok/LinkedIn pixels, booking + chat widgets,
                    CRM (HubSpot, GoHighLevel, Mailchimp...), real estate IDX, CMS / site builder
  * buying signals: hiring, listings, new location, funding words
  * site quality  : SSL, mobile, load time, page weight, last-updated year, parked/for-sale detection,
                    0-100 site_score (low = weak website = reason to reach out)
  * size hints    : people on the team page, "team of 25", schema.org numberOfEmployees, locations
"""
import argparse, html, json, os, re, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (http_get, last_headers, read_csv, write_csv, domain_of, norm_url, is_role, html_to_lines, normalize_phone,  # noqa: E402
                    domain_matches_company, load_json, icp_region, ascii_fold, dns_query)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}")
OBF_RE = re.compile(r"([A-Za-z0-9._%+-]+)\s*(?:\[at\]|\(at\)|\sat\s)\s*([A-Za-z0-9-]+)\s*(?:\[dot\]|\(dot\)|\sdot\s)\s*([A-Za-z]{2,24})", re.I)
PHONE_RE = re.compile(r"(?:tel:\s*\+?[\d][\d\s().-]{6,18}\d)|(?:\+\d[\d\s().-]{7,18}\d)|(?:\(\d{3}\)\s?\d{3}[-.\s]\d{4})|(?:\b\d{3}[-.]\d{3}[-.]\d{4}\b)")
PLATFORM_DOMAINS = ("godaddy.com", "wix.com", "wixpress.com", "squarespace.com", "wordpress.com", "wpengine.com", "shopify.com",
                    "sentry.io", "leadrouter.com", "example.com", "domain.com", "email.com", "yourdomain.com", "yoursite.com",
                    "company.com", "mysite.com", "sentry-next.wixpress.com", "website.com", "test.com", "address.com", "mail.com")
BAD_EMAIL_END = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js", ".wixpress.com", "sentry.io")
SOCIAL = {
    "instagram": r"instagram\.com/(?!p/|reel/|explore/|accounts/|sharer)([A-Za-z0-9_.]{2,30})",
    "facebook": r"facebook\.com/(?!sharer|tr\?|tr/|plugins|dialog|share)([A-Za-z0-9_.\-]{2,60})",
    "linkedin": r"linkedin\.com/(?:company|in)/([A-Za-z0-9_\-%]{2,80})",
    "tiktok": r"tiktok\.com/@([A-Za-z0-9_.]{2,30})",
    "youtube": r"youtube\.com/(?:@[A-Za-z0-9_.\-]{2,40}|channel/[A-Za-z0-9_\-]{10,40}|c/[A-Za-z0-9_\-]{2,40}|user/[A-Za-z0-9_\-]{2,40})",
    "x_twitter": r"(?:twitter|x)\.com/(?!share|intent|home|search)([A-Za-z0-9_]{2,15})(?=[\"'/?])",
}
TECH = {
    "meta_pixel": r"connect\.facebook\.net/[^\"']*fbevents|fbq\(['\"]init",
    "google_ads": r"googleadservices\.com|AW-\d{6,}|googleads\.g\.doubleclick",
    "gtm": r"googletagmanager\.com/gtm\.js|GTM-[A-Z0-9]{4,}",
    "analytics": r"googletagmanager\.com|google-analytics\.com|gtag\(|plausible\.io|matomo",
    "tiktok_pixel": r"analytics\.tiktok\.com",
    "linkedin_insight": r"snap\.licdn\.com|_linkedin_partner_id",
    "booking_widget": r"calendly\.com|acuityscheduling|cal\.com/|youcanbook|squareup\.com/appointments|booksy|vagaro|leadconnectorhq|"
                      r"msgsndr|zocdoc|nexhealth|localmed|opencare|janeapp|mindbodyonline|joinblvd|glossgenius|setmore|simplybook|"
                      r"schedulicity|housecallpro|servicetitan|getjobber|book now|book online|book an appointment|schedule online",
    "chat_widget": r"intercom|drift\.com|tawk\.to|crisp\.chat|livechatinc|tidio|hs-scripts.*conversations|zendesk|podium|birdeye|"
                   r"olark|smartsupp|freshchat|manychat|chatbot|webchat",
    "crm": r"js\.hs-scripts|hs-analytics|hsforms|leadconnectorhq|msgsndr|chimpstatic|list-manage\.com|klaviyo|activecampaign|"
           r"pardot|zoho\.com/crm|infusionsoft|keap|followupboss|kvcore|lofty|boomtown",
    "idx": r"idx|ihomefinder|showcaseidx|buyingbuddy|realtyna|kvcore|boomtown|sierrainteractive|placester|realgeeks|dakno|"
           r"agentfire|propertyfinder|bayut",
    "has_form": r"<form",
}
BUILDERS = {"wix": r"wix\.com|wixstatic|_wixCssImports", "squarespace": r"squarespace", "godaddy": r"godaddy|secureserver\.net|img1\.wsimg",
            "weebly": r"weebly", "jimdo": r"jimdo", "webflow": r"webflow", "shopify": r"cdn\.shopify|myshopify",
            "gohighlevel": r"leadconnectorhq|msgsndr", "framer": r"framerusercontent", "wordpress": r"wp-content|wp-includes",
            "duda": r"dudamobile|multiscreensite", "hubspot_cms": r"hs-sites|hubspotusercontent"}
DIY = ("wix", "godaddy", "squarespace", "weebly", "jimdo", "duda")
BUY = {
    "hiring": r"we'?re hiring|we are hiring|now hiring|join our team|career opportunities|open positions|href=[\"'][^\"']*(?:careers|/jobs|join-our-team|employment)",
    "new_listings": r"just listed|new listings?|new arrivals|featured (?:listings|properties)|href=[\"'][^\"']*(?:/listings|/properties|property-search|homes-for-sale|/inventory)",
    "new_location": r"new location|now open|grand opening|second location|newest location|opening soon|now serving",
    "funding": r"raised \$|seed round|series [abc]\b|backed by|venture[- ]backed",
}
PARKED = r"domain (?:is|may be) for sale|buy this domain|parked free|this domain is parked|sedoparking|hugedomains|dan\.com|afternic"
SUBPAGE_RE = re.compile(r'href=["\']([^"\'#]*(?:contact|about|team|our-team|staff|people|leadership|agents|meet|who-we-are|'
                        r'careers|jobs|join|listings|properties|doctors|providers|our-story)[^"\'#]*)["\']', re.I)
SUB_PRIORITY = ["team", "staff", "people", "leadership", "agents", "meet", "doctors", "providers", "about", "who-we-are",
                "our-story", "contact", "careers", "jobs", "join", "listings", "properties"]
TITLE_WORDS = re.compile(r"\b(owner|co-?owner|founder|co-?founder|ceo|chief|president|managing director|director|principal|partner|"
                         r"broker|realtor|manager|dds|dmd|md|np|pa-c|rn|vp|vice president|head of|lead|coo|cfo|cmo|"
                         r"proprietor|medical director|practice manager|office manager|injector|associate|agent)\b", re.I)
NAME_STOP = set("""about contact our team meet the home services service read more learn call today book now privacy policy terms real estate
group dental care family welcome client clients testimonials reviews blog news get started free schedule appointment request
location locations hours office map directions view all properties listings search sell buy rent new patients patient insurance
financing gallery faq copyright rights reserved powered by web design street avenue suite road drive boulevard monday tuesday
wednesday thursday friday saturday sunday january february march april may june july august september october november
december menu close open sign log in out my account cart shop us we you your why how what who where when best top award
winning leading luxury homes realty properties management company llc inc director manager owner founder agent broker
associates partners spa med clinic center centre studio salon medical aesthetics skin health wellness and of for with
communities neighborhoods featured sold active pending listing market report buyers sellers resources mortgage calculator
english espanol español drone inspection inspections roof roofing repair repairs free estimate estimates storm damage hail
gutters gutter siding windows exteriors solar residential commercial project projects gallery financing warranty""".split())


def clean_emails(text, dom):
    text = urllib.parse.unquote(text)
    found = set(m.lower().strip(".") for m in EMAIL_RE.findall(text))
    for a, b, c in OBF_RE.findall(text):
        found.add(f"{a}@{b}.{c}".lower())
    out = []
    for e in found:
        local, edom = e.split("@", 1)
        if e.endswith(BAD_EMAIL_END) or len(e) > 80 or local.startswith(("u00", "x22")):
            continue
        if any(edom == p or edom.endswith("." + p) for p in PLATFORM_DOMAINS):
            continue
        if sum(ch.isdigit() for ch in local) > 5 or re.match(r"^[0-9a-f]{16,}$", local):
            continue
        out.append(e)
    own = [e for e in out if dom and (e.endswith("@" + dom) or e.split("@")[1].endswith("." + dom))]
    if own:
        out = own
    return sorted(out, key=lambda e: (is_role(e), len(e), e))


def is_name(s):
    s = re.sub(r"^(dr\.?|mr\.?|mrs\.?|ms\.?)\s+", "", s.strip(), flags=re.I)
    s = re.sub(r",?\s+(dds|dmd|md|np|rn|pa-c|phd|mba|cpa|esq|jr\.?|sr\.?|ii|iii)\.?$", "", s, flags=re.I).strip()
    toks = s.split()
    if not (2 <= len(toks) <= 4) or len(s) > 40:
        return ""
    for t in toks:
        if not re.fullmatch(r"[A-Z][a-zA-Z'’\-]{1,20}|[A-Z]\.", t):
            return ""
        if t.lower().strip(".") in NAME_STOP:
            return ""
    return s


def find_people(lines, jsonld):
    people = []
    for obj in jsonld:
        if obj.get("@type") == "Person" and obj.get("name"):
            people.append((str(obj["name"]).strip(), str(obj.get("jobTitle") or "").strip()))
    for i, line in enumerate(lines):
        if len(line) > 80:
            continue
        # "Jane Smith, Owner" / "Jane Smith - Founder & CEO" / "Dr. Jane Smith, DDS"
        m = re.match(r"^(.{4,40}?)\s*[,|–—-]\s*(.{2,60})$", line)
        if m and TITLE_WORDS.search(m.group(2)):
            n = is_name(m.group(1))
            if n:
                people.append((n, m.group(2).strip()))
                continue
        n = is_name(line)
        if n and i + 1 < len(lines) and len(lines[i + 1]) <= 60 and TITLE_WORDS.search(lines[i + 1]):
            people.append((n, lines[i + 1].strip()))
        elif n and re.match(r"(?i)^dr\.?\s", line):
            people.append((n, "Doctor"))
    seen, out = set(), []
    for n, t in people:
        if n.lower() not in seen:
            seen.add(n.lower())
            out.append((n, t))
    return out


def rank_title(title, wanted):
    t = (title or "").lower()
    for i, w in enumerate(wanted):
        if w.lower() in t:
            return i
    if re.search(r"owner|founder|ceo|president|principal|proprietor", t):
        return len(wanted)
    return 99 if t else 100


def parse_jsonld(blob):
    out = []
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', blob, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            o = stack.pop()
            if isinstance(o, dict):
                if isinstance(o.get("@type"), list):
                    o["@type"] = o["@type"][0] if o["@type"] else ""
                out.append(o)
                for k in ("@graph", "employee", "founder", "member", "author"):
                    v = o.get(k)
                    if isinstance(v, list):
                        stack.extend(v)
                    elif isinstance(v, dict):
                        stack.append(v)
            elif isinstance(o, list):
                stack.extend(o)
    return out


def guess_pattern_email(name, domain, known_emails):
    """Copy the company's real pattern (from a personal email on the site) or fall back to first@ / first.last@."""
    toks = [re.sub(r"[^a-z]", "", ascii_fold(t).lower()) for t in name.split()]
    toks = [t for t in toks if t]
    if len(toks) < 2 or not domain:
        return "", ""
    f, l = toks[0], toks[-1]
    for e in known_emails:
        if not e.endswith("@" + domain) or is_role(e):
            continue
        loc = e.split("@")[0]
        if f in loc:  # the person's own address is on the site
            return e, "found on website"
        for pat, fn in (("first.last", lambda: f"{f}.{l}"), ("firstlast", lambda: f"{f}{l}"), ("flast", lambda: f"{f[0]}{l}"),
                        ("first_last", lambda: f"{f}_{l}"), ("f.last", lambda: f"{f[0]}.{l}"), ("first", lambda: f)):
            if re.fullmatch({"first.last": r"[a-z]{2,}\.[a-z]{2,}", "firstlast": r"[a-z]{6,}", "flast": r"[a-z][a-z]{3,}",
                             "first_last": r"[a-z]+_[a-z]+", "f.last": r"[a-z]\.[a-z]+", "first": r"[a-z]{2,}"}[pat], loc):
                if pat in ("firstlast", "flast", "first"):
                    continue  # too ambiguous to copy from one example
                return f"{fn()}@{domain}", f"guessed (copied company pattern from {e})"
    return f"{f}@{domain}", "guessed (first@ is most common at small companies)"


def crawl(row, icp, region):
    url = norm_url(row.get("website"))
    out = {}
    if not url:
        return {**row, "site_status": "no website", "site_score": 0}
    t0 = time.time()
    st, final, page = http_get(url)
    ssl_state = "ok"
    if st in (0, -1) and url.startswith("https://"):
        ssl_state = "invalid certificate" if st == -1 else "no https"
        st, final, page = http_get("http://" + url[8:])
    load = round(time.time() - t0, 1)
    headers = dict(last_headers())
    if st != 200 or not page:
        d0 = domain_of(url)
        if st in (0, -1):
            alive = dns_query(d0, "A")[1]
            status = "unreachable (blocked or down)" if alive else "down (domain has no server)"
        elif st in (401, 403, 429, 503):
            status = f"unreachable (blocked bots, HTTP {st})"
        else:
            status = f"down (HTTP {st})"
        return {**row, "site_status": status, "site_score": 0, "domain": d0}
    dom = domain_of(final)
    if re.search(PARKED, page[:20000], re.I) and len(page) < 60000:
        return {**row, "site_status": "parked / for sale", "site_score": 0, "domain": dom}
    pages, links = [page], []
    for m in SUBPAGE_RE.findall(page):
        full = urllib.parse.urljoin(final, html.unescape(m))
        if domain_of(full) == dom and full.rstrip("/") != final.rstrip("/") and full not in links and not full.endswith((".pdf", ".jpg", ".png")):
            links.append(full)
    links.sort(key=lambda l: next((i for i, k in enumerate(SUB_PRIORITY) if k in l.lower()), 99))
    for link in links[:6]:
        s2, _, p2 = http_get(link, timeout=10)
        if s2 == 200 and p2:
            pages.append(p2)
    blob = "\n".join(pages)
    text = html.unescape(blob)
    jsonld = parse_jsonld(blob)
    lines = []
    for p in pages[1:] + pages[:1]:
        lines.extend(html_to_lines(p))

    # contacts
    emails = clean_emails(text, dom)
    if row.get("email"):
        emails = clean_emails(row["email"] + " " + " ".join(emails), dom) or emails
    raw_phones = [p for p in PHONE_RE.findall(text)]
    for o in jsonld:
        if o.get("telephone"):
            raw_phones.insert(0, str(o["telephone"]))
    phones = []
    for p in ([row.get("phone")] if row.get("phone") else []) + raw_phones:
        e164, ok = normalize_phone(p, region)
        if ok == "yes" and e164 not in phones:
            phones.append(e164)
    out.update({"domain": dom, "site_status": "ok", "emails_found": "; ".join(emails[:8]),
                "email": emails[0] if emails else "", "phones_found": "; ".join(phones[:4]),
                "pages_read": len(pages), "load_seconds": load, "page_kb": round(len(page) / 1024)})
    if not row.get("phone") and phones:
        out["phone"] = phones[0]
    for k, pat in SOCIAL.items():
        if row.get(k):
            continue
        m = re.search(pat, blob, re.I)
        if m:
            out[k] = "https://" + m.group(0)
    for o in jsonld:
        for s in (o.get("sameAs") or []) if isinstance(o.get("sameAs"), list) else []:
            for k in ("instagram", "facebook", "linkedin", "tiktok", "youtube"):
                if k in str(s) and not (row.get(k) or out.get(k)):
                    out[k] = s

    # tech
    for k, pat in TECH.items():
        out[k] = "yes" if re.search(pat, blob, re.I) else "no"
    out["site_builder"] = next((b for b, pat in BUILDERS.items() if re.search(pat, blob, re.I)), "custom/unknown")
    fm = None
    for cand in re.finditer(r"independently owned and operated|franchis\w*|locations nationwide|find a location near|"
                            r"find your local|\b\d{2,}\+? locations", text, re.I):
        if not re.search(r"\b(not|never|no|isn't|aren't)\b[\w\s-]{0,20}$", text[max(0, cand.start() - 30):cand.start()], re.I):
            fm = cand  # "Not a national franchise" is the opposite of a franchise
            break
    out["franchise_hint"] = "yes" if fm else "no"
    out["franchise_evidence"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text[max(0, fm.start() - 60):fm.end() + 40])).strip() if fm else ""
    out["runs_ads"] = "yes" if "yes" in (out["meta_pixel"], out["google_ads"], out["tiktok_pixel"]) else "no"
    for k, pat in BUY.items():
        out[k] = "yes" if re.search(pat, blob, re.I) else "no"

    # site quality
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d\d)", blob, re.I)]
    out["copyright_year"] = max(years) if years else ""
    lm = headers.get("Last-Modified") or headers.get("last-modified") or ""
    m = re.search(r"(20\d\d)", lm)
    out["last_modified_year"] = m.group(1) if m else ""
    out["https"] = "yes" if final.startswith("https") else "no"
    out["ssl"] = ssl_state if out["https"] == "no" else "ok"
    out["mobile_ready"] = "yes" if re.search(r'name=["\']viewport', page, re.I) else "no"
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    out["site_title"] = re.sub(r"\s+", " ", html.unescape(title.group(1))).strip()[:120] if title else ""
    desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']{10,300})', page, re.I)
    out["site_description"] = html.unescape(desc.group(1)).strip() if desc else ""
    this_year = time.gmtime().tm_year
    score = 100
    score -= 25 if out["mobile_ready"] == "no" else 0
    score -= 15 if out["https"] == "no" else 0
    score -= 15 if out["has_form"] == "no" and out["booking_widget"] == "no" else 0
    score -= 10 if out["analytics"] == "no" else 0
    score -= 10 if load > 4 else 0
    score -= 5 if out["page_kb"] > 1500 else 0
    cy = out["copyright_year"]
    score -= 15 if cy and cy < this_year - 2 else 0
    score -= 10 if out["site_builder"] in DIY else 0
    out["site_score"] = max(score, 0)

    # people + decision maker
    wanted = (icp or {}).get("decision_maker_titles") or []
    people = find_people(lines, jsonld)
    people.sort(key=lambda p: rank_title(p[1], wanted))
    out["people_found"] = "; ".join(f"{n} ({t})" for n, t in people[:8])
    if people and not row.get("dm_name") and rank_title(people[0][1], wanted) < 100:
        out["dm_name"], out["dm_title"], out["dm_source"] = people[0][0], people[0][1], "website team/about page"
    dm = row.get("dm_name") or out.get("dm_name")
    if dm and not row.get("dm_email"):
        out["dm_email"], out["dm_email_source"] = guess_pattern_email(dm, dom, emails)
        if out["dm_email_source"] == "found on website":
            out["email"] = out["dm_email"]

    # size hints
    size = ""
    for o in jsonld:
        ne = o.get("numberOfEmployees")
        if isinstance(ne, dict):
            ne = ne.get("value") or ne.get("maxValue")
        if ne and str(ne).isdigit():
            size = str(ne)
    if not size:
        m = re.search(r"team of (\d{1,4})|(\d{1,4})\+?\s+(?:agents|employees|staff members|team members|professionals|associates|doctors|providers)\b", text, re.I)
        if m:
            size = m.group(1) or m.group(2)
            out["team_size_evidence"] = re.sub(r"\s+", " ", m.group(0))
    if not size and len(people) >= 3:
        size = str(len(people))
    out["team_size_hint"] = row.get("team_size_hint") or size
    # where they are (for the geography check)
    for o in jsonld:
        a = o.get("address")
        if isinstance(a, dict) and not row.get("address"):
            out["address"] = ", ".join(str(a.get(k)) for k in ("streetAddress", "addressLocality", "addressRegion", "addressCountry")
                                       if a.get(k) and isinstance(a.get(k), (str, int)))
            break
    out["domain_match"] = domain_matches_company(dom, row.get("company") or out.get("site_title", ""), out.get("site_title", ""))
    if not row.get("company") and out.get("site_title"):
        out["company"] = re.split(r"\s[|–-]\s", out["site_title"])[0][:80]
    return {**row, **out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", default="enriched.csv")
    ap.add_argument("--icp", help="icp.json (for decision-maker titles + phone country)")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    icp = load_json(a.icp) if a.icp else {}
    region = icp_region(icp)
    rows = read_csv(a.inp)
    print(f"Enriching {len(rows)} companies from their websites (home + up to 6 inner pages each) ...")
    done = []
    with ThreadPoolExecutor(a.workers) as ex:
        for i, r in enumerate(ex.map(lambda r: crawl(r, icp, region), rows), 1):
            done.append(r)
            if i % 10 == 0 or i == len(rows):
                print(f"  {i}/{len(rows)}", flush=True)
    write_csv(a.out, done, ["company", "website", "email", "phone", "dm_name", "dm_title", "dm_email", "site_score"])
    n = len(done) or 1
    print(f"Saved {a.out}: email {sum(1 for r in done if r.get('email'))}/{len(done)}, "
          f"decision maker {sum(1 for r in done if r.get('dm_name'))}/{len(done)}, "
          f"site up {sum(1 for r in done if r.get('site_status') == 'ok')}/{len(done)}")


if __name__ == "__main__":
    main()
