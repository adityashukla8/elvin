import importlib.util, json, os, re, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
import kit, openpage


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sys.path.insert(0, os.path.join(ROOT, "builder"))
import formats
builder = load("builder_server", "builder/server.py")
gallery = load("gallery_app", "tests/fixtures/gallery/app.py").app
gallery.page_path = os.path.join(ROOT, "tests/fixtures/gallery/page.html")


class Reach(unittest.TestCase):
    def test_only_known_or_named_sites(self):
        got = openpage.allowed_hosts(["en.wikipedia.org", "evil.example.com", "hm-records.sprite.internal", "10.0.0.1", "api.sprites.dev"])
        self.assertEqual(got, ["en.wikipedia.org", "upload.wikimedia.org", "thumb.wikimedia.org"])
        self.assertEqual(openpage.allowed_hosts(["myschool.edu"], "show notices from www.myschool.edu please"), ["myschool.edu"])
        self.assertEqual(openpage.allowed_hosts(["school.edu"], "show notices from myschool.edu"), [])
        self.assertEqual(openpage.allowed_hosts(["notwikipedia.org"]), [])

    def test_app_cannot_fetch_elsewhere(self):
        for url in ("https://example.com/", "http://docs-dad--hm-records.sprite.internal/list", "file:///etc/passwd"):
            code, _, body = gallery.handle_open("POST", "/api/web", json.dumps({"url": url}).encode())
            self.assertEqual(code, 400)
            self.assertIn(b"not allowed", body)


class Page(unittest.TestCase):
    def test_page_is_sandboxed_and_marked(self):
        code, _, body = gallery.handle_open("GET", "/", b"")
        self.assertTrue(openpage.MARK in body[:200] and body.index(b"elvin.js") < body.index(b"lib/elvin.css"))
        rule = openpage.csp("https://h/x/t/")
        self.assertNotIn("allow-same-origin", rule)
        self.assertNotIn("allow-top-navigation", rule)
        self.assertIn("connect-src https://h/x/t/ ", rule)

    def test_scan(self):
        self.assertIsNone(openpage.scan(open(gallery.page_path).read()))
        for bad in ('<body><script src="https://cdn.x/y.js"></script>', "<body><script>localStorage.a=1</script>", '<body><script>fetch("https://a.b")</script>'):
            self.assertTrue(openpage.scan(bad))
        self.assertIsNone(openpage.scan('<body><input placeholder="A todo"><script>Elvin.web("https://en.wikipedia.org/x")</script>'))

    def test_rows_settings_and_files(self):
        call = lambda m, p, d=None: gallery.handle_open(m, p, json.dumps(d).encode() if d is not None else b"")
        row = json.loads(call("POST", "/api/t/seen", {"op": "add", "values": {"title": "A", "nope": 1}})[2])
        self.assertEqual(row["title"], "A")
        json.loads(call("POST", "/api/t/seen", {"op": "update", "id": row["id"], "values": {"country": "India"}})[2])
        self.assertEqual(json.loads(call("GET", "/api/t/seen")[2])[0]["country"], "India")
        call("POST", "/api/t/seen", {"op": "remove", "id": row["id"]})
        self.assertEqual(json.loads(call("GET", "/api/t/seen")[2]), [])
        call("POST", "/api/kv", {"key": "best", "value": [1, 2]})
        self.assertEqual(json.loads(call("GET", "/api/kv?key=best")[2])["value"], [1, 2])
        up = json.loads(gallery.handle_open("POST", "/api/upload?type=image/png", b"png")[2])
        self.assertEqual(gallery.handle_open("GET", "/" + up["url"], b"")[2], b"png")
        self.assertIsNone(gallery.handle_open("GET", "/lib/../kit.py", b""))
        self.assertEqual(call("POST", "/api/ai", {"prompt": "x"})[0], 404)


