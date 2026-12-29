#!/usr/bin/env python3
"""Opens a freshly built app in a real browser on a throwaway computer and tries it.

apptest.py <app dir> <kit dir>   The app dir has versions/<v>/{app.py,page.html,checks.json} and a file "current".
Prints one JSON line: {"errors": [...], "seconds": n}. Leaves shot.jpg (phone) and wide.jpg next to the app.
"""
import json, os, re, subprocess, sys, time, urllib.parse, urllib.request

APP, KIT = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
PORT = int(os.environ.get("TEST_PORT", "8099"))
URL = f"http://127.0.0.1:{PORT}/"
GL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]


def flat(path):
    """True when a picture is all one colour, or nearly."""
    from PIL import Image
    im = Image.open(path).convert("RGB").resize((120, 200))
    n = sorted((c for c, _ in im.getcolors(24000)), reverse=True)
    return n[0] > 0.995 * 24000


LIVE = re.compile(r"^/api/(web|wiki|media|x/[^?]+)")
SITE_FAULT = re.compile(r"answered \d{3}|could not be reached|did not answer within")
SLOW = 20


class Live:
    """What the page asked of the internet, so an app whose live content never arrives does not pass."""
    def __init__(self):
        self.open, self.seen, self.left, self.status = {}, [], 150.0, {}

    def watch(self, page):
        page.on("request", lambda r: self.open.__setitem__(r, time.time()) if LIVE.match(r.url[len(URL) - 1:]) else None)
        page.on("requestfailed", lambda r: self.open.pop(r, None))  # the page gave up or moved on
        page.on("response", lambda a: self.status.__setitem__(a.request, a) if a.request in self.open else None)
        page.on("requestfinished", self.done)

    def done(self, r):
        t = self.open.pop(r, None)
        if t is None:
            return
        path, a = r.url[len(URL) - 1:], self.status.pop(r, None)  # asking the browser anything in here would stall it
        kind = LIVE.match(path).group(1)
        try:
            url = (json.loads(r.post_data or "{}").get("url") if kind == "web" else urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("url", [""])[0] if kind == "media" else "") or path
        except ValueError:
            url = path
        self.seen.append({"kind": kind, "url": urllib.parse.unquote(url), "host": urllib.parse.urlparse(url).hostname or kind, "bad": not a or a.status >= 400, "answer": a, "text": "", "took": time.time() - t})

    def settle(self, page):
        """Waits until the page has what it asked for, as a person would."""
        quiet = 0
        while quiet < 3 and self.left > 0:
            quiet = 0 if self.open else quiet + 1
            page.wait_for_timeout(200)
            self.left -= 0.2
        for s in self.seen:
            a = s.pop("answer", None)
            if s["bad"] and a:
                try:
                    s["text"] = a.text()[:500]
                except Exception:  # the page has moved on and the browser let go of it
                    s["text"] = f"It answered {a.status}."

    def problems(self, hosts):
        out, data = [], [s for s in self.seen if s["kind"] != "media" and not (s["kind"].startswith("x/") and s["bad"] and not SITE_FAULT.search(s["text"]))]
        for h in dict.fromkeys(s["host"] for s in data):
            last = [s for s in data if s["host"] == h][-1]
            if last["bad"]:
                out.append(f"live data did not arrive, so a person would see an error. After {last['took']:.0f} seconds {last['text'][:330]} The request was: {last['url'][:1500]}")
            slow = max((s for s in data if s["host"] == h), key=lambda s: s["took"])
            if slow["took"] > SLOW and not (slow is last and last["bad"]):
                out.append(f"live data took {slow['took']:.0f} seconds, which is too long to wait. Ask for less, in smaller steps, or use a quicker source. The request was: {slow['url'][:1500]}")
        if self.open:
            out.append("live data was still loading when the test ended: " + "; ".join(r.url[len(URL) - 1:][:200] for r in list(self.open)[:3]))
        pics = [s for s in self.seen if s["kind"] == "media"]
        lost = [s for s in pics if s["bad"]]
        if len(lost) > max(1, len(pics) * 0.3):
            out.append(f"{len(lost)} of {len(pics)} pictures or sounds did not load, for example {lost[0]['url'][:300]}: {lost[0]['text'][:200]}")
        if hosts and not self.seen:
            out.append("the plan uses live data from " + ", ".join(hosts[:4]) + ", but the checks never made the page ask for any. Add steps that open it, as a person would.")
        return out


