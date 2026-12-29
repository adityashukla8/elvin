"""Works out what a message is asking for, with code only, so the page needs no mode buttons.

route(text, upload_name, prev) returns one of
  {"do": "check", "kind": ..., "text": ...}   open it on a throwaway computer
  {"do": "make", "text": ...}                 build an app
  {"do": "offer", "values": {...}, "assumed": [...]}   do the arithmetic
  {"do": "ask", "reply": ..., "keep": bool}   something is missing; keep=True means the next message continues this one
"talk": True on any of them means code is not sure. The hub then lets the model answer, and uses this result only if the model cannot.
Links, files, forwarded mail and pasted warnings never carry it, so a message cannot talk its way out of being checked.
"""
import os, re

IMAGE = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic")
URL = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|in|co|io|app|dev|info|xyz|top|shop|site|online|live|club|uk|us|de|eu|me|ly|gl|link|click|bank|gov|edu)\b(?:/\S*)?", re.I)
MAIL_HEAD = re.compile(r"^\s*(from|subject|reply-to):|dear (customer|user|sir|madam)", re.I | re.M)
THING = r"(something (?:that|to|which|where|for)|app|tracker|list|calculator|reminder|planner|log|logbook|book|register|page|tool|diary|checklist|ledger|calendar|organi[sz]er|chart|website|site|webpage|game|quiz|puzzle|map|globe|gallery|museum|dashboard|timer|counter|converter|translator|simulator|story ?book|storyteller|album|scrapbook|generator|finder|viewer|player|board|tour|world|wheel|flash ?cards?|recipe box|cook ?book|budget|journal)s?"
MAKE = re.compile(r"^\W*(hey elvin\W*)?((please|can|could|would|will|you|i|we|want|need|to|like|just|elvin)\W+)*(make|build|create|design|set up)\b"
                  r"|\b(make|build|create|need|want|like)\b[^.?!\n]{0,40}\b" + THING + r"\b", re.I)
SUSPECT = re.compile(r"\b(new number|transfer|won|winner|prize|lottery|kyc|otp|pin|cvv|blocked|suspend\w*|verify|refund|parcel|courier|customs|gift ?card|urgent\w*|arrest\w*|police|expire\w*|expiring|whatsapp|telegram|upi|click|claim|password|bank|account|job offer|loan approved)\b", re.I)
POINTING = re.compile(r"\b(this|it|that|link|message|bill|pdf|file|qr|code|email|letter|document|photo|policy)\b", re.I)
JUDGE = re.compile(r"\b(safe|legit|real|genuine|scam|fake|fraud|check|scan|trust|true|spam|read|look at)\b", re.I)
HELLO = re.compile(r"^\W*(hi|hello|hey|hey elvin|help|namaste|thanks|thank you|ok|okay|what can you do|who are you|what is this|how does this work)\W*$", re.I)

