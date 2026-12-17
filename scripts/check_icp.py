#!/usr/bin/env python3
"""THE ICP GATE. Nothing gets scraped until your ICP passes this check.

  python3 check_icp.py --init            # copy blank ICP.md + icp.json into this folder (your lead workspace)
  python3 check_icp.py                   # check ./icp.json (+ ./ICP.md)
  python3 check_icp.py --icp path/to/icp.json

Exit code 0 = ICP is detailed enough, scraping is unlocked.
Exit code 1 = something is missing or too vague. The message says exactly what to fix.

Why so strict: a vague target ("real estate agents") gives you 500 random rows and 2 replies.
A sharp target ("independent luxury brokerages in Dubai Marina selling off-plan, 5-30 agents,
running Meta ads, weak website") gives you 60 rows you actually want to message.
"""
import argparse, json, os, re, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from icp_vocab import TECH_SIGNALS, BUYING_SIGNALS, DISQUALIFY_RULES, VAGUE, PLACEHOLDER_MARKERS, WORLDWIDE  # noqa: E402

TEMPLATES = os.path.join(HERE, "..", "templates")


def words(s):
    return re.findall(r"[A-Za-z0-9$€£%+'-]+", s or "")


def looks_placeholder(s):
    s = (s or "").strip().lower()
    return (not s) or any(m in s for m in PLACEHOLDER_MARKERS)


def is_vague(s):
    s = re.sub(r"[^a-z0-9 &-]", "", (s or "").lower()).strip()
    return s in VAGUE or len(words(s)) < 3


def check(icp, md_path=None):
    errs, warns = [], []
    add = errs.append

    if icp.get("_example"):
        add("This is the EXAMPLE ICP. Copy the blank template (check_icp.py --init) and write YOUR own target.")

    # 1. offer
    offer = icp.get("offer", "")
    if looks_placeholder(offer) or len(words(offer)) < 6:
        add('offer: say what you sell AND the result in one sentence (6+ words). '
            'e.g. "New website + booking funnel that gets med spas 20 more consults a month".')

    # 2. industry + sub-niche
    ind, sub = icp.get("industry", ""), icp.get("sub_niche", "")
    if looks_placeholder(ind):
        add('industry: fill it in (e.g. "residential real estate").')
    if looks_placeholder(sub) or is_vague(sub):
        shown = "is empty." if looks_placeholder(sub) else f'"{sub}" is too vague.'
        add(f'sub_niche {shown}: "real estate agents" alone is not an ICP. Say WHO exactly '
            '(3+ words, with a qualifier): e.g. "independent luxury brokerages selling off-plan", '
            '"cosmetic + implant dental practices (not chains)", "family-owned roofing companies doing storm restoration".')
    elif ind and set(w.lower() for w in words(sub)) <= set(w.lower() for w in words(ind)) | {"agents", "companies", "businesses"}:
        add(f'sub_niche "{sub}" just repeats the industry. Add what makes them different (price point, service, type of owner).')
    kws = [k for k in icp.get("niche_keywords", []) if k and not looks_placeholder(k)]
    if len(kws) < 3:
        add("niche_keywords: give 3+ words that appear in a perfect lead's name, website title or Google category "
            '(e.g. ["luxury", "off-plan", "brokerage", "properties"]). Used to prove fit.')
    terms = [t for t in icp.get("search_terms", []) if t and not looks_placeholder(t)]
    if not terms:
        add('search_terms: give 1-5 phrases you would type into Google Maps (e.g. ["luxury real estate agency", '
            '"off plan property broker"]). The city is added automatically.')

    # 3. geography
    geo = icp.get("geography", {}) or {}
    countries = [c for c in geo.get("countries", []) if c and not looks_placeholder(c)]
    cities = [c for c in geo.get("cities", []) if c and not looks_placeholder(c)]
    if not countries or any(c.lower() in WORLDWIDE for c in countries):
        add('geography.countries: name real countries (not "worldwide"/"global").')
    if not cities:
        add('geography.cities: name 1+ cities or regions to search (e.g. ["Dubai Marina, Dubai", "Business Bay, Dubai"]). '
            "Scrapers search city by city.")
    cc = geo.get("country_code", "")
    if not re.fullmatch(r"[A-Za-z]{2}", cc or ""):
        add('geography.country_code: 2-letter code of your main country (US, AE, GB, AU...). Used to validate phone numbers.')

    # 4. company size
    size = icp.get("company_size", {}) or {}
    emin, emax = size.get("employees_min"), size.get("employees_max")
    if not isinstance(emin, int) or not isinstance(emax, int):
        add("company_size.employees_min / employees_max: whole numbers (e.g. 2 and 30).")
    elif emin < 1 or emax < emin:
        add("company_size: employees_min must be 1+ and employees_max must be >= employees_min.")
    elif emax > 5000:
        warns.append("company_size.employees_max is over 5,000. This tool is strongest for SMBs; enterprise needs a paid database.")
    rmin, rmax, rnote = size.get("revenue_min_usd"), size.get("revenue_max_usd"), size.get("revenue_note", "")
    has_rev = isinstance(rmin, (int, float)) and isinstance(rmax, (int, float)) and rmax >= rmin > 0
    if not has_rev and (looks_placeholder(rnote) or len(words(rnote)) < 4):
        add('company_size: give revenue_min_usd + revenue_max_usd (e.g. 300000 and 5000000), or a revenue_note '
            'of 4+ words explaining it (e.g. "big enough to spend 3k a month on marketing").')

    # 5. decision makers
    titles = [t for t in icp.get("decision_maker_titles", []) if t and not looks_placeholder(t)]
    if len(titles) < 2:
        add('decision_maker_titles: 2+ job titles of the person who says YES (e.g. ["Owner", "Founder", "Managing Director", '
            '"Broker of Record"]). Used to find the right person, not info@.')

    # 6. tech + buying signals
    tech = icp.get("tech_signals", []) or []
    bad_t = [t for t in tech if t not in TECH_SIGNALS]
    if bad_t:
        add(f"tech_signals: unknown signal(s) {bad_t}. Pick from: {', '.join(TECH_SIGNALS)}.")
    if len([t for t in tech if t in TECH_SIGNALS]) < 2:
        add("tech_signals: pick 2+ website signals that make someone a better fit for YOUR offer "
            f"(choices: {', '.join(TECH_SIGNALS)}).")
    buy = icp.get("buying_signals", []) or []
    bad_b = [b for b in buy if b not in BUYING_SIGNALS]
    if bad_b:
        add(f"buying_signals: unknown signal(s) {bad_b}. Pick from: {', '.join(BUYING_SIGNALS)}.")
    if len([b for b in buy if b in BUYING_SIGNALS]) < 2:
        add("buying_signals: pick 2+ signs they'd buy NOW "
            f"(choices: {', '.join(BUYING_SIGNALS)}).")

    # 7. disqualifiers
    dq = icp.get("disqualifiers", {}) or {}
    dq_kw = [k for k in dq.get("keywords", []) if k and not looks_placeholder(k)]
    dq_rules = dq.get("rules", []) or []
    bad_r = [r for r in dq_rules if r not in DISQUALIFY_RULES]
    if bad_r:
        add(f"disqualifiers.rules: unknown rule(s) {bad_r}. Pick from: {', '.join(DISQUALIFY_RULES)}.")
    if len(dq_kw) < 3:
        add('disqualifiers.keywords: 3+ words that mean "never message" (e.g. ["franchise", "keller williams", "remax", '
            '"university", "hospital"]). Big brands you can\'t sell to go here.')
    if len([r for r in dq_rules if r in DISQUALIFY_RULES]) < 2:
        add(f"disqualifiers.rules: pick 2+ hard rules (choices: {', '.join(DISQUALIFY_RULES)}).")

    # 8. volume
    mlc = icp.get("min_lead_count")
    if not isinstance(mlc, int) or mlc < 10:
        add("min_lead_count: how many qualified leads you need from this run (whole number, 10+).")

    # 9. dream clients
    dream = [d for d in icp.get("dream_clients", []) if isinstance(d, dict)]
    good = [d for d in dream if not looks_placeholder(d.get("name")) and re.search(r"[a-z0-9-]+\.[a-z]{2,}", (d.get("website") or "").lower())
            and len(words(d.get("why", ""))) >= 3]
    if len(good) < 3:
        add("dream_clients: name 3+ REAL companies you'd love to sign, each with name, website and why "
            "(3+ words). The pipeline uses them to sanity-check fit, and Claude uses them to find look-alikes.")

    # 10. the human-readable ICP.md
    if md_path:
        if not os.path.exists(md_path):
            add(f"ICP.md not found next to icp.json ({md_path}). Run check_icp.py --init, then fill it in.")
        else:
            md = open(md_path, encoding="utf-8").read()
            left = len(re.findall(r"<fill[^>]*>", md, re.I))
            if left:
                add(f"ICP.md still has {left} <fill> blank(s). Answer every question.")
            elif len(words(md)) < 180:
                add("ICP.md is too short. Answer every question in full sentences (180+ words total).")
    return errs, warns


