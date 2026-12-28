# Open app, for the builder

The app is two files on its own computer. page.html is the whole front end, written by you with no limits on HTML, CSS, SVG, canvas, WebGL, Web Audio or script. app.py declares what the app stores and any work that belongs on the server. checks.json is run in a real browser before the family sees the app.

## app.py
```python
from kit import *
app = App("Plant diary", "When each plant was watered")
plants = app.table("plants", [("name", "text", "Name"), ("room", "choice", "Room", ["Hall", "Balcony"]), ("watered", "date", "Last watered"), ("photo", "text", "Photo")])

@app.action("weather")
def weather(data):
    d = web_json("https://api.open-meteo.com/v1/forecast?latitude=28.6&longitude=77.2&daily=precipitation_sum&forecast_days=3")
    return {"rain": d["daily"]["precipitation_sum"]}

@app.summary
def summary():
    return {"Plants": plants.count()}
```
- Field types: text, note, number, money, date (YYYY-MM-DD), bool, choice. Rows come back as objects with id and created. Money and number are numbers, bool is true or false.
- Table methods: all(order=, desc=, where=, args=), get(id), add(**values), update(id, **values), delete(id), sum(field), count().
- An action takes one dict and returns anything JSON can hold. Raise ValueError("plain sentence") for a problem the member should read.
- web_json(url) and web_text(url) read the sites in the plan's "web" list, nothing else. Parse XML feeds with xml.etree.ElementTree.
- Imports: `from kit import *` plus datetime, json, re, math, random, statistics, collections, itertools, xml.etree.ElementTree. Nothing that reaches files, the shell or the network. Always define app and a summary. If the app stores nothing, app.py is three lines.

## page.html
A complete document. The helper `Elf` is already there before your scripts run. Every call returns a promise that rejects with an Error whose message can be shown as it is.
- Data: Elf.rows("plants"), Elf.add("plants", {name}), Elf.update("plants", id, {watered}), Elf.remove("plants", id). add and update return the row.
- Small settings and saved state: Elf.get("best", 0), Elf.set("best", 12). Any JSON value.
- Server work: Elf.run("weather", {}).
- Internet, only the sites in the plan: Elf.web(url) returns JSON or text. For pictures and sound use img.src = Elf.media(url), also for THREE.TextureLoader, Leaflet tiles and Audio. Always handle a site that does not answer: keep the app usable and say what is missing.
- Photos and files: a file input (accept="image/*" capture="environment" opens the camera), then const f = await Elf.upload(file). Store f.url in a text field and use it as img.src.
- AI, only when the plan says "ai": await Elf.ask("prompt") returns text. Elf.ask(prompt, {json: true}) returns an object, so describe its exact shape in the prompt. Elf.ask(prompt, {image: file}) looks at a photo. It takes 3 to 15 seconds, so show progress. Never call it on page load or on a timer.
- Reminders by email to the member, only when the plan says "remind": Elf.remind({at: "2027-01-05T08:00", text: "Water the plants", every: "" | "day" | "week" | "month"}), Elf.reminders() lists them, Elf.remind({remove: id}).
- The member's own documents, only when the plan says "needs_docs": Elf.docs() lists [{id, name}], Elf.docText(id) returns text.

Files you can load, by relative path only:
- lib/fonts.css has "Brygada 1918" (display serif) and "Onest" (text). System fonts are fine too.
- 3D: `<script type="module">import * as THREE from "three"; import { OrbitControls } from "three/addons/controls/OrbitControls.js";</script>` and PointerLockControls the same way.
- lib/d3.min.js (d3, with geo projections), lib/topojson-client.min.js (topojson), lib/countries-110m.json (world countries TopoJSON: fetch("lib/countries-110m.json"), topojson.feature(w, w.objects.countries), names in properties.name).
- lib/leaflet.js and lib/leaflet.css (maps). Tiles: L.tileLayer with a createTile or a getTileUrl that returns Elf.media("https://tile.openstreetmap.org/z/x/y.png"), attribution "© OpenStreetMap contributors". Use L.circleMarker or L.divIcon, the default marker pictures are not there.
- lib/matter.min.js (Matter, 2D physics).

What the browser blocks: other addresses, localStorage and cookies, opening new windows, leaving the page, forms that submit to an address. Handle submit in script with preventDefault. Views inside the page are switched by script.

## checks.json
A list of steps run in order in one phone-sized browser, on a computer that is thrown away. Four to ten steps that prove the main thing works, including saving something and seeing it after a reload when the app stores anything.
- {"do": "see", "text": "Plants"} waits up to 10 seconds for text that is visible on the page
- {"do": "click", "id": "add"} or {"do": "click", "text": "Add plant"}
- {"do": "fill", "id": "name", "value": "Tulsi"}, {"do": "choose", "id": "room", "value": "Hall"}
- {"do": "key", "key": "ArrowUp", "times": 5}
- {"do": "reload"}, {"do": "wait", "ms": 500}
Give every control you test an id. In the test, Elf.ask answers "This is a test answer." or {}, and sites may be slow, so never check text that comes from the internet or from AI. Script errors, blocked requests, an empty screen and sideways scrolling on a phone fail the test by themselves.
