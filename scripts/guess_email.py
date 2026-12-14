#!/usr/bin/env python3
"""STEP 3b: Find a decision maker's email from their name + company domain (free).

  python3 guess_email.py --first Sarah --last Khan --domain acmerealty.com --smtp
  python3 guess_email.py --in people.csv --out people_emails.csv --smtp
     (people.csv needs columns: first_name, last_name, domain)

Tries the common patterns (sarah@, sarah.khan@, skhan@, ...). With --smtp it asks the mail
server which one exists. Without --smtp it returns the most likely pattern, marked "guessed".
If the site already showed a real email (e.g. john.doe@acme.com), pass --known john.doe@acme.com
and it copies that company's pattern.
"""
import argparse, re, unicodedata
from common import read_csv, write_csv
from verify import mx_hosts, smtp_probe, is_catch_all, port25_open

PATTERNS = ["{f}", "{f}.{l}", "{f}{l}", "{fi}{l}", "{f}{li}", "{fi}.{l}", "{f}_{l}", "{l}", "{l}.{f}", "{l}{fi}", "{f}-{l}"]


def clean(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def candidates(first, last, domain):
    f, l = clean(first), clean(last)
    v = {"f": f, "l": l, "fi": f[:1], "li": l[:1]}
    out = []
    for p in PATTERNS:
        if (not l and "{l" in p) or not f:
            continue
        e = p.format(**v) + "@" + domain
        if e not in out:
            out.append(e)
    return out


def find(first, last, domain, use_smtp=False, known=None):
    cands = candidates(first, last, domain)
    if not cands:
        return "", "missing name"
    if known and "@" in known:
        # learn the pattern from a real address at the same company
        kl = known.split("@")[0].lower()
        for p in PATTERNS:
            if re.fullmatch(p.replace(".", r"\.").replace("{f}", "[a-z]+").replace("{l}", "[a-z]+").replace("{fi}", "[a-z]").replace("{li}", "[a-z]"), kl):
                f, l = clean(first), clean(last)
                return p.format(f=f, l=l, fi=f[:1], li=l[:1]) + "@" + domain, f"pattern copied from {known}"
    mx = mx_hosts(domain)
    if not mx or mx == ("NXDOMAIN",):
        return "", "domain has no mail server"
    if use_smtp:
        if is_catch_all(domain, mx[0]):
            return cands[1] if len(cands) > 1 else cands[0], "guessed (catch-all domain)"
        r = smtp_probe(mx[0], cands)
        hits = [c for c in cands if r.get(c) == 250]
        if hits:
            return hits[0], "verified by mail server"
        if r:
            return "", "no pattern accepted"
    return cands[1] if len(cands) > 1 else cands[0], "guessed (first.last is the most common pattern)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--first"); ap.add_argument("--last", default=""); ap.add_argument("--domain")
    ap.add_argument("--known"); ap.add_argument("--in", dest="inp"); ap.add_argument("--out", default="people_emails.csv")
    ap.add_argument("--smtp", action="store_true")
    a = ap.parse_args()
    if a.smtp and not port25_open():
        print("Port 25 blocked on this network: returning best-guess patterns (see SKILL.md -> 'Mailbox checks').")
        a.smtp = False
    if a.first:
        e, why = find(a.first, a.last, a.domain, a.smtp, a.known)
        print(f"{e or '(none)'}  <- {why}")
        return
    rows = read_csv(a.inp)
    for r in rows:
        if r.get("email"):
            continue
        r["email"], r["email_source"] = find(r.get("first_name", ""), r.get("last_name", ""), r.get("domain", ""), a.smtp, r.get("known_email"))
    write_csv(a.out, rows)
    print(f"Saved {a.out} ({sum(1 for r in rows if r.get('email'))}/{len(rows)} with email)")


if __name__ == "__main__":
    main()
