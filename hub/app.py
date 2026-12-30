"""Elvin hub: the family's front door. Public URL, sign-in, voice, and the two verbs.

Hey Elvin, is this legit?   -> a throwaway Sprite opens the thing, code decides, the member hears the verdict
Hey Elvin, make me an app   -> a sealed Sprite per app, built by the builder, checked by code before it is shown
"""
import textwrap, base64, hashlib, hmac, json, os, re, secrets, sqlite3, subprocess, threading, time, uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, quote, urlencode

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, UploadFile, File, Form
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

import breakout
import papers
import services as svc
from router import route, classify_input, check_path, from_mail
from kit import openpage
from spritesapi import Sprites, ApiError

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
for d in ("shots", "audio", "uploads"):
    os.makedirs(os.path.join(DATA, d), exist_ok=True)
DB = os.path.join(DATA, "hub.db")
KIT_DOC = open(os.path.join(HERE, "kit", "KIT.md")).read()
KIT_PY = open(os.path.join(HERE, "kit", "kit.py")).read()
OPEN_DOC = open(os.path.join(HERE, "kit", "OPEN.md")).read()
SERVE_PY = open(os.path.join(HERE, "kit", "serve.py")).read()

SECRET = os.environ.get("HUB_SESSION_SECRET", "dev").encode()
PUBLIC_URL = os.environ.get("HUB_PUBLIC_URL", "").rstrip("/")
TZ = timezone(timedelta(hours=5, minutes=30)) if os.environ.get("HUB_TIMEZONE", "Asia/Kolkata") == "Asia/Kolkata" else timezone.utc
GUEST_BUILDS_PER_DAY = int(os.environ.get("GUEST_BUILDS_PER_DAY", "20"))
GUEST_CHECKS_PER_IP = int(os.environ.get("GUEST_CHECKS_PER_IP", "8"))
MAX_UPLOAD = 20 * 1024 * 1024
GUEST_APP_TTL_HOURS = int(os.environ.get("GUEST_APP_TTL_HOURS", "24"))
also = lambda k: [a.strip().lower() for a in os.environ.get(k + "_MAIL_ALSO", "").split(",") if "@" in a]  # other addresses they may write to Elvin from. These cannot sign in
MEMBERS = {
    "dad": {"email": os.environ.get("DAD_EMAIL", "").lower(), "also": also("DAD"), "name": os.environ.get("DAD_NAME") or "Second member", "lang": os.environ.get("DAD_LANGUAGE", "en"), "docs": True},
    "mum": {"email": os.environ.get("MUM_EMAIL", "").lower(), "also": also("MUM"), "name": os.environ.get("MUM_NAME") or "Third member", "lang": os.environ.get("MUM_LANGUAGE", "en"), "docs": True},
    "son": {"email": os.environ.get("SON_EMAIL", "").lower(), "also": also("SON"), "name": os.environ.get("SON_NAME") or "Me", "lang": os.environ.get("SON_LANGUAGE", "en"), "docs": True, "admin": True},
}
CURRENCY = os.environ.get("CURRENCY", "₹")
S = Sprites(os.environ.get("HUB_SPRITES_TOKEN") or os.environ.get("SPRITES_TOKEN"))
CHECK_TEMPLATES = {"open": ("hm-x-template-check", None), "sealed": ("hm-x-template-check-sealed", None)}
APP_TEMPLATE = "hm-x-template-app-{owner}"
LEVEL_WORDS = {"danger": "Do not trust this", "caution": "Be careful", "clear": "Nothing suspicious found", "unknown": "Could not check"}



@asynccontextmanager
async def lifespan(_):
    threading.Thread(target=pick_up_jobs, daemon=True).start()
    yield


app = FastAPI(lifespan=lifespan)
@app.middleware("http")
async def same_site(request: Request, call_next):
    """Forms are only taken from this site's own pages. App frames under /x/ carry a pass instead and have no origin."""
    o = request.headers.get("origin")
    if request.method == "POST" and o and PUBLIC_URL and o != PUBLIC_URL.rstrip("/") and not request.url.path.startswith("/x/"):
        return PlainTextResponse("That was sent from another site, so it was not accepted.", status_code=403)
    return await call_next(request)


