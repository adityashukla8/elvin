#!/usr/bin/env python3
"""Create or update the whole Elvin installation on Fly.io Sprites from this repo.

Idempotent. Needs .env (see .example.env) with an organization token. Run:  python3 ops/setup.py [step...]
Steps: templates, checkers, services, hub, samples, paper, grants, automations, all (default).
"""
import io, json, os, sys, tarfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from spritesapi import Sprites, ApiError, wait_http

for line in open(os.path.join(ROOT, ".env")):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
E = os.environ
S = Sprites(E["SPRITES_TOKEN"])
ORG = E.get("FLY_ORG", "")
# The host lets a Sprite read a member's documents only when it carries the docs label. The hub's token cannot set labels,
# so there is one template with it and one without, and an app gets the one its plan needs.
OWNERS = {"guest": ["hm-app", "hm-owner-guest"]}
for _m in ("dad", "mum", "son"):
    OWNERS[_m] = ["hm-app", f"hm-owner-{_m}"]
    OWNERS[_m + "-docs"] = ["hm-app", f"hm-owner-{_m}", f"hm-docs-{_m}"]


def read(rel):
    raw = open(os.path.join(ROOT, rel), "rb").read()
    return raw if rel.endswith((".woff2", ".webp", ".png", ".js", ".css", ".json")) else raw.decode()


KIT = ["kit.py", "serve.py", "openpage.py", "elvin.js", "testdata.json"] + ["lib/" + n for n in sorted(os.listdir(os.path.join(ROOT, "kit/lib")))]


def ensure(name, labels, limit):
    if not S.exists(name):
        S.create(name, labels=labels)
        print("created", name)
    S.set_spend_limit(name, limit)


def own(sprite, path):
    S.exec(sprite, f"sudo chown -R sprite:sprite {path}", timeout_ms=60000)


def template_name(owner):
    return "hm-x-template-app-" + ("visitor" if owner == "guest" else owner)


