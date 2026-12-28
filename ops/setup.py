#!/usr/bin/env python3
"""Create or update the whole Elf installation on Fly.io Sprites from this repo.

Idempotent. Needs .env (see .example.env) with an organization token. Run:  python3 ops/setup.py [step...]
Steps: templates, services, hub, grants, automations, all (default).
"""
import json, os, sys, time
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
OWNERS = {"dad": ["hm-app", "hm-owner-dad", "hm-docs-dad"], "mum": ["hm-app", "hm-owner-mum", "hm-docs-mum"],
          "son": ["hm-app", "hm-owner-son", "hm-docs-son"], "guest": ["hm-app", "hm-owner-guest"]}


def read(rel):
    return open(os.path.join(ROOT, rel)).read()


def ensure(name, labels, limit):
    if not S.exists(name):
        S.create(name, labels=labels)
        print("created", name)
    S.set_spend_limit(name, limit)


def own(sprite, path):
    S.exec(sprite, f"sudo chown -R sprite:sprite {path}", timeout_ms=60000)


def templates():
    # app template: kit + sample app, no internet
    T = "hm-x-template-app"
    ensure(T, ["hm-app"], E.get("APP_SPEND_LIMIT", "0.15"))
    for f in ("kit.py", "serve.py"):
        S.write_file(T, f"/home/sprite/app/kit/{f}", read(f"kit/{f}"))
    S.write_file(T, "/home/sprite/app/versions/v1/app.py", read("kit/sample_app.py"))
    S.write_file(T, "/home/sprite/app/versions/v1/checks.json", json.dumps([{"method": "GET", "path": "/", "expect_text": "Bills due"}]))
    S.write_file(T, "/home/sprite/app/versions/v1/about.json", json.dumps({"title": "Bills due", "description": "sample"}))
    S.write_file(T, "/home/sprite/app/current", "v1")
    own(T, "/home/sprite/app")
    S.put_service(T, "http", 8080, shell="python3 /home/sprite/app/kit/serve.py", env={"APP_DIR": "/home/sprite/app", "PORT": "8080", "OWNER": "template", "CURRENCY": E.get("CURRENCY", "₹")}, description="Elf family app")
    S.set_policy(T, S.DENY_ALL)
    assert wait_http(S, T, 8080, "/elf/about"), "template app did not start"
    cp = S._last(S.checkpoint(T, comment="kit " + time.strftime("%Y%m%d%H%M")))
    cid = [c["id"] for c in S.checkpoints(T)][-1]
    for o, labels in OWNERS.items():
        n = f"hm-x-template-app-{o}"
        if S.exists(n):
            S.delete(n)
            time.sleep(2)
        S.fork(T, cid, n)
        time.sleep(2)
        S.set_labels(n, labels)
        S.set_spend_limit(n, E.get("APP_SPEND_LIMIT", "0.15"))
        S.checkpoint(n, "v1", f"owner template {o}")
        print("owner template", n, labels)
    # checker templates: tools, open internet, then a sealed fork
    C = "hm-x-template-check"
    ensure(C, ["hm-check"], "0.25")
    r = S.exec(C, "which zbarimg pdftotext >/dev/null && python3 -c 'import playwright, pyaxmlparser, PIL' 2>/dev/null && echo ready || echo missing", timeout_ms=30000)
    if "ready" not in r["stdout"]:
        S.exec(C, "sudo apt-get update -qq; sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq zbar-tools poppler-utils unzip file; python3 -m pip install --quiet --user playwright pyaxmlparser pillow; PATH=$HOME/.local/bin:$PATH python3 -m playwright install --with-deps chromium", timeout_ms=600000)
    S.write_file(C, "/home/sprite/check/run.py", read("checker/run.py"))
    S.exec(C, "mkdir -p /home/sprite/job", timeout_ms=20000)
    own(C, "/home/sprite/check /home/sprite/job")
    S.checkpoint(C, comment="checker " + time.strftime("%Y%m%d%H%M"))
    cid = [c["id"] for c in S.checkpoints(C)][-1]
    CS = "hm-x-template-check-sealed"
    if S.exists(CS):
        S.delete(CS)
        time.sleep(2)
    S.fork(C, cid, CS)
    time.sleep(2)
    S.set_policy(CS, S.DENY_ALL)
    S.set_spend_limit(CS, "0.25")
    S.checkpoint(CS, comment="sealed checker")
    print("templates done")


