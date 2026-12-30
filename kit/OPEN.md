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
A complete document. The helper `Elvin` is already there before your scripts run. Every call returns a promise that rejects with an Error whose message can be shown as it is.
- node.append() and replaceChildren() take elements one by one. A list needs ...list, and an empty one needs [] and never null. Otherwise the page prints [object HTMLDivElement] or null, and the test fails.
- Data: Elvin.rows("plants"), Elvin.add("plants", {name}), Elvin.update("plants", id, {watered}), Elvin.remove("plants", id). add and update return the row.
- Small settings and saved state: Elvin.get("best", 0), Elvin.set("best", 12). Any JSON value.
- Server work: Elvin.run("weather", {}).
- Internet, only the sites in the plan: Elvin.web(url) returns JSON or text. For pictures and sound use img.src = Elvin.media(url), also for THREE.TextureLoader, Leaflet tiles and Audio. A site has 40 seconds to answer. Always handle one that does not: keep the app usable and say what is missing.
- Choose requests a site answers in a few seconds: ask for one thing by name, a page of results, a search or a category, and show each part as it comes in. Save good results in a table so the next visit is instant. For pictures by subject, a Commons search (generator=search with gsrnamespace=6, or generator=categorymembers) with prop=imageinfo gives picture, artist, date and licence in one quick request. In SPARQL name exact items with VALUES, filter early, use small LIMITs, and never sort or count over a whole country, profession or type.
- Photos and files: a file input (accept="image/*" capture="environment" opens the camera), then const f = await Elvin.upload(file). Store f.url in a text field and use it as img.src.
- AI, only when the plan says "ai": await Elvin.ask("prompt") returns text. Elvin.ask(prompt, {image: file}) looks at a photo, and works together with {shape} below. It takes 3 to 15 seconds, so show progress. Never call it on page load or on a timer.
- Reminders by email to the member, only when the plan says "remind": Elvin.remind({at: "2027-01-05T08:00", text: "Water the plants", every: "" | "day" | "week" | "month"}), Elvin.reminders() lists them, Elvin.remind({remove: id}).
- The member's own documents, only when the plan says "needs_docs": Elvin.docs() lists [{id, name}], Elvin.docText(id) returns text.

- Voice, only when the plan says "voice": await Elvin.speak(text, {lang: "en"}) reads aloud and resolves when finished. Elvin.hush() stops it. Call it from a press, never on page load. English, Spanish, French, German, Italian, Dutch and Japanese have a natural voice, other languages use the browser's own.
- Spoken entry, also when the plan says "voice": const rec = await Elvin.listen() starts the microphone from a press, and const text = await rec.stop() returns the words. rec.cancel() throws it away. rec.level() is the loudness now, 0 to 1, for a moving sound meter, and is the only way to get it: never call getUserMedia for sound. It stops by itself after a minute, and rec.stop() still returns the words. Show that it is listening, then "Writing it down". To fill several fields, pass the words to Elvin.ask with a shape (the plan then says "ai" too), giving today's date and the allowed choices, show what was understood, and save only when the person confirms. Always keep a typed way beside it. The test has no microphone, so test the typed way.

## The toolkit
Tools, not finished apps. Combine them, bend them, or write your own. The plan names a style for the people the app is for, and every tool follows it: `<html data-style="storybook">`, `atlas` or `studio`, with `data-text="large"` when the plan says so. They are set for you, so write the page for that style. A mood can go on top with data-theme="morning", meadow, dusk, night or candy.
- storybook: ink lines, painted skies, bold flat colour, big round controls.
- atlas: thin rules, small corners, quiet colour, a serif for headings, no clouds or cartoon scenes. Photographs carry it, from Elvin.wiki or the plan's sites. Drawings come out fine lined and muted, so keep them small.
- studio: one sans face, compact, white panels on a cool ground. Good for figures, forms and tools.

Load what you need in the head: lib/elvin.css, lib/illo.js, and one file per part.