def push_kit(sprite, to):
    """Sends the kit as one archive, which is much quicker than file by file."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for f in KIT:
            t.add(os.path.join(ROOT, "kit", f), arcname=f)
    S.write_file(sprite, "/tmp/kit.tgz", buf.getvalue())
    r = S.exec(sprite, f"sudo mkdir -p {to} && sudo rm -rf {to}/* && sudo tar xzf /tmp/kit.tgz -C {to} --no-same-owner && sudo rm /tmp/kit.tgz && echo ok", timeout_ms=60000)
    assert "ok" in r["stdout"], r["stderr"]


def templates():
    # app template: kit + sample app, no internet
    T = "hm-x-template-app"
    ensure(T, ["hm-app"], E.get("APP_SPEND_LIMIT", "0.15"))
    push_kit(T, "/home/sprite/app/kit")
    S.write_file(T, "/home/sprite/app/versions/v1/app.py", read("kit/sample_app.py"))
    S.write_file(T, "/home/sprite/app/versions/v1/checks.json", json.dumps([{"method": "GET", "path": "/", "expect_text": "Bills due"}]))
    S.write_file(T, "/home/sprite/app/versions/v1/about.json", json.dumps({"title": "Bills due", "description": "sample"}))
    S.write_file(T, "/home/sprite/app/current", "v1")
    own(T, "/home/sprite/app")
    S.put_service(T, "http", 8080, shell="python3 /home/sprite/app/kit/serve.py", env={"APP_DIR": "/home/sprite/app", "PORT": "8080", "OWNER": "template", "CURRENCY": E.get("CURRENCY", "₹")}, description="Elvin family app")
    S.restart_service(T, "http")  # the same settings alone do not reload the code
    S.set_policy(T, S.DENY_ALL)
    assert wait_http(S, T, 8080, "/elvin/about"), "template app did not start"
    cp = S._last(S.checkpoint(T, comment="kit " + time.strftime("%Y%m%d%H%M")))
    cid = S.latest_checkpoint(T)
    for o, labels in OWNERS.items():
        n = template_name(o)
        if S.exists(n):  # updated in place: a deleted name can stay reserved, and forking to it then fails
            push_kit(n, "/home/sprite/app/kit")
            own(n, "/home/sprite/app")
            S.restart_service(n, "http")
        else:
            S.fork(T, cid, n)
        S.set_labels(n, labels)
        S.set_spend_limit(n, E.get("APP_SPEND_LIMIT", "0.15"))
        S.set_policy(n, S.DENY_ALL)
        assert wait_http(S, n, 8080, "/elvin/about"), n + " did not start"
        S.checkpoint(n, comment="kit " + time.strftime("%Y%m%d%H%M"))
        print("owner template", n, labels)


def checkers():
    # tools and open internet, then a sealed fork
    C = "hm-x-template-check"
    ensure(C, ["hm-check"], "0.25")
    r = S.exec(C, "which zbarimg pdftotext tesseract >/dev/null && python3 -c 'import playwright, pyaxmlparser, PIL' 2>/dev/null && echo ready || echo missing", timeout_ms=30000)
    if "ready" not in r["stdout"]:
        S.exec(C, "sudo apt-get update -qq; sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq zbar-tools poppler-utils tesseract-ocr unzip file; python3 -m pip install --quiet --user playwright pyaxmlparser pillow; PATH=$HOME/.local/bin:$PATH python3 -m playwright install --with-deps chromium", timeout_ms=600000)
    CS = "hm-x-template-check-sealed"
    for n in (C, CS):
        if n == CS and not S.exists(CS):
            S.fork(C, S.latest_checkpoint(C), CS)
        for f in ("run.py", "apptest.py"):
            S.write_file(n, "/home/sprite/check/" + f, read("checker/" + f))
        push_kit(n, "/home/sprite/appkit")  # freshly built apps are opened here in a real browser
        S.exec(n, "mkdir -p /home/sprite/job", timeout_ms=20000)
        own(n, "/home/sprite/check /home/sprite/job /home/sprite/appkit")
        if n == CS:
            S.set_policy(CS, S.DENY_ALL)
            S.set_spend_limit(CS, "0.25")
        S.checkpoint(n, comment="checker " + time.strftime("%Y%m%d%H%M"))
    print("checkers done")


SAMPLES = {
    "medicines": ("Guest", "meds", [("Amlodipine 5 mg", "Morning", 0, 21), ("Metformin 500 mg", "Morning", 0, 34), ("Vitamin D", "Afternoon", None, 5), ("Atorvastatin 10 mg", "Night", None, 18)], ["name", "when", "taken", "left"]),
    "policies": ("Guest", "pol", [("Health cover", "Me", 28400, 6, "Ravi, 98xxxxxx10"), ("Car insurance", "The blue car", 9150, 31, "Garage desk"), ("Term life", "Me", 18200, 97, "Meera, 97xxxxxx22")], ["name", "covers", "premium", "due", "agent"]),
    "spending": ("Guest", "sp", [("Electricity bill", 3120, "Bills", -1), ("Vegetables", 640, "Food", -2), ("Gas cylinder", 905, "Home", -4), ("Evening course", 12500, "Learning", -8), ("Milk, monthly", 1860, "Food", -10)], ["what", "amount", "kind", "day"]),
}
# Samples refill themselves with made-up rows once a day, so their dates never go stale.
REFILL = """

_rows, _names, _dates, _done = %r, %r, ("taken", "due", "day"), []


def _refill():
    if _done == [today()]:
        return
    now = datetime.date.today()
    for r in %s.all():
        %s.delete(r["id"])
    for row in _rows:
        v = dict(zip(_names, row))
        for k in _dates:
            if v.get(k) is not None:
                v[k] = max(now + datetime.timedelta(days=v[k]), now.replace(day=1)).isoformat()
        %s.add(**v)
    _done[:] = [today()]