class Answers(unittest.TestCase):
    FULL = '<<<file app.py\nfrom kit import *\n>>>end\n<<<file page.html\n<body>one\ntwo</body>\n>>>end\n<<<file checks.json\n[{"do":"see","text":"one"}]\n>>>end'

    def test_files_and_edits(self):
        f = builder.read_files(self.FULL)
        self.assertEqual(f["checks"][0]["text"], "one")
        g = builder.read_files("<<<edit page.html\n@@find\ntwo\n@@replace\nthree\nfour\n@@done\n>>>end", f)
        self.assertEqual(g["page_html"], "<body>one\nthree\nfour</body>\n")
        self.assertEqual(g["checks"], f["checks"])
        self.assertEqual(builder.read_files(builder.show_files(f)), {**f, "app_py": f["app_py"] , "page_html": f["page_html"]})

    def test_bad_answers_are_refused(self):
        f = builder.read_files(self.FULL)
        for bad in ("sorry", "<<<edit page.html\n@@find\no\n@@replace\nx\n@@done\n>>>end", "<<<file checks.json\n{\n>>>end"):
            with self.assertRaises(builder.BadEdit):
                builder.read_files(bad, f)


class Formats(unittest.TestCase):
    TOOLS = json.load(open(os.path.join(ROOT, "kit/testdata.json")))
    copy = staticmethod(lambda d: json.loads(json.dumps(d)))

    def test_drawings_match_the_library(self):
        src = open(os.path.join(ROOT, "kit/lib/illo.js")).read()
        table = src[src.index("var D={"):src.index("var skins=")]
        names = set(re.findall(r"^   (\w+):\[", table, re.M)) | set(re.findall(r"D\.(\w+)=", src))
        self.assertEqual(set(formats.DRAWINGS), names)
        self.assertIn(" ".join(formats.DRAWINGS), open(os.path.join(ROOT, "kit/OPEN.md")).read())

    def test_every_tool_has_a_passing_sample(self):
        self.assertEqual(set(self.TOOLS), set(formats.TOOLS))
        for name, d in self.TOOLS.items():
            out = formats.fit(name, self.copy(d))
            for part in ("parts", "scenes"):
                if part in d:
                    self.assertEqual(len(out[part]), len(d[part]))

    def test_any_shape(self):
        shape = {"title": "text: short", "list": [{"n": "number", "level": "one of: easy | hard", "draw": "@drawing"}, "2 to 4"], "ok": "yes/no", "film": "@scenes"}
        good = {"title": " A ", "list": [{"n": "3", "level": "hard", "draw": "unicorn"}, {"n": "x", "level": "easy", "draw": "sun"}], "ok": True, "film": self.TOOLS["@scenes"], "extra": 1}
        out = formats.fit(shape, good)
        self.assertEqual((out["title"], out["list"], "extra" in out), ("A", [{"n": 3, "level": "hard", "draw": "star"}], False))
        for bad in ({}, {**good, "film": "no"}, {**good, "list": "no"}):
            with self.assertRaises(ValueError):
                formats.fit(shape, bad)
        for wrong in ("a story", "@film", {}, {"a": 3}):
            with self.assertRaises(ValueError):
                formats.leaves(wrong)

    def test_code_and_retry(self):
        good = '{"title": "Hop", "game": {"how": "Jump", "controls": "tap", "shape": "tall", "code": "CODE1"}}\n<<<CODE1\nfunction game(A){ return {draw(){ A.text("a\\n\\"b\\"",1,1); }}; }\n>>>end'
        answers, asked = ["no", good], []
        out = formats.make(lambda *a: (asked.append(a), answers.pop(0))[1], "a frog", {"title": "text", "game": "@play"})
        self.assertEqual((out["title"], out["game"]["controls"], len(asked)), ("Hop", "tap", 2))
        self.assertIn("function game", out["game"]["code"])
        self.assertTrue("A.sky(" in asked[0][0] and "balloon" in asked[0][0] and "lathe" not in asked[0][0])  # only the guides the shape needs

    def test_the_ai_is_told_who_it_writes_for(self):
        asked = []
        say = lambda *a: (asked.append(a), '{"a": "x"}')[1]
        formats.make(say, "rain", {"a": "text"}, "A seven year old")
        formats.make(say, "rain", {"a": "text"})
        self.assertTrue(asked[0][1].startswith("READER: A seven year old"))
        self.assertNotIn("READER:", asked[1][1])

    def test_platform_knows_no_subject(self):
        for f in ("builder/server.py", "builder/formats.py", "hub/app.py", "kit/kit.py"):
            src = open(os.path.join(ROOT, f)).read().lower()
            for word in ("timeline", "lesson", "explainer"):
                self.assertNotIn(word, src, f)

    def test_test_mode_answers_any_shape(self):
        import kit
        old, kit.TESTING = kit.TESTING, True
        try:
            shape = {"title": "text", "list": [{"kind": "one of: a | b", "n": "number"}, "3"], "m": "@model"}
            got = json.loads(gallery.handle_open("POST", "/api/ai", json.dumps({"prompt": "x", "shape": shape}).encode())[2])["data"]
            self.assertEqual((got["title"], got["list"][1], len(formats.fit(shape, got)["m"]["parts"]) > 5), ("Sample 1", {"kind": "a", "n": 2}, True))
            self.assertEqual(gallery.handle_open("POST", "/api/speak", b"{}")[1], "audio/wav")
            self.assertEqual(json.loads(gallery.handle_open("POST", "/api/wiki", b'{"titles":["Sample 1"]}')[2])["Sample 1"]["title"], "Sample 1")
        finally:
            kit.TESTING = old


