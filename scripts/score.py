#!/usr/bin/env python3
"""STEP 5: Score, dedupe and rank leads against YOUR ideal client (icp.json).

  python3 score.py --in verified.csv --icp ../templates/icp.json --out leads.csv

Adds: lead_score (0-100), tier (A/B/C), why (the reasons, so your first line writes itself).
Drops: duplicates (same domain/email/phone), invalid emails with no phone, bad keywords.
"""
import argparse, re
from common import read_csv, write_csv, load_json, domain_of, is_role



def score(r, icp):
    p, why, s = icp["points"], [], 0
    text = " ".join(str(r.get(k, "")) for k in ("company", "site_title", "category")).lower()
    if any(k in text for k in icp.get("bad_keywords", [])):
        return -1, "bad keyword"
    try:
        site = int(float(r.get("site_score") or 0))
    except ValueError:
        site = 0
    if r.get("site_status") == "ok" and site < icp.get("weak_website_below", 70):
        s += p["weak_website"]; why.append(f"weak website ({site}/100)")
    if r.get("email"):
        s += p["has_email"]
        if r.get("email_status") in ("valid", "deliverable", "catch_all"):
            s += p["email_valid_or_deliverable"]
        if not is_role(r["email"]):
            s += p["personal_email_not_role"]; why.append("personal email")
    if r.get("meta_pixel") == "yes" or r.get("google_ads") == "yes":
        s += p["runs_ads"]; why.append("already pays for ads")
    if r.get("site_status") == "ok" and r.get("booking_widget") == "no" and r.get("has_form") == "no":
        s += p["no_booking_or_form"]; why.append("no way to capture leads on site")
    if r.get("mobile_ready") == "no":
        why.append("not mobile friendly")
    if r.get("copyright_year") and str(r["copyright_year"]).isdigit() and int(r["copyright_year"]) < 2024:
        why.append(f"site last updated {r['copyright_year']}")
    if any(k in text for k in icp.get("good_keywords", [])):
        s += p["keyword_match"]; why.append("matches your niche keywords")
    return min(s, 100), "; ".join(why)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--icp", default="../templates/icp.json")
    ap.add_argument("--out", default="leads.csv")
    a = ap.parse_args()
    icp = load_json(a.icp)
    rows, seen, kept = read_csv(a.inp), set(), []
    for r in rows:
        keys = {k for k in (domain_of(r.get("website")), (r.get("email") or "").lower(), re.sub(r"\D", "", r.get("phone") or "")) if k}
        if keys & seen:
            continue
        seen |= keys
        must = icp.get("must_have", {})
        if must.get("website") and not r.get("website"):
            continue
        if must.get("email_or_phone") and not (r.get("phone") or (r.get("email") and r.get("email_status") != "invalid")):
            continue
        if r.get("email_status") == "invalid":
            r["email"] = ""
        sc, why = score(r, icp)
        if sc < 0:
            continue
        r["lead_score"], r["why"] = sc, why
        r["tier"] = "A" if sc >= 60 else "B" if sc >= 35 else "C"
        kept.append(r)
    kept.sort(key=lambda r: -r["lead_score"])
    write_csv(a.out, kept, ["tier", "lead_score", "company", "email", "email_status", "phone", "website", "why"])
    t = {x: sum(1 for r in kept if r["tier"] == x) for x in "ABC"}
    print(f"Saved {a.out}: {len(kept)} leads (A {t['A']}, B {t['B']}, C {t['C']}) from {len(rows)} rows")


if __name__ == "__main__":
    main()
