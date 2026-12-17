#!/usr/bin/env python3
"""SCORE every lead against YOUR ICP, check the data is trustworthy, rank A/B/C, write the first line.

  python3 score.py --in verified.csv --icp icp.json --out leads.csv --report report.md

Two separate numbers per lead (like Apollo/Clay, but explained):
  fit_score   0-100  how well they match your ICP (niche, geography, size, tech + buying signals, decision maker)
  confidence  0-100  how much you can trust the contact data (email checks, phone valid, site alive,
                     domain matches the company, found in 2+ sources, named decision maker)

  tier A  fit >= 65 and confidence >= 60   -> message today
  tier B  fit >= 40 and confidence >= 40   -> this week
  tier C  everything else that isn't disqualified

Also adds: verification_status (verified / likely / needs_review), why_flagged (every warning in plain words),
why_message_them (a ready first line). Disqualified leads go to rejected.csv with the reason.
"""
import argparse, json, os, re, sys, time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_csv, write_csv, load_json, domain_of, is_role  # noqa: E402

THIS_YEAR = time.gmtime().tm_year


def num(v, default=None):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return default


def detect(r, icp):
    """Which ICP vocabulary signals are TRUE for this lead."""
    site_ok = r.get("site_status") == "ok"
    sc = num(r.get("site_score"), 0)
    cy = num(r.get("copyright_year"))
    socials = sum(1 for k in ("instagram", "facebook", "linkedin", "tiktok", "youtube", "x_twitter") if r.get(k))
    rating, reviews = num(r.get("google_rating")), num(r.get("google_reviews"))
    s = {
        "weak_website": site_ok and sc < icp.get("weak_website_below", 70),
        "not_mobile_ready": site_ok and r.get("mobile_ready") == "no",
        "slow_site": site_ok and num(r.get("load_seconds"), 0) > 4,
        "no_ssl": site_ok and r.get("https") == "no",
        "old_copyright": site_ok and cy is not None and cy < THIS_YEAR - 2,
        "no_booking_or_form": site_ok and r.get("booking_widget") == "no" and r.get("has_form") == "no",
        "no_chat_widget": site_ok and r.get("chat_widget") == "no",
        "no_analytics": site_ok and r.get("analytics") == "no",
        "diy_builder": r.get("site_builder") in ("wix", "godaddy", "squarespace", "weebly", "jimdo", "duda"),
        "wordpress": r.get("site_builder") == "wordpress",
        "has_meta_pixel": r.get("meta_pixel") == "yes",
        "has_google_ads": r.get("google_ads") == "yes",
        "has_gtm": r.get("gtm") == "yes",
        "has_booking_widget": r.get("booking_widget") == "yes",
        "has_crm": r.get("crm") == "yes",
        "has_idx": r.get("idx") == "yes",
        "runs_ads": r.get("runs_ads") == "yes",
        "hiring": r.get("hiring") == "yes",
        "new_listings": r.get("new_listings") == "yes",
        "new_location": r.get("new_location") == "yes",
        "funding": r.get("funding") == "yes",
        "many_reviews": reviews is not None and reviews >= 50,
        "few_reviews": reviews is not None and reviews < 20,
        "low_rating": rating is not None and rating < 4.2,
        "active_social": socials >= 2,
        "no_social": site_ok and socials == 0,
        "recently_updated_site": (cy is not None and cy >= THIS_YEAR - 1) or (num(r.get("last_modified_year"), 0) >= THIS_YEAR - 1),
    }
    return {k for k, v in s.items() if v}


def text_of(r):
    return " ".join(str(r.get(k, "")) for k in ("company", "site_title", "category", "site_description", "domain")).lower()


