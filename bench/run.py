#!/usr/bin/env python3
"""Build every request in requests.json once through the live hub, as a guest, and report first-try and after-repair success.
Usage: python3 bench/run.py https://<hub-url>   (guest cap applies: set GUEST_BUILDS_PER_DAY high while benchmarking)"""
import json, os, sys, time, urllib.request, urllib.parse
URL = sys.argv[1].rstrip("/")
reqs = json.load(open(os.path.join(os.path.dirname(__file__), "requests.json")))
rows = []
for text in reqs:
    t0 = time.time()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())  # a build can only be watched by the browser that asked
    d = json.loads(opener.open(URL + "/ask", data=urllib.parse.urlencode({"text": text}).encode(), timeout=60).read())
    jid = d.get("job", "none") if d.get("kind") == "make" else "none"
    status, result = "missing", {}
    for _ in range(90):
        time.sleep(4)
        d = json.loads(opener.open(URL + f"/jobs/{jid}.json", timeout=30).read())
        status, result = d.get("status"), d.get("result") or {}
        if status in ("done", "failed"):
            break
    rows.append({"request": text, "status": status, "attempts": result.get("attempts"), "seconds": result.get("seconds"), "error": (result.get("error") or "")[:160]})
    print(json.dumps(rows[-1]))
first = sum(1 for r in rows if r["status"] == "done" and r["attempts"] == 1)
done = sum(1 for r in rows if r["status"] == "done")
print(f"\nfirst try: {first}/{len(rows)}   after repairs: {done}/{len(rows)}")
json.dump(rows, open(os.path.join(os.path.dirname(__file__), "results.json"), "w"), indent=1)
