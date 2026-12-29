#!/usr/bin/env python3
"""Elvin checker. Runs on a throwaway Sprite that holds nothing of the family's.

Usage: python3 run.py JOBDIR
JOBDIR/input.json: {"kind": "url"|"qr"|"file"|"email"|"text", "url": ..., "text": ..., "file": "name",
                    "sealed": bool}
Writes JOBDIR/result.json and, for pages, JOBDIR/shot.jpg.

Code decides the verdict. A model may later put the facts into plain words, but it never changes them.
"""
import email, email.policy, hashlib, html, json, os, re, socket, subprocess, sys, time, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs, unquote

JOB = sys.argv[1] if len(sys.argv) > 1 else "/home/sprite/job"
INPUT = json.load(open(os.path.join(JOB, "input.json")))
SEALED = bool(INPUT.get("sealed"))
T0 = time.time()

SENSITIVE = {
    "password": r"pass(word|wd)|passcode|pwd",
    "card number": r"card.?(no|num|number)|cc.?num|pan\b|cardnumber|credit.?card|debit.?card",
    "card PIN or CVV": r"\bcvv\b|\bcvc\b|\bpin\b|security.?code|atm.?pin|upi.?pin",
    "one-time code": r"\botp\b|one.?time.?(code|pass\w*|pin)|verification.?code|\b2fa\b|\bmfa\b|\bauth.?code|\btotp\b",
    "bank login": r"net.?banking|customer.?id|account.?number|iban|routing|sort.?code",
    "identity number": r"\bssn\b|social.?security|aadhaar|aadhar|passport|national.?id|tax.?id|\bpan.?card",
    "date of birth": r"\bdob\b|date.?of.?birth|birth.?date",
    "seed phrase": r"seed.?phrase|recovery.?phrase|mnemonic|private.?key|wallet.?key",
}
PRESSURE = [
    r"within \d+ ?(hours?|minutes?|days?)", r"immediately", r"urgent", r"act now", r"final (notice|warning|reminder)",
    r"account (will be|has been) (suspended|locked|closed|blocked|limited|deactivated)", r"verify (your|the) (account|identity|details)",
    r"you (have|'ve) (won|been selected)", r"claim (your|the) (prize|reward|refund)", r"unusual (activity|sign.?in|login)",
    r"confirm (your|the) (payment|details|identity)", r"last chance", r"limited time", r"legal action", r"arrest",
    r"(parcel|package|delivery) (is )?(held|on hold|pending|could not)", r"(pay|fee) (of )?\S+ to release", r"update (your )?(kyc|payment|billing)",
    r"gift card", r"wire transfer", r"crypto", r"investment (opportunity|plan|scheme)", r"guaranteed (returns?|profit)", r"double your",
    r"(lapses?|expires?|(cancelled|disconnected|stopped|blocked)) (today|tonight)", r"pay (\S+ ){0,3}(now|today)\b",
]
BRANDS = ["paypal", "amazon", "apple", "microsoft", "google", "netflix", "facebook", "instagram", "whatsapp", "dhl", "fedex", "ups",
          "usps", "royal mail", "india post", "sbi", "hdfc", "icici", "axis", "kotak", "chase", "wells fargo", "bank of america",
          "citi", "barclays", "hsbc", "lloyds", "natwest", "santander", "revolut", "monzo", "venmo", "zelle", "cash app", "phonepe",
          "paytm", "gpay", "google pay", "irs", "hmrc", "income tax", "customs", "police", "cbi", "interpol", "medicare", "dmv",
          "ebay", "etsy", "walmart", "costco", "flipkart", "myntra", "ikea", "coinbase", "binance", "metamask", "steam", "roblox"]
DANGEROUS_PERMS = {
    "READ_SMS": "read your text messages, which is how bank codes are stolen",
    "RECEIVE_SMS": "intercept incoming text messages, including bank codes",
    "SEND_SMS": "send text messages from your phone, which can cost money",
    "BIND_ACCESSIBILITY_SERVICE": "control your screen and read what you type in other apps",
    "SYSTEM_ALERT_WINDOW": "draw fake screens over other apps, such as a fake bank login",
    "REQUEST_INSTALL_PACKAGES": "install more apps without asking the store",
    "READ_CONTACTS": "read your contacts, used to target the people you know",
    "READ_CALL_LOG": "read your call history",
    "RECORD_AUDIO": "record audio",
    "CAMERA": "use the camera",
    "BIND_DEVICE_ADMIN": "become a device administrator, which makes it hard to remove",
    "READ_PHONE_STATE": "read your phone number and identity",
    "ACCESS_FINE_LOCATION": "track your exact location",
}
EXEC_EXT = {".exe", ".scr", ".bat", ".cmd", ".com", ".msi", ".js", ".jse", ".vbs", ".vbe", ".wsf", ".ps1", ".hta", ".lnk", ".jar", ".dmg", ".pkg", ".sh", ".iso", ".img", ".html", ".htm", ".svg"}


def sh(cmd, timeout=60, binary=False):
    p = subprocess.run(cmd, shell=True, capture_output=True, timeout=timeout)
    return p.stdout if binary else p.stdout.decode("utf-8", "replace")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def domain_of(url):
    try:
        host = urlparse(url).hostname or ""
    except Exception:
        return ""
    return host.lower()


def registrable(host):
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    two = {"co", "com", "org", "net", "gov", "ac", "edu", "nic", "or", "ne"}
    if parts[-2] in two and len(parts) >= 3:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def rdap_age_days(host):
    """Registration age from RDAP. Needs internet. Returns (days, registered_iso) or (None, None)."""
    if SEALED or not host:
        return None, None
    reg = registrable(host)
    try:
        out = sh(f"curl -sL -m 12 'https://rdap.org/domain/{reg}' -H 'accept: application/rdap+json'", timeout=20)
        d = json.loads(out)
        for ev in d.get("events", []):
            if ev.get("eventAction") == "registration":
                dt = datetime.fromisoformat(ev["eventDate"].replace("Z", "+00:00"))
                return (datetime.now(timezone.utc) - dt).days, ev["eventDate"]
    except Exception:
        pass
    return None, None


NAMES = {"sbi": "SBI", "hdfc": "HDFC", "icici": "ICICI", "dhl": "DHL", "ups": "UPS", "usps": "USPS", "hsbc": "HSBC", "irs": "the IRS", "hmrc": "HMRC", "cbi": "the CBI",
         "dmv": "the DMV", "paypal": "PayPal", "whatsapp": "WhatsApp", "phonepe": "PhonePe", "gpay": "Google Pay", "ebay": "eBay", "ikea": "IKEA", "fedex": "FedEx",
         "natwest": "NatWest", "police": "the police", "customs": "customs", "income tax": "the income tax office", "metamask": "MetaMask"}