def geo_match(r, icp):
    geo = icp.get("geography", {})
    blob = " ".join(str(r.get(k, "")) for k in ("address", "city", "search_query")).lower()
    names = [c.split(",")[0].strip().lower() for c in geo.get("cities", [])] + [c.lower() for c in geo.get("countries", [])]
    if any(n and n in blob for n in names):
        return "yes"
    cc = {"US": "+1", "CA": "+1", "AE": "+971", "GB": "+44", "AU": "+61", "SA": "+966", "QA": "+974", "DE": "+49", "FR": "+33",
          "ES": "+34", "IT": "+39", "NL": "+31", "IN": "+91", "ZA": "+27", "NZ": "+64", "IE": "+353", "SG": "+65"}.get(geo.get("country_code", "").upper())
    ph = r.get("phone_e164") or ""
    if cc and ph.startswith("+"):
        return "yes" if ph.startswith(cc) else "no"
    return "unknown" if not blob.strip() else "no"


def disqualify(r, icp, sig, geo):
    dq = icp.get("disqualifiers", {})
    rules = set(dq.get("rules", []))
    t = text_of(r)
    for k in dq.get("keywords", []):
        if k and re.search(r"\b" + re.escape(k.lower()) + r"\b", t):
            return f'matches disqualifier keyword "{k}"'
    size = icp.get("company_size", {})
    team = num(r.get("team_size_hint"))
    checks = [
        ("no_website", not r.get("website"), "no website"),
        ("site_down", r.get("website") and str(r.get("site_status", "ok")).startswith(("down", "parked")), f"website {r.get('site_status')}"),
        ("outside_geography", geo == "no", "outside your target geography"),
        ("over_employee_max", team is not None and size.get("employees_max") and team > size["employees_max"] * 1.5,
         f"team looks too big ({int(team or 0)} people" + (f', site says "{r["team_size_evidence"]}"' if r.get("team_size_evidence") else "") + ")"),
        ("under_employee_min", team is not None and size.get("employees_min") and team < size["employees_min"],
         f"team looks too small ({int(team or 0)} people)"),
        ("rating_below_min", num(r.get("google_rating")) is not None and num(r.get("google_rating")) < (icp.get("geography", {}).get("min_rating") or 0),
         f"Google rating {r.get('google_rating')} below your minimum"),
        ("no_contact_channel", r.get("email_status") in ("invalid", "no_email", None, "") and r.get("phone_valid") != "yes"
         and r.get("dm_email_status") not in ("valid", "deliverable", "catch_all"), "no usable email and no valid phone"),
        ("chain_or_franchise", re.search(r"\bfranchis|\bnationwide\b|\blocations nationwide|\b\d{2,}\+? locations", t)
         or num(r.get("locations"), 1) >= 3 or r.get("franchise_hint") == "yes",
         "looks like a chain / franchise" + (f' (site says: "{r["franchise_evidence"][:90]}")' if r.get("franchise_evidence") else "")),
        ("has_chat_widget", r.get("chat_widget") == "yes", "already has a chat widget"),
        ("already_runs_ads", "runs_ads" in sig, "already runs ads"),
    ]
    for rule, hit, why in checks:
        if rule in rules and hit:
            return why
    return ""


def fit(r, icp, sig, geo):
    p = icp.get("points", {})
    s, parts = 0.0, []
    kws = [k.lower() for k in icp.get("niche_keywords", []) if k]
    t = text_of(r)
    hits = [k for k in kws if k in t]
    if hits:
        s += p.get("niche_match", 20); parts.append("niche: " + ", ".join(hits[:3]))
    if geo == "yes":
        s += p.get("geography_match", 10)
    size, team = icp.get("company_size", {}), num(r.get("team_size_hint"))
    if team is not None and size.get("employees_min") is not None and size["employees_min"] <= team <= (size.get("employees_max") or 10 ** 6):
        s += p.get("size_match", 10); parts.append(f"size fits ({int(team)})")
    want_t = icp.get("tech_signals", [])
    got_t = [x for x in want_t if x in sig]
    if want_t:
        s += p.get("tech_signals", 30) * len(got_t) / len(want_t)
    want_b = icp.get("buying_signals", [])
    got_b = [x for x in want_b if x in sig]
    if want_b:
        s += p.get("buying_signals", 25) * min(1.0, len(got_b) / max(1, min(2, len(want_b))))  # 2 buying signals = full marks
    if r.get("dm_name"):
        s += p.get("decision_maker_found", 5)
    return min(100, round(s)), got_t, got_b, parts