_home = app.routes[("GET", "/")]
app.routes[("GET", "/")] = lambda ctx: (_refill(), _home(ctx))[1]
"""


def samples():
    """Three finished apps any visitor can open and nobody can change. Each has its own sealed Sprite."""
    rows = []
    for n, (who, var, data, names) in SAMPLES.items():
        sp, tmpl = f"hm-x-app-sample-{n}", template_name("guest")
        if S.exists(sp):
            S.delete(sp)
            time.sleep(2)
        S.fork(tmpl, S.latest_checkpoint(tmpl), sp)
        code = read(f"kit/samples/{n}.py").replace("from kit import *", "from kit import *\nimport datetime", 1) + REFILL % (data, names, var, var, var)
        S.write_file(sp, "/home/sprite/app/versions/v1/app.py", code)
        S.exec(sp, "rm -f /home/sprite/app/data/*", timeout_ms=20000)
        own(sp, "/home/sprite/app")
        S.put_service(sp, "http", 8080, shell="python3 /home/sprite/app/kit/serve.py", env={"APP_DIR": "/home/sprite/app", "PORT": "8080", "OWNER": who, "CURRENCY": E.get("CURRENCY", "₹")}, description="Elvin sample app")
        S.restart_service(sp, "http")
        S.set_spend_limit(sp, E.get("APP_SPEND_LIMIT", "0.15"))
        assert wait_http(S, sp, 8080, "/elvin/about"), sp + " did not start"
        S.checkpoint(sp, "ready", "sample")
        title = json.loads(S.exec(sp, "curl -s http://127.0.0.1:8080/elvin/about", timeout_ms=20000)["stdout"])["title"]
        rows.append((f"sample-{n}", sp, title))
        print("sample", sp)
    S.write_file("hm-hub", "/tmp/samples.json", json.dumps(rows))
    print(S.exec("hm-hub", """python3 - <<'P'
import json, sqlite3
c = sqlite3.connect("/home/sprite/hub/data/hub.db")
for slug, sprite, title in json.load(open("/tmp/samples.json")):
    c.execute("INSERT OR REPLACE INTO apps(slug,sprite,owner,title,description,needs_docs,current,versions,created) VALUES(?,?,'sample',?,'',0,'v1',1,datetime('now'))", (slug, sprite, title))
