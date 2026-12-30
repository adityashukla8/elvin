"""Elvin app kit. Every family app is one app.py written against this file, plus one SQLite file.

Standard library only. No network. The kit renders the pages, stores the rows, and talks to the
records service (the member's own documents) when the app is allowed to.
"""
import datetime as _dt
import hashlib
import html as _html
import json
import mimetypes
import os
import re
import secrets
import socket
import shutil
import sqlite3
import threading
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import openpage
except ImportError:
    openpage = None  # apps made before open pages existed

APP_DIR = os.environ.get("APP_DIR", "/home/sprite/app")
DATA_DIR = os.path.join(APP_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "app.db")
DOCS_URL = os.environ.get("DOCS_URL", "")          # http://docs-dad--hm-records.sprite.internal
CURRENCY = os.environ.get("CURRENCY", "₹")
OWNER = os.environ.get("OWNER", "family")

WEB_HOSTS = [h for h in os.environ.get("WEB_HOSTS", "").split(",") if h]   # the network policy allows the same list and nothing else
TESTING = os.environ.get("ELVIN_TEST") == "1"
FILES_DIR = os.path.join(DATA_DIR, "files")
HERE = os.path.dirname(os.path.abspath(__file__))
MAX_FILE = 12 * 1024 * 1024
VISITORS = os.environ.get("VISITORS") == "1"   # a public sample: everyone who opens it gets a private copy of its entries
_WHO, _VISIT_LOCK = threading.local(), threading.Lock()
MAX_FILES_TOTAL = 400 * 1024 * 1024

FIELD_TYPES = {"text", "number", "money", "date", "bool", "choice", "note"}


def esc(s):
    return _html.escape("" if s is None else str(s), quote=True)


def money(v):
    try:
        v = float(v or 0)
    except Exception:
        return esc(v)
    sign, v = ("-" if v < 0 else ""), abs(round(v, 2))
    whole, part = str(int(v)), (f"{v:.2f}"[-3:] if v != int(v) else "")
    if CURRENCY == "₹" and len(whole) > 3:  # 12,00,000
        whole = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", whole[:-3]) + "," + whole[-3:]
    else:
        whole = f"{int(whole):,}"
    return f"{sign}{CURRENCY}{whole}{part}"


def today():
    return _dt.date.today().isoformat()


def parse_date(s):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return _dt.datetime.strptime(s, fmt).date()
        except Exception:
            pass
    return None


def days_until(s):
    d = parse_date(s)
    return (d - _dt.date.today()).days if d else None


def visitor_db(who):
    """This visitor's own copy of the saved entries, made on their first visit and dropped two days after their last."""
    root = os.path.join(DATA_DIR, "visitors")
    home = os.path.join(root, who)
    path = os.path.join(home, "app.db")
    with _VISIT_LOCK:
        if not os.path.exists(path):
            os.makedirs(home, exist_ok=True)
            seen = sorted((os.path.getmtime(os.path.join(root, d)), d) for d in os.listdir(root) if d != who)
            for n, (at, d) in enumerate(seen):
                if at < time.time() - 2 * 86400 or n < len(seen) - 400:
                    shutil.rmtree(os.path.join(root, d), ignore_errors=True)
            a, b = sqlite3.connect(DB_PATH), sqlite3.connect(path + ".new")
            a.backup(b)
            a.close()
            b.close()
            os.replace(path + ".new", path)
        os.utime(home)
    return path


class Table:
    """A table of rows. Fields are (name, type, label[, choices])."""

    def __init__(self, app, name, fields):
        self.app, self.name = app, name
        self.fields = []
        for f in fields:
            fname, ftype, label = f[0], f[1], f[2] if len(f) > 2 else f[0].replace("_", " ").title()
            choices = f[3] if len(f) > 3 else None
            if ftype not in FIELD_TYPES:
                raise ValueError(f"bad field type {ftype}")
            self.fields.append({"name": fname, "type": ftype, "label": label, "choices": choices})
        cols = ", ".join(f'"{f["name"]}" TEXT' for f in self.fields)
        with app.db() as c:
            c.execute(f'CREATE TABLE IF NOT EXISTS "{name}" (id INTEGER PRIMARY KEY, created TEXT, {cols})')
            have = {r[1] for r in c.execute(f'PRAGMA table_info("{name}")')}
            for f in self.fields:
                if f["name"] not in have:
                    c.execute(f'ALTER TABLE "{name}" ADD COLUMN "{f["name"]}" TEXT')
        app.tables[name] = self

    def all(self, order=None, desc=False, where=None, args=()):
        q = f'SELECT * FROM "{self.name}"'
        if where:
            q += " WHERE " + where
        if order:
            q += f' ORDER BY "{order}" {"DESC" if desc else "ASC"}'
        else:
            q += " ORDER BY id DESC"
        with self.app.db() as c:
            c.row_factory = sqlite3.Row
            return [self._typed(dict(r)) for r in c.execute(q, args)]

    def get(self, rid):
        with self.app.db() as c:
            c.row_factory = sqlite3.Row
            r = c.execute(f'SELECT * FROM "{self.name}" WHERE id=?', (rid,)).fetchone()
            return self._typed(dict(r)) if r else None

    def add(self, **values):
        names = [f["name"] for f in self.fields if f["name"] in values]
        with self.app.db() as c:
            c.execute(f'INSERT INTO "{self.name}" (created{"".join(", " + chr(34) + n + chr(34) for n in names)}) VALUES (?{", ?"*len(names)})',
                      [today()] + [self._store(n, values[n]) for n in names])
            return c.execute("SELECT last_insert_rowid()").fetchone()[0]

    def update(self, rid, **values):
        names = [f["name"] for f in self.fields if f["name"] in values]
        if not names:
            return
        with self.app.db() as c:
            c.execute(f'UPDATE "{self.name}" SET {", ".join(chr(34)+n+chr(34)+"=?" for n in names)} WHERE id=?',
                      [self._store(n, values[n]) for n in names] + [rid])

    def delete(self, rid):
        with self.app.db() as c:
            c.execute(f'DELETE FROM "{self.name}" WHERE id=?', (rid,))

    def sum(self, field, where=None, args=()):
        return sum(float(r.get(field) or 0) for r in self.all(where=where, args=args))

    def count(self, where=None, args=()):
        return len(self.all(where=where, args=args))

    def field(self, name):
        return next((f for f in self.fields if f["name"] == name), None)

    def _store(self, name, v):
        f = self.field(name)
        if f and f["type"] == "bool":
            return "1" if str(v).lower() in ("1", "true", "yes", "on") else "0"
        if f and f["type"] in ("number", "money"):
            try:
                return str(float(str(v).replace(",", "").replace(CURRENCY, "").strip() or 0))
            except Exception:
                return "0"
        return "" if v is None else str(v)

    def _typed(self, row):
        for f in self.fields:
            v = row.get(f["name"])
            if f["type"] in ("number", "money"):
                try:
                    row[f["name"]] = float(v or 0)
                except Exception:
                    row[f["name"]] = 0.0
            elif f["type"] == "bool":
                row[f["name"]] = v == "1"
        return row


class Docs:
    """The member's own documents, through the records service. Empty if the app has no access."""

    def __init__(self):
        self.url = DOCS_URL

    def _get(self, path):
        if not self.url:
            return None
        try:
            with urllib.request.urlopen(self.url + path, timeout=60) as r:
                return json.loads(r.read())
        except Exception:
            return None

    def list(self):
        d = self._get("/list")
        return (d or {}).get("files", [])

    def text(self, file_id):
        d = self._get(f"/text/{file_id}")
        return (d or {}).get("text", "")