class Audience(unittest.TestCase):
    def test_look_is_settled_in_code(self):
        look = lambda **k: openpage.settle_look(k)
        self.assertEqual((look()["style"], look()["audience"]["age"], look()["text"]), ("atlas", "adult", "normal"))
        self.assertEqual(look(audience={"age": "little"}, style="purple")["style"], "storybook")
        self.assertEqual(look(audience={"age": "child"}, style="atlas")["style"], "atlas")  # a look the member asked for stays
        self.assertEqual(look(audience="dad", text="huge")["text"], "normal")

    def test_reader_line(self):
        self.assertEqual(openpage.reader({"audience": {"who": "Dad, reads history", "age": "adult", "tone": "calm"}}), "Dad, reads history. Adult. Tone: calm")
        self.assertEqual(openpage.reader({}), "")

    def test_page_gets_the_plan_style(self):
        spec = {"style": "atlas", "text": "large"}
        for tag in ("<html>", '<html lang="en" data-style="storybook" data-text=normal>', "<HTML data-style='x'>"):
            out = openpage.dress("<!doctype html>" + tag + "<head></head>", spec)
            self.assertEqual((out.count("data-style"), out.count('data-style="atlas"'), out.count('data-text="large"'), out.count("data-text")), (1, 1, 1, 1), out)
        self.assertIn('lang="en"', openpage.dress('<html lang="en">', spec))

    def test_every_style_exists(self):
        css, doc = (open(os.path.join(ROOT, "kit", f)).read() for f in ("lib/elvin.css", "OPEN.md"))
        for style in openpage.STYLES:
            self.assertIn(style, css), self.assertIn(style, doc), self.assertIn(f'"{style}"', builder.SPEC_SYSTEM)


class PhotoAndShape(unittest.TestCase):
    def test_a_photo_reaches_the_model_with_a_shape(self):
        got = {}
        out = formats.make(lambda *a, **k: got.update(k) or '{"name": "Cetirizine"}', "read it", {"name": "text"}, "", "abc")
        self.assertEqual((out["name"], got.get("image")), ("Cetirizine", "abc"))
        page = open(os.path.join(ROOT, "kit", "elvin.js")).read()
        self.assertIn("if(o.image) b.image=await photo(o.image); var d=await call('api/ai',b), t", page)


