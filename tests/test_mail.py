"""What a mail to Elvin is turned into, and when a question sent with a file gets an answer."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub"))
import papers, router


class Mail(unittest.TestCase):
    def test_a_question_about_one_link_opens_that_link(self):
        r = router.from_mail("Is this safe link: parcel-desk.in\n", "", "is this safe?")
        self.assertEqual((r["kind"], r["text"]), ("url", "parcel-desk.in"))

    def test_a_forwarded_mail_keeps_its_own_sender_and_links(self):
        body = "is this real?\n\n---------- Forwarded message ---------\nFrom: Bank <help@bank-desk.example>\nSubject: Verify\n\nPress here <https://bank-desk.example/a> now"
        r = router.from_mail(body, '<a href="https://bank-desk.example/a">here</a><a href="https://other.example/x?a=1&amp;b=2">x</a>', "Fwd: Verify")
        self.assertEqual((r["kind"], r["note"]), ("email", "is this real?"))
        self.assertTrue(r["text"].startswith("From: Bank <help@bank-desk.example>"))
        self.assertIn(" https://bank-desk.example/a ", r["text"])
        self.assertIn("https://other.example/x?a=1&b=2", r["text"])
        self.assertEqual(r["text"].count("bank-desk.example/a"), 1)

    def test_a_mail_that_asks_for_an_app_is_only_read(self):
        self.assertEqual(router.from_mail("Make me an app to track plants")["kind"], "text")


class Question(unittest.TestCase):
    def test_which_words_ask_about_the_contents(self):
        for t in ("When is it due and what is the amount?", "how much do I pay", "does it cover cataract surgery?", "When is this policy due, and how much is it?"):
            self.assertTrue(papers.wants_answer(t), t)
        for t in ("is this safe?", "Is this real?", "check this", "add this to my records", ""):
            self.assertFalse(papers.wants_answer(t), t)


if __name__ == "__main__":
    unittest.main()