def step(page, s, i):
    do, what = s.get("do"), s.get("text") or s.get("id") or s.get("key") or ""
    name = f"check {i + 1} ({do} {what!r})"
    try:
        if do == "see":
            # any visible element will do, the first match may be a hidden one
            page.wait_for_function("t=>(document.body.innerText||'').toLowerCase().includes(t.toLowerCase())||[...document.querySelectorAll('input,textarea')].some(e=>e.value.toLowerCase().includes(t.toLowerCase())&&e.offsetParent)", arg=str(what), timeout=10000)
        elif do in ("click", "fill", "choose"):
            loc = page.locator(f"[id={json.dumps(str(s['id']).lstrip('#'))}]") if s.get("id") else page.get_by_role("button", name=str(what)).or_(page.get_by_text(str(what))).first
            if do == "click":
                loc.click(timeout=6000)
            elif do == "fill":
                loc.fill(str(s.get("value", "")), timeout=6000)
            else:
                loc.select_option(str(s.get("value", "")), timeout=6000)
        elif do == "key":
            for _ in range(min(int(s.get("times") or 1), 60)):
                page.keyboard.press(str(s["key"]))
        elif do == "wait":
            page.wait_for_timeout(min(int(s.get("ms") or 500), 5000))
        elif do == "reload":
            page.reload(wait_until="load", timeout=30000)
            page.wait_for_timeout(600)
        else:
            return f"{name}: there is no such step"
    except Exception as e:
        seen = ""
        try:
            seen = " ".join(page.evaluate("document.body.innerText").split())[:300]
        except Exception:
            pass
        return f"{name} failed: {str(e).splitlines()[0][:160]}. The page showed: {seen!r}"
    return None


LEAK = """()=>{ const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT), out=[]; let n;
  while(out.length<3&&(n=w.nextNode())){ const t=n.data.trim(), p=n.parentElement; if(!/\\[object [A-Z]\\w+\\]|^(null|undefined|NaN)$/.test(t)||!p||p.closest('script,style,textarea,pre,code')||!p.getClientRects().length) continue; out.push(t.slice(0,60)+' in "'+(p.closest('section,article,li,main')||p).innerText.trim().replace(/\\s+/g,' ').slice(0,80)+'"'); } return out; }"""


def leaks(page):
    """Code showing where words should be, such as a list handed to append() whole, which prints [object HTMLDivElement]."""
    try:
        return [f"the page shows code instead of words: {t}. Pass elements to append() one by one, and leave out what is empty" for t in page.evaluate(LEAK)]
    except Exception:  # the page was moving on
        return []


def side_by_side():
    """The first screen, the screen after the checks and the wide one in one picture, for a look by the builder."""
    from PIL import Image
    ims = [Image.open(os.path.join(APP, n)).convert("RGB") for n in ("shot.jpg", "after.jpg", "wide.jpg") if os.path.exists(os.path.join(APP, n))]
    ims = [im.resize((round(im.width * 800 / im.height), 800)) for im in ims]
    out, x = Image.new("RGB", (sum(im.width + 16 for im in ims), 800), "#888"), 0
    for im in ims:
        out.paste(im, (x, 0))
        x += im.width + 16
    out.save(os.path.join(APP, "look.jpg"), quality=74)


