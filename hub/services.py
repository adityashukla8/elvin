"""Gateways and internal services the hub talks to. Every outside call goes through a Sprites connector."""
import base64, json, os, subprocess, time, urllib.parse, urllib.request, urllib.error

INTERNAL = "http://{service}--{sprite}.sprite.internal"
_GW = {}


def gateway(provider):
    if provider in _GW:
        return _GW[provider]
    try:
        out = subprocess.run(["sprite-env", "connectors", "find", provider], capture_output=True, text=True, timeout=20).stdout
        d = json.loads(out)
        _GW[provider] = d["connector"]["gateway_base_url"] if d.get("match") == "connected" else None
    except Exception:
        _GW[provider] = None
    return _GW[provider]


def http(method, url, data=None, headers=None, timeout=60, raw=False):
    body = data
    h = dict(headers or {})
    if isinstance(data, (dict, list)):
        body = json.dumps(data).encode()
        h.setdefault("content-type", "application/json")
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read()
            return (r.status, b) if raw else (r.status, _j(b))
    except urllib.error.HTTPError as e:
        b = e.read()
        return (e.code, b) if raw else (e.code, _j(b))
    except Exception as e:
        return (0, {"error": str(e)[:200]})


def fetch(method, url, data=None, headers=None, timeout=60):
    """Like http, for answers of any kind. Returns (status, bytes, content type)."""
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), r.headers.get("content-type", "application/octet-stream")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("content-type", "application/json")
    except Exception:
        return 0, b"", ""


def _j(b):
    try:
        return json.loads(b)
    except Exception:
        return {"raw": b[:300].decode("utf-8", "replace")}


# ---- builder and records -------------------------------------------------
def builder(path, body, timeout=240):
    st, d = http("POST", INTERNAL.format(service="build", sprite="hm-builder") + path, body, timeout=timeout)
    return (d.pop("_status", st) if isinstance(d, dict) else st), d  # long jobs answer 200 at once and put the outcome inside


def records(path, folder=None):
    url = INTERNAL.format(service="records", sprite="hm-records") + path
    if folder:
        url += ("&" if "?" in url else "?") + "folder=" + folder
    return http("GET", url, timeout=90)


def records_upload(folder, name, content):
    return http("POST", INTERNAL.format(service="records", sprite="hm-records") + "/upload",
                {"folder": folder, "name": name, "content_b64": base64.b64encode(content).decode()}, timeout=120)


def records_file(folder, file_id):
    return http("GET", INTERNAL.format(service="records", sprite="hm-records") + f"/file/{file_id}?folder={folder}", timeout=90, raw=True)


def app_url(sprite):
    return INTERNAL.format(service="http", sprite=sprite)


# ---- Deepgram -------------------------------------------------------------
def transcribe(audio, mime="audio/webm", language="en"):
    gw = gateway("deepgram")
    if not gw:
        return None, "voice service not connected"
    lang = "multi" if language not in ("en",) else "en"
    st, d = http("POST", f"{gw}/v1/listen?model=nova-3&smart_format=true&language={lang}", audio, {"content-type": mime}, timeout=90)
    if st != 200:
        return None, f"voice service answered {st}"
    try:
        return d["results"]["channels"][0]["alternatives"][0]["transcript"], None
    except Exception:
        return None, "nothing heard"


VOICES = {"en": "aura-2-thalia-en", "es": "aura-2-celeste-es", "fr": "aura-2-agathe-fr", "de": "aura-2-viktoria-de", "it": "aura-2-livia-it", "nl": "aura-2-rhea-nl", "ja": "aura-2-izanami-ja"}


def speak(text, voice="aura-2-thalia-en"):
    gw = gateway("deepgram")
    if not gw:
        return None
    st, b = http("POST", f"{gw}/v1/speak?model={voice}", {"text": text[:1900]}, timeout=90, raw=True)
    return b if st == 200 else None


# ---- Pinecone: family memory of checks and apps ----------------------------
PINECONE_HOST = os.environ.get("PINECONE_INDEX_HOST", "").replace("https://", "").strip("/")
PINECONE_INDEX = os.environ.get("PINECONE_INDEX_NAME", "homemade")


def _pc(path, body=None, method="POST"):
    """The Pinecone connector maps data-plane calls under /indexes/{index}/..."""
    gw = gateway("pinecone")
    if not gw:
        return 0, {"error": "memory not connected"}
    headers = {"x-pinecone-api-version": "2026-10", "content-type": "application/json"}
    return http(method, f"{gw}/indexes/{PINECONE_INDEX}{path}", body, headers, timeout=40)


def remember(namespace, doc_id, text, meta=None):
    doc = {"_id": doc_id, "text": text[:2000]}
    doc.update(meta or {})
    return _pc(f"/namespaces/{namespace}/documents/upsert", {"documents": [doc]})


def forget(namespace, ids):
    return _pc(f"/namespaces/{namespace}/documents/delete", {"ids": list(ids)})