class _SameHosts(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _web_check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SameHosts)
_CACHE = {}
_LANES, _LANES_LOCK = {}, threading.Lock()  # a page can want forty pictures at once, and most sites refuse that, so each site gets three requests at a time
WEB_WAIT = 40  # seconds. Nobody waits longer than this for a page


def _web_check(url):
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or (u.hostname or "") not in WEB_HOSTS or u.port not in (None, 443):
        raise ValueError(f"This app is not allowed to reach {u.hostname or url[:60]}. It may reach: {', '.join(WEB_HOSTS) or 'nothing'}.")


_WIKI_SIZES = (120, 250, 330, 500, 960, 1280, 1920, 3840)  # the only widths Wikimedia serves to programs, and it refuses full-size originals


def wiki_picture(url):
    """The same Wikimedia picture at a width it is willing to serve."""
    m = re.match(r"(https://(?:upload|thumb)\.wikimedia\.org/wikipedia/[\w-]+)/(thumb/)?([0-9a-f]/[0-9a-f]{2})/([^/?#]+)(?:/([^/?#]*?)(\d+)px-([^/?#]+))?(?:[?#].*)?$", url)
    if not m or bool(m.group(2)) != bool(m.group(6)):
        return url
    base, _, folder, name, lead, width, tail = m.groups()
    if width:
        size = next((w for w in _WIKI_SIZES if w >= int(width)), _WIKI_SIZES[-1])
        return f"{base}/thumb/{folder}/{name}/{lead}{size}px-{tail}"
    ext = name.rsplit(".", 1)[-1].lower()
    if ext not in ("jpg", "jpeg", "png", "gif", "webp", "svg", "tif", "tiff"):
        return url
    lead, end = ("lossy-page1-", ".jpg") if ext in ("tif", "tiff") else ("", ".png" if ext == "svg" else "")
    return f"{base}/thumb/{folder}/{name}/{lead}960px-{name}{end}"


def _lane(host):
    with _LANES_LOCK:
        return _LANES.setdefault(host, threading.Semaphore(3))


def _kept(url):
    return os.path.join(DATA_DIR, "pictures", hashlib.sha256(url.encode()).hexdigest()[:32])


def _keep_picture(url, data, ctype):
    """Pictures stay on this app's own disk, so a second visit is quick and the site is asked once."""
    try:
        d = os.path.dirname(_kept(url))
        os.makedirs(d, exist_ok=True)
        old = sorted((os.path.join(d, f) for f in os.listdir(d)), key=os.path.getmtime)
        for f in old[:max(0, len(old) - 400)]:
            os.remove(f)
        tmp = _kept(url) + "." + secrets.token_hex(4)
        with open(tmp, "wb") as f:
            f.write(ctype.split(";")[0].strip()[:60].encode() + b"\n" + data)
        os.replace(tmp, _kept(url))
    except OSError:
        pass


def _findable(url):
    """In the test, AI answers are made-up words like "Sample 1". No picture has that name, so a Wikimedia search for one looks for a lighthouse."""
    if not re.match(r"https://[\w.-]+\.(?:wikimedia|wikipedia|wikidata)\.org/", url):
        return url
    made_up = lambda m: m.group(1) + "lighthouse" if re.search(r"\bSample (\d|text)|This is a test answer", urllib.parse.unquote_plus(m.group(2))) else m.group(0)
    return re.sub(r"([?&](?:gsrsearch|srsearch|gpssearch|search)=)([^&#]*)", made_up, url)


def web_fetch(url):
    """GET one allowed address. Returns (bytes, content type). Small answers are kept for five minutes."""
    if TESTING:
        url = _findable(str(url))
    url = wiki_picture(re.sub(r"^http://", "https://", str(url)))
    url = urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]|")
    _web_check(url)
    hit = _CACHE.get(url)
    if hit and hit[0] > time.time():
        return hit[1], hit[2]
    try:
        with open(_kept(url), "rb") as f:
            kind, _, data = f.read().partition(b"\n")
        return data, kind.decode()
    except OSError:
        pass
    host = urllib.parse.urlparse(url).hostname
    with _lane(host):
        data, ctype = _ask_site(url, host, hit)
    if len(data) > MAX_FILE:
        raise ValueError("That file is too large.")
    if ctype.startswith("image/"):
        _keep_picture(url, data, ctype)
    elif len(data) < 600_000:
        if len(_CACHE) > 150:
            _CACHE.clear()
        _CACHE[url] = (time.time() + 300, data, ctype)
    return data, ctype


def _ask_site(url, host, hit):
    why, began = "", time.time()
    for turn in range(5):
        again, pause = turn < 4, 1.5
        req = urllib.request.Request(url, headers={"user-agent": "family-app-kit/1.0", "accept": "*/*"})
        try:
            with _OPENER.open(req, timeout=WEB_WAIT) as r:
                data, ctype = r.read(MAX_FILE + 1), r.headers.get("content-type", "application/octet-stream")
            return data, ctype
        except urllib.error.HTTPError as e:
            why = f"{host} answered {e.code}."
            if TESTING:  # the site's own words help the builder mend the request
                why += " " + re.sub(r"(?s)<(style|script|head).*?</\1>|<[^>]*>|\s+", " ", f"{e.reason} " + e.read(4000).decode("utf-8", "replace")).strip()[:300]
            if e.code == 429:  # too many requests: wait as long as the site says, then longer each time
                said = e.headers.get("retry-after", "")
                pause = max(int(said) if said.isdigit() else 0, 2 ** turn)
                wide = re.search(r"wikimedia\.org/.*/(?:[\w-]*?)(\d+)px-", url)
                less = [w for w in _WIKI_SIZES if wide and 330 <= w < int(wide.group(1))]
                if less:  # a smaller copy is usually ready at once, where a large one has to be made
                    url, pause = url[:wide.start(1)] + str(less[-1]) + url[wide.end(1):], 0.5
            else:
                again = turn < 1 and e.code in (502, 503)
        except socket.timeout:
            why, again = f"{host} did not answer within {WEB_WAIT} seconds.", False
        except (urllib.error.URLError, OSError) as e:
            slow = isinstance(getattr(e, "reason", None), socket.timeout)
            why, again = (f"{host} did not answer within {WEB_WAIT} seconds." if slow else f"{host} could not be reached."), turn < 1 and not slow
        if not again or time.time() - began + pause > WEB_WAIT:
            break
        time.sleep(pause)
    if hit:  # an older answer is better than none
        return hit[1], hit[2]
    raise ValueError(why)


def web_text(url):
    return web_fetch(url)[0].decode("utf-8", "replace")


def web_json(url):
    return json.loads(web_fetch(url)[0])


def wiki(titles, lang="en"):
    """Looks articles up by title: {title: {title, text, image} or None when there is no such article}."""
    if not re.fullmatch(r"[a-z-]{2,12}", lang):
        raise ValueError("That is not a language code.")
    out = {t: {"title": t, "text": "Sample text", "image": None} for t in titles if TESTING and t.startswith("Sample")}
    ask = [t for t in dict.fromkeys(titles) if t and t not in out and "|" not in t]
    for i in range(0, len(ask), 20):
        part = ask[i:i + 20]
        q = web_json(f"https://{lang}.wikipedia.org/w/api.php?action=query&format=json&formatversion=2&redirects=1&prop=pageimages|extracts&exintro=1&explaintext=1&exlimit=20&exchars=700&piprop=thumbnail&pithumbsize=960&pilimit=50&titles=" + urllib.parse.quote("|".join(part), safe="")).get("query", {})
        via = {r["from"]: r["to"] for r in q.get("normalized", []) + q.get("redirects", [])}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for t in part:
            n, hops = t, 0
            while n in via and hops < 4:
                n, hops = via[n], hops + 1
            p = pages.get(n)
            out[t] = {"title": p["title"], "text": p.get("extract", ""), "image": (p.get("thumbnail") or {}).get("source")} if p and not p.get("missing") else None
    return out