def main():
    from playwright.sync_api import sync_playwright
    t0, errs, noise, live, late = time.time(), [], [], Live(), []
    log = open(os.path.join(APP, "serve.log"), "w")
    srv = subprocess.Popen([sys.executable, os.path.join(KIT, "serve.py")], env={**os.environ, "APP_DIR": APP, "PORT": str(PORT), "ELVIN_TEST": "1"}, stdout=log, stderr=log)
    try:
        for _ in range(40):
            try:
                urllib.request.urlopen(URL + "elvin/about", timeout=3).read()
                break
            except Exception:
                if srv.poll() is not None:
                    break
                time.sleep(0.25)
        else:
            srv.kill()
        if srv.poll() is not None:
            tail = open(os.path.join(APP, "serve.log")).read().strip().splitlines()[-6:]
            return {"errors": ["app.py did not start: " + " | ".join(tail)[-600:]], "seconds": round(time.time() - t0, 1)}
        cur = open(os.path.join(APP, "current")).read().strip()
        checks = json.load(open(os.path.join(APP, "versions", cur, "checks.json"))) or []
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, executable_path=os.environ.get("CHROME") or None, args=["--no-sandbox", "--disable-dev-shm-usage", *GL])

            def refused():
                for r in late:
                    path = r.url[len(URL) - 1:]
                    try:
                        text = ": " + r.text()[:200] if path.startswith("/api") else ""
                    except Exception:
                        text = ""
                    (noise if path.startswith(("/api/web", "/api/media", "/api/x/")) else errs).append(f"{path[:120]} answered {r.status}" + text)
                late.clear()

            def watch(page, where):
                page.on("pageerror", lambda e: errs.append(f"script error on {where}: {str(e)[:300]}"))
                page.on("dialog", lambda d: d.accept())

                def said(m):
                    if m.type == "error" and "ERR_INTERNET" not in m.text and "Failed to load resource" not in m.text and "AudioContext encountered an error" not in m.text:  # this computer has no speakers
                        errs.append(f"browser error on {where}: {m.text[:300]}")
                page.on("console", said)

                def answered(r):  # only noted here. Asking the browser for the text from inside its own event would stall it
                    if r.url.startswith(URL) and r.status >= 400:
                        late.append(r)
                page.on("response", answered)

            page = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True).new_page()
            watch(page, "a phone")
            live.watch(page)
            page.goto(URL, wait_until="load", timeout=45000)
            page.wait_for_timeout(2500)
            shot = os.path.join(APP, "shot.jpg")
            page.screenshot(path=shot, type="jpeg", quality=72)
            if flat(shot):
                errs.append("the first screen on a phone is empty")
            over = page.evaluate("document.documentElement.scrollWidth-innerWidth")
            if over > 2:
                errs.append(f"the page is {over}px wider than a phone screen, so it scrolls sideways")
            for i, s in enumerate(checks[:20]):
                live.settle(page)
                refused()
                errs += leaks(page)
                bad = step(page, s, i)
                if bad:
                    errs.append(bad)
                    break
            live.settle(page)
            refused()
            errs += live.problems([h for h in os.environ.get("WEB_HOSTS", "").split(",") if h])
            if checks:
                page.wait_for_timeout(1200)
                errs += leaks(page)
                page.screenshot(path=os.path.join(APP, "after.jpg"), type="jpeg", quality=60)
            wide = b.new_page(viewport={"width": 1280, "height": 800})
            watch(wide, "a computer")
            wide.goto(URL, wait_until="load", timeout=45000)
            wide.wait_for_timeout(2000)
            wide.screenshot(path=os.path.join(APP, "wide.jpg"), type="jpeg", quality=70)
            if flat(os.path.join(APP, "wide.jpg")):
                errs.append("the first screen on a computer is empty")
            errs += leaks(wide)
            refused()
            b.close()
            side_by_side()
    except Exception as e:
        errs.append("the browser test could not finish: " + str(e)[:300])
    finally:
        srv.terminate()
    if errs and noise:
        errs += ["also seen: " + n for n in dict.fromkeys(noise)]
    return {"errors": list(dict.fromkeys(errs))[:12], "seconds": round(time.time() - t0, 1)}


print(json.dumps(main()))