def confidence(r):
    c, flags = 0, []
    st = r.get("email_status", "")
    email = r.get("email", "")
    dm_st = r.get("dm_email_status", "")
    if r.get("site_status") == "ok":
        c += 15
    dmatch = r.get("domain_match", "")
    c += {"yes": 10, "partial": 5}.get(dmatch, 0)
    if str(r.get("site_status", "")).startswith("unreachable"):
        flags.append("website wouldn't load from your network (may block bots): open it in a browser before messaging")
    if dmatch == "no":
        flags.append("website name doesn't match the company name (check it's the right business)")
    pts = {"valid": 30, "deliverable": 22, "catch_all": 12, "risky": 12}.get(st, 0)
    if st == "deliverable" and email and is_role(email):
        pts = 15
    if dm_st in ("valid", "deliverable", "catch_all") and "guessed" not in r.get("dm_email_source", ""):
        pts = max(pts, {"valid": 30, "deliverable": 22, "catch_all": 12}[dm_st])
    elif dm_st in ("valid",):
        pts = max(pts, 25)
    c += pts
    if st == "catch_all":
        flags.append("catch-all mail server: mailbox can't be confirmed, send in small batches")
    elif st == "deliverable":
        flags.append("mailbox not pinged (port 25 closed): domain checks passed")
    elif st == "risky":
        flags.append(r.get("email_reason", "risky email").split("; ", 1)[-1])
    elif st == "invalid":
        flags.append(f"email removed: {r.get('email_reason')}")
    elif st == "no_email":
        flags.append("no email on the website")
    if r.get("dm_email") and "guessed" in r.get("dm_email_source", ""):
        c += 6 if dm_st in ("deliverable", "catch_all", "risky") else 0
        flags.append(f"owner email {r['dm_email']} is a pattern guess: verify before a big send")
    if r.get("phone_valid") == "yes":
        c += 15
    elif r.get("phone"):
        flags.append("phone number looks invalid")
    else:
        flags.append("no phone")
    if num(r.get("source_count"), 1) >= 2:
        c += 10
    if r.get("dm_name"):
        c += 10
    else:
        flags.append("no decision maker named yet (run the LinkedIn step)")
    if r.get("spf") == "yes" or r.get("dmarc") == "yes":
        c += 5
    if r.get("google_rating"):
        c += 5
    if num(r.get("rows_merged"), 1) > 1:
        flags.append(f"merged {r.get('rows_merged')} duplicate rows ({r.get('sources')})")
    return min(100, c), flags


def first_line(r, got_t, got_b):
    d = r.get("domain") or domain_of(r.get("website")) or "your site"
    first = (r.get("dm_name") or "").split()[0] if r.get("dm_name") else ""
    hi = f"Hi {first}, " if first else ""
    rev, rat = r.get("google_reviews"), r.get("google_rating")
    opts = []
    if "runs_ads" in got_b and ("weak_website" in got_t or "no_booking_or_form" in got_t):
        opts.append(f"saw you're running ads, but {d} has no quick way to book or enquire, so some of that spend leaks. Easy fix.")
    if "many_reviews" in got_b and rev:
        opts.append(f"{rev} Google reviews at {rat} stars is serious proof. Your website should be selling that as hard as Google does.")
    if "hiring" in got_b:
        opts.append("saw you're hiring, congrats on the growth! More team usually means you need more leads coming in.")
    if "new_location" in got_b:
        opts.append("congrats on the new location! Perfect moment to make sure the website books people in for it.")
    if "new_listings" in got_b:
        opts.append(f"loved the new listings on {d}. Quick idea to get more buyers enquiring on them.")
    if "runs_ads" in got_b and "no_chat_widget" in got_t:
        opts.append(f"saw you're running ads. Anyone who lands on {d} at night can't get an answer until morning, "
                    "and that lead usually calls the next company. Quick idea to fix that.")
    if "no_booking_or_form" in got_t:
        opts.append(f"noticed there's no way to book or enquire on {d}, visitors have to call. That's an easy win.")
    if "old_copyright" in got_t and r.get("copyright_year"):
        opts.append(f"your site footer still says {r['copyright_year']}. I had a quick idea to freshen it up and capture more leads.")
    if "not_mobile_ready" in got_t:
        opts.append(f"{d} doesn't resize on phones, and most of your visitors are on mobile. Quick fix with a big upside.")
    if "weak_website" in got_t:
        opts.append(f"ran a quick check on {d}: it scores {r.get('site_score')}/100 for speed, mobile and lead capture. A few easy fixes there.")
    if "no_chat_widget" in got_t:
        opts.append(f"noticed visitors on {d} can't get a quick answer after hours (no chat). That's usually the easiest extra-leads win.")
    if "runs_ads" in got_b:
        opts.append("saw you're investing in ads. Quick idea to turn more of those clicks into booked calls.")
    if "few_reviews" in got_b:
        opts.append("you've got happy clients but only a handful of Google reviews. I can help turn that around fast.")
    if not opts:
        opts.append(f"came across {r.get('company') or d} and had a quick idea for you.")
    line = opts[0]
    return hi + (line[0].upper() + line[1:] if not hi else line)