lib/elvin.css gives type, colours and controls. Tokens: --ink --soft --paper --ground --line --edge (borders of controls) --lw (line width) --br (button corners) --r --big --mid --body (type sizes) --accent --on-accent --warm --sun --display --text --s (page padding). Set a token to change the look. Classes: btn, btn quiet, btn round, field, askbar (a form with a field and a btn in one bar), picks with pick buttons, sheet (panel from the bottom), note, plate (words over a busy scene), busy (spinner with words), sky (painted gradient), vh (hidden label).

lib/illo.js draws pictures on canvas in the page's style. Use it when you need an illustration, instead of emoji or your own SVG scenes.
- Illo.draw(ctx, name, x, y, size, {color, flip, turn, paths}) with x,y at the feet and size the height. paths: [["M...", "#hex"], ...] in a 100 by 100 box draws something of your own in the same style.
- Illo.sky(ctx, w, h, {sky, ground, horizon, seed, t}) paints a landscape. Illo.element(name, size) returns a small picture for buttons and lists. Illo.backdrop(element, {sky, ground, horizon, items: [{draw, x, y, size}]}) paints a scene behind an element, placed in percent. In storybook an empty first screen should have one. In atlas and studio use a photograph, a strong line of type or the tool itself.
- Names: sun moon star cloud rain lightning tree pine palm flower leaf seedling mountain wave house hut city factory castle temple dome pyramid tent boat ship rocket car train plane balloon bike earth planet drop fire heart brain eye bone cell atom flask gear bulb magnet magnifier telescope computer phone book scroll letter coin crown trophy flag shield sword clock hourglass key lock gift ball drum note apple bread pot cup cat dog bird fish elephant horse butterfly dino person wave_person child king queen scientist elder people.
- Skies: morning noon dusk night paper space. Grounds: hills meadow sea desert city floor none. Colours: Illo.colors.

### Structured answers from AI
Elvin.ask(prompt, {shape}) returns an object in the shape you give, checked before you get it. Write the prompt for this app: what is wanted, how many, which language. The AI is told who the app is for, so name a reader only when it differs. A shape is plain JSON whose leaves are:
- "text", "text: two sentences for a child", "number", "yes/no", "one of: easy | hard", and [leaf or object, "6 to 10"] for a list
- "@drawing", "@sky", "@ground", "@colour": a name Illo knows
- "@model" for a 3D model with parts that speak, "@scenes" for animated narrated scenes, "@play" for a playable piece. Give each straight to its tool below. Their inner format is already known to the AI, so do not describe it.
Example: const d = await Elvin.ask(`A bedtime story about ${name}, 5 scenes, for a four year old`, {shape: {title: "text", film: "@scenes", questions: ["text: something to ask the child after", "3"]}})
It takes 20 to 120 seconds, so show a busy line. Keep the result with JSON.stringify in a note field, and list what was made before. Call Elvin.sound() in the press that starts it, so a voice may play later.
Elvin.wiki(["Taj Mahal", ...], "en") looks up to 60 Wikipedia articles by title and returns {title: {title, text, image} or null}. Needs en.wikipedia.org in the plan's web list. Use it to back up facts from AI: ask for the article title in the shape, drop what comes back null, show image with Elvin.media and name the source.

### 3D
`<script type="module">import { stage, model, globe, hall, THREE } from "./lib/stage3d.js"`
- const s = stage(element, {sky, ground: "meadow"|"floor"|"sea"|"sand"|"snow"|"none", from: [x,y,z]}) gives a lit scene with outlines, turning by drag, and resizing. The element needs a height. s.add({shape, at, size, turn, color}) adds a solid (sphere box cylinder cone capsule torus dome disc heart star leaf blob, tube with points and thick), s.ticks.push((dt, t) => {}) runs each frame, s.fit(object), s.targets = [objects] and s.onTap = hit => {}, s.close().
- model(s, m, {onPart: (part, text) => {}, lang, voice}) shows an "@model", or one you write: {parts: [{id, name, shape, at, size, color, say, more, motion}]}. Any point pressed is named, lit and read aloud. part is null when nothing is pressed. Its markers are buttons with id part-<id>. When m.float is true use ground "none".
- await globe(s, {onPick: ({name, lat, lng}) => {}}) with ground "none": g.show("India") turns to a country, g.names, g.pin(lat, lng, color).
- hall(s, works, {onOpen: (work, i) => {}}) with works [{title, by, text, image}] is a room with pictures to walk through by keys, a thumb stick, or pressing the floor or a picture. For any other walkable place use s.walk({bounds: [x0, z0, x1, z1], at: [x, z]}) with your own solids. Make a new stage for each place, and close the old one.

