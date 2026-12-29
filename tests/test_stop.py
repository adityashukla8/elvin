"""Stopping: a stopped job stays stopped, and an app is either finished or stopped, never both."""
import os, re, sqlite3, sys, tempfile, threading, time, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(ROOT, "hub", "app.py")).read()
sys.path.insert(0, os.path.join(ROOT, "builder"))
import server as builder


def take(name):
    return re.search(rf"(?:def|class) {name}\b.*?(?=\n\n\n)", SRC, re.S).group(0)


class Hub(unittest.TestCase):
    def setUp(self):
        path = tempfile.mkdtemp() + "/h.db"
        def db():
            c = sqlite3.connect(path); c.row_factory = sqlite3.Row; return c
        with db() as c:
            c.executescript("CREATE TABLE jobs(id,kind,owner,status,step,request,result,finished,seconds);CREATE TABLE changes(id,status);CREATE TABLE guests(key,day,checks,apps);"
                            "INSERT INTO jobs(id,kind,owner,status) VALUES('a','make','guest','running');INSERT INTO guests VALUES('ip','d',0,1)")
        self.db, self.ended, self.left = db, [], 3
        def spend(*a):
            self.left -= 1
            return self.left >= 0
        clock = type("D", (), {"now": staticmethod(lambda tz: type("T", (), {"strftime": lambda s, f: "d"})())})
        self.env = {"db": db, "json": __import__("json"), "re": re, "now": lambda: "now", "event": lambda *a: None, "end_work": self.ended.append, "who": lambda r: ("guest", True),
                    "guest_key": lambda r: "ip", "spend": spend, "datetime": clock, "TZ": None}
        for name in ("job_update", "Stopped", "turn_name", "stopped", "working_on", "halt"):
            exec(take(name), self.env)
        self.job = {"id": "a", "kind": "make", "owner": "guest"}

    def apps(self):
        with self.db() as c:
            return c.execute("SELECT apps FROM guests").fetchone()[0]

    def test_stopped_stays_stopped(self):
        self.assertTrue(self.env["working_on"]("a", "writing the app") is None)
        self.assertTrue(self.env["halt"](None, self.job))
        self.assertEqual(self.ended, ["a"])
        self.assertFalse(self.env["job_update"]("a", status="done", result={"slug": "x"}))
        self.assertTrue(self.env["stopped"]("a"))
        with self.assertRaises(self.env["Stopped"]):
            self.env["working_on"]("a", "testing")

    def test_guest_gets_the_app_back_once(self):
        self.env["halt"](None, self.job)
        self.assertEqual(self.apps(), 0)
        self.assertFalse(self.env["halt"](None, self.job))
        self.assertEqual(len(self.ended), 1)

    def test_finished_job_cannot_be_stopped(self):
        self.env["job_update"]("a", status="done")
        self.assertFalse(self.env["halt"](None, self.job))
        self.assertEqual((self.ended, self.apps()), ([], 1))

    def test_a_message_name_is_never_a_job_number(self):
        self.assertEqual(self.env["turn_name"]("aeffcca68d"), "")
        self.assertTrue(self.env["turn_name"]("ab" * 16).startswith("turn-"))

    def test_app_is_saved_in_the_same_step_as_done(self):
        self.assertRegex(SRC, r"with db\(\) as c:[^\n]*\n\s+if not c\.execute\(\"UPDATE jobs SET status='done'(?s:.*?)raise Stopped\(\)\n\s+c\.execute\(\"INSERT INTO apps")


class Builder(unittest.TestCase):
    def test_model_call_ends_when_stopped(self):
        read = []
        class Line:
            def __enter__(s): return s
            def __exit__(s, *a): read.append("closed")
            def __iter__(s):
                for i in range(200):
                    read.append(i); time.sleep(.01); yield b"event: ping\n"
        builder.ON.job = "job-1"
        threading.Timer(.1, builder.stop, ("job-1",)).start()
        with mock.patch.object(builder, "gateways", lambda: [("anthropic", "http://x")]), mock.patch.object(builder, "urlopen", lambda *a, **k: Line()):
            with self.assertRaisesRegex(RuntimeError, "stopped"):
                builder.ask("s", "u")
            self.assertLess(len(read), 150)
            self.assertEqual(read[-1], "closed")
            with self.assertRaisesRegex(RuntimeError, "stopped"):  # and no new call starts for it
                builder.ask("s", "u")
        builder.ON.job = ""


if __name__ == "__main__":
    unittest.main()
