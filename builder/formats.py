"""The answers an app may ask the AI for. Standard library only.

An app writes its own question and its own answer shape, so nothing here knows what any app is about.
A shape is plain JSON whose leaves say what goes there:
  "text", "text: two sentences for a child", "number", "yes/no", "one of: red | green"
  [shape] or [shape, "10 to 20"] for a list
  "@drawing" "@sky" "@ground" "@colour" for a name the drawing library knows
  "@model" "@scenes" "@play" for something the matching tool in the kit can show
The answer is checked against the shape before the app sees it.
"""
import json, re

DRAWINGS = ("sun moon star cloud rain lightning tree pine palm flower leaf seedling mountain wave house hut city factory castle temple dome pyramid tent boat ship rocket car train plane balloon bike "
            "earth planet drop fire heart brain eye bone cell atom flask gear bulb magnet magnifier telescope computer phone book scroll letter coin crown trophy flag shield sword clock hourglass key lock gift ball drum note "
            "apple bread pot cup cat dog bird fish elephant horse butterfly dino person wave_person child king queen scientist elder people").split()
COLORS = "ink cream paper pine moss leaf sea sky mist sun peach clay brick rose wood sand stone slate night white skin1 skin2 skin3".split()
SKIES, GROUNDS = ["morning", "noon", "dusk", "night", "paper", "space"], ["hills", "meadow", "sea", "desert", "city", "floor", "none"]
SHAPES = "sphere box cylinder cone capsule torus dome disc heart star leaf outline lathe tube blob".split()
PATH = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9eE,.\s+-]{4,1200}$")

SYSTEM = """You are the AI inside a small app that a family made for itself. The app sends a request and the exact shape of the answer it can use. Reply with one JSON object in that shape and nothing else.
Everything you state must be true and widely agreed. Leave out anything you are not sure of. Plain words. Write for the people described under READER: their age sets the words, the depth, the tone and what is suitable. If there is no READER, use plain words that suit any adult and are safe for a child. Write in the language of the request unless it asks for another."""

