#!/usr/bin/env python3
"""STEP 4: Validate emails for free before you send anything.

  python3 verify.py --in leads.csv --out verified.csv            # syntax + domain + MX (works everywhere)
  python3 verify.py --in leads.csv --out verified.csv --smtp     # + mailbox check (needs port 25 open, see SKILL.md)
  python3 verify.py --email someone@company.com --smtp          # check one address

Status meanings:
  valid       mailbox confirmed by the mail server (only with --smtp)
  catch_all   server accepts every address, can't confirm (send carefully, low volume)
  risky       role address (info@, sales@) or free provider, OK but lower reply rate
  deliverable domain has working mail servers (MX), mailbox not tested
  no_email    nothing to check (use guess_email.py or the phone)
  invalid     bad syntax, dead domain, no mail server, or mailbox rejected -> DO NOT SEND
"""
import argparse, json, random, smtplib, socket, string, urllib.parse
from functools import lru_cache
from common import http_get, read_csv, write_csv, is_role

FREE = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com", "aol.com", "msn.com", "proton.me", "protonmail.com", "gmx.com", "yandex.com", "mail.com", "me.com"}
DISPOSABLE = {"mailinator.com", "10minutemail.com", "guerrillamail.com", "tempmail.com", "temp-mail.org", "yopmail.com", "trashmail.com", "getnada.com", "sharklasers.com", "dispostable.com", "maildrop.cc", "throwawaymail.com"}


@lru_cache(maxsize=5000)
def mx_hosts(domain):
    """MX lookup over DNS-over-HTTPS (Cloudflare, then Google). Returns list of hosts by priority."""
    for base in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
        st, _, txt = http_get(f"{base}?name={urllib.parse.quote(domain)}&type=MX", accept="application/dns-json", timeout=10)
        if st == 200 and txt:
            data = json.loads(txt)
            if data.get("Status") == 3:  # NXDOMAIN: domain doesn't exist
                return ("NXDOMAIN",)
            ans = [a["data"].split() for a in data.get("Answer", []) if a.get("type") == 15]
            hosts = [h.rstrip(".") for _, h in sorted(ans, key=lambda x: int(x[0]))]
            if not hosts:  # no MX: RFC says try the A record
                st2, _, t2 = http_get(f"{base}?name={urllib.parse.quote(domain)}&type=A", accept="application/dns-json", timeout=10)
                if st2 == 200 and json.loads(t2).get("Answer"):
                    hosts = [domain]
            return tuple(hosts)
    return ()


@lru_cache(maxsize=1)
def port25_open():
    """Home internet usually blocks port 25. Check once so --smtp never hangs."""
    for host in ("gmail-smtp-in.l.google.com", "mx1.mail.icloud.com"):
        try:
            socket.create_connection((host, 25), timeout=6).close()
            return True
        except OSError:
            pass
    return False


def smtp_probe(mx, addresses, timeout=12):
    """Ask the mail server if each address exists (RCPT TO). Nothing is sent. Returns {addr: code}."""
    res = {}
    try:
        s = smtplib.SMTP(timeout=timeout)
        s.connect(mx, 25)
        s.helo(socket.getfqdn() or "verify.local")
        s.mail("check@" + (socket.getfqdn() if "." in socket.getfqdn() else "gmail.com"))
        for a in addresses:
            code, _ = s.rcpt(a)
            res[a] = code
        s.quit()
    except Exception:
        pass
    return res


@lru_cache(maxsize=2000)
def is_catch_all(domain, mx):
    fake = "".join(random.choices(string.ascii_lowercase, k=14)) + "@" + domain
    r = smtp_probe(mx, [fake])
    return r.get(fake) == 250 if r else None


def check(email, use_smtp=False):
    email = (email or "").strip().lower()
    out = {"email": email, "status": "invalid", "reason": ""}
    if not email:
        out["status"], out["reason"] = "no_email", "no email found"
        return out
    if email.count("@") != 1:
        out["reason"] = "bad syntax"
        return out
    local, domain = email.split("@")
    if not local or "." not in domain or ".." in email or len(email) > 254:
        out["reason"] = "bad syntax"
        return out
    if domain in DISPOSABLE:
        out["reason"] = "disposable"
        return out
    mx = mx_hosts(domain)
    if not mx or mx == ("NXDOMAIN",):
        out["reason"] = "domain has no mail server" if mx != ("NXDOMAIN",) else "domain does not exist"
        return out
    out["mx"] = mx[0]
    out["status"], out["reason"] = "deliverable", "mail server found"
    if use_smtp:
        r = smtp_probe(mx[0], [email])
        code = r.get(email)
        if code is None:
            out["reason"] = "mail server found (SMTP blocked on your network, see SKILL.md)"
        elif code >= 500:
            out["status"], out["reason"] = "invalid", f"mailbox rejected ({code})"
            return out
        elif code == 250:
            ca = is_catch_all(domain, mx[0])
            out["status"], out["reason"] = ("catch_all", "server accepts any address") if ca else ("valid", "mailbox confirmed")
    if is_role(email) and out["status"] in ("deliverable", "valid"):
        out["status"], out["reason"] = "risky", out["reason"] + "; role address"
    elif domain in FREE and out["status"] in ("deliverable", "valid"):
        out["status"], out["reason"] = "risky", out["reason"] + "; free email provider"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp")
    ap.add_argument("--out", default="verified.csv")
    ap.add_argument("--email")
    ap.add_argument("--column", default="email")
    ap.add_argument("--smtp", action="store_true")
    a = ap.parse_args()
    if a.smtp and not port25_open():
        print("Port 25 is blocked on this network (normal on home Wi-Fi), so mailboxes can't be pinged.\n"
              "Continuing with syntax + domain + MX checks. To unlock mailbox checks see SKILL.md -> 'Mailbox checks'.")
        a.smtp = False
    if a.email:
        print(json.dumps(check(a.email, a.smtp), indent=2))
        return
    rows = read_csv(a.inp)
    counts = {}
    for i, r in enumerate(rows, 1):
        c = check(r.get(a.column), a.smtp)
        r["email_status"], r["email_reason"] = c["status"], c["reason"]
        counts[c["status"]] = counts.get(c["status"], 0) + 1
        if i % 25 == 0:
            print(f"  {i}/{len(rows)}")
    write_csv(a.out, rows)
    print(f"Saved {a.out}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))


if __name__ == "__main__":
    main()
