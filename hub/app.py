"""Elf hub: the family's front door. Public URL, sign-in, voice, and the two verbs.

Hey Elf, is this legit?   -> a throwaway Sprite opens the thing, code decides, the member hears the verdict
Hey Elf, make me an app   -> a sealed Sprite per app, built by the builder, checked by code before it is shown
"""
import base64, hashlib, hmac, json, os, re, secrets, sqlite3, subprocess, threading, time, uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from fastapi import FastAPI, Request, Response, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

import services as svc
from spritesapi import Sprites, ApiError

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
for d in ("shots", "audio", "uploads"):
    os.makedirs(os.path.join(DATA, d), exist_ok=True)
DB = os.path.join(DATA, "hub.db")
KIT_DOC = open(os.path.join(HERE, "kit", "KIT.md")).read()
KIT_PY = open(os.path.join(HERE, "kit", "kit.py")).read()
SERVE_PY = open(os.path.join(HERE, "kit", "serve.py")).read()

SECRET = os.environ.get("HUB_SESSION_SECRET", "dev").encode()
PUBLIC_URL = os.environ.get("HUB_PUBLIC_URL", "").rstrip("/")
TZ = timezone(timedelta(hours=5, minutes=30)) if os.environ.get("HUB_TIMEZONE", "Asia/Kolkata") == "Asia/Kolkata" else timezone.utc
GUEST_BUILDS_PER_DAY = int(os.environ.get("GUEST_BUILDS_PER_DAY", "20"))
GUEST_CHECKS_PER_IP = int(os.environ.get("GUEST_CHECKS_PER_IP", "8"))
GUEST_APP_TTL_HOURS = int(os.environ.get("GUEST_APP_TTL_HOURS", "24"))
MEMBERS = {
    "dad": {"email": os.environ.get("DAD_EMAIL", "").lower(), "name": "Dad", "lang": os.environ.get("DAD_LANGUAGE", "en"), "docs": True},
    "mum": {"email": os.environ.get("MUM_EMAIL", "").lower(), "name": "Mum", "lang": os.environ.get("MUM_LANGUAGE", "en"), "docs": True},
    "son": {"email": os.environ.get("SON_EMAIL", "").lower(), "name": "Son", "lang": os.environ.get("SON_LANGUAGE", "en"), "docs": True, "admin": True},
}
CURRENCY = os.environ.get("CURRENCY", "₹")
S = Sprites(os.environ.get("HUB_SPRITES_TOKEN") or os.environ.get("SPRITES_TOKEN"))
CHECK_TEMPLATES = {"open": ("hm-x-template-check", None), "sealed": ("hm-x-template-check-sealed", None)}
APP_TEMPLATE = "hm-x-template-app-{owner}"
LEVEL_WORDS = {"danger": "Do not trust this", "caution": "Be careful", "clear": "Nothing suspicious found", "unknown": "Could not check"}

app = FastAPI()
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
env = Environment(loader=FileSystemLoader(os.path.join(HERE, "templates")), autoescape=select_autoescape(["html"]))
env.globals.update(LEVEL_WORDS=LEVEL_WORDS, MEMBERS=MEMBERS, CURRENCY=CURRENCY)


# ------------------------------------------------------------------ storage
def db():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