app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
env = Environment(loader=FileSystemLoader(os.path.join(HERE, "templates")), autoescape=select_autoescape(["html"]))
env.globals.update(LEVEL_WORDS=LEVEL_WORDS, MEMBERS=MEMBERS, CURRENCY=CURRENCY,
                   asset_v=max(int(os.path.getmtime(os.path.join(HERE, "static", f))) for f in os.listdir(os.path.join(HERE, "static"))))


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
    CREATE TABLE IF NOT EXISTS ai_use(slug TEXT, day TEXT, n INTEGER DEFAULT 0, PRIMARY KEY(slug, day));
    CREATE TABLE IF NOT EXISTS profiles(member TEXT PRIMARY KEY, age TEXT, about TEXT, style TEXT, text TEXT, updated TEXT);
    CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, slug TEXT, member TEXT, text TEXT, at TEXT, every TEXT, last TEXT);
    CREATE TABLE IF NOT EXISTS papers(id TEXT PRIMARY KEY, owner TEXT, shared INTEGER DEFAULT 0, box_id TEXT, name TEXT, sha256 TEXT, title TEXT, holder TEXT, facts TEXT, places TEXT, pages INTEGER, created TEXT);
    CREATE TABLE IF NOT EXISTS mail(message_id TEXT PRIMARY KEY, seen TEXT, job TEXT);
    """)
    for t in ("apps", "changes"):
        if "plan" not in [r[1] for r in c.execute(f"PRAGMA table_info({t})")]:
            c.execute(f"ALTER TABLE {t} ADD COLUMN plan TEXT")


def now():
    return datetime.now(TZ).isoformat(timespec="seconds")


def event(kind, owner, detail, seconds=None):
    with db() as c:
        c.execute("INSERT INTO events(time,kind,owner,detail,seconds) VALUES(?,?,?,?,?)", (now(), kind, owner, json.dumps(detail)[:2000], seconds))


def job_update(jid, **kw):
    """False when its owner has stopped the job. A stopped job stays stopped, whatever its worker still reports."""
    with db() as c:
        sets = ", ".join(f"{k}=?" for k in kw)
        return bool(c.execute(f"UPDATE jobs SET {sets} WHERE id=? AND status!='stopped'", [json.dumps(v) if isinstance(v, (dict, list)) else v for v in kw.values()] + [jid]).rowcount)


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
    resp.set_cookie("elvin_s", f"{v}:{sign(v)}", max_age=30 * 86400, httponly=True, samesite="lax", secure=bool(PUBLIC_URL.startswith("https")))


def who(request: Request):
    """Returns (member_key, is_guest). Guests get a stable cookie id."""
    c = request.cookies.get("elvin_s", "")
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
        total_apps = c.execute("SELECT COUNT(*) FROM jobs WHERE kind='make' AND owner='guest' AND status!='failed' AND created LIKE ?", (day + "%",)).fetchone()[0]
        if what == "check" and row["checks"] >= GUEST_CHECKS_PER_IP:
            return False, f"Guests can run {GUEST_CHECKS_PER_IP} checks a day. Come back tomorrow."
        if what == "make" and row["apps"] >= 1:
            return False, "Guests can make one app a day, and yours is already made. You can still check things."
        if what == "make" and total_apps >= GUEST_BUILDS_PER_DAY:
            return False, "The guest workshop is full for today. Please come back tomorrow."
        c.execute(f"UPDATE guests SET {what + 's' if what == 'check' else 'apps'}={what + 's' if what == 'check' else 'apps'}+1 WHERE key=? AND day=?", (key, day))
    return True, ""


def my_jobs(request):
    """Job ids this browser started, kept in a signed cookie. Used for guests, who have no account."""
    ids, _, sig = request.cookies.get("elvin_mine", "").rpartition(":")
    return ids.split(".") if ids and hmac.compare_digest(sign(ids), sig) else []


def remember_job(request, resp, jid):
    ids = ".".join(([jid] + my_jobs(request))[:20])
    resp.set_cookie("elvin_mine", f"{ids}:{sign(ids)}", max_age=7 * 86400, httponly=True, samesite="lax", secure=PUBLIC_URL.startswith("https"))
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
def landing(request: Request):
    return render("landing.html", request)


AGE_WORDS = {"": "Rather not say", "little": "Under 6", "child": "6 to 12", "teen": "13 to 19", "adult": "20 to 59", "older": "60 or over"}
STYLE_WORDS = {"": "Let Elvin choose for each app", "storybook": "Illustrated and playful", "atlas": "Like a magazine, with photographs", "studio": "Plain and compact"}


def profile(member):
    with db() as c:
        r = c.execute("SELECT age, about, style, text FROM profiles WHERE member=?", (member,)).fetchone()
    return dict(r) if r else {}


def profile_text(member):
    """What a member wrote about themselves, for the planner. Empty for guests and for a member who wrote nothing."""
    p = profile(member) if member in MEMBERS else {}
    return " ".join(x for x in (p.get("age") and f"Age: {AGE_WORDS[p['age']]}.", p.get("about") and f"In their words: {p['about']}", p.get("style") and f"Look they like for apps they use themselves: {p['style']}.", p.get("text") == "large" and "They want large text.") if x)


@app.get("/me", response_class=HTMLResponse)
def about_me(request: Request):
    member, guest = who(request)
    if guest:
        return RedirectResponse("/auth/login", status_code=303)
    return render("me.html", request, p=profile(member), ages=AGE_WORDS, styles=STYLE_WORDS, saved="saved" in request.query_params, failed="failed" in request.query_params)


@app.post("/me")
def save_me(request: Request, age: str = Form(""), about: str = Form(""), style: str = Form(""), text: str = Form("")):
    member, guest = who(request)
    page = "x-elvin" not in request.headers  # sent by the form itself, when the page's script did not run
    if guest:
        return RedirectResponse("/auth/login", status_code=303) if page else JSONResponse({"error": "You are signed out, so this was not saved. Sign in again, then save."}, status_code=401)
    try:
        save_profile(member, age, about, style, text)
    except Exception as e:
        event("profile_failed", member, {"error": str(e)[:200]})
        return RedirectResponse("/me?failed=1", status_code=303) if page else JSONResponse({"error": "That was not saved. Please try again in a minute."}, status_code=500)
    return RedirectResponse("/me?saved=1", status_code=303) if page else JSONResponse({"ok": True})


ABOUT_MAX = 1500


def save_profile(member, age="", about="", style="", text=""):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO profiles(member,age,about,style,text,updated) VALUES(?,?,?,?,?,?)",
                  (member, age if age in AGE_WORDS else "", re.sub(r"[^\S\n]+", " ", re.sub(r"\n{3,}", "\n\n", about.replace("\r", ""))).strip()[:ABOUT_MAX], style if style in STYLE_WORDS else "", "large" if text == "large" else "", now()))


NOT_YOURS = "Only the person who asked for this app, and the admin, can open this page. If that is you, sign in first."


def try_page(request, job=None):
    """The workspace: conversation on the left, result on the right."""
    member, guest = who(request)
    with db() as c:
        apps = [dict(r) for r in c.execute("SELECT slug, title, description FROM apps WHERE owner=? ORDER BY created DESC", (member,))]
        built = [dict(r) for r in c.execute("SELECT id, owner, result FROM jobs WHERE kind='make' AND status='done' AND owner=?", (member,))]
        rows = [dict(r) for r in c.execute("SELECT id, kind, owner, status, request, result, created FROM jobs WHERE owner=? ORDER BY created DESC LIMIT ?", (member, 500 if guest else 12))]
    covers = {json.loads(r["result"] or "{}").get("slug"): r["id"] for r in built if may_see(request, r)}  # the picture from each app's own test
    if guest:  # a guest's app is found by the browser that made it
        apps = [a for a in apps if a["slug"] in covers]
    for a in apps:
        a["cover"] = covers.get(a["slug"], "") if os.path.exists(os.path.join(DATA, "shots", covers.get(a["slug"], "-") + ".jpg")) else ""
    recent = []
    for r in [x for x in rows if may_see(request, x)][:12]:
        req, res = json.loads(r["request"] or "{}"), json.loads(r["result"] or "{}")
        recent.append({"id": r["id"], "kind": r["kind"], "title": textwrap.shorten(req.get("file") or req.get("text") or "", 74, placeholder="…"), "status": r["status"],
                       "level": (res.get("verdict") or {}).get("level")})
    return render("try.html", request, apps=apps, recent=recent, start=job["id"] if job else "", papers=[paper_view(p, member) for p in papers_for(member)], known=bool(profile_text(member)))


@app.get("/try", response_class=HTMLResponse)
def try_it(request: Request):
    return try_page(request)


@app.get("/auth/login")
def login(request: Request):
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    resp = RedirectResponse(svc.workos_authorize_url(PUBLIC_URL + "/auth/callback", challenge, state), status_code=302)
    resp.set_cookie("elvin_pkce", f"{verifier}:{state}", max_age=600, httponly=True, samesite="lax")
    return resp


@app.get("/auth/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    pk = request.cookies.get("elvin_pkce", "").split(":")
    if error or len(pk) != 2 or pk[1] != state or not code:
        return render("message.html", request, title="Sign-in did not complete", text="Nothing was changed. Press Sign in to try again, or carry on as a guest.")
    st, d = svc.workos_exchange(code, pk[0])
    if st != 200:
        event("signin_failed", "guest", {"status": st, "error": str(d.get("error") or d.get("code") or "")[:80]})
        return render("message.html", request, title="Sign-in did not complete", text="The sign-in service did not accept the code. Please press Sign in and try again.")
    email = ((d.get("user") or {}).get("email") or "").lower()
    member = next((k for k, m in MEMBERS.items() if m["email"] and m["email"] == email), None)
    if not member:
        return render("message.html", request, title="This email has no account", text="Only invited people can sign in. Guests can still use the page without signing in.")
    resp = RedirectResponse("/try", status_code=302)
    set_session(resp, member)
    resp.delete_cookie("elvin_pkce")
    event("signin", member, {"email": email})
    return resp


@app.get("/auth/logout")
def logout():
    resp = RedirectResponse("/", status_code=302)
    resp.delete_cookie("elvin_s")
    return resp


# ------------------------------------------------------------------ voice
@app.post("/elvin/voice")
async def voice(request: Request, audio: UploadFile = File(...)):
    member, _ = who(request)
    data = await audio.read()
    text, err = svc.transcribe(data, audio.content_type or "audio/webm", MEMBERS.get(member, {}).get("lang", "en"))
    return JSONResponse({"transcript": text, "error": err})


@app.post("/elvin/voice-fill")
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


@app.get("/elvin/speak")
def speak(text: str, response: Response):
    key = hashlib.sha256(text.encode()).hexdigest()[:24]
    p = os.path.join(DATA, "audio", key + ".mp3")
    if not os.path.exists(p):
        b = svc.speak(text)
        if not b:
            return PlainTextResponse("voice not available", status_code=503)
        open(p, "wb").write(b)
    return FileResponse(p, media_type="audio/mpeg")


@app.exception_handler(404)
async def not_found(request: Request, exc):
    if "text/html" in request.headers.get("accept", "") and not request.url.path.startswith(("/a/", "/x/", "/pv/")):
        r = render("message.html", request, title="There is no page here", text="The address may be mistyped, or the page has been removed.")
        r.status_code = 404
        return r
    return JSONResponse({"detail": "Not Found"}, status_code=404)


# ------------------------------------------------------------------ checks
def talk(request, member, guest, text, history, turn=""):
    """Anything that is not plainly a check, an app or an offer goes to the model, with the facts this person may know. It answers, or says which of the two it is."""
    if not spend("chat-" + (guest_key(request) if guest else member), 1, 25 if guest else 200) or guest and not spend("chat-guests", 1, 400):
        return {"do": "limit"}
    try:
        said = [{"who": "you" if h.get("who") == "elvin" else "person", "text": str(h.get("text") or "")[:600]} for h in json.loads(history or "[]")[-10:]]
    except (ValueError, AttributeError, TypeError):
        said = []
    facts = {"today": datetime.now(TZ).strftime("%A %d %B %Y, %H:%M"), "signed_in": not guest, "links_that_work": ["signin"] if guest else ["about"] + (["board"] if MEMBERS[member].get("admin") else [])}
    facts["saved_papers"] = [{"title": p["title"], "holder": p["holder"], "from": "a made-up sample" if p["owner"] == "sample" else "their own" if p["owner"] == member else MEMBERS[p["owner"]]["name"] + " shared it"} for p in papers_for(member)]
    if guest:
        facts["note"] = "A guest. Nothing is known about them except this conversation. Guests may make one app a day, and it is deleted after a day."
    else:
        with db() as c:
            apps = [dict(r) for r in c.execute("SELECT slug, title, description, substr(created,1,10) made, needs_docs reads_documents FROM apps WHERE owner=? ORDER BY created DESC LIMIT 30", (member,))]
            jobs = [dict(r) for r in c.execute("SELECT kind, status, request, result, created FROM jobs WHERE owner=? ORDER BY created DESC LIMIT 8", (member,))]
        recent = []
        for j in jobs:
            req, res = json.loads(j["request"] or "{}"), json.loads(j["result"] or "{}")
            recent.append({"when": j["created"][:16].replace("T", " "), "what": "asked for an app" if j["kind"] == "make" else "checked something", "asked": str(req.get("text") or req.get("file") or "")[:160], "outcome": res.get("level_word") or ("built" if j["status"] == "done" else j["status"]), **({"why": str(res["error"])[:250]} if res.get("error") and j["kind"] == "make" else {})})
        facts.update({"name": MEMBERS[member]["name"], "about_them": profile_text(member) or "They have not filled in their profile.", "their_apps": apps, "recent": recent,
                      "kept": "I keep what they write in their profile, their apps, and what they asked me to check or build. " + ("They are the admin and can see the activity page." if MEMBERS[member].get("admin") else "Other members cannot see it, but the admin sees a page of checks and apps.") + " If something dangerous reaches two members, the second is told that someone else was sent it too, without saying who.",
                      "documents": "I answer from saved_papers when asked: those they approved, and those shared with them. I never say whether anyone has papers that are not shared."})
    try:
        st, d = svc.builder("/chat", {"text": text[:4000], "history": said, "facts": facts, "job": turn}, timeout=60)
    except Exception:
        return None
    if TURNS.get(turn) == "stopped":  # nothing from a stopped answer is remembered
        return None
    if st != 200 or not isinstance(d, dict) or not str(d.get("reply") or "").strip():
        return None
    links = []
    for l in [str(x) for x in (d.get("links") or [])][:4]:
        mine = next((x for x in (facts.get("their_apps") or []) if l == "app:" + x["slug"]), None)
        if mine:
            links.append({"label": "Open " + mine["title"], "href": f"/a/{mine['slug']}/"})
        elif l == "about" and not guest:
            links.append({"label": "Your profile", "href": "/me"})
        elif l == "signin" and guest:
            links.append({"label": "Sign in", "href": "/auth/login"})
        elif l == "board" and MEMBERS.get(member, {}).get("admin"):
            links.append({"label": "Activity", "href": "/board"})
        else:
            ch = next((x for x in (facts.get("their_apps") or []) if l == "change:" + x["slug"]), None)
            if ch:
                links.append({"label": "Update " + ch["title"], "href": f"/apps/{ch['slug']}/card"})
    fact = re.sub(r"\s+", " ", str(d.get("remember") or "")).strip()[:200]
    if fact and not guest:
        p = profile(member)
        if fact.lower() not in (p.get("about") or "").lower():
            about, old = p.get("about") or "", str(d.get("replaces") or "").strip()
            if len(old) > 3 and old in about:  # an outdated sentence gives way to the new one
                about = re.sub(r" {2,}", " ", about.replace(old, " ", 1))
            if len(about.strip()) + len(fact) + 1 > ABOUT_MAX:  # the box is full, so say so and keep what they wrote
                d["reply"] = "I could not save that, because your profile is full. You can shorten it there, then tell me again."
            else:
                save_profile(member, p.get("age") or "", (about.strip() + " " + fact).strip(), p.get("style") or "", p.get("text") or "")
        if not any(l["href"] == "/me" for l in links):
            links.append({"label": "See what I saved", "href": "/me"})
    return {"do": d.get("do"), "reply": str(d["reply"]).strip()[:1500], "request": str(d.get("request") or "").strip()[:2000], "links": links}


@app.post("/ask")
async def ask(request: Request, text: str = Form(""), prev: str = Form(""), history: str = Form(""), turn: str = Form(""), upload: UploadFile = File(None)):
    """One entry point for everything a person can say or send. Code decides what it is, see router.py."""
    member, guest = who(request)
    turn = turn_name(turn)
    data = await upload.read() if upload and upload.filename else b""
    if len(data) > MAX_UPLOAD:
        return JSONResponse({"state": "reply", "reply": "That file is over 20 MB. Please send a smaller one."})
    if upload and upload.filename and not data:
        return JSONResponse({"state": "reply", "reply": "That file is empty, so there is nothing to look at. Try attaching it again."})
    name = re.sub(r"[^A-Za-z0-9._-]", "_", upload.filename)[-80:] if data else None
    if not data and papers.is_question(text):
        out = await run_in_threadpool(ask_papers, request, member, guest, text.strip()[:600], turn)
        if out:
            return JSONResponse(out)
    r = route(text[:20000], name, prev[:4000])
    if r.get("talk"):
        t = await run_in_threadpool(talk, request, member, guest, text, history[:20000], turn)
        if t and t["do"] == "limit":
            if r["do"] == "ask":
                return JSONResponse({"state": "limit", "reply": "That is all the questions I can answer today. " + ("If you have an account, sign in and carry on. " if guest else "") + "You can still paste something to check, or describe an app."})
        elif t and t["do"] == "papers":
            out = await run_in_threadpool(ask_papers, request, member, guest, t["request"] or text, turn)
            return JSONResponse(out or {"state": "reply", "reply": "I have no saved paper that I can look in for that. Attach one and say “add this to my records”.", "keep": ""})
        elif t and t["do"] == "make":
            r = {"do": "make", "text": t["request"] or text}
        elif t and t["do"] == "check":
            r = r if r["do"] == "check" else {"do": "check", "kind": classify_input(text, None), "text": text[:20000]}
        elif t:
            return JSONResponse({"state": "reply", "reply": t["reply"], "links": t["links"], "keep": ""})
    if r["do"] == "ask":
        return JSONResponse({"state": "reply", "reply": r["reply"], "keep": r.get("text") if r.get("keep") else ""})
    if r["do"] == "offer":
        out = offer_result(r["values"])
        if not out:
            return JSONResponse({"state": "reply", "reply": "Those numbers do not add up to an offer I can work out. Tell me what you pay, for how long, and what you get back."})
        out["assumed"] = r["assumed"] + [f"A safe deposit pays {r['values']['safe_rate']:g}% a year."]
        event("offer", member, {"rate": out["rate"], "safe": r["values"]["safe_rate"]})
        return JSONResponse({"state": "offer", "reply": out["spoken"], "offer": out})
    kind = "make" if r["do"] == "make" else "check"
    if TURNS.get(turn) == "stopped":
        return JSONResponse({"state": "stopped", "reply": "Stopped."})
    if guest:
        ok, msg = guest_allow(request, kind)
        if not ok:
            return JSONResponse({"state": "limit", "reply": msg})
    jid = uuid.uuid4().hex[:10]
    if kind == "make":
        req, step = {"text": r["text"][:2000]}, "understanding the request"
        target, args = run_make, (jid, member, r["text"][:2000], guest_key(request) if guest else None)
        reply = "I will build that on its own sealed computer and test it before you see it."
    else:
        if data:
            open(os.path.join(DATA, "uploads", f"{jid}_{name}"), "wb").write(data)
        req, step = {"kind": r["kind"], "text": r["text"], "file": name, "size": len(data)}, "starting a fresh computer"
        target, args = run_check, (jid, member, req)
        reply = "I am scanning it on a throwaway computer with no internet first. If it is fine, you decide whether I save it." if data and member in MEMBERS and papers.wants_saving(text) else "I am opening it on a throwaway computer, not on yours."
    with TURN_LOCK:
        with db() as c:
            c.execute("INSERT INTO jobs(id,kind,owner,status,step,request,created) VALUES(?,?,?,?,?,?,?)", (jid, kind, member, "running", step, json.dumps(req), now()))
        halted = TURNS.get(turn) == "stopped"
        if turn:
            TURNS[turn] = jid
    if halted:  # stopped in the last moment, after the job had its number
        halt(request, job_get(jid))
        clear_uploads(jid)
        return JSONResponse({"state": "stopped", "reply": "Stopped."})
    threading.Thread(target=target, args=args, daemon=True).start()
    return remember_job(request, JSONResponse({"state": "job", "kind": kind, "job": jid, "reply": reply}), jid)


# ------------------------------------------------------------------ stopping
class Stopped(Exception):
    pass


TURNS, TURN_LOCK = {}, threading.Lock()  # each message sent: "stopped", or the job it started. The page picks the name, so it cannot be guessed


def turn_name(turn):
    turn = re.sub(r"[^A-Za-z0-9]", "", turn)[:40]
    return "turn-" + turn if len(turn) >= 16 else ""


def stopped(some_id):
    with db() as c:
        return bool(c.execute("SELECT 1 FROM jobs WHERE id=? AND status='stopped' UNION SELECT 1 FROM changes WHERE id=? AND status='stopped'", (some_id, some_id)).fetchone())


def working_on(jid, step):
    if not job_update(jid, step=step):
        raise Stopped()


def halt(request, j):
    """Stops a running job: the model call, the test computer, then its worker clears the rest. False when it had already ended."""
    jid = j["id"]
    with db() as c:
        if not c.execute("UPDATE jobs SET status='stopped', step='', finished=? WHERE id=? AND status='running'", (now(), jid)).rowcount:
            return False
    if j["owner"] == "guest" and j["kind"] == "make" and who(request)[1] and spend("stop-" + guest_key(request), 1, 3):  # a stopped app is not the guest's one app, three times a day
        with db() as c:
            c.execute("UPDATE guests SET apps=MAX(apps-1,0) WHERE key=? AND day=?", (guest_key(request), datetime.now(TZ).strftime("%Y-%m-%d")))
    end_work(jid)
    event(j["kind"] + "_stopped", j["owner"], {"job": jid})
    return True


def end_work(some_id):
    def go():
        svc.builder("/stop", {"job": some_id}, timeout=20)
        for s in (f"hm-x-check-app-{some_id}", f"hm-x-check-{some_id}"):
            _destroy(s)
    threading.Thread(target=go, daemon=True).start()


@app.post("/jobs/{jid}/stop")
def stop_job(request: Request, jid: str):
    j = job_get(jid)
    if not j or not may_see(request, j):
        return JSONResponse({"ok": False}, status_code=404)
    halt(request, j)
    return JSONResponse({"ok": True, "status": job_get(jid)["status"]})


@app.post("/ask/stop")
def stop_ask(request: Request, turn: str = Form("")):
    """Stops an answer that is still being written, or the job that message has just started."""
    turn = turn_name(turn)
    if not turn:
        return JSONResponse({"ok": False}, status_code=400)
    with TURN_LOCK:
        jid = TURNS.get(turn)
        if not jid:
            TURNS[turn] = "stopped"
        for old in list(TURNS)[:-1000]:
            del TURNS[old]
    j = job_get(jid) if jid and jid != "stopped" else None
    if j:
        halt(request, j)
    else:
        threading.Thread(target=lambda: svc.builder("/stop", {"job": turn}, timeout=20), daemon=True).start()
    return JSONResponse({"ok": True})


def pick_up_jobs():
    """A restart stops the work in hand. Each stopped job starts again once, under the same number, so a page that is waiting for it still gets an answer."""
    with db() as c:
        c.execute("UPDATE changes SET status='failed', error=? WHERE status='building'", ("I was restarted while making this change. Nothing in your app was touched. Please ask again.",))
        jobs = [dict(r) for r in c.execute("SELECT * FROM jobs WHERE status='running'")]
    for j in jobs:
        jid, req, note = j["id"], json.loads(j["request"] or "{}"), os.path.join(DATA, "building", j["id"])
        for left in ([open(note).read().strip()] if os.path.exists(note) else []) + [f"hm-x-check-app-{jid}", f"hm-x-check-{jid}"]:
            with db() as c:
                kept = c.execute("SELECT 1 FROM apps WHERE sprite=?", (left,)).fetchone()
            if left and not kept:
                _destroy(left)
        if req.get("again"):
            job_update(jid, status="failed", result={"error": "I was restarted twice while working on this. Please ask again."}, finished=now())
            continue
        with db() as c:
            c.execute("UPDATE jobs SET step=?, request=? WHERE id=?", ("starting again after a restart", json.dumps({**req, "again": True}), jid))
        target, args = (run_make, (jid, j["owner"], req["text"])) if j["kind"] == "make" else (run_check, (jid, j["owner"], req))
        threading.Thread(target=target, args=args, daemon=True).start()


def clear_uploads(jid):
    """A stopped check keeps nothing that was sent."""
    for f in os.listdir(os.path.join(DATA, "uploads")):
        if f.startswith((jid + "_", jid + ".")):
            os.remove(os.path.join(DATA, "uploads", f))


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
        working_on(jid, "opening it on the throwaway computer")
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
    if not job_update(jid, step="writing the answer"):
        return clear_uploads(jid)
    words = result.pop("text_read", "") or ""
    pages = [str(p) for p in result.pop("pages_text", None) or ([words] if words.strip() else [])]
    sha = result.pop("sha256", None)
    with ThreadPoolExecutor(2) as pool:  # two readings of the same words, side by side
        facts = pool.submit(read_facts, kind, req, pages)
        read_signs(kind, result, words)
        facts = facts.result()
    against_papers(result, req, member, facts, words, sha)
    offer_to_save(jid, result, req, member, facts, pages, sha)
    result["memory"] = memory_lookup(kind, result, member, words)
    if (result.get("papers") or {}).get("ok"):  # it agrees with the family's own paper, so a fake that looked like it says nothing about this one
        result["memory"] = [m for m in result["memory"] if m["level"] != "danger"]
    family_warning(result)
    with ThreadPoolExecutor(2) as pool:
        said = pool.submit(narrate, kind, result, member)
        answer_too(result, req, member, pages)
        result["spoken"] = said.result()
    result["level_word"] = LEVEL_WORDS.get(result["verdict"]["level"], "")
    result["seconds_total"] = round(time.time() - t0, 1)
    result["sprite"] = sprite
    result["sealed"] = sealed
    if not job_update(jid, status="done", result=result, finished=now(), seconds=result["seconds_total"]):
        return clear_uploads(jid)
    event("check", member, {"kind": kind, "level": result["verdict"]["level"], "job": jid}, result["seconds_total"])
    memory_store(jid, kind, result, member, words)
    if result["verdict"]["level"] == "danger" and member in ("dad", "mum"):
        alert_son(member, kind, result, jid)


# ------------------------------------------------------------------ the family's own papers
def papers_for(member):
    """What this person may ask about: their own and what the family shared. A guest gets the made-up sample and nothing else."""
    with db() as c:
        rows = c.execute("SELECT * FROM papers WHERE owner=? OR (shared=1 AND owner!='sample') ORDER BY created DESC", (member,)) if member in MEMBERS else c.execute("SELECT * FROM papers WHERE owner='sample'")
        return [{**dict(r), "facts": json.loads(r["facts"] or "{}"), "where": json.loads(r["places"] or "{}")} for r in rows]


def paper_get(pid, member):
    return next((p for p in papers_for(member) if p["id"] == pid), None)


def whose(p, member):
    return "the sample" if p["owner"] == "sample" else "your" if p["owner"] == member else MEMBERS[p["owner"]]["name"] + "’s"


def paper_view(p, member):
    return {"id": p["id"], "title": p["title"], "holder": p["holder"], "shared": bool(p["shared"]), "mine": p["owner"] == member, "whose": whose(p, member), "sample": p["owner"] == "sample", "created": p["created"], "href": f"/papers/{p['id']}/file"}


def passages_for(member, query, mine=None):
    mine = {p["id"]: p for p in (papers_for(member) if mine is None else mine)}
    return [{**h, "title": mine[h["paper"]]["title"]} for h in svc.find_passages(sorted({p["owner"] for p in mine.values()}), query) if h["paper"] in mine] if mine else []


def read_papers(question, found, turn=""):
    """The model reads only these passages, and code keeps an answer only if its quotes are really there. (answer or None, quotes)"""
    st, d = svc.builder("/answer", {"question": question, "passages": [{"title": p["title"], "page": p["page"], "text": p["text"]} for p in found], "today": now()[:10], "job": turn}, timeout=60)
    if st != 200 or not str(d.get("answer") or "").strip():
        return None, []
    quotes = papers.true_quotes(d, found) if d.get("found") else []
    return str(d["answer"]).strip()[:900] if quotes or not d.get("found") else "I could not find a line in your papers that answers that, so I will not guess.", quotes


def answer_too(result, req, member, pages):
    """A question sent along with a file. When the file does not match the saved original, the answer comes from the original and never from the file.
    A file that looks dangerous and has no original to compare with is not quoted at all."""
    ask, p = (req.get("text") or "").strip(), result.get("papers")
    if not req.get("file") or not papers.wants_answer(ask):
        return
    try:
        if p and not p["ok"]:
            mine = [x for x in papers_for(member) if x["id"] == p["id"]]
            found, original = [h for q in dict.fromkeys([ask] + [s for s in re.split(r"[?,;]| and ", ask) if len(s) > 8]) for h in passages_for(member, q[:300], mine)[:5]], True
            found = list({h["text"]: h for h in found}.values())[:9]
        elif result["verdict"].get("level") in ("clear", "caution") and pages:
            found, original = [{**h, "paper": "", "title": req["file"]} for h in papers.pages_to_passages(pages)[:12]], False
        else:
            return
        text, quotes = read_papers(ask[:600], found)
        if text:
            result["answer"] = {"question": ask[:300], "text": text, "original": original, "title": p["title"] if original else req["file"],
                                "sources": [{"page": q["page"], "quote": q["quote"], "href": f"/papers/{p['id']}/file#page={q['page']}" if original else ""} for q in quotes]}
    except Exception as e:
        event("papers_failed", member, {"error": str(e)[:200]})


def ask_papers(request, member, guest, question, turn=""):
    """Pinecone finds the passages, the model reads only those, and code keeps an answer only if its quotes are really there."""
    mine = papers_for(member)
    if not mine:
        return None
    if not spend("chat-" + (guest_key(request) if guest else member), 1, 25 if guest else 200) or guest and not spend("chat-guests", 1, 400):
        return {"state": "limit", "reply": "That is all the questions I can answer today."}
    t0, found = time.time(), passages_for(member, question, mine)[:7]
    if not found:
        return {"state": "reply", "reply": "I could not search your papers just now. Please try again in a minute.", "keep": ""}
    answer, quotes = read_papers(question, found, turn)
    if not answer:
        return {"state": "reply", "reply": "I found the right papers but could not read them just now. Please try again in a minute.", "keep": ""}
    ok = bool(quotes)
    titles = {p["id"]: p["title"] for p in mine}
    event("papers", member, {"found": ok, "searched": len(mine)}, round(time.time() - t0, 1))
    return {"state": "papers", "reply": answer, "papers": {"found": ok, "answer": answer, "searched": len(mine), "sources": [
        {"title": titles[q["paper"]], "page": q["page"], "quote": q["quote"], "href": f"/papers/{q['paper']}/file#page={q['page']}"} for q in quotes] if ok else []}}


def read_facts(kind, req, pages):
    """Names, numbers and dates out of a paper or a message. Code then drops whatever is not written in it."""
    text = "\n".join(pages)
    if kind == "url" or len(text.strip()) < 25:
        return None
    today = datetime.now(TZ).date()
    st, d = svc.builder("/facts", {"text": text[:14000], "today": today.isoformat()}, timeout=60)
    return papers.keep_true(d.get("facts"), text, today, message=not req.get("file") or kind == "qr") if st == 200 else None


def against_papers(result, req, member, facts, words, sha):
    """Compares what was sent with the family's own paper. This can raise the level and never lowers it."""
    mine = papers_for(member)
    if not facts or not mine:
        return
    try:
        if sha and any(p["sha256"] == sha for p in mine):
            result["have"] = True
            return
        near = list(dict.fromkeys(h["paper"] for h in passages_for(member, words[:900], mine)))
        p = papers.pick(facts, mine, near)
        rows = papers.compare(facts, p, CURRENCY, document=bool(req.get("file")) and req.get("kind") == "file") if p else []
        if not rows:
            return
        level, reasons = papers.judge(rows)
        if level == "caution" and {"threat", "asks_money", "asks_secret"} & set(result.get("signs") or []):
            level = "danger"  # one wrong fact may be a slip. One wrong fact and a push to act is not
        v = result["verdict"]
        result["papers"] = {"id": p["id"], "title": p["title"], "whose": whose(p, member), "sample": p["owner"] == "sample", "ok": level == "clear", "href": f"/papers/{p['id']}/file", "rows": rows}
        if p["owner"] == "sample":
            reasons = [r.replace("your own paper", "the sample policy") for r in reasons]
        if level != "clear":
            old = [r for r in v.get("reasons") or [] if RANK.get(v.get("level"), 1) >= 2]
            v["reasons"] = reasons + old
            v["level"] = max(v.get("level") or "unknown", level, key=RANK.get)
    except Exception as e:
        event("papers_failed", member, {"error": str(e)[:200]})