NAMES = {
    "@drawing": "a drawing, one of: " + " ".join(DRAWINGS),
    "@sky": "a sky, one of: " + " ".join(SKIES),
    "@ground": "a ground, one of: " + " ".join(GROUNDS),
    "@colour": "a colour, one of: " + " ".join(COLORS) + ", or a hex value. No purple",
}
GUIDES = {
    "@model": f"""a 3D model whose parts can be pressed:
{{"sky": @sky, "ground": "meadow"|"floor"|"sand"|"snow"|"sea", "float": bool (true for things that hang in space),
 "parts": [{{"id": "a-z0-9", "name": "one to three words", "shape": shape, "at": [x,y,z], "size": [w,h,d], "turn": [x,y,z degrees]?, "color": @colour, "opacity": 0.3 to 1?, "say": "one or two spoken sentences about this part"?, "more": "a second fact"?, "motion": "spin"|"roll"|"bob"|"sway"|"flap"|"beat"|"orbit"?, "parent": id?, "repeat": {{"count": n, "ring": radius, "upright": bool?, "face": bool?}} or {{"count": n, "step": [x,y,z]}}?}}]}}
Space: y is up, z comes towards the viewer, x is right. The whole is about 4 units tall and wide and stands on y = 0. The front faces +z. "at" is the middle of the part and "size" its full width, height and depth, so touching parts must overlap a little. A part with "parent" is placed from the middle of its parent.
Shapes: {' '.join(SHAPES)}. cylinder takes "top" (top width as a share of the bottom). torus takes "thick" and "arc" in degrees and faces +z. tube takes "points": [[x,y,z], ...] and "thick", and leaves size and at out. lathe takes "points": [[radius, height], ...] inside a 1 by 1 box, turned around y. outline takes "points": [[x,y], ...] inside a 1 by 1 box, cut from a flat sheet. star, heart, leaf and outline face +z.
Make it recognisable at once from the front: outline, proportions and colours first, then the few details that make it that thing. 14 to 40 parts. To show the inside of something, give the outer part opacity 0.3 to 0.45. 5 to 10 parts carry "say". Mirrored parts and small details do not.""",
    "@scenes": """animated scenes that a player draws and reads aloud:
{"scenes": [{"say": "the narration, 12 to 32 words", "sky": @sky, "ground": @ground, "big": "up to 6 words on screen"?, "count": {"from": n, "to": n, "unit": str, "label": str}?,
 "items": [{"draw": @drawing, "x": 0 to 100, "y": 0 to 100, "size": 8 to 60, "label": "up to 3 words"?, "in": "pop"|"rise"|"drop"|"left"|"right"|"fade", "at": 0 to 0.8, "loop": "bob"|"sway"|"spin"|"beat"?, "move": {"x": n?, "y": n?, "size": n?, "at": 0 to 0.8, "for": 0.2 to 0.6}?, "color": @colour?, "flip": bool?, "paths": [["svg path", @colour or null], ...]?}],
 "arrows": [{"from": item index, "to": item index, "at": 0 to 0.8}]?}]}
x and y are where the feet of an item stand, y 100 is the bottom. Things on the ground have y 80 to 98, things in the air 25 to 60. size is height as a share of the picture. Items side by side need x at least 28 apart at size 30. "at" is when something appears, as a share of the scene, so match it to when the narration names it. When no drawing fits, use "paths" in a 100 by 100 box with the feet at 98 instead of "draw", 2 to 8 big simple shapes, the outline is added for you.
One idea a scene, 1 to 5 items, showing what the words say. Use movement, arrows and counts to show how a thing happens. "count" only for a well known figure. Change sky and ground as it goes along. The ground named city is a modern skyline, so never use it for an older time.""",
    "@play": f"""something interactive on a 2D canvas, such as a game, a toy or a simulation:
{{"how": "one or two short sentences on how to use it", "controls": "stick"|"leftright"|"tap"|"drag", "shape": "tall"|"wide" (tall unless it cannot work without width, because most people hold a phone upright), "code": "CODE1"}}
Write the word CODE1 there, and after the JSON put the code itself, unescaped, like this:
<<<CODE1
function game(A){{ /* state */ return {{ start(){{}}, update(dt){{}}, draw(){{}} }}; }}
>>>end
controls: stick gives left, right, up, down and a round button a. leftright gives left, right and a. tap is one press anywhere, which is also a. drag follows the finger with A.pointer. Always make the arrow keys work as well as touch.
The player shows the start panel, the end panel, sound and the buttons, so do not draw them. The screen is A.w by A.h (360 by 600 tall, 640 by 360 wide), 0,0 at the top left.
A.keys.left right up down a (held), A.pressed("a") (just now), A.pointer.x y down tapped
A.sky({{sky: @sky, ground: @ground, horizon: 0 to 1, seed}}) paints the whole background. A.draw(@drawing, x, y, size, {{color: @colour, flip, turn}}) with x,y at its middle. A.circle(x,y,r,color), A.rect(x,y,w,h,color,round), A.line(x1,y1,x2,y2,color,width), A.text(words,x,y,size,{{color, align}}), A.ctx for anything else on the canvas.
A.hit(a,b) for things with x, y and size or r. A.dist, A.rand(a,b), A.pick(list), A.clamp(v,a,b), A.every(seconds, f), A.after(seconds, f), A.burst(x,y,color), A.shake(n), A.sound("jump"|"coin"|"hit"|"win"|"lose"|"tap"|"shoot"|"pop")
A.score, A.lives (3), A.level (1), A.time. A.over("words") or A.win("words") ends the round. start() runs before every round and must reset all state.
Quick to respond, a clear goal, a mistake that costs something, and variety that grows. Every action gets a sound and a burst or a shake. Movement uses dt, speeds are pixels per second. It must be the thing that was asked for. No blood, no real people. 80 to 220 lines of plain JavaScript that uses A and Math only: no DOM, no network, no timers of your own.""",
}


def num(v, lo, hi, other):
    try:
        v = float(v)
        return min(hi, max(lo, v)) if v == v else other
    except (TypeError, ValueError):
        return other


def text(v, most):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:most]


def colour(v):
    return v if v in COLORS or re.fullmatch(r"#[0-9a-fA-F]{6}", str(v or "")) else None


def one_of(v, allowed, other):
    return v if v in allowed else other


def vec(v, n, lo, hi):
    return [round(num(x, lo, hi, 0), 3) for x in v[:n]] if isinstance(v, list) and len(v) >= n else None


