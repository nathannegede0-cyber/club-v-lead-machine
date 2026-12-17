#!/usr/bin/env python3
"""One command, whole pipeline:  ICP GATE -> find -> merge/dedupe -> enrich -> validate -> score -> report.

Run it from your lead workspace (the folder with your icp.json + ICP.md):

  python3 run_all.py                                   # Google Maps + OpenStreetMap for every city in icp.json
  python3 run_all.py --sources gmaps --limit 40        # only Google Maps, 40 businesses
  python3 run_all.py --sources osm --in my_list.csv    # OSM + your own CSV (any columns, needs name or website)
  python3 run_all.py --sources none --in research.csv  # only a list Claude researched for you
  python3 run_all.py --smtp                            # + mailbox checks (needs port 25, see SKILL.md)
  python3 run_all.py --linkedin                        # + try free automatic LinkedIn search for owners
  python3 run_all.py --resume output/2026-12-16-... --linkedin-results linkedin_results.jsonl
                                                       # add owners Claude found via web search, re-validate, re-score

Results: ./output/<date>-<niche>/  leads.csv (A first), report.md, rejected.csv, linkedin_queries.csv,
plus every step's file (osm.csv, gmaps.csv, merged.csv, enriched.csv, verified.csv).
"""
import argparse, json, os, re, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import read_csv, find_icp  # noqa: E402


def step(*args, allow_fail=False):
    print("\n$ " + " ".join(os.path.basename(a) if a.endswith(".py") else a for a in args), flush=True)
    r = subprocess.run([sys.executable, "-u", os.path.join(HERE, args[0]), *args[1:]])
    if r.returncode and not allow_fail:
        sys.exit(r.returncode)
    return r.returncode


def count(path):
    try:
        return len(read_csv(path))
    except Exception:
        return 0


def finish(out, icp_path, smtp):
    v = ["verify.py", "--in", os.path.join(out, "enriched.csv"), "--out", os.path.join(out, "verified.csv"), "--icp", icp_path]
    step(*(v + (["--smtp"] if smtp else [])))
    step("score.py", "--in", os.path.join(out, "verified.csv"), "--icp", icp_path, "--out", os.path.join(out, "leads.csv"),
         "--report", os.path.join(out, "report.md"))
    step("linkedin_search.py", "plan", "--in", os.path.join(out, "leads.csv"), "--icp", icp_path,
         "--out", os.path.join(out, "linkedin_queries.csv"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--icp", help="path to icp.json (default ./icp.json)")
    ap.add_argument("--sources", default="gmaps,osm", help="comma list: gmaps, osm, none")
    ap.add_argument("--in", dest="inp", nargs="*", default=[], help="extra CSV(s): your list, Claude research, gosom export")
    ap.add_argument("--limit", type=int, default=60, help="max businesses per source")
    ap.add_argument("--smtp", action="store_true")
    ap.add_argument("--linkedin", action="store_true", help="try free automatic public LinkedIn search for owners")
    ap.add_argument("--resume", help="an existing output folder (with --linkedin-results)")
    ap.add_argument("--linkedin-results", help="JSONL of public LinkedIn search results to add")
    a = ap.parse_args()

    # 1. THE GATE. No ICP, no scraping.
    icp_path = find_icp(a.icp)
    if step("check_icp.py", "--icp", icp_path or os.path.join(os.getcwd(), "icp.json"), allow_fail=True) != 0:
        print("\nPipeline stopped at the ICP gate. Nothing was scraped. Fix the items above and run again.")
        sys.exit(1)
    icp = json.load(open(icp_path, encoding="utf-8"))

    if a.resume:
        out = os.path.abspath(a.resume)
        if a.linkedin_results:
            step("linkedin_search.py", "ingest", "--results", a.linkedin_results, "--in", os.path.join(out, "enriched.csv"),
                 "--icp", icp_path, "--out", os.path.join(out, "enriched.csv"))
        finish(out, icp_path, a.smtp)
        print(f"\nDone. Open {os.path.join(out, 'leads.csv')} and {os.path.join(out, 'report.md')}")
        return

    slug = re.sub(r"[^a-z0-9]+", "-", f"{icp.get('sub_niche', 'leads')[:40]}-{icp['geography']['cities'][0]}".lower()).strip("-")
    out = os.path.abspath(os.path.join(os.getcwd(), "output", time.strftime("%Y-%m-%d-") + slug))
    os.makedirs(out, exist_ok=True)
    shutil.copy(icp_path, os.path.join(out, "icp_used.json"))
    sources = [s.strip() for s in a.sources.split(",") if s.strip() and s.strip() != "none"]
    inputs, counts = [], {}

    # 2. FIND
    if "gmaps" in sources:
        g = os.path.join(out, "gmaps.csv")
        rc = step("gmaps_search.py", "--icp", icp_path, "--limit", str(a.limit), "--out", g, allow_fail=True)
        if rc == 0:
            inputs.append(g); counts["google_maps"] = count(g)
        else:
            print("  (Google Maps skipped, see message above)")
    if "osm" in sources:
        osm_type = icp.get("osm_type")
        if not osm_type:
            print("\n  (OpenStreetMap skipped: set osm_type in icp.json, see find_businesses.py --list-types)")
        else:
            per_city = max(10, a.limit // max(1, len(icp["geography"]["cities"])))
            for i, city in enumerate(icp["geography"]["cities"]):
                o = os.path.join(out, f"osm_{i}.csv")
                if step("find_businesses.py", "--city", city, "--type", osm_type, "--limit", str(per_city), "--out", o,
                        allow_fail=True) == 0:
                    inputs.append(o); counts["osm"] = counts.get("osm", 0) + count(o)
    for p in a.inp:
        dst = os.path.join(out, "csv_" + os.path.basename(p))
        shutil.copy(p, dst)
        inputs.append(dst); counts["csv: " + os.path.basename(p)] = count(dst)
    json.dump(counts, open(os.path.join(out, "source_counts.json"), "w"), indent=1)
    if not inputs or not sum(counts.values()):
        sys.exit("\nNo businesses found from any source. Try another city / search term, or give a CSV with --in.")

    # 3. MERGE + DEDUPE -> 4. ENRICH -> 5. VALIDATE -> 6. SCORE + REPORT
    merged = os.path.join(out, "merged.csv")
    step("merge.py", "--in", *inputs, "--out", merged, "--region", icp["geography"].get("country_code", "US"))
    step("enrich.py", "--in", merged, "--out", os.path.join(out, "enriched.csv"), "--icp", icp_path)
    if a.linkedin:
        q = os.path.join(out, "linkedin_queries_all.csv")
        step("linkedin_search.py", "plan", "--in", os.path.join(out, "enriched.csv"), "--icp", icp_path, "--out", q, "--tiers", "")
        res = os.path.join(out, "linkedin_results.jsonl")
        step("linkedin_search.py", "auto", "--queries", q, "--out", res, allow_fail=True)
        if os.path.exists(res) and os.path.getsize(res):
            step("linkedin_search.py", "ingest", "--results", res, "--in", os.path.join(out, "enriched.csv"),
                 "--icp", icp_path, "--out", os.path.join(out, "enriched.csv"))
    finish(out, icp_path, a.smtp)
    print(f"\nDone. Open {os.path.join(out, 'leads.csv')} (Tier A first) and {os.path.join(out, 'report.md')}.\n"
          f"Next: find owners for Tier A/B with the queries in {os.path.join(out, 'linkedin_queries.csv')} (SKILL.md step 4).")


if __name__ == "__main__":
    main()