def report(path, kept, rejected, icp, source_counts):
    n = len(kept)
    tiers = Counter(r["tier"] for r in kept)
    st = Counter(r.get("email_status") for r in kept)
    vs = Counter(r["verification_status"] for r in kept)
    rej = Counter(r["rejected_reason"].split(" (")[0] for r in rejected)
    srcs = Counter()
    for r in kept + rejected:
        for s in (r.get("sources") or r.get("source") or "unknown").split("; "):
            srcs[s] += 1
    deliverable = st.get("valid", 0) + st.get("deliverable", 0)
    pct = lambda a, b: f"{(100 * a / b):.0f}%" if b else "0%"
    need = icp.get("min_lead_count") or 0
    qualified = tiers.get("A", 0) + tiers.get("B", 0)
    L = [f"# Lead Machine report: {icp.get('sub_niche', '')}",
         f"*{time.strftime('%Y-%m-%d %H:%M')} | {', '.join(icp.get('geography', {}).get('cities', []))}*", "",
         "## Sources"]
    if source_counts:
        L += [f"- {k}: {v} rows found" for k, v in source_counts.items()]
    L += [f"- unique businesses after merge + dedupe: {n + len(rejected)}",
          "- in final list, by source: " + ", ".join(f"{k} {v}" for k, v in srcs.most_common()), "",
          "## Contact data",
          f"- with an email: {sum(1 for r in kept if r.get('email'))}/{n} ({pct(sum(1 for r in kept if r.get('email')), n)})",
          f"- deliverable (valid + deliverable): {deliverable}/{n} ({pct(deliverable, n)})",
          f"- sendable incl. role/free addresses (valid + deliverable + catch_all + risky): "
          f"{deliverable + st.get('catch_all', 0) + st.get('risky', 0)}/{n}",
          "- email status: " + ", ".join(f"{k} {v}" for k, v in st.most_common()),
          f"- valid phone: {sum(1 for r in kept if r.get('phone_valid') == 'yes')}/{n}",
          f"- decision maker named: {sum(1 for r in kept if r.get('dm_name'))}/{n}",
          f"- owner email (found or guessed): {sum(1 for r in kept if r.get('dm_email'))}/{n}", "",
          "## Quality",
          f"- Tier A {tiers.get('A', 0)} | Tier B {tiers.get('B', 0)} | Tier C {tiers.get('C', 0)}",
          "- verification: " + ", ".join(f"{k} {v}" for k, v in vs.most_common()),
          f"- disqualified: {len(rejected)}" + (" (" + "; ".join(f"{k}: {v}" for k, v in rej.most_common(6)) + ")" if rej else ""),
          f"- target: {need} qualified (A+B) leads -> got {qualified}. " +
          ("TARGET MET." if qualified >= need else f"Short by {need - qualified}: add a city, a search term or another source and run again."),
          "", "## Tier A (message today)", "", "| company | contact | email | status | why message them |", "|---|---|---|---|---|"]
    for r in [r for r in kept if r["tier"] == "A"][:25]:
        L.append(f"| {r.get('company','')} | {r.get('dm_name','') or '-'} | {(r.get('dm_email') + (' (guessed)' if 'guessed' in r.get('dm_email_source', '') else '')) if r.get('dm_email') else (r.get('email') or '-')} | "
                 f"{r.get('verification_status')} | {r.get('why_message_them','').replace('|', '/')} |")
    L += ["", "Every warning per lead is in the `why_flagged` column. Disqualified rows are in rejected.csv."]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--icp", required=True)
    ap.add_argument("--out", default="leads.csv")
    ap.add_argument("--report", default="")
    a = ap.parse_args()
    icp = load_json(a.icp)
    dream = {domain_of(d.get("website")) for d in icp.get("dream_clients", [])}
    rows, kept, rejected = read_csv(a.inp), [], []
    for r in rows:
        sig = detect(r, icp)
        geo = geo_match(r, icp)
        r["geo_match"] = geo
        why_out = disqualify(r, icp, sig, geo)
        if why_out:
            r["rejected_reason"] = why_out
            rejected.append(r)
            continue
        if r.get("email_status") == "invalid":
            r["email_removed"], r["email"] = r.get("email", ""), ""
        f, got_t, got_b, parts = fit(r, icp, sig, geo)
        c, flags = confidence(r)
        if geo == "unknown":
            flags.append("location not confirmed")
        if domain_of(r.get("website")) in dream:
            flags.append("this is one of your dream clients")
        r["fit_score"], r["confidence"] = f, c
        r["signals"] = "; ".join(got_t + got_b)
        r["tier"] = "A" if f >= 65 and c >= 60 else "B" if f >= 40 and c >= 40 else "C"
        good_email = r.get("email_status") in ("valid", "deliverable") or (
            r.get("dm_email_status") in ("valid", "deliverable") and "guessed" not in r.get("dm_email_source", ""))
        r["verification_status"] = ("verified" if c >= 75 and good_email and r.get("site_status") == "ok"
                                    else "likely" if c >= 50 else "needs_review")
        r["why_flagged"] = "; ".join(flags)
        r["why_fit"] = "; ".join(parts + [s.replace("_", " ") for s in got_t + got_b])
        r["why_message_them"] = first_line(r, got_t, got_b)
        kept.append(r)
    kept.sort(key=lambda r: ({"A": 0, "B": 1, "C": 2}[r["tier"]], -(r["fit_score"] + r["confidence"])))
    cols = ["tier", "fit_score", "confidence", "verification_status", "company", "dm_name", "dm_title", "dm_email",
            "dm_email_status", "email", "email_status", "phone_e164", "phone_valid", "website", "why_message_them",
            "why_fit", "why_flagged", "signals", "google_rating", "google_reviews", "instagram", "facebook", "linkedin",
            "dm_linkedin", "address", "city", "sources"]
    write_csv(a.out, kept, cols)
    rej_path = os.path.join(os.path.dirname(os.path.abspath(a.out)), "rejected.csv")
    write_csv(rej_path, rejected, ["rejected_reason", "company", "website"])
    t = Counter(r["tier"] for r in kept)
    print(f"Saved {a.out}: {len(kept)} leads (A {t.get('A', 0)}, B {t.get('B', 0)}, C {t.get('C', 0)}), "
          f"{len(rejected)} disqualified -> {rej_path}")
    if a.report:
        sc_path = os.path.join(os.path.dirname(os.path.abspath(a.out)), "source_counts.json")
        sc = json.load(open(sc_path)) if os.path.exists(sc_path) else {}
        report(a.report, kept, rejected, icp, sc)
        print(f"Report: {a.report}")


if __name__ == "__main__":
    main()
