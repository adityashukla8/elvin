"""The family's own papers. Box keeps the file, Pinecone finds the passage, and code decides what matches.

A paper is saved only after it was scanned on a throwaway computer and its owner approved it. Everything here is plain code
with no network and no model, so it can be tested alone. What the model reads out of a paper is kept only if it is really written there.
"""
import re
from datetime import date, timedelta

MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-/.,]+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s\-/.,]+(\d{4}|\d{2})\b"
                  r"|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b"
                  r"|\b(\d{4})-(\d{2})-(\d{2})\b|\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b", re.I)
PHONE = re.compile(r"(?<![\w-])\+?\d(?:[ \-]?\d){7,12}(?![\w-])")
SITE = re.compile(r"(?:https?://|www\.|@)?((?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,})(?![\w@])", re.I)
GENERIC = set("the and of a co company limited ltd inc plc corporation insurance insurer assurance health general life allied private pvt india bank policy group services your plan family customer care".split())
FILE_ENDS = {"pdf", "doc", "docx", "txt", "jpg", "png", "exe", "apk", "html", "php", "aspx"}
SAVE = re.compile(r"\b(add|save|keep|store|put|file|upload|record)\b[^.?!]{0,60}\b(records?|papers?|documents?|docs|folder|box|safe|this|it)\b", re.I)
ASKS = re.compile(r"^\W*((so|and|but|ok|okay|also|hey elvin|elvin|please)\W+)*(does|do|is|are|was|when|what|which|who|how|can|could|will|would|did|has|have|where|tell me|show me|find|am i)\b|\?\s*$", re.I)
MINE = re.compile(r"\b(my|our|we|mum.?s|mom.?s|dad.?s|mother.?s|father.?s|the family|sample|i)\b", re.I)
PAPER = re.compile(r"\b(polic(?:y|ies)|insurance|insured|cover(?:s|ed|age)?|premium|claim|papers?|documents?|bill|invoice|warranty|agreement|lease|certificate|ticket|statement)\b", re.I)


def wants_saving(text):
    return bool(SAVE.search(text or ""))


def is_question(text):
    """A question about something the family has on paper. One about a thing just received ("is this policy real") is a check."""
    t = (text or "").strip()
    return len(t) < 300 and "http" not in t.lower() and bool(ASKS.search(t) and MINE.search(t) and PAPER.search(t)) and not re.search(r"\b(this|safe|legit|scam|fake|genuine)\b|\b(make|build|create)\b.*\bapp\b", t, re.I)


def wants_answer(text):
    """Something asked about the contents of a file sent with it, beyond whether it is safe."""
    t = (text or "").strip()
    asks = ASKS.search(t) or re.search(r"\b(when|what|how (?:much|long|many)|which|who|does it|tell me)\b", t, re.I)
    return 5 < len(t) < 600 and bool(asks and re.search(r"\b(when|how (?:much|long|many)|who|which|due|amount|premium|cover(?:s|ed)?|expir\w+|renew\w*|pay|cost|limit|number|call|claim|say|mean|about)\b", t, re.I))


def dates_in(text):
    out = []
    for m in DATE.finditer(text or ""):
        g = m.groups()
        try:
            if g[1]:
                y = int(g[2])
                d = date(y + 2000 if y < 100 else y, MONTHS[g[1].lower()], int(g[0]))
            elif g[3]:
                d = date(int(g[5]), MONTHS[g[3].lower()], int(g[4]))
            elif g[6]:
                d = date(int(g[6]), int(g[7]), int(g[8]))
            else:  # day first, as everywhere but the United States, unless that cannot be
                a, b = int(g[9]), int(g[10])
                d = date(int(g[11]), b, a) if b <= 12 else date(int(g[11]), a, b)
            out.append(d)
        except ValueError:
            pass
    return out


def digits(s):
    return re.sub(r"\D", "", str(s or ""))