def _sample(shape, tools, n=1):
    """A made-up answer in the shape the app asked for, used only while the app is being tested."""
    if isinstance(shape, dict):
        return {k: _sample(v, tools, n) for k, v in shape.items()}
    if isinstance(shape, list):
        return [_sample(shape[0], tools, i) for i in range(1, 7)]
    name = shape.split(":")[0].split()[0].lower()
    if name in tools:
        return tools[name]
    if name == "one":
        return shape.split(":", 1)[-1].split("|")[0].strip()
    return {"number": n, "yes/no": True, "@drawing": ["sun", "tree", "boat", "house", "cat", "rocket"][n % 6], "@sky": "morning", "@ground": "hills", "@colour": "sun"}.get(name, f"Sample {n}")


LOOKS = {  # accent, deep accent, wash, sky top
    "pine": ("#0e6450", "#094a3b", "#e0f1eb", "#bfe3d6"), "sky": ("#1a5f8a", "#12466a", "#e1f0f8", "#b5dcf0"),
    "clay": ("#a8442a", "#83321d", "#fbeae3", "#f8cfbd"), "gold": ("#8a5a00", "#694400", "#fdf1d6", "#fbdc98"),
    "rose": ("#a83253", "#82233e", "#fbe7ec", "#f8c9d4"), "slate": ("#3d5560", "#2a3e47", "#e8eef0", "#c8d6db"),
}
ICONS = {
    "list": "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
    "bill": "M6 3h12v18l-3-2-3 2-3-2-3 2V3ZM9 8h6M9 12h6",
    "pill": "m10.500 20.500 10-10a4.950 4.950 0 0 0-7-7l-10 10a4.950 4.950 0 0 0 7 7ZM8.500 8.500l7 7",
    "shield": "M12 3 4 6v6c0 5 3.500 8 8 9 4.500-1 8-4 8-9V6l-8-3Zm-3 9 2 2 4-4",
    "phone": "M5 4h4l2 5-2.500 1.500a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2Z",
    "home": "m3 11 9-8 9 8M5 9.500V21h14V9.500M10 21v-6h4v6",
    "cart": "M3 4h2l2.500 11h10L20 7H6M9 20h.01M17 20h.01",
    "heart": "M12 20S4 15 4 9a4 4 0 0 1 8-1 4 4 0 0 1 8 1c0 6-8 11-8 11Z",
    "calendar": "M4 6h16v15H4V6Zm0 5h16M8 3v4M16 3v4",
    "book": "M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3V4Zm0 13a3 3 0 0 1 3-3h11",
    "car": "M4 16v-4l2-5h12l2 5v4H4Zm0 0v3M20 16v3M4 12h16M8 16h.01M16 16h.01",
    "plant": "M12 21v-9M12 12c0-4-3-6-7-6 0 4 3 6 7 6ZM12 9c0-3 2-5 6-5 0 4-2 5-6 5",
    "money": "M3 6h18v12H3V6Zm9 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM6 9h.01M18 15h.01",
    "food": "M7 3v7a2 2 0 0 0 2 2v9M5 3v5M9 3v5M17 21v-7h-3c0-6 1-11 3-11v18",
    "people": "M9 11a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7Zm-6 9c0-4 2-6 6-6s6 2 6 6M16 4a3.500 3.500 0 0 1 0 7M18 14c2 .500 3 2.500 3 6",
    "star": "m12 3 2.700 5.700 6.300.800-4.600 4.300 1.200 6.200-5.600-3-5.600 3 1.200-6.200L3 9.500l6.300-.800L12 3Z",
}


def icon(name, size=24):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true"><path d="{ICONS.get(name, ICONS["list"])}"/></svg>')


def nice_date(s):
    """2027-01-05 becomes 5 Jan, with the year when it is not this year."""
    d = parse_date(s)
    if not d:
        return "" if s is None else str(s)
    return f"{d.day} {d:%b}" + ("" if d.year == _dt.date.today().year else f" {d.year}")


def due_words(s):
    """(words, level) for a due date. level is late, soon or later."""
    n = days_until(s)
    if n is None:
        return "", "later"
    if n < 0:
        return ("1 day late" if n == -1 else f"{-n} days late"), "late"
    if n == 0:
        return "Today", "soon"
    if n == 1:
        return "Tomorrow", "soon"
    return (f"In {n} days", "soon" if n <= 3 else "later") if n <= 14 else (nice_date(s), "later")


def _label(name):
    return name.replace("_", " ").capitalize()