with db() as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT, owner TEXT, status TEXT, step TEXT, request TEXT, result TEXT, created TEXT, finished TEXT, seconds REAL);
    CREATE TABLE IF NOT EXISTS apps(slug TEXT PRIMARY KEY, sprite TEXT, owner TEXT, title TEXT, description TEXT, needs_docs INTEGER, current TEXT, versions INTEGER, created TEXT, expires TEXT, last_change TEXT);
    CREATE TABLE IF NOT EXISTS changes(id TEXT PRIMARY KEY, slug TEXT, owner TEXT, request TEXT, preview TEXT, version TEXT, status TEXT, created TEXT, decided TEXT, error TEXT);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, time TEXT, kind TEXT, owner TEXT, detail TEXT, seconds REAL);
    CREATE TABLE IF NOT EXISTS guests(key TEXT, day TEXT, checks INTEGER DEFAULT 0, apps INTEGER DEFAULT 0, PRIMARY KEY(key, day));
    CREATE TABLE IF NOT EXISTS mail(message_id TEXT PRIMARY KEY, seen TEXT, job TEXT);
    """)


def now():
    return datetime.now(TZ).isoformat(timespec="seconds")


def event(kind, owner, detail, seconds=None):
    with db() as c:
        c.execute("INSERT INTO events(time,kind,owner,detail,seconds) VALUES(?,?,?,?,?)", (now(), kind, owner, json.dumps(detail)[:2000], seconds))


def job_update(jid, **kw):
    with db() as c:
        sets = ", ".join(f"{k}=?" for k in kw)
        c.execute(f"UPDATE jobs SET {sets} WHERE id=?", [json.dumps(v) if isinstance(v, (dict, list)) else v for v in kw.values()] + [jid])


def job_get(jid):
    with db() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["result"] = json.loads(d["result"]) if d.get("result") else None
        return d


def keep_awake(minutes=10):
    try:
        subprocess.run(["sprite-env", "keep-awake", "--for", f"{minutes}m"], capture_output=True, timeout=10)
    except Exception:
        pass


# ------------------------------------------------------------------ sessions
def sign(s):
    return hmac.new(SECRET, s.encode(), hashlib.sha256).hexdigest()[:32]


def set_session(resp, member):
    exp = int(time.time()) + 30 * 86400
    v = f"{member}:{exp}"
    resp.set_cookie("elf_s", f"{v}:{sign(v)}", max_age=30 * 86400, httponly=True, samesite="lax", secure=bool(PUBLIC_URL.startswith("https")))


def who(request: Request):
    """Returns (member_key, is_guest). Guests get a stable cookie id."""
    c = request.cookies.get("elf_s", "")
    parts = c.split(":")
    if len(parts) == 3 and sign(f"{parts[0]}:{parts[1]}") == parts[2] and int(parts[1]) > time.time() and parts[0] in MEMBERS:
        return parts[0], False
    return "guest", True


def guest_key(request: Request):
    ip = request.headers.get("fly-client-ip") or request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "?")
    return ip


def guest_allow(request, what):
    key, day = guest_key(request), datetime.now(TZ).strftime("%Y-%m-%d")
    with db() as c:
        c.execute("INSERT OR IGNORE INTO guests(key,day) VALUES(?,?)", (key, day))
        row = c.execute("SELECT checks, apps FROM guests WHERE key=? AND day=?", (key, day)).fetchone()
        total_apps = c.execute("SELECT COUNT(*) FROM jobs WHERE kind='make' AND owner='guest' AND created LIKE ?", (day + "%",)).fetchone()[0]
        if what == "check" and row["checks"] >= GUEST_CHECKS_PER_IP:
            return False, f"Guests can run {GUEST_CHECKS_PER_IP} checks a day. Come back tomorrow."
        if what == "make" and (row["apps"] >= 1 or total_apps >= GUEST_BUILDS_PER_DAY):
            return False, "The guest workshop is full for today. Watch the recording below, or come back tomorrow."
        c.execute(f"UPDATE guests SET {what + 's' if what == 'check' else 'apps'}={what + 's' if what == 'check' else 'apps'}+1 WHERE key=? AND day=?", (key, day))
    return True, ""


def my_jobs(request):
    """Job ids this browser started, kept in a signed cookie. Used for guests, who have no account."""
    ids, _, sig = request.cookies.get("elf_mine", "").rpartition(":")
    return ids.split(".") if ids and hmac.compare_digest(sign(ids), sig) else []


def remember_job(request, resp, jid):
    ids = ".".join(([jid] + my_jobs(request))[:20])
    resp.set_cookie("elf_mine", f"{ids}:{sign(ids)}", max_age=7 * 86400, httponly=True, samesite="lax", secure=PUBLIC_URL.startswith("https"))
    return resp


def may_see(request, job):
    """Family jobs: that member or the admin. Guest jobs: the browser that started them, or the admin."""
    member, guest = who(request)
    if MEMBERS.get(member, {}).get("admin"):
        return True
    if job["owner"] == "guest":
        return job["id"] in my_jobs(request)
    return not guest and job["owner"] == member


def local_only(request):
    """Scheduled jobs are called from inside the Sprite. The public proxy always adds x-forwarded-for."""
    return "x-forwarded-for" not in request.headers and request.client and request.client.host == "127.0.0.1"


def render(name, request, **ctx):
    member, guest = who(request)
    ctx.update(member=member, guest=guest, me=MEMBERS.get(member, {"name": "Guest", "lang": "en"}), request=request, public_url=PUBLIC_URL)
    return HTMLResponse(env.get_template(name).render(**ctx))


# ------------------------------------------------------------------ pages
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    member, guest = who(request)
    with db() as c:
        apps = [dict(r) for r in c.execute("SELECT * FROM apps WHERE owner=? ORDER BY created DESC", (member,))] if not guest else []
        checks = [dict(r) for r in c.execute("SELECT id, kind, owner, status, request, result, created FROM jobs WHERE owner=? AND kind='check' ORDER BY created DESC LIMIT ?", (member, 500 if guest else 8))]
    if guest:
        checks = [ch for ch in checks if may_see(request, ch)][:8]
    for ch in checks:
        ch["result"] = json.loads(ch["result"]) if ch.get("result") else None
        ch["request"] = json.loads(ch["request"]) if ch.get("request") else {}
    return render("home.html", request, apps=apps, checks=checks)


@app.get("/auth/login")
def login(request: Request):
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    resp = RedirectResponse(svc.workos_authorize_url(PUBLIC_URL + "/auth/callback", challenge, state), status_code=302)
    resp.set_cookie("elf_pkce", f"{verifier}:{state}", max_age=600, httponly=True, samesite="lax")
    return resp


@app.get("/auth/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    pk = request.cookies.get("elf_pkce", "").split(":")
    if error or len(pk) != 2 or pk[1] != state or not code:
        return render("message.html", request, title="Sign-in did not complete", text=error or "Please try again.")
    st, d = svc.workos_exchange(code, pk[0])
    if st != 200:
        event("signin_failed", "guest", {"status": st, "error": str(d.get("error") or d.get("code") or "")[:80]})
        return render("message.html", request, title="Sign-in did not complete", text="The sign-in service did not accept the code. Please press Family sign-in and try again.")
    email = ((d.get("user") or {}).get("email") or "").lower()
    member = next((k for k, m in MEMBERS.items() if m["email"] and m["email"] == email), None)
    if not member:
        return render("message.html", request, title="This email is not in the family", text="Only the three family members can sign in. Guests can still use the page without signing in.")
    resp = RedirectResponse("/", status_code=302)
    set_session(resp, member)
    resp.delete_cookie("elf_pkce")
    event("signin", member, {"email": email})
    return resp


@app.get("/auth/logout")
def logout():
    resp = RedirectResponse("/", status_code=302)
    resp.delete_cookie("elf_s")
    return resp


# ------------------------------------------------------------------ voice
@app.post("/elf/voice")
async def voice(request: Request, audio: UploadFile = File(...)):
    member, _ = who(request)
    data = await audio.read()
    text, err = svc.transcribe(data, audio.content_type or "audio/webm", MEMBERS.get(member, {}).get("lang", "en"))
    return JSONResponse({"transcript": text, "error": err})


@app.post("/elf/voice-fill")
async def voice_fill(request: Request, audio: UploadFile = File(...), fields: str = Form("[]")):
    member, _ = who(request)
    data = await audio.read()
    text, err = svc.transcribe(data, audio.content_type or "audio/webm", MEMBERS.get(member, {}).get("lang", "en"))
    if err:
        return JSONResponse({"error": err})
    st, d = svc.builder("/fields", {"transcript": text, "fields": json.loads(fields), "today": datetime.now(TZ).strftime("%Y-%m-%d")}, timeout=60)
    if st != 200:
        return JSONResponse({"transcript": text, "values": {}, "error": "Heard you, but the helper that fills forms is not available. Please type the values."})
    values = d.get("values") or {}
    # code check: every number the helper filled in must appear in what was said
    nums = set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))
    for k, v in list(values.items()):
        if re.fullmatch(r"\d+(?:\.\d+)?", str(v)) and str(v) not in nums and str(int(float(v))) not in nums:
            values.pop(k)
    return JSONResponse({"transcript": text, "values": values})


@app.get("/elf/speak")
def speak(text: str, response: Response):
    key = hashlib.sha256(text.encode()).hexdigest()[:24]
    p = os.path.join(DATA, "audio", key + ".mp3")
    if not os.path.exists(p):
        b = svc.speak(text)
        if not b:
            return PlainTextResponse("voice not available", status_code=503)
        open(p, "wb").write(b)
    return FileResponse(p, media_type="audio/mpeg")


# ------------------------------------------------------------------ checks
def classify_input(text, upload_name):
    if upload_name:
        ext = os.path.splitext(upload_name.lower())[1]
        if ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"):
            return "qr"
        if ext in (".eml", ".msg"):
            return "email"
        return "file"
    t = (text or "").strip()
    if re.fullmatch(r"(https?://)?[\w.-]+\.[a-z]{2,}(/\S*)?", t, re.I):
        return "url"
    if re.search(r"^from:|^subject:|dear (customer|user|sir|madam)", t, re.I | re.M) or len(t) > 200:
        return "email"
    return "text"


@app.post("/check")
async def check(request: Request, text: str = Form(""), upload: UploadFile = File(None)):
    member, guest = who(request)
    if guest:
        ok, msg = guest_allow(request, "check")
        if not ok:
            return render("message.html", request, title="Daily limit", text=msg)
    data = await upload.read() if upload and upload.filename else b""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", upload.filename)[:80] if data else None
    if not data and not text.strip():
        return RedirectResponse("/", status_code=303)
    kind = classify_input(text, name)
    jid = uuid.uuid4().hex[:10]
    if data:
        open(os.path.join(DATA, "uploads", f"{jid}_{name}"), "wb").write(data)
    req = {"kind": kind, "text": text.strip()[:20000], "file": name, "size": len(data)}
    with db() as c:
        c.execute("INSERT INTO jobs(id,kind,owner,status,step,request,created) VALUES(?,?,?,?,?,?,?)", (jid, "check", member, "running", "starting a fresh computer", json.dumps(req), now()))
    threading.Thread(target=run_check, args=(jid, member, req), daemon=True).start()
    return remember_job(request, RedirectResponse(f"/check/{jid}", status_code=303), jid)


def run_check(jid, member, req):
    t0 = time.time()
    keep_awake(10)
    kind = req["kind"]
    sealed = kind == "file"
    tmpl = CHECK_TEMPLATES["sealed" if sealed else "open"][0]
    sprite = f"hm-x-check-{jid}"
    result = None
    try:
        S.fork(tmpl, S.latest_checkpoint(tmpl) or "v1", sprite)
        job_update(jid, step="opening it on the throwaway computer")
        inp = {"kind": kind, "sealed": sealed}
        if req.get("file"):
            S.write_file(sprite, f"/home/sprite/job/{req['file']}", open(os.path.join(DATA, "uploads", f"{jid}_{req['file']}"), "rb").read())
            inp["file"] = req["file"]
        if kind == "url":
            inp["url"] = req["text"]
        else:
            inp["text"] = req.get("text", "")
        S.write_file(sprite, "/home/sprite/job/input.json", json.dumps(inp))
        r = S.exec(sprite, "cd /home/sprite/job && python3 /home/sprite/check/run.py /home/sprite/job", timeout_ms=170000)
        line = (r["stdout"].strip().splitlines() or [""])[-1]
        result = json.loads(line) if line.startswith("{") else {"verdict": {"level": "unknown", "reasons": ["the checker did not answer"]}, "error": (r["stderr"] or r["stdout"])[-300:]}
        if result.get("screenshot") or any(l.get("screenshot") for l in result.get("links", [])):
            b = S.exec(sprite, "base64 -w0 /home/sprite/job/shot.jpg 2>/dev/null", timeout_ms=30000)["stdout"]
            if b:
                open(os.path.join(DATA, "shots", jid + ".jpg"), "wb").write(base64.b64decode(b))
                result["shot"] = f"/shot/{jid}"
    except Exception as e:
        result = {"verdict": {"level": "unknown", "reasons": ["the check could not run"]}, "error": str(e)[:300]}
    finally:
        threading.Thread(target=lambda: _destroy(sprite), daemon=True).start()
    job_update(jid, step="writing the answer")
    result["memory"] = memory_lookup(kind, result, member)
    result["spoken"] = narrate(kind, result, member)
    result["level_word"] = LEVEL_WORDS.get(result["verdict"]["level"], "")
    result["seconds_total"] = round(time.time() - t0, 1)
    result["sprite"] = sprite
    result["sealed"] = sealed
    job_update(jid, status="done", result=result, finished=now(), seconds=result["seconds_total"])
    event("check", member, {"kind": kind, "level": result["verdict"]["level"], "job": jid}, result["seconds_total"])
    memory_store(jid, kind, result, member)
    if result["verdict"]["level"] == "danger" and member in ("dad", "mum"):
        alert_son(member, kind, result, jid)


def _destroy(sprite):
    try:
        S.delete(sprite)
    except Exception:
        pass


def memory_text(kind, result):
    bits = [kind]
    for k in ("final_host", "host", "from_addr", "subject", "title", "decoded"):
        if result.get(k):
            bits.append(str(result[k])[:120])
    if result.get("payment"):
        bits.append("payment to " + str(result["payment"].get("payee_name") or result["payment"].get("payee_id") or ""))
    bits += result.get("verdict", {}).get("reasons", [])[:3]
    return " | ".join(bits)


def memory_lookup(kind, result, member):
    try:
        hits = svc.recall([m for m in MEMBERS] + ["guest"], memory_text(kind, result), top_k=3)
        hits = [h for h in hits if (h.get("score") or 0) > 0.55]
        return [{"owner": h.get("owner"), "when": h.get("when"), "level": h.get("level"), "text": (h.get("text") or "")[:160]} for h in hits]
    except Exception:
        return []


def memory_store(jid, kind, result, member):
    try:
        svc.remember(member, jid, memory_text(kind, result), {"kind": kind, "owner": member, "level": result["verdict"]["level"], "when": now()[:10]})
    except Exception:
        pass


def narrate(kind, result, member):
    v = result.get("verdict", {})
    facts = {"verdict": v.get("level"), "reasons": v.get("reasons"), "kind": kind, "site": result.get("final_host") or result.get("host"),
             "payment": result.get("payment"), "app": result.get("app"), "sender": result.get("from_addr"), "subject": result.get("subject"),
             "seen_before": result.get("memory")}
    st, d = svc.builder("/narrate", {"facts": facts}, timeout=60)
    if st == 200 and d.get("text"):
        return d["text"]
    reasons = v.get("reasons") or []
    head = LEVEL_WORDS.get(v.get("level"), "")
    body = reasons[0] if reasons else ({"clear": "nothing on it asks for money, codes or passwords", "unknown": "try again in a minute"}.get(v.get("level"), ""))
    if result.get("memory"):
        m = result["memory"][0]
        body += f". {MEMBERS.get(m.get('owner'), {}).get('name', 'Someone')} was sent something like this on {m.get('when')}"
    return f"{head}. {body[0].upper() + body[1:] if body else ''}".strip()


def alert_son(member, kind, result, jid):
    son = MEMBERS["son"]["email"]
    text = f"{MEMBERS[member]['name']} was sent a {kind} that Elf marked as dangerous.\n\n{result.get('spoken')}\n\nVerdict page: {PUBLIC_URL}/check/{jid}\n\nElf does not include the message itself."
    try:
        svc.mail_send(son, f"Elf: dangerous {kind} sent to {MEMBERS[member]['name']}", text)
    except Exception:
        pass
    event("alert", member, {"to": "son", "kind": kind, "job": jid})


@app.get("/check/{jid}", response_class=HTMLResponse)
def check_page(request: Request, jid: str):
    j = job_get(jid)
    if not j or not may_see(request, j):
        return render("message.html", request, title="Not available", text="That check does not exist, or it belongs to someone else. Family members need to sign in first.")
    j["request"] = json.loads(j["request"]) if j.get("request") else {}
    return render("check.html", request, job=j)


@app.get("/jobs/{jid}.json")
def job_json(request: Request, jid: str):
    j = job_get(jid)
    return JSONResponse(j) if j and may_see(request, j) else JSONResponse({"status": "missing"}, status_code=404)


@app.get("/shot/{jid}")
def shot(request: Request, jid: str):
    j = job_get(jid)
    if not j or not may_see(request, j):
        return PlainTextResponse("no picture", status_code=404)
    p = os.path.join(DATA, "shots", re.sub(r"[^a-z0-9]", "", jid) + ".jpg")
    return FileResponse(p, media_type="image/jpeg") if os.path.exists(p) else PlainTextResponse("no picture", status_code=404)


# ------------------------------------------------------------------ offer arithmetic, pure code
def irr(cashflows):
    lo, hi = -0.99, 5.0
    def npv(r):
        return sum(cf / ((1 + r) ** t) for t, cf in enumerate(cashflows))
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


@app.get("/offer", response_class=HTMLResponse)
def offer_page(request: Request):
    return render("offer.html", request, result=None, values={})


@app.post("/offer", response_class=HTMLResponse)
async def offer(request: Request, text: str = Form(""), pay: str = Form(""), years_paying: str = Form(""), get: str = Form(""), years_total: str = Form(""), safe_rate: str = Form("6")):
    member, _ = who(request)
    values = {"pay": pay, "years_paying": years_paying, "get": get, "years_total": years_total, "safe_rate": safe_rate, "text": text}
    if text.strip() and not (pay and get):
        st, d = svc.builder("/offer", {"text": text}, timeout=60)
        if st == 200:
            values.update({k: str(d.get(k) or "") for k in ("pay", "years_paying", "get", "years_total")})
            if d.get("period") == "month" and values["pay"]:
                values["pay"] = str(float(values["pay"]) * 12)
    try:
        P, N, G, M, R = float(values["pay"]), int(float(values["years_paying"])), float(values["get"]), int(float(values["years_total"])), float(values["safe_rate"]) / 100
        flows = [-P] * N + [0] * (M - N) + [G]
        rate = irr(flows)
        paid = P * N
        fv_safe = sum(P * ((1 + R) ** (M - t)) for t in range(N))
        result = {"paid": paid, "rate": rate * 100, "fv_safe": fv_safe, "gain": G - paid, "verdict": "caution" if rate < R else "clear",
                  "spoken": f"You pay {CURRENCY}{paid:,.0f} in total and get {CURRENCY}{G:,.0f} back after {M} years. That is about {rate*100:.1f} percent a year. The same money in a plain deposit at {R*100:.0f} percent would become {CURRENCY}{fv_safe:,.0f}."}
        event("offer", member, {"rate": round(rate * 100, 1), "safe": R * 100})
    except Exception:
        result = {"error": "Please fill in the four numbers."}
    return render("offer.html", request, result=result, values=values)


# ------------------------------------------------------------------ apps
FORBIDDEN = re.compile(r"^\s*(import|from)\s+(socket|subprocess|urllib|http|requests|os|sys|shutil|ctypes|multiprocessing|threading)\b|os\.system|\beval\(|\bexec\(|\bopen\(|__import__", re.M)


def static_scan(code):
    bad = FORBIDDEN.findall(code)
    if bad:
        return "forbidden code: " + ", ".join(sorted({b[1] or "call" for b in bad}))
    if "from kit import" not in code or not re.search(r"^app\s*=\s*App\(", code, re.M):
        return "app.py must start with 'from kit import *' and define app = App(...)"
    if re.search(r"\b(TODO|lorem|placeholder)\b", code, re.I):
        return "placeholder text found"
    if code.count("\n") > 420:
        return "app.py is over 400 lines"
    return None


def app_sprite_name(owner, slug):
    return f"hm-x-app-{owner}-{slug}"[:60]


def run_app_checks(sprite, checks, base=""):
    """Code decides. Returns list of error strings."""
    url = svc.app_url(sprite)
    errs = []
    st, d = svc.http("GET", url + "/elf/about", timeout=40)
    if st != 200:
        return [f"the app did not start (GET /elf/about -> {st}): {json.dumps(d)[:300]}"]
    for i, ch in enumerate(checks or []):
        m = (ch.get("method") or "GET").upper()
        path = ch.get("path") or "/"
        if m == "POST":
            st, body = svc.http("POST", url + path, urlencode(ch.get("data") or {}).encode(), {"content-type": "application/x-www-form-urlencoded"}, timeout=40, raw=True)
            if st not in (200, 303):
                errs.append(f"check {i+1}: POST {path} answered {st}: {body[:200]!r}")
                continue
            st, body = svc.http("GET", url + "/", timeout=40, raw=True)
        else:
            st, body = svc.http("GET", url + path, timeout=40, raw=True)
        text = body.decode("utf-8", "replace") if isinstance(body, bytes) else json.dumps(body)
        if st != 200:
            errs.append(f"check {i+1}: GET {path} answered {st}: {text[:200]}")
        elif ch.get("expect_text") and ch["expect_text"].lower() not in text.lower():
            errs.append(f"check {i+1}: GET {path} does not show '{ch['expect_text']}'")
        if re.search(r"\b(TODO|lorem ipsum)\b", text, re.I):
            errs.append(f"check {i+1}: placeholder text on the page")
    return errs


def write_version(sprite, version, files):
    base = f"/home/sprite/app/versions/{version}"
    S.write_file(sprite, f"{base}/app.py", files["app_py"])
    S.write_file(sprite, f"{base}/checks.json", json.dumps(files.get("checks") or []))
    S.write_file(sprite, f"{base}/about.json", json.dumps(files.get("about") or {}))
    S.write_file(sprite, "/home/sprite/app/current", version)


def start_app_service(sprite, owner, needs_docs):
    env_ = {"APP_DIR": "/home/sprite/app", "PORT": "8080", "OWNER": MEMBERS.get(owner, {}).get("name", "Guest"), "CURRENCY": CURRENCY}
    if needs_docs and MEMBERS.get(owner, {}).get("docs"):
        env_["DOCS_URL"] = f"http://docs-{owner}--hm-records.sprite.internal"
    S.put_service(sprite, "http", 8080, shell="python3 /home/sprite/app/kit/serve.py", env=env_, description="Elf family app")


@app.post("/make")
async def make(request: Request, text: str = Form("")):
    member, guest = who(request)
    if not text.strip():
        return RedirectResponse("/", status_code=303)
    if guest:
        ok, msg = guest_allow(request, "make")
        if not ok:
            return render("message.html", request, title="Workshop full", text=msg, replay=True)
    jid = uuid.uuid4().hex[:10]
    with db() as c:
        c.execute("INSERT INTO jobs(id,kind,owner,status,step,request,created) VALUES(?,?,?,?,?,?,?)", (jid, "make", member, "running", "understanding the request", json.dumps({"text": text.strip()[:2000]}), now()))
    threading.Thread(target=run_make, args=(jid, member, text.strip()), daemon=True).start()
    return remember_job(request, RedirectResponse(f"/make/{jid}", status_code=303), jid)


def run_make(jid, owner, text):
    t0 = time.time()
    keep_awake(15)
    sprite = None
    try:
        with db() as c:
            existing = [f"{r['title']}: {r['description']}" for r in c.execute("SELECT title, description FROM apps WHERE owner=?", (owner,))]
        st, spec = svc.builder("/spec", {"request": text, "owner": MEMBERS.get(owner, {}).get("name", "a guest"), "existing": existing})
        if st != 200:
            raise RuntimeError("the builder could not understand the request: " + json.dumps(spec)[:200])
        slug = re.sub(r"[^a-z0-9-]", "", (spec.get("slug") or "app").lower())[:24].strip("-") or "app"
        with db() as c:
            if c.execute("SELECT 1 FROM apps WHERE slug=?", (f"{owner}-{slug}",)).fetchone():
                slug = f"{slug}-{jid[:4]}"
        full = f"{owner}-{slug}"
        sprite = app_sprite_name(owner, slug)
        job_update(jid, step=f"forking a sealed computer for '{spec.get('title')}'")
        tmpl = APP_TEMPLATE.format(owner=owner if owner in MEMBERS else "guest")
        S.fork(tmpl, S.latest_checkpoint(tmpl) or "v1", sprite)
        job_update(jid, step="writing the app")
        st, files = svc.builder("/code", {"spec": spec, "kit_doc": KIT_DOC})
        if st != 200:
            raise RuntimeError("the builder could not write the app: " + json.dumps(files)[:200])
        errs, attempt = [], 0
        while True:
            err = static_scan(files.get("app_py", ""))
            if not err:
                write_version(sprite, "v1", files)
                start_app_service(sprite, owner, spec.get("needs_docs"))
                job_update(jid, step="starting it and running the checks" + (f" (repair {attempt})" if attempt else ""))
                time.sleep(2)
                errs = run_app_checks(sprite, files.get("checks"))
            else:
                errs = [err]
            if not errs or attempt >= 2:
                break
            attempt += 1
            job_update(jid, step=f"a check failed, asking the builder to fix it ({attempt} of 2)")
            st, files2 = svc.builder("/repair", {"spec": spec, "kit_doc": KIT_DOC, "files": files, "errors": "\n".join(errs)})
            if st != 200:
                break
            files = files2
        if errs:
            raise RuntimeError("the app failed its checks: " + errs[0])
        S.checkpoint(sprite, "v1", "first working version")
        expires = (datetime.now(TZ) + timedelta(hours=GUEST_APP_TTL_HOURS)).isoformat(timespec="seconds") if owner == "guest" else None
        about = files.get("about") or {}
        with db() as c:
            c.execute("INSERT INTO apps(slug,sprite,owner,title,description,needs_docs,current,versions,created,expires) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (full, sprite, owner, about.get("title") or spec.get("title"), about.get("description") or spec.get("description"), 1 if spec.get("needs_docs") else 0, "v1", 1, now(), expires))
        try:
            svc.remember(owner, "app-" + full, f"app {spec.get('title')}: {spec.get('description')}", {"kind": "app", "owner": owner, "level": "clear", "when": now()[:10]})
        except Exception:
            pass
        res = {"slug": full, "sprite": sprite, "title": about.get("title") or spec.get("title"), "attempts": attempt + 1, "seconds": round(time.time() - t0, 1)}
        job_update(jid, status="done", result=res, finished=now(), seconds=res["seconds"])
        event("make", owner, res, res["seconds"])
    except Exception as e:
        job_update(jid, status="failed", result={"error": str(e)[:600], "seconds": round(time.time() - t0, 1)}, finished=now(), seconds=round(time.time() - t0, 1))
        event("make_failed", owner, {"error": str(e)[:300]}, round(time.time() - t0, 1))
        if sprite:
            threading.Thread(target=lambda: _destroy(sprite), daemon=True).start()


@app.get("/make/{jid}", response_class=HTMLResponse)
def make_page(request: Request, jid: str):
    j = job_get(jid)
    if not j or not may_see(request, j):
        return render("message.html", request, title="Not available", text="That job does not exist, or it belongs to someone else.")
    j["request"] = json.loads(j["request"]) if j.get("request") else {}
    return render("make.html", request, job=j)


def get_app(slug, member):
    with db() as c:
        r = c.execute("SELECT * FROM apps WHERE slug=?", (slug,)).fetchone()
    if not r:
        return None
    a = dict(r)
    if a["owner"] != member and not MEMBERS.get(member, {}).get("admin"):
        return None
    return a


@app.api_route("/a/{slug}", methods=["GET"])
def app_root_redirect(slug: str):
    return RedirectResponse(f"/a/{slug}/", status_code=302)


@app.api_route("/a/{slug}/{path:path}", methods=["GET", "POST"])
async def app_proxy(request: Request, slug: str, path: str):
    member, guest = who(request)
    a = get_app(slug, member) if not guest else None
    if not a and guest:
        with db() as c:
            r = c.execute("SELECT * FROM apps WHERE slug=? AND owner='guest'", (slug,)).fetchone()
        a = dict(r) if r else None
    if not a:
        return render("message.html", request, title="Not your app", text="Only the member who asked for this app, and the family admin, can open it.")
    body = await request.body()
    url = svc.app_url(a["sprite"]) + "/" + path + (("?" + request.url.query) if request.url.query else "")
    headers = {"x-elf-base": f"/a/{slug}", "content-type": request.headers.get("content-type", "application/x-www-form-urlencoded")}
    st, data = svc.http(request.method, url, body if request.method == "POST" else None, headers, timeout=60, raw=True)
    if st == 0:
        return render("message.html", request, title="The app is waking up", text="Its computer was asleep. Try again in a few seconds.")
    if st == 303 or st == 302:
        return RedirectResponse(f"/a/{slug}/?msg=Saved.", status_code=303)
    ctype = "application/json" if path.startswith("elf/") else "text/html; charset=utf-8"
    return Response(content=data, status_code=st, media_type=ctype)


@app.get("/apps/{slug}/card", response_class=HTMLResponse)
def app_card(request: Request, slug: str):
    member, _ = who(request)
    a = get_app(slug, member)
    if not a:
        return render("message.html", request, title="Not your app", text="")
    facts = {"sprite": a["sprite"], "labels": [], "policy": None, "grants": [], "spend": None}
    try:
        g = S.get(a["sprite"])
        facts["labels"] = g.get("labels")
        facts["spend"] = g.get("spend_limit")
        facts["status"] = g.get("status")
        facts["policy"] = S.get_policy(a["sprite"])
        disc = S.discovery(a["sprite"]).get("data", {})
        facts["grants"] = [{"id": x.get("id"), "service": x.get("service_name"), "target": x.get("target")} for x in disc.get("service_grants", [])]
        facts["checkpoints"] = [c.get("id") for c in (S.checkpoints(a["sprite"]) or [])][-5:]
    except Exception as e:
        facts["error"] = str(e)[:200]
    with db() as c:
        changes = [dict(r) for r in c.execute("SELECT * FROM changes WHERE slug=? ORDER BY created DESC LIMIT 10", (slug,))]
    return render("card.html", request, app=a, facts=facts, changes=changes)


@app.post("/apps/{slug}/internet-test")
def internet_test(request: Request, slug: str):
    member, _ = who(request)
    a = get_app(slug, member)
    if not a:
        return JSONResponse({"error": "not your app"}, status_code=403)
    st, d = svc.http("GET", svc.app_url(a["sprite"]) + "/elf/internet-test", timeout=30)
    audit = None
    try:
        since = int((time.time() - 300) * 1000)
        audit = S.policy_audit(a["sprite"], since_ms=since)
    except Exception:
        pass
    return JSONResponse({"result": d, "audit": audit})


@app.post("/apps/{slug}/change")
async def change(request: Request, slug: str, text: str = Form("")):
    member, _ = who(request)
    a = get_app(slug, member)
    if not a or not text.strip():
        return RedirectResponse("/", status_code=303)
    cid = uuid.uuid4().hex[:8]
    with db() as c:
        c.execute("INSERT INTO changes(id,slug,owner,request,status,created) VALUES(?,?,?,?,?,?)", (cid, slug, member, text.strip()[:2000], "building", now()))
    threading.Thread(target=run_change, args=(cid, a, text.strip()), daemon=True).start()
    return RedirectResponse(f"/apps/{slug}/change/{cid}", status_code=303)


def run_change(cid, a, text):
    keep_awake(15)
    sprite, slug = a["sprite"], a["slug"]
    n = int(a["versions"]) + 1
    preview = f"{sprite}-pv{n}"[:60]
    try:
        S.checkpoint(sprite, f"pre-v{n}", "before change " + cid)
        S.fork(sprite, f"pre-v{n}", preview)
        cur = S.exec(sprite, f"cat /home/sprite/app/versions/{a['current']}/app.py", timeout_ms=30000)["stdout"]
        spec = json.loads(S.exec(sprite, f"cat /home/sprite/app/versions/{a['current']}/about.json", timeout_ms=30000)["stdout"] or "{}")
        st, files = svc.builder("/code", {"spec": spec, "kit_doc": KIT_DOC, "previous_code": cur, "change": text})
        if st != 200:
            raise RuntimeError("the builder could not write the change: " + json.dumps(files)[:200])
        errs, attempt = [], 0
        while True:
            err = static_scan(files.get("app_py", ""))
            if not err:
                write_version(preview, f"v{n}", files)
                start_app_service(preview, a["owner"], a["needs_docs"])
                time.sleep(2)
                errs = run_app_checks(preview, files.get("checks"))
            else:
                errs = [err]
            if not errs or attempt >= 2:
                break
            attempt += 1
            st, files2 = svc.builder("/repair", {"spec": spec, "kit_doc": KIT_DOC, "files": files, "errors": "\n".join(errs)})
            if st != 200:
                break
            files = files2
        if errs:
            raise RuntimeError(errs[0])
        S.write_file(preview, "/home/sprite/app/pending.json", json.dumps(files))
        with db() as c:
            c.execute("UPDATE changes SET status='ready', preview=?, version=? WHERE id=?", (preview, f"v{n}", cid))
        event("change_ready", a["owner"], {"slug": slug, "version": f"v{n}"})
    except Exception as e:
        with db() as c:
            c.execute("UPDATE changes SET status='failed', error=? WHERE id=?", (str(e)[:500], cid))
        threading.Thread(target=lambda: _destroy(preview), daemon=True).start()


@app.get("/apps/{slug}/change/{cid}", response_class=HTMLResponse)
def change_page(request: Request, slug: str, cid: str):
    member, _ = who(request)
    a = get_app(slug, member)
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=?", (cid,)).fetchone()
    if not a or not ch:
        return render("message.html", request, title="Not found", text="")
    return render("change.html", request, app=a, change=dict(ch))


@app.get("/changes/{cid}.json")
def change_json(request: Request, cid: str):
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=?", (cid,)).fetchone()
    ok = ch and get_app(ch["slug"], who(request)[0])
    return JSONResponse(dict(ch)) if ok else JSONResponse({"status": "missing"}, status_code=404)


@app.api_route("/pv/{cid}/{path:path}", methods=["GET", "POST"])
async def preview_proxy(request: Request, cid: str, path: str):
    member, _ = who(request)
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=?", (cid,)).fetchone()
    if not ch or not ch["preview"] or not get_app(ch["slug"], member):
        return render("message.html", request, title="Not found", text="")
    body = await request.body()
    url = svc.app_url(ch["preview"]) + "/" + path + (("?" + request.url.query) if request.url.query else "")
    st, data = svc.http(request.method, url, body if request.method == "POST" else None, {"x-elf-base": f"/pv/{cid}", "content-type": request.headers.get("content-type", "application/x-www-form-urlencoded")}, timeout=60, raw=True)
    if st in (302, 303):
        return RedirectResponse(f"/pv/{cid}/?msg=Saved.", status_code=303)
    return Response(content=data, status_code=st or 502, media_type="text/html; charset=utf-8")


@app.post("/apps/{slug}/change/{cid}/decide")
def decide(request: Request, slug: str, cid: str, keep: str = Form("no")):
    member, _ = who(request)
    a = get_app(slug, member)
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=? AND status='ready'", (cid,)).fetchone()
    if not a or not ch:
        return RedirectResponse(f"/apps/{slug}/card", status_code=303)
    if keep == "yes":
        try:
            files = json.loads(S.exec(ch["preview"], "cat /home/sprite/app/pending.json", timeout_ms=30000)["stdout"])
            write_version(a["sprite"], ch["version"], files)
            S.restart_service(a["sprite"], "http")
            time.sleep(2)
            errs = run_app_checks(a["sprite"], files.get("checks"))
            if errs:
                S.write_file(a["sprite"], "/home/sprite/app/current", a["current"])
                S.restart_service(a["sprite"], "http")
                raise RuntimeError(errs[0])
            S.checkpoint(a["sprite"], ch["version"], "kept change " + cid)
            with db() as c:
                c.execute("UPDATE apps SET current=?, versions=versions+1, last_change=? WHERE slug=?", (ch["version"], now(), slug))
                c.execute("UPDATE changes SET status='kept', decided=? WHERE id=?", (now(), cid))
            event("change_kept", member, {"slug": slug, "version": ch["version"]})
        except Exception as e:
            with db() as c:
                c.execute("UPDATE changes SET status='failed', error=?, decided=? WHERE id=?", ("could not apply to the live app: " + str(e)[:300], now(), cid))
    else:
        with db() as c:
            c.execute("UPDATE changes SET status='rejected', decided=? WHERE id=?", (now(), cid))
        event("change_rejected", member, {"slug": slug})
    threading.Thread(target=lambda: _destroy(ch["preview"]), daemon=True).start()
    return RedirectResponse(f"/apps/{slug}/card", status_code=303)


@app.post("/apps/{slug}/undo")
def undo(request: Request, slug: str, how: str = Form("last")):
    member, _ = who(request)
    a = get_app(slug, member)
    if not a:
        return RedirectResponse("/", status_code=303)
    try:
        if how == "last":
            vs = sorted(json.loads(S.exec(a["sprite"], "ls /home/sprite/app/versions | python3 -c 'import sys,json; print(json.dumps(sys.stdin.read().split()))'", timeout_ms=30000)["stdout"]), key=lambda v: int(v[1:]))
            i = vs.index(a["current"]) if a["current"] in vs else len(vs) - 1
            if i > 0:
                S.write_file(a["sprite"], "/home/sprite/app/current", vs[i - 1])
                S.restart_service(a["sprite"], "http")
                with db() as c:
                    c.execute("UPDATE apps SET current=? WHERE slug=?", (vs[i - 1], slug))
                event("undo", member, {"slug": slug, "to": vs[i - 1]})
        else:
            night = S.latest_checkpoint(a["sprite"], prefix="night-")
            if night:
                S.restore(a["sprite"], night)
                cur = S.exec(a["sprite"], "cat /home/sprite/app/current", timeout_ms=30000)["stdout"].strip() or "v1"
                with db() as c:
                    c.execute("UPDATE apps SET current=? WHERE slug=?", (cur, slug))
                event("restore", member, {"slug": slug, "checkpoint": night})
    except Exception as e:
        event("undo_failed", member, {"slug": slug, "error": str(e)[:200]})
    return RedirectResponse(f"/apps/{slug}/card", status_code=303)


@app.post("/apps/{slug}/handon")
def handon(request: Request, slug: str, to: str = Form("guest")):
    member, _ = who(request)
    a = get_app(slug, member)
    if not a or to not in MEMBERS:
        return RedirectResponse("/", status_code=303)
    new_slug = f"{to}-{slug.split('-', 1)[1]}-copy"
    sprite = app_sprite_name(to, slug.split("-", 1)[1] + "-copy")
    try:
        S.checkpoint(a["sprite"], f"handon-{uuid.uuid4().hex[:4]}", "copy for " + to)
        # copies start from the receiver's template so labels are the receiver's, then get the code only
        tmpl = APP_TEMPLATE.format(owner=to)
        S.fork(tmpl, S.latest_checkpoint(tmpl) or "v1", sprite)
        files = {"app_py": S.exec(a["sprite"], f"cat /home/sprite/app/versions/{a['current']}/app.py", timeout_ms=30000)["stdout"],
                 "checks": json.loads(S.exec(a["sprite"], f"cat /home/sprite/app/versions/{a['current']}/checks.json", timeout_ms=30000)["stdout"] or "[]"),
                 "about": json.loads(S.exec(a["sprite"], f"cat /home/sprite/app/versions/{a['current']}/about.json", timeout_ms=30000)["stdout"] or "{}")}
        write_version(sprite, "v1", files)
        start_app_service(sprite, to, a["needs_docs"])
        with db() as c:
            c.execute("INSERT OR REPLACE INTO apps(slug,sprite,owner,title,description,needs_docs,current,versions,created) VALUES(?,?,?,?,?,?,?,?,?)", (new_slug, sprite, to, a["title"], a["description"], a["needs_docs"], "v1", 1, now()))
        event("handon", member, {"from": slug, "to": to})
    except Exception as e:
        event("handon_failed", member, {"error": str(e)[:200]})
    return RedirectResponse("/", status_code=303)


# ------------------------------------------------------------------ board (admin)
@app.get("/board", response_class=HTMLResponse)
def board(request: Request):
    member, guest = who(request)
    if not MEMBERS.get(member, {}).get("admin"):
        return render("message.html", request, title="Family board", text="Only the family admin can see the board.")
    with db() as c:
        apps = [dict(r) for r in c.execute("SELECT * FROM apps WHERE owner!='guest' ORDER BY owner, created")]
        week = (datetime.now(TZ) - timedelta(days=7)).isoformat()
        checks = [dict(r) for r in c.execute("SELECT id, kind, owner, result, created, seconds FROM jobs WHERE kind='check' AND created>? ORDER BY created DESC", (week,))]
        events = [dict(r) for r in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT 40")]
        makes = c.execute("SELECT status, COUNT(*) n FROM jobs WHERE kind='make' GROUP BY status").fetchall()
    for a in apps:
        st, d = svc.http("GET", svc.app_url(a["sprite"]) + "/elf/summary", timeout=20)
        a["summary"] = d if st == 200 and isinstance(d, dict) else {}
    for ch in checks:
        ch["result"] = json.loads(ch["result"]) if ch.get("result") else {}
    counts = {}
    for ch in checks:
        lv = (ch["result"].get("verdict") or {}).get("level", "unknown")
        counts.setdefault(ch["owner"], {}).setdefault(lv, 0)
        counts[ch["owner"]][lv] += 1
    sprites = []
    try:
        for s in S.list():
            sprites.append({"name": s.get("name"), "status": s.get("status"), "spend": (s.get("spend_limit") or {}).get("current_month_spend_cents")})
    except Exception:
        pass
    return render("board.html", request, apps=apps, checks=checks[:30], counts=counts, events=events, makes={r["status"]: r["n"] for r in makes}, sprites=sprites)


# ------------------------------------------------------------------ scheduled jobs (called by Sprite automations)
@app.post("/jobs/mail")
def job_mail(request: Request):
    if not local_only(request):
        return JSONResponse({"error": "not available"}, status_code=403)
    done = []
    family = {m["email"]: k for k, m in MEMBERS.items() if m["email"]}
    for msg in svc.mail_list(20):
        mid = msg.get("message_id") or msg.get("id")
        if not mid:
            continue
        with db() as c:
            if c.execute("SELECT 1 FROM mail WHERE message_id=?", (mid,)).fetchone():
                continue
            c.execute("INSERT INTO mail(message_id, seen) VALUES(?,?)", (mid, now()))
        full = svc.mail_get(mid) or msg
        sender = (full.get("from") or full.get("from_") or "")
        if isinstance(sender, list):
            sender = sender[0] if sender else ""
        addr = re.search(r"[\w.+-]+@[\w.-]+", str(sender))
        addr = addr.group(0).lower() if addr else ""
        owner = family.get(addr)
        if not owner:
            continue
        text = full.get("text") or re.sub(r"<[^>]+>", " ", full.get("html") or "")
        forwarded = f"From: {sender}\nSubject: {full.get('subject','')}\n\n{text}"
        jid = uuid.uuid4().hex[:10]
        req = {"kind": "email", "text": forwarded[:20000], "file": None, "via": "mail"}
        atts = full.get("attachments") or []
        if atts:
            a0 = atts[0]
            b = svc.mail_attachment(mid, a0.get("attachment_id") or a0.get("id"))
            if b:
                name = re.sub(r"[^A-Za-z0-9._-]", "_", a0.get("filename") or "attachment")[:80]
                open(os.path.join(DATA, "uploads", f"{jid}_{name}"), "wb").write(b)
                req.update({"kind": "file", "file": name, "email_text": forwarded[:20000]})
        with db() as c:
            c.execute("INSERT INTO jobs(id,kind,owner,status,step,request,created) VALUES(?,?,?,?,?,?,?)", (jid, "check", owner, "running", "starting", json.dumps(req), now()))
            c.execute("UPDATE mail SET job=? WHERE message_id=?", (jid, mid))
        run_check(jid, owner, req)
        j = job_get(jid)
        spoken = (j.get("result") or {}).get("spoken") or "Elf could not check this."
        svc.mail_send(addr, "Re: " + (full.get("subject") or "your message"), f"{spoken}\n\nDetails: {PUBLIC_URL}/check/{jid}\n\nElf, the family's computer.", reply_to_id=mid)
        done.append(jid)
    return JSONResponse({"processed": done})


@app.post("/jobs/nightly")
def job_nightly(request: Request):
    if not local_only(request):
        return JSONResponse({"error": "not available"}, status_code=403)
    out = {"checkpointed": [], "deleted": [], "errors": []}
    stamp = datetime.now(TZ).strftime("night-%Y%m%d")
    with db() as c:
        apps = [dict(r) for r in c.execute("SELECT * FROM apps")]
    for a in apps:
        try:
            if a.get("expires") and a["expires"] < now():
                S.delete(a["sprite"])
                with db() as c:
                    c.execute("DELETE FROM apps WHERE slug=?", (a["slug"],))
                out["deleted"].append(a["sprite"])
                continue
            S.checkpoint(a["sprite"], stamp, "nightly")
            out["checkpointed"].append(a["sprite"])
        except Exception as e:
            out["errors"].append(f"{a['sprite']}: {str(e)[:100]}")
    try:
        cutoff = time.time() - 86400
        for s in S.list():
            n = s.get("name", "")
            if (n.startswith("hm-x-check-") or "-pv" in n) and n not in [a["sprite"] for a in apps]:
                created = s.get("created_at") or ""
                try:
                    ts = datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()
                except Exception:
                    ts = 0
                if ts < cutoff:
                    S.delete(n)
                    out["deleted"].append(n)
    except Exception as e:
        out["errors"].append(str(e)[:100])
    with db() as c:
        day = datetime.now(TZ).strftime("%Y-%m-%d")
        rows = [dict(r) for r in c.execute("SELECT kind, owner, COUNT(*) n, AVG(seconds) s FROM jobs WHERE created LIKE ? GROUP BY kind, owner", (day + "%",))]
    report = {"day": day, "jobs": rows, "apps": len(apps), **out}
    try:
        svc.records_upload("son", f"elf-scorecard-{day}.json", json.dumps(report, indent=1).encode())
    except Exception:
        pass
    event("nightly", "son", report)
    return JSONResponse(report)


@app.get("/health")
def health():
    return {"ok": True, "gateways": {p: bool(svc.gateway(p)) for p in ("deepgram", "pinecone", "agentmail", "custom_api")}, "public_url": PUBLIC_URL}