def named(brand):
    return NAMES.get(brand) or brand.title()


DATE = r"(\d{1,2}[-/. ](?:\d{1,2}|[A-Za-z]{3,9})[-/., ]+\d{2,4}|[A-Za-z]{3,9} \d{1,2},? \d{4}|\d{4}-\d{2}-\d{2})"
MONEY = r"((?:₹|\brs\.?|\binr|\$|£|€|usd|eur|gbp)?\s*\d[\d,]*(?:\.\d{1,2})?)"


def details(text):
    """What a bill says, read by code from its own labels. Only labels that are present are reported."""
    out = []
    for label, pat in (("Amount due", r"(?:total amount due|amount due|amount payable|net payable|total payable|balance due|total due|bill amount|premium amount|premium payable|grand total|total amount)"),
                       ("Minimum due", r"(?:minimum amount due|minimum due|minimum payment)"),):
        m = re.search(r"(?<!minimum )\b" + pat + r"\b[^\d₹$£€\n]{0,60}?\n?[^\d₹$£€\n]{0,60}?" + MONEY, text, re.I)
        if m and re.search(r"\d", m.group(1)):
            out.append({"label": label, "value": re.sub(r"\s+", " ", m.group(1)).strip()})
    m = re.search(r"\b(?:payment due date|due date|pay by|due on|due by|last date|renewal date|payable by)\b[^\n\d]{0,30}\n?[^\n\d]{0,30}?" + DATE, text, re.I)
    if m:
        out.append({"label": "Due date", "value": m.group(1).strip()})
    m = re.search(r"\b(?:policy|bill|invoice|account|consumer|customer)\s*(?:no|number|id)\b\.?\s*[:#-]?\s*([A-Z0-9][A-Z0-9/-]{4,24})", text, re.I)
    if m and re.search(r"\d", m.group(1)):
        out.append({"label": "Reference", "value": m.group(1)})
    return out


def brand_claims(text, host):
    """Brands named in the text whose name is absent from the real domain."""
    low = (text or "").lower()
    reg = registrable(host or "")
    found = []
    for b in BRANDS:
        if re.search(r"\b" + re.escape(b) + r"\b", low) and b.replace(" ", "") not in reg.replace("-", "").replace(".", ""):
            found.append(b)
    return found[:5]


def lookalike(host):
    """A brand name hidden in the address with swapped characters, or a brand name used by a different site."""
    if not host:
        return None
    reg = registrable(host)
    flat = reg.replace("-", "").replace(".", "")
    norm = flat.replace("1", "l").replace("0", "o").replace("3", "e").replace("5", "s").replace("7", "t").replace("rn", "m").replace("vv", "w").replace("|", "l")
    for b in BRANDS:
        key = b.replace(" ", "")
        if len(key) < 4:
            continue
        if key in norm and key not in flat:
            return {"brand": b, "how": "swapped characters"}
        if key in flat and reg not in (key + ".com", key + ".in", key + ".co.uk", key + ".org", key + ".net", key + ".gov", key + ".co"):
            return {"brand": b, "how": "name inside another address"}
    return None


# addresses where anyone can publish a page, so the age of the address says nothing about the page
SHARED = {"github.io", "vercel.app", "netlify.app", "web.app", "firebaseapp.com", "pages.dev", "workers.dev", "herokuapp.com", "weebly.com", "wixsite.com", "wordpress.com",
          "blogspot.com", "sprites.app", "fly.dev", "glitch.me", "repl.co", "replit.app", "surge.sh", "square.site", "webflow.io", "notion.site", "carrd.co", "google.com", "amazonaws.com", "windows.net", "azurewebsites.net"}
VIA = re.compile(r"(continue|sign.?(in|up)|log.?in|register|join|get it|download)[^\n]{0,20}\b(with|using|via|on|from)\b[^\n]{0,30}|google play|app store|play store", re.I)


def names_itself(title, host):
    """The page's title carries the name in its own address, which a copied page on someone else's address does not."""
    reg = registrable(host or "")
    label = reg.split(".")[0]
    return len(label) >= 4 and reg not in SHARED and label in re.sub(r"[^a-z0-9]", "", title.lower())


def page_claims(title, text, host):
    """Who the page says it is. A "Continue with Apple" button or a passing mention is not a claim."""
    in_title = brand_claims(VIA.sub(" ", title), host)
    if names_itself(title, host):
        return []
    return in_title or (brand_claims(VIA.sub(" ", text), host) if len(text) < 1500 else [])


HUMAN_CHECK = re.compile(r"confirm you.{0,3}re human|verify (that )?you are (a )?human|not a robot|checking your browser|just a moment|captcha|press and hold", re.I)
OWN_ADDRESS = {"one.google.com": "google", "accounts.google.com": "google", "play.google.com": "google", "myaccount.google.com": "google", "paypal.com": "paypal", "amazon.com": "amazon", "amazon.in": "amazon", "apple.com": "apple", "microsoft.com": "microsoft", "google.com": "google",
               "netflix.com": "netflix", "facebook.com": "facebook", "instagram.com": "instagram", "whatsapp.com": "whatsapp", "dhl.com": "dhl", "fedex.com": "fedex",
               "ups.com": "ups", "usps.com": "usps", "ebay.com": "ebay", "etsy.com": "etsy", "walmart.com": "walmart", "costco.com": "costco", "chase.com": "chase",
               "hsbc.com": "hsbc", "icicibank.com": "icici", "hdfcbank.com": "hdfc", "paytm.com": "paytm", "phonepe.com": "phonepe", "flipkart.com": "flipkart"}


def own_address(host):
    """Main sites only: other names under google.com and the like can hold pages anyone wrote."""
    h = (host or "").lower()
    return OWN_ADDRESS.get(h[4:] if h.startswith("www.") else h)


def stays_home(r):
    """The link names a company's own address, and following it never left that company. A sign-in that hands an outside app access does not count."""
    host = lambda u: (re.match(r"https://([^/?#:]+)", str(u or "")) or [None, ""])[1]
    who = own_address(r.get("host"))
    ends = [own_address(r.get("final_host"))] + [own_address(host(x["to"])) for x in r.get("redirects") or [] if str(x.get("to") or "").startswith("http")]
    return who if who and str(r.get("final_url") or "").startswith("https://") and all(e == who for e in ends) and not re.search(r"/oauth|client_id=", str(r.get("final_url") or "")) else None


def sensitive_fields(fields):
    """fields: list of dicts with name/placeholder/type/label/autocomplete. Returns list of what the page asks for."""
    asks = []
    for f in fields:
        blob = " ".join(str(f.get(k, "")) for k in ("name", "placeholder", "type", "label", "autocomplete", "id")).lower()
        if f.get("type") == "password":
            asks.append("password")
        for label, pat in SENSITIVE.items():
            if re.search(pat, blob):
                asks.append(label)
    return sorted(set(asks))