class Ctx:
    """What a page handler gets: the request, the tables, and the HTML helpers."""

    def __init__(self, app, method, path, query, form, base=""):
        self.app, self.method, self.path, self.query, self.posted = app, method, path, query, form
        self.base = base
        self.currency = CURRENCY
        self.docs = app.docs
        self.today = today()
        self.message = query.get("msg", [""])[0]

    # ---- words ----------------------------------------------------------
    def heading(self, text, sub=None):
        return f'<div class="head"><h2>{esc(text)}</h2>' + (f'<p>{esc(sub)}</p>' if sub else "") + "</div>"

    def text(self, s):
        return f'<p class="say">{esc(s)}</p>'

    def notice(self, s, kind="info"):
        return f'<div class="notice {esc(kind)}">{esc(s)}</div>'

    # ---- numbers --------------------------------------------------------
    def hero(self, label, value, sub=None, part=None, whole=None):
        """The one number the member opens the app for. part and whole draw a progress bar under it."""
        bar = self._bar(part, whole) if whole else ""
        return f'<section class="hero"><p class="hero-l">{esc(label)}</p><p class="hero-v">{esc(value)}</p>{bar}' + (f'<p class="hero-s">{esc(sub)}</p>' if sub else "") + "</section>"

    def _bar(self, part, whole):
        try:
            pc = max(0, min(100, round(100 * float(part or 0) / float(whole))))
        except Exception:
            pc = 0
        return f'<div class="bar" role="img" aria-label="{pc} percent"><i style="width:{pc}%"></i></div>'

    def stat(self, label, value):
        return f'<div class="stat"><dt>{esc(label)}</dt><dd>{esc(value)}</dd></div>'

    def stats(self, pairs):
        return '<dl class="stats">' + "".join(self.stat(l, v) for l, v in pairs) + "</dl>"

    def progress(self, label, part, whole, sub=None):
        return f'<section class="card prog"><h3>{esc(label)}</h3>{self._bar(part, whole)}' + (f"<p>{esc(sub)}</p>" if sub else "") + "</section>"

    def bars(self, title, pairs, as_money=False):
        """A small bar chart. pairs: (label, number), largest first."""
        pairs = [(l, float(v or 0)) for l, v in pairs]
        if not any(v for _, v in pairs):
            return ""
        top = max(v for _, v in pairs) or 1
        rows = "".join(f'<li><span>{esc(l)}</span><b>{money(v) if as_money else f"{v:g}"}</b><i style="width:{max(1, round(100 * v / top))}%"></i></li>'
                       for l, v in sorted(pairs, key=lambda x: -x[1])[:8] if v > 0)
        return f'<section class="card"><h3>{esc(title)}</h3><ul class="bars">{rows}</ul></section>'

    # ---- rows -----------------------------------------------------------
    def _show(self, v, f):
        kind = f["type"] if f else None
        if kind == "money":
            return money(v)
        if kind == "bool":
            return "Yes" if v else "No"
        if kind == "date":
            return esc(nice_date(v))
        return esc(int(v) if isinstance(v, float) and v == int(v) else v)

    def _post(self, table, verb, rid, inner, cls, label, extra="", ask=""):
        conf = f' data-ask="{esc(ask)}"' if ask else ""
        return (f'<form method="post" action="{esc(self.base)}/t/{esc(table.name)}/{verb}"{conf}><input type="hidden" name="id" value="{int(rid)}">'
                f'<input type="hidden" name="_next" value="{esc(self.path)}">{extra}<button class="{cls}" type="submit" aria-label="{esc(label)}">{inner}</button></form>')

    def list(self, rows, title, table=None, sub=None, amount=None, due=None, done=None, empty="Nothing here yet.", empty_sub="Add the first one and it will show up here."):
        """Rows the member can tap. title, amount, due and done are field names, sub is a field name or a list of them.
        done: a bool field (stays ticked) or a date field (ticked for today only, so it starts fresh every morning)."""
        if not rows:
            return f'<section class="empty"><span class="tile">{icon(self.app.icon, 30)}</span><h3>{esc(empty)}</h3><p>{esc(empty_sub)}</p><button type="button" class="btn primary" data-open hidden>Add one</button></section>'
        subs = [sub] if isinstance(sub, str) else list(sub or [])
        df = table.field(done) if table and done else None
        daily = bool(df and df["type"] == "date")

        def ticked(r):
            return (r.get(done) == today()) if daily else bool(r.get(done)) if done else False

        def item(r):
            on, name = ticked(r), str(r.get(title) or "Untitled")
            tick = ""
            if df:
                tick = self._post(table, "toggle", r["id"], '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.500" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 13 4.500 4.500L19 7"/></svg>',
                                  "tick on" if on else "tick", f"{'Untick' if on else 'Tick'} {name}", f'<input type="hidden" name="field" value="{esc(done)}">')
            line = ", ".join(x for x in (self._show(r.get(c), table.field(c) if table else None) for c in subs if r.get(c) not in (None, "")) if x)
            words, lvl = due_words(r.get(due)) if due else ("", "")
            right = (f'<b>{money(r.get(amount))}</b>' if amount else "") + (f'<span class="due {"later" if on else lvl}">{esc(nice_date(r.get(due)) if on else words)}</span>' if words else "")
            body = f'<span class="what"><strong>{esc(name)}</strong>' + (f"<small>{line}</small>" if line else "") + f'</span><span class="right">{right}</span>'
            if table:
                body = f'<a href="{esc(self.base)}/t/{esc(table.name)}/edit?id={r["id"]}" aria-label="Open {esc(name)}">{body}</a>'
            else:
                body = f'<span class="flat">{body}</span>'
            return f'<li class="{"off" if on else ""}">{tick}{body}</li>'

        find = '<input class="find" type="search" data-find aria-label="Search this list" placeholder="Search" hidden>' if len(rows) > 8 else ""
        todo, over = ([r for r in rows if not ticked(r)], [r for r in rows if ticked(r)]) if done and not daily else (rows, [])
        out = find + (f'<ul class="rows">{"".join(item(r) for r in todo)}</ul>' if todo else '<p class="alldone">All done.</p>')
        if over:
            out += f'<details class="over"><summary>{esc(df["label"] if df else "Done")} ({len(over)})</summary><ul class="rows">{"".join(item(r) for r in over)}</ul></details>'
        return f'<section class="listing">{out}</section>'

    def table(self, rows, columns, table=None, actions=True):
        """A plain grid, for when several numbers must be compared. On a phone each row becomes a small card."""
        cols = [(c, _label(c)) if isinstance(c, str) else c for c in columns]
        if not rows:
            return self.list([], None)
        fs = {c: (table.field(c) if table else None) for c, _ in cols}
        num = {c for c, f in fs.items() if f and f["type"] in ("money", "number")}
        h = ['<section class="card tablewrap"><table><thead><tr>'] + [f'<th{" class=num" if c in num else ""}>{esc(l)}</th>' for c, l in cols] + (["<th><span class=sr>Change</span></th>"] if table and actions else []) + ["</tr></thead><tbody>"]
        for r in rows:
            h.append("<tr>" + "".join(f'<td data-l="{esc(l)}"{" class=num" if c in num else ""}>{self._show(r.get(c), fs[c])}</td>' for c, l in cols))
            if table and actions:
                h.append(f'<td class="act"><a href="{esc(self.base)}/t/{esc(table.name)}/edit?id={r["id"]}">Edit</a></td>')
            h.append("</tr>")
        return "".join(h) + "</tbody></table></section>"

    # ---- input ----------------------------------------------------------
    def form(self, table, fields=None, submit="Add", values=None, action=None, voice=True, _edit=None):
        """A form that adds a row. The page shows it as one button that opens a panel."""
        values = values or {}
        names = fields or [f["name"] for f in table.fields]
        action = action or f"{self.base}/t/{table.name}/{'update' if _edit else 'add'}"
        h = [f'<form method="post" action="{esc(action)}" class="form" data-voice="{1 if voice else 0}">', f'<input type="hidden" name="_next" value="{esc("/" if _edit else self.path)}">']
        if _edit:
            h.append(f'<input type="hidden" name="id" value="{int(_edit)}">')
        if voice:
            h.append('<div class="voicebar" hidden><button type="button" class="btn mic" data-mic>'
                     '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5M8 22h8"/></svg><span>Speak it</span></button><span class="voicehint" data-voicehint aria-live="polite">Say it all in one sentence.</span></div>')
        for i, n in enumerate(names):
            f = table.field(n)
            if not f:
                continue
            fid, v = f"f_{table.name}_{n}", values.get(n, "")
            lab, common = f'<label for="{fid}">{esc(f["label"])}</label>', f'id="{fid}" name="{esc(n)}" data-label="{esc(f["label"])}"'
            if f["type"] == "choice" and 1 < len(f["choices"] or []) <= 5:
                cs = f["choices"]
                chips = "".join(f'<label><input type="radio" name="{esc(n)}" value="{esc(c)}" {"checked" if c == (v or cs[0]) else ""}><span>{esc(c)}</span></label>' for c in cs)
                h.append(f'<fieldset class="field chips" data-label="{esc(f["label"])}" data-name="{esc(n)}" data-type="choice"><legend>{esc(f["label"])}</legend><div>{chips}</div></fieldset>')
            elif f["type"] == "choice":
                opts = "".join(f'<option value="{esc(c)}" {"selected" if c == v else ""}>{esc(c)}</option>' for c in (f["choices"] or []))
                h.append(f'<div class="field">{lab}<select {common}>{opts}</select></div>')
            elif f["type"] == "bool":
                h.append(f'<div class="field check"><input type="hidden" name="_bools" value="{esc(n)}"><input type="checkbox" {common} value="1" {"checked" if v else ""}>{lab}</div>')
            elif f["type"] == "note":
                h.append(f'<div class="field">{lab}<textarea {common} rows="3">{esc(v)}</textarea></div>')
            else:
                itype = {"number": "number", "money": "number", "date": "date"}.get(f["type"], "text")
                extra = ' step="any" inputmode="decimal"' if itype == "number" else ""
                if itype == "number" and isinstance(v, float) and v == int(v):
                    v = int(v)
                if f["type"] == "date" and not v and not _edit:
                    v = today()
                need = " required" if i == 0 and f["type"] == "text" else ""
                box = f'<input type="{itype}"{extra} {common} data-type="{f["type"]}" value="{esc(v)}"{need} autocomplete="off">'
                h.append(f'<div class="field">{lab}' + (f'<span class="cash"><i>{esc(CURRENCY)}</i>{box}</span>' if f["type"] == "money" else box) + "</div>")
        h.append(f'<button type="submit" class="btn primary">{esc(submit)}</button></form>')
        inner = "".join(h)
        return inner if _edit else f'<section class="card sheet" data-sheet="{esc(submit)}"><h3>{esc(submit)}</h3>{inner}</section>'

    def button(self, text, path, **values):
        """A button that posts to one of your own POST pages."""
        hid = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in values.items())
        return f'<form method="post" action="{esc(self.base + path)}">{hid}<button class="btn" type="submit">{esc(text)}</button></form>'

    def link(self, text, href):
        return f'<a class="btn" href="{esc(self.base + href if href.startswith("/") else href)}">{esc(text)}</a>'

    def section(self, *parts):
        return '<section class="card">' + "".join(parts) + "</section>"

    def page(self, *parts, title=None):
        return self.app.render(title or self.app.title, "".join(parts), self)

    def redirect(self, to="/", msg=None):
        if to.startswith("/"):
            to = self.base + to
        if msg:
            to += ("&" if "?" in to else "?") + "msg=" + urllib.parse.quote(msg)
        return ("redirect", to)


