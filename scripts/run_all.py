#!/usr/bin/env python3
"""One command, whole pipeline: find -> enrich -> verify -> score.

  python3 run_all.py --city "Austin, Texas" --type real_estate --limit 100
  python3 run_all.py --in my_list.csv          # start from your own list (needs a website column)

Results land in ./output/<date>-<type>-<city>/ : raw.csv, enriched.csv, verified.csv, leads.csv
"""
import argparse, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))


def step(*args):
    print("\n$ " + " ".join(args), flush=True)
    r = subprocess.run([sys.executable, "-u", *args], cwd=HERE)
    if r.returncode:
        sys.exit(r.returncode)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city"); ap.add_argument("--type"); ap.add_argument("--in", dest="inp")
    ap.add_argument("--limit", default="150"); ap.add_argument("--smtp", action="store_true")
    ap.add_argument("--icp", default=os.path.join(HERE, "..", "templates", "icp.json"))
    a = ap.parse_args()
    slug = re.sub(r"[^a-z0-9]+", "-", f"{a.type or 'list'}-{a.city or os.path.basename(a.inp or '')}".lower()).strip("-")
    out = os.path.abspath(os.path.join(os.getcwd(), "output", time.strftime("%Y-%m-%d-") + slug))
    os.makedirs(out, exist_ok=True)
    raw = os.path.join(out, "raw.csv")
    if a.inp:
        import shutil; shutil.copy(a.inp, raw)
    else:
        step("find_businesses.py", "--city", a.city, "--type", a.type, "--limit", a.limit, "--out", raw)
    step("enrich.py", "--in", raw, "--out", os.path.join(out, "enriched.csv"))
    v = ["verify.py", "--in", os.path.join(out, "enriched.csv"), "--out", os.path.join(out, "verified.csv")]
    step(*(v + (["--smtp"] if a.smtp else [])))
    step("score.py", "--in", os.path.join(out, "verified.csv"), "--icp", a.icp, "--out", os.path.join(out, "leads.csv"))
    print(f"\nDone. Open {os.path.join(out, 'leads.csv')}  (Tier A first)")


if __name__ == "__main__":
    main()
