#!/usr/bin/env python3
"""STEP 1: Find businesses for free from OpenStreetMap (no key, no account).

Examples:
  python3 find_businesses.py --city "Austin, Texas" --type real_estate --out raw.csv
  python3 find_businesses.py --city "Dubai" --type marketing_agency --limit 300 --out raw.csv
  python3 find_businesses.py --list-types

OSM is free and legal to use (ODbL licence: credit "© OpenStreetMap contributors").
Coverage is best for physical businesses (contractors, clinics, real estate, restaurants, gyms).
For anything OSM misses, use Google Maps (gmaps_search.py) or Claude web research (see SKILL.md).
"""
import argparse, json, sys, time, urllib.parse
from common import http_get, write_csv

OSM_UA = {"User-Agent": "club-v-lead-machine/1.0 (free lead finder; respects OSM usage policy)"}

TYPES = {
    "real_estate": ['["office"="estate_agent"]', '["shop"="estate_agent"]'],
    "marketing_agency": ['["office"="advertising_agency"]', '["office"="marketing"]'],
    "it_agency": ['["office"="it"]', '["office"="company"]["company"~"software|web|it",i]'],
    "dentist": ['["amenity"="dentist"]', '["healthcare"="dentist"]'],
    "clinic": ['["amenity"="clinic"]', '["healthcare"="clinic"]'],
    "med_spa": ['["shop"="beauty"]["beauty"~"spa|aesthetic|medical",i]', '["leisure"="spa"]'],
    "gym": ['["leisure"="fitness_centre"]', '["sport"="fitness"]'],
    "restaurant": ['["amenity"="restaurant"]'],
    "cafe": ['["amenity"="cafe"]'],
    "lawyer": ['["office"="lawyer"]'],
    "accountant": ['["office"="accountant"]', '["office"="tax_advisor"]'],
    "insurance": ['["office"="insurance"]'],
    "financial_advisor": ['["office"="financial_advisor"]', '["office"="financial"]'],
    "roofer": ['["craft"="roofer"]'],
    "plumber": ['["craft"="plumber"]'],
    "electrician": ['["craft"="electrician"]'],
    "hvac": ['["craft"="hvac"]', '["craft"="heating_engineer"]'],
    "contractor": ['["craft"~"builder|carpenter|roofer|plumber|electrician|hvac|painter|tiler"]', '["office"="construction_company"]'],
    "landscaper": ['["craft"="gardener"]', '["landscape"="yes"]'],
    "car_dealer": ['["shop"="car"]'],
    "auto_repair": ['["shop"="car_repair"]'],
    "hotel": ['["tourism"="hotel"]'],
    "salon": ['["shop"="hairdresser"]', '["shop"="beauty"]'],
    "interior_design": ['["shop"="interior_decoration"]', '["office"="interior_design"]', '["craft"="interior_designer"]'],
    "architect": ['["office"="architect"]'],
    "yacht": ['["shop"="boat"]', '["office"="yacht_charter"]', '["leisure"="marina"]'],
    "coworking": ['["amenity"="coworking_space"]', '["office"="coworking"]'],
    "school": ['["amenity"="language_school"]', '["amenity"="driving_school"]', '["amenity"="music_school"]'],
}

OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]


def geocode(city):
    q = urllib.parse.urlencode({"q": city, "format": "json", "limit": 1})
    st, _, txt = http_get("https://nominatim.openstreetmap.org/search?" + q, accept="application/json", headers=OSM_UA)
    data = json.loads(txt or "[]") if st == 200 else []
    if not data:
        sys.exit(f"Could not find '{city}'. Try 'City, Country'.")
    s, n, w, e = map(float, data[0]["boundingbox"])
    return s, w, n, e, data[0]["display_name"]


def build_query(bbox, filters, require_website):
    s, w, n, e = bbox
    parts = []
    for f in filters:
        web = '["website"]' if require_website else ""
        for kind in ("node", "way"):
            parts.append(f'{kind}{f}["name"]{web}({s},{w},{n},{e});')
    return "[out:json][timeout:90];(" + "".join(parts) + ");out center tags;"


def run(query):
    for attempt in range(2):
        for url in OVERPASS:
            st, _, txt = http_get(url, timeout=120, accept="application/json",
                                  data=urllib.parse.urlencode({"data": query}).encode(), headers=OSM_UA)
            if st == 200 and txt.strip().startswith("{"):
                return json.loads(txt).get("elements", [])
        if attempt == 0:
            print("  OpenStreetMap servers busy, waiting 30 s and trying once more (polite retry) ...", flush=True)
            time.sleep(30)
    sys.exit("OpenStreetMap servers are busy. Wait a minute and run again (or use a smaller city).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city")
    ap.add_argument("--type", help="see --list-types, or a raw tag like office=estate_agent")
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--any", action="store_true", help="include businesses with no website")
    ap.add_argument("--out", default="raw.csv")
    ap.add_argument("--list-types", action="store_true")
    a = ap.parse_args()
    if a.list_types:
        print("\n".join(sorted(TYPES)))
        return
    if not (a.city and a.type):
        ap.error("--city and --type are required")
    filters = TYPES.get(a.type) or ['["%s"="%s"]' % tuple(a.type.split("=", 1))]
    s, w, n, e, name = geocode(a.city)
    print(f"Searching {a.type} in {name} ...")
    els = run(build_query((s, w, n, e), filters, not a.any))
    rows, seen = [], set()
    for el in els:
        t = el.get("tags", {})
        key = (t.get("name", "").lower(), t.get("website", t.get("contact:website", "")).lower())
        if key in seen:
            continue
        seen.add(key)
        addr = " ".join(x for x in [t.get("addr:housenumber"), t.get("addr:street"), t.get("addr:city"), t.get("addr:postcode")] if x)
        rows.append({
            "company": t.get("name", ""),
            "website": t.get("website") or t.get("contact:website", ""),
            "phone": t.get("phone") or t.get("contact:phone", ""),
            "email": t.get("email") or t.get("contact:email", ""),
            "address": addr,
            "city": t.get("addr:city", a.city),
            "category": a.type,
            "instagram": t.get("contact:instagram", ""),
            "facebook": t.get("contact:facebook", ""),
            "source": "osm",
        })
        if len(rows) >= a.limit:
            break
    write_csv(a.out, rows)
    print(f"Saved {len(rows)} businesses to {a.out}  (data © OpenStreetMap contributors)")


if __name__ == "__main__":
    main()
