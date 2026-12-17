#!/usr/bin/env python3
"""SOURCE: LinkedIn, the SAFE way: through PUBLIC search engines only.

  ##############################################################################
  #  NEVER log in to LinkedIn with a bot. NEVER automate your LinkedIn account. #
  #  NEVER use cookies, session tokens or "LinkedIn scraper" extensions.        #
  #  LinkedIn bans accounts for it (often permanently). This script never       #
  #  touches linkedin.com at all: it only reads public search-engine results    #
  #  for site:linkedin.com/in and site:linkedin.com/company queries.            #
  ##############################################################################

Three steps:
  1) plan    -> write the search queries for your leads (decision makers + company pages)
     python3 linkedin_search.py plan --in leads.csv --icp icp.json --out linkedin_queries.csv [--tiers A,B]

  2) search  -> run them. BEST: let Claude Code run them with its own web search tool and save the results
                as JSON lines (see SKILL.md, "LinkedIn"). Or try the free automatic mode:
     python3 linkedin_search.py auto --queries linkedin_queries.csv --out linkedin_results.jsonl
                (DuckDuckGo HTML, 1 query every 6-10 s. Free engines often block bots; if so it stops
                 politely and tells you to use Claude's web search instead. It never solves CAPTCHAs.)

  3) ingest  -> turn results into names + titles on your leads
     python3 linkedin_search.py ingest --results linkedin_results.jsonl --in leads.csv --icp icp.json --out leads.csv

Results JSONL format (one per line). Either the raw search result:
  {"company": "Acme Realty", "url": "https://www.linkedin.com/in/jane-smith-123", "title": "Jane Smith - Owner - Acme Realty | LinkedIn", "snippet": "..."}
or a person Claude already read off ANY public page (chamber, BBB, Houzz, press, company site):
  {"company": "Acme Realty", "url": "https://source-page", "dm_name": "Jane Smith", "dm_title": "Owner"}
Tip: search engines often ignore site: and return unrelated profiles. ingest only accepts a LinkedIn
profile whose title/snippet mentions the company, so random people are dropped.
"""
import argparse, html, json, os, random, re, sys, time, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import http_get, read_csv, write_csv, load_json, similar, name_key  # noqa: E402

LI_IN = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9_\-%]+", re.I)
LI_CO = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/company/[A-Za-z0-9_\-%]+", re.I)
DEFAULT_TITLES = ["Owner", "Founder", "CEO", "President", "Managing Director", "Principal", "Partner"]


def title_rank(title, wanted):
    t = (title or "").lower()
    for i, w in enumerate(wanted):
        if w.lower() in t:
            return i
    return 99


def plan(rows, icp, tiers):
    titles = icp.get("decision_maker_titles") or DEFAULT_TITLES
    tq = " OR ".join(f'"{t}"' for t in titles[:5])
    out = []
    for r in rows:
        if tiers and r.get("tier") and r["tier"] not in tiers:
            continue
        co = (r.get("company") or "").strip()
        if not co:
            continue
        city = (r.get("city") or "").split(",")[0].strip()
        out.append({"company": co, "kind": "person", "query": f'site:linkedin.com/in "{co}" ({tq})'})
        if not r.get("linkedin"):
            out.append({"company": co, "kind": "company", "query": f'site:linkedin.com/company "{co}" {city}'.strip()})
    # discovery queries: find NEW companies like your ICP (feed the hits back in as a CSV source)
    for c in icp.get("geography", {}).get("cities", [])[:3]:
        cname = c.split(",")[0]
        for kw in (icp.get("search_terms") or [])[:2]:
            out.append({"company": "", "kind": "discover", "query": f'site:linkedin.com/company "{kw}" "{cname}"'})
    return out


def ddg(query):
    """One DuckDuckGo HTML query. Returns list of {url,title,snippet} or None if blocked."""
    st, _, page = http_get("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query}), timeout=20)
    low = page.lower()
    if st != 200 or "anomaly" in low or "captcha" in low or "challenge" in low or "bots use duckduckgo" in low:
        return None
    res = []
    for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', page, re.S):
        href = html.unescape(m.group(1))
        if "uddg=" in href:
            href = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [href])[0])
        res.append({"url": href, "title": re.sub(r"<[^>]+>", "", html.unescape(m.group(2))),
                    "snippet": re.sub(r"<[^>]+>", "", html.unescape(m.group(3)))})
    return res


def auto(queries, out_path, max_q=40):
    n_ok = 0
    with open(out_path, "a", encoding="utf-8") as f:
        for i, q in enumerate(queries[:max_q], 1):
            res = ddg(q["query"])
            if res is None:
                print(f"  Free search engine blocked automated queries after {n_ok} searches (normal, they protect "
                      "against bots).\n  Stopping politely. Next: ask Claude Code to run the remaining queries with its "
                      f"own web search and append results to {out_path} (see SKILL.md -> LinkedIn).")
                return n_ok
            for r in res:
                if "linkedin.com/" in r["url"]:
                    f.write(json.dumps({"company": q["company"], "kind": q["kind"], **r}) + "\n")
            n_ok += 1
            print(f"  {i}/{min(len(queries), max_q)} {q['query'][:70]} -> {sum('linkedin.com/' in r['url'] for r in res)} hits")
            time.sleep(random.uniform(6, 10))
    return n_ok