AMOUNT = re.compile(r"(?:₹|rs\.?|inr|\$|£|€|usd|eur|gbp)?\s*(\d[\d,]*(?:\.\d+)?)\s*(thousand|k|lakhs?|lacs?|crores?|cr|million|mn|m|billion|bn)?\b(?!\s*(?:%|percent|per cent|years?|yrs?|months?|days?))", re.I)
MULT = {"thousand": 1e3, "k": 1e3, "lakh": 1e5, "lac": 1e5, "crore": 1e7, "cr": 1e7, "million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9}
EVERY = re.compile(r"^\s*(?:rupees|dollars|pounds|euros)?\s*(?:(?:a|per|every|each|/)\s*(year|month)|(yearly|annually|monthly))", re.I)
GETS = re.compile(r"\b(get|gets|receive|return|returns|returned|back|maturity|matures?|payout|become|becomes|gives?|worth)\b", re.I)
OFFERISH = re.compile(r"\b(pay|paying|invest\w*|premium|deposit|policy|scheme|plan|returns?|maturity|put in|savings?)\b", re.I)


def classify_input(text, upload_name):
    if upload_name:
        ext = os.path.splitext(upload_name.lower())[1]
        return "qr" if ext in IMAGE else "email" if ext in (".eml", ".msg") else "file"
    t = (text or "").strip()
    if re.fullmatch(r"(https?://)?[\w.-]+\.[a-z]{2,}(/\S*)?", t, re.I):
        return "url"
    if MAIL_HEAD.search(t) or len(t) > 200:
        return "email"
    return "text"


def amounts(text):
    out = []
    for m in AMOUNT.finditer(text):
        unit = (m.group(2) or "").lower()
        v = float(m.group(1).replace(",", "")) * MULT.get(unit, MULT.get(unit.rstrip("s"), 1))
        if v < 100:
            continue
        e = EVERY.match(text[m.end():])
        every = ((e.group(1) or e.group(2)).lower() if e else None)
        out.append({"v": v, "at": m.start(), "every": "month" if every and every.startswith("month") else "year" if every else None})
    return out


def parse_offer(text):
    """Pulls the four numbers out of a sentence. Returns (values, assumed, missing)."""
    found = amounts(text)
    pay = next((a for a in found if a["every"]), None)
    get = None
    for a in found:
        if a is pay:
            continue
        if GETS.search(text[max(0, a["at"] - 45):a["at"]]) or re.match(r"[^.\d]{0,25}\bback\b", text[a["at"]:].lstrip("₹$£€ 0123456789,.")):
            get = a
    rest = [a for a in found if a is not get]
    if not pay and rest:
        pay = rest[0]
    if not get:
        others = [a for a in found if a is not pay]
        get = others[-1] if others else None
    paying = re.search(r"\b(?:for|over|next)\s+(?:the next\s+)?(\d{1,2})\s*(?:years?|yrs?)", text, re.I)
    total = re.search(r"\b(?:after|in|at the end of|at)\s+(\d{1,2})\s*(?:years?|yrs?)", text, re.I)
    bare = re.search(r"\b(\d{1,2})\s*[- ]?(?:years?|yrs?)", text, re.I)
    rate = re.search(r"(\d{1,2}(?:\.\d+)?)\s*(?:%|percent|per cent)", text, re.I)
    v, assumed, missing = {}, [], []
    if pay:
        v["pay"] = pay["v"] * (12 if pay["every"] == "month" else 1)
    else:
        missing.append("how much you pay")
    if get:
        v["get"] = get["v"]
    else:
        missing.append("how much you get back")
    span = total or paying or bare
    if span:
        v["years_total"] = int(span.group(1))
        if pay and not pay["every"]:
            v["years_paying"] = 1
            assumed.append("You pay once, at the start.")
        else:
            v["years_paying"] = int((paying or span).group(1))
            if not total:
                assumed.append(f"The money comes back at the end of year {v['years_total']}.")
        if v["years_total"] < v["years_paying"]:
            v["years_total"] = v["years_paying"]
    else:
        missing.append("after how many years")
    v["safe_rate"] = float(rate.group(1)) if rate and re.search(r"deposit|bank|fd|safe", text, re.I) else 6.0
    return v, assumed, missing


# someone asking for help or a transfer is not a savings offer, even when they promise to pay it back
PERSONAL = re.compile(r"\b(new number|my phone|transfer|lend|borrow|loan me|pay you back|today|tomorrow|tonight|urgent\w*|upi|fee|charges?|won|prize|otp)\b", re.I)


def is_offer(text):
    return not (PERSONAL.search(text) and not re.search(r"\byears?\b", text, re.I)) and len(text) < 500 and not URL.search(text) and bool(amounts(text)) and bool(OFFERISH.search(text)) and bool(GETS.search(text) or re.search(r"\byears?\b", text, re.I))


PITCH = re.compile(r"\b(offer\w*|agent|scheme|savings? plan|investment|policy|guaranteed)\b", re.I)
def check_path(path, tables):
    """Rows are saved at /t/<table>/add. A check written as /add/bills or /bills means the same thing."""
    if re.match(r"^/t/[a-z0-9_]+/(add|update|delete|toggle)$", path):
        return path
    words = [w for w in re.split(r"[^a-z0-9_]+", path.lower()) if w]
    named = [t for t in tables if t in words]
    if len(named) == 1 and all(w == named[0] or w in ("add", "new", "create", "save", "t") for w in words):
        return f"/t/{named[0]}/add"
    return path


ORDER = re.compile(r"^\W*(hey elvin\W*|please\W+|can you\W+|could you\W+|will you\W+|i want you to\W+)*(make|build|create|design)\b", re.I)
ASKING = re.compile(r"^\W*((so|and|but|then|ok|okay|also|well)\W+)?(should i|can i|could i|is it|is there|does|will|what|which|who|why|when|where|how|do you|did you|are you|can you|could you|have you|tell me|show me|i forgot|remember)\b", re.I)
WHAT = "Describe an app you need. Or paste a link or message, attach a file or photo, or type out a money offer."


def route(text, upload_name=None, prev=""):
    t, prev = (text or "").strip(), (prev or "").strip()
    if upload_name:
        return {"do": "check", "kind": classify_input(t, upload_name), "text": t}
    if not t:
        return {"do": "ask", "reply": WHAT}
    if prev and len(t) < 60 and not URL.search(t):
        if (is_offer(prev) or PITCH.search(prev)) and re.search(r"\d", t):
            t = prev + ". " + (f"after {t} years" if re.fullmatch(r"\d{1,2}", t) else t)
        elif re.search(r"\b(app|make|build|create|tool|tracker)\b", t, re.I):
            return {"do": "make", "text": prev}
        elif JUDGE.search(t) and not POINTING.fullmatch(prev):
            return {"do": "check", "kind": classify_input(prev, None), "text": prev}
    head = MAIL_HEAD.search(t)
    if len(t) < 120 and re.match(r"\W*(an?|one|our|my)\s[^.?!]{0,40}\b" + THING + r"\b", t, re.I) and not (head or URL.search(t) or SUSPECT.search(t) or JUDGE.search(t) or amounts(t)):
        return {"do": "make", "text": t, **({} if t.lower().startswith(("a ", "an ")) else {"talk": True})}
    if MAKE.search(t) and not head and (len(t) < 600 or MAKE.match(t) and len(t) < 4000) and not (URL.search(t) and JUDGE.search(t)):
        return {"do": "make", "text": t, **({} if ORDER.match(t) else {"talk": True})}
    if is_offer(t) and not head:
        v, assumed, missing = parse_offer(t)
        if missing:
            return {"do": "ask", "keep": True, "text": t, "reply": "I can work out if that is a good deal. I still need " + " and ".join(missing) + "."}
        return {"do": "offer", "values": v, "assumed": assumed}
    if PITCH.search(t) and re.search(r"\b(take|buy|invest|good|worth|sign|should i|join)\b", t, re.I) and len(t) < 200 and not head and not URL.search(t) and not amounts(t):
        return {"do": "ask", "keep": True, "text": t, "reply": "I can work out if that is a good deal. Tell me how much you pay, for how many years, and how much you get back."}
    urls = URL.findall(t)
    if urls:
        words = URL.sub("", t).strip()
        # "is this safe? example.com" is a question about one link, so open just the link
        if len(urls) == 1 and len(words) < 60 and not head and (not words or JUDGE.search(words) or POINTING.search(words)):
            return {"do": "check", "kind": "url", "text": urls[0].rstrip(".,;?!)")}
        return {"do": "check", "kind": classify_input(t, None), "text": t}
    if HELLO.match(t):
        return {"do": "ask", "reply": "Hello. " + WHAT, "talk": True}
    if len(t) < 90 and JUDGE.search(t) and POINTING.search(t) and not re.search(r"\d{4}", t):
        return {"do": "ask", "reply": "Yes, I can look at it. Paste the link or the whole message here, or attach the file or photo."}
    if head or len(t) > 160 or SUSPECT.search(t) or re.search(r"\d[\d\s-]{7,}\d", t):
        return {"do": "check", "kind": classify_input(t, None), "text": t, **({"talk": True} if len(t) < 400 and not head and (ASKING.match(t) or t.endswith("?")) and not re.search(r"\d{4}", t) else {})}
    return {"do": "ask", "keep": True, "text": t, "talk": True, "reply": "I cannot chat at the moment, but I can still work. Reply “check it” if someone sent you that, or “make an app” if you want one built from it."}


FORWARD = re.compile(r"^[ \t>]*(?:-{2,}[ \t]*(?:Forwarded message|Original Message)[ \t]*-{2,}|Begin forwarded message:)[ \t]*$", re.I | re.M)


def from_mail(body, page="", subject=""):
    """A mail sent to Elvin becomes one thing to check: {kind, text, note}. The person who forwards it is never the sender under suspicion,
    so their own address is left out. note is what they wrote above a forwarded mail."""
    t = re.sub(r"<(https?://[^>\s]+)>", r" \1 ", body or "")  # a link in angle brackets would be read as a tag and lost
    hidden = [u for u in dict.fromkeys(re.findall(r"href=[\"\']?(https?://[^\"\'\s>]+)", page or "", re.I)) if u.replace("&amp;", "&") not in t]
    m = FORWARD.search(t)
    if m:
        note, inner = t[:m.start()].strip(), t[m.end():].strip()
        return {"kind": "email", "text": (inner + ("\n\n" + "\n".join(u.replace("&amp;", "&") for u in hidden[:10]) if hidden else ""))[:20000], "note": note[:600]}
    t = t.strip() or (subject or "").strip()
    r = route(t[:20000])
    if r["do"] == "check":
        return {"kind": r["kind"], "text": r["text"], "note": ""}
    return {"kind": "text", "text": t[:20000], "note": ""}
