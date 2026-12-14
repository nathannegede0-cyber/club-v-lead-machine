---
name: lead-machine
description: Free B2B lead machine for Claude Code. Finds businesses (OpenStreetMap, web research, Google Maps), enriches them from their own websites (emails, phones, socials, ad pixels, website health), finds decision makers, guesses + validates emails, scores every lead against your ICP and writes the first line for you. Use when the user wants leads, a prospect list, contacts for outreach, or to replace Apollo / Leadity / Hunter / Clay.
---

# The Claude Lead Machine (Club V, free)

Turn Claude Code into your own lead tool. No Apollo, no Leadity, no Hunter, no Clay.
The only thing you pay for is Claude Code itself.

**What you get at the end:** a `leads.csv` ranked A → C, each row with company, website, the best
email, whether that email is safe to send to, phone, socials, whether they already pay for ads,
how weak their website is, and a **"why"** column that tells you exactly what to say in your first line.

---

## 0. Setup (5 minutes, once)

1. You need **Claude Code** and **Python 3** (Mac: already installed. Check: `python3 --version`).
   Nothing else. No `pip install`, no API keys, no accounts.
2. Install it as a skill so Claude can use it from any project:
   ```bash
   git clone https://github.com/nathannegede0-cyber/club-v-lead-machine ~/.claude/skills/lead-machine
   ```
   (No git? Download the ZIP from the GitHub page, unzip it, and rename the folder to `lead-machine` inside `~/.claude/skills/`.
   Or just tell Claude Code: *"Install the skill from https://github.com/nathannegede0-cyber/club-v-lead-machine into ~/.claude/skills/lead-machine"*.)
3. Open Claude Code in an empty folder (your lead workspace) and say:
   > "Use the lead-machine skill. Help me write my ICP first."

**Folder map**
| File | What it does |
|---|---|
| `scripts/run_all.py` | The whole pipeline in one command |
| `scripts/find_businesses.py` | Step 1: find businesses free (OpenStreetMap) |
| `scripts/enrich.py` | Step 2: read each website → emails, phones, socials, ad pixels, site health |
| `scripts/guess_email.py` | Step 3: find a named person's email from name + domain |
| `scripts/verify.py` | Step 4: check every email before you send |
| `scripts/score.py` | Step 5: dedupe, score vs your ICP, rank A/B/C, write the "why" |
| `templates/icp.json` | Your ideal client rules (edit this) |
| `templates/ICP.md` | The one-page ICP you write first |

---

## 1. Write your ICP first (this is 80% of lead quality)

Bad leads come from a vague target. Before scraping anything, fill `templates/ICP.md`:
who they are, where, how big, what they're missing, and why they'd buy from you **now**.

Then copy the rules into `templates/icp.json`:
- `good_keywords`: words in their name/title that mean "perfect fit" (e.g. `luxury`, `off-plan`).
- `bad_keywords`: words that mean "skip" (e.g. `franchise`, `corporate`, `university`).
- `points`: what matters most for **your** offer. Selling websites? Keep `weak_website` high.
  Selling ads management? Raise `runs_ads`. Selling a chatbot? Raise `no_booking_or_form`.

Tell Claude: *"Read templates/ICP.md and update icp.json to match it."*

---

## 2. Find leads (pick a method, or stack all three)

### Method A: OpenStreetMap, one command (best for local businesses)
```bash
python3 ~/.claude/skills/lead-machine/scripts/run_all.py --city "Austin, Texas" --type real_estate --limit 150
```
See every business type: `python3 scripts/find_businesses.py --list-types`
(real_estate, dentist, med_spa, roofer, hvac, contractor, lawyer, gym, restaurant, salon, car_dealer,
interior_design, architect, yacht, marketing_agency, and more). Any OSM tag also works: `--type office=estate_agent`.

Output folder: `./output/<date>-<type>-<city>/` with `raw → enriched → verified → leads.csv`.
Already have a list (a CSV with a `website` column)? `run_all.py --in my_list.csv` skips step 1.

