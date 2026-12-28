"""A restart in the middle of a job: it starts again once, and never twice."""
import json, os, re, sqlite3, tempfile, threading, unittest

SRC = open(os.path.join(os.path.dirname(__file__), "..", "hub", "app.py")).read()


class Restart(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(self.dir + "/building")
        self.path, self.ran, self.gone = self.dir + "/h.db", [], []
        def db():
            c = sqlite3.connect(self.path); c.row_factory = sqlite3.Row; return c
        with db() as c:
            c.executescript("CREATE TABLE jobs(id,kind,owner,status,step,request,result,finished);CREATE TABLE apps(sprite);CREATE TABLE changes(id,status,error)")
        def update(jid, **kw):
            with db() as c:
                for k, v in kw.items():
                    c.execute(f"UPDATE jobs SET {k}=? WHERE id=?", (json.dumps(v) if isinstance(v, dict) else v, jid))
        class Now:
            def __init__(self, target, args, daemon): self.go = lambda: target(*args)
            def start(self): self.go()
        self.env = {"db": db, "json": json, "os": os, "DATA": self.dir, "now": lambda: "now", "job_update": update, "_destroy": self.gone.append,
                    "threading": type("T", (), {"Thread": Now}), "run_make": lambda *a: self.ran.append(("make", a)), "run_check": lambda *a: self.ran.append(("check", a))}
        exec(re.search(r"def pick_up_jobs\(\):.*?(?=\n\n\ndef )", SRC, re.S).group(0), self.env)
        self.db = db

    def test_starts_again_once(self):
        with self.db() as c:
            c.execute("INSERT INTO jobs(id,kind,owner,status,request) VALUES('a','make','mum','running',?)", (json.dumps({"text": "an app"}),))
            c.execute("INSERT INTO jobs(id,kind,owner,status,request) VALUES('b','check','dad','done','{}')")
            c.execute("INSERT INTO changes VALUES('c','building',NULL)")
        open(self.dir + "/building/a", "w").write("hm-x-app-half")
        self.env["pick_up_jobs"]()
        self.assertEqual(self.ran, [("make", ("a", "mum", "an app"))])
        self.assertIn("hm-x-app-half", self.gone)
        self.env["pick_up_jobs"]()
        self.assertEqual(len(self.ran), 1)
        with self.db() as c:
            self.assertEqual(c.execute("SELECT status FROM jobs WHERE id='a'").fetchone()[0], "failed")
            self.assertEqual(c.execute("SELECT status FROM changes").fetchone()[0], "failed")

    def test_finished_app_is_never_removed(self):
        with self.db() as c:
            c.execute("INSERT INTO jobs(id,kind,owner,status,request) VALUES('a','make','mum','running','{\"text\":\"x\"}')")
            c.execute("INSERT INTO apps VALUES('hm-x-app-real')")
        open(self.dir + "/building/a", "w").write("hm-x-app-real")
        self.env["pick_up_jobs"]()
        self.assertNotIn("hm-x-app-real", self.gone)


if __name__ == "__main__":
    unittest.main()
