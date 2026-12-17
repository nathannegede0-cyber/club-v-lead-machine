#!/usr/bin/env python3
"""VALIDATE every email (and phone) for free before you send anything.

  python3 verify.py --in enriched.csv --out verified.csv --icp icp.json        # syntax, typos, disposable, MX, SPF/DMARC
  python3 verify.py --in enriched.csv --out verified.csv --icp icp.json --smtp # + mailbox + catch-all checks (needs port 25)
  python3 verify.py --email someone@company.com --smtp                         # check one address

Checks, in order (an email stops at the first hard fail):
  1. syntax (RFC-style rules, length, dots)          5. MX records exist (the domain receives mail)
  2. typo domains (gmial.com, hotmial.com ...)       6. SPF / DMARC present (a real, maintained mail setup)
  3. disposable / throwaway providers                7. SMTP RCPT probe: "does this inbox exist?" (only with --smtp)
  4. domain exists (not NXDOMAIN)                    8. catch-all test with a random fake address (only with --smtp)
  + role address (info@), free provider (gmail), email domain != website domain

Status meanings:
  valid       mail server confirmed this exact mailbox (needs --smtp + open port 25)
  deliverable domain receives mail, address looks real, mailbox not tested
  catch_all   server accepts ANY address, so the mailbox can't be confirmed (send small batches)
  risky       role address (info@), free provider, or mismatched domain: OK to send, lower reply rate
  invalid     bad syntax, typo, disposable, dead domain, no mail server, or mailbox rejected: NEVER send
  no_email    nothing to check

About port 25: most home/office internet blocks it, so mailbox checks can't run there. The script detects
this in ~6 seconds and falls back to checks 1-6 (it never hangs). Those already remove most bounces.
"""
import argparse, json, random, re, smtplib, socket, string, sys, os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_csv, write_csv, is_role, dns_query, domain_of, normalize_phone, load_json, icp_region  # noqa: E402

FREE = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "hotmail.com", "hotmail.co.uk", "outlook.com", "live.com",
        "icloud.com", "aol.com", "msn.com", "proton.me", "protonmail.com", "gmx.com", "gmx.de", "yandex.com", "mail.com",
        "me.com", "mac.com", "zoho.com", "comcast.net", "att.net", "verizon.net", "sbcglobal.net", "cox.net", "bellsouth.net",
        "web.de", "libero.it", "orange.fr", "btinternet.com", "qq.com", "163.com", "rediffmail.com"}
DISPOSABLE = {"mailinator.com", "10minutemail.com", "guerrillamail.com", "guerrillamail.net", "tempmail.com", "temp-mail.org",
              "yopmail.com", "trashmail.com", "getnada.com", "sharklasers.com", "dispostable.com", "maildrop.cc",
              "throwawaymail.com", "fakeinbox.com", "mintemail.com", "mohmal.com", "emailondeck.com", "tempinbox.com",
              "spamgourmet.com", "mailnesia.com", "mytemp.email", "tempr.email", "discard.email", "burnermail.io",
              "33mail.com", "inboxkitten.com", "moakt.com", "tmail.ws", "tempmailo.com", "emailfake.com", "mailcatch.com",
              "spambox.us", "trbvm.com", "byom.de", "dropmail.me", "1secmail.com", "linshiyouxiang.net", "harakirimail.com",
              "fakemail.net", "mailpoof.com", "temp-mail.io", "tmpmail.org", "minuteinbox.com", "anonbox.net"}
TYPOS = {"gmial.com": "gmail.com", "gamil.com": "gmail.com", "gmai.com": "gmail.com", "gmail.co": "gmail.com", "gmal.com": "gmail.com",
         "gnail.com": "gmail.com", "gmail.con": "gmail.com", "hotmial.com": "hotmail.com", "hotmal.com": "hotmail.com",
         "hotmail.con": "hotmail.com", "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com", "yahoo.con": "yahoo.com",
         "outlok.com": "outlook.com", "outllok.com": "outlook.com", "iclod.com": "icloud.com", "icloud.co": "icloud.com"}
EMAIL_OK = re.compile(r"^[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")


def mx_hosts(domain):
    st, ans = dns_query(domain, "MX")
    if st == "nxdomain":
        return ("NXDOMAIN",)
    hosts = []
    for a in ans:
        parts = a.split()
        if len(parts) == 2 and parts[1] not in (".", ""):
            hosts.append((int(parts[0]), parts[1].rstrip(".")))
    hosts = tuple(h for _, h in sorted(hosts))
    if not hosts and st == "ok":
        st2, a2 = dns_query(domain, "A")
        if a2:
            hosts = (domain,)
    return hosts


def mail_provider(mx):
    m = " ".join(mx).lower()
    for k, v in (("google", "Google Workspace"), ("outlook", "Microsoft 365"), ("protection.outlook", "Microsoft 365"),
                 ("zoho", "Zoho"), ("secureserver", "GoDaddy"), ("pphosted", "Proofpoint"), ("mimecast", "Mimecast"),
                 ("icloud", "iCloud"), ("yahoodns", "Yahoo"), ("emailsrvr", "Rackspace"), ("barracuda", "Barracuda")):
        if k in m:
            return v
    return "other" if mx else ""


@lru_cache(maxsize=5000)
def spf_dmarc(domain):
    _, txt = dns_query(domain, "TXT")
    spf = any("v=spf1" in t.lower() for t in txt)
    _, dm = dns_query("_dmarc." + domain, "TXT")
    return spf, any("v=dmarc1" in t.lower() for t in dm)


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
        s.ehlo_or_helo_if_needed()
        s.mail("verify@" + (socket.getfqdn() if "." in socket.getfqdn() else "example.org"))
        for a in addresses:
            code, _ = s.rcpt(a)
            res[a] = code
        s.quit()
    except Exception:
        pass
    return res


