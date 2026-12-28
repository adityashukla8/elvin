#!/usr/bin/env python3
"""Elf builder. The only Sprite allowed to call the model. It holds no family data.

Internal HTTP service "build" on port 8090, reached by the hub through a service grant.
POST /spec      {request, owner, existing:[...]}         -> app spec JSON
POST /code      {spec, kit_doc, previous_code?, change?} -> {files: {app.py, checks.json, about.json}}
POST /repair    {spec, kit_doc, files, errors}           -> {files}
POST /narrate   {facts}                                  -> {text}
POST /fields    {transcript, fields:[{name,label,type}]} -> {values}
POST /offer     {text}                                   -> {pay, years_paying, get, years_total, promised_rate}
GET  /health
Standard library only. Model calls go to the Claude connector gateway, found with sprite-env.
"""
import json, os, re, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

MODEL = os.environ.get("MODEL_NAME", "claude-sonnet-5-6")


def gateways():
    """Connected model connectors, an API key first and linked billing second. Looked up each time, so a new one works at once."""
    found = []
    for name in ("anthropic", "claude"):
        try:
            d = json.loads(subprocess.run(["sprite-env", "connectors", "find", name], capture_output=True, text=True, timeout=20).stdout)
            c = d.get("connector") or {}
            if d.get("match") == "connected" and c.get("gateway_base_url") and c["gateway_base_url"] not in [u for _, u in found]:
                found.append((c.get("provider"), c["gateway_base_url"]))
        except Exception:
            pass
    return sorted(found, key=lambda x: x[0] != "anthropic")


def ask(system, user, max_tokens=4000, json_only=False):
    body = {"model": MODEL, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]}
    error = "model error: no connector is reachable"
    for provider, gw in gateways():
        req = Request(gw + "/v1/messages", data=json.dumps(body).encode(), method="POST",
                      headers={"content-type": "application/json", "anthropic-version": "2023-06-01"})
        try:
            with urlopen(req, timeout=180) as r:
                d = json.loads(r.read())
        except HTTPError as e:
            error = "model error %s from %s: %s" % (e.code, provider, e.read().decode()[:300])
            if e.code in (401, 402, 403, 503) or "credit balance" in error:
                continue  # this connector cannot pay or is not allowed, so try the next one
            raise RuntimeError(error)
        text = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
        return parse_json(text) if json_only else text
    raise RuntimeError(error)


def parse_json(text):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start = text.find("{")
    if start > 0:
        text = text[start:]
    return json.loads(text)


SPEC_SYSTEM = """You design tiny private web apps for one family member who is not technical. Reply with JSON only.
Schema: {"title": str (3-5 words), "slug": str (lowercase, a-z0-9-, max 24 chars), "description": str (one plain sentence, under 70 characters),
 "icon": "list"|"bill"|"pill"|"shield"|"phone"|"home"|"cart"|"heart"|"calendar"|"book"|"car"|"plant"|"money"|"food"|"people"|"star",
 "look": "pine"|"sky"|"clay"|"gold"|"rose"|"slate" (the colour that suits the subject),
 "main_number": str (the one figure the member opens the app to see),
 "needs_docs": bool (true only if the app must read the member's own documents folder),
 "tables": [{"name": str, "fields": [{"name": str, "type": "text"|"number"|"money"|"date"|"bool"|"choice", "label": str, "choices": [str]?}]}],
 "pages": [{"path": "/", "shows": str}], "summary_fields": [str] (2-4 short labels of totals the app should expose),
 "questions": [str] (0-2 short questions to ask the member only if truly needed; otherwise [])}
Keep it to one or two tables and one page. Prefer sensible defaults over questions."""