def plain(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def squash(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def phones_in(text):
    """Phone numbers, leaving out dates and long account numbers."""
    out = []
    for m in PHONE.finditer(text or ""):
        d = digits(m.group(0))
        lead = text[max(0, m.start() - 30):m.start()].lower()
        if 8 <= len(d) <= 13 and not dates_in(m.group(0)) and (m.group(0).startswith("+") or d.startswith(("1800", "1860", "0")) or re.search(r"(call|phone|tel|mobile|helpline|contact|number|whatsapp|toll.?free|care|sms|or)\W*(no\.?|us|on|at|:)?\W*$", lead)) and not re.search(r"(policy|account|customer|invoice|receipt)\W*(no\.?|number|id)?\W*$", lead):
            if d not in [digits(x) for x in out]:
                out.append(squash(m.group(0)))
    return out[:12]


def sites_in(text):
    out = []
    for m in SITE.finditer(text or ""):
        h = m.group(1).lower().removeprefix("www.")
        if h.rsplit(".", 1)[-1] not in FILE_ENDS and re.search(r"[a-z]", h.split(".")[0]) and len(h) > 5 and h not in out:
            out.append(h)
    return out[:12]


def home(host):
    """The part of an address that has an owner: pay.example.co.in belongs to example.co.in."""
    p = host.split(".")
    return ".".join(p[-3:] if len(p) > 2 and len(p[-1]) == 2 and p[-2] in ("co", "com", "org", "net", "gov", "ac") else p[-2:])


def amount(v):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(v or ""))
    return float(m.group(0).replace(",", "")) if m else None


def keep_true(f, text, today=None, message=False):
    """Drops everything the model reported that the words themselves do not hold."""
    f, flat, low = f if isinstance(f, dict) else {}, plain(text), squash(text).lower()
    out = {"title": squash(f.get("title"))[:80], "about": squash(f.get("about")).lower()[:30], "is_record": f.get("is_record") is True}
    for k in ("issuer", "holder"):
        v = squash(f.get(k))[:80]
        words = [w for w in re.findall(r"\w{3,}", v.lower())]
        out[k] = v if words and all(w in low for w in words) else ""
    n = squash(f.get("number"))[:40]
    out["number"] = n if len(plain(n)) >= 4 and re.search(r"\d", n) and plain(n) in flat else ""
    a = amount(f.get("amount"))
    out["amount"] = a if a and a in [amount(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")] else None
    out["amount_for"] = squash(f.get("amount_for"))[:40]
    try:
        d = date.fromisoformat(str(f.get("ends") or "")[:10])
    except ValueError:
        d = None
    soon = message and today and d and abs((d - today).days) <= 7 and re.search(r"\b(today|tonight|tomorrow|now|immediately|within|hours?|days?)\b", low)
    out["ends"] = d.isoformat() if d and (d in dates_in(text) or soon or message and any((x.day, x.month) == (d.day, d.month) for x in dates_in(text))) else ""
    out["phones"], out["sites"] = phones_in(text), sites_in(text)
    return out


def pages_to_passages(pages, size=900, lap=150):
    out = []
    for n, p in enumerate(pages, 1):
        t = squash(p)
        i = 0
        while i < len(t):
            j = min(len(t), i + size)
            if j < len(t):
                j = max(t.rfind(". ", i + size // 2, j) + 1, t.rfind(" ", i + size // 2, j), i + size // 2)
            if len(t[i:j].strip()) > 25:
                out.append({"page": n, "text": t[i:j].strip()})
            if j >= len(t):
                break
            i = max(j - lap, i + 1)
    return out[:400]


def page_of(pages, value):
    v = plain(value)
    return next((n for n, p in enumerate(pages, 1) if v and v in plain(p)), None)


def where(f, pages):
    """The page of each fact, worked out once when a paper is saved, so its text does not have to stay on the hub."""
    out = {k: page_of(pages, f.get(k)) for k in ("number",)}
    if f.get("ends"):
        out["ends"] = next((n for n, p in enumerate(pages, 1) if date.fromisoformat(f["ends"]) in dates_in(p)), None)
    if f.get("amount"):
        out["amount"] = next((n for n, p in enumerate(pages, 1) if f["amount"] in [amount(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", p)]), None)
    for x in (f.get("phones") or []) + (f.get("sites") or []):
        out[x] = page_of(pages, x)
    return {k: v for k, v in out.items() if v}


def nice(d):
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d.day} {d:%B %Y}"


def cash(v, currency):
    n = f"{v:.0f}" if v == int(v) else f"{v:.2f}"
    if currency == "₹" and len(n.split(".")[0]) > 3:
        w, _, f = n.partition(".")
        head, tail = w[:-3], w[-3:]
        head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
        return currency + head + "," + tail + ("." + f if f else "")
    return currency + (f"{v:,.0f}" if v == int(v) else f"{v:,.2f}")


def fields(f, currency="₹"):
    """What the owner is shown before they approve."""
    rows = [("From", f.get("issuer")), ("Number", f.get("number")), ("Ends", nice(f["ends"]) if f.get("ends") else ""),
            ((f.get("amount_for") or "Amount").capitalize(), cash(f["amount"], currency) if f.get("amount") else ""), ("Number to call", (f.get("phones") or [""])[0])]
    return [{"label": a, "value": b} for a, b in rows if b]


def names(s):
    return {w for w in re.findall(r"[a-z]{3,}", str(s or "").lower()) if w not in GENERIC}


def edits(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def same_number(said, real):
    """A hidden start, as in XXXX8120, only has to match at its end."""
    a, b = plain(said), plain(real)
    tail = re.sub(r"^[X]+", "", a) if re.match(r"^\W*[xX*]{2,}", str(said)) else a
    return len(tail) >= 4 and (b == a or tail != a and b.endswith(tail))


def pick(said, papers, found=()):
    """Which saved paper a message is about, or None. found is the paper ids Pinecone returned, nearest first."""
    best, top = None, 0
    for p in papers:
        f, s = p["facts"], 0
        if said.get("number") and f.get("number"):
            a, b = plain(said["number"]), plain(f["number"])
            s += 4 if same_number(said["number"], f["number"]) else 3 if len(a) == len(b) and edits(a, b) <= 3 and len(a) > 6 else 0
        if names(said.get("issuer")):
            hit = names(said["issuer"]) & names(f.get("issuer"))
            s += 3 if hit else -2
        elif said.get("about") and said["about"] == f.get("about"):
            s += 2
        if s > 0 and p["id"] in found:
            s += 1 - list(found).index(p["id"]) * .1
        if s > top:
            best, top = p, s
    return best if top >= 2 else None


def compare(said, paper, currency="₹", document=False):
    """Row by row, what a message claims next to what the family's own paper says. A document may be a renewal, so later dates are fine there."""
    f, at, rows = paper["facts"], paper.get("where") or {}, []

    def row(label, a, b, ok, page=None):
        rows.append({"label": label, "said": str(a), "real": str(b), "ok": bool(ok), "page": page})
    if said.get("number") and f.get("number"):
        row("Policy number" if f.get("about") == "insurance" else "Number", said["number"], f["number"], same_number(said["number"], f["number"]), at.get("number"))
    if said.get("ends") and f.get("ends"):
        a, b = date.fromisoformat(said["ends"]), date.fromisoformat(f["ends"])
        row("Ends or due", nice(a), nice(b), abs((a - b).days) <= 31 or document and a > b, at.get("ends"))
    if said.get("amount") and f.get("amount"):
        a, b = said["amount"], f["amount"]
        row(("Amount" if not f.get("amount_for") else f["amount_for"].capitalize()), cash(a, currency), cash(b, currency), abs(a - b) <= b * (.3 if document else .15), at.get("amount"))
    for key, label, norm in (("phones", "Number to call", lambda x: digits(x)[-10:]), ("sites", "Website", home)):
        mine, real = said.get(key) or [], f.get(key) or []
        if not mine or not real:
            continue
        ours = {norm(x) for x in real}
        odd = [x for x in mine if norm(x) not in ours]
        ok = not odd or document and len(odd) < len(mine)
        shown = next((x for x in mine if norm(x) in ours), real[0])
        row(label, mine[0] if ok else odd[0], shown if ok else real[0], ok, at.get(shown if ok else real[0]))
    return rows


def judge(rows):
    """Two things that do not match are more than a slip. Matching never makes anything safer, because a thief can copy a real policy."""
    bad = [r for r in rows if not r["ok"]]
    if not bad:
        return "clear", []
    said = {"Ends or due": "it says {said}, but your own paper says {real}", "Number to call": "it tells you to call {said}, which is not on your own paper", "Website": "it sends you to {said}, which is not on your own paper"}
    order = sorted(bad, key=lambda r: ["Ends or due", "Policy number", "Number", "Number to call", "Website"].index(r["label"]) if r["label"] in ("Ends or due", "Policy number", "Number", "Number to call", "Website") else 9)
    return ("danger" if len(bad) > 1 else "caution"), [said.get(r["label"], "the " + r["label"].lower() + " it gives, {said}, is not the one on your own paper, {real}").format(**r) for r in order]


def true_quotes(answer, passages):
    """An answer stands only on words that are really in the passages it was given."""
    out = []
    for q in (answer.get("quotes") or [])[:3]:
        try:
            p, words = passages[int(q["n"]) - 1], squash(q["quote"])
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        if len(words) >= 12 and int(q["n"]) > 0 and re.sub(r"\W+", "", words).lower() in re.sub(r"\W+", "", p["text"]).lower():
            out.append({"paper": p["paper"], "page": p["page"], "quote": words[:400]})
    return out