CSS = """
@font-face{font-family:"Fraunces";src:url(/static/fonts/fraunces-latin.woff2) format("woff2");font-weight:400 700;font-display:swap}
@font-face{font-family:"Fraunces";src:url(/static/fonts/fraunces-latin-ext.woff2) format("woff2");font-weight:400 700;font-display:swap;unicode-range:U+0100-02BA,U+20A0-20AB,U+20AD-20C0}
@font-face{font-family:"Onest";src:url(/static/fonts/onest-latin.woff2) format("woff2");font-weight:400 700;font-display:swap}
@font-face{font-family:"Onest";src:url(/static/fonts/onest-latin-ext.woff2) format("woff2");font-weight:400 700;font-display:swap;unicode-range:U+0100-02BA,U+20A0-20AB,U+20AD-20C0}
:root{--display:"Fraunces",ui-serif,Georgia,serif;--body:"Onest",ui-sans-serif,system-ui,sans-serif;--ink:#14302b;--soft:#4c635d;--line:#dbe5e1;--paper:#fff;--ground:#f6f9f8;
--late:#a3231b;--late-bg:#fff0ed;--soon:#7c4a00;--soon-bg:#fff3d3;--ok:#1d6344;--ok-bg:#e6f6ed;--r:22px;--lift:0 1px 2px rgb(10 48 41/.05),0 14px 30px -22px rgb(10 48 41/.35)}
*{box-sizing:border-box}html,body{overflow-x:clip}body{margin:0;font:400 17px/1.5 var(--body);background:var(--ground);color:var(--ink);-webkit-text-size-adjust:100%}
h1,h2,h3{font-family:var(--display);font-weight:500;line-height:1.12;margin:0;text-wrap:balance;overflow-wrap:break-word;min-width:0}p{margin:0}
:focus-visible{outline:3px solid var(--p);outline-offset:3px}[hidden]{display:none!important}.sr{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.top{background:linear-gradient(180deg,var(--sky),var(--ground));padding:16px 20px 88px}.top-in,main,footer{max-width:760px;margin-inline:auto}
.back{color:var(--ink);text-decoration:none;font-weight:500;display:inline-flex;align-items:center;gap:6px;min-height:44px}.back:hover{text-decoration:underline}.nav{display:flex;justify-content:space-between;align-items:center}.who{font-size:15px;font-weight:600;background:var(--paper);border-radius:99px;padding:4px 14px}
.name{display:flex;gap:18px;align-items:center;margin-top:18px}.tile{flex:none;width:64px;height:64px;border-radius:20px;background:var(--p);color:var(--paper);display:grid;place-items:center;border:2px solid var(--ink)}
h1{font-size:clamp(32px,7vw,46px)}.name p{color:var(--soft);margin-top:6px}
main{max-width:800px;padding:0 20px 120px;margin-top:-56px;display:grid;gap:20px;grid-template-columns:minmax(0,1fr)}main>.head:first-child,main>.say:first-child{margin-top:12px}
.head{margin-top:14px}.head h2{font-size:27px}.head p{color:var(--soft);margin-top:4px}.say{color:var(--soft)}h3{font-size:22px}
.card,.hero,.listing .rows,.empty{background:var(--paper);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--lift)}.card{padding:22px}.card h3{margin-bottom:14px}
.hero{background:var(--p);border-color:var(--p-deep);color:var(--paper);padding:26px 28px}.hero-l{font-size:17px}.hero-v{font:500 clamp(44px,12vw,68px)/1.05 var(--display);font-variant-numeric:tabular-nums lining-nums;margin-top:4px;overflow-wrap:anywhere}.hero-s{margin-top:12px}
.bar{height:12px;border-radius:99px;background:var(--wash);margin-top:16px;overflow:hidden}.bar i{display:block;height:100%;border-radius:99px;background:var(--p)}.hero .bar{background:rgb(255 255 255/.25)}.hero .bar i{background:var(--paper)}.prog p{margin-top:12px;color:var(--soft)}
.stats{margin:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));background:var(--paper);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--lift);overflow:clip}.stat{padding:18px 22px;box-shadow:-1px -1px 0 var(--line)}.stat dt{color:var(--soft);font-size:15px}.stat dd{margin:2px 0 0;font:500 28px/1.2 var(--display);font-variant-numeric:tabular-nums lining-nums;overflow-wrap:anywhere}
.rows{list-style:none;margin:0;padding:0;overflow:clip}.rows li{display:flex;align-items:center;padding-left:18px}.rows li+li{border-top:1px solid var(--line)}.rows li:has(a:hover){background:var(--wash)}
.rows a,.flat{flex:1;min-width:0;display:flex;align-items:center;gap:14px;padding:16px 20px 16px 0;color:inherit;text-decoration:none;min-height:72px}.rows form{margin-right:14px;display:flex}.what{flex:1;min-width:0;display:grid}.what strong{font-weight:600;overflow-wrap:anywhere}.what small{font-size:15px;color:var(--soft);overflow-wrap:anywhere}
.right{display:grid;justify-items:end;gap:4px;font-variant-numeric:tabular-nums;text-align:right}.right b{font-weight:600}.due{font-size:14px;font-weight:600;border-radius:99px;padding:2px 10px;background:var(--ground);color:var(--soft);white-space:nowrap}.due.late{background:var(--late-bg);color:var(--late)}.due.soon{background:var(--soon-bg);color:var(--soon)}
.tick{width:44px;height:44px;border:0;background:none;padding:6px;cursor:pointer;color:transparent;display:grid;place-items:center}.tick svg{width:32px;height:32px;padding:5px;border:2px solid var(--p);border-radius:50%}.tick:hover svg{background:var(--wash);color:var(--p)}.tick.on svg{background:var(--p);color:var(--paper)}.off .what strong{text-decoration:line-through;color:var(--soft)}
.listing{display:grid;gap:14px}.over summary{cursor:pointer;font-weight:600;padding:12px 4px;min-height:44px}.alldone{font:500 24px var(--display);padding:26px;text-align:center;background:var(--ok-bg);color:var(--ok);border-radius:var(--r)}
.empty{padding:40px 24px;display:grid;justify-items:center;gap:10px;text-align:center}.empty .tile{background:var(--wash);color:var(--p);border:0}.empty h3{margin-top:8px}.empty p{color:var(--soft);max-width:34ch}.empty .btn{margin-top:10px}
.bars{list-style:none;margin:0;padding:0;display:grid;gap:14px}.bars li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px}.bars b{font-weight:600;font-variant-numeric:tabular-nums}.bars i{grid-column:1/-1;height:10px;border-radius:99px;background:var(--p)}
table{width:100%;border-collapse:collapse}th{text-align:left;color:var(--soft);font-weight:500;font-size:15px;padding:0 10px 10px 0}td{padding:13px 10px 13px 0;border-top:1px solid var(--line);vertical-align:top}.num{text-align:right;font-variant-numeric:tabular-nums}.act{text-align:right}.act a{color:var(--p);font-weight:600;padding:8px 0 8px 8px}
.btn{font:600 17px var(--body);cursor:pointer;border-radius:99px;padding:12px 22px;min-height:50px;border:1px solid var(--line);background:var(--paper);color:var(--ink);text-decoration:none;display:inline-flex;align-items:center;justify-content:center;gap:8px;transition:background-color .15s,transform .15s}.btn:hover{border-color:var(--p)}.btn:active{transform:translateY(1px)}.btn.primary{background:var(--p);border-color:var(--p);color:var(--paper)}.btn.primary:hover{background:var(--p-deep)}.btn.remove{color:var(--late);width:100%}.btn.remove:hover{border-color:var(--late)}
.form{display:grid;gap:18px}.form .primary{width:100%;margin-top:4px}.field label,.field legend{display:block;font-weight:600;font-size:16px;margin-bottom:7px;padding:0}.field input:not([type=checkbox],[type=radio]),.field select,.field textarea,.find{width:100%;font:inherit;color:inherit;padding:12px 16px;border:1px solid #8ba39c;border-radius:14px;background:var(--paper);min-height:52px}.cash{position:relative;display:block}.cash i{position:absolute;left:16px;top:13px;font-style:normal;color:var(--soft)}.cash input{padding-left:38px!important}
.field.check{display:flex;align-items:center;gap:12px;min-height:44px}.field.check label{margin:0}.field.check input{width:26px;height:26px;accent-color:var(--p)}fieldset{border:0;margin:0;padding:0;min-width:0}.chips div{display:flex;flex-wrap:wrap;gap:8px}.chips label{margin:0;font-weight:500;position:relative}.chips input{position:absolute;opacity:0;inset:0}.chips span{display:block;border:1px solid #8ba39c;border-radius:99px;padding:9px 18px;min-height:44px;cursor:pointer}.chips input:checked+span{background:var(--p);border-color:var(--p);color:var(--paper)}.chips input:focus-visible+span{outline:3px solid var(--p);outline-offset:3px}
.voicebar{display:flex;align-items:center;gap:14px;flex-wrap:wrap;background:var(--wash);border-radius:18px;padding:12px}.mic.on{background:var(--late);border-color:var(--late);color:var(--paper)}.voicehint{font-size:15px;color:var(--soft);flex:1;min-width:150px}
.notice{border-radius:16px;padding:14px 18px;background:var(--wash)}.notice.ok{background:var(--ok-bg);color:var(--ok);font-weight:600}.notice.warn{background:var(--soon-bg);color:var(--soon)}.notice.err{background:var(--late-bg);color:var(--late)}
.addbar{position:fixed;inset:auto 0 0;display:flex;justify-content:center;gap:10px;padding:14px 20px calc(14px + env(safe-area-inset-bottom));background:linear-gradient(transparent,var(--ground) 45%);pointer-events:none;z-index:5}.addbar .btn{pointer-events:auto;min-width:min(100%,260px);min-height:56px;box-shadow:var(--lift)}
dialog{border:0;border-radius:26px;padding:26px;width:min(520px,calc(100% - 24px));max-height:calc(100dvh - 24px);overflow:auto;color:inherit;background:var(--paper)}dialog::backdrop{background:rgb(12 42 37/.55)}.dtop{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:18px}.dtop h3{font-size:28px;margin:0}
footer{color:var(--soft);font-size:15px;text-align:center;padding:0 20px 110px}
@media(max-width:560px){table,tbody,tr,td{display:block}thead{display:none}tr{padding:12px 0;border-top:1px solid var(--line)}tr:first-child{border:0;padding-top:0}td,.num{border:0;padding:4px 0;display:flex;justify-content:space-between;gap:16px;text-align:right}td::before{content:attr(data-l);color:var(--soft);text-align:left}td.act::before{content:none}td.act{justify-content:flex-end}dialog{margin-bottom:12px}.hero{padding:22px}.name{align-items:flex-start}.tile{width:56px;height:56px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
"""

