#!/usr/bin/env python3
"""MERGE + DEDUPE every source into one clean list.

  python3 merge.py --in osm.csv gmaps.csv my_list.csv --out merged.csv --region US

Accepts any CSV: it understands common column names (name/company/business name/title, url/website/domain,
phone/telephone, rating/review_rating, reviews/review_count, ...), including Google Maps scraper exports.

Two rows are the SAME business when any of these match:
  * same website domain          (acme.com == www.acme.com/contact)
  * same phone number            (normalized, so (512) 555-0101 == +1 512-555-0101)
  * near-identical name          (fuzzy match >= 0.90, e.g. "Acme Realty LLC" vs "ACME Realty") in the same city
Merged rows keep the best value of every field, list every source, and count how many locations share a website
(3+ locations = probably a chain/franchise).
"""
import argparse, os, re, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_csv, write_csv, domain_of, norm_url, phone_key, similar, name_key  # noqa: E402

ALIASES = {
    "company": ["company", "name", "business name", "business_name", "company name", "company_name", "organization", "title"],
    "website": ["website", "url", "site", "domain", "web", "website_url", "homepage"],
    "phone": ["phone", "phone_number", "telephone", "tel", "phone number", "mobile", "contact:phone"],
    "email": ["email", "emails", "e-mail", "email address", "email_address"],
    "address": ["address", "full_address", "street", "street_address"],
    "city": ["city", "town", "locality"],
    "category": ["category", "categories", "type", "industry", "main_category"],
    "google_rating": ["google_rating", "rating", "review_rating", "stars", "totalscore"],
    "google_reviews": ["google_reviews", "reviews", "review_count", "reviews_count", "reviewscount"],
    "linkedin": ["linkedin", "linkedin_url", "company_linkedin"],
    "instagram": ["instagram"], "facebook": ["facebook"],
    "dm_name": ["dm_name", "contact name", "contact_name", "full_name", "owner_name"],
    "dm_title": ["dm_title", "job_title", "position", "job title"],
    "maps_url": ["maps_url", "link", "google_maps_url", "place_url"],
    "source": ["source"],
}
SKIP_DOMAINS = ("facebook.com", "instagram.com", "linkedin.com", "google.com", "goo.gl", "linktr.ee", "yelp.com",
                "business.site", "maps.app.goo.gl", "wa.me", "booksy.com", "vagaro.com", "x.com", "twitter.com", "tiktok.com")
SOURCE_PRIORITY = {"csv": 0, "google_maps": 1, "osm": 2, "OpenStreetMap": 2, "linkedin_search": 3, "web_research": 1}


def normalize_row(r, default_source):
    low = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
    out = {}
    for field, names in ALIASES.items():
        for n in names:
            if low.get(n):
                if field == "company" and n == "title" and (low.get("name") or low.get("company")):
                    continue
                out[field] = low[n]
                break
    if not out.get("dm_name") and low.get("first_name"):
        out["dm_name"] = f"{low['first_name']} {low.get('last_name', '')}".strip()
    for k, v in low.items():  # keep any extra columns the user had
        if k not in out and v and k not in sum(ALIASES.values(), []):
            out[k] = v
    if out.get("email") and ";" in out["email"]:
        out["email"] = out["email"].split(";")[0].strip()
    if out.get("email", "").startswith("["):  # gosom exports a JSON list
        m = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", out["email"])
        out["email"] = m.group(0) if m else ""
    if out.get("website"):
        out["website"] = norm_url(out["website"])
    out["source"] = out.get("source") or default_source
    return out


def site_key(row):
    d = domain_of(row.get("website"))
    return "" if (not d or any(d == s or d.endswith("." + s) for s in SKIP_DOMAINS)) else d


class DSU:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def merge(rows, region="US"):
    n = len(rows)
    dsu = DSU(n)
    idx = defaultdict(list)
    for i, r in enumerate(rows):
        d = site_key(r)
        if d:
            idx["d:" + d].append(i)
        pk = phone_key(r.get("phone"), region)
        if pk and len(pk) >= 7:
            idx["p:" + pk].append(i)
    for ids in idx.values():
        for j in ids[1:]:
            dsu.union(ids[0], j)
    # fuzzy names, bucketed by first 3 letters to stay fast
    buckets = defaultdict(list)
    for i, r in enumerate(rows):
        k = name_key(r.get("company"))
        if k:
            buckets[k[:3]].append(i)
    for ids in buckets.values():
        for a_i in range(len(ids)):
            for b_i in range(a_i + 1, len(ids)):
                a, b = rows[ids[a_i]], rows[ids[b_i]]
                ca, cb = (a.get("city") or "").split(",")[0].lower(), (b.get("city") or "").split(",")[0].lower()
                if similar(a.get("company"), b.get("company")) >= 0.9 and (not ca or not cb or ca == cb):
                    da, db = site_key(a), site_key(b)
                    if not (da and db and da != db):  # two different real websites = two businesses
                        dsu.union(ids[a_i], ids[b_i])
    groups = defaultdict(list)
    for i in range(n):
        groups[dsu.find(i)].append(rows[i])
    merged = []
    for g in groups.values():
        g.sort(key=lambda r: SOURCE_PRIORITY.get(r.get("source"), 5))
        m = {}
        for r in g:
            for k, v in r.items():
                if v and not m.get(k):
                    m[k] = v
        m["sources"] = "; ".join(sorted(set(r.get("source", "") for r in g if r.get("source"))))
        m["source_count"] = len(set(r.get("source") for r in g))
        m["rows_merged"] = len(g)
        m["locations"] = len(set((r.get("address") or "").lower()[:25] for r in g if r.get("address"))) or 1
        emails = sorted(set(r.get("email", "").lower() for r in g if r.get("email")))
        if emails:
            m["emails_listed"] = "; ".join(emails)
        merged.append(m)
    return merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", nargs="+", required=True)
    ap.add_argument("--out", default="merged.csv")
    ap.add_argument("--region", default="US", help="2-letter country code for phone matching")
    a = ap.parse_args()
    rows, per_source = [], defaultdict(int)
    for path in a.inp:
        if not os.path.exists(path):
            continue
        base = os.path.basename(path).lower()
        default = "google_maps" if "gmaps" in base or "maps" in base else "osm" if "osm" in base else \
            "linkedin_search" if "linkedin" in base else "web_research" if "research" in base else "csv"
        for r in read_csv(path):
            nr = normalize_row(r, default)
            if nr.get("company") or nr.get("website"):
                rows.append(nr)
                per_source[nr["source"]] += 1
    merged = merge(rows, a.region)
    write_csv(a.out, merged, ["company", "website", "phone", "email", "address", "city", "category", "sources"])
    print(f"Merged {len(rows)} rows from {', '.join(f'{k} {v}' for k, v in per_source.items())} "
          f"-> {len(merged)} unique businesses ({len(rows) - len(merged)} duplicates merged). Saved {a.out}")


if __name__ == "__main__":
    main()
