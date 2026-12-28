"""Rules the hub enforces with code, tested without the web framework."""
import os, re, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(ROOT, "hub", "app.py")).read()
# pull the pure functions out without importing FastAPI
ns = {"re": re, "os": os}
for name in ("FORBIDDEN", "def static_scan", "def irr", "def classify_input"):
    start = src.index(name if name.startswith("def") else name + " = ")
    end = src.index("\n\n\n", start)
    exec(src[start:end], ns)


class StaticScan(unittest.TestCase):
    def test_rejects_network_and_shell(self):
        for bad in ("import socket\n", "from urllib import request\n", "os.system('x')\n", "eval('1')\n", "open('f')\n"):
            self.assertIsNotNone(ns["static_scan"]("from kit import *\napp = App('x')\n" + bad))

    def test_accepts_plain_kit_app(self):
        self.assertIsNone(ns["static_scan"]("from kit import *\nimport datetime\napp = App('Bills')\n"))

    def test_rejects_placeholder(self):
        self.assertIsNotNone(ns["static_scan"]("from kit import *\napp = App('x')\n# TODO later\n"))


class Offer(unittest.TestCase):
    def test_irr_of_a_known_offer(self):
        # pay 50,000 a year for 15 years, get 1,200,000 after 15 years: about 5.7 percent
        r = ns["irr"]([-50000] * 15 + [1200000])
        self.assertAlmostEqual(r, 0.057, places=2)


class Classify(unittest.TestCase):
    def test_kinds(self):
        c = ns["classify_input"]
        self.assertEqual(c("https://example.com/x", None), "url")
        self.assertEqual(c("example.com", None), "url")
        self.assertEqual(c("", "photo.jpg"), "qr")
        self.assertEqual(c("", "invite.apk"), "file")
        self.assertEqual(c("From: a@b.c\nSubject: hi", None), "email")
        self.assertEqual(c("is this ok", None), "text")


if __name__ == "__main__":
    unittest.main()