JS = """
(function(){
  var main=document.querySelector('main'), first=null, bar=document.createElement('div'); bar.className='addbar';
  document.querySelectorAll('.sheet').forEach(function(sh){
    var d=document.createElement('dialog'), top=document.createElement('div'), x=document.createElement('button'), b=document.createElement('button'), h=sh.querySelector('h3');
    d.setAttribute('aria-label',sh.dataset.sheet); top.className='dtop'; x.type=b.type='button'; x.className='btn'; x.textContent='Close'; b.className='btn primary'; b.textContent=sh.dataset.sheet;
    top.append(h,x); d.append(top,sh.querySelector('form')); document.body.append(d); sh.remove(); bar.append(b); first=first||b;
    b.onclick=function(){ d.showModal(); }; x.onclick=function(){ d.close(); }; d.onclick=function(e){ if(e.target===d) d.close(); };
  });
  if(first && !document.querySelector('.empty [data-open]')) document.body.append(bar);
  document.querySelectorAll('[data-open]').forEach(function(b){ if(first){ b.hidden=false; b.textContent=first.textContent; b.onclick=function(){ first.click(); }; } });
  document.querySelectorAll('[data-ask]').forEach(function(f){ f.addEventListener('submit',function(e){ if(!confirm(f.dataset.ask)) e.preventDefault(); }); });
  document.querySelectorAll('[data-find]').forEach(function(i){ i.hidden=false; i.oninput=function(){ var q=i.value.toLowerCase(); i.parentNode.querySelectorAll('.rows li').forEach(function(li){ li.hidden=li.textContent.toLowerCase().indexOf(q)<0; }); }; });
  if(location.search.indexOf('msg=')>0) history.replaceState(null,'',location.pathname);
  if(!navigator.mediaDevices||!window.MediaRecorder) return;
  document.querySelectorAll('form[data-voice="1"]').forEach(function(form){
    var btn=form.querySelector('[data-mic]'), hint=form.querySelector('[data-voicehint]'); if(!btn) return; btn.parentNode.hidden=false;
    var word=btn.querySelector('span'), rec=null, chunks=[];
    btn.addEventListener('click', async function(){
      if(rec && rec.state==='recording'){ rec.stop(); return; }
      try{ var stream=await navigator.mediaDevices.getUserMedia({audio:true}); }catch(e){ hint.textContent='The microphone is not allowed. Type instead.'; return; }
      chunks=[]; rec=new MediaRecorder(stream); rec.ondataavailable=function(e){ chunks.push(e.data); };
      rec.onstop=async function(){
        stream.getTracks().forEach(function(t){ t.stop(); }); btn.classList.remove('on'); word.textContent='Speak it'; hint.textContent='Filling in the form…';
        var fields=[]; form.querySelectorAll('[data-label]').forEach(function(el){ fields.push({name:el.name||el.dataset.name,label:el.dataset.label,type:el.dataset.type||el.tagName.toLowerCase()}); });
        var fd=new FormData(); fd.append('audio', new Blob(chunks,{type:rec.mimeType||'audio/webm'}), 'entry.webm'); fd.append('fields', JSON.stringify(fields));
        try{
          var r=await (await fetch('/elvin/voice-fill',{method:'POST',body:fd})).json(); if(r.error){ hint.textContent=r.error; return; }
          Object.keys(r.values||{}).forEach(function(k){ var v=String(r.values[k]); form.querySelectorAll('[name="'+CSS.escape(k)+'"]').forEach(function(el){ if(el.type==='checkbox') el.checked=/^(1|true|yes)$/i.test(v); else if(el.type==='radio') el.checked=el.value.toLowerCase()===v.toLowerCase()||el.checked; else el.value=v; }); });
          hint.textContent=r.transcript?'Heard: “'+r.transcript+'”. Check it, then save.':'Check the form, then save.';
        }catch(e){ hint.textContent='Could not fill the form. Type instead.'; }
      };
      rec.start(); btn.classList.add('on'); word.textContent='Stop'; hint.textContent='Listening. Press Stop when you are done.';
    });
  });
})();
"""