c.commit(); print("listed")
P""", timeout_ms=20000)["stdout"])


# Public copies of apps Elvin built for the family: (the app it is copied from, who a stranger's copy speaks to).
OPEN_SAMPLES = {
    "globe": ("son-world-art-globe", "A curious adult exploring art from around the world"),
    "volcano": ("son-tap-discover-3d", "A small child, about 3 to 6, with a grown-up helping to type"),
    "timeline": ("dad-history-timeline", "An adult who is curious about history"),
    "watch": ("mum-paste-and-watch", "An adult who wants to grasp long or tricky text quickly"),
    "payroll": ("son-timesheet-payroll", "A manager running timesheets and payroll for a team of 30 invented people"),
}
# The payroll entries end on this day, so its public copy stays on it. Otherwise this week and this month would soon be empty.
SAMPLE_DAY = {"payroll": ("const today=()=>ymd(new Date());", 'const today=()=>"2026-12-30";')}


def open_samples():
    """Copies of family apps that anyone can open. The family's own app is only read. Every visitor gets a private copy of the entries, see VISITORS in the kit."""
    ask = lambda code: S.exec("hm-hub", "python3 - <<'P'\nimport json, sqlite3\nc = sqlite3.connect('/home/sprite/hub/data/hub.db', timeout=20)\n" + code + "\nP", timeout_ms=30000)["stdout"]
    have = {r[0]: r for r in json.loads(ask("print(json.dumps([list(r) for r in c.execute('SELECT slug, sprite, title, description, current, plan FROM apps')]))"))}
    for n, (source, reader) in OPEN_SAMPLES.items():
        _, src, title, about, current, plan = have[source]
        plan = json.loads(plan)
        assert not plan.get("needs_docs"), source + " reads documents, so it is never made public"
        plan["audience"]["who"], plan["remind"] = reader, False
        sp = f"hm-x-app-sample-{n}"
        if not S.exists(sp):
            S.checkpoint(src, comment="for the public sample")
            S.fork(src, S.latest_checkpoint(src), sp)
        S.set_labels(sp, OWNERS["guest"])
        S.set_policy(sp, [{"domain": h, "action": "allow"} for h in plan.get("web") or []] + S.DENY_ALL)
        push_kit(sp, "/home/sprite/app/kit")
        S.exec(sp, "python3 -c \"import sqlite3; c = sqlite3.connect('/home/sprite/app/data/app.db'); c.execute('DROP TABLE IF EXISTS bills'); c.commit(); c.execute('VACUUM')\"; rm -rf /home/sprite/app/data/visitors", timeout_ms=30000)
        if n in SAMPLE_DAY:
            page, (was, now) = f"/home/sprite/app/versions/{current}/page.html", SAMPLE_DAY[n]
            html = S.exec(sp, "cat " + page, timeout_ms=20000)["stdout"]
            assert html.count(was) + html.count(now) == 1, sp + " works out today in another way now"
            S.write_file(sp, page, html.replace(was, now))
        own(sp, "/home/sprite/app")
        S.put_service(sp, "http", 8080, shell="python3 /home/sprite/app/kit/serve.py", env={"APP_DIR": "/home/sprite/app", "PORT": "8080", "OWNER": "Guest", "CURRENCY": E.get("CURRENCY", "₹"), "WEB_HOSTS": ",".join(plan.get("web") or []), "VISITORS": "1"}, description="Elvin sample app")
        S.restart_service(sp, "http")
        S.set_spend_limit(sp, E.get("SAMPLE_SPEND_LIMIT", "0.40"))
        assert wait_http(S, sp, 8080, "/elvin/about"), sp + " did not start"
        S.checkpoint(sp, comment="sample " + time.strftime("%Y%m%d%H%M"))
        row = json.dumps([f"sample-{n}", sp, title, about, current, json.dumps(plan)])
        S.write_file("hm-hub", "/tmp/sample.json", row)
        print("sample", sp, ask("c.execute(\"INSERT OR REPLACE INTO apps(slug,sprite,owner,title,description,needs_docs,current,versions,plan,created) SELECT ?,?,'sample',?,?,0,?,1,?,datetime('now')\", json.load(open('/tmp/sample.json'))); c.commit(); print('listed')").strip())


def services():
    ensure("hm-builder", ["hm-builder"], E.get("BUILDER_SPEND_LIMIT", "0.75"))
    for f in ("server.py", "formats.py"):
        S.write_file("hm-builder", "/home/sprite/builder/" + f, read("builder/" + f))
    own("hm-builder", "/home/sprite/builder")
    S.put_service("hm-builder", "build", 8090, shell="python3 /home/sprite/builder/server.py", env={"MODEL_NAME": E.get("MODEL_NAME", "claude-sonnet-5-6"), "PORT": "8090"}, description="Elvin builder: the only Sprite that may call the model")
    S.restart_service("hm-builder", "build")
    S.set_policy("hm-builder", S.DENY_ALL)
    ensure("hm-records", ["hm-records"], E.get("RECORDS_SPEND_LIMIT", "0.50"))
    S.exec("hm-records", "which pdftotext >/dev/null || (sudo apt-get update -qq; sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq poppler-utils)", timeout_ms=400000)
    S.write_file("hm-records", "/home/sprite/records/server.py", read("records/server.py"))
    own("hm-records", "/home/sprite/records")
    ids = {"dad": E["BOX_FOLDER_DAD"], "mum": E["BOX_FOLDER_MUM"], "son": E["BOX_FOLDER_SON"]}
    for i, (m, fid) in enumerate(ids.items()):
        S.put_service("hm-records", f"docs-{m}", 8101 + i, shell=f"python3 /home/sprite/records/server.py docs-{m} {8101 + i} {fid}", description=f"{m}'s documents: GET /list, /text/<id>, /file/<id>")
    S.put_service("hm-records", "records", 8100, shell="python3 /home/sprite/records/server.py records 8100 " + ",".join(f"{m}={v}" for m, v in {**ids, "sample": E.get("BOX_FOLDER_SAMPLE")}.items() if v), description="hub access to all folders")
    S.set_policy("hm-records", S.DENY_ALL)
    print("services done")