### Animated scenes
lib/scenes.js: const f = Scenes(element, d, {title, lang}) plays "@scenes", with play, pause, seek(seconds), close. It brings its own controls (ids film-play, film-seek, film-captions, film-save), captions, voice and saving as a video file.

### A land to scroll through
lib/panorama.js: Panorama(element, {sections: [{name, sky, ground}], places: [{section, label, title, text, image, draw, more, source}]}, {label, lang}) for anything in order. section counts from 0. In storybook it is a road through painted country. In atlas and studio it is a thin axis on plain ground with picture cards above and below, so give each place an image. The element needs a height. Places have ids place-1, place-2 and open a sheet with place-listen, place-next, place-close.

### Playable pieces
lib/play.js: const box = Play(element, {...d, title, best}, {onScore: n => {}, onError: message => {}}) runs an "@play", or code you write, in a frame of its own that cannot reach the app. box.close(). On an error, once, ask again with the code and the message in the prompt.

## Other files, by relative path only
- lib/fonts.css has "Fraunces" (display serif) and "Onest" (text), already in elvin.css.
- Plain three.js: `import * as THREE from "three"`, with "three/addons/controls/OrbitControls.js" and PointerLockControls.js.
- lib/d3.min.js (d3, with geo projections), lib/topojson-client.min.js (topojson), lib/countries-110m.json (world countries TopoJSON: fetch("lib/countries-110m.json"), topojson.feature(w, w.objects.countries), names in properties.name).
- lib/leaflet.js and lib/leaflet.css (maps). Tiles: L.tileLayer with a createTile or a getTileUrl that returns Elvin.media("https://tile.openstreetmap.org/z/x/y.png"), attribution "© OpenStreetMap contributors". Use L.circleMarker or L.divIcon, the default marker pictures are not there.
- lib/matter.min.js (Matter, 2D physics).

What the browser blocks: other addresses, localStorage and cookies, opening new windows, leaving the page, forms that submit to an address. Handle submit in script with preventDefault. Views inside the page are switched by script.

## checks.json
A list of steps run in order in one phone-sized browser, on a computer that is thrown away. Four to ten steps that prove the main thing works, including saving something and seeing it after a reload when the app stores anything.
- {"do": "see", "text": "Plants"} waits up to 10 seconds for text that is visible on the page
- {"do": "click", "id": "add"} or {"do": "click", "text": "Add plant"}
- {"do": "fill", "id": "name", "value": "Tulsi"}, {"do": "choose", "id": "room", "value": "Hall"}
- {"do": "key", "key": "ArrowUp", "times": 5}
- {"do": "reload"}, {"do": "wait", "ms": 500}
Give every control you test an id. In the test, Elvin.ask answers "This is a test answer." or {}, with a shape it answers at once with made-up values in that shape ("Sample 1", "Sample 2" for text, six entries in every list, an elephant with parts trunk and ear for "@model"). Elvin.wiki knows every title that starts with Sample, Elvin.speak is silent, and AI text is made up, so never check words that come from the internet or from AI. Live sites are real in the test. When the plan has a "web" list, include the steps a person takes to open that content. Before each step the test waits until everything the page asked for has arrived. It fails the app when a site's last answer was an error, when an answer took over 20 seconds, or when most pictures did not load. So check with a common example and let the page ask properly. Script errors, blocked requests, an empty screen and sideways scrolling on a phone fail the test by themselves.
