"""Section 17 checks, connector half: model, Deepgram, WorkOS, Box, Pinecone, AgentMail, PDF text."""
import json, os, sys, time, traceback
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from spritesapi import Sprites, ApiError

for line in open(os.path.join(os.path.dirname(__file__), "..", "..", ".env")):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

S = Sprites()
R = {}
def ok(key, value): R[key] = value; print(f"[{key}] {json.dumps(value)[:700]}", flush=True)
def fail(key, e): R[key] = {"error": str(e)[:600]}; print(f"[{key}] ERROR {str(e)[:600]}", flush=True)

def ensure(name, labels, limit):
    if not S.exists(name):
        t = time.time(); S.create(name, labels=labels); ok(f"create.{name}", {"seconds": round(time.time() - t, 1)})
    try: S.set_spend_limit(name, limit)
    except ApiError as e: fail(f"spend.{name}", e)

def find(sprite, provider):
    r = S.exec(sprite, f"sprite-env connectors find {provider}", timeout_ms=30000)
    try: return json.loads(r["stdout"])
    except Exception: return {"raw": r["stdout"][:500], "err": r["stderr"][:300]}

try:
    for c in S.connections():
        ok(f"usage.{c['provider']}", {"snippet": (c.get("usage_snippet") or "")[:500], "info": str(c.get("provider_info"))[:300]})
except Exception as e: fail("usage", e)

# V7 model from builder, with deny-all applied to confirm the gateway still works
try:
    ensure("hm-builder", ["hm-builder"], os.environ.get("BUILDER_SPEND_LIMIT", "0.75"))
    S.set_policy("hm-builder", S.DENY_ALL)
    f = find("hm-builder", "claude"); ok("V7.find", {k: f.get(k) for k in ("match",)} | {"gw": (f.get("connector") or {}).get("gateway_base_url")})
    gw = (f.get("connector") or {}).get("gateway_base_url")
    model = os.environ.get("MODEL_NAME", "claude-sonnet-5-6")
    body = json.dumps({"model": model, "max_tokens": 20, "messages": [{"role": "user", "content": "Reply with the single word: ready"}]})
    r = S.exec("hm-builder", f"curl -s -m 60 -X POST '{gw}/v1/messages' -H 'content-type: application/json' -H 'anthropic-version: 2023-06-01' -d '{body}'", timeout_ms=90000)
    ok("V7.model_reply", r["stdout"][:500])
except Exception as e: fail("V7", e); traceback.print_exc()