def hub():
    H = "hm-hub"
    ensure(H, ["hm-hub"], E.get("HUB_SPEND_LIMIT", "1.50"))
    busy = S.exec(H, """python3 -c "import sqlite3;print(sqlite3.connect('/home/sprite/hub/data/hub.db').execute(\\"select (select count(*) from jobs where status='running')+(select count(*) from changes where status='building')\\").fetchone()[0])" 2>/dev/null""", timeout_ms=30000)["stdout"].strip()
    if busy not in ("", "0") and "--force" not in sys.argv:
        sys.exit(f"{busy} job(s) are running and a restart would interrupt them. Try again shortly, or add --force.")
    S.exec(H, "python3 -c 'import fastapi, uvicorn, jinja2, multipart' 2>/dev/null || python3 -m pip install --quiet --user fastapi uvicorn jinja2 python-multipart", timeout_ms=400000)
    files = {"app.py": "hub/app.py", "services.py": "hub/services.py", "router.py": "hub/router.py", "breakout.py": "hub/breakout.py", "papers.py": "hub/papers.py", "spritesapi.py": "ops/spritesapi.py", "kit/KIT.md": "kit/KIT.md", "kit/OPEN.md": "kit/OPEN.md"}
    files.update({f"kit/{f}": f"kit/{f}" for f in KIT})
    for base, _, names in os.walk(os.path.join(ROOT, "hub/static")):
        for n in names:
            rel = os.path.relpath(os.path.join(base, n), os.path.join(ROOT, "hub"))
            files[rel] = "hub/" + rel
    for f in os.listdir(os.path.join(ROOT, "hub/templates")):
        files["templates/" + f] = "hub/templates/" + f
    for dst, src in files.items():
        S.write_file(H, f"/home/sprite/hub/{dst}", read(src))
    S.exec(H, "mkdir -p /home/sprite/hub/data", timeout_ms=20000)
    own(H, "/home/sprite/hub")
    S.update(H, {"url_settings": {"auth": "public"}})
    pub = S.discovery(H)["data"]["sprite"]["services"].get("http", {}).get("public_url") or f"https://http--{H}--default--{ORG}.sprites.app"
    keys = ["WORKOS_CLIENT_ID", "PINECONE_INDEX_NAME", "ELVIN_INBOX", "DAD_EMAIL", "MUM_EMAIL", "SON_EMAIL", "DAD_LANGUAGE", "MUM_LANGUAGE", "SON_LANGUAGE", "DAD_NAME", "MUM_NAME", "SON_NAME", "DAD_MAIL_ALSO", "MUM_MAIL_ALSO", "SON_MAIL_ALSO", "HUB_SESSION_SECRET", "HUB_SPRITES_TOKEN", "GUEST_BUILDS_PER_DAY", "GUEST_APP_TTL_HOURS", "HUB_TIMEZONE", "MODEL_NAME"]
    env = {k: E[k] for k in keys if E.get(k)}
    env.update({"HUB_PUBLIC_URL": pub, "PORT": "8080", "CURRENCY": E.get("CURRENCY", "₹"), "PATH": "/home/sprite/.local/bin:/usr/local/bin:/usr/bin:/bin"})
    S.put_service(H, "http", 8080, shell="cd /home/sprite/hub && /home/sprite/.local/bin/uvicorn app:app --host 0.0.0.0 --port 8080", env=env, description="Elvin hub: the family's front door")
    S.restart_service(H, "http")  # new files alone do not reload the code
    time.sleep(3)
    S.set_policy(H, [{"domain": "api.sprites.dev", "action": "allow"}, {"domain": "*", "action": "deny"}])
    assert wait_http(S, H, 8080, "/health", tries=40), "hub did not start"
    print("hub up at", pub)