def offer_to_save(jid, result, req, member, facts, pages, sha):
    """Danger is never saved. Anything else is saved only when its owner says so."""
    if member not in MEMBERS or not req.get("file") or not sha:
        return
    asked, level = papers.wants_saving(req.get("text")), result["verdict"].get("level")
    if not (asked or facts and facts["is_record"] and req.get("kind") != "qr"):  # a picture is usually a message, so it is kept only when asked
        return
    if result.get("have"):
        result["save"] = {"state": "refused", "reply": "This exact paper is already in your records."}
    elif level == "danger":
        result["save"] = {"state": "refused", "reply": "I did not save this. It was marked as dangerous, so it stays out of your records."}
    elif not facts:
        result["save"] = {"state": "refused", "reply": "I could not read any words in it, so I did not save it. A clearer copy may work."}
    else:
        json.dump({"pages": pages, "facts": facts, "sha256": sha}, open(os.path.join(DATA, "uploads", jid + ".pages.json"), "w"))
        why = [r for r in result["verdict"].get("reasons") or []] if level == "caution" else []
        result["save"] = {"state": "offer", "title": facts["title"] or req["file"], "holder": facts["holder"], "fields": papers.fields(facts, CURRENCY), "caution": ". ".join(w[0].upper() + w[1:] for w in why[:2])}