# hub connectors: Deepgram, WorkOS, Pinecone, AgentMail
try:
    ensure("hm-hub", ["hm-hub"], os.environ.get("HUB_SPEND_LIMIT", "1.50"))
    for p in ("deepgram", "pinecone", "agentmail", "custom_api", "workos"):
        f = find("hm-hub", p); ok(f"find.{p}", {"match": f.get("match"), "gw": (f.get("connector") or {}).get("gateway_base_url"), "snippet": ((f.get("connector") or {}).get("usage_snippet") or "")[:300], "raw": f.get("raw")})
    dg = (find("hm-hub", "deepgram").get("connector") or {}).get("gateway_base_url")
    if dg:
        r = S.exec("hm-hub", f"curl -s -m 60 -X POST '{dg}/v1/speak?model=aura-2-thalia-en' -H 'content-type: application/json' -d '{{\"text\":\"Hello, this is Elvin. Nothing suspicious found.\"}}' -o /tmp/elvin.mp3 -w '%{{http_code}} %{{size_download}}'; file /tmp/elvin.mp3 2>/dev/null | head -c 200", timeout_ms=90000)
        ok("V8.tts", r["stdout"][:300] + r["stderr"][:200])
        r = S.exec("hm-hub", f"curl -s -m 90 -X POST '{dg}/v1/listen?model=nova-3&language=en&smart_format=true' -H 'content-type: audio/mpeg' --data-binary @/tmp/elvin.mp3 | head -c 1200", timeout_ms=120000)
        ok("V8.stt", r["stdout"][:800] + r["stderr"][:200])
        r = S.exec("hm-hub", f"curl -s -m 60 -X POST '{dg}/v1/speak?model=aura-2-thalia-en' -H 'content-type: application/json' -d '{{\"text\":\"नमस्ते, यह एल्फ है\"}}' -o /tmp/elvin_hi.mp3 -w '%{{http_code}} %{{size_download}}'; curl -s -m 60 '{dg}/v1/models' | head -c 1500", timeout_ms=90000)
        ok("V8.hindi_and_models", r["stdout"][:1600])
    wo = (find("hm-hub", "custom_api").get("connector") or {}).get("gateway_base_url")
    if wo:
        r = S.exec("hm-hub", f"curl -s -m 30 -o /dev/null -w '%{{http_code}}' '{wo}/organizations?limit=1'; echo; curl -s -m 30 '{wo}/user_management/users?limit=1' | head -c 300", timeout_ms=60000)
        ok("V9.workos", r["stdout"][:400])
    pc = (find("hm-hub", "pinecone").get("connector") or {}).get("gateway_base_url")
    if pc:
        host = os.environ.get("PINECONE_INDEX_HOST", "").replace("https://", "")
        r = S.exec("hm-hub", f"curl -s -m 30 '{pc}/indexes' -H 'X-Pinecone-Api-Version: 2026-10' | head -c 600; echo; echo ====; curl -s -m 30 -X POST '{pc}/describe_index_stats' -H 'X-Pinecone-Api-Version: 2026-10' -H 'content-type: application/json' -H 'X-Pinecone-Index-Host: {host}' -d '{{}}' | head -c 300", timeout_ms=60000)
        ok("pinecone.list_and_stats", r["stdout"][:1000])
    am = (find("hm-hub", "agentmail").get("connector") or {}).get("gateway_base_url")
    if am:
        r = S.exec("hm-hub", f"curl -s -m 30 '{am}/v0/inboxes' | head -c 500; echo; echo ====; curl -s -m 30 '{am}/v0/inboxes/{os.environ.get('ELVIN_INBOX','')}/messages?limit=2' | head -c 600", timeout_ms=60000)
        ok("agentmail", r["stdout"][:1100])
except Exception as e: fail("hub.connectors", e); traceback.print_exc()

# V10 Box from records, V14 pdf text
try:
    ensure("hm-records", ["hm-records"], os.environ.get("RECORDS_SPEND_LIMIT", "0.50"))
    r = S.exec("hm-records", "which pdftotext || (sudo apt-get install -y -qq poppler-utils >/dev/null 2>&1 && which pdftotext) || echo no-pdftotext", timeout_ms=300000)
    ok("V14.pdftotext", r["stdout"][-200:])
    bx = (find("hm-records", "box").get("connector") or {}).get("gateway_base_url")
    ok("V10.box.gw", bool(bx))
    if bx:
        r = S.exec("hm-records", f"curl -s -m 30 '{bx}/2.0/folders/0/items?fields=id,name,type&limit=50'", timeout_ms=60000)
        ok("V10.box.root", r["stdout"][:1200])
        try:
            items = json.loads(r["stdout"]).get("entries", [])
            folders = {i["name"].lower(): i["id"] for i in items if i["type"] == "folder"}
            ok("V10.box.folder_ids", folders)
            for key, nm in (("DAD", "dad"), ("MUM", "mom"), ("SON", "son")):
                fid = folders.get(nm)
                if fid:
                    r = S.exec("hm-records", f"curl -s -m 30 '{bx}/2.0/folders/{fid}/items?fields=id,name,type,size&limit=20'", timeout_ms=60000)
                    ent = json.loads(r["stdout"]).get("entries", [])
                    ok(f"V10.box.{nm}", [(e["name"], e["type"], e.get("size")) for e in ent][:10])
                    pdfs = [e for e in ent if e["type"] == "file" and e["name"].lower().endswith(".pdf")]
                    if pdfs and nm == "dad":
                        r = S.exec("hm-records", f"curl -s -L -m 60 '{bx}/2.0/files/{pdfs[0]['id']}/content' -o /tmp/doc.pdf -w '%{{http_code}} %{{size_download}}'; pdftotext -l 1 /tmp/doc.pdf - 2>/dev/null | head -c 500", timeout_ms=90000)
                        ok("V14.box_pdf_text", r["stdout"][:700])
        except Exception as e: fail("V10.parse", e)
except Exception as e: fail("V10", e); traceback.print_exc()

json.dump(R, open("check_connectors.json", "w"), indent=1)
print("DONE connectors")