def parse_person(title, snippet=""):
    """'Jane Smith - Owner - Acme Realty | LinkedIn' -> (name, job title, company)."""
    t = re.sub(r"\s*[|·]\s*LinkedIn.*$", "", title or "", flags=re.I).strip()
    parts = [p.strip() for p in re.split(r"\s+[-–—]\s+", t) if p.strip()]
    name = parts[0] if parts else ""
    job = parts[1] if len(parts) > 1 else ""
    comp = parts[2] if len(parts) > 2 else ""
    if not job and snippet:
        m = re.search(r"(Owner|Founder|Co-Founder|CEO|President|Managing Director|Broker|Principal|Partner|Director)[^.·|]{0,60}", snippet, re.I)
        job = m.group(0).strip() if m else ""
    name = re.sub(r"\(.*?\)|,.*$", "", name).strip()
    if not re.fullmatch(r"[A-Za-zÀ-ÿ'.\- ]{3,60}", name) or len(name.split()) < 2:
        name = ""
    return name, job, comp


def ingest(results, rows, icp):
    wanted = icp.get("decision_maker_titles") or DEFAULT_TITLES
    by_co = {}
    for r in results:
        by_co.setdefault(name_key(r.get("company", "")), []).append(r)
    found = 0
    discovered = []
    for row in rows:
        hits = by_co.get(name_key(row.get("company", "")), [])
        best = None
        for h in hits:
            url = h.get("url", "")
            if h.get("dm_name"):  # Claude already read the result and extracted the person (any public page)
                rank = title_rank(h.get("dm_title", ""), wanted)
                if best is None or rank < best[0]:
                    best = (rank, h["dm_name"].strip(), h.get("dm_title", "").strip(), url)
                continue
            if LI_CO.match(url) and not row.get("linkedin"):
                row["linkedin"] = LI_CO.match(url).group(0)
                m = re.search(r"([\d,]+(?:-[\d,]+)?\+?)\s+employees", h.get("snippet", ""), re.I)
                if m and not row.get("team_size_hint"):
                    row["team_size_hint"] = m.group(1).split("-")[-1].replace(",", "").rstrip("+")
            if LI_IN.match(url):
                name, job, comp = parse_person(h.get("title"), h.get("snippet"))
                if not name:
                    continue
                # the profile must mention this company (title or snippet) or it's a different person
                blob = f"{comp} {h.get('title','')} {h.get('snippet','')}"
                if similar(comp, row.get("company", "")) < 0.6 and name_key(row.get("company", "")) not in name_key(blob):
                    continue
                rank = title_rank(job, wanted)
                if best is None or rank < best[0]:
                    best = (rank, name, job, LI_IN.match(url).group(0))
        if best and (not row.get("dm_name") or best[0] < title_rank(row.get("dm_title"), wanted)):
            row["dm_name"], row["dm_title"] = best[1], best[2]
            if LI_IN.match(best[3] or ""):
                row["dm_linkedin"], row["dm_source"] = best[3], "linkedin (public search)"
            else:
                row["dm_source"] = f"public web: {best[3]}"
            dom = row.get("domain") or ""
            if dom:
                from enrich import guess_pattern_email
                known = [e.strip() for e in (row.get("emails_found") or "").split(";") if e.strip()]
                row["dm_email"], row["dm_email_source"] = guess_pattern_email(best[1], dom, known)
                row.pop("dm_email_status", None)
            found += 1
    for r in results:
        if r.get("kind") == "discover" and LI_CO.match(r.get("url", "")):
            discovered.append({"company": re.sub(r"\s*[|:].*$", "", r.get("title", "")).strip(),
                               "linkedin": LI_CO.match(r["url"]).group(0), "source": "linkedin_search", "website": ""})
    return found, discovered


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("plan"); p1.add_argument("--in", dest="inp", required=True); p1.add_argument("--icp", required=True)
    p1.add_argument("--out", default="linkedin_queries.csv"); p1.add_argument("--tiers", default="A,B")
    p2 = sub.add_parser("auto"); p2.add_argument("--queries", required=True); p2.add_argument("--out", default="linkedin_results.jsonl")
    p2.add_argument("--max", type=int, default=40)
    p3 = sub.add_parser("ingest"); p3.add_argument("--results", required=True); p3.add_argument("--in", dest="inp", required=True)
    p3.add_argument("--icp", required=True); p3.add_argument("--out", required=True)
    a = ap.parse_args()
    print("LinkedIn rule: public search results only. Never log in or automate a LinkedIn account.")
    if a.cmd == "plan":
        q = plan(read_csv(a.inp), load_json(a.icp), set(t for t in a.tiers.split(",") if t))
        write_csv(a.out, q, ["kind", "company", "query"])
        print(f"Saved {len(q)} search queries to {a.out}")
    elif a.cmd == "auto":
        n = auto(read_csv(a.queries), a.out, a.max)
        print(f"Ran {n} searches. Results appended to {a.out}")
    else:
        results = [json.loads(l) for l in open(a.results, encoding="utf-8") if l.strip()]
        rows = read_csv(a.inp)
        found, disc = ingest(results, rows, load_json(a.icp))
        write_csv(a.out, rows)
        print(f"Added a decision maker to {found} leads. Saved {a.out}")
        if disc:
            dp = os.path.join(os.path.dirname(os.path.abspath(a.out)), "linkedin_discovered.csv")
            write_csv(dp, disc)
            print(f"{len(disc)} new companies found on LinkedIn -> {dp} (find their websites, then feed back with --in)")


if __name__ == "__main__":
    main()