def store_paper(owner, name, data, kept, shared):
    """The index first, then Box. The Box connector cannot delete, so the file goes in only once the rest has worked."""
    pid, ext = uuid.uuid4().hex[:10], os.path.splitext(name)[1].lower()
    title = kept["facts"]["title"] or os.path.splitext(name)[0]
    try:
        svc.index_paper(owner, pid, papers.pages_to_passages(kept["pages"]))
        st, d = svc.records_upload(owner, re.sub(r"[^\w ,.-]", "", title)[:70].strip() + f" {pid[:4]}{ext}", data)
        if st != 200 or not d.get("id"):
            raise RuntimeError(f"box {st}: {str(d)[:120]}")
    except Exception:
        forget_paper(owner, pid)
        raise
    with db() as c:
        c.execute("INSERT INTO papers(id,owner,shared,box_id,name,sha256,title,holder,facts,places,pages,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (pid, owner, int(shared), d["id"], name, kept["sha256"], title, kept["facts"]["holder"], json.dumps(kept["facts"]), json.dumps(papers.where(kept["facts"], kept["pages"])), len(kept["pages"]), now()))
    return pid, title


def forget_paper(owner, pid):
    svc.forget("papers-" + owner, [f"{pid}-{n}" for n in range(400)])


def own_offer(request, jid):
    """The check behind an approval. Only the person who sent the file can approve it, not even the admin."""
    member, guest = who(request)
    j = job_get(jid)
    return (member, j) if j and not guest and j["owner"] == member and ((j["result"] or {}).get("save") or {}).get("state") == "offer" else (member, None)


SAVING = threading.Lock()


def drop_upload(jid):
    for f in os.listdir(os.path.join(DATA, "uploads")):
        if f.startswith((jid + "_", jid + ".")):
            os.remove(os.path.join(DATA, "uploads", f))


@app.post("/papers/{jid}/save")
def paper_save(request: Request, jid: str, share: str = Form("0")):
    with SAVING:  # two presses save it once
        member, j = own_offer(request, jid)
        if not j:
            return JSONResponse({"ok": False, "reply": "There is nothing waiting to be saved here."}, status_code=404)
        req = json.loads(j["request"])
        try:
            data = open(os.path.join(DATA, "uploads", f"{jid}_{req['file']}"), "rb").read()
            kept = json.load(open(os.path.join(DATA, "uploads", jid + ".pages.json")))
        except OSError:
            return JSONResponse({"ok": False, "reply": "That copy is no longer here. Please attach the paper again."})
        if hashlib.sha256(data).hexdigest() != kept["sha256"]:
            event("paper_changed", member, {"job": jid})
            return JSONResponse({"ok": False, "reply": "This is not the same file that was scanned, so I did not save it."})
        try:
            pid, title = store_paper(member, req["file"], data, kept, share == "1")
        except Exception as e:
            event("paper_failed", member, {"error": str(e)[:200]})
            return JSONResponse({"ok": False, "reply": "It could not be saved just now, and nothing was kept. Please try again in a minute."})
        reply = f"Saved to your records in Box. You can ask me about it now." + (" The other members can ask about it too." if share == "1" else " Only you can ask about it.")
        j["result"]["save"] = {"state": "saved", "reply": reply, "id": pid, "shared": share == "1", "href": f"/papers/{pid}/file"}
        job_update(jid, result=j["result"])
        drop_upload(jid)
    event("paper_saved", member, {"id": pid, "shared": share == "1"})
    return JSONResponse({"ok": True, "reply": reply, "save": j["result"]["save"]})


@app.post("/papers/{jid}/decline")
def paper_decline(request: Request, jid: str):
    member, j = own_offer(request, jid)
    if j:
        j["result"]["save"] = {"state": "declined"}
        job_update(jid, result=j["result"])
        drop_upload(jid)
    return JSONResponse({"ok": bool(j)})


@app.post("/papers/{pid}/share")
def paper_share(request: Request, pid: str, share: str = Form("0")):
    member, guest = who(request)
    with db() as c:
        n = 0 if guest else c.execute("UPDATE papers SET shared=? WHERE id=? AND owner=?", (int(share == "1"), pid, member)).rowcount
    return JSONResponse({"ok": bool(n)}, status_code=200 if n else 404)


@app.post("/papers/{pid}/remove")
def paper_remove(request: Request, pid: str):
    member, guest = who(request)
    p = None if guest else paper_get(pid, member)
    if not p or p["owner"] != member:
        return JSONResponse({"ok": False}, status_code=404)
    with db() as c:  # from here nobody can reach it, even if a passage lingers in the index for a moment
        c.execute("DELETE FROM papers WHERE id=?", (pid,))
    forget_paper(member, pid)  # the file itself stays in the member's own Box, and the page says so
    event("paper_removed", member, {"id": pid})
    return JSONResponse({"ok": True})


@app.get("/papers/{pid}/file")
def paper_file(request: Request, pid: str):
    p = paper_get(pid, who(request)[0])
    if not p:
        return PlainTextResponse("That paper does not exist, or it is not shared with you.", status_code=404)
    st, b = svc.records_file(p["owner"], p["box_id"])
    if st != 200:
        return PlainTextResponse("Box did not send the file. Please try again in a minute.", status_code=502)
    kind = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".txt": "text/plain; charset=utf-8"}.get(os.path.splitext(p["name"])[1].lower())
    return Response(b, media_type=kind or "application/octet-stream", headers={"Content-Disposition": "inline" if kind else "attachment", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


def family_warning(result):
    """One person's bad message warns the rest. Not when the family's own paper says this one is right."""
    seen = [m for m in result.get("memory") or [] if m.get("level") == "danger"]
    v = result["verdict"]
    if seen and RANK.get(v.get("level"), 1) < 2 and not (result.get("papers") or {}).get("ok"):
        v["level"] = "caution"
        v["reasons"] = [("you were" if seen[0]["who"] == "you" else "someone else was") + " sent something very like this before, and it was dangerous"]


def _destroy(sprite):
    try:
        S.delete(sprite)
    except Exception:
        pass


SIGNS = {  # what the reader can report, how serious code takes it, and the words shown
    "asks_secret": ("danger", "it asks you to hand over a code, PIN, password or card number. No bank or company needs that"),
    "pay_first": ("danger", "it promises you something but wants money from you first"),
    "remote_control": ("danger", "it wants you to install something or share your screen, which lets a stranger use your device"),
    "keep_secret": ("danger", "it tells you to keep it from the people close to you or your bank"),
    "speaks_to_checker": ("caution", "it holds instructions meant for a checking program, not for you"),
    "threat": ("caution", "it threatens a loss unless you act fast"),
    "too_good": ("caution", "it promises more than honest offers do"),
    "asks_money": ("caution", "it asks you to send money"),
    "known_person_new_contact": ("caution", "it says it is someone you know, on a new number. Call them on the number you already have"),
    "move_chat": ("caution", "it wants to move you to a private chat"),
}
RANK = {"clear": 0, "unknown": 1, "caution": 2, "danger": 3}


def read_signs(kind, result, words):
    """Code rules know some wording in some languages. The model reads the same words in any language and answers fixed yes or no questions.
    Code then decides, and this can only raise the level, so a message that fools the reader still gets the verdict the rules gave it."""
    if kind == "url" or len(words.strip()) < 12:
        return
    st, d = svc.builder("/read", {"text": words[:6000]}, timeout=45)
    signs = d.get("signs") if st == 200 and isinstance(d, dict) else None
    if not isinstance(signs, dict):
        return
    on = result["signs"] = [k for k in SIGNS if signs.get(k) is True]
    v = result["verdict"]
    level = max([SIGNS[k][0] for k in on], key=RANK.get, default="clear")
    if "asks_money" in on and ("known_person_new_contact" in on or "threat" in on):
        level = "danger"
    if RANK[level] > RANK.get(v.get("level"), 1) or on and v.get("level") in ("caution", "danger"):
        said = [SIGNS[k][1] for k in on][:3]
        old = [r for r in v.get("reasons") or [] if RANK.get(v.get("level"), 1) >= 2 and r != "uses pressure wording" and not ("asks_secret" in on and ("mentions a" in r))]
        v["reasons"] = old + said if RANK.get(v.get("level"), 1) >= RANK[level] else said + old
        v["level"] = max(v.get("level") or "unknown", level, key=RANK.get)


def memory_text(kind, result, words=""):
    """What makes this one recognisable: its address, sender and own words. Numbers are masked, so no code or account is kept."""
    bits = [kind]
    for k in ("final_host", "host", "from_addr", "subject", "title", "decoded"):
        if result.get(k):
            bits.append(str(result[k])[:120])
    if result.get("payment"):
        bits.append("payment to " + str(result["payment"].get("payee_name") or result["payment"].get("payee_id") or ""))
    if words.strip():
        bits.append(re.sub(r"\d", "0", re.sub(r"\s+", " ", words))[:400])
    return " | ".join(bits)


def memory_lookup(kind, result, member, words=""):
    if member not in MEMBERS:  # a stranger must never learn what the family was sent
        return []
    try:
        hits = [h for h in svc.recall(list(MEMBERS), memory_text(kind, result, words), top_k=6) if (h.get("score") or 0) > 0.6 and h.get("kind") != "app"]
        # their own past checks in full. Of anyone else's, only that something dangerous like it reached the family, never who or what
        mine = [{"who": "you", "when": h.get("when"), "level": h.get("level"), "text": (h.get("text") or "")[:160]} for h in hits if h.get("owner") == member]
        others = [{"who": "someone else", "when": h.get("when"), "level": "danger"} for h in hits if h.get("owner") != member and h.get("level") == "danger"]
        return mine[:2] + others[:1]
    except Exception:
        return []


def memory_store(jid, kind, result, member, words=""):
    if member not in MEMBERS:
        return
    try:
        svc.remember(member, jid, memory_text(kind, result, words), {"kind": kind, "owner": member, "level": result["verdict"]["level"], "when": now()[:10]})
    except Exception:
        pass


def narrate(kind, result, member):
    v = result.get("verdict", {})
    facts = {"verdict": v.get("level"), "reasons": v.get("reasons"), "kind": KIND_WORDS.get("text" if kind == "email" and not result.get("from_addr") else result.get("kind") or kind, "message"), "asks_for": result.get("asks_for"), "site": result.get("final_host") or result.get("host"),
             "payment": result.get("payment"), "app": result.get("app"), "sender": result.get("from_addr"), "subject": result.get("subject"),
             "seen_before": result.get("memory"),
             "matches_own_paper": result["papers"]["title"] if (result.get("papers") or {}).get("ok") else None,
             "against_own_paper": {"paper": ("the made-up sample policy, not their own: " if result["papers"]["sample"] else "") + result["papers"]["title"], "does_not_match": [{k: r[k] for k in ("label", "said", "real")} for r in result["papers"]["rows"] if not r["ok"]]} if result.get("papers") and not result["papers"]["ok"] else None, "details": result.get("details")}
    st, d = svc.builder("/narrate", {"facts": facts}, timeout=60)
    if st == 200 and d.get("text"):
        return d["text"]
    reasons = v.get("reasons") or []
    head = LEVEL_WORDS.get(v.get("level"), "")
    body = reasons[0] if reasons else ({"clear": "nothing on it asks for money, codes or passwords", "unknown": "try again in a minute"}.get(v.get("level"), ""))
    said = {d["label"]: d["value"] for d in result.get("details") or []}
    if said.get("Amount due"):
        bill = f"it says {said['Amount due']} is due" + (f" by {said['Due date']}" if said.get("Due date") else "")
        body = bill + (f". {body[0].upper() + body[1:]}" if body else "")
    if result.get("memory"):
        m = result["memory"][0]
        body += f". {'You checked' if m.get('who') == 'you' else 'Someone else was sent'} something like this on {m.get('when')}"
    return f"{head}. {body[0].upper() + body[1:]}.".replace("..", ".") if body else f"{head}."


def alert_son(member, kind, result, jid):
    son = MEMBERS["son"]["email"]
    text = f"{MEMBERS[member]['name']} was sent a {kind} that Elvin marked as dangerous.\n\n{result.get('spoken')}\n\nVerdict page: {PUBLIC_URL}/check/{jid}\n\nElvin does not include the message itself."
    try:
        svc.mail_send(son, f"Elvin: dangerous {kind} sent to {MEMBERS[member]['name']}", text)
    except Exception:
        pass
    event("alert", member, {"to": "son", "kind": kind, "job": jid})


@app.get("/check/{jid}", response_class=HTMLResponse)
def check_page(request: Request, jid: str):
    j = job_get(jid)
    if not j or not may_see(request, j):
        return render("message.html", request, title="Not available", text="That check does not exist, or it belongs to someone else. If it is yours, sign in first.")
    return try_page(request, j)


@app.get("/jobs/{jid}.json")
def job_json(request: Request, jid: str):
    j = job_get(jid)
    if not j or not may_see(request, j):
        return JSONResponse({"status": "missing"}, status_code=404)
    j["request"] = json.loads(j["request"]) if j.get("request") else {}
    for m in (j["result"] or {}).get("memory") or []:  # rows saved before this rule named the member
        if m.get("who") != "you":
            m["who"] = "someone else"
    return JSONResponse(j)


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


def cash(n):
    """Same grouping as the page: 12,00,000 for rupees, 1,200,000 for everything else."""
    s = f"{n:.0f}"
    if CURRENCY == "₹" and len(s) > 3:
        s = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", s[:-3]) + "," + s[-3:]
        return CURRENCY + s
    return f"{CURRENCY}{n:,.0f}"


def offer_result(v):
    try:
        P, N, G, M, R = float(v["pay"]), int(v["years_paying"]), float(v["get"]), int(v["years_total"]), float(v["safe_rate"]) / 100
        if not (P > 0 and G > 0 and 0 < N <= M <= 60):
            return None
        rate = irr([-P] * N + [0] * (M - N) + [G])
    except (KeyError, ValueError, OverflowError):
        return None
    paid, fv = P * N, sum(P * ((1 + R) ** (M - t)) for t in range(N))
    lead = "This offer pays less than a plain deposit" if rate < R else "This offer pays more than a plain deposit"
    return {"paid": round(paid), "get": round(G), "years": M, "rate": round(rate * 100, 1), "safe_rate": R * 100, "fv_safe": round(fv), "level": "caution" if rate < R or rate > 0.15 else "clear", "lead": lead, "currency": CURRENCY,
            "too_good": rate > 0.15,
            "spoken": f"{lead}. You pay {cash(paid)} in total and get {cash(G)} back after {M} years, about {rate * 100:.1f} percent a year. A deposit at {R * 100:g} percent would become {cash(fv)}."
                      + (" A promise this high is itself a warning sign." if rate > 0.15 else "")}


@app.get("/offer")
def offer_page():
    return RedirectResponse("/try", status_code=302)


# ------------------------------------------------------------------ apps
FORBIDDEN = re.compile(r"^\s*(import|from)\s+(socket|subprocess|urllib|http|requests|os|sys|shutil|ctypes|multiprocessing|threading)\b|os\.system|\beval\(|\bexec\(|\bopen\(|__import__", re.M)


def static_scan(files):
    code = files.get("app_py") or ""
    bad = FORBIDDEN.findall(code)
    if bad:
        return "forbidden code: " + ", ".join(sorted({b[1] or "call" for b in bad}))
    if "from kit import" not in code or not re.search(r"^app\s*=\s*App\(", code, re.M):
        return "app.py must start with 'from kit import *' and define app = App(...)"
    if code.count("\n") > 600:
        return "app.py is over 600 lines"
    if files.get("page_html"):
        return openpage.scan(files["page_html"])
    if re.search(r"\bTODO\b|lorem ipsum", code):
        return "placeholder text found"
    if re.search(r"<(script|iframe|object|embed)\b", code, re.I):
        return "app.py must not write its own scripts, use the ctx helpers"
    return None


def app_sprite_name(owner, slug):
    """A name can never be used twice, even after a deletion, so each one ends in something new."""
    return f"hm-x-app-{owner}-{slug}"[:55].rstrip("-") + "-" + uuid.uuid4().hex[:4]


COPY_DB = """python3 - <<'P'
import os, sqlite3
live, keep = "/home/sprite/app/data/app.db", "/home/sprite/app/data/before-checks.db"
a, b = (live, keep) if "%s" == "save" else (keep, live)
if os.path.exists(a):
    x, y = sqlite3.connect(a), sqlite3.connect(b)
    x.backup(y); x.close(); y.close()
    if a == keep: os.remove(keep)
    print("ok")
P"""


def run_app_checks(sprite, checks, base=""):
    """The checks add rows. They run between a copy of the data and putting that copy back, so none of them stay."""
    saved = "ok" in S.exec(sprite, COPY_DB % "save", timeout_ms=30000)["stdout"]
    if not saved and svc.http("GET", svc.app_url(sprite) + "/elvin/about", timeout=40)[0] == 200:
        saved = "ok" in S.exec(sprite, COPY_DB % "save", timeout_ms=30000)["stdout"]
        if not saved:
            return ["the app's data could not be copied, so its checks were not run"]
    try:
        return _app_checks(sprite, checks, base)
    finally:
        if saved and "ok" not in S.exec(sprite, COPY_DB % "back", timeout_ms=30000)["stdout"]:
            raise RuntimeError("the app's data could not be put back after its checks")


def _app_checks(sprite, checks, base=""):
    """Code decides. Returns list of error strings."""
    url = svc.app_url(sprite)
    errs = []
    st, d = svc.http("GET", url + "/elvin/about", timeout=40)
    if st != 200:
        return [f"the app did not start (GET /elvin/about -> {st}): {json.dumps(d)[:300]}"]
    for i, ch in enumerate(checks or []):
        m = (ch.get("method") or "GET").upper()
        path = ch.get("path") or "/"
        if m == "POST":
            path = check_path(path, list((d.get("tables") or {}) if isinstance(d, dict) else []))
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
        if re.search(r"\bTODO:|lorem ipsum", text):
            errs.append(f"check {i+1}: placeholder text on the page")
    return errs


def write_version(sprite, version, files):
    base = f"/home/sprite/app/versions/{version}"
    S.write_file(sprite, f"{base}/app.py", files["app_py"])
    if files.get("page_html"):
        S.write_file(sprite, f"{base}/page.html", files["page_html"])
    S.write_file(sprite, f"{base}/checks.json", json.dumps(files.get("checks") or []))
    S.write_file(sprite, f"{base}/about.json", json.dumps(files.get("about") or {}))
    S.write_file(sprite, "/home/sprite/app/current", version)


def read_version(sprite, version):
    """The files of one version, as the builder gave them. page.html is only there for open apps."""
    base = f"/home/sprite/app/versions/{version}"
    cat = lambda n: S.exec(sprite, f"cat {base}/{n} 2>/dev/null", timeout_ms=30000)["stdout"]
    return {"app_py": cat("app.py"), "page_html": cat("page.html") or None, "checks": json.loads(cat("checks.json") or "[]"), "about": json.loads(cat("about.json") or "{}")}


def refresh_kit(sprite):
    """Brings an app made earlier up to the kit this hub was deployed with."""
    kit, have = os.path.join(HERE, "kit"), S.exec(sprite, "ls /home/sprite/app/kit /home/sprite/app/kit/lib 2>/dev/null", timeout_ms=30000)["stdout"].split()
    for sub_ in ("", "lib"):
        for n in os.listdir(os.path.join(kit, sub_)):
            f = os.path.join(kit, sub_, n)
            if os.path.isfile(f) and not n.endswith((".md", ".pyc")) and (not sub_ or n not in have or n.endswith((".js", ".css")) and os.path.getsize(f) < 60000):
                S.write_file(sprite, os.path.join("/home/sprite/app/kit", sub_, n), open(f, "rb").read())


def set_reach(sprite, hosts):
    """The host's own network rule. An app with no list reaches nothing."""
    S.set_policy(sprite, [{"domain": h, "action": "allow"} for h in hosts or []] + S.DENY_ALL)


def start_app_service(sprite, owner, needs_docs, web=None):
    env_ = {"APP_DIR": "/home/sprite/app", "PORT": "8080", "OWNER": MEMBERS.get(owner, {}).get("name", "Guest"), "CURRENCY": CURRENCY}
    if needs_docs and MEMBERS.get(owner, {}).get("docs"):
        env_["DOCS_URL"] = f"http://docs-{owner}--hm-records.sprite.internal"
        web = []  # an app that can read documents never gets a way to send them out
    if web:
        env_["WEB_HOSTS"] = ",".join(web)
    set_reach(sprite, web)
    wanted = {"hm-app", f"hm-owner-{owner if owner in MEMBERS else 'guest'}"} | ({f"hm-docs-{owner}"} if "DOCS_URL" in env_ else set())
    if {l for l in S.get(sprite).get("labels") or [] if l.startswith("hm-")} != wanted:
        raise RuntimeError(f"{sprite} has the wrong labels, so it was not started")
    S.put_service(sprite, "http", 8080, shell="python3 /home/sprite/app/kit/serve.py", env=env_, description="Elvin family app")
    S.restart_service(sprite, "http")  # the same settings alone do not reload the code


class Plain(RuntimeError):
    """A problem whose words are meant for the person who asked."""


def plain(e, what="building this"):
    return str(e)[:600] if isinstance(e, Plain) else f"Something went wrong on my side while {what}. It was not what you wrote. Please try again in a minute."


def template_for(owner, needs_docs):
    """The template already carries the labels an app may have, because the hub's token cannot choose labels."""
    return APP_TEMPLATE.format(owner=owner + ("-docs" if needs_docs else "") if owner in MEMBERS else "visitor")


def settle_plan(spec, owner, request_text, had_docs=False):
    """Code, not the model, decides what a plan may reach."""
    member = owner in MEMBERS
    spec["engine"] = "records" if spec.get("engine") == "records" else "open"
    spec["needs_docs"] = bool((spec.get("needs_docs") or had_docs) and member)
    spec["web"] = [] if spec["needs_docs"] else openpage.allowed_hosts(spec.get("web"), request_text if member else "")
    if spec["web"]:
        spec["engine"] = "open"
    spec["remind"] = bool(spec.get("remind") and member and MEMBERS[owner]["email"])
    spec["ai"] = bool(spec.get("ai"))
    spec["voice"] = bool(spec.get("voice"))
    openpage.settle_look(spec)
    if spec["audience"]["age"] in ("little", "child"):
        spec["engine"] = "open"  # the ready-made design is for adults
    if spec["ai"] or spec["remind"] or spec["voice"]:
        spec["engine"] = "open"
    return spec


BROWSER_TEST = "cd /home/sprite/job && rm -f app/*.jpg && python3 /home/sprite/check/apptest.py /home/sprite/job/app /home/sprite/appkit"


def browser_test(tester, files, web, data_from=None):
    """Opens the app in a real browser on a separate throwaway computer. Returns (errors, first screen, all screens) with the pictures as base64."""
    base = "/home/sprite/job/app"
    S.write_file(tester, f"{base}/versions/v1/app.py", files["app_py"])
    S.write_file(tester, f"{base}/versions/v1/page.html", files["page_html"])
    S.write_file(tester, f"{base}/versions/v1/checks.json", json.dumps(files.get("checks") or []))
    S.write_file(tester, f"{base}/current", "v1")
    S.exec(tester, f"sudo rm -rf {base}/data; mkdir -p {base}/data 2>/dev/null; sudo chown -R sprite:sprite /home/sprite/job", timeout_ms=30000)
    if data_from:
        b = S.exec(data_from, COPY_OUT, timeout_ms=40000)["stdout"].strip()
        if b:
            S.write_file(tester, f"{base}/data/app.db", base64.b64decode(b))
            S.exec(tester, f"sudo chown -R sprite:sprite {base}", timeout_ms=30000)
    r = S.exec(tester, BROWSER_TEST, env={"WEB_HOSTS": ",".join(web or []), "CURRENCY": CURRENCY}, timeout_ms=400000)
    line = (r["stdout"].strip().splitlines() or [""])[-1]
    errs = json.loads(line)["errors"] if line.startswith("{") else ["the browser test did not finish: " + (r["stderr"] or r["stdout"])[-200:]]
    shot, look = [S.exec(tester, f"base64 -w0 {base}/{n}.jpg 2>/dev/null", timeout_ms=30000)["stdout"].strip() or None for n in ("shot", "look")]
    return errs, shot, look


def look_over(spec, look, job=""):
    """The builder looks at the tested screens. Only plain breakage comes back, and no answer counts as nothing wrong."""
    st, d = svc.builder("/look", {"spec": {k: spec.get(k) for k in ("title", "plan", "audience", "style", "design")}, "image": look, "job": job}, timeout=90)
    seen = d.get("broken") if st == 200 and isinstance(d, dict) else None
    return ["looking at the screens: " + str(x)[:300] for x in seen[:4]] if isinstance(seen, list) else []


COPY_OUT = """python3 - <<'P'
import base64, os, sqlite3
a, b = "/home/sprite/app/data/app.db", "/tmp/copy.db"
if os.path.exists(a) and os.path.getsize(a) < 4000000:
    x, y = sqlite3.connect(a), sqlite3.connect(b)
    x.backup(y); x.close(); y.close()
    print(base64.b64encode(open(b, "rb").read()).decode()); os.remove(b)
P"""


def build(spec, target, version, owner, tid, step, previous=None, change=None):
    """Writes one version onto the target Sprite and tests it, with up to two repairs. Returns (files, attempts, picture)."""
    opened = spec["engine"] == "open"
    body = {"job": tid, "spec": spec, "kit_doc": OPEN_DOC if opened else KIT_DOC}
    if previous:
        body.update({"previous": previous, "change": change})
    step("writing the app")
    st, files = svc.builder("/page" if opened else "/code", body, timeout=1200)
    if st != 200:
        raise Plain(files.get("error")) if st == 422 else RuntimeError("the builder could not write the app: " + json.dumps(files)[:200])
    tester, shot, attempt, best, looked = None, None, 0, None, False
    try:
        if opened:
            tester = f"hm-x-check-app-{tid}"
            tmpl = CHECK_TEMPLATES["sealed"][0]
            S.fork(tmpl, S.latest_checkpoint(tmpl), tester)
            if spec["web"]:
                set_reach(tester, spec["web"])
        while True:
            if files.get("page_html"):
                files["page_html"] = openpage.dress(files["page_html"], spec)
            err, image, look = static_scan(files), None, None
            if err:
                errs = [err]
            elif opened:
                step("starting it and trying it in a real browser" + (f" (repair {attempt})" if attempt else ""))
                errs, image, look = browser_test(tester, files, spec["web"], target if previous else None)
                shot = image or shot
                if not errs and look and not looked and attempt < 2:
                    looked = True
                    step("looking over the finished screens")
                    errs = look_over(spec, look, tid)
                    if errs:  # it works, so it is kept in case the touch-up goes wrong
                        best = (json.loads(json.dumps(files)), shot)
                        event("look", owner, {"job": tid, "saw": errs})
                        image = look
            else:
                errs = []
            if not errs:
                about = files.get("about") or {}
                files["about"] = {**spec, "title": about.get("title") or spec.get("title"), "description": about.get("description") or spec.get("description")}
                write_version(target, version, files)
                start_app_service(target, owner, spec["needs_docs"], spec["web"])
                step("starting it and running the checks" + (f" (repair {attempt})" if attempt else ""))
                time.sleep(2)
                errs = run_app_checks(target, [] if spec["engine"] == "open" else files.get("checks"))
            if not errs:
                return files, attempt + 1, shot
            if best and looked and attempt >= 2:
                files, shot = best
                best, attempt = None, attempt + 1
                opened = False  # already tried in the browser
                continue
            if attempt >= 2:
                break
            attempt += 1
            step(f"a check failed, asking the builder to fix it ({attempt} of 2)")
            fix = {"job": tid, "spec": spec, "kit_doc": body["kit_doc"], "files": files, "errors": "\n".join(errs)}
            if image:
                fix["image"] = image
            st, fixed = svc.builder("/page-repair" if opened else "/repair", fix, timeout=1200)
            if st != 200:
                if not best:
                    break
                files, shot = best
                best, opened, attempt = None, False, 2
                continue
            files = fixed
        event("checks_failed", owner, {"job": tid, "errors": errs[:4]})
        if errs and all(e.startswith("live data") for e in errs if not e.startswith("also seen")):
            raise Plain("I wrote the app, but " + (", ".join(openpage.data_hosts(spec["web"])[:3]) or "the site it needs") + " did not give it usable answers when I tested it. I do not hand over apps that fail. Try again later, or ask for it with another source.")
        raise Plain("I wrote the app, but it did not pass its own test, even after I repaired it. I do not hand over apps that fail. Try again, or describe a simpler first version.")
    finally:
        if tester:
            threading.Thread(target=lambda: _destroy(tester), daemon=True).start()


def run_make(jid, owner, text, gkey=None):
    t0 = time.time()
    keep_awake(45)
    sprite, note = None, os.path.join(DATA, "building", jid)
    try:
        with db() as c:
            existing = [f"{r['title']}: {r['description']}" for r in c.execute("SELECT title, description FROM apps WHERE owner=?", (owner,))]
        st, spec = svc.builder("/spec", {"job": jid, "request": text, "owner": MEMBERS.get(owner, {}).get("name", "a guest"), "profile": profile_text(owner), "existing": existing})
        if st != 200:
            raise Plain(spec.get("error")) if st == 422 else RuntimeError("the builder could not understand the request: " + json.dumps(spec)[:200])
        settle_plan(spec, owner, text)
        slug = re.sub(r"[^a-z0-9-]", "", (spec.get("slug") or "app").lower())[:24].strip("-") or "app"
        with db() as c:
            if c.execute("SELECT 1 FROM apps WHERE slug=?", (f"{owner}-{slug}",)).fetchone():
                slug = f"{slug}-{jid[:4]}"
        full = f"{owner}-{slug}" if owner in MEMBERS else f"guest-{slug}-{jid[:8]}"  # guests open apps by address, so it must not be guessable
        sprite = app_sprite_name(owner, slug) if owner in MEMBERS else f"hm-x-app-guest-{jid[:8]}-{slug}"[:60]
        working_on(jid, f"forking a sealed computer for '{spec.get('title')}'")
        os.makedirs(os.path.join(DATA, "building"), exist_ok=True)
        open(note, "w").write(sprite)  # so a restart can clear a half-made computer
        tmpl = template_for(owner, spec["needs_docs"])
        S.fork(tmpl, S.latest_checkpoint(tmpl) or "v1", sprite)
        start_app_service(sprite, owner, spec["needs_docs"], spec["web"])  # a computer that cannot be set up is found now, not after the writing
        files, attempts, shot = build(spec, sprite, "v1", owner, jid, lambda t: working_on(jid, t))
        S.checkpoint(sprite, "v1", "first working version")
        expires = (datetime.now(TZ) + timedelta(hours=GUEST_APP_TTL_HOURS)).isoformat(timespec="seconds") if owner == "guest" else None
        about = files["about"]
        res = {"slug": full, "sprite": sprite, "title": about["title"], "attempts": attempts, "seconds": round(time.time() - t0, 1), "web": spec["web"], "ai": spec["ai"], "cannot": str(spec.get("cannot") or "")[:300]}
        if shot:
            open(os.path.join(DATA, "shots", jid + ".jpg"), "wb").write(base64.b64decode(shot))
            res["shot"] = f"/shot/{jid}"
        with db() as c:  # in one step, so an app is either stopped or finished, never both
            if not c.execute("UPDATE jobs SET status='done', result=?, finished=?, seconds=? WHERE id=? AND status!='stopped'", (json.dumps(res), now(), res["seconds"], jid)).rowcount:
                raise Stopped()
            c.execute("INSERT INTO apps(slug,sprite,owner,title,description,needs_docs,current,versions,created,expires,plan) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (full, sprite, owner, about["title"], about["description"], int(spec["needs_docs"]), "v1", 1, now(), expires, json.dumps(spec)))
        try:
            svc.remember(owner, "app-" + full, f"app {spec.get('title')}: {spec.get('description')}", {"kind": "app", "owner": owner, "level": "clear", "when": now()[:10]})
        except Exception:
            pass
        event("make", owner, res, res["seconds"])
    except Exception as e:
        if stopped(jid):  # its owner pressed Stop, so there is nothing to report, only the half-built computer to remove
            if os.path.exists(os.path.join(DATA, "shots", jid + ".jpg")):
                os.remove(os.path.join(DATA, "shots", jid + ".jpg"))
            if sprite:
                threading.Thread(target=lambda: _destroy(sprite), daemon=True).start()
            return
        no_model = "model error" in str(e)
        if gkey:  # a failed build does not use up the guest's one app
            with db() as c:
                c.execute("UPDATE guests SET apps=MAX(apps-1,0) WHERE key=? AND day=?", (gkey, datetime.now(TZ).strftime("%Y-%m-%d")))
        job_update(jid, status="failed", result={"error": "App building is off at the moment, because the AI model that writes the code is not connected. Checks and money offers still work." if no_model else plain(e), "offline": no_model, "seconds": round(time.time() - t0, 1)}, finished=now(), seconds=round(time.time() - t0, 1))
        event("make_failed", owner, {"error": str(e)[:300], "job": jid}, round(time.time() - t0, 1))
        if sprite:
            threading.Thread(target=lambda: _destroy(sprite), daemon=True).start()
    finally:
        if os.path.exists(note):
            os.remove(note)


@app.get("/make/{jid}", response_class=HTMLResponse)
def make_page(request: Request, jid: str):
    j = job_get(jid)
    if not j or not may_see(request, j):
        return render("message.html", request, title="Not available", text="That job does not exist, or it belongs to someone else.")
    return try_page(request, j)


def own_app(request, slug):
    """An app this person may change or delete. Opening a guest app takes its address, controlling it takes the browser that made it."""
    member, guest = who(request)
    a = get_app(slug, member)
    if a and guest and not any(((job_get(j) or {}).get("result") or {}).get("slug") == slug for j in my_jobs(request)):
        return None
    return a


def get_app(slug, member):
    with db() as c:
        r = c.execute("SELECT * FROM apps WHERE slug=?", (slug,)).fetchone()
    if not r:
        return None
    a = dict(r)
    if a["owner"] != member and not MEMBERS.get(member, {}).get("admin"):
        return None
    return a


# The app's computer has no internet. This stops its page from sending anything out through the visitor's browser.
APP_HEADERS = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; font-src 'self'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; form-action 'self'; base-uri 'none'; frame-ancestors 'self'",
               "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


def app_next(data, home):
    """Where an app wants to go after a save. Only places inside that app are allowed."""
    to = data.decode("utf-8", "replace") if isinstance(data, bytes) else ""
    return to if re.fullmatch(re.escape(home) + r"[\w/.?=&%-]*", to) and ".." not in to else home


@app.api_route("/a/{slug}", methods=["GET"])
def app_root_redirect(slug: str):
    return RedirectResponse(f"/a/{slug}/", status_code=302)


def find_app(slug, member, guest):
    """The app at an address, if this person may open it. Samples are open to all, guest apps to whoever has the address."""
    if slug.startswith("sample-") or guest:
        with db() as c:
            r = c.execute("SELECT * FROM apps WHERE slug=? AND owner=?", (slug, "sample" if slug.startswith("sample-") else "guest")).fetchone()
        return dict(r) if r else None
    return get_app(slug, member)


# ---- apps with their own page. The page runs in a frame that has no cookies and one address: /x/<pass>/
def app_pass(kind, ref, member):
    """A pass for one app and one person. It changes daily and works for at most two days."""
    day = int(time.time() // 86400) + 2
    raw = base64.urlsafe_b64encode(f"{kind}|{ref}|{member}|{day}".encode()).decode().rstrip("=")
    return f"{raw}.{sign('app|' + raw)}"


def read_pass(token):
    raw, _, mac = token.partition(".")
    if not hmac.compare_digest(sign("app|" + raw), mac):
        return None
    kind, ref, member, day = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode().split("|")
    if int(day) * 86400 < time.time():
        return None
    guest = member == "guest"
    if kind == "a":
        a = find_app(ref, member, guest)
        return (a, a["sprite"], json.loads(a.get("plan") or "{}"), ref, member) if a else None
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=? AND status='ready'", (ref,)).fetchone()
    a = get_app(ch["slug"], member) if ch else None
    return (a, ch["preview"], json.loads(ch["plan"] or "{}"), None, member) if a else None


def open_frame(request, kind, ref, member, title, back):
    base = f"{PUBLIC_URL or str(request.base_url).rstrip('/')}/x/{app_pass(kind, ref, member)}/"
    opened = read_pass(app_pass(kind, ref, member))
    voice = bool(opened and opened[2].get("voice"))
    me = "'self'" if voice else "'none'"  # only the recorder in static/frame.js, and only around an app that listens
    r = render("frame.html", request, voice=voice, src=base, title=title, back=back, sandbox=openpage.SANDBOX, allow=openpage.ALLOW, sample=member.startswith("v-"))
    # the frame may show this one app and nothing else, so the page inside cannot send itself elsewhere
    r.headers["Content-Security-Policy"] = f"default-src 'none'; script-src {me}; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self'; frame-src {base}; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    r.headers["Referrer-Policy"] = "no-referrer"
    return r


AI_JOBS = {}   # a shaped answer can take a minute or two, so the page asks again until it is ready


def spend(slug, n, most):
    """Counts one use against today's limit. False when it is used up."""
    day = datetime.now(TZ).strftime("%Y-%m-%d")
    with db() as c:
        c.execute("INSERT OR IGNORE INTO ai_use(slug,day) VALUES(?,?)", (slug, day))
        return bool(c.execute("UPDATE ai_use SET n=n+? WHERE slug=? AND day=? AND n+?<=?", (n, slug, day, n, most)).rowcount)


# A public sample is open to everyone, so its AI and voice are counted twice: for each visitor over all samples, and for the sample itself.
SAMPLE_AI, SAMPLE_AI_EACH, SAMPLE_VOICE, SAMPLE_VOICE_EACH = 45, 9, 30000, 6000


def spend_app(a, n, ip, voice=False):
    """None when this use is within today's limits, or the words to show."""
    slug = ("voice:" if voice else "") + a["slug"]
    if a["owner"] != "sample":
        most = (12000 if a["owner"] == "guest" else 60000) if voice else (15 if a["owner"] == "guest" else 80)
        return None if spend(slug, n, most) else "This app has used its voice for today." if voice else "This app has used its AI for today. It works again tomorrow."
    if not spend(("try-voice-" if voice else "try-") + (ip or "?"), n, SAMPLE_VOICE_EACH if voice else SAMPLE_AI_EACH):
        return "You have used today's tries of the samples. What is already made still opens. Ask Elvin for an app of your own."
    return None if spend(slug, n, SAMPLE_VOICE if voice else SAMPLE_AI) else "This sample has been used a lot today, so it cannot make new things until tomorrow. What is already made still opens."


def app_speak(a, body, ip=None):
    """Reads text aloud for an app. A recording is kept, so the same words are only ever made once."""
    d = json.loads(body or b"{}")
    text, voice = re.sub(r"\s+", " ", str(d.get("text") or "")).strip()[:1800], svc.VOICES.get(str(d.get("lang") or "en")[:2].lower())
    if not text or not voice:
        return 404, b'{"error":"There is no voice for that."}', "application/json"
    p = os.path.join(DATA, "audio", hashlib.sha256(f"{voice}|{text}".encode()).hexdigest()[:24] + ".mp3")
    if not os.path.exists(p):
        no = spend_app(a, len(text), ip, voice=True)
        if no:
            return 429, json.dumps({"error": no}).encode(), "application/json"
        b = svc.speak(text, voice)
        if not b:
            return 503, b'{"error":"The voice did not answer."}', "application/json"
        open(p, "wb").write(b)
    return 200, open(p, "rb").read(), "audio/mpeg"


def app_listen(a, body, kind="", ip=None):
    """Turns a short recording made in an app into words. The recording is not kept."""
    said = lambda st, d: (st, json.dumps(d).encode(), "application/json")
    if not body or len(body) > 3_000_000:
        return said(400, {"error": "Speak for up to a minute, then press stop."})
    no = spend_app(a, 300, ip, voice=True)
    if no:
        return said(429, {"error": no})
    text, err = svc.transcribe(body, kind if kind in ("audio/webm", "audio/mp4", "audio/ogg", "audio/wav") else "audio/webm", MEMBERS.get(a["owner"], {}).get("lang", "en"))
    if err or not (text or "").strip():
        return said(502 if err and err != "nothing heard" else 422, {"error": "Nothing was heard. Try again, or type instead." if not err or err == "nothing heard" else "The voice service did not answer. Type instead."})
    return said(200, {"text": text.strip()[:4000]})


def kept_answer(a, d, prompt, image):
    """Where a sample keeps an answer, so the same request from the next visitor is quick and costs nothing. Other apps keep none."""
    if a["owner"] != "sample" or image:
        return None
    return os.path.join(DATA, "answers", hashlib.sha256(json.dumps([a["slug"], prompt, d.get("shape")], sort_keys=True).encode()).hexdigest()[:32] + ".json")


def app_make(a, d, prompt, image=None, ip=None):
    """Starts one answer in a shape the app chose."""
    if len(json.dumps(d["shape"])) > 6000:
        return 400, {"error": "The shape of the answer is too long."}
    keep = kept_answer(a, d, prompt, image)
    if keep and os.path.exists(keep):
        jid = uuid.uuid4().hex
        AI_JOBS[jid] = {"slug": a["slug"], "at": time.time(), "out": (200, {"data": json.load(open(keep, encoding="utf-8"))})}
        return 200, {"job": jid}
    if sum(1 for j in AI_JOBS.values() if j["slug"] == a["slug"] and not j.get("out")) >= (4 if a["owner"] == "sample" else 2):
        return 429, {"error": "Several people are making things here. Try again in a minute." if a["owner"] == "sample" else "Two things are already being made. Wait for one to finish."}
    no = spend_app(a, 3 if re.search(r'"@(model|scenes|play)', json.dumps(d["shape"])) else 1, ip)
    if no:
        return 429, {"error": no}
    for k in [k for k, j in AI_JOBS.items() if j["at"] < time.time() - 1800]:
        AI_JOBS.pop(k, None)
    jid = uuid.uuid4().hex
    AI_JOBS[jid] = job = {"slug": a["slug"], "at": time.time()}

    def work():
        try:
            st, out = svc.builder("/assist", {"title": a["title"], "prompt": prompt, "shape": d["shape"], "image": image, "reader": openpage.reader(json.loads(a.get("plan") or "{}"))}, timeout=600)
            if st == 200 and keep:
                os.makedirs(os.path.dirname(keep), exist_ok=True)
                with open(keep + jid, "w", encoding="utf-8") as f:
                    json.dump(out["data"], f)
                os.replace(keep + jid, keep)
            job["out"] = (200, {"data": out["data"]}) if st == 200 else (502, {"error": out.get("error") if st == 422 else "That could not be made this time. Try again, or say it another way."})
        except Exception:
            job["out"] = (502, {"error": "That could not be made this time. Try again."})
    keep_awake(12)
    threading.Thread(target=work, daemon=True).start()
    return 200, {"job": jid}


def app_ai(a, body, job=None, ip=None):
    """The AI inside an app. The app never holds a key: the hub asks, and counts."""
    if job:
        j = AI_JOBS.get(job)
        if not j or j["slug"] != a["slug"]:
            return 404, {"error": "That was interrupted. Ask for it again."}
        return j.get("out") or (200, {"job": job})
    d = json.loads(body or b"{}")
    prompt = str(d.get("prompt") or "").strip()[:50000 if d.get("shape") else 12000]
    if not prompt:
        return 400, {"error": "Nothing was asked."}
    image = None
    if d.get("image"):
        m = re.fullmatch(r"data:image/jpeg;base64,([A-Za-z0-9+/=]{100,3000000})", d["image"])
        if not m:
            return 400, {"error": "That picture could not be read."}
        image = m.group(1)
    if d.get("shape"):
        return app_make(a, d, prompt, image, ip)
    no = spend_app(a, 1, ip)
    if no:
        return 429, {"error": no}
    st, out = svc.builder("/assist", {"title": a["title"], "prompt": prompt, "json": bool(d.get("json")), "image": image, "reader": openpage.reader(json.loads(a.get("plan") or "{}"))}, timeout=120)
    return (200, out) if st == 200 else (502, {"error": "The AI did not answer. Try again in a minute."})


def app_remind(a, member, method, body, saved):
    """Reminders go by email to the member who owns the app, never to an address the app chooses."""
    if method == "GET":
        with db() as c:
            return 200, [dict(r) for r in c.execute("SELECT id, text, at, every FROM reminders WHERE slug=? ORDER BY at", (a["slug"],))]
    d = json.loads(body or b"{}")
    if not saved:
        return 200, {"id": 0, "ok": True}
    with db() as c:
        if d.get("remove"):
            c.execute("DELETE FROM reminders WHERE id=? AND slug=?", (int(d["remove"]), a["slug"]))
            return 200, {"ok": True}
        try:
            at = datetime.fromisoformat(str(d.get("at") or "").replace("Z", "+00:00"))
            at = (at.astimezone(TZ) if at.tzinfo else at.replace(tzinfo=TZ)).isoformat(timespec="minutes")
        except ValueError:
            return 400, {"error": "Choose a day and time for the reminder."}
        text, every = str(d.get("text") or "").strip()[:300], d.get("every") if d.get("every") in ("day", "week", "month") else ""
        if not text:
            return 400, {"error": "Say what the reminder is for."}
        if c.execute("SELECT COUNT(*) FROM reminders WHERE slug=?", (a["slug"],)).fetchone()[0] >= 30:
            return 400, {"error": "This app already has 30 reminders. Remove one first."}
        rid = c.execute("INSERT INTO reminders(slug,member,text,at,every) VALUES(?,?,?,?,?)", (a["slug"], a["owner"], text, at, every)).lastrowid
    return 200, {"id": rid, "at": at, "ok": True}


def send_reminders():
    sent, t = 0, datetime.now(TZ)
    with db() as c:
        due = [dict(r) for r in c.execute("SELECT r.*, a.title FROM reminders r JOIN apps a ON a.slug=r.slug") if datetime.fromisoformat(r["at"]) <= t]
    for r in due[:40]:
        nxt = datetime.fromisoformat(r["at"])
        while r["every"] and nxt <= t:
            nxt = nxt + timedelta(days=1 if r["every"] == "day" else 7) if r["every"] != "month" else (nxt.replace(day=1) + timedelta(days=32)).replace(day=min(nxt.day, 28))
        with db() as c:  # moved on first, so a failure cannot send the same one twice
            c.execute("UPDATE reminders SET at=?, last=? WHERE id=?", (nxt.isoformat(timespec="minutes"), now(), r["id"])) if r["every"] else c.execute("DELETE FROM reminders WHERE id=?", (r["id"],))
        to = MEMBERS.get(r["member"], {}).get("email")
        if to:
            svc.mail_send(to, f"{r['title']}: {re.sub(chr(10), ' ', r['text'])[:80]}", f"{r['text']}\n\nFrom your app {r['title']}: {PUBLIC_URL}/a/{r['slug']}/\n\nElvin")
            sent += 1
    return sent


def open_app_call(token, method, path, query, body, ctype, ip=None):
    who_ = None
    try:
        who_ = read_pass(token)
    except Exception:
        pass
    if not who_:
        return 403, b'{"error":"This page has expired. Go back and open the app again."}', "application/json"
    a, sprite, plan, live, member = who_
    visitor = member[2:] if a["owner"] == "sample" and re.fullmatch(r"v-[0-9a-f]{16}", member) else None
    if method == "POST" and a["owner"] == "sample" and (not visitor or path == "api/remind"):
        return 403, b'{"error":"This is a sample, so nothing is saved. Ask Elvin to make one for you."}', "application/json"
    if path == "api/speak" and method == "POST":
        try:
            return app_speak(a, body, ip) if plan.get("voice") else (403, b'{"error":"This app was not made to read aloud. Ask Elvin to add it."}', "application/json")
        except (ValueError, TypeError, AttributeError):
            return 400, b'{"error":"That did not work."}', "application/json"
    if path == "api/listen" and method == "POST":
        return app_listen(a, body, parse_qs(query).get("type", [""])[0], ip) if plan.get("voice") else (403, b'{"error":"This app was not made to listen. Ask Elvin to add it."}', "application/json")
    if path in ("api/ai", "api/remind"):
        if not plan.get(path[4:]):
            st, out = 403, {"error": "This app was not made with that. Ask Elvin to add it."}
        else:
            try:
                st, out = app_ai(a, body, parse_qs(query).get("job", [None])[0] if method == "GET" else None, ip) if path == "api/ai" else app_remind(a, member, method, body, bool(live))
            except (ValueError, TypeError, AttributeError):
                st, out = 400, {"error": "That did not work."}
        return st, json.dumps(out).encode(), "application/json"
    st, data, kind = svc.fetch(method, svc.app_url(sprite) + "/" + quote(path) + (("?" + query) if query else ""), body if method == "POST" else None, {"content-type": ctype, **({"x-elvin-visitor": visitor} if visitor else {})}, timeout=95)
    if st == 0:
        return 503, b'{"error":"The app is waking up. Try again in a few seconds."}', "application/json"
    return st, data, kind


@app.api_route("/x/{token}/{path:path}", methods=["GET", "POST"])
async def open_app(request: Request, token: str, path: str):
    if not path and request.headers.get("sec-fetch-dest", "iframe") != "iframe":
        return RedirectResponse("/try", status_code=302)  # only ever shown inside the frame
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > 13 * 1024 * 1024:
            return JSONResponse({"error": "Files can be up to 12 MB."}, status_code=413, headers={"Access-Control-Allow-Origin": "*"})
    st, data, kind = await run_in_threadpool(open_app_call, token, request.method, path, request.url.query, body, request.headers.get("content-type", "text/plain"), guest_key(request))
    prefix = f"{PUBLIC_URL or str(request.base_url).rstrip('/')}/x/{token}/"
    # no cookies are ever read here, so letting the cookie-less frame read the answer gives nothing away
    return Response(content=data, status_code=st, headers={"content-type": kind, "Content-Security-Policy": openpage.csp(prefix), "Access-Control-Allow-Origin": "*", "Referrer-Policy": "no-referrer",
                                                          "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400" if path.startswith(("lib/", "files/")) and st == 200 else "no-store"})


@app.api_route("/a/{slug}/{path:path}", methods=["GET", "POST"])
async def app_proxy(request: Request, slug: str, path: str):
    member, guest = who(request)
    a = find_app(slug, member, guest)
    if a and a["owner"] == "sample" and request.method != "GET":
        return RedirectResponse(f"/a/{slug}/?msg=" + quote("This is a sample, so nothing is saved. Ask Elvin to make one for you."), status_code=303)
    if not a:
        return render("message.html", request, title="Not your app", text="Only the member who asked for this app, and the admin, can open it.")
    if a["owner"] == "sample" and a.get("plan"):  # everyone who opens a sample works on their own copy of its entries
        seen = request.cookies.get("elvin_v", "")
        visitor = seen if re.fullmatch(r"[0-9a-f]{16}", seen) else secrets.token_hex(8)
        page = await proxy_page(request, a["sprite"], path, f"/a/{slug}", ("a", slug, "v-" + visitor, a["title"], "/#apps"))
        page.set_cookie("elvin_v", visitor, max_age=2 * 86400, httponly=True, samesite="lax", secure=PUBLIC_URL.startswith("https"))
        return page
    page = await proxy_page(request, a["sprite"], path, f"/a/{slug}", ("a", slug, member, a["title"], "/try"))
    if a["owner"] == "sample" and b'<span class="who">' in (page.body or b""):  # say it before they type, not after
        return Response(content=re.sub(rb'<span class="who">[^<]*', b'<span class="who">Sample', page.body, count=1), status_code=page.status_code, media_type="text/html; charset=utf-8", headers=APP_HEADERS)
    return page


async def proxy_page(request, sprite, path, base, frame):
    body = await request.body()
    url = svc.app_url(sprite) + "/" + path + (("?" + request.url.query) if request.url.query else "")
    headers = {"x-elvin-base": base, "content-type": request.headers.get("content-type", "application/x-www-form-urlencoded")}
    st, data = await run_in_threadpool(svc.http, request.method, url, body if request.method == "POST" else None, headers, 60, True)
    if st == 0:
        return render("message.html", request, title="The app is waking up", text="Its computer was asleep. Try again in a few seconds.")
    if st in (302, 303):
        return RedirectResponse(app_next(data, base + "/"), status_code=303)
    if openpage.MARK in data[:200]:
        return open_frame(request, *frame)
    ctype = "application/json" if path.startswith("elvin/") else "text/html; charset=utf-8"
    return Response(content=data, status_code=st, media_type=ctype, headers=APP_HEADERS)


@app.get("/apps/{slug}/card", response_class=HTMLResponse)
def app_card(request: Request, slug: str):
    member, _ = who(request)
    a = own_app(request, slug)
    if not a:
        return render("message.html", request, title="Not your app", text=NOT_YOURS)
    facts = {"sprite": a["sprite"], "labels": [], "policy": None, "grants": [], "spend": None}
    try:
        g = S.get(a["sprite"])
        facts["labels"] = g.get("labels")
        cents = (g.get("spend_limit") or {}).get("amount_cents")
        facts["spend"] = f"${cents / 100:.2f}" if cents else None
        facts["status"] = g.get("status")
        facts["policy"] = S.get_policy(a["sprite"])
        disc = S.discovery(a["sprite"]).get("data", {})
        facts["grants"] = [{"id": x.get("id"), "service": x.get("service_name"), "target": x.get("target")} for x in disc.get("service_grants", [])]
        facts["checkpoints"] = [c["id"][6:] for c in (S.checkpoints(a["sprite"]) or []) if str(c.get("id")).startswith("night-")][-5:]
    except Exception as e:
        facts["error"] = str(e)[:200]
    with db() as c:
        changes = [dict(r) for r in c.execute("SELECT * FROM changes WHERE slug=? ORDER BY created DESC LIMIT 10", (slug,))]
    return render("card.html", request, app=a, facts=facts, changes=changes, note=NOTES.get(request.query_params.get("m", "")))


ATTACKS, ATTACK_LOCK = {}, threading.Lock()  # break-out tests by app, kept only while the page watches


def app_cover(slug):
    with db() as c:
        for r in c.execute("SELECT id, result FROM jobs WHERE kind='make' AND status='done' ORDER BY created DESC"):
            if json.loads(r["result"] or "{}").get("slug") == slug and os.path.exists(os.path.join(DATA, "shots", r["id"] + ".jpg")):
                return r["id"]
    return ""


@app.get("/apps/{slug}/breakout", response_class=HTMLResponse)
def breakout_page(request: Request, slug: str):
    a = own_app(request, slug)
    if not a:
        return render("message.html", request, title="Not your app", text=NOT_YOURS)
    return render("breakout.html", request, app=a, cover=app_cover(slug), ways=breakout.WORDS, secret=breakout.SECRET)


@app.get("/apps/{slug}/breakout/state")
def breakout_state(request: Request, slug: str):
    if not own_app(request, slug):
        return JSONResponse({"error": "not your app"}, status_code=403)
    return JSONResponse(ATTACKS.get(slug) or {"step": "none"})


@app.post("/apps/{slug}/breakout")
def breakout_start(request: Request, slug: str):
    member, guest = who(request)
    a = own_app(request, slug)
    if not a:
        return JSONResponse({"error": "This is not your app."}, status_code=403)
    with ATTACK_LOCK:
        if (ATTACKS.get(slug) or {}).get("step") not in (None, "done", "failed"):
            return JSONResponse({"ok": True})  # already running, so the page just watches it
        if sum(x["step"] not in ("done", "failed") for x in ATTACKS.values()) >= 2:
            return JSONResponse({"error": "Two other tests are running. Try again in half a minute."}, status_code=429)
        if not spend("breakout-" + (guest_key(request) if guest else member), 1, 3 if guest else 40) or guest and not spend("breakout-guests", 1, 60):
            return JSONResponse({"error": "That is enough security tests for today. They start again tomorrow."}, status_code=429)
        st = ATTACKS[slug] = {"step": "copy"}
    with db() as c:
        other = c.execute("SELECT sprite FROM apps WHERE slug!=? ORDER BY owner=?, created LIMIT 1", (slug, a["owner"])).fetchone()
    folder = next((m for m in ("mum", "dad", "son") if m != a["owner"]), "mum")  # never the owner's own folder, which some apps may read
    places = {**({"app": svc.app_url(other["sprite"])[7:]} if other else {}), "papers": f"docs-{folder}--hm-records.sprite.internal", "elvin": "http--hm-hub.sprite.internal"}
    copy = breakout.PREFIX + uuid.uuid4().hex[:8]

    def go():
        try:
            breakout.run(S, a["sprite"], copy, places, lambda n: svc.http("GET", svc.app_url(n) + "/elvin/about", timeout=5)[0] == 200, st)
        except Exception as e:
            print("breakout", slug, str(e)[:300], flush=True)
            st.update(step="failed", error="The test could not finish, so it proves nothing. Your app was not touched. Please run it again.")
        event("breakout", a["owner"], {"slug": slug, "blocked": sum(x["blocked"] is True for x in st.get("ways", [])), "tried": len(st.get("ways", []))})
    threading.Thread(target=go, daemon=True).start()
    return JSONResponse({"ok": True})


@app.post("/apps/{slug}/change")
async def change(request: Request, slug: str, text: str = Form("")):
    member, _ = who(request)
    a = own_app(request, slug)
    if not a:
        return RedirectResponse("/try", status_code=303)
    if a["owner"] == "guest" and not spend("change-" + slug, 1, 3):
        return render("message.html", request, title="That is enough for today", text="A guest app can be changed three times. Sign in to go on.")
    if not text.strip():
        return RedirectResponse(f"/apps/{slug}/card?m=empty", status_code=303)
    cid = uuid.uuid4().hex[:8]
    with db() as c:
        c.execute("INSERT INTO changes(id,slug,owner,request,status,created) VALUES(?,?,?,?,?,?)", (cid, slug, member, text.strip()[:2000], "building", now()))
    threading.Thread(target=run_change, args=(cid, a, text.strip()), daemon=True).start()
    return RedirectResponse(f"/apps/{slug}/change/{cid}", status_code=303)


def run_change(cid, a, text):
    keep_awake(45)
    sprite, slug, owner = a["sprite"], a["slug"], a["owner"]
    n = int(a["versions"]) + 1
    preview = f"{sprite[:48]}-pv{n}-{cid[:4]}"

    def step(_):
        if stopped(cid):
            raise Stopped()
    try:
        S.checkpoint(sprite, f"pre-v{n}-{cid[:4]}", "before change " + cid)
        S.fork(sprite, f"pre-v{n}-{cid[:4]}", preview)
        refresh_kit(preview)
        prev = read_version(sprite, a["current"])
        plan = {**prev["about"], "engine": "open" if prev["page_html"] else "records"}
        st, spec = svc.builder("/spec", {"job": cid, "request": text, "owner": MEMBERS.get(owner, {}).get("name", "a guest"), "profile": profile_text(owner), "current": plan})
        if st != 200:
            raise Plain(spec.get("error")) if st == 422 else RuntimeError("the builder could not understand the change: " + json.dumps(spec)[:200])
        if prev["page_html"]:
            spec["engine"] = "open"  # there is no way back to the ready-made design
        settle_plan(spec, owner, text, had_docs=bool(a["needs_docs"]))
        if spec["needs_docs"] and not a["needs_docs"]:
            raise Plain("This app was made without access to your documents, and that cannot be added later. Ask me for a new app that reads them.")
        if owner in MEMBERS and not spec["needs_docs"]:  # sites the member named earlier stay
            spec["web"] = list(dict.fromkeys(spec["web"] + (plan.get("web") or [])))[:16]
        spec["title"] = a["title"]
        files, _, _ = build(spec, preview, f"v{n}", owner, cid, step, previous=prev, change=text)
        S.write_file(preview, "/home/sprite/app/pending.json", json.dumps(files))
        with db() as c:
            if not c.execute("UPDATE changes SET status='ready', preview=?, version=?, plan=? WHERE id=? AND status='building'", (preview, f"v{n}", json.dumps(spec), cid)).rowcount:
                raise Stopped()
        event("change_ready", owner, {"slug": slug, "version": f"v{n}"})
    except Exception as e:
        if not stopped(cid):
            with db() as c:
                c.execute("UPDATE changes SET status='failed', error=? WHERE id=?", (plain(e, "making this change"), cid))
            event("change_failed", owner, {"slug": slug, "error": str(e)[:300]})
        threading.Thread(target=lambda: _destroy(preview), daemon=True).start()


def use_version(a, version):
    """Points the live app at a version already on its disk, with the reach that version was tested with."""
    about = read_version(a["sprite"], version)["about"]
    S.write_file(a["sprite"], "/home/sprite/app/current", version)
    start_app_service(a["sprite"], a["owner"], a["needs_docs"], about.get("web"))
    with db() as c:
        c.execute("UPDATE apps SET current=?, plan=? WHERE slug=?", (version, json.dumps(about), a["slug"]))


@app.get("/apps/{slug}/change/{cid}", response_class=HTMLResponse)
def change_page(request: Request, slug: str, cid: str):
    member, _ = who(request)
    a = own_app(request, slug)
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=? AND slug=?", (cid, slug)).fetchone()
    if not a or not ch:
        return render("message.html", request, title="Not your app", text=NOT_YOURS)
    return render("change.html", request, app=a, change=dict(ch))


@app.post("/apps/{slug}/change/{cid}/stop")
def stop_change(request: Request, slug: str, cid: str):
    a = own_app(request, slug)
    if a:
        with db() as c:
            halted = c.execute("UPDATE changes SET status='stopped', decided=? WHERE id=? AND slug=? AND status='building'", (now(), cid, slug)).rowcount
        if halted:
            end_work(cid)
            event("change_stopped", who(request)[0], {"slug": slug})
    return RedirectResponse(f"/apps/{slug}/change/{cid}", status_code=303)


@app.get("/changes/{cid}.json")
def change_json(request: Request, cid: str):
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=?", (cid,)).fetchone()
    ok = ch and own_app(request, ch["slug"])
    return JSONResponse(dict(ch)) if ok else JSONResponse({"status": "missing"}, status_code=404)


@app.api_route("/pv/{cid}/{path:path}", methods=["GET", "POST"])
async def preview_proxy(request: Request, cid: str, path: str):
    member, _ = who(request)
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=?", (cid,)).fetchone()
    a = get_app(ch["slug"], member) if ch and ch["preview"] else None
    if not a:
        return render("message.html", request, title="Not found", text="")
    return await proxy_page(request, ch["preview"], path, f"/pv/{cid}", ("p", cid, member, a["title"] + ", new version", f"/apps/{a['slug']}/change/{cid}"))


@app.post("/apps/{slug}/change/{cid}/decide")
def decide(request: Request, slug: str, cid: str, keep: str = Form("no")):
    member, _ = who(request)
    a = own_app(request, slug)
    with db() as c:
        ch = c.execute("SELECT * FROM changes WHERE id=? AND slug=? AND status='ready'", (cid, slug)).fetchone()
    if not a or not ch:
        return RedirectResponse(f"/apps/{slug}/card", status_code=303)
    if keep == "yes":
        try:
            files = json.loads(S.exec(ch["preview"], "cat /home/sprite/app/pending.json", timeout_ms=30000)["stdout"])
            refresh_kit(a["sprite"])
            write_version(a["sprite"], ch["version"], files)
            plan = json.loads(ch["plan"] or "{}")
            start_app_service(a["sprite"], a["owner"], plan.get("needs_docs", a["needs_docs"]), plan.get("web"))
            time.sleep(2)
            errs = run_app_checks(a["sprite"], [] if files.get("page_html") else files.get("checks"))
            if errs:
                use_version(a, a["current"])
                raise RuntimeError(errs[0])
            S.checkpoint(a["sprite"], ch["version"], "kept change " + cid)
            with db() as c:
                c.execute("UPDATE apps SET current=?, versions=versions+1, last_change=?, plan=?, needs_docs=? WHERE slug=?", (ch["version"], now(), ch["plan"], int(bool(plan.get("needs_docs", a["needs_docs"]))), slug))
                c.execute("UPDATE changes SET status='kept', decided=? WHERE id=?", (now(), cid))
            event("change_kept", member, {"slug": slug, "version": ch["version"]})
        except Exception as e:
            with db() as c:
                c.execute("UPDATE changes SET status='failed', error=?, decided=? WHERE id=?", ("The new version did not start, so the live app was put back as it was.", now(), cid))
            event("change_failed", member, {"slug": slug, "error": str(e)[:300]})
    else:
        with db() as c:
            c.execute("UPDATE changes SET status='rejected', decided=? WHERE id=?", (now(), cid))
        event("change_rejected", member, {"slug": slug})
    threading.Thread(target=lambda: _destroy(ch["preview"]), daemon=True).start()
    return RedirectResponse(f"/apps/{slug}/change/{cid}", status_code=303)


NOTES = {"undone": ("ok", "Done. The app is back to the version before your last change."), "first": ("info", "There is nothing to undo. This is the first version."),
         "restored": ("ok", "Done. The app and its data are back to last night’s copy."), "nonight": ("info", "There is no copy from last night yet. One is made every night at 3:30."),
         "undofail": ("bad", "That did not work, and the app was left as it was. Please try again in a minute."), "empty": ("bad", "Say what should be different first."),
         "typename": ("bad", "Nothing was deleted. Tick the box first, then press Delete."), "delfail": ("bad", "The app could not be deleted. Please try again in a minute."),
         "copied": ("ok", "Copied, without your data. They will find it in their list of apps."), "copyfail": ("bad", "The copy could not be made. Please try again in a minute.")}


@app.post("/apps/{slug}/undo")
def undo(request: Request, slug: str, how: str = Form("last")):
    member, _ = who(request)
    a = own_app(request, slug)
    if not a:
        return RedirectResponse("/try", status_code=303)
    note = "first" if how == "last" else "nonight"
    try:
        if how == "last":
            vs = sorted(json.loads(S.exec(a["sprite"], "ls /home/sprite/app/versions | python3 -c 'import sys,json; print(json.dumps(sys.stdin.read().split()))'", timeout_ms=30000)["stdout"]), key=lambda v: int(v[1:]))
            i = vs.index(a["current"]) if a["current"] in vs else len(vs) - 1
            if i > 0:
                use_version(a, vs[i - 1])
                note = "undone"
                event("undo", member, {"slug": slug, "to": vs[i - 1]})
        else:
            night = S.latest_checkpoint(a["sprite"], prefix="night-")
            if night:
                S.restore(a["sprite"], night)
                cur = S.exec(a["sprite"], "cat /home/sprite/app/current", timeout_ms=30000)["stdout"].strip() or "v1"
                use_version(a, cur)
                note = "restored"
                event("restore", member, {"slug": slug, "checkpoint": night})
    except Exception as e:
        note = "undofail"
        event("undo_failed", member, {"slug": slug, "error": str(e)[:200]})
    return RedirectResponse(f"/apps/{slug}/card?m={note}", status_code=303)


@app.post("/apps/{slug}/delete")
def delete_app(request: Request, slug: str, sure: str = Form("")):
    member, _ = who(request)
    a = own_app(request, slug)
    if not a or a["owner"] == "sample":
        return RedirectResponse("/try", status_code=303)
    if sure != "yes":
        return RedirectResponse(f"/apps/{slug}/card?m=typename", status_code=303)
    with db() as c:
        copies = [r["preview"] for r in c.execute("SELECT preview FROM changes WHERE slug=? AND preview IS NOT NULL AND status IN ('ready','building')", (slug,))]
    try:
        S.delete(a["sprite"])
    except ApiError as e:
        if e.status != 404:
            event("delete_failed", member, {"slug": slug, "error": str(e)[:200]})
            return RedirectResponse(f"/apps/{slug}/card?m=delfail", status_code=303)
    for p in copies:
        _destroy(p)
    with db() as c:
        for t in ("apps", "changes", "reminders"):
            c.execute(f"DELETE FROM {t} WHERE slug=?", (slug,))
    if a["owner"] in MEMBERS:
        try:
            svc.forget(a["owner"], ["app-" + slug])
        except Exception as e:
            event("memory_failed", member, {"slug": slug, "error": str(e)[:200]})
    event("delete", member, {"slug": slug})
    return render("message.html", request, title=f"{a['title']} is deleted", text="The app, its data and its computer are gone.")


@app.post("/apps/{slug}/handon")
def handon(request: Request, slug: str, to: str = Form("guest")):
    member, _ = who(request)
    a = own_app(request, slug)
    if not a or to not in MEMBERS or not MEMBERS.get(member, {}).get("admin"):
        return RedirectResponse("/try", status_code=303)
    new_slug = f"{to}-{slug.split('-', 1)[1]}-copy"
    with db() as c:
        if c.execute("SELECT 1 FROM apps WHERE slug=?", (new_slug,)).fetchone():
            new_slug += "-" + uuid.uuid4().hex[:4]
    sprite = app_sprite_name(to, slug.split("-", 1)[1] + "-copy")
    try:
        S.checkpoint(a["sprite"], f"handon-{uuid.uuid4().hex[:4]}", "copy for " + to)
        # copies start from the receiver's template so labels are the receiver's, then get the code only
        tmpl = template_for(to, bool(a["needs_docs"]))
        S.fork(tmpl, S.latest_checkpoint(tmpl) or "v1", sprite)
        files = read_version(a["sprite"], a["current"])
        plan = {**files["about"], "remind": bool(files["about"].get("remind") and MEMBERS[to]["email"])}
        write_version(sprite, "v1", files)
        start_app_service(sprite, to, a["needs_docs"], plan.get("web"))
        with db() as c:
            c.execute("INSERT OR REPLACE INTO apps(slug,sprite,owner,title,description,needs_docs,current,versions,created,plan) VALUES(?,?,?,?,?,?,?,?,?,?)", (new_slug, sprite, to, a["title"], a["description"], a["needs_docs"], "v1", 1, now(), json.dumps(plan)))
        event("handon", member, {"from": slug, "to": to})
    except Exception as e:
        event("handon_failed", member, {"error": str(e)[:200]})
        return RedirectResponse(f"/apps/{slug}/card?m=copyfail", status_code=303)
    return RedirectResponse(f"/apps/{slug}/card?m=copied", status_code=303)


# ------------------------------------------------------------------ board (admin)
KIND_WORDS = {"url": "link", "email": "email", "file": "file", "qr": "QR code", "photo": "picture", "apk": "phone app", "offer": "money offer", "text": "message"}
EVENT_WORDS = {"make": "made an app", "breakout": "ran the security test on an app", "make_failed": "asked for an app that could not be built", "make_stopped": "stopped an app before it was finished", "change_stopped": "stopped a change before it was finished", "check": "checked something", "offer": "checked a money offer", "signin": "signed in", "change_ready": "tried a change on a copy",
               "change_kept": "kept a change", "change_rejected": "turned down a change", "change_failed": "asked for a change that did not work", "undo": "undid a change", "restore": "went back to last night’s copy", "handon": "gave a copy of an app",
               "delete": "deleted an app", "alert": "was sent something dangerous, and the admin was told"}


def nice_time(iso):
    try:
        t = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    return f"{t.day} {t:%b}, {t:%H:%M}"


@app.get("/board", response_class=HTMLResponse)
def board(request: Request):
    member, guest = who(request)
    if not MEMBERS.get(member, {}).get("admin"):
        return render("message.html", request, title="Activity", text="Only the admin can see this page.")
    with db() as c:
        apps = [dict(r) for r in c.execute("SELECT * FROM apps WHERE owner NOT IN ('guest','sample') ORDER BY owner, created")]
        week = (datetime.now(TZ) - timedelta(days=7)).isoformat()
        checks = [dict(r) for r in c.execute("SELECT id, kind, owner, status, result, created, seconds FROM jobs WHERE kind='check' AND status!='stopped' AND created>? ORDER BY created DESC", (week,))]
        events = [dict(r) for r in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT 40")]
    for a in apps:
        st, d = svc.http("GET", svc.app_url(a["sprite"]) + "/elvin/summary", timeout=20)
        a["summary"] = d if st == 200 and isinstance(d, dict) else {}
    for ch in checks:
        ch["result"] = json.loads(ch["result"]) if ch.get("result") else {}
    counts = {}
    for ch in checks:
        if ch["status"] == "running":
            continue
        lv = (ch["result"].get("verdict") or {}).get("level", "unknown")
        counts.setdefault(ch["owner"], {}).setdefault(lv, 0)
        counts[ch["owner"]][lv] += 1
    sprites = []
    try:
        for s in S.list():
            sprites.append({"name": s.get("name"), "status": s.get("status")})
    except Exception:
        pass
    log = []
    for e in events:
        words = EVENT_WORDS.get(e["kind"])
        try:
            d = json.loads(e["detail"] or "{}")
        except ValueError:
            d = {}
        if words:
            log.append({"when": nice_time(e["time"]), "who": MEMBERS.get(e["owner"], {}).get("name", "A guest"), "words": words, "what": d.get("title") or ""})
    for ch in checks:
        ch["when"] = nice_time(ch["created"])
    family = [ch for ch in checks if ch["owner"] in MEMBERS]
    return render("board.html", request, who_am=member, apps=apps, checks=family[:15], guest_checks=len(checks) - len(family), counts=counts, log=log[:20], KINDS=KIND_WORDS, sprites=sprites)


# ------------------------------------------------------------------ scheduled jobs (called by Sprite automations)
def mail_words(r, jid):
    """The reply to a mail: the verdict, what was found, the answer to a question, and where to see it all."""
    v = r.get("verdict") or {}
    out = [r.get("spoken") or "I could not check this. Please try again in a minute."]
    if r.get("answer"):
        a = r["answer"]
        out.append(("From your original, " if a["original"] else "From ") + a["title"] + ":\n" + a["text"])
    if v.get("level") in ("caution", "danger") and v.get("reasons"):
        out.append("What I found:\n" + "\n".join("- " + x[0].upper() + x[1:] for x in v["reasons"][:4]))
    out.append(f"I opened it on a throwaway computer, which is now deleted.\nFull result: {PUBLIC_URL}/check/{jid}")
    return "\n\n".join(out + ["Elvin"])


@app.post("/jobs/mail")
def job_mail(request: Request):
    if not local_only(request):
        return JSONResponse({"error": "not available"}, status_code=403)
    done = []
    try:
        reminded = send_reminders()
    except Exception as e:
        reminded = str(e)[:100]
    known = {a: k for k, m in MEMBERS.items() for a in [m["email"]] + m["also"] if a}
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
        owner = known.get(addr)
        if not owner or (full.get("authentication_results") or {}).get("dmarc") == "fail":  # a stranger, or someone using a member's address
            continue
        got = from_mail(full.get("text") or re.sub(r"<[^>]+>", " ", full.get("html") or ""), full.get("html") or "", full.get("subject") or "")
        jid = uuid.uuid4().hex[:10]
        req = {"kind": got["kind"], "text": got["text"], "file": None, "via": "mail", "note": got["note"]}
        atts = [a for a in full.get("attachments") or [] if not (str(a.get("content_type") or "").startswith("image/") and got["kind"] == "email")]  # a logo inside a forwarded mail is not the thing to check
        if atts:
            a0 = atts[0]
            b = svc.mail_attachment(mid, a0.get("attachment_id") or a0.get("id"))
            if b:
                name = re.sub(r"[^A-Za-z0-9._-]", "_", a0.get("filename") or "attachment")[:80]
                open(os.path.join(DATA, "uploads", f"{jid}_{name}"), "wb").write(b)
                req.update({"kind": classify_input("", name), "file": name, "text": got["note"] or (got["text"][:600] if got["kind"] == "text" else ""), "email_text": got["text"]})
        with db() as c:
            c.execute("INSERT INTO jobs(id,kind,owner,status,step,request,created) VALUES(?,?,?,?,?,?,?)", (jid, "check", owner, "running", "starting", json.dumps(req), now()))
            c.execute("UPDATE mail SET job=? WHERE message_id=?", (jid, mid))
        run_check(jid, owner, req)
        j = job_get(jid)
        svc.mail_send(addr, "Re: " + (full.get("subject") or "your message"), mail_words(j.get("result") or {}, jid), reply_to_id=mid)
        done.append(jid)
    return JSONResponse({"processed": done, "reminders": reminded})


@app.post("/jobs/nightly")
def job_nightly(request: Request):
    if not local_only(request):
        return JSONResponse({"error": "not available"}, status_code=403)
    out = {"checkpointed": [], "deleted": [], "errors": []}
    stamp = datetime.now(TZ).strftime("night-%Y%m%d")
    with db() as c:
        apps = [dict(r) for r in c.execute("SELECT * FROM apps WHERE owner!='sample'")]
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
    for f in os.listdir(os.path.join(DATA, "uploads")):  # copies of what people sent are not kept
        p = os.path.join(DATA, "uploads", f)
        if time.time() - os.path.getmtime(p) > 2 * 86400:
            os.remove(p)
    report = {"day": day, "jobs": rows, "apps": len(apps), **out}
    try:
        svc.records_upload("son", f"elvin-scorecard-{day}.json", json.dumps(report, indent=1).encode())
    except Exception:
        pass
    event("nightly", "son", report)
    return JSONResponse(report)


@app.get("/health")
def health():
    return {"ok": True, "gateways": {p: bool(svc.gateway(p)) for p in ("deepgram", "pinecone", "agentmail", "custom_api")}, "public_url": PUBLIC_URL}