**Tested result (Austin real estate, 25 businesses, about 2 minutes):** 10 had an email on their own site,
7 deliverable, 1 Tier A lead (weak site + personal email + no lead capture) and 6 Tier B.
OSM is strongest for physical businesses. Big cities and Europe have the most data.

### Method B: Claude web research (any niche, any country, the "Apollo search" replacement)
Claude Code can search the web and read pages itself. Give it your ICP and a number. Prompts that work:

> "Using my ICP.md, find 30 [luxury real estate brokerages in Dubai that sell off-plan]. For each: company,
> website, city, and one fact that proves they fit. Use Google-style searches, directories, award lists,
> developer partner pages and association member lists. Save as research.csv with a `website` column.
> Then run run_all.py --in research.csv."

Search angles Claude should use (tell it to try several):
- **Directories & member lists:** chambers of commerce, trade associations, "top 50 X in Y" lists, award winners.
- **Buying signals:** "hiring a marketing manager" job posts, new locations, new launches, recent funding.
- **Search operators:** `"real estate" "Dubai" "off-plan" -jobs`, `site:linkedin.com/company dubai real estate brokerage`,
  `intitle:"contact us" roofing Denver`.
- **Partner pages:** developers list their broker partners, software tools list their customers.
- **New businesses:** state/country business registries (new LLCs in the last 90 days = they need everything).