class App:
    def __init__(self, title, description="", summary=None, icon="list", look="pine"):
        self.title, self.description = title, description
        self.icon = icon if icon in ICONS else "list"
        self.look = look if look in LOOKS else "pine"
        self.tables = {}
        self.routes = {}
        self.summary_fn = summary
        self.docs = Docs()
        self.actions = {}
        self.page_path = None  # set by serve.py when the version has its own page.html

    def action(self, name):
        """Server code the page can call with Elvin.run(name, data). The function takes a dict and returns anything JSON can hold."""
        def deco(fn):
            self.actions[name] = fn
            return fn
        return deco

    def db(self):
        who = getattr(_WHO, "id", None)
        c = sqlite3.connect(visitor_db(who) if who else DB_PATH, timeout=15)
        c.isolation_level = None
        c.execute("PRAGMA journal_mode=WAL")
        return _Conn(c)

    def table(self, name, fields):
        return Table(self, name, fields)

    def page(self, path, methods=("GET",)):
        def deco(fn):
            for m in methods:
                self.routes[(m, path)] = fn
            return fn
        return deco

    def summary(self, fn):
        self.summary_fn = fn
        return fn

    def render(self, title, body, ctx):
        msg = f'<div class="notice ok" role="status">{esc(ctx.message)}</div>' if ctx.message else ""
        p, deep, wash, sky = LOOKS[self.look]
        home = "/try" if ctx.base else "/"
        who = OWNER.capitalize()
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="{sky}">
<title>{esc(title)}</title><style>{CSS}:root{{--p:{p};--p-deep:{deep};--wash:{wash};--sky:{sky}}}</style></head><body>
<header class="top"><div class="top-in"><div class="nav"><a class="back" href="{home}">Back to Elvin</a><span class="who">{esc(who)}</span></div>
<div class="name"><span class="tile">{icon(self.icon, 32)}</span><div><h1>{esc(self.title)}</h1>{f"<p>{esc(self.description)}</p>" if self.description else ""}</div></div></div></header>
<main>{msg}{body}</main><footer>This app has its own computer, with no internet access.</footer>
<script>{JS}</script></body></html>"""

    def _edit_page(self, t, rid, ctx):
        row = t.get(rid)
        if not row:
            return self.render("Not found", ctx.notice("That entry is gone.", "warn") + ctx.link("Back", "/"), ctx)
        ctx.path = "/"
        return self.render(self.title, ctx.section("<h3>Change this entry</h3>", ctx.form(t, submit="Save", values=row, _edit=rid))
                           + ctx._post(t, "delete", rid, "Remove it", "btn remove", "Remove it", ask="Remove this entry?") + ctx.link("Cancel", "/"), ctx)

    # ---- request handling ----------------------------------------------
    def handle(self, method, raw_path, body, base=""):
        u = urllib.parse.urlparse(raw_path)
        query = urllib.parse.parse_qs(u.query)
        form = urllib.parse.parse_qs(body.decode("utf-8", "replace")) if body else {}
        bools = form.pop("_bools", [])  # an unticked box sends nothing, so the form names its boxes
        form = {k: v[0] for k, v in form.items()}
        path = u.path
        if path == "/elvin/summary":
            return 200, "application/json", json.dumps(self.summary_fn() if self.summary_fn else {}).encode()
        if path == "/elvin/about":
            return 200, "application/json", json.dumps({"title": self.title, "description": self.description, "tables": {n: [f["name"] for f in t.fields] for n, t in self.tables.items()}}).encode()
        if path == "/elvin/internet-test":
            try:
                urllib.request.urlopen("https://example.com/", timeout=6)
                return 200, "application/json", json.dumps({"reached_internet": True}).encode()
            except Exception as e:
                return 200, "application/json", json.dumps({"reached_internet": False, "error": str(e)[:160]}).encode()
        m = re.match(r"^/t/([a-z0-9_]+)/edit$", path)
        if m and method == "GET":
            t, rid = self.tables.get(m.group(1)), query.get("id", ["0"])[0]
            if t and rid.isdigit():
                return 200, "text/html", self._edit_page(t, int(rid), Ctx(self, method, path, query, form, base)).encode()
        m = re.match(r"^/t/([a-z0-9_]+)/(add|delete|update|toggle)$", path)
        if m and method == "POST":
            t = self.tables.get(m.group(1))
            if not t:
                return 404, "text/plain", b"no such table"
            nxt = form.get("_next", "/")
            nxt = base + (nxt if re.match(r"^/(?!/)[A-Za-z0-9_/-]*$", nxt) else "/")
            if m.group(2) == "toggle":
                f, row = t.field(form.get("field", "")), t.get(int(form.get("id", "0")))
                if f and row and f["type"] in ("bool", "date"):
                    on = row[f["name"]]
                    t.update(row["id"], **{f["name"]: (not on) if f["type"] == "bool" else ("" if on == today() else today())})
                return self._redirect(nxt)
            if m.group(2) == "add":
                t.add(**{k: v for k, v in form.items() if t.field(k)})
                return self._redirect(nxt, "Saved.")
            if m.group(2) == "delete":
                t.delete(int(form.get("id", "0")))
                return self._redirect(nxt, "Removed.")
            if m.group(2) == "update":
                vals = {f["name"]: "0" for f in t.fields if f["type"] == "bool" and f["name"] in bools}
                t.update(int(form.get("id", "0")), **{**vals, **{k: v for k, v in form.items() if t.field(k)}})
                return self._redirect(nxt, "Updated.")
        fn = self.routes.get((method, path)) or (self.routes.get(("GET", path)) if method == "GET" else None)
        if not fn:
            return 404, "text/html", self.render("Not found", '<div class="notice warn">That page does not exist.</div>', Ctx(self, method, path, query, form, base)).encode()
        ctx = Ctx(self, method, path, query, form, base)
        out = fn(ctx)
        if isinstance(out, tuple) and out and out[0] == "redirect":
            return self._redirect(out[1])
        return 200, "text/html", (out or "").encode()

    # ---- apps that bring their own page ----------------------------------
    def handle_open(self, method, raw_path, body):
        """Everything page.html can ask for. Returns None when the path is not one of these."""
        u = urllib.parse.urlparse(raw_path)
        path, query = u.path, {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if method == "GET" and path == "/":
            return 200, "text/html", openpage.assemble(open(self.page_path, encoding="utf-8").read()).encode()
        if method == "GET" and path == "/elvin.js":
            return 200, "text/javascript", open(os.path.join(HERE, "elvin.js"), "rb").read()
        m = re.match(r"^/(lib|files)/([A-Za-z0-9_][A-Za-z0-9_.-]*)$", path)
        if m and method == "GET":
            f = os.path.join(os.path.join(HERE, "lib") if m.group(1) == "lib" else FILES_DIR, m.group(2))
            if not os.path.isfile(f):
                return 404, "application/json", b'{"error":"That file does not exist."}'
            return 200, mimetypes.guess_type(f)[0] or "application/octet-stream", open(f, "rb").read()
        if not path.startswith("/api/"):
            return None
        try:
            out = self._api(method, path[5:], query, body)
        except (ValueError, KeyError, TypeError) as e:
            return 400, "application/json", json.dumps({"error": str(e)[:300] or "That did not work."}).encode()
        return out if isinstance(out, tuple) else (200, "application/json", json.dumps(out, default=str).encode())

    def _api(self, method, what, query, body):
        if what == "media" and method == "GET":
            data, ctype = web_fetch(query.get("url", ""))
            if not re.match(r"(image|audio|video|font)/", ctype):
                raise ValueError("That address is not a picture, sound or video.")
            return 200, ctype, data
        if what == "upload" and method == "POST":
            if getattr(_WHO, "id", None):
                raise ValueError("This is a sample, so it does not keep files. Ask Elvin for an app of your own.")
            return self._save_file(query.get("type", ""), body)
        d = json.loads(body or b"{}") if method == "POST" else {}
        if getattr(_WHO, "id", None) and method == "POST" and (what == "kv" or what.startswith("t/")) and d.get("op") != "remove" and os.path.getsize(visitor_db(_WHO.id)) > 6_000_000:
            raise ValueError("This sample is full. Remove something first, or ask Elvin for an app of your own.")
        if what.startswith("t/"):
            t = self.tables.get(what[2:])
            if not t:
                raise ValueError(f"There is no table called {what[2:]}.")
            if method == "GET":
                return t.all()
            values = {k: v for k, v in (d.get("values") or {}).items() if t.field(k)}
            if d.get("op") == "add":
                return t.get(t.add(**values))
            if d.get("op") == "update":
                t.update(int(d["id"]), **values)
                return t.get(int(d["id"]))
            if d.get("op") == "remove":
                t.delete(int(d["id"]))
                return {"ok": True}
            raise ValueError("op must be add, update or remove.")
        if what == "kv":
            with self.db() as c:
                c.execute("CREATE TABLE IF NOT EXISTS _kv (key TEXT PRIMARY KEY, value TEXT)")
                if method == "GET":
                    r = c.execute("SELECT value FROM _kv WHERE key=?", (query.get("key", ""),)).fetchone()
                    return {"value": json.loads(r[0]) if r else None}
                value = json.dumps(d.get("value"))
                if len(value) > 2_000_000:
                    raise ValueError("That is too much to keep under one name.")
                c.execute("INSERT OR REPLACE INTO _kv(key, value) VALUES(?,?)", (str(d["key"])[:200], value))
                return {"ok": True}
        if what.startswith("x/") and method == "POST":
            fn = self.actions.get(what[2:])
            if not fn:
                raise ValueError(f"There is no action called {what[2:]}.")
            return fn(d)
        if what == "web" and method == "POST":
            data, ctype = web_fetch(d.get("url", ""))
            text = data.decode("utf-8", "replace")
            try:
                return json.loads(text)
            except ValueError:
                return text
        if what == "wiki" and method == "POST":
            return wiki([str(t) for t in d.get("titles") or []][:60], str(d.get("lang") or "en"))
        if what == "docs":
            return {"text": self.docs.text(query["id"])} if query.get("id") else self.docs.list()
        if what == "listen" and TESTING:
            return {"text": "This is a test sentence."}
        if what == "speak" and TESTING:  # a moment of silence
            return 200, "audio/wav", b"RIFF" + (36 + 9600).to_bytes(4, "little") + b"WAVEfmt \x10\0\0\0\1\0\1\0\x40\x1f\0\0\x80\x3e\0\0\2\0\x10\0data" + (9600).to_bytes(4, "little") + bytes(9600)
        if what in ("ai", "remind") and TESTING:  # the hub answers these for a real app
            if d.get("shape"):
                return {"data": _sample(d["shape"], json.load(open(os.path.join(HERE, "testdata.json"), encoding="utf-8")))}
            if what == "remind":
                return [] if method == "GET" else {"id": 1, "ok": True}
            return {"text": "This is a test answer.", "data": {}}
        return 404, "application/json", b'{"error":"That is not part of this app."}'

    def _save_file(self, ctype, body):
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif", "application/pdf": ".pdf", "text/plain": ".txt", "text/csv": ".csv",
               "audio/webm": ".weba", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/wav": ".wav", "video/mp4": ".mp4", "video/webm": ".webm"}.get(ctype.split(";")[0].strip().lower(), ".bin")
        os.makedirs(FILES_DIR, exist_ok=True)
        if not body or len(body) > MAX_FILE:
            raise ValueError("Files can be up to 12 MB.")
        if sum(e.stat().st_size for e in os.scandir(FILES_DIR)) + len(body) > MAX_FILES_TOTAL:
            raise ValueError("This app's space for files is full.")
        name = uuid.uuid4().hex[:16] + ext
        with open(os.path.join(FILES_DIR, name), "wb") as f:
            f.write(body)
        return {"name": name, "url": "files/" + name}

    def _redirect(self, to, msg=None):
        if msg:
            to += ("&" if "?" in to else "?") + "msg=" + urllib.parse.quote(msg)
        return 303, to, b""

    def run(self, port=8080):
        app = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _do(self, method):
                n = int(self.headers.get("content-length") or 0)
                body = self.rfile.read(n) if n else b""
                base = self.headers.get("x-elvin-base", "")
                who = self.headers.get("x-elvin-visitor", "")
                _WHO.id = who if VISITORS and re.fullmatch(r"[0-9a-f]{16}", who) else None
                try:
                    out = app.handle_open(method, self.path, body) if app.page_path else None
                    code, ctype, data = out or app.handle(method, self.path, body, base)
                except Exception as e:
                    code, ctype, data = 500, "text/html", app.render("Something went wrong", f"<div class='notice err'>{esc(str(e)[:300])}</div>", Ctx(app, method, self.path, {}, {}, base)).encode()
                if code == 303:
                    self.send_response(303)
                    self.send_header("location", ctype)
                    self.send_header("content-length", str(len(ctype.encode())))
                    self.end_headers()
                    self.wfile.write(ctype.encode())  # the hub reads where to go from the body
                    return
                self.send_response(code)
                self.send_header("content-type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
                self.send_header("content-length", str(len(data)))
                if app.page_path and TESTING:  # the hub sends the same rules for a real app
                    self.send_header("access-control-allow-origin", "*")
                    self.send_header("content-security-policy", openpage.csp(f"http://{self.headers.get('host')}/"))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._do("GET")

            def do_POST(self):
                self._do("POST")

        ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()


class _Conn:
    def __init__(self, c):
        self.c = c

    def __enter__(self):
        return self.c

    def __exit__(self, *a):
        self.c.close()


__all__ = ["App", "Table", "Ctx", "money", "today", "parse_date", "days_until", "nice_date", "due_words", "esc", "web_json", "web_text", "CURRENCY", "OWNER"]
