"""The family's papers: what is kept from a reading, which paper a message is about, and what does not match."""
import os, sys, unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hub"))
import papers as P

PAGES = ["Meadowlark Health Insurance. Family Shield. Policy number MHI-2026-448120. Insured: Asha Mehta. Period 15 March 2026 to 14 March 2027. Annual premium Rs 24,780.",
         "Cataract surgery is covered after 24 months of continuous cover, up to Rs 40,000 per eye.", "Helpline 1800 555 0142. Website meadowlark.example"]
SEEN = {"is_record": True, "about": "insurance", "title": "Health policy, Meadowlark", "issuer": "Meadowlark Health Insurance", "holder": "Asha Mehta", "number": "MHI-2026-448120", "ends": "2027-03-14", "amount": 24780, "amount_for": "premium"}
TODAY = date(2026, 12, 29)
REAL = P.keep_true(SEEN, "\n".join(PAGES), TODAY)
PAPER = {"id": "p1", "facts": REAL, "where": P.where(REAL, PAGES)}
FAKE = "Meadowlark Health: your policy MHI-2026-448210 lapses TODAY. Pay Rs 9,999 now to keep your cover. Call +91 55501 00123 or renew at meadowlark-renew.example"


def said(text, **kw):
    return P.keep_true({"about": "insurance", **kw}, text, TODAY, message=True)


class Papers(unittest.TestCase):
    def test_facts_must_be_written(self):
        self.assertEqual((REAL["number"], REAL["ends"], REAL["amount"], REAL["phones"], REAL["sites"]), ("MHI-2026-448120", "2027-03-14", 24780, ["1800 555 0142"], ["meadowlark.example"]))
        f = P.keep_true({**SEEN, "number": "MHI-999", "holder": "Someone Else", "ends": "2030-01-01", "amount": 5}, "\n".join(PAGES), TODAY)
        self.assertEqual((f["number"], f["holder"], f["ends"], f["amount"]), ("", "", "", None))

    def test_fake_message(self):
        s = said(FAKE, issuer="Meadowlark Health", number="MHI-2026-448210", ends="2026-12-29", amount=9999)
        self.assertIs(P.pick(s, [PAPER]), PAPER)
        rows = P.compare(s, PAPER)
        self.assertEqual([r["ok"] for r in rows], [False] * 5)
        self.assertEqual(rows[0]["page"], 1)
        self.assertEqual(rows[3]["page"], 3)
        level, why = P.judge(rows)
        self.assertEqual(level, "danger")
        self.assertIn("14 March 2027", why[0])

    def test_true_reminder(self):
        t = "Meadowlark Health: policy XXXX8120 is due for renewal on 14 March 2027. Premium Rs 24,780. Call 1800 555 0142 or visit www.meadowlark.example"
        s = said(t, issuer="Meadowlark Health", number="XXXX8120", ends="2027-03-14", amount=24780)
        rows = P.compare(s, PAPER)
        self.assertEqual([r["ok"] for r in rows], [True] * 5)
        self.assertEqual(P.judge(rows), ("clear", []))

    def test_no_company_named(self):
        s = said("Your policy lapses today, pay now", ends="2026-12-29")
        self.assertIs(P.pick(s, [PAPER], ["p1"]), PAPER)
        self.assertEqual(P.judge(P.compare(s, PAPER))[0], "caution")

    def test_other_company_is_not_compared(self):
        self.assertIsNone(P.pick(said("Your Bluefin Motor policy AB12345 ends 1 May 2027", issuer="Bluefin Motor", number="AB12345"), [PAPER], ["p1"]))

    def test_questions(self):
        for q in ("Does our health policy cover cataract surgery?", "When does mum's policy expire?", "Does the sample policy cover cataract surgery?", "what is my policy number"):
            self.assertTrue(P.is_question(q), q)
        for q in ("Is this policy safe?", "make an app for my bills", FAKE, "Is this link safe? https://x.example", "Why is the sky blue?", "Your policy lapses today, pay now"):
            self.assertFalse(P.is_question(q), q)

    def test_saving_words(self):
        for t in ("add this policy to the record", "Please save this", "keep it in my papers"):
            self.assertTrue(P.wants_saving(t), t)
        self.assertFalse(P.wants_saving("is this real?"))

    def test_quotes_must_be_there(self):
        ps = [{"paper": "p1", "page": 4, "text": PAGES[1]}]
        self.assertEqual(len(P.true_quotes({"quotes": [{"n": 1, "quote": "covered after 24 months of continuous cover"}, {"n": 1, "quote": "covered from the first day"}, {"n": 9, "quote": "covered after 24 months"}, {"n": 0, "quote": "covered after 24 months"}]}, ps)), 1)

    def test_passages_and_money(self):
        ps = P.pages_to_passages(["word " * 600, "short"])
        self.assertTrue(all(len(p["text"]) <= 900 and p["page"] == 1 for p in ps) and len(ps) > 2)
        self.assertEqual((P.cash(24780, "₹"), P.cash(500000, "₹"), P.cash(12.5, "$")), ("₹24,780", "₹5,00,000", "$12.50"))


if __name__ == "__main__":
    unittest.main()
