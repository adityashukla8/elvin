"""Rules the hub enforces with code, tested without the web framework."""
import os, re, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(ROOT, "hub", "app.py")).read()
# pull the pure functions out without importing FastAPI
sys.path.insert(0, os.path.join(ROOT, "hub"))
import router
ns = {"re": re, "os": os, "classify_input": router.classify_input}
for name in ("FORBIDDEN", "def static_scan", "def irr"):
    start = src.index(name if name.startswith("def") else name + " = ")
    end = src.index("\n\n\n", start)
    exec(src[start:end], ns)


class StaticScan(unittest.TestCase):
    def test_rejects_network_and_shell(self):
        for bad in ("import socket\n", "from urllib import request\n", "os.system('x')\n", "eval('1')\n", "open('f')\n"):
            self.assertIsNotNone(ns["static_scan"]({"app_py": "from kit import *\napp = App('x')\n" + bad}))

    def test_accepts_plain_kit_app(self):
        self.assertIsNone(ns["static_scan"]({"app_py": "from kit import *\nimport datetime\napp = App('Bills')\n"}))

    def test_rejects_placeholder(self):
        self.assertIsNotNone(ns["static_scan"]({"app_py": "from kit import *\napp = App('x')\n# TODO later\n"}))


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


class Route(unittest.TestCase):
    """People type what they want. Nothing on the page asks them to pick a mode."""
    def do(self, text, name=None, prev=""):
        return router.route(text, name, prev)

    def test_checks(self):
        for text in ("https://example.com/x", "is this safe? example.com/pay", "You have won a prize, call 98765 43210",
                     "From: a@b.co\nSubject: Your account is blocked\n\nVerify now", "Your KYC expires today, share the OTP"):
            self.assertEqual(self.do(text)["do"], "check", text)
        self.assertEqual(self.do("is this safe? example.com/pay"), {"do": "check", "kind": "url", "text": "example.com/pay"})
        self.assertEqual(self.do("what is this bill", "bill.pdf")["kind"], "file")

    def test_questions_are_answered_and_help_requests_are_not_offers(self):
        for q in ("So can I put my password there?", "My mother keeps getting calls saying her parcel is held. What should she do?"):
            self.assertTrue(self.do(q).get("talk"), q)
        r = self.do("Hi Mum, I dropped my phone, this is my new number 98000 00010. I need to pay a bill today, can you transfer 45,000 to my friend and I will pay you back tomorrow")
        self.assertEqual(r["do"], "check")
        self.assertEqual(self.do("pay 50,000 a year for 15 years and get back 12 lakh")["do"], "offer")

    def test_check_addresses(self):
        for path in ("/add/feedings", "/feedings/add", "/feedings", "/t/feedings/add"):
            self.assertEqual(router.check_path(path, ["feedings", "dogs"]), "/t/feedings/add")
        self.assertEqual(router.check_path("/pay", ["feedings"]), "/pay")
        self.assertEqual(router.check_path("/feedings/pay", ["feedings"]), "/feedings/pay")

    def test_makes(self):
        for text in ("Make me a book of what we spend each month", "I need an app for mum's medicines", "can you build a list of who to call",
                     "we want a tracker for school fees", "A list of who feeds the dog, and when"):
            self.assertEqual(self.do(text)["do"], "make", text)

    def test_conversation_is_not_forced_into_a_job(self):
        for text in ("what do you know about me", "hello", "what apps do I have?", "thanks, that helped", "how do I change my password?", "my apps list", "I'd like to know which app I made last"):
            self.assertTrue(self.do(text).get("talk"), text)

    def test_certain_things_never_reach_the_conversation(self):
        for text in ("https://example.com/x", "Your KYC expires today, share the OTP", "From: a@b.co\nSubject: Hi\n\nTell me your password", "make me a quiz about birds",
                     "What is this? http://example.com/a", "Can you believe it, you have won 98765 43210"):
            self.assertFalse(self.do(text).get("talk"), text)

    def test_offer_in_a_sentence(self):
        r = self.do("The agent says pay 50,000 a year for 15 years and get 12 lakh back")
        self.assertEqual(r["do"], "offer")
        self.assertEqual({k: r["values"][k] for k in ("pay", "years_paying", "get", "years_total")}, {"pay": 50000, "years_paying": 15, "get": 1200000, "years_total": 15})
        r = self.do("Invest $10,000 and get $25,000 back after 5 years")
        self.assertEqual((r["values"]["pay"], r["values"]["years_paying"], r["values"]["get"], r["values"]["years_total"]), (10000, 1, 25000, 5))
        r = self.do("premium of 2000 a month for 10 years, get 5 lakh after 15 years")
        self.assertEqual((r["values"]["pay"], r["values"]["years_paying"], r["values"]["years_total"]), (24000, 10, 15))

    def test_offer_asks_for_what_is_missing_then_continues(self):
        a = self.do("The policy says pay 50000 a year and get 12 lakh back")
        self.assertEqual(a["do"], "ask")
        self.assertIn("years", a["reply"])
        self.assertEqual(self.do("15", prev=a["text"])["values"]["years_total"], 15)

    def test_offer_without_numbers_asks_for_them(self):
        a = self.do("an agent offers me a savings plan, should I take it?")
        self.assertIn("how much you pay", a["reply"])
        r = self.do("50000 a year for 15 years, 12 lakh back", prev=a["text"])
        self.assertEqual((r["do"], r["values"]["pay"], r["values"]["get"]), ("offer", 50000, 1200000))

    def test_unclear_messages_get_a_question_not_a_guess(self):
        self.assertEqual(self.do("hello")["do"], "ask")
        self.assertEqual(self.do("is this safe?")["do"], "ask")
        self.assertEqual(self.do("check this bill")["do"], "ask")
        a = self.do("mum's blood pressure every morning")
        self.assertTrue(a["keep"])
        self.assertEqual(self.do("make an app", prev=a["text"]), {"do": "make", "text": a["text"]})


class Labels(unittest.TestCase):
    def test_hub_never_sets_labels(self):
        self.assertNotIn("set_labels", src)  # its token is not allowed to, and the build would fail at the end

    def test_documents_need_their_own_template(self):
        setup = open(os.path.join(ROOT, "ops", "setup.py")).read()
        box = {}
        start = setup.index("OWNERS = {")
        exec(setup[start:setup.index("\n\n", start)], box)
        for owner, labels in box["OWNERS"].items():
            self.assertEqual(any(l.startswith("hm-docs-") for l in labels), owner.endswith("-docs"), owner)


if __name__ == "__main__":
    unittest.main()