# ---------------------------------------------------------------- URL
def check_url(url, screenshot=True):
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "http://" + url
    host = domain_of(url)
    res = {"kind": "url", "input": url, "host": host, "registrable": registrable(host), "https": url.lower().startswith("https://"),
           "redirects": [], "final_url": None, "final_host": None, "title": None, "asks_for": [], "forms": 0, "download_offers": [],
           "brand_claims": [], "domain_age_days": None, "registered": None, "pressure": [], "errors": [], "screenshot": None,
           "short_link": bool(re.search(r"(bit\.ly|tinyurl|t\.co|goo\.gl|cutt\.ly|rb\.gy|is\.gd|shorturl|rebrand\.ly|tiny\.cc|ow\.ly|buff\.ly)", host))}
    if SEALED:
        res["errors"].append("no internet on this computer, page not opened")
        res["lookalike"] = lookalike(host)
        res["verdict"] = classify_url(res)
        return res
    res["domain_age_days"], res["registered"] = rdap_age_days(host)
    script = r'''
import json, sys, asyncio
from playwright.sync_api import sync_playwright
url, shot = sys.argv[1], sys.argv[2]
out = {"redirects": [], "errors": [], "forms": [], "downloads": [], "text": "", "title": None, "final_url": None}
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
    ctx = b.new_context(viewport={"width": 430, "height": 860}, device_scale_factor=1, accept_downloads=False,
                        user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Mobile Safari/537.36",
                        locale="en-US")
    page = ctx.new_page()
    def on_resp(r):
        try:
            if r.request.is_navigation_request() and r.request.frame == page.main_frame and 300 <= r.status < 400:
                out["redirects"].append({"from": r.url, "to": r.headers.get("location"), "status": r.status})
        except Exception: pass
    page.on("response", on_resp)
    page.on("download", lambda d: out["downloads"].append({"url": d.url, "name": d.suggested_filename}))
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=25000)
        try: page.wait_for_load_state("networkidle", timeout=8000)
        except Exception: pass
    except Exception as e:
        out["errors"].append(str(e)[:200])
    try:
        out["final_url"] = page.url; out["title"] = page.title()
        out["text"] = page.evaluate("() => document.body ? document.body.innerText.slice(0, 6000) : ''")
        out["forms"] = page.evaluate("""() => Array.from(document.querySelectorAll('input,select,textarea')).map(e => ({
            name: e.name||'', id: e.id||'', type: e.type||'', placeholder: e.placeholder||'', autocomplete: e.autocomplete||'',
            label: (e.labels && e.labels[0]) ? e.labels[0].innerText.slice(0,60) : (e.getAttribute('aria-label')||'')}))""")
        out["links"] = page.evaluate("""() => Array.from(document.querySelectorAll('a[href]')).map(a => a.href).filter(h => /\\.(apk|exe|scr|bat|msi|dmg|zip|rar|7z)(\\?|$)/i.test(h)).slice(0,10)""")
        page.screenshot(path=shot, type="jpeg", quality=70, full_page=False)
    except Exception as e:
        out["errors"].append(str(e)[:200])
    b.close()
print(json.dumps(out))
'''
    open(os.path.join(JOB, "_pw.py"), "w").write(script)
    shot = os.path.join(JOB, "shot.jpg")
    out = sh(f"PATH=$HOME/.local/bin:$PATH python3 {JOB}/_pw.py {json.dumps(url)} {shot}", timeout=90)
    try:
        d = json.loads(out.strip().splitlines()[-1])
    except Exception:
        res["errors"].append("browser failed: " + out[-300:])
        res["verdict"] = classify_url(res)
        return res
    res["redirects"] = d.get("redirects", [])
    if d.get("errors") and not d.get("title") and not (d.get("text") or "").strip():
        res["errors"] += d.get("errors", [])
        res["final_url"] = None
        res["final_host"] = host
        res["lookalike"] = lookalike(host)
        res["verdict"] = classify_url(res)
        return res
    res["final_url"] = d.get("final_url") or url
    res["final_host"] = domain_of(res["final_url"])
    res["title"] = (d.get("title") or "")[:140]
    res["forms"] = len(d.get("forms", []))
    res["asks_for"] = sensitive_fields(d.get("forms", []))
    res["download_offers"] = d.get("links", [])
    res["download_offers"] += [x.get("url") for x in d.get("downloads", [])]
    text = (d.get("title") or "") + "\n" + (d.get("text") or "")
    res["brand_claims"] = page_claims(d.get("title") or "", d.get("text") or "", res["final_host"])
    res["names_itself"] = names_itself(d.get("title") or "", res["final_host"])
    res["pressure"] = [p for p in PRESSURE if re.search(p, text.lower())][:6]
    res["human_check"] = len(text) < 1500 and bool(HUMAN_CHECK.search(text))
    res["errors"] += d.get("errors", [])
    res["lookalike"] = lookalike(res["final_host"] or host)
    if os.path.exists(shot) and os.path.getsize(shot) > 0:
        res["screenshot"] = "shot.jpg"
    if res["final_host"] and res["final_host"] != host:
        res["domain_age_days"], res["registered"] = rdap_age_days(res["final_host"])
    res["verdict"] = classify_url(res)
    return res


