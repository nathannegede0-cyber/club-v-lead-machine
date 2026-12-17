---
name: lead-machine
description: Free Apollo/Clay-style B2B lead machine for Claude Code. Locks scraping behind a detailed ICP (interview the user first), then finds businesses (Google Maps, OpenStreetMap, LinkedIn via public search only, directories/web research, the user's CSV), merges + dedupes them, enriches from their own websites (emails, E.164 phones, socials, decision maker + title, email pattern, ad pixels, CRM, booking/chat widgets, site quality, size hints), validates hard (syntax, typos, disposable, MX, SPF/DMARC, catch-all + SMTP mailbox checks when port 25 is open, phone validity, domain-company match, ICP disqualifiers) and ranks every lead A/B/C with a fit score, a confidence score, "why flagged" and a ready first line. Use when the user wants leads, a prospect list, contacts for outreach, or to replace Apollo / Clay / Leadity / Hunter.
---

# The Claude Lead Machine (Club V, free)

Your own Apollo + Clay inside Claude Code. **$0. No API keys. No paid tools.**

What you get: `leads.csv` ranked A to C. Every row has the company, the decision maker + title, the best email and
**how sure we are it works**, a valid phone, socials, the signals that make them a fit (ads, hiring, weak site...),
a 0-100 **fit score**, a 0-100 **confidence score**, every warning in plain words (`why_flagged`) and a ready
**first line** (`why_message_them`). Plus `report.md`: counts per source, deliverable %, tier breakdown.

---

## RULES FOR CLAUDE (read before doing anything)

1. **ICP first, always.** Never run any scraper until `check_icp.py` passes. If the user says "just get me leads",
   say: "Two minutes on your ICP first, it's what makes the list good." Then interview them (below).
2. **Interview, don't guess.** Ask ONE question at a time, in plain words, in this order: offer + result → industry →
   sub-niche (push back on vague answers: "real estate agents" is not an ICP; ask "which ones? what price point? what
   type of owner? what do they sell?") → countries + cities → employee range + revenue (or how you know they can pay) →
   who says yes (titles) → website signals that make them a fit (explain the choices) → buying signals → disqualifiers
   (brands, chains, competitors) → how many leads they need → 3 real dream clients with websites. Then write BOTH
   `ICP.md` (their words, full sentences) and `icp.json`, run `check_icp.py`, fix what it flags, show the user the
   final ICP in 5 lines and get a "yes" before scraping.
3. **LinkedIn: public search results ONLY.** NEVER log in to LinkedIn, never automate the user's account, never use
   cookies, session tokens or LinkedIn scraper extensions. Accounts get banned for it. Same for Instagram/Facebook.
4. **Never bypass a CAPTCHA** or bot check. If a site or search engine blocks, stop and use another source.
5. **Polite speed.** Don't raise worker counts, don't run copies in parallel, keep Google Maps under ~150 listings a day.
6. **Be honest in reports.** Say what was verified vs guessed (e.g. "owner email is a pattern guess, mailbox not pinged").

---

## 0. Setup (5 minutes, once)

1. You need **Claude Code** and **Python 3.9+** (Mac has it: `python3 --version`).
2. Install the skill:
   ```bash
   git clone https://github.com/nathannegede0-cyber/club-v-lead-machine ~/.claude/skills/lead-machine
   ```
   (Or tell Claude: *"Install the skill from https://github.com/nathannegede0-cyber/club-v-lead-machine into ~/.claude/skills/lead-machine"*.)
3. **Optional free upgrades** (recommended, one time):
   ```bash
   python3 -m pip install --user playwright phonenumbers dnspython
   python3 -m playwright install chromium
   ```
   - `playwright` unlocks the **Google Maps** source (hidden browser, ~150 MB).
   - `phonenumbers` = stricter phone validation for every country. `dnspython` = faster DNS checks.
   Everything else is Python standard library. Without these, OSM + CSV + web research still work.
4. Make a lead workspace folder, open Claude Code there and say:
   > "Use the lead-machine skill. Interview me to fill my ICP."

**Folder map**
| File | What it does |
|---|---|
| `scripts/check_icp.py` | **The gate.** `--init` creates ICP.md + icp.json. Blocks everything until they're specific |
| `scripts/run_all.py` | The whole pipeline in one command (gate → find → merge → enrich → validate → score → report) |
| `scripts/gmaps_search.py` | Source: Google Maps (public search in a hidden browser, human pace, stops on CAPTCHA) |
| `scripts/find_businesses.py` | Source: OpenStreetMap (free, legal, no browser) |
| `scripts/linkedin_search.py` | Source: LinkedIn via public search results only (plan → search → ingest) |
| `scripts/merge.py` | Merge every source + dedupe (domain, normalized phone, fuzzy name) |
| `scripts/enrich.py` | Read each website: contacts, decision maker, tech + buying signals, site quality, size |
| `scripts/verify.py` | Validate every email + phone |
| `scripts/score.py` | Fit score, confidence, tier, why_flagged, first line, report.md, rejected.csv |
| `scripts/guess_email.py` | Find one named person's email from name + domain |
| `templates/ICP.md`, `templates/icp.json` | Blank ICP. `templates/icp.example.json` = a filled example (made-up companies) |

---

## 1. The ICP gate (this is 80% of lead quality)

```bash
python3 ~/.claude/skills/lead-machine/scripts/check_icp.py --init   # in your workspace
python3 ~/.claude/skills/lead-machine/scripts/check_icp.py          # LOCKED or PASSED
```
`icp.json` must have all of this or the pipeline refuses to run:

| Field | What "good" looks like |
|---|---|
| `offer` | "AI chat + instant quote form that books more roof inspections for roofing companies" |
| `industry` + `sub_niche` | "residential roofing" + "owner-run roofing companies doing hail/storm repair, not franchises" (3+ words, a qualifier. "real estate agents" FAILS) |
| `niche_keywords` | 3+ words in a perfect lead's name/title/category: `["roof", "roofing", "exteriors", "storm"]` |
| `search_terms` | What you'd type into Google Maps (no city): `["roofing contractor"]` |
| `osm_type` | Optional OpenStreetMap category (`find_businesses.py --list-types`) |
| `geography` | real `countries`, `cities` to search, 2-letter `country_code`, optional `min_rating` |
| `company_size` | `employees_min/max` + revenue range (or a `revenue_note` explaining how you know they can pay) |
| `decision_maker_titles` | 2+: `["Owner", "Founder", "President"]` |
| `tech_signals` | 2+ from: weak_website, not_mobile_ready, slow_site, no_ssl, old_copyright, no_booking_or_form, no_chat_widget, no_analytics, diy_builder, wordpress, has_meta_pixel, has_google_ads, has_gtm, has_booking_widget, has_crm, has_idx |
| `buying_signals` | 2+ from: runs_ads, hiring, new_listings, new_location, funding, many_reviews, few_reviews, low_rating, active_social, no_social, recently_updated_site |
| `disqualifiers` | 3+ `keywords` (brands, chains, wrong types) + 2+ `rules` from: no_website, site_down, outside_geography, over_employee_max, under_employee_min, rating_below_min, no_contact_channel, chain_or_franchise, has_chat_widget, already_runs_ads |
| `min_lead_count` | 10+ qualified leads you need |
| `dream_clients` | 3+ real companies: name, website, why |

`ICP.md` must have no `<fill>` left and 180+ words. The example file is refused on purpose: write your own.

---

## 2. Run it (one command)

From your workspace (the folder with `icp.json`):
```bash
python3 ~/.claude/skills/lead-machine/scripts/run_all.py --limit 60
```
It searches every `search_term` × every city on Google Maps, plus OpenStreetMap if `osm_type` is set, merges,
enriches, validates, scores and writes `./output/<date>-<niche>/`:
`leads.csv` · `report.md` · `rejected.csv` (with reasons) · `linkedin_queries.csv` · every step's file.

Useful flags: `--sources gmaps` / `osm` / `none` · `--in my_list.csv research.csv` (add any CSV) · `--smtp` (mailbox
checks) · `--linkedin` (try free automatic LinkedIn search) · `--limit N` (per source).

### The sources
| Source | Best for | How |
|---|---|---|
| **Google Maps** | Biggest local data: rating, category, phone, website, address | Automatic (`gmaps_search.py`). Public pages only, never logs in, 2-5 s pause per business, stops on CAPTCHA |
| **OpenStreetMap** | Physical businesses, no browser needed | Automatic when `osm_type` is set. Data © OpenStreetMap contributors (ODbL) |
| **LinkedIn (public search)** | Decision makers + company pages | Step 4 below. Never logged in |
| **Directories / web research** | Any niche, any country, online businesses | Claude does it (below), saves `research.csv`, then `--in research.csv` |
| **Your CSV** | Lists you already have, exports from other tools | `--in file.csv`. Any columns: name/company, website/url, phone, email, rating... |

**Web research prompt (Claude, use your web search tool):**
> "Using icp.json, find 30 more companies that match. Search directories, association member lists, 'best X in Y'
> lists, award winners, partner pages, Yelp/Clutch/Houzz-style directories and look-alikes of my dream clients.
> Save research.csv with company, website, city, source_url and one fact proving fit. Then run
> run_all.py --sources none --in research.csv."

**Google Maps at scale (optional):** for thousands of rows, the open-source
[`gosom/google-maps-scraper`](https://github.com/gosom/google-maps-scraper) (MIT, Go/Docker) is the strongest free option.
Before installing ANY repo, Claude must check it: license, recent activity, no obfuscated code, no scripts that send
your data anywhere, no login/cookie handling. Then feed its CSV in: `run_all.py --sources none --in gosom_results.csv`
(its columns are recognised automatically). It runs on your own IP, so keep it slow.

---

## 3. What enrichment adds (per lead)

- **Contacts:** every email on the site (personal before info@), phones normalized to E.164 (`+17195551234`), Instagram,
  Facebook, LinkedIn, TikTok, YouTube, X.
- **Decision maker:** name + title from team/about pages and schema.org data, ranked by YOUR titles. Their email is
  copied from the company's real pattern when a staff email is visible (`j.smith@` → `a.khan@`), else guessed (`first@`)
  and marked "guessed".
- **Tech:** Meta pixel, Google Ads tag, Tag Manager, TikTok/LinkedIn pixels, booking widgets, chat widgets, CRM
  (HubSpot, GoHighLevel, Mailchimp, Klaviyo...), real-estate IDX, CMS/builder (Wix, Squarespace, WordPress, Webflow...).
- **Buying signals:** hiring, listings, new location, funding words, active socials.
- **Site quality:** SSL, mobile-ready, load time, page weight, copyright/last-updated year, parked/for-sale domains,
  plus a 0-100 `site_score`.
- **Size hints:** schema.org employee count, "team of 25", people on the team page, number of locations.
- **Domain check:** does the website actually belong to this company name?

---

## 4. Find the owner via LinkedIn (public search only)

> **NEVER log in to LinkedIn with a bot or automate your account. Bans are often permanent.**
> We only read public search results for `site:linkedin.com/in` and `site:linkedin.com/company`.

After a run, `linkedin_queries.csv` has the queries for your Tier A/B leads. Then:

**Claude, do this:** run each query with your web search tool (WebSearch), at a calm pace. For every result that is a
`linkedin.com/in/` or `linkedin.com/company/` URL, append one JSON line to `linkedin_results.jsonl`:
```json
{"company": "<company from the query>", "kind": "person", "url": "https://www.linkedin.com/in/...", "title": "<result title>", "snippet": "<result snippet>"}
```
Then:
```bash
python3 ~/.claude/skills/lead-machine/scripts/run_all.py --resume output/<run-folder> --linkedin-results linkedin_results.jsonl
```
It only accepts a person if the result mentions that company, picks the best title by your ICP, guesses their email
with the company pattern, re-validates and re-scores. `discover` queries find NEW companies (saved to
`linkedin_discovered.csv` for the next run).

`--linkedin` on `run_all.py` tries free automatic search (DuckDuckGo HTML, 1 query per 6-10 s). Free engines usually
block bots quickly; when they do it stops politely and tells you to use the Claude web-search route above.

---

## 5. Validation (protects your domain)

Every email goes through: syntax → typo domains (gmial.com) → disposable/throwaway → domain exists → MX → SPF/DMARC →
(with `--smtp`) mailbox RCPT probe + catch-all test. Plus flags for role addresses (info@), free providers (gmail) and
email domains that don't match the website.

| `email_status` | Meaning | Send? |
|---|---|---|
| `valid` | Mail server confirmed this mailbox | ✅ |
| `deliverable` | Domain receives mail, address looks real, mailbox not pinged | ✅ low volume |
| `catch_all` | Server accepts any address, can't confirm | ⚠️ small batches |
| `risky` | info@/sales@, Gmail, or domain mismatch | ⚠️ OK, lower reply rate |
| `invalid` | Bad syntax, typo, disposable, dead domain, no MX, rejected | ❌ never (auto-removed) |
| `no_email` | Nothing found | phone / DM / step 4 |

**Mailbox checks need port 25**, which most home internet blocks. The script detects it in ~6 s and falls back (never
hangs). Without it you still remove dead domains, typos and fakes, which is most of what bounces. On a VPS with port 25
open, add `--smtp`.

Phones: validated with `phonenumbers` if installed (else strict rules) and stored as E.164 in `phone_e164` + `phone_valid`.

**Send safely:** warm up new domains, start at 20-30/day, only `valid`/`deliverable`, plain-text opt-out line. Bounce
rate over ~3% = stop and re-verify.

---

## 6. Scoring: how to read leads.csv

| Column | Meaning |
|---|---|
| `tier` | **A** = fit ≥ 65 and confidence ≥ 60 → today. **B** = fit ≥ 40 and confidence ≥ 40 → this week. **C** = only if you run out |
| `fit_score` | 0-100 vs your ICP: niche words, geography, size, your tech signals, your buying signals, decision maker |
| `confidence` | 0-100 trust in the data: email checks, valid phone, site alive, domain matches, 2+ sources, named person, SPF/DMARC |
| `verification_status` | `verified` / `likely` / `needs_review` |
| `why_flagged` | Every warning in plain words ("catch-all mail server", "owner email is a pattern guess", ...) |
| `why_fit` / `signals` | Why they match your ICP |
| `why_message_them` | Ready first line built from their strongest signal |

Disqualified leads (your keywords + rules) go to `rejected.csv` with the reason, never silently dropped.
`report.md` shows rows per source, duplicates merged, email/deliverable %, phones, decision makers, tiers, and whether
you hit `min_lead_count` (if not: add a city, a search term or a source and run again).

Then ask Claude:
> "For every Tier A lead, visit the website and turn why_message_them into a 2-sentence opener: one real compliment,
> then the opportunity. Happy tone, never an insult. Add an `opener` column."

---

## 7. Daily routine (about 20 minutes)

1. Morning: `run_all.py` on one new city or search term.
2. Tier A/B → owners via step 4 → openers.
3. Send / DM / call your best 10-30. Import leads.csv into your CRM or Google Sheet.
4. Friday: tell Claude who replied. Have it tune `icp.json` (signals, points, disqualifiers) toward them.

---

## 8. Lead Machine vs paid tools (honest)

| | Apollo / Clay / Hunter | Lead Machine |
|---|---|---|
| Cost | $50-$800/month | $0 |
| Data | Huge pre-built database, often stale | Built live from Maps, OSM, websites and public search |
| Local / SMB | Weak | Strong |
| Enterprise employee search | Strong | Medium (public search + email patterns) |
| ICP discipline | Optional filters | Enforced: no ICP, no scraping |
| Mailbox verification | Built in | Free MX/SPF/typo/disposable; mailbox + catch-all need port 25 |
| Personalization | Generic fields | Signals + first line per lead |

---

## 9. Rules (keep your accounts and domain alive)

- **Only public business info.** Websites, Maps listings, directories, public search results.
- **No logged-in scraping** of LinkedIn, Instagram or Facebook. Research by search, message by hand.
- **No CAPTCHA solving, no bypassing blocks.** Blocked = stop and switch source.
- **Law:** US CAN-SPAM (real address, opt-out, honest subject). EU/UK GDPR: B2B under legitimate interest, keep it
  relevant, remove anyone who asks. Canada (CASL) and some others are stricter: check yours.
- **Credit:** OpenStreetMap data © OpenStreetMap contributors (ODbL).

---

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| `ICP GATE: LOCKED` | Fix the numbered items, or ask Claude to interview you |
| `Google Maps source needs the free Playwright browser` | Run the 2 install lines in Setup, or use `--sources osm` / `--in` |
| `Google is asking for a CAPTCHA` | Stop for today, lower `--limit`. Never solve it with a bot |
| Review counts empty | Google often hides counts when logged out. Ratings still work; gosom/CSV exports include counts |
| `OpenStreetMap servers are busy` | Wait a minute and rerun, or smaller area |
| Few results | Add cities / search terms, web research, or a gosom CSV |
| `Free search engine blocked automated queries` | Normal. Use the Claude web-search route in step 4 |
| `--smtp` says port 25 blocked | Normal on home Wi-Fi. Other checks still run |
| Wrong-fit companies | Add `disqualifiers.keywords`, tighten `niche_keywords`, or rules like `chain_or_franchise` |

---

*Built for Club V. Free forever. Share wins in #wins.*
