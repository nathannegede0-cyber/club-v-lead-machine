# Claude Lead Machine (free, by Club V)

Your own Apollo + Clay inside Claude Code: **ICP gate → find → merge/dedupe → enrich → validate → score → report**.
$0. No API keys. No paid tools. Python standard library (optional free upgrades: Playwright for Google Maps,
`phonenumbers`, `dnspython`).

- **ICP first, enforced.** Nothing gets scraped until `check_icp.py` passes. "Real estate agents" fails. Claude interviews you to fill it.
- **Sources:** Google Maps (public pages, human pace, stops on CAPTCHA), OpenStreetMap, LinkedIn **via public search only**
  (never logs in), directories / web research, your own CSV. Merged and deduped by domain, phone and fuzzy name.
- **Enrichment:** emails, E.164 phones, socials, decision maker + title, email pattern, ad pixels, CRM, booking/chat
  widgets, CMS, hiring/listings signals, site quality, size hints.
- **Validation:** syntax, typos, disposable, MX, SPF/DMARC, catch-all + mailbox checks (when port 25 is open), phone
  validity, domain-company match, your disqualifiers.
- **Output:** `leads.csv` with tier A/B/C, fit score, confidence score, verification status, why_flagged and a ready
  first line, plus `report.md` and `rejected.csv`.

**Install:**
```bash
git clone https://github.com/nathannegede0-cyber/club-v-lead-machine ~/.claude/skills/lead-machine
python3 -m pip install --user playwright phonenumbers dnspython && python3 -m playwright install chromium   # optional
```
Then in an empty folder, in Claude Code: *"Use the lead-machine skill. Interview me to fill my ICP."*

> **Never log in to LinkedIn, Instagram or Facebook with a bot.** This tool only reads public pages and public search results.

Full guide: [SKILL.md](SKILL.md). ICP template: [templates/ICP.md](templates/ICP.md).