CODE_SYSTEM = """You write the file app.py for a tiny private web app, using ONLY the Elf app kit described below and the Python standard library.
Rules: no imports except `from kit import *` and standard library modules (datetime, json, re, math, collections, statistics).
No network calls. No subprocess. No eval. Under 350 lines. No placeholder text like TODO or lorem.
Everything the member sees must be plain language. The kit owns the design: never write CSS, HTML tags or inline styles yourself, compose the page from ctx helpers.
Design for one person on a phone: open with the one figure they came for, then what needs doing next, then history or charts. Money is shown with the currency from ctx.currency.
Reply with JSON only: {"app_py": str, "checks": [ {"method":"GET"|"POST", "path": str, "data": {str:str}?, "expect_text": str} ], "about": {"title": str, "description": str, "summary_fields": [str]}}
checks must include: GET / expecting the title; one POST to /t/<table name>/add (the kit's own address, no other path saves a row) with every field the page needs to show that row, and then a GET / expecting that row's name. Never expect a date or an amount in a check, the kit reformats them. Never put an entry in the app yourself, it must open empty.
"""

NARRATE_SYSTEM = """You put a safety verdict into two short spoken sentences for a family member who is not technical.
Use only the facts given. Do not add facts. Do not soften a danger. Say the single most important reason first. No lists, no headings, no emoji. Plain words."""

FIELDS_SYSTEM = """A family member spoke one sentence to fill in a form. Map the sentence to the fields. Reply with JSON only: {"values": {field_name: value}, "unsure": [field_name]}.
Numbers must appear in the sentence. Dates as YYYY-MM-DD, with 'today' resolved from the given date. Leave out fields the sentence does not cover."""

OFFER_SYSTEM = """Extract the money offer in the text into JSON only: {"pay": number per period, "period": "year"|"month", "years_paying": number, "get": number total promised back, "years_total": number until payout, "promised_rate": number|null, "currency": str}. Null anything not stated."""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/health"):
            return self._send(200, {"ok": True, "model": MODEL, "gateway": bool(gateways())})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, {"error": "bad json"})
        t0 = time.time()
        try:
            if self.path == "/spec":
                existing = "\n".join(f"- {e}" for e in body.get("existing", [])) or "- none"
                out = ask(SPEC_SYSTEM, f"Member: {body.get('owner','family member')}\nRequest: {body['request']}\nApps this family already has:\n{existing}", 1500, json_only=True)
            elif self.path == "/code":
                prompt = f"KIT DOCUMENTATION:\n{body['kit_doc']}\n\nAPP SPEC:\n{json.dumps(body['spec'])}\n"
                if body.get("previous_code"):
                    prompt += f"\nCURRENT app.py (keep its tables and data compatible; only add columns, never drop):\n{body['previous_code']}\n\nREQUESTED CHANGE: {body.get('change')}\n"
                prompt += "\nWrite the app now."
                out = ask(CODE_SYSTEM, prompt, 8000, json_only=True)
            elif self.path == "/repair":
                prompt = f"KIT DOCUMENTATION:\n{body['kit_doc']}\n\nAPP SPEC:\n{json.dumps(body['spec'])}\n\nCURRENT FILES:\n{json.dumps(body['files'])}\n\nTHESE CHECKS FAILED:\n{body['errors']}\n\nFix the app. Return the full corrected JSON."
                out = ask(CODE_SYSTEM, prompt, 8000, json_only=True)
            elif self.path == "/narrate":
                out = {"text": ask(NARRATE_SYSTEM, "FACTS:\n" + json.dumps(body["facts"]), 300).strip()}
            elif self.path == "/fields":
                out = ask(FIELDS_SYSTEM, f"Today: {body.get('today')}\nFields: {json.dumps(body['fields'])}\nSentence: {body['transcript']}", 600, json_only=True)
            elif self.path == "/offer":
                out = ask(OFFER_SYSTEM, body["text"], 400, json_only=True)
            else:
                return self._send(404, {"error": "not found"})
            out["_seconds"] = round(time.time() - t0, 1)
            self._send(200, out)
        except Exception as e:
            self._send(502, {"error": str(e)[:500], "_seconds": round(time.time() - t0, 1)})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8090"))
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