def services():
    ensure("hm-builder", ["hm-builder"], E.get("BUILDER_SPEND_LIMIT", "0.75"))
    S.write_file("hm-builder", "/home/sprite/builder/server.py", read("builder/server.py"))
    own("hm-builder", "/home/sprite/builder")
    S.put_service("hm-builder", "build", 8090, shell="python3 /home/sprite/builder/server.py", env={"MODEL_NAME": E.get("MODEL_NAME", "claude-sonnet-5-6"), "PORT": "8090"}, description="Elf builder: the only Sprite that may call the model")
    S.set_policy("hm-builder", S.DENY_ALL)
    ensure("hm-records", ["hm-records"], E.get("RECORDS_SPEND_LIMIT", "0.50"))
    S.exec("hm-records", "which pdftotext >/dev/null || (sudo apt-get update -qq; sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq poppler-utils)", timeout_ms=400000)
    S.write_file("hm-records", "/home/sprite/records/server.py", read("records/server.py"))
    own("hm-records", "/home/sprite/records")
    ids = {"dad": E["BOX_FOLDER_DAD"], "mum": E["BOX_FOLDER_MUM"], "son": E["BOX_FOLDER_SON"]}
    for i, (m, fid) in enumerate(ids.items()):
        S.put_service("hm-records", f"docs-{m}", 8101 + i, shell=f"python3 /home/sprite/records/server.py docs-{m} {8101 + i} {fid}", description=f"{m}'s documents: GET /list, /text/<id>, /file/<id>")
    S.put_service("hm-records", "records", 8100, shell="python3 /home/sprite/records/server.py records 8100 " + ",".join(f"{m}={v}" for m, v in ids.items()), description="hub access to all folders")
    S.set_policy("hm-records", S.DENY_ALL)
    print("services done")


def hub():
    H = "hm-hub"
    ensure(H, ["hm-hub"], E.get("HUB_SPEND_LIMIT", "1.50"))
    S.exec(H, "python3 -c 'import fastapi, uvicorn, jinja2, multipart' 2>/dev/null || python3 -m pip install --quiet --user fastapi uvicorn jinja2 python-multipart", timeout_ms=400000)
    files = {"app.py": "hub/app.py", "services.py": "hub/services.py", "spritesapi.py": "ops/spritesapi.py", "kit/kit.py": "kit/kit.py", "kit/serve.py": "kit/serve.py", "kit/KIT.md": "kit/KIT.md", "static/app.css": "hub/static/app.css", "static/app.js": "hub/static/app.js"}
    for f in os.listdir(os.path.join(ROOT, "hub/templates")):
        files["templates/" + f] = "hub/templates/" + f
    for dst, src in files.items():
        S.write_file(H, f"/home/sprite/hub/{dst}", read(src))
    S.exec(H, "mkdir -p /home/sprite/hub/data", timeout_ms=20000)
    own(H, "/home/sprite/hub")
    S.update(H, {"url_settings": {"auth": "public"}})
    pub = S.discovery(H)["data"]["sprite"]["services"].get("http", {}).get("public_url") or f"https://http--{H}--default--{ORG}.sprites.app"
    keys = ["WORKOS_CLIENT_ID", "PINECONE_INDEX_NAME", "ELF_INBOX", "DAD_EMAIL", "MUM_EMAIL", "SON_EMAIL", "DAD_LANGUAGE", "MUM_LANGUAGE", "SON_LANGUAGE", "HUB_SESSION_SECRET", "HUB_SPRITES_TOKEN", "GUEST_BUILDS_PER_DAY", "GUEST_APP_TTL_HOURS", "HUB_TIMEZONE", "MODEL_NAME"]
    env = {k: E[k] for k in keys if E.get(k)}
    env.update({"HUB_PUBLIC_URL": pub, "PORT": "8080", "CURRENCY": E.get("CURRENCY", "₹"), "PATH": "/home/sprite/.local/bin:/usr/local/bin:/usr/bin:/bin"})
    S.put_service(H, "http", 8080, shell="cd /home/sprite/hub && /home/sprite/.local/bin/uvicorn app:app --host 0.0.0.0 --port 8080", env=env, description="Elf hub: the family's front door")
    S.set_policy(H, [{"domain": "api.sprites.dev", "action": "allow"}, {"domain": "*", "action": "deny"}])
    assert wait_http(S, H, 8080, "/health", tries=40), "hub did not start"
    print("hub up at", pub)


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
    steps = sys.argv[1:] or ["all"]
    for st in steps:
        if st == "all":
            grants(); templates(); services(); hub(); automations()
        else:
            globals()[st]()