### Method C: Google Maps (most local data, free, runs on your computer)
Google Maps has the biggest local database. A free open-source kit pulls it to CSV with no API key:
[`mahanaicoach/google-maps-scraper-kit`](https://github.com/mahanaicoach/google-maps-scraper-kit) (AGPL-3.0, about 2.8k ⭐).
Ask Claude: *"Install google-maps-scraper-kit in ./gmaps, read its README and safety notes, then pull
[med spas in Miami]. Feed its CSV into run_all.py --in."* Keep it slow (it runs on your own IP),
and read any repo's code before you run it (ask Claude to check it for anything suspicious first).

---

## 3. Find the decision maker (owner > manager > info@)

`enrich.py` already grabs every email on the site and puts **personal emails before info@/sales@**.
For the best leads (Tier A/B), go one level deeper:

1. **Team / About page:** Claude reads it: *"For every Tier A lead, open their about/team page and find
   the owner or founder's full name and title. Add first_name, last_name, title columns."*
2. **Public web, not logged-in scraping:** *"Search the web for '[company] founder' and
   'site:linkedin.com/in [company] owner'. Use only public search results."*
   Don't run bots on your logged-in LinkedIn or Instagram. That's how accounts get banned.
3. **Get their email:**
   ```bash
   python3 scripts/guess_email.py --in people.csv --out people_emails.csv
   ```
   (`people.csv` needs `first_name, last_name, domain`; add `known_email` if the site showed one real
   staff email and it copies that company's pattern, e.g. `j.smith@` → `s.khan@`.)

---

## 4. Validate before you send (protects your domain)

`verify.py` runs automatically in `run_all.py`. Every email gets a status:

| Status | Meaning | Send? |
|---|---|---|
| `valid` | Mail server confirmed the mailbox (needs mailbox checks, below) | ✅ |
| `deliverable` | Domain has working mail servers. Mailbox not tested | ✅ at low volume |
| `catch_all` | Server accepts every address, so it can't be confirmed | ⚠️ small batches |
| `risky` | Role address (info@) or Gmail/Yahoo | ⚠️ OK, lower reply rate |
| `invalid` | Bad syntax, dead domain, no mail server, or rejected | ❌ never |
| `no_email` | Nothing found. Use the phone, the DM, or step 3 | — |

**Mailbox checks (`--smtp`):** this asks the mail server "does this inbox exist?" without sending anything.
It needs **port 25**, which almost every home internet blocks (the script detects this and falls back
automatically, so it never hangs). If you have a network or server where port 25 is open, add `--smtp`.
Without it you still remove dead domains, typos and fake addresses, which is most of what bounces.

**Send safely:** new domain or inbox → warm it up, start at 20-30 emails a day, only `valid`/`deliverable`,
always a plain-text opt-out line. Bounce rate over about 3% = stop and re-verify.

---

## 5. Score, rank and write the first line

`score.py` drops duplicates (same domain, email or phone) and anything matching `bad_keywords`, then
gives each lead 0-100 and a tier:
- **A (60+):** call or message today.
- **B (35-59):** this week.
- **C:** only if you run out.

The **`why`** column is your personalization, already done:
`weak website (50/100); personal email; no way to capture leads on site`.

Then ask Claude:
> "For every Tier A lead in leads.csv, visit the website and write a 2-sentence opener that compliments one
> real thing about their business, then mentions the 'why' as an opportunity (never an insult). Happy tone.
> Add an `opener` column."

Extra columns you can use: `meta_pixel` / `google_ads` = yes means they already spend money on marketing
(they have budget). `site_builder`, `copyright_year`, `mobile_ready`, `load_seconds` = proof for a
website pitch. `instagram` / `facebook` / `linkedin` / `tiktok` = where to DM them.

---

## 6. Daily routine (about 20 minutes)

1. Morning: `run_all.py` on one new city or niche (or Method B with 10-20 hand-picked companies).
2. Tier A → Claude finds the owner + email (step 3) and writes the openers (step 5).
3. Send / DM / call your 10-30 best. Log replies in your CRM or Google Sheet (just import the CSV).
4. Every Friday: tell Claude which leads replied. Have it adjust `icp.json` points so next week's
   scoring looks more like the people who actually answered.

Make it one command: *"Create a /leads command that runs this whole routine for [niche] in [city] and
shows me the Tier A table."*

---

## 7. Lead Machine vs paid tools (honest)

| | Apollo / Leadity / Hunter | Lead Machine |
|---|---|---|
| Cost | $50-$150+/month | $0 (beyond Claude Code) |
| Database | Huge, pre-built, often stale | Built fresh, live from the real websites |
| Local businesses | Weak | Strong (OSM + Maps + websites) |
| Big-company employee search | Strong | Medium (public web + email patterns) |
| Personalization | Generic fields | A "why" per lead + Claude-written openers |
| Mailbox verification | Built in | Free MX checks; mailbox checks need port 25 |

Use this for SMBs, agencies, local and niche markets, which is most of what Club V members sell to.
If you sell to 5,000-person enterprises, a paid database still saves time there.

---

## 8. Rules (keep your accounts and domain alive)

- **Only public business info.** Company websites, maps, directories, public search results.
- **No logged-in scraping** of LinkedIn, Instagram or Facebook. Research by search, and message by hand.
- **Be polite to servers:** the scripts use small batches and short timeouts. Don't run 20 copies at once.
- **Law:** US CAN-SPAM (real address, opt-out, honest subject). EU/UK GDPR: B2B outreach under legitimate
  interest. Keep it relevant and remove anyone who asks. Some countries (e.g. Canada CASL) are stricter, so check yours.
- **Credit:** business data from OpenStreetMap is © OpenStreetMap contributors (ODbL).

---

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `Could not find 'City'` | Use "City, State" or "City, Country" |
| `OpenStreetMap servers are busy` | Wait a minute, rerun, or pick a smaller area |
| Few results in a city | OSM is thin there → Method B or C, then `--in` |
| `0 have an email` | Many small sites hide email behind a form → use phone/DM, or step 3 for the owner |
| `--smtp` says port 25 blocked | Normal on home Wi-Fi. MX checks still run |
| Wrong-fit companies in the list | Add words to `bad_keywords`, or tell Claude to review Tier A by hand |

---

*Built for Club V. Free forever. Share wins in #wins.*