def model(d):
    parts, ids = [], set()
    for p in d.get("parts") or []:
        pid = re.sub(r"[^a-z0-9-]", "", str(p.get("id") or p.get("name") or "").lower())[:30] or f"part{len(parts)}"
        while pid in ids:
            pid += "x"
        ids.add(pid)
        size = p.get("size", 1)
        q = {"id": pid, "name": text(p.get("name"), 40) or pid, "shape": one_of(p.get("shape"), SHAPES, "sphere"), "color": colour(p.get("color")) or "cream",
             "size": [round(num(x, .02, 30, 1), 3) for x in size[:3]] if isinstance(size, list) and size else num(size, .02, 30, 1), "at": vec(p.get("at"), 3, -40, 40) or [0, 0, 0]}
        if vec(p.get("turn"), 3, -360, 360):
            q["turn"] = vec(p["turn"], 3, -360, 360)
        for k, lo, hi in (("opacity", .15, 1), ("top", 0, 3), ("thick", .02, 6), ("arc", 5, 360)):
            if p.get(k) is not None:
                q[k] = num(p[k], lo, hi, hi if k == "opacity" else 1 if k == "top" else .1 if k == "thick" else 360)
        if isinstance(p.get("points"), list):
            n = 3 if q["shape"] == "tube" else 2
            q["points"] = [x for x in (vec(v, n, -40, 40) for v in p["points"][:60]) if x]
        if q["shape"] in ("tube", "lathe", "outline") and len(q.get("points") or []) < (3 if q["shape"] == "outline" else 2):
            continue
        for k, most in (("say", 420), ("more", 420)):
            if text(p.get(k), most):
                q[k] = text(p[k], most)
        if p.get("motion") in ("spin", "roll", "bob", "sway", "flap", "beat", "orbit"):
            q["motion"] = p["motion"]
        if isinstance(p.get("repeat"), dict):
            r = p["repeat"]
            q["repeat"] = {"count": int(num(r.get("count"), 1, 40, 1)), **({"ring": num(r["ring"], 0, 30, 1), "upright": bool(r.get("upright")), "face": bool(r.get("face"))} if r.get("ring") else {"step": vec(r.get("step"), 3, -10, 10) or [0, 0, 0]})}
        if p.get("parent") in ids - {pid}:
            q["parent"] = p["parent"]
        parts.append(q)
    if len(parts) < 4 or sum("say" in p for p in parts) < 3:
        raise ValueError("the model needs more parts, and at least 3 that say something")
    return {"sky": one_of(d.get("sky"), SKIES, "morning"), "ground": one_of(d.get("ground"), ["meadow", "floor", "sand", "snow", "sea"], "meadow"), "float": bool(d.get("float")), "parts": parts[:70]}


def scenes(d):
    d, out = {"scenes": d} if isinstance(d, list) else d, []
    for s in d.get("scenes") or []:
        items = []
        for it in (s.get("items") or [])[:8]:
            q = {"x": num(it.get("x"), 0, 100, 50), "y": num(it.get("y"), 8, 104, 90), "size": num(it.get("size"), 6, 80, 30), "in": one_of(it.get("in"), ["pop", "rise", "drop", "left", "right", "fade"], "pop"), "at": num(it.get("at"), 0, .85, 0)}
            paths = [[p[0], colour(p[1]) if len(p) > 1 else None] for p in (it.get("paths") or [])[:14] if isinstance(p, list) and p and PATH.match(str(p[0]))]
            q.update({"draw": it["draw"]} if it.get("draw") in DRAWINGS else {"paths": paths} if paths else {"draw": "star"})
            if text(it.get("label"), 34):
                q["label"] = text(it["label"], 34)
            if it.get("loop") in ("bob", "sway", "spin", "beat"):
                q["loop"] = it["loop"]
            if colour(it.get("color")):
                q["color"] = it["color"]
            if it.get("flip"):
                q["flip"] = True
            if isinstance(it.get("move"), dict):
                m = it["move"]
                q["move"] = {**{k: num(m[k], lo, hi, q[k]) for k, lo, hi in (("x", -20, 120), ("y", 0, 110), ("size", 4, 90)) if m.get(k) is not None}, "at": num(m.get("at"), 0, .9, .3), "for": num(m.get("for"), .1, 1, .4)}
            items.append(q)
        say = text(s.get("say"), 420)
        if not say:
            continue
        q = {"say": say, "sky": one_of(s.get("sky"), SKIES, "morning"), "ground": one_of(s.get("ground"), GROUNDS, "hills"), "items": items}
        if text(s.get("big"), 60):
            q["big"] = text(s["big"], 60)
        c = s.get("count")
        if isinstance(c, dict) and num(c.get("to"), -1e15, 1e15, None) is not None:
            whole = lambda v: int(v) if v == int(v) else v
            q["count"] = {"from": whole(num(c.get("from"), -1e15, 1e15, 0)), "to": whole(num(c["to"], -1e15, 1e15, 0)), "unit": text(c.get("unit"), 20), "label": text(c.get("label"), 44)}
            q.pop("big", None)  # both would sit in the same place
        q["arrows"] = [{"from": int(a["from"]), "to": int(a["to"]), "at": num(a.get("at"), 0, .85, 0)} for a in (s.get("arrows") or [])[:6] if isinstance(a, dict) and str(a.get("from")).isdigit() and str(a.get("to")).isdigit() and a["from"] != a["to"] and max(int(a["from"]), int(a["to"])) < len(items)]
        out.append(q)
    if not out:
        raise ValueError("there are no scenes with narration")
    return {"scenes": out[:20]}


