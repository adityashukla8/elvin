"""Section 17 checks, platform half: template, fork, labels, policy, grants, discovery, lifecycle grants, scoped token."""
import json, os, sys, time, traceback
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from spritesapi import Sprites, ApiError, wait_http

for line in open(os.path.join(os.path.dirname(__file__), "..", "..", ".env")):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

S = Sprites()
R = {}
def ok(key, value): R[key] = value; print(f"[{key}] {json.dumps(value)[:600]}", flush=True)
def fail(key, e): R[key] = {"error": str(e)[:600]}; print(f"[{key}] ERROR {str(e)[:600]}", flush=True)

TINY = '''import http.server, json, os, socketserver
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"sprite": os.environ.get("SPRITE_NAME", "?"), "path": self.path}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer(("0.0.0.0", 8080), H) as s: s.serve_forever()
'''

def ensure(name, labels, limit):
    if not S.exists(name):
        t = time.time(); S.create(name, labels=labels); ok(f"create.{name}", {"seconds": round(time.time() - t, 1)})
    try: S.set_spend_limit(name, limit)
    except ApiError as e: fail(f"spend.{name}", e)

try:
    # V1 and template
    ensure("hm-app-template", ["hm-app"], os.environ.get("APP_SPEND_LIMIT", "0.15"))
    S.write_file("hm-app-template", "/home/sprite/app/tiny.py", TINY)
    S.put_service("hm-app-template", "http", 8080, shell="python3 /home/sprite/app/tiny.py",
                  description="Elvin app http service")
    ok("template.service", wait_http(S, "hm-app-template", 8080))
    r = S.exec("hm-app-template", "python3 --version; which pdftotext curl sqlite3; sprite-env --help 2>&1 | head -40", timeout_ms=30000)
    ok("template.tools", r["stdout"][:900])
    S.set_policy("hm-app-template", S.DENY_ALL)
    r = S.exec("hm-app-template", "curl -s -m 8 -o /dev/null -w '%{http_code}' https://example.com/ || echo blocked; echo; curl -s -m 8 http://sprite.internal/v1/gateway/list | head -c 300", timeout_ms=30000)
    ok("template.denyall.then.gateway", r["stdout"][:400])
    cp = S._last(S.checkpoint("hm-app-template", cid="v1", comment="tiny app, deny all"))
    ok("template.checkpoint", cp)
except Exception as e:
    fail("template", e); traceback.print_exc()

# V2 fork timing, V4 inheritance
try:
    if S.exists("hm-app-chk1"): S.delete("hm-app-chk1"); time.sleep(3)
    t0 = time.time(); ev = S.fork("hm-app-template", "v1", "hm-app-chk1"); t1 = time.time()
    first = None
    for i in range(40):
        r = S.exec("hm-app-chk1", "curl -s -m 5 http://127.0.0.1:8080/", timeout_ms=15000)
        if r["stdout"].startswith("{"): first = time.time(); break
        time.sleep(1.5)
    ok("V2.fork", {"fork_call_s": round(t1 - t0, 1), "first_http_answer_s": round((first or time.time()) - t0, 1), "answered": bool(first)})
    g = S.get("hm-app-chk1")
    ok("V4.fork.labels.policy", {"labels": g.get("labels"), "policy": S.get_policy("hm-app-chk1")})
    S.add_labels("hm-app-chk1", ["hm-owner-dad", "chk-label"])
    ok("V5.add_labels", S.get("hm-app-chk1").get("labels"))
except Exception as e:
    fail("fork", e); traceback.print_exc()

# hub, grants, V3, V12, V13
try:
    ensure("hm-hub", ["hm-hub"], os.environ.get("HUB_SPEND_LIMIT", "1.50"))
    S.write_file("hm-hub", "/home/sprite/app/tiny.py", TINY)
    S.put_service("hm-hub", "http", 8080, shell="python3 /home/sprite/app/tiny.py", description="placeholder")
    wait_http(S, "hm-hub", 8080)
    for gid, svc, src, dst in [("hub-to-app", "http", "hm-hub", "hm-app"), ("chk-app-to-hub", "http", "chk-label", "hm-hub")]:
        try: S.create_grant(gid, svc, [src], [dst], "check")
        except ApiError as e:
            if e.status not in (409,): raise
    time.sleep(3)
    r = S.exec("hm-hub", "curl -s -m 20 http://http--hm-app-chk1.sprite.internal/", timeout_ms=40000)
    ok("grant.hub_to_app", r["stdout"][:200] or r["stderr"][:200])
    r = S.exec("hm-app-chk1", "curl -s -m 20 http://http--hm-hub.sprite.internal/ ; echo; curl -s -m 8 -o /dev/null -w '%{http_code}' https://example.com/ || echo blocked", timeout_ms=40000)
    ok("V3.denyall_app_calls_hub_grant", r["stdout"][:300] or r["stderr"][:300])
    ok("V12.discovery.hub", S.discovery("hm-hub"))
    S.delete_grant("http", "chk-app-to-hub"); time.sleep(3)
    r = S.exec("hm-app-chk1", "curl -s -m 15 -o /dev/null -w '%{http_code}' http://http--hm-hub.sprite.internal/ || echo refused", timeout_ms=40000)
    ok("V13.grant_deleted", r["stdout"][:200] or r["stderr"][:200])
except Exception as e:
    fail("grants", e); traceback.print_exc()

# lifecycle grants from inside the hub
try:
    for gid, svc in [("hub-forks-apps", "sprite.fork"), ("hub-execs-apps", "sprite.exec"), ("hub-destroys-apps", "sprite.destroy"),
                     ("hub-checkpoints-apps", "sprite.checkpoint"), ("hub-restores-apps", "sprite.restore"), ("hub-creates", "sprite.create")]:
        try: S.create_grant(gid, svc, ["hm-hub"], ["hm-app"], "hub manages app sprites")
        except ApiError as e:
            if e.status != 409: fail(f"grant.{gid}", e)
    time.sleep(3)
    r = S.exec("hm-hub", "sprite-env sprite --help 2>&1 | head -60; echo ====; sprite-env sprite fork --help 2>&1 | head -40", timeout_ms=30000)
    ok("lifecycle.help", r["stdout"][:2500] or r["stderr"][:800])
    r = S.exec("hm-hub", "sprite-env sprite fork hm-app-template v1 hm-app-chk2 2>&1 | tail -5; echo ====; sprite-env sprite exec hm-app-chk1 -- hostname 2>&1 | tail -3", timeout_ms=120000)
    ok("lifecycle.fork_from_hub", r["stdout"][:1200] or r["stderr"][:800])
    ok("lifecycle.chk2.exists", S.exists("hm-app-chk2"))
except Exception as e:
    fail("lifecycle", e); traceback.print_exc()

# V6 scoped token (not printed)
try:
    t = S.mint_token("check: narrow token", ttl=600, name_prefix="hm-app-", max_sprites=1)
    ok("V6.scoped_token", {k: v for k, v in (t or {}).items() if k not in ("token", "access_token", "secret")})
except Exception as e:
    fail("V6", e)

# cleanup test forks
for n in ("hm-app-chk1", "hm-app-chk2"):
    try:
        if S.exists(n): S.delete(n); ok(f"cleanup.{n}", "deleted")
    except Exception as e: fail(f"cleanup.{n}", e)
json.dump(R, open("check_platform.json", "w"), indent=1)
print("DONE platform")