@lru_cache(maxsize=2000)
def is_catch_all(domain, mx):
    fake = "zz" + "".join(random.choices(string.ascii_lowercase + string.digits, k=14)) + "@" + domain
    r = smtp_probe(mx, [fake])
    return (r.get(fake) == 250) if r else None


def check(email, use_smtp=False, website_domain=""):
    email = (email or "").strip().lower().strip(".;,")
    out = {"email": email, "status": "invalid", "reason": "", "checks": [], "provider": "", "catch_all": "unknown"}
    c = out["checks"]
    if not email:
        out["status"], out["reason"] = "no_email", "no email found"
        return out
    if len(email) > 254 or not EMAIL_OK.match(email) or ".." in email or len(email.split("@")[0]) > 64:
        out["reason"] = "bad syntax"
        return out
    c.append("syntax ok")
    local, domain = email.split("@")
    if domain in TYPOS:
        out["reason"] = f"typo of {TYPOS[domain]}"
        return out
    if domain in DISPOSABLE:
        out["reason"] = "disposable / throwaway inbox"
        return out
    mx = mx_hosts(domain)
    if mx == ("NXDOMAIN",):
        out["reason"] = "domain does not exist"
        return out
    if not mx:
        out["reason"] = "domain has no mail server (MX)"
        return out
    out["provider"] = mail_provider(mx)
    c.append(f"MX ok ({out['provider']})")
    spf, dmarc = spf_dmarc(domain)
    c.append(f"SPF {'yes' if spf else 'no'}, DMARC {'yes' if dmarc else 'no'}")
    out["spf"], out["dmarc"] = "yes" if spf else "no", "yes" if dmarc else "no"
    out["status"], out["reason"] = "deliverable", "domain receives mail"
    if use_smtp:
        ca = is_catch_all(domain, mx[0])
        r = smtp_probe(mx[0], [email])
        code = r.get(email)
        if code is None:
            c.append("SMTP: no answer")
        elif code >= 500:
            out["status"], out["reason"] = "invalid", f"mailbox rejected by server ({code})"
            c.append(f"SMTP {code}")
            return out
        elif code == 250:
            c.append("SMTP 250")
            if ca:
                out["status"], out["reason"], out["catch_all"] = "catch_all", "server accepts any address (catch-all)", "yes"
            else:
                out["status"], out["reason"], out["catch_all"] = "valid", "mailbox confirmed by mail server", "no" if ca is False else "unknown"
        else:
            c.append(f"SMTP {code} (greylisted/temporary)")
    else:
        c.append("SMTP not run")
    flags = []
    if is_role(email):
        flags.append("role address (info@/sales@), not a person")
    if domain in FREE:
        flags.append("free email provider")
    if website_domain and domain not in FREE and domain != website_domain and not domain.endswith("." + website_domain) \
            and not website_domain.endswith("." + domain):
        flags.append(f"email domain differs from website ({website_domain})")
    if flags and out["status"] in ("deliverable", "valid"):
        out["status"] = "risky"
    if flags:
        out["reason"] += "; " + "; ".join(flags)
    return out


def verify_row(r, use_smtp, region):
    wd = r.get("domain") or domain_of(r.get("website"))
    c = check(r.get("email"), use_smtp, wd)
    r["email_status"], r["email_reason"], r["email_checks"] = c["status"], c["reason"], "; ".join(c["checks"])
    r["mail_provider"], r["catch_all"] = c.get("provider", ""), c.get("catch_all", "unknown")
    r["spf"], r["dmarc"] = c.get("spf", ""), c.get("dmarc", "")
    if r.get("dm_email") and r.get("dm_email") != r.get("email"):
        d = check(r["dm_email"], use_smtp, wd)
        r["dm_email_status"] = d["status"]
        if d["status"] == "invalid":
            r["dm_email_source"] = (r.get("dm_email_source", "") + f" -> rejected: {d['reason']}").strip()
    elif r.get("dm_email"):
        r["dm_email_status"] = c["status"]
    e164, ok = normalize_phone(r.get("phone"), region)
    r["phone_e164"], r["phone_valid"] = e164, ok
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp")
    ap.add_argument("--out", default="verified.csv")
    ap.add_argument("--icp")
    ap.add_argument("--email")
    ap.add_argument("--smtp", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    if a.smtp and not port25_open():
        print("Port 25 is blocked on this network (normal on home Wi-Fi), so mailbox + catch-all checks can't run.\n"
              "Continuing with syntax, typo, disposable, MX and SPF/DMARC checks. See SKILL.md -> 'Mailbox checks'.")
        a.smtp = False
    if a.email:
        print(json.dumps(check(a.email, a.smtp), indent=2))
        return
    region = icp_region(load_json(a.icp)) if a.icp else "US"
    rows = read_csv(a.inp)
    print(f"Validating {len(rows)} leads ({'with' if a.smtp else 'without'} mailbox checks) ...")
    with ThreadPoolExecutor(a.workers if not a.smtp else 2) as ex:
        rows = list(ex.map(lambda r: verify_row(r, a.smtp, region), rows))
    counts = {}
    for r in rows:
        counts[r["email_status"]] = counts.get(r["email_status"], 0) + 1
    write_csv(a.out, rows)
    print(f"Saved {a.out}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) +
          f" | phones valid {sum(1 for r in rows if r.get('phone_valid') == 'yes')}/{len(rows)}")


if __name__ == "__main__":
    main()