def play(d):
    code = d.get("code") or ""
    if not re.search(r"\bfunction\s+game\s*\(", code) or len(code) > 40000:
        raise ValueError("the code needs one function game(A), under 40000 characters")
    return {"how": text(d.get("how"), 160), "controls": one_of(d.get("controls"), ["stick", "leftright", "tap", "drag"], "stick"), "shape": one_of(d.get("shape"), ["tall", "wide"], "tall"), "code": code}


TOOLS = {"@model": model, "@scenes": scenes, "@play": play}
LEAF = re.compile(r"^(text|number|yes/no|one of|@[a-z]+)\b", re.I)


def leaves(shape, depth=0):
    """Every leaf of a shape. Raises ValueError when the shape itself is wrong."""
    if depth > 6:
        raise ValueError("the shape is nested too deeply")
    if isinstance(shape, dict) and shape:
        return [x for v in shape.values() for x in leaves(v, depth + 1)]
    if isinstance(shape, list) and shape:
        return leaves(shape[0], depth + 1)
    if isinstance(shape, str) and LEAF.match(shape):
        name = shape.split(":")[0].split()[0]
        if name.startswith("@") and name not in NAMES and name not in GUIDES:
            raise ValueError(f"{name} is not a format")
        return [name]
    raise ValueError(f"{json.dumps(shape)[:60]} is not part of a shape")


def fit(shape, v, where="answer"):
    """A copy of v that has exactly this shape. Raises ValueError when something needed is missing."""
    if isinstance(shape, dict):
        if not isinstance(v, dict):
            raise ValueError(f"{where} should be an object")
        return {k: fit(s, v.get(k), f"{where}.{k}") for k, s in shape.items()}
    if isinstance(shape, list):
        if not isinstance(v, list):
            raise ValueError(f"{where} should be a list")
        out, why = [], None
        for i, x in enumerate(v[:200]):
            try:
                out.append(fit(shape[0], x, f"{where}[{i}]"))
            except ValueError as e:
                why = e
        if why and len(out) < len(v[:200]) / 2:
            raise why
        return out
    name = shape.split(":")[0].split()[0].lower()
    if name in TOOLS:
        if not isinstance(v, (dict, list)):
            raise ValueError(f"{where} should be {name}")
        return TOOLS[name](v)
    if name in NAMES:
        return {"@drawing": one_of(v, DRAWINGS, "star"), "@sky": one_of(v, SKIES, "morning"), "@ground": one_of(v, GROUNDS, "hills"), "@colour": colour(v) or "sun"}[name]
    if name == "number":
        n = num(v, -1e15, 1e15, None)
        if n is None:
            raise ValueError(f"{where} should be a number")
        return int(n) if n == int(n) else n
    if name == "yes/no":
        return v is True or str(v).lower() in ("true", "yes")
    if name == "one":
        options = [o.strip() for o in shape.split(":", 1)[-1].split("|")]
        if v not in options:
            raise ValueError(f"{where} should be one of {options}")
        return v
    if v is None or isinstance(v, (dict, list)):
        raise ValueError(f"{where} should be text")
    return str(v).strip()[:8000]


def read(answer):
    """JSON, followed by any blocks of code it refers to by name."""
    blocks = dict(re.findall(r"^<<<(CODE\d+)[ \t]*\n(.*?)\n?^>>>end", answer, re.S | re.M))
    start = answer.find("{")
    if start < 0:
        raise ValueError("there is no JSON object")
    d, _ = json.JSONDecoder().raw_decode(answer[start:])
    fill = lambda v: {k: fill(x) for k, x in v.items()} if isinstance(v, dict) else [fill(x) for x in v] if isinstance(v, list) else blocks.get(v, v) if isinstance(v, str) else v
    return fill(d)


def make(ask, prompt, shape, reader="", image=None):
    """ask(system, user, max_tokens, json_only, effort) is the builder's own. One more try when the answer does not fit."""
    used = list(dict.fromkeys(leaves(shape)))
    guides = [f"{n} means {GUIDES[n]}" for n in used if n in GUIDES]
    names = [f"{n} means {NAMES[n]}" for n in NAMES if n in used or any(n in g for g in guides)]
    system = "\n\n".join([SYSTEM, *guides, *names])
    user = (f"READER: {reader}\n\n" if reader else "") + f"REQUEST:\n{prompt}\n\nSHAPE OF THE ANSWER (a list with a second entry says how many):\n{json.dumps(shape, ensure_ascii=False)}"
    limit, why = 32000 if "@play" in used else 20000, ""
    for _ in range(2):
        try:
            return fit(shape, read(ask(system, user + why, limit, False, "medium" if guides else "low", **({"image": image} if image else {}))))
        except (ValueError, AttributeError, KeyError, TypeError) as e:
            why = f"\n\nA first answer could not be used: {str(e)[:200]}. Send a complete, corrected answer."
    raise RuntimeError("the answer could not be used")
