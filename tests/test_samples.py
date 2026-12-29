"""A public sample: every visitor works on a private copy, and the shared entries never change."""
import json, os, re, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
A, B = "a" * 16, "b" * 16


class Visitors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        v = os.path.join(cls.dir, "versions", "v1")
        os.makedirs(v)
        os.symlink(os.path.abspath(os.path.join(ROOT, "kit")), os.path.join(cls.dir, "kit"))
        open(os.path.join(v, "app.py"), "w").write('from kit import *\napp = App("T", "t")\nthings = app.table("things", [("name", "text", "Name")])\nif not things.count():\n    things.add(name="shared")\n')
        open(os.path.join(v, "page.html"), "w").write("<!doctype html><html><head></head><body>hello</body></html>")
        cls.srv = subprocess.Popen([sys.executable, os.path.join(cls.dir, "kit", "serve.py")], env={**os.environ, "APP_DIR": cls.dir, "PORT": "8397", "VISITORS": "1"})
        for _ in range(50):
            try:
                urllib.request.urlopen("http://127.0.0.1:8397/", timeout=2).read()
                break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.srv.kill()
        cls.srv.wait()

    def call(self, path, who=None, data=None):
        r = urllib.request.Request("http://127.0.0.1:8397/api/" + path, data=json.dumps(data).encode() if data is not None else None, headers={"x-elvin-visitor": who} if who else {})
        try:
            return json.loads(urllib.request.urlopen(r, timeout=5).read())
        except urllib.error.HTTPError as e:
            return e.code

    def names(self, who=None):
        return sorted(r["name"] for r in self.call("t/things", who))

    def test_copies_stay_apart(self):
        self.assertEqual(self.names(A), ["shared"])
        self.call("t/things", A, {"op": "add", "values": {"name": "mine"}})
        self.call("t/things", B, {"op": "remove", "id": 1})
        self.call("kv", A, {"key": "k", "value": 1})
        self.assertEqual((self.names(A), self.names(B), self.names()), (["mine", "shared"], [], ["shared"]))
        self.assertEqual((self.call("kv?key=k", A)["value"], self.call("kv?key=k", B)["value"]), (1, None))
        self.assertEqual(self.call("upload?type=image/png", A, {}), 400)
        self.assertEqual(self.names("../../../etc/x"), ["shared"])  # not a visitor's name, so no path is made from it
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, "data", "visitors"))), [A, B])


class Limits(unittest.TestCase):
    def test_visitor_then_sample(self):
        src = open(os.path.join(ROOT, "hub", "app.py")).read()
        used = {}
        def spend(slug, n, most):
            if used.get(slug, 0) + n > most:
                return False
            used[slug] = used.get(slug, 0) + n
            return True
        env = {"spend": spend}
        exec(re.search(r"SAMPLE_AI, SAMPLE_AI_EACH.*?(?=\n\n\ndef app_speak)", src, re.S).group(0), env)
        a = {"slug": "sample-x", "owner": "sample"}
        self.assertEqual([env["spend_app"](a, 3, "1.1.1.1") is None for _ in range(4)], [True, True, True, False])
        ok = sum(env["spend_app"](a, 3, f"2.2.2.{i}") is None for i in range(40))
        self.assertEqual(ok * 3 + 9, env["SAMPLE_AI"])
        self.assertIsNone(env["spend_app"]({"slug": "s", "owner": "dad"}, 80, None))
        self.assertIsNotNone(env["spend_app"]({"slug": "s", "owner": "dad"}, 1, None))


if __name__ == "__main__":
    unittest.main()
