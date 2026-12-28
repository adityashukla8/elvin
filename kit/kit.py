"""Elf app kit. Every family app is one app.py written against this file, plus one SQLite file.

Standard library only. No network. The kit renders the pages, stores the rows, and talks to the
records service (the member's own documents) when the app is allowed to.
"""
import datetime as _dt
import html as _html
import json
import os
import re
import sqlite3
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP_DIR = os.environ.get("APP_DIR", "/home/sprite/app")
DATA_DIR = os.path.join(APP_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "app.db")
DOCS_URL = os.environ.get("DOCS_URL", "")          # http://docs-dad--hm-records.sprite.internal
CURRENCY = os.environ.get("CURRENCY", "₹")
OWNER = os.environ.get("OWNER", "family")

FIELD_TYPES = {"text", "number", "money", "date", "bool", "choice", "note"}


def esc(s):
    return _html.escape("" if s is None else str(s), quote=True)


def money(v):
    try:
        v = float(v or 0)
    except Exception:
        return esc(v)
    s = f"{v:,.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v):,}"
    return f"{CURRENCY}{s}"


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
            c.execute(f'INSERT INTO "{self.name}" (created, {", ".join(chr(34)+n+chr(34) for n in names)}) VALUES (?{", ?"*len(names)})',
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


class Ctx:
    """What a page handler gets: the request, the tables, and the HTML helpers."""

    def __init__(self, app, method, path, query, form, base=""):
        self.app, self.method, self.path, self.query, self.posted = app, method, path, query, form
        self.base = base
        self.currency = CURRENCY
        self.docs = app.docs
        self.today = today()
        self.message = query.get("msg", [""])[0]

    # ---- HTML pieces --------------------------------------------------
    def heading(self, text, sub=None):
        return f'<h2>{esc(text)}</h2>' + (f'<p class="sub">{esc(sub)}</p>' if sub else "")

    def text(self, s):
        return f'<p>{esc(s)}</p>'

    def notice(self, s, kind="info"):
        return f'<div class="notice {esc(kind)}">{esc(s)}</div>'

    def stat(self, label, value):
        return f'<div class="stat"><div class="stat-v">{esc(value)}</div><div class="stat-l">{esc(label)}</div></div>'

    def stats(self, pairs):
        return '<div class="stats">' + "".join(self.stat(l, v) for l, v in pairs) + "</div>"

    def table(self, rows, columns, table=None, actions=True):
        """rows: dicts. columns: list of (field_name, label) or field_name. table: Table, enables delete."""
        cols = [(c, c.replace("_", " ").title()) if isinstance(c, str) else c for c in columns]
        if not rows:
            return '<p class="empty">Nothing here yet.</p>'
        h = ['<div class="tablewrap"><table><thead><tr>'] + [f"<th>{esc(l)}</th>" for _, l in cols] + (["<th></th>"] if table and actions else []) + ["</tr></thead><tbody>"]
        for r in rows:
            h.append("<tr>")
            for c, _ in cols:
                v = r.get(c)
                f = table.field(c) if table else None
                if f and f["type"] == "money":
                    v = money(v)
                elif f and f["type"] == "bool":
                    v = "Yes" if v else "No"
                elif isinstance(v, float) and v == int(v):
                    v = int(v)
                h.append(f"<td>{esc(v)}</td>")
            if table and actions:
                h.append(f'<td class="act"><form method="post" action="{esc(self.base)}/t/{esc(table.name)}/delete"><input type="hidden" name="id" value="{r["id"]}"><button class="link" type="submit" onclick="return confirm(\'Remove this row?\')">Remove</button></form></td>')
            h.append("</tr>")
        h.append("</tbody></table></div>")
        return "".join(h)

    def form(self, table, fields=None, submit="Add", values=None, action=None, voice=True):
        """A form that adds a row to table. fields: subset of field names (default all)."""
        values = values or {}
        names = fields or [f["name"] for f in table.fields]
        action = action or f"{self.base}/t/{table.name}/add"
        h = [f'<form method="post" action="{esc(action)}" class="card form" data-voice="{1 if voice else 0}">']
        if voice:
            h.append('<div class="voicebar"><button type="button" class="mic" data-mic aria-label="Speak this entry">'
                     '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5M8 22h8"/></svg> Speak it</button><span class="voicehint" data-voicehint>Say the whole entry in one sentence.</span></div>')
        for n in names:
            f = table.field(n)
            if not f:
                continue
            fid = f"f_{table.name}_{n}"
            v = values.get(n, "")
            lab = f'<label for="{fid}">{esc(f["label"])}</label>'
            if f["type"] == "choice":
                opts = "".join(f'<option value="{esc(c)}" {"selected" if c == v else ""}>{esc(c)}</option>' for c in (f["choices"] or []))
                h.append(f'<div class="field">{lab}<select id="{fid}" name="{esc(n)}" data-label="{esc(f["label"])}">{opts}</select></div>')
            elif f["type"] == "bool":
                h.append(f'<div class="field check"><input type="checkbox" id="{fid}" name="{esc(n)}" value="1" data-label="{esc(f["label"])}" {"checked" if v else ""}>{lab}</div>')
            elif f["type"] == "note":
                h.append(f'<div class="field">{lab}<textarea id="{fid}" name="{esc(n)}" rows="3" data-label="{esc(f["label"])}">{esc(v)}</textarea></div>')
            else:
                itype = {"number": "number", "money": "number", "date": "date"}.get(f["type"], "text")
                step = ' step="any" inputmode="decimal"' if itype == "number" else ""
                dv = f' value="{esc(v or (today() if f["type"] == "date" and not v else v))}"' if (v or f["type"] == "date") else ""
                h.append(f'<div class="field">{lab}<input type="{itype}"{step} id="{fid}" name="{esc(n)}" data-label="{esc(f["label"])}" data-type="{f["type"]}"{dv}></div>')
        h.append(f'<button type="submit" class="primary">{esc(submit)}</button></form>')
        return "".join(h)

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
:root{--p:#2563eb;--g:#059669;--a:#d97706;--bg:#f8fafc;--fg:#0f172a;--mut:#64748b;--bd:#e2e8f0;--card:#fff;--err:#dc2626}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--fg);font-size:17px;line-height:1.5}
header{background:#fff;border-bottom:1px solid var(--bd);padding:12px 16px;display:flex;align-items:center;gap:12px;position:sticky;top:0;z-index:10}
header h1{font-size:18px;margin:0;flex:1}header .who{color:var(--mut);font-size:14px}
main{max-width:720px;margin:0 auto;padding:16px}h2{font-size:22px;margin:0 0 4px}.sub{color:var(--mut);margin:0 0 12px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:16px;margin:0 0 16px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:0 0 16px}
.stat{background:#fff;border:1px solid var(--bd);border-radius:14px;padding:14px}.stat-v{font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}.stat-l{color:var(--mut);font-size:14px}
.tablewrap{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:16px}th{text-align:left;color:var(--mut);font-weight:600;font-size:14px;padding:8px 6px;border-bottom:1px solid var(--bd)}td{padding:10px 6px;border-bottom:1px solid var(--bd);vertical-align:top;font-variant-numeric:tabular-nums}
.act{text-align:right}.field{margin:0 0 12px}.field label{display:block;font-weight:600;font-size:15px;margin:0 0 4px}.field.check{display:flex;align-items:center;gap:10px}.field.check label{margin:0}
input,select,textarea{width:100%;font:inherit;padding:12px;border:1px solid var(--bd);border-radius:10px;background:#fff;min-height:48px}input[type=checkbox]{width:24px;height:24px;min-height:0}
button,.btn{font:inherit;cursor:pointer;border-radius:10px;padding:12px 18px;min-height:48px;border:1px solid var(--bd);background:#fff;color:var(--fg);text-decoration:none;display:inline-flex;align-items:center;gap:8px}
button.primary{background:var(--p);color:#fff;border-color:var(--p);width:100%;justify-content:center;font-weight:600}button.link{border:0;background:none;color:var(--err);padding:4px 8px;min-height:0}
.notice{border-radius:10px;padding:12px 14px;margin:0 0 12px;border:1px solid var(--bd);background:#eff6ff}.notice.ok{background:#ecfdf5;border-color:#a7f3d0}.notice.warn{background:#fffbeb;border-color:#fde68a}.notice.err{background:#fef2f2;border-color:#fecaca}
.empty{color:var(--mut)}.voicebar{display:flex;align-items:center;gap:10px;margin:0 0 12px;flex-wrap:wrap}.mic{border-color:var(--p);color:var(--p)}.mic.on{background:var(--err);color:#fff;border-color:var(--err)}.voicehint{color:var(--mut);font-size:14px}
footer{color:var(--mut);font-size:13px;text-align:center;padding:24px 16px}
@media(prefers-reduced-motion:no-preference){button{transition:background .15s,color .15s}}
"""

JS = """
(function(){
  function post(url, body){return fetch(url,{method:'POST',body:body}).then(r=>r.json())}
  document.querySelectorAll('form[data-voice="1"]').forEach(function(form){
    var btn=form.querySelector('[data-mic]'), hint=form.querySelector('[data-voicehint]'); if(!btn) return;
    var rec=null, chunks=[];
    btn.addEventListener('click', async function(){
      if(rec && rec.state==='recording'){ rec.stop(); return; }
      try{ var stream=await navigator.mediaDevices.getUserMedia({audio:true}); }catch(e){ hint.textContent='Microphone not allowed. Type instead.'; return; }
      chunks=[]; rec=new MediaRecorder(stream); rec.ondataavailable=e=>chunks.push(e.data);
      rec.onstop=async function(){
        stream.getTracks().forEach(t=>t.stop()); btn.classList.remove('on'); btn.lastChild.textContent=' Speak it'; hint.textContent='Listening done. Filling in…';
        var fields=[]; form.querySelectorAll('[data-label]').forEach(function(el){ fields.push({name:el.name,label:el.dataset.label,type:el.dataset.type||el.tagName.toLowerCase()}); });
        var fd=new FormData(); fd.append('audio', new Blob(chunks,{type:rec.mimeType||'audio/webm'}), 'entry.webm'); fd.append('fields', JSON.stringify(fields));
        try{
          var r=await post('/elf/voice-fill', fd);
          if(r.error){ hint.textContent=r.error; return; }
          var filled=0; Object.keys(r.values||{}).forEach(function(k){ var el=form.querySelector('[name="'+k+'"]'); if(!el) return; if(el.type==='checkbox'){ el.checked=/^(1|true|yes)$/i.test(String(r.values[k])); } else { el.value=r.values[k]; } filled++; });
          hint.textContent = r.transcript ? ('Heard: “'+r.transcript+'”. Check the fields, then press the button.') : 'Filled '+filled+' fields. Check them.';
        }catch(e){ hint.textContent='Could not fill the form. Type instead.'; }
      };
      rec.start(); btn.classList.add('on'); btn.lastChild.textContent=' Stop'; hint.textContent='Listening… say the whole entry, then press Stop.';
    });
  });
})();
"""


class App:
    def __init__(self, title, description="", summary=None):
        self.title, self.description = title, description
        self.tables = {}
        self.routes = {}
        self.summary_fn = summary
        self.docs = Docs()

    def db(self):
        c = sqlite3.connect(DB_PATH)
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
        msg = f'<div class="notice ok">{esc(ctx.message)}</div>' if ctx.message else ""
        home = "/elf/home" if not ctx.base else "/"
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><style>{CSS}</style></head><body>
<header><a href="{home}" class="btn" style="min-height:40px;padding:8px 12px" aria-label="Back to Elf">&larr; Elf</a><h1>{esc(self.title)}</h1><span class="who">{esc(OWNER)}</span></header>
<main>{msg}{body}</main><footer>This app runs on its own computer with no internet access. Only {esc(OWNER)} and the family page can reach it.</footer>
<script>{JS}</script></body></html>"""

    # ---- request handling ----------------------------------------------
    def handle(self, method, raw_path, body, base=""):
        u = urllib.parse.urlparse(raw_path)
        query = urllib.parse.parse_qs(u.query)
        form = urllib.parse.parse_qs(body.decode("utf-8", "replace")) if body else {}
        form = {k: v[0] for k, v in form.items()}
        path = u.path
        if path == "/elf/summary":
            return 200, "application/json", json.dumps(self.summary_fn() if self.summary_fn else {}).encode()
        if path == "/elf/about":
            return 200, "application/json", json.dumps({"title": self.title, "description": self.description, "tables": {n: [f["name"] for f in t.fields] for n, t in self.tables.items()}}).encode()
        if path == "/elf/internet-test":
            try:
                urllib.request.urlopen("https://example.com/", timeout=6)
                return 200, "application/json", json.dumps({"reached_internet": True}).encode()
            except Exception as e:
                return 200, "application/json", json.dumps({"reached_internet": False, "error": str(e)[:160]}).encode()
        m = re.match(r"^/t/([a-z0-9_]+)/(add|delete|update)$", path)
        if m and method == "POST":
            t = self.tables.get(m.group(1))
            if not t:
                return 404, "text/plain", b"no such table"
            if m.group(2) == "add":
                t.add(**{k: v for k, v in form.items() if t.field(k)})
                return self._redirect(base + form.get("_next", "/"), "Saved.")
            if m.group(2) == "delete":
                t.delete(int(form.get("id", "0")))
                return self._redirect(base + form.get("_next", "/"), "Removed.")
            if m.group(2) == "update":
                t.update(int(form.get("id", "0")), **{k: v for k, v in form.items() if t.field(k)})
                return self._redirect(base + form.get("_next", "/"), "Updated.")
        fn = self.routes.get((method, path)) or (self.routes.get(("GET", path)) if method == "GET" else None)
        if not fn:
            return 404, "text/html", self.render("Not found", "<p>That page does not exist.</p>", Ctx(self, method, path, query, form, base)).encode()
        ctx = Ctx(self, method, path, query, form, base)
        out = fn(ctx)
        if isinstance(out, tuple) and out and out[0] == "redirect":
            return self._redirect(out[1])
        return 200, "text/html", (out or "").encode()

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
                base = self.headers.get("x-elf-base", "")
                try:
                    code, ctype, data = app.handle(method, self.path, body, base)
                except Exception as e:
                    code, ctype, data = 500, "text/html", app.render("Something went wrong", f"<div class='notice err'>{esc(str(e)[:300])}</div>", Ctx(app, method, self.path, {}, {}, base)).encode()
                if code == 303:
                    self.send_response(303)
                    self.send_header("location", ctype)
                    self.end_headers()
                    return
                self.send_response(code)
                self.send_header("content-type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
                self.send_header("content-length", str(len(data)))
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


__all__ = ["App", "Table", "Ctx", "money", "today", "parse_date", "days_until", "esc", "CURRENCY", "OWNER"]