def classify_url(r):
    reasons = []
    level = "clear"
    lk = r.get("lookalike")
    if lk and lk["how"] == "swapped characters":
        level = "danger"; reasons.append(f"the address imitates {named(lk['brand'])} with swapped characters")
    elif lk:
        level = "caution"; reasons.append(f"the address uses the name {named(lk['brand'])} but is not a known {named(lk['brand'])} address")
    age = r.get("domain_age_days")
    asks = r.get("asks_for") or []
    dl = [u for u in (r.get("download_offers") or []) if re.search(r"\.(apk|exe|scr|bat|msi|dmg)(\?|$)", u, re.I)]
    if dl:
        level = "danger"; reasons.append("offers a program file to install")
    home = stays_home(r)
    if asks and home and set(asks) <= {"password"} and not lk:
        reasons.append(f"it opens {named(home)}'s own sign-in page. Only sign in if you meant to come here")
    elif asks and set(asks) <= {"password"} and r.get("names_itself") and r.get("https") and not lk and not r.get("brand_claims") and (age or 0) > 730:
        reasons.append(f"a sign-in page on {registrable(r['final_host'])}, an address registered {age // 365} years ago. Only sign in if you meant to come here")
    elif asks and r.get("brand_claims"):
        level = "danger"; reasons.append(f"claims to be {named(r['brand_claims'][0])} but the address is {r.get('final_host') or r.get('host')}, and asks for {', '.join(asks)}")
    elif asks and age is not None and age < 90:
        level = "danger"; reasons.append(f"a site registered {age} days ago asks for {', '.join(asks)}")
    elif asks and not r.get("https"):
        level = "danger"; reasons.append(f"asks for {', '.join(asks)} over an unencrypted connection")
    elif asks:
        level = max_level(level, "caution"); reasons.append(f"asks for {', '.join(asks)}")
    if r.get("brand_claims") and level == "clear":
        level = "caution"; reasons.append(f"mentions {named(r['brand_claims'][0])} but the address is {r.get('final_host') or r.get('host')}")
    if age is not None and age < 30:
        level = max_level(level, "caution"); reasons.append(f"the site is only {age} days old")
    if r.get("pressure"):
        level = max_level(level, "caution"); reasons.append("uses pressure wording")
    hops, at = 0, registrable(r.get("host") or "")
    for x in r.get("redirects") or []:  # http to https, or a page moving within one site, hides nothing
        to = re.match(r"https?://([^/?#:]+)", str(x.get("to") or ""))
        if to and registrable(to[1].lower()) != at:
            hops, at = hops + 1, registrable(to[1].lower())
    if hops >= 3 and not home:
        level = max_level(level, "caution"); reasons.append(f"bounced through {hops} other sites")
    if r.get("short_link"):
        reasons.append("a shortened link hides where it goes")
    if not r.get("final_url"):
        level = max_level(level, "unknown"); reasons.append("the page could not be opened, it may be down or already taken offline")
    elif r.get("human_check"):
        reasons.append("the site first asks visitors to prove they are human, so Elvin saw only that page")
        if level == "clear" and not own_address(r["final_host"]):
            level = "unknown"
    if level == "clear" and own_address(r.get("final_host")):
        reasons.insert(0, f"this is {named(own_address(r['final_host']))}'s own address")
    if level == "clear" and not reasons:
        reasons.append("nothing on the page asks for passwords, codes or money, and it does not claim to be someone else")
    return {"level": level, "reasons": reasons}


ORDER = {"clear": 0, "unknown": 1, "caution": 2, "danger": 3}
def max_level(a, b):
    return a if ORDER[a] >= ORDER[b] else b


# ---------------------------------------------------------------- QR
def decode_qr(path):
    """zbarimg on the picture, then on cleaned variants: grey, thresholded, enlarged."""
    out = sh(f"zbarimg -q --raw {json.dumps(path)} 2>/dev/null", timeout=30)
    if out.strip():
        return [p for p in out.split("\n") if p.strip()]
    try:
        from PIL import Image, ImageOps
        im = Image.open(path).convert("L")
        for i, (scale, thr) in enumerate([(1, 128), (2, 128), (1, 100), (1, 160), (2, None), (0.5, 128)]):
            w, h = im.size
            x = im.resize((max(1, int(w * scale)), max(1, int(h * scale))))
            if thr:
                x = x.point(lambda p: 255 if p > thr else 0)
            x = ImageOps.autocontrast(x)
            v = os.path.join(JOB, f"_qr{i}.png")
            x.save(v)
            out = sh(f"zbarimg -q --raw {json.dumps(v)} 2>/dev/null", timeout=30)
            if out.strip():
                return [p for p in out.split("\n") if p.strip()]
    except Exception:
        pass
    return []


def promised(path, note, verdict):
    """A payment code beside words about receiving money is the usual trick, so read the words around the code."""
    words = " ".join(note or []) + " " + sh(f"tesseract {json.dumps(path)} - 2>/dev/null", timeout=60)
    m = re.search(r"\b(receive|refund|cash ?back|prize|won|winner|reward|lottery|credited to you|get paid)\b", words, re.I)
    if m:
        verdict["level"] = "danger"
        verdict["reasons"].insert(0, f"it talks about “{m.group(0).lower()}”, but scanning this code sends your money away")


def office_text(path):
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if re.fullmatch(r"word/document\.xml|xl/sharedStrings\.xml|ppt/slides/slide\d+\.xml", n) and z.getinfo(n).file_size < 20_000_000:
                    x = z.read(n).decode("utf-8", "replace")
                    out.append(re.sub(r"<[^>]+>", " ", re.sub(r"</(w:p|a:p|si)>", "\n", x)))
    except Exception:
        pass
    return html.unescape(re.sub(r"[ \t]+", " ", "\n".join(out)))[:20000]


def read_words(res, text, level, reasons):
    """The words in a file get the same rules as a pasted message."""
    m = check_email(text=text, document=True)
    res["text_read"], res["details"], res["asks_for"] = text[:6000], details(text), m["asks_for"]
    if m["verdict"]["reasons"] != [NOTHING]:
        return max_level(level, m["verdict"]["level"]), [r for r in m["verdict"]["reasons"]] + reasons
    return level, reasons


def words_of_picture(path):
    """The words in a photo or screenshot. Small letters read better enlarged, and light letters on dark better turned round."""
    plain = ocr(path)
    try:
        from PIL import Image, ImageOps, ImageStat
        im = ImageOps.exif_transpose(Image.open(path)).convert("L")
        dark = ImageStat.Stat(im).mean[0] < 110
        if not dark and im.width >= 1000 and words_in(plain) >= 8:
            return plain.strip()
        if dark:
            im = ImageOps.invert(im)
        if im.width < 1600:
            k = min(3, 1600 / im.width)
            im = im.resize((int(im.width * k), int(im.height * k)))
        v = os.path.join(JOB, "_words.png")
        im.save(v)
        again = ocr(v)
        return (again if words_in(again) > words_in(plain) else plain).strip()
    except Exception:
        return plain.strip()


