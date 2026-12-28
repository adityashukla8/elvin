import importlib.util, json, os, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
import openpage


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


builder = load("builder_server", "builder/server.py")
gallery = load("gallery_app", "tests/fixtures/gallery/app.py").app
gallery.page_path = os.path.join(ROOT, "tests/fixtures/gallery/page.html")


class Reach(unittest.TestCase):
    def test_only_known_or_named_sites(self):
        got = openpage.allowed_hosts(["en.wikipedia.org", "evil.example.com", "hm-records.sprite.internal", "10.0.0.1", "api.sprites.dev"])
        self.assertEqual(got, ["en.wikipedia.org", "upload.wikimedia.org"])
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
        self.assertTrue(openpage.MARK in body[:200] and body.index(b"elf.js") < body.index(b"d3.min.js"))
        rule = openpage.csp("https://h/x/t/")
        self.assertNotIn("allow-same-origin", rule)
        self.assertNotIn("allow-top-navigation", rule)
        self.assertIn("connect-src https://h/x/t/ ", rule)

    def test_scan(self):
        self.assertIsNone(openpage.scan(open(gallery.page_path).read()))
        for bad in ('<body><script src="https://cdn.x/y.js"></script>', "<body><script>localStorage.a=1</script>", '<body><script>fetch("https://a.b")</script>'):
            self.assertTrue(openpage.scan(bad))
        self.assertIsNone(openpage.scan('<body><input placeholder="A todo"><script>Elf.web("https://en.wikipedia.org/x")</script>'))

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


if __name__ == "__main__":
    unittest.main()