class SpokenEntry(unittest.TestCase):
    """An app hears only what is sent to its own address, only if it was made to listen, and within its daily limit."""
    def hub(self, heard=("two hours on design", None), full=None):
        src, self.sent = open(os.path.join(ROOT, "hub/app.py")).read(), []
        svc = type("S", (), {"transcribe": staticmethod(lambda b, k, l: self.sent.append(k) or heard)})
        env = {"json": json, "svc": svc, "MEMBERS": {}, "spend_app": lambda *a, **k: full}
        exec(re.search(r"def app_listen.*?(?=\n\n\ndef )", src, re.S).group(0), env)
        return lambda body, kind="audio/webm": (lambda r: (r[0], json.loads(r[1])))(env["app_listen"]({"slug": "x", "owner": "son"}, body, kind))

    def test_words_come_back(self):
        hear = self.hub()
        self.assertEqual(hear(b"x"), (200, {"text": "two hours on design"}))
        hear(b"x", "text/html\r\nx: y")
        self.assertEqual(self.sent, ["audio/webm", "audio/webm"])

    def test_silence_size_and_limit(self):
        self.assertEqual(self.hub(("", None))(b"x")[0], 422)
        self.assertEqual(self.hub((None, "voice service answered 500"))(b"x")[0], 502)
        self.assertEqual(self.hub()(b"x" * 3_000_001)[0], 400)
        self.assertEqual(self.hub(full="Enough for today.")(b"x"), (429, {"error": "Enough for today."}))
        self.assertEqual(self.sent, [])

    def test_the_microphone_opens_only_after_a_press_and_shows(self):
        page = open(os.path.join(ROOT, "hub/static/frame.js")).read()
        self.assertLess(page.index("userActivation.isActive"), page.index("getUserMedia({audio:true})"))
        self.assertIn("e.source!==frame.contentWindow", page)
        self.assertIn("sign.hidden=false", page)
        self.assertIn("{% if voice %}<script", open(os.path.join(ROOT, "hub/templates/frame.html")).read())

    def test_only_apps_made_for_voice(self):
        src = open(os.path.join(ROOT, "hub/app.py")).read()
        self.assertRegex(src, r'path == "api/listen" and method == "POST":\n\s+return app_listen\(.*\) if plan.get\("voice"\)')


class WikimediaPictures(unittest.TestCase):
    """Wikimedia refuses originals and odd widths to programs, so the kit asks for a width it serves."""
    def test_widths(self):
        w, u = kit.wiki_picture, "https://upload.wikimedia.org/wikipedia/commons"
        self.assertEqual(w(u + "/1/11/A.png?utm_source=x"), u + "/thumb/1/11/A.png/960px-A.png")
        self.assertEqual(w(u + "/1/11/A.jpg"), u + "/thumb/1/11/A.jpg/960px-A.jpg")
        self.assertEqual(w(u + "/thumb/1/11/A.jpg/640px-A.jpg?x=1"), u + "/thumb/1/11/A.jpg/960px-A.jpg")
        self.assertEqual(w(u + "/thumb/1/11/A.svg/600px-A.svg.png"), u + "/thumb/1/11/A.svg/960px-A.svg.png")
        for same in ("https://example.org/a/1.jpg", u + "/1/11/A.ogg", "https://en.wikipedia.org/wiki/India"):
            self.assertEqual(w(same), same)


class MadeUpSearch(unittest.TestCase):
    def test_stand_in_words_find_a_picture(self):
        api = "https://commons.wikimedia.org/w/api.php?action=query&generator=search&gsrsearch="
        for q in ("Sample%201", "Sample+6+photo", "filetype%3Abitmap%20Sample%202", "This%20is%20a%20test%20answer."):
            self.assertEqual(kit._findable(api + q + "&gsrlimit=8"), api + "lighthouse&gsrlimit=8")
        for url in (api + "Taj%20Mahal", api + "sample%20of%20lace", "https://api.example.com/?search=Sample%201"):
            self.assertEqual(kit._findable(url), url)


if __name__ == "__main__":
    unittest.main()