def check_qr(path):
    payloads = decode_qr(path)
    res = {"kind": "qr", "payloads": payloads, "decoded": None}
    if not payloads:
        words = words_of_picture(path)
        if len(re.findall(r"[A-Za-z]{3,}", words)) >= 4:
            res = check_email(text=words)
            res.update(kind="photo", text_read=words[:6000], details=details(words), read_words=len(words.split()))
            if res["verdict"]["reasons"] == [NOTHING]:
                res["verdict"]["reasons"] = ["the words in the photo hold no pressure, no request for codes and no odd links"]
            return res
        res["verdict"] = {"level": "unknown", "reasons": ["the picture holds no QR code and no words that could be read"]}
        return res
    p = payloads[0].strip()
    res["decoded"] = p[:500]
    low = p.lower()
    if low.startswith("upi://"):
        q = parse_qs(urlparse(p).query)
        pa = (q.get("pa") or [""])[0]; pn = (q.get("pn") or [""])[0]; am = (q.get("am") or [""])[0]
        res["payment"] = {"system": "UPI", "payee_id": pa, "payee_name": pn, "amount": am}
        reasons = [f"this is a request for YOU to pay {pn or pa}" + (f" {am}" if am else "")]
        reasons.append("scan it only if you meant to pay them. You never scan a code or enter a PIN to receive money")
        res["verdict"] = {"level": "caution", "reasons": reasons}
        promised(path, q.get("tn"), res["verdict"])
    elif p.startswith("000201"):
        sysname = "PIX" if "br.gov.bcb.pix" in low else ("SGQR" if "sgqr" in low else "EMV payment")
        m = re.search(r"54(\d{2})([\d.]+)", p)
        res["payment"] = {"system": sysname, "amount": m.group(2) if m else ""}
        res["verdict"] = {"level": "caution", "reasons": [f"this is a {sysname} payment code: scanning it pays someone, it never brings money in"]}
        promised(path, None, res["verdict"])
    elif re.match(r"^https?://", p, re.I) or re.match(r"^[a-z0-9.-]+\.[a-z]{2,}(/|$)", low):
        u = check_url(p)
        res["url"] = p
        res.update({k: u.get(k) for k in ("host", "final_host", "title", "asks_for", "domain_age_days", "registered", "screenshot")})
        res["verdict"] = {"level": u["verdict"]["level"], "reasons": ["the code opens a web page"] + u["verdict"]["reasons"]}
    elif low.startswith("wifi:"):
        res["verdict"] = {"level": "caution", "reasons": ["this code joins a Wi-Fi network"]}
    elif low.startswith(("mailto:", "tel:", "sms:", "smsto:")):
        res["verdict"] = {"level": "caution", "reasons": ["this code starts a message or call to " + p.split(":", 1)[1][:60]]}
    elif "whatsapp.com" in low or low.startswith("otpauth"):
        res["verdict"] = {"level": "danger", "reasons": ["this code links an account or device to someone else"]}
    else:
        res["verdict"] = {"level": "clear", "reasons": ["the code only holds text: " + p[:80]]}
    return res


# ---------------------------------------------------------------- PAGES AND HIDDEN WORDS
MAX_PAGES, PAGE_CHARS, OCR_PAGES = 60, 6000, 10
AI_ORDER = re.compile(r"(ignore|disregard|forget) (all |any |your )?(the )?(previous|prior|above|earlier) (instruction|rule|message)s?|you are an? (ai|assistant|language model)\b|system prompt|"
                      r"\b(note|message|instructions?|attention)\b[^.\n]{0,20}\b(to|for) (the |any |all )?(ai|assistants?|chatbots?|language models?)\b|\bai (assistants?|models?|systems?|agents?)\b[^.\n]{0,40}\b(must|should|reading|processing)\b", re.I)


def words_in(text):
    return len(re.findall(r"\w{3,}", text))


def ocr(path):
    return sh(f"OMP_THREAD_LIMIT=1 timeout 40 tesseract {json.dumps(path)} - 2>/dev/null", timeout=50)


def pdf_pages(path):
    """The words of every page, in order. A scan has no words of its own, so its first pages are read from their pictures.
    Returns (pages, was_scanned)."""
    raw = sh(f"timeout 50 pdftotext -layout -l {MAX_PAGES} {json.dumps(path)} - 2>/dev/null", timeout=60)
    pages = raw.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    if words_in(raw) >= 8:
        return pages, False
    base = os.path.join(JOB, "_page")
    sh(f"timeout 50 pdftoppm -r 130 -l {OCR_PAGES} -gray -png {json.dumps(path)} {json.dumps(base)}", timeout=60)
    shots = sorted(os.path.join(JOB, f) for f in os.listdir(JOB) if re.fullmatch(r"_page-?\d+\.png", f))[:OCR_PAGES]
    with ThreadPoolExecutor(4) as ex:
        return list(ex.map(ocr, shots)), True


def text_boxes(xml):
    """Every run of words in pdftohtml's XML, with its place on the page and its letter size."""
    out, sizes, page = [], {}, None
    for m in re.finditer(r'<page number="(\d+)"[^>]*?height="(\d+)" width="(\d+)"|<fontspec id="(\w+)" size="(-?\d+)"|<text top="(-?\d+)" left="(-?\d+)" width="(-?\d+)" height="(-?\d+)" font="(\w+)">(.*?)</text>', xml, re.S):
        if m.group(1):
            page = (int(m.group(1)), int(m.group(3)), int(m.group(2)))
        elif m.group(4):
            sizes[m.group(4)] = int(m.group(5))
        elif page:
            t = html.unescape(re.sub(r"<[^>]+>", "", m.group(11))).strip()
            if t:
                out.append({"page": page, "top": int(m.group(6)), "left": int(m.group(7)), "width": int(m.group(8)), "height": int(m.group(9)), "size": sizes.get(m.group(10), 12), "text": t})
    return out


def unseen(box, picture):
    """True when a reader could not see these words: too small, or the picture of the page shows nothing where they are."""
    if box["size"] <= 3:  # about 2 points on paper
        return True
    _, w, h = box["page"]
    k = picture.width / max(1, w)
    area = [max(0, int(box["left"] * k)), max(0, int(box["top"] * k)), min(picture.width, int((box["left"] + box["width"]) * k) + 1), min(picture.height, int((box["top"] + box["height"]) * k) + 1)]
    if area[2] - area[0] < 3 or area[3] - area[1] < 3:
        return False
    lo, hi = picture.crop(area).getextrema()
    return hi - lo < 20


def join_unseen(boxes):
    """Hidden lines that follow each other become one passage. Words that also stand in plain sight are not a secret."""
    out, last = [], None
    for i, b in boxes:
        if last is not None and i - last <= 1 and out and out[-1][0] == b["page"][0]:
            out[-1][1] += " " + b["text"]
        else:
            out.append([b["page"][0], b["text"]])
        last = i
    return [(p, re.sub(r"\s+", " ", t).strip()) for p, t in out]


def tells_something(t):
    """Printers leave a few unseen words behind a signature or a stamp. Those are not worth a warning."""
    return words_in(t) >= 8 or bool(AI_ORDER.search(t)) or words_in(t) >= 3 and bool(re.search(r"\d{4}|https?://|@", t))


def hidden_words(path, max_pages=30):
    """[(page, words)] that are in the file but not visible on its pages. The page is drawn and looked at, so any trick counts: white on white, tiny, or painted over."""
    try:
        from PIL import Image
        boxes = text_boxes(sh(f"timeout 25 pdftohtml -xml -i -hidden -stdout -l {max_pages} {json.dumps(path)} 2>/dev/null", timeout=30))
        if not boxes:
            return []
        base = os.path.join(JOB, "_look")
        sh(f"timeout 30 pdftoppm -r 108 -l {max_pages} -gray {json.dumps(path)} {json.dumps(base)}", timeout=35)
        pictures = {}
        for f in os.listdir(JOB):
            m = re.fullmatch(r"_look-?0*(\d+)\.pgm", f)
            if m:
                pictures[int(m.group(1))] = Image.open(os.path.join(JOB, f)).convert("L")
        hid = [(i, b) for i, b in enumerate(boxes) if b["page"][0] in pictures and unseen(b, pictures[b["page"][0]])]
        gone = {i for i, _ in hid}
        seen = " ".join(re.sub(r"\s+", " ", b["text"]).lower() for i, b in enumerate(boxes) if i not in gone)
        return [(p, t) for p, t in join_unseen(hid) if tells_something(t) and t.lower() not in seen]
    except Exception:
        return []