def init(dest):
    os.makedirs(dest, exist_ok=True)
    for name in ("ICP.md", "icp.json"):
        src, dst = os.path.join(TEMPLATES, name), os.path.join(dest, name)
        if os.path.exists(dst):
            print(f"  kept your existing {dst}")
        else:
            shutil.copy(src, dst)
            print(f"  created {dst}")
    print("Now fill both in (ask Claude: 'Interview me to fill my ICP'), then run check_icp.py.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--icp", help="path to icp.json (default ./icp.json)")
    ap.add_argument("--init", nargs="?", const=".", help="copy blank ICP templates into this folder")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.init:
        init(os.path.abspath(a.init))
        return 0
    path = a.icp or os.path.join(os.getcwd(), "icp.json")
    if not os.path.exists(path):
        print(f"ICP GATE: no icp.json found at {path}.\n"
              "Run:  python3 check_icp.py --init   (in your lead workspace), then fill ICP.md + icp.json.\n"
              "Scraping is locked until your ICP passes.")
        return 1
    try:
        icp = json.load(open(path, encoding="utf-8"))
    except ValueError as e:
        print(f"ICP GATE: icp.json is not valid JSON ({e}). Ask Claude to fix the file.")
        return 1
    md = os.path.join(os.path.dirname(os.path.abspath(path)), "ICP.md")
    errs, warns = check(icp, md)
    if errs:
        print(f"ICP GATE: LOCKED. {len(errs)} thing(s) to fix in {path}:\n")
        for i, e in enumerate(errs, 1):
            print(f"  {i}. {e}")
        print("\nFix these (or ask Claude to interview you), then run check_icp.py again.")
        return 1
    for w in warns:
        print("  note: " + w)
    if not a.quiet:
        print(f"ICP GATE: PASSED. Target: {icp['sub_niche']} in {', '.join(icp['geography']['cities'])}. "
              f"Need {icp['min_lead_count']} qualified leads.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