def recall(namespaces, query, top_k=3):
    out = []
    for ns in namespaces:
        st, d = _pc(f"/namespaces/{ns}/documents/search", {"top_k": top_k, "score_by": [{"type": "embed", "fields": ["text"], "query": query[:1000]}], "include_fields": ["text", "kind", "owner", "level", "when"]})
        if st == 200:
            for hit in d.get("matches") or (d.get("result") or {}).get("hits") or []:
                fields = hit.get("fields") or hit
                out.append({"ns": ns, "score": hit.get("_score") or hit.get("score"), "id": hit.get("_id") or hit.get("id"), **{k: fields.get(k) for k in ("text", "kind", "owner", "level", "when")}})
    out.sort(key=lambda h: -(h.get("score") or 0))
    return out[:top_k]


def index_paper(owner, paper, passages):
    """Each passage of a saved paper, so a question finds the right page. Papers have namespaces of their own, apart from the memory of checks."""
    for i in range(0, len(passages), 40):
        docs = [{"_id": f"{paper}-{i + n}", "text": p["text"][:2000], "paper": paper, "page": p["page"]} for n, p in enumerate(passages[i:i + 40])]
        for wait in (1, 3, 6, 0):  # the same ids are written again, so trying twice is safe
            st, d = _pc(f"/namespaces/papers-{owner}/documents/upsert", {"documents": docs})
            if st in (200, 201, 202) or not wait or 400 <= st < 429:
                break
            time.sleep(wait)
        if st not in (200, 201, 202):
            raise RuntimeError(f"the index answered {st}: {str(d)[:160]}")


def find_passages(owners, query, top_k=12):
    out = []
    for o in owners:
        st, d = _pc(f"/namespaces/papers-{o}/documents/search", {"top_k": top_k, "score_by": [{"type": "embed", "fields": ["text"], "query": query[:1000]}], "include_fields": ["text", "paper", "page"]})
        if st == 200:
            for hit in d.get("matches") or (d.get("result") or {}).get("hits") or []:
                f = hit.get("fields") or hit
                out.append({"score": hit.get("_score") or hit.get("score") or 0, "text": f.get("text") or "", "paper": f.get("paper"), "page": int(f.get("page") or 1)})
    return sorted(out, key=lambda h: -h["score"])


# ---- AgentMail --------------------------------------------------------------
INBOX = os.environ.get("ELVIN_INBOX", "")


def mail_list(limit=20):
    gw = gateway("agentmail")
    if not gw or not INBOX:
        return []
    st, d = http("GET", f"{gw}/v0/inboxes/{urllib.parse.quote(INBOX)}/messages?limit={limit}", timeout=40)
    return d.get("messages", []) if st == 200 else []


def mail_get(message_id):
    gw = gateway("agentmail")
    st, d = http("GET", f"{gw}/v0/inboxes/{urllib.parse.quote(INBOX)}/messages/{urllib.parse.quote(message_id)}", timeout=40)
    return d if st == 200 else None


def mail_attachment(message_id, attachment_id):
    gw = gateway("agentmail")
    st, b = http("GET", f"{gw}/v0/inboxes/{urllib.parse.quote(INBOX)}/messages/{urllib.parse.quote(message_id)}/attachments/{urllib.parse.quote(attachment_id)}", timeout=60, raw=True)
    return b if st == 200 else None


def mail_send(to, subject, text, reply_to_id=None):
    gw = gateway("agentmail")
    if not gw or not INBOX:
        return 0, {"error": "mail not connected"}
    if reply_to_id:
        return http("POST", f"{gw}/v0/inboxes/{urllib.parse.quote(INBOX)}/messages/{urllib.parse.quote(reply_to_id)}/reply", {"text": text}, timeout=40)
    return http("POST", f"{gw}/v0/inboxes/{urllib.parse.quote(INBOX)}/messages/send", {"to": [to], "subject": subject, "text": text}, timeout=40)


# ---- WorkOS AuthKit (PKCE, no secret anywhere on this computer) --------------
WORKOS_CLIENT_ID = os.environ.get("WORKOS_CLIENT_ID", "")


def workos_authorize_url(redirect_uri, challenge, state):
    # WorkOS remembers the last person on this browser. prompt=login asks for the email every time, so a shared computer
    # can change accounts. max_age=0 does not do that: it asks the same person for a new code.
    q = urllib.parse.urlencode({"client_id": WORKOS_CLIENT_ID, "redirect_uri": redirect_uri, "response_type": "code", "provider": "authkit",
                                "code_challenge": challenge, "code_challenge_method": "S256", "state": state, "prompt": "login"})
    return "https://api.workos.com/user_management/authorize?" + q


def workos_exchange(code, verifier):
    gw = gateway("custom_api") or "https://api.workos.com"
    return http("POST", f"{gw}/user_management/authenticate", {"client_id": WORKOS_CLIENT_ID, "grant_type": "authorization_code", "code": code, "code_verifier": verifier}, timeout=40)