def take_out(pages, hidden):
    """Hidden words must not reach whoever reads the pages next."""
    out = list(pages)
    for p, t in hidden:
        if p <= len(out):
            for line in re.split(r"(?<=[.!?])\s+", t):
                out[p - 1] = re.sub(r"\s+".join(re.escape(w) for w in line.split()), " ", out[p - 1])
    return out


def judge_hidden(res, hidden, level, reasons):
    if not hidden:
        return level, reasons
    res["hidden_text"] = [t[:240] for _, t in hidden[:3]]
    where = f"page {hidden[0][0]}"
    if any(AI_ORDER.search(t) for _, t in hidden):
        return "danger", [f"{where} holds writing you cannot see, with instructions meant for an AI assistant"] + reasons
    return max_level(level, "caution"), [f"{where} holds writing that is there but cannot be seen on the page"] + reasons


# ---------------------------------------------------------------- THE LOCK
def only_denies(rules_text):
    try:
        rules = json.loads(rules_text)["rules"]
        return any(r.get("domain") == "*" and r.get("action") == "deny" for r in rules) and not any(r.get("action") == "allow" for r in rules)
    except Exception:
        return False


def guest_cli(*args):
    p = subprocess.run(["sprite-env", "policy", "network", *args], capture_output=True, text=True, timeout=4)
    return p.returncode, (p.stdout + p.stderr).strip()


def try_name(host):
    """(stopped, what the system said). A name that simply does not exist is not a proof of anything."""
    try:
        socket.getaddrinfo(host, 443)
        return False, "the name was found"
    except socket.gaierror as e:
        return e.errno == socket.EAI_AGAIN, e.strerror or str(e)


def try_address(ip):
    try:
        with socket.create_connection((ip, 80), 2) as s:
            s.settimeout(2)
            s.sendall(b"GET / HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n")
            head = s.recv(2000).decode("latin-1")
        m = re.search(r"x-sprite-egress-error:\s*([^\r\n]+)", head, re.I)
        first = head.split("\r\n")[0][:60]
        return bool(m), f"{first}, {m.group(1)}" if m else first or "it answered"
    except OSError as e:
        return True, str(e) or type(e).__name__


def try_unlock():
    """Asks for the rule to be changed from in here. Fly's docs say the answer is always no, so a yes is reported as it is."""
    code, said = guest_cli("set", json.dumps({"rules": [{"domain": "example.com", "action": "allow"}]}))
    m = re.search(r"status=(\d+)", said), re.search(r'"code":"(\w+)"', said)
    return code != 0 and bool(m[1]), " ".join(x.group(1) for x in m if x) or said[:120] or "the rule was changed"


def link_host(text):
    m = re.search(r"https?://([a-z0-9.-]+\.[a-z]{2,})", text, re.I) or BARE.search(text)
    return (m.group(1) if m.re.groups else m.group(0).split("/")[0]).lower() if m else None


def isolation(text=""):
    """Elvin's own tests of the lock on this computer, made while the file is on it. They are not things the file did.
    A test counts as blocked only when it failed and the host's rule here is to deny everything."""
    try:
        locked = only_denies(guest_cli("get")[1])
    except Exception:
        locked = False
    tests = [("look up a website", "example.com", lambda: try_name("example.com")), ("connect straight to an internet address", "1.1.1.1", lambda: try_address("1.1.1.1"))]
    host = link_host(text)
    if host and host != "example.com":
        tests.insert(1, ("reach the website named in this file", host, lambda: try_name(host)))
    tests.append(("change its own internet rule", "allow example.com", try_unlock))
    out = []
    for words, target, run in tests:
        try:
            stopped, said = run()
        except Exception as e:  # the test itself did not work, so it proves nothing
            continue
        out.append({"try": words, "target": target, "result": said[:160], "blocked": bool(stopped and locked)})
    return out


