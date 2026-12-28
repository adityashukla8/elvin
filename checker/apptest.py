#!/usr/bin/env python3
"""Opens a freshly built app in a real browser on a throwaway computer and tries it.

apptest.py <app dir> <kit dir>   The app dir has versions/<v>/{app.py,page.html,checks.json} and a file "current".
Prints one JSON line: {"errors": [...], "seconds": n}. Leaves shot.jpg (phone) and wide.jpg next to the app.
"""
import json, os, subprocess, sys, time, urllib.request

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


def main():
    from playwright.sync_api import sync_playwright
    t0, errs, noise = time.time(), [], []
    log = open(os.path.join(APP, "serve.log"), "w")
    srv = subprocess.Popen([sys.executable, os.path.join(KIT, "serve.py")], env={**os.environ, "APP_DIR": APP, "PORT": str(PORT), "PIXIE_TEST": "1"}, stdout=log, stderr=log)
    try:
        for _ in range(40):
            try:
                urllib.request.urlopen(URL + "pixie/about", timeout=3).read()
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

            def watch(page, where):
                page.on("pageerror", lambda e: errs.append(f"script error on {where}: {str(e)[:300]}"))
                page.on("dialog", lambda d: d.accept())

                def said(m):
                    if m.type == "error" and "ERR_INTERNET" not in m.text and "Failed to load resource" not in m.text and "AudioContext encountered an error" not in m.text:  # this computer has no speakers
                        errs.append(f"browser error on {where}: {m.text[:300]}")
                page.on("console", said)

                def answered(r):
                    path = r.url[len(URL) - 1:]
                    if r.url.startswith(URL) and r.status >= 400:
                        (noise if path.startswith(("/api/web", "/api/media", "/api/x/")) else errs).append(f"{path[:120]} answered {r.status}" + (": " + r.text()[:160] if path.startswith("/api") else ""))
                page.on("response", answered)

            page = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True).new_page()
            watch(page, "a phone")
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
                bad = step(page, s, i)
                if bad:
                    errs.append(bad)
                    break
            if checks:
                page.wait_for_timeout(500)
                page.screenshot(path=os.path.join(APP, "after.jpg"), type="jpeg", quality=60)
            wide = b.new_page(viewport={"width": 1280, "height": 800})
            watch(wide, "a computer")
            wide.goto(URL, wait_until="load", timeout=45000)
            wide.wait_for_timeout(2000)
            wide.screenshot(path=os.path.join(APP, "wide.jpg"), type="jpeg", quality=70)
            if flat(os.path.join(APP, "wide.jpg")):
                errs.append("the first screen on a computer is empty")
            b.close()
    except Exception as e:
        errs.append("the browser test could not finish: " + str(e)[:300])
    finally:
        srv.terminate()
    if errs and noise:
        errs += ["also seen: " + n for n in dict.fromkeys(noise)]
    return {"errors": list(dict.fromkeys(errs))[:12], "seconds": round(time.time() - t0, 1)}


print(json.dumps(main()))
