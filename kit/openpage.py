"""Rules shared by the hub, the app's own server and the browser test, for apps that bring their own page.

The page may contain any HTML, CSS and script, so the browser is told to treat it as a stranger:
it gets no cookies, cannot read the hub, and can only talk to its own app. Standard library only.
"""
import re

SANDBOX = "allow-scripts allow-forms allow-modals allow-pointer-lock allow-downloads"
ALLOW = "camera; microphone; geolocation; fullscreen; accelerometer; gyroscope; autoplay"
MARK = b"<!--elvin-open-page-->"

# Public sources that need no account or key. An app may reach only the ones its plan names, and the host enforces that.
# A name stands for itself and its subdomains. The second value is the hosts its pictures and sounds come from.
SOURCES = {
    "api.open-meteo.com": (), "geocoding-api.open-meteo.com": (), "air-quality-api.open-meteo.com": (),
    "wikipedia.org": ("upload.wikimedia.org", "thumb.wikimedia.org"), "commons.wikimedia.org": ("upload.wikimedia.org", "thumb.wikimedia.org"),
    "query.wikidata.org": ("commons.wikimedia.org", "upload.wikimedia.org", "thumb.wikimedia.org"), "www.wikidata.org": (),
    "restcountries.com": ("flagcdn.com",), "api.frankfurter.dev": (), "date.nager.at": (),
    "openlibrary.org": ("covers.openlibrary.org",), "www.themealdb.com": (), "world.openfoodfacts.org": ("images.openfoodfacts.org",),
    "nominatim.openstreetmap.org": (), "tile.openstreetmap.org": (), "router.project-osrm.org": (),
    "musicbrainz.org": (), "itunes.apple.com": ("audio-ssl.itunes.apple.com",) + tuple(f"is{i}-ssl.mzstatic.com" for i in range(1, 6)),
    "openaccess-api.clevelandart.org": ("openaccess-cdn.clevelandart.org",), "images-api.nasa.gov": ("images-assets.nasa.gov",),
    "api.dictionaryapi.dev": (), "earthquake.usgs.gov": (), "opentdb.com": (), "api.tvmaze.com": ("static.tvmaze.com",),
    "api.mfapi.in": (), "feeds.bbci.co.uk": ("ichef.bbci.co.uk",), "api.coingecko.com": (),
}
HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")


def csp(prefix, sandbox=True):
    """prefix is the full address of this one app, ending in a slash."""
    p = prefix
    return (f"sandbox {SANDBOX}; " if sandbox else "") + (
        f"default-src 'none'; script-src 'unsafe-inline' {p} blob:; style-src 'unsafe-inline' {p}; font-src {p} data:; "
        f"img-src {p} data: blob:; media-src {p} data: blob:; connect-src {p} data: blob:; worker-src blob:; "
        "form-action 'none'; base-uri 'none'; frame-ancestors 'self'")


def allowed_hosts(wanted, named_by_member=""):
    """The hosts an app may reach: known public sources, plus any site the member wrote in the request."""
    out = []
    for h in wanted or []:
        h = re.sub(r"^https?://", "", str(h).strip().lower()).split("/")[0]
        if not HOST.match(h) or h.endswith((".internal", ".local", ".sprites.app", "sprites.dev", "fly.io", "fly.dev")):
            continue
        src = next((s for s in SOURCES if h == s or h.endswith("." + s)), None)
        if src:
            out += [h if h != "wikipedia.org" else "en.wikipedia.org", *SOURCES[src]]
        elif any(h in extra for extra in SOURCES.values()):
            out.append(h)
        elif re.search(r"(?<![\w.-])(www\.)?" + re.escape(re.sub(r"^www\.", "", h)) + r"(?![\w-])", named_by_member.lower()):
            out.append(h)
    return list(dict.fromkeys(out))[:16]


def data_hosts(hosts):
    """The sites an app asks for facts, without the ones that only hold their pictures."""
    media = {m for extra in SOURCES.values() for m in extra} - set(SOURCES)
    return [h for h in hosts or [] if h not in media]


HEAD = ('<script type="importmap">{"imports":{"three":"./lib/three.min.js","three/addons/controls/OrbitControls.js":"./lib/three.min.js",'
        '"three/addons/controls/PointerLockControls.js":"./lib/three.min.js"}}</script><script src="elvin.js"></script>')


def assemble(html):
    """Adds the helper to the page the builder wrote, before any of the page's own scripts."""
    m = re.search(r"<head[^>]*>", html, re.I)
    html = html[:m.end()] + HEAD + html[m.end():] if m else HEAD + html
    m = re.match(r"\s*<!doctype[^>]*>", html, re.I)
    return (html[:m.end()] + MARK.decode() + html[m.end():]) if m else "<!doctype html>" + MARK.decode() + html


def scan(html):
    """Things that cannot work in a sandboxed page. Returned to the builder as a check failure."""
    if len(html) > 400_000:
        return "page.html is over 400 KB"
    if not re.search(r"<body|<main|<canvas|<div", html, re.I):
        return "page.html has no content"
    m = re.search(r"\b(localStorage|sessionStorage|indexedDB|document\.cookie)\b", html)
    if m:
        return f"{m.group(1)} is blocked in this page. Use Elvin.get and Elvin.set, or a table."
    if re.search(r"""<(script|link|img|audio|video|source|iframe)\b[^>]*\b(src|href)\s*=\s*["'](https?:)?//|\bfrom\s*["']https?:|\bfetch\(\s*["'`]https?:|url\(\s*["']?https?:""", html, re.I):
        return "the page loads something straight from the internet, which the browser blocks. Use the files in lib/, Elvin.web(url) for data and Elvin.media(url) for pictures and sound."
    if re.search(r"\bTODO\b|lorem ipsum", html):
        return "placeholder text found"
    return None


STYLES, AGES = ("storybook", "atlas", "studio"), ("little", "child", "teen", "adult", "older", "mixed")


def settle_look(spec):
    """Who the app is for and how it looks, as values the kit knows. An unclear plan gets the adult look."""
    a = spec.get("audience") if isinstance(spec.get("audience"), dict) else {}
    age = a.get("age") if a.get("age") in AGES else "adult"
    spec["audience"] = {"who": str(a.get("who") or "")[:240], "age": age, "tone": str(a.get("tone") or "")[:80]}
    spec["style"] = spec.get("style") if spec.get("style") in STYLES else ("storybook" if age in ("little", "child") else "atlas")
    spec["text"] = "large" if spec.get("text") == "large" else "normal"
    spec["design"] = str(spec.get("design") or "")[:900]
    return spec


def reader(spec):
    """One line that tells the AI inside an app who it is writing for."""
    a = spec.get("audience") or {}
    return ". ".join(x for x in (a.get("who"), {"little": "Under 6 years old", "child": "6 to 12 years old", "teen": "A teenager", "adult": "Adult", "older": "An older adult", "mixed": "Adults and children together"}.get(a.get("age")), a.get("tone") and "Tone: " + a["tone"]) if x)


def dress(html, spec):
    """The plan's style and text size on the page's html element, whatever the page says."""
    want = {"data-style": spec.get("style") or "storybook", "data-text": spec.get("text") or "normal"}

    def put(m):
        rest = re.sub(r"""\s+data-(?:style|text)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?""", "", m.group(1))
        return "<html" + rest + "".join(f' {k}="{v}"' for k, v in want.items()) + ">"
    return re.sub(r"<html\b([^>]*)>", put, html, count=1, flags=re.I)