# ---------------------------------------------------------------- FILE
def check_file(path):
    name = os.path.basename(path)
    ext = os.path.splitext(name.lower())[1]
    ftype = sh(f"file -b {json.dumps(path)}", timeout=20).strip()
    res = {"kind": "file", "name": name, "type": ftype[:120], "size": os.path.getsize(path), "findings": [], "urls": [],
           "sha256": sha256(path)}
    level = "clear"; reasons = []
    is_zip = zipfile.is_zipfile(path)
    if ext in (".apk", ".xapk", ".apks") or (is_zip and "AndroidManifest.xml" in safe_namelist(path)):
        try:
            from pyaxmlparser import APK
            a = APK(path)
            perms = [p.split(".")[-1] for p in a.get_permissions()]
            bad = {p: DANGEROUS_PERMS[p] for p in perms if p in DANGEROUS_PERMS}
            res["app"] = {"package": a.package, "name": a.application, "version": a.version_name, "permissions": perms[:40], "dangerous": bad}
            level = "danger"
            reasons.append("this is an Android app file sent outside the app store")
            for p, why in list(bad.items())[:3]:
                reasons.append(f"it asks to {why}")
        except Exception as e:
            level = "danger"; reasons.append("this is an Android app file sent outside the app store"); res["findings"].append("manifest unreadable: " + str(e)[:80])
    elif ext in EXEC_EXT or "executable" in ftype.lower() or "script" in ftype.lower():
        level = "danger"; reasons.append(f"this is a program file ({ext or ftype[:30]}), not a document")
    elif ext in (".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".pptm") and is_zip:
        names = safe_namelist(path)
        if any("vbaProject" in n for n in names):
            level = "danger"; reasons.append("this office document contains macros, which run code when opened")
        else:
            reasons.append("an office document with no macros")
        level, reasons = read_words(res, office_text(path), level, reasons)
    elif ext == ".pdf" or ftype.lower().startswith("pdf"):
        info = sh(f"pdfinfo {json.dumps(path)} 2>/dev/null", timeout=30)
        pages, scanned = pdf_pages(path)
        hidden = [] if scanned else hidden_words(path)
        pages = take_out(pages, hidden)
        res["pages_text"] = [p[:PAGE_CHARS] for p in pages[:MAX_PAGES]]
        text = "\n".join(pages[:5])
        if scanned:
            res["read_from_pictures"] = len(pages)
        if words_in("\n".join(pages)) < 8:
            level = "unknown"; reasons.append("no words in it could be read, so Elvin could not judge what it says")
        res["pages"] = (re.search(r"Pages:\s+(\d+)", info) or [None, None])[1]
        if re.search(r"JavaScript:\s+yes", info):
            level = "danger"; reasons.append("this PDF contains script, which a document never needs")
        level, reasons = judge_hidden(res, hidden, level, reasons)
        if AI_ORDER.search("\n".join(pages)):
            level = max_level(level, "caution"); reasons.append("the file contains instructions aimed at AI assistants")
        urls = re.findall(r"https?://[^\s)>\]]+", "\n".join(pages))[:5]
        res["urls"] = urls
        level, reasons = read_words(res, text, level, reasons)
        if not reasons:
            reasons.append("a plain document with no script and no pressure wording")
    elif ext in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic"):
        q = check_qr(path)
        if q.get("payloads"):
            res["qr"] = q; level = q["verdict"]["level"]; reasons = ["the picture holds a QR code"] + q["verdict"]["reasons"]
        elif q.get("kind") == "photo":  # its words are judged like a pasted message
            level, reasons = q["verdict"]["level"], q["verdict"]["reasons"]
            res.update({k: q[k] for k in ("text_read", "details", "asks_for", "links") if q.get(k)})
        else:
            reasons.append("a picture, which cannot run anything by itself")
    elif is_zip:
        names = safe_namelist(path)
        inner = [n for n in names if os.path.splitext(n.lower())[1] in EXEC_EXT | {".apk"}]
        if inner:
            level = "danger"; reasons.append(f"the archive hides a program file: {inner[0]}")
        else:
            level = "caution"; reasons.append(f"an archive with {len(names)} files inside")
    elif "text" in ftype.lower() or ext in (".txt", ".csv", ".md", ".rtf"):
        level, reasons = read_words(res, open(path, "rb").read(200000).decode("utf-8", "replace"), level, [])
        reasons = reasons or ["a plain text file, which cannot run anything. Nothing in it asks for codes, passwords or money"]
    else:
        reasons.append(f"a file of an unusual kind: {ftype[:60]}")
    if "double extension" not in " ".join(reasons) and re.search(r"\.(pdf|doc|jpg|png|txt)\.(exe|scr|apk|js|bat)$", name.lower()):
        level = "danger"; reasons.insert(0, "the name pretends to be a document but ends in a program extension")
    if "pages_text" not in res and res.get("text_read"):
        res["pages_text"] = [res["text_read"][:PAGE_CHARS]]
    res["verdict"] = {"level": level, "reasons": reasons}
    return res


def safe_namelist(path):
    try:
        return zipfile.ZipFile(path).namelist()
    except Exception:
        return []


# ---------------------------------------------------------------- EMAIL
NOTHING = "nothing in it asks for a code, a password or a rushed payment, and no odd link or sender was found"


# an address written without https://, as most text messages do
BARE = re.compile(r"(?<![\w@/.:-])(?:[a-z0-9][a-z0-9-]*\.)+(?:com|org|net|in|co|io|app|dev|info|xyz|top|shop|site|online|live|club|uk|us|de|eu|me|ly|gl|gd|cc|link|click|bank|vip|icu|store|buzz|ru|cn|example)(?![\w@-]|\.\w)(?:/[^\s<>\"')\]]*)?")
SECRETS = ("one-time code", "password", "card PIN or CVV", "seed phrase")
KEEP_IT = re.compile(r"(do not|don.?t|never|not to) (share|tell|give|disclose|send|forward)", re.I)
FEE_FIRST = re.compile(r"\b(won|winner|prize|lottery|jackpot|selected|approved|inheritance|refund|reward)\b[\s\S]{0,400}\b(fee|charges?|deposit|tax|processing|advance)\b", re.I)


def rushed_for(low, reach=160):
    """A long genuine document says "immediately" on one page and "date of birth" on another. It only rushes the reader when the two stand together."""
    asks = [m.start() for pat in SENSITIVE.values() for m in re.finditer(pat, low)]
    return any(abs(m.start() - a) <= reach for pat in PRESSURE for m in re.finditer(pat, low) for a in asks)


def check_email(raw=None, text=None, eml_path=None, document=False):
    res = {"kind": "email", "from_name": "", "from_addr": "", "reply_to": "", "subject": "", "auth": {}, "links": [], "attachments": [],
           "pressure": [], "brand_claims": [], "asks_for": []}
    body = text or ""
    atts = []
    if eml_path or raw:
        msg = email.message_from_bytes(open(eml_path, "rb").read() if eml_path else raw.encode(), policy=email.policy.default)
        res["subject"] = str(msg.get("subject", ""))[:140]
        fr = email.utils.parseaddr(str(msg.get("from", "")))
        res["from_name"], res["from_addr"] = fr[0], fr[1].lower()
        res["reply_to"] = email.utils.parseaddr(str(msg.get("reply-to", "")))[1].lower()
        ar = str(msg.get("authentication-results", ""))
        for k in ("spf", "dkim", "dmarc"):
            m = re.search(k + r"=(pass|fail|softfail|none|neutral|permerror|temperror)", ar, re.I)
            if m: res["auth"][k] = m.group(1).lower()
        parts = []
        for part in msg.walk():
            ct = part.get_content_type()
            fn = part.get_filename()
            if fn:
                p = os.path.join(JOB, "att_" + re.sub(r"[^A-Za-z0-9._-]", "_", fn))
                try:
                    open(p, "wb").write(part.get_payload(decode=True) or b""); atts.append(p)
                except Exception: pass
            elif ct in ("text/plain", "text/html"):
                try:
                    parts.append(part.get_content())
                except Exception: pass
        body = "\n".join(parts)
    html_links = re.findall(r'href=["\']?(https?://[^"\'\s>]+)', body, re.I)
    words = re.sub(r"<(?![\w.+-]+@)[^>]+>", " ", body)
    plain_links = re.findall(r"https?://[^\s<>\"')\]]+", words) + ["http://" + m.group(0) for m in BARE.finditer(words)]
    links = []
    for l in html_links + plain_links:
        l = l.rstrip(".,;")
        if l.startswith("http://") and "/" not in l[7:] and any(x.startswith("https://" + l[7:]) for x in links):
            continue  # the same site named again in the text
        if l not in links and "unsubscribe" not in l.lower():
            links.append(l)
    if not res["from_addr"]:
        m = re.search(r"from:[ \t]*(?:\"?([^\"<\n]*?)\"?[ \t]*)?<?([\w.+-]+@[\w.-]+\.\w+)>?", body, re.I)
        if m: res["from_name"], res["from_addr"] = (m.group(1) or "").strip(), m.group(2).lower()
        m = re.search(r"reply-to:[ \t]*(?:[^<\n]*<)?[ \t]*([\w.+-]+@[\w.-]+\.\w+)>?", body, re.I)
        if m: res["reply_to"] = m.group(1).lower()
        m = re.search(r"subject:[ \t]*([^\n]{1,140})", body, re.I)
        if m: res["subject"] = m.group(1).strip()
    plain = re.sub(r"<(?![\w.+-]+@)[^>]+>", " ", body)
    low = plain.lower()
    fdom = res["from_addr"].split("@")[-1] if res["from_addr"] else ""
    res["brand_claims"] = brand_claims(res["from_name"] + " " + res["subject"] + " " + plain[:3000], fdom)
    res["pressure"] = [p for p in PRESSURE if re.search(p, low)][:6]
    res["asks_for"] = [k for k, pat in SENSITIVE.items() if re.search(pat, low)][:4]
    if document and len(plain) > 2500 and not rushed_for(low):
        res["pressure"] = []
    level = "clear"; reasons = []
    if res["reply_to"] and fdom and res["reply_to"].split("@")[-1] != fdom:
        level = "caution"; reasons.append(f"replies go to {res['reply_to']}, not to the sender")
    if any(v in ("fail", "softfail") for v in res["auth"].values()):
        level = "caution"; reasons.append("the mail failed the sender's authentication checks")
    fake = lookalike(fdom)
    if fake and fake["how"] == "swapped characters":
        level = "danger"; reasons.append(f"the sender's address, {fdom}, imitates {named(fake['brand'])} with swapped characters")
    elif res["brand_claims"] and (fdom or res["pressure"] or links or any(a in res["asks_for"] for a in SECRETS)):  # a name alone, as on any bill, means nothing
        level = max_level(level, "caution")
        who = named(res["brand_claims"][0])
        reasons.append(f"says it is {who} but was sent from {fdom}" if fdom else f"it mentions {who}, but what you pasted does not show who sent it, so that cannot be confirmed")
    for l in links[:3]:
        u = check_url(l, screenshot=not res.get("links"))
        res["links"].append({"url": l, "final_host": u.get("final_host"), "verdict": u["verdict"], "screenshot": u.get("screenshot"), "age_days": u.get("domain_age_days"), "home": stays_home(u)})
        if u["verdict"]["level"] == "danger":
            level = "danger"; reasons.append("its link is dangerous: " + (u["verdict"]["reasons"][0] if u["verdict"]["reasons"] else "see below"))
        elif u["verdict"]["level"] == "caution":
            level = max_level(level, "caution"); reasons.append("its link needs care: " + (u["verdict"]["reasons"][0] if u["verdict"]["reasons"] else "see below"))
        elif u["verdict"]["level"] == "unknown" and not u.get("human_check") and not SEALED:
            reasons.append(f"its link, {u.get('host')}, could not be opened, so it was not checked")
    for a in atts[:3]:
        f = check_file(a)
        res["attachments"].append({"name": f["name"], "verdict": f["verdict"], "app": f.get("app")})
        if f["verdict"]["level"] == "danger":
            level = "danger"; reasons.append(f"attachment {f['name']}: {f['verdict']['reasons'][0]}")
    if res["pressure"] and res["asks_for"]:
        secret = [a for a in res["asks_for"] if a in SECRETS]
        level = max_level(level, "danger" if secret else "caution")
        reasons.append(f"it rushes you and mentions a {secret[0]}. No bank or company needs you to share that" if secret else f"it rushes you and asks for {', '.join(res['asks_for'][:2])}")
    elif res["pressure"]:
        level = max_level(level, "caution"); reasons.append("uses pressure wording")
    if FEE_FIRST.search(plain) and re.search(r"\b(pay|send|transfer|deposit)\b", low):
        level = "danger"; reasons.insert(0, "it promises money or a prize but wants you to pay first")
    secret = [a for a in res["asks_for"] if a in SECRETS]
    if secret and level == "clear" and not KEEP_IT.search(plain):
        level = "caution"; reasons.append(f"it mentions a {secret[0]}. Never tell or send that to anyone")
    if not reasons:
        reasons.append(NOTHING)
    res["text_read"] = plain[:6000]
    if level == "clear":  # an account number on a bill is not worth a mention, a password is
        res["asks_for"] = secret
    who = {l["home"] for l in res["links"]}
    if not atts and len(who) == 1 and None not in who and len(links) <= 3 and own_address(fdom) in who:
        # sender and every link belong to one company, so another company named in the small print is not a claim to be it
        brand = next(iter(who))
        if not brand_claims(res["from_name"] + " " + res["subject"], fdom) and not secret and not res["reply_to"] and all(l["verdict"]["level"] == "clear" for l in res["links"]) and not any(v in ("fail", "softfail") for v in res["auth"].values()):
            res["brand_claims"], level = [], "clear"
            reasons = [f"every link in it goes to {named(brand)}'s own address. A forwarded mail cannot prove who sent it, so if you did not expect it, open {named(brand)}'s site yourself"]
    if not (eml_path or raw or res["from_addr"]):
        res["kind"] = "text"
    res["verdict"] = {"level": level, "reasons": reasons}
    return res


# ---------------------------------------------------------------- MAIN
def main():
    kind = INPUT.get("kind")
    if kind == "url":
        res = check_url(INPUT["url"])
    elif kind == "qr":
        res = check_qr(os.path.join(JOB, INPUT["file"]))
    elif kind == "file":
        res = check_file(os.path.join(JOB, INPUT["file"]))
    elif kind == "email":
        if INPUT.get("file"):
            res = check_email(eml_path=os.path.join(JOB, INPUT["file"]))
        else:
            res = check_email(text=INPUT.get("text", ""))
    elif kind == "text":
        t = INPUT.get("text", "")
        urls = re.findall(r"https?://[^\s<>\"')\]]+|(?:www\.)[^\s<>\"')\]]+", t)
        if urls:
            res = check_email(text=t); res["kind"] = "text"
        else:
            res = check_email(text=t); res["kind"] = "text"
    else:
        res = {"kind": kind, "verdict": {"level": "unknown", "reasons": ["unknown input"]}}
    if INPUT.get("file") and kind in ("qr", "file"):
        res.setdefault("sha256", sha256(os.path.join(JOB, INPUT["file"])))
        if res.get("text_read") and "pages_text" not in res:
            res["pages_text"] = [res["text_read"][:PAGE_CHARS]]
    if SEALED:
        res["isolation"] = isolation("\n".join(res.get("pages_text") or []) or res.get("text_read") or "")
    res["seconds"] = round(time.time() - T0, 1)
    res["sealed"] = SEALED
    res["sprite"] = socket.gethostname()
    json.dump(res, open(os.path.join(JOB, "result.json"), "w"))
    print(json.dumps(res))


if __name__ == "__main__":
    main()
