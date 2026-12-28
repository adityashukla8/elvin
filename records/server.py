#!/usr/bin/env python3
"""Elvin records. The only Sprite allowed to reach Box.

One process per service. Each member service serves exactly one Box folder:
  python3 server.py docs-dad 8101 <folder_id>
The hub service serves every folder and can file reports:
  python3 server.py records 8100 dad=<id>,mum=<id>,son=<id>

GET  /list                      files in the folder (member) or ?folder=dad (hub)
GET  /text/<file_id>            extracted text, cached, PDFs through pdftotext
GET  /file/<file_id>            raw bytes
POST /upload  {folder, name, content_b64}   hub only, files a paper or report into a member's folder
GET  /health
"""
import base64, json, os, subprocess, sys, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAME, PORT, ARG = sys.argv[1], int(sys.argv[2]), sys.argv[3]
if "=" in ARG:
    FOLDERS = dict(p.split("=") for p in ARG.split(","))
    HUB = True
else:
    FOLDERS = {NAME: ARG}
    HUB = False
CACHE = "/home/sprite/cache"
os.makedirs(CACHE, exist_ok=True)
GW = None


def gateway():
    global GW
    if GW:
        return GW
    out = subprocess.run(["sprite-env", "connectors", "find", "box"], capture_output=True, text=True, timeout=20).stdout
    GW = json.loads(out)["connector"]["gateway_base_url"]
    return GW


def box(path, data=None, headers=None, raw=False):
    req = urllib.request.Request(gateway() + path, data=data, headers=headers or {}, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        b = r.read()
    return b if raw else json.loads(b)


def folder_for(query):
    if HUB:
        key = query.get("folder", [""])[0]
        return FOLDERS.get(key)
    return FOLDERS[NAME]


def allowed_file(file_id, folder_id):
    """A file may be served only if it sits in the service's folder."""
    info = box(f"/2.0/files/{file_id}?fields=id,name,parent,size")
    return info if (info.get("parent") or {}).get("id") == folder_id else None


def text_of(file_id, name):
    p = os.path.join(CACHE, f"{file_id}.txt")
    if os.path.exists(p):
        return open(p).read()
    raw = box(f"/2.0/files/{file_id}/content", raw=True)
    low = name.lower()
    if low.endswith(".pdf"):
        fp = os.path.join(CACHE, f"{file_id}.pdf")
        open(fp, "wb").write(raw)
        text = subprocess.run(["pdftotext", "-layout", fp, "-"], capture_output=True, text=True, timeout=120).stdout
        os.remove(fp)
    elif low.endswith((".txt", ".csv", ".md", ".json")):
        text = raw.decode("utf-8", "replace")
    else:
        text = ""
    open(p, "w").write(text)
    return text


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/health":
                return self._send(200, {"ok": True, "service": NAME, "folders": list(FOLDERS)})
            folder = folder_for(q)
            if not folder:
                return self._send(404, {"error": "no such folder"})
            if u.path == "/list":
                d = box(f"/2.0/folders/{folder}/items?fields=id,name,type,size,modified_at&limit=100")
                files = [{"id": e["id"], "name": e["name"], "size": e.get("size"), "modified": e.get("modified_at")} for e in d.get("entries", []) if e["type"] == "file"]
                return self._send(200, {"folder": folder, "files": files})
            if u.path.startswith("/text/"):
                fid = u.path.split("/")[2]
                info = allowed_file(fid, folder)
                if not info:
                    return self._send(403, {"error": "that file is not in this folder"})
                return self._send(200, {"id": fid, "name": info["name"], "text": text_of(fid, info["name"])[:60000]})
            if u.path.startswith("/file/"):
                fid = u.path.split("/")[2]
                info = allowed_file(fid, folder)
                if not info:
                    return self._send(403, {"error": "that file is not in this folder"})
                return self._send(200, raw=box(f"/2.0/files/{fid}/content", raw=True), ctype="application/octet-stream")
            self._send(404, {"error": "not found"})
        except urllib.error.HTTPError as e:
            self._send(502, {"error": f"box {e.code}", "detail": e.read().decode()[:200]})
        except Exception as e:
            self._send(500, {"error": str(e)[:300]})

    def do_POST(self):
        if not HUB or self.path != "/upload":
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("content-length") or 0)
            b = json.loads(self.rfile.read(n))
            folder = FOLDERS.get(b.get("folder"))
            if not folder:
                return self._send(404, {"error": "no such folder"})
            content = base64.b64decode(b["content_b64"])
            boundary = "----elvin" + os.urandom(8).hex()
            body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"attributes\"\r\n\r\n"
                    + json.dumps({"name": b["name"], "parent": {"id": folder}}) + f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{b['name']}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
            d = box("/upload/files/content", data=body, headers={"content-type": f"multipart/form-data; boundary={boundary}"})
            self._send(200, {"ok": True, "id": d.get("entries", [{}])[0].get("id")})
        except urllib.error.HTTPError as e:
            self._send(502, {"error": f"box {e.code}", "detail": e.read().decode()[:300]})
        except Exception as e:
            self._send(500, {"error": str(e)[:300]})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