def paper():
    """The made-up policy any visitor may ask about. It goes through the same Box and index steps as a real one."""
    H, code = "hm-hub", """
import glob, hashlib, json, os, sys
for p in glob.glob('/proc/[0-9]*/environ'):  # the settings of the running hub, so no key passes through a command line
    try:
        e = dict(x.split('=', 1) for x in open(p).read().split(chr(0)) if '=' in x)
    except OSError:
        continue
    if e.get('HUB_SPRITES_TOKEN') and e.get('HUB_PUBLIC_URL'):
        os.environ.update(e); break
import app as A
pdf = open('/tmp/sample.pdf', 'rb').read()
sha = hashlib.sha256(pdf).hexdigest()
with A.db() as c:
    old = [dict(r) for r in c.execute("SELECT * FROM papers WHERE owner='sample'")]
if len(old) == 1 and old[0]['sha256'] == sha:
    print('sample paper unchanged'); sys.exit()
pages = json.load(open('/tmp/sample.json'))
facts = A.read_facts('file', {'file': 'policy.pdf'}, pages)
assert facts and facts['number'] and facts['ends'], facts
pid, title = A.store_paper('sample', 'policy.pdf', pdf, {'pages': pages, 'facts': facts, 'sha256': sha}, False)
for o in old:
    A.forget_paper('sample', o['id'])
    with A.db() as c:
        c.execute('DELETE FROM papers WHERE id=?', (o['id'],))
print('sample paper saved', pid, title)
"""
    pdf = os.path.join(ROOT, "samples/meadowlark-policy.pdf")
    S.write_file("hm-records", "/tmp/sample.pdf", open(pdf, "rb").read())  # the one computer that has the PDF reader
    pages = S.exec("hm-records", "pdftotext -layout /tmp/sample.pdf -; sudo rm -f /tmp/sample.pdf", timeout_ms=60000)["stdout"].split("\f")[:-1]
    S.write_file(H, "/tmp/sample.pdf", open(pdf, "rb").read())
    S.write_file(H, "/tmp/sample.json", json.dumps(pages))
    S.write_file(H, "/home/sprite/hub/_paper.py", code)
    r = S.exec(H, "cd /home/sprite/hub && python3 _paper.py; sudo rm -f _paper.py /tmp/sample.*", timeout_ms=170000)
    print(r["stdout"].strip() or r["stderr"][-600:])


def grants():
    wanted = [("hub-to-app", "http", ["hm-hub"], ["hm-app"]), ("hub-to-check", "http", ["hm-hub"], ["hm-check"]), ("hub-to-builder", "build", ["hm-hub"], ["hm-builder"]),
              ("hub-to-records", "records", ["hm-hub"], ["hm-records"])] + [(f"docs-{o}", f"docs-{o}", [f"hm-docs-{o}"], ["hm-records"]) for o in ("dad", "mum", "son")]
    for gid, svc, src, dst in wanted:
        try:
            S.create_grant(gid, svc, src, dst)
            print("grant", gid)
        except ApiError as e:
            if e.status != 409:
                raise
    print("grants done")


def automations():
    S.put_automation("hm-hub", "mail", "*/5 * * * *", E.get("HUB_TIMEZONE", "Asia/Kolkata"), argv=["sh", "-lc", "curl -s -m 280 -X POST http://127.0.0.1:8080/jobs/mail"], after="sleep_if_woken", timeout=300)
    S.put_automation("hm-hub", "nightly", "30 3 * * *", E.get("HUB_TIMEZONE", "Asia/Kolkata"), argv=["sh", "-lc", "curl -s -m 1200 -X POST http://127.0.0.1:8080/jobs/nightly"], after="sleep_if_woken", timeout=1500)
    print("automations done")


if __name__ == "__main__":
    steps = [a for a in sys.argv[1:] if a != "--force"] or ["all"]
    for st in steps:
        if st == "all":
            grants(); templates(); checkers(); services(); hub(); samples(); paper(); automations()
        else:
            globals()[st]()
