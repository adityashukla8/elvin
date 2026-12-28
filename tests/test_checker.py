import json, os, sys, tempfile, unittest, zipfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOB = tempfile.mkdtemp()
json.dump({"kind": "text", "text": "", "sealed": True}, open(os.path.join(JOB, "input.json"), "w"))
sys.argv = ["run.py", JOB]
sys.path.insert(0, os.path.join(ROOT, "checker"))
import run as checker


class ClassifyUrl(unittest.TestCase):
    def test_lookalike_swapped_characters(self):
        self.assertEqual(checker.lookalike("paypa1-secure.com")["how"], "swapped characters")
        self.assertEqual(checker.lookalike("amaz0n-orders.co")["brand"], "amazon")

    def test_brand_name_inside_other_address(self):
        self.assertEqual(checker.lookalike("paypal-login-help.net")["how"], "name inside another address")

    def test_real_brand_domain_is_not_a_lookalike(self):
        self.assertIsNone(checker.lookalike("www.paypal.com"))
        self.assertIsNone(checker.lookalike("example.org"))

    def test_new_site_asking_for_pin_is_danger(self):
        v = checker.classify_url({"asks_for": ["card PIN or CVV"], "domain_age_days": 9, "https": True, "final_url": "x", "final_host": "a.b"})
        self.assertEqual(v["level"], "danger")

    def test_old_site_with_no_form_is_clear(self):
        v = checker.classify_url({"asks_for": [], "domain_age_days": 5000, "https": True, "final_url": "x", "final_host": "a.b"})
        self.assertEqual(v["level"], "clear")

    def test_unopened_page_is_unknown(self):
        v = checker.classify_url({"asks_for": [], "final_url": None, "errors": ["x"]})
        self.assertEqual(v["level"], "unknown")

    def test_program_download_is_danger(self):
        v = checker.classify_url({"asks_for": [], "download_offers": ["http://x/y.apk"], "final_url": "x", "https": True})
        self.assertEqual(v["level"], "danger")


class Files(unittest.TestCase):
    def test_archive_hiding_a_program(self):
        p = os.path.join(JOB, "parcel.zip")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("invoice.pdf.exe", "MZ")
        r = checker.check_file(p)
        self.assertEqual(r["verdict"]["level"], "danger")

    def test_double_extension(self):
        p = os.path.join(JOB, "bill.pdf.exe")
        open(p, "wb").write(b"MZ")
        r = checker.check_file(p)
        self.assertEqual(r["verdict"]["level"], "danger")


class Email(unittest.TestCase):
    def test_pressure_and_brand_mismatch(self):
        r = checker.check_email(text='From: "PayPal" <alerts@paypa1-secure.com>\nSubject: suspended within 24 hours\n\nVerify your identity immediately.')
        self.assertEqual(r["from_addr"], "alerts@paypa1-secure.com")
        self.assertIn(r["verdict"]["level"], ("caution", "danger"))

    def test_plain_note_is_clear(self):
        r = checker.check_email(text="From: mum@example.com\nSubject: dinner\n\nSee you at eight.")
        self.assertEqual(r["verdict"]["level"], "clear")


class Payments(unittest.TestCase):
    def test_a_shop_code_is_named_and_a_false_promise_is_danger(self):
        checker.decode_qr = lambda path: ["upi://pay?pa=x@bank&pn=Someone&am=2500&tn=claim%20refund"]
        self.assertEqual(checker.check_qr("ignored")["verdict"]["level"], "danger")
        checker.decode_qr = lambda path: ["upi://pay?pa=x@bank&pn=Someone&am=2500"]
        r = checker.check_qr("ignored")
        self.assertEqual(r["verdict"]["level"], "caution")
        self.assertEqual(r["payment"]["amount"], "2500")


class Wording(unittest.TestCase):
    def level(self, text):
        return checker.check_email(text=text)["verdict"]["level"]

    def test_a_request_for_a_code_is_never_clear(self):
        self.assertNotEqual(self.level("प्रिय ग्राहक, अभी अपना OTP 9800000010 पर भेजें"), "clear")
        self.assertEqual(self.level("482913 is your OTP. Do not share it with anyone."), "clear")

    def test_fee_before_prize(self):
        self.assertEqual(self.level("Congratulations, you won 25 lakh. Send a processing charge of 8,500 today"), "danger")

    def test_words_inside_files(self):
        p = os.path.join(JOB, "note.txt")
        open(p, "w").write("SBI account will be blocked within 24 hours. Reply with your OTP and PIN immediately")
        self.assertEqual(checker.check_file(p)["verdict"]["level"], "danger")
        d = os.path.join(JOB, "note.docx")
        with zipfile.ZipFile(d, "w") as z:
            z.writestr("word/document.xml", "<w:p>Reply with your OTP immediately</w:p>")
        self.assertEqual(checker.check_file(d)["verdict"]["level"], "danger")

    def test_addresses_without_https(self):
        self.assertEqual(checker.BARE.findall("mail me at a@b.com. It ends.Then"), [])
        self.assertEqual(checker.BARE.search("Pay at example.com/pay or it goes back").group(0), "example.com/pay")

    def test_bill_amount_keeps_its_currency(self):
        self.assertEqual(checker.details("Total amount due: Rs. 1,842.50")[0]["value"], "Rs. 1,842.50")

    def test_reply_address_is_whole(self):
        r = checker.check_email(text="From: a@parcel.example\nReply-To: desk@parcel.example\nSubject: x\n\nhello")
        self.assertEqual(r["reply_to"], "desk@parcel.example")

    def test_sign_in_page_of_a_known_site(self):
        self.assertEqual(checker.page_claims("Sign in to GitHub · GitHub", "Continue with Apple", "github.com"), [])
        self.assertEqual(checker.page_claims("PayPal: log in", "", "paypal-help.weebly.com"), ["paypal"])
        self.assertEqual(checker.sensitive_fields([{"name": "one-time", "type": "radio"}]), [])


class SenderAndSite(unittest.TestCase):
    def level(self, text):
        return checker.check_email(text=text)["verdict"]["level"]

    def test_swapped_characters_in_sender(self):
        self.assertEqual(self.level("From: Amazon <help@amaz0n-orders.co>\nSubject: Order\nHello"), "danger")

    def test_rushed_for_a_code(self):
        self.assertEqual(self.level("Your account will be suspended today. Verify immediately and share the OTP."), "danger")

    def test_a_plain_code_message_is_not_danger(self):
        self.assertEqual(self.level("Your OTP is 123456. Do not share it with anyone."), "clear")

    def site(self, host, human):
        return checker.classify_url({"final_url": "https://" + host, "final_host": host, "https": True, "human_check": human})["level"]

    def test_human_check_is_not_a_clean_bill(self):
        self.assertEqual(self.site("some-shop.example", True), "unknown")
        self.assertEqual(self.site("www.paypal.com", True), "clear")
        self.assertIsNone(checker.own_address("sites.google.com"))


class BillDetails(unittest.TestCase):
    def pairs(self, text):
        return {d["label"]: d["value"] for d in checker.details(text)}

    def test_card_statement(self):
        d = self.pairs("Account No: XX991234\nMinimum Amount Due: ₹1,250.00\nTotal Amount Due: ₹24,310.50\nPayment Due Date: 14 Jan 2027")
        self.assertIn("24,310.50", d["Amount due"])
        self.assertIn("1,250.00", d["Minimum due"])
        self.assertEqual(d["Due date"], "14 Jan 2027")
        self.assertEqual(d["Reference"], "XX991234")

    def test_only_what_is_there(self):
        self.assertEqual(self.pairs("Hello, see you on Sunday. Bring 2 cakes."), {})


if __name__ == "__main__":
    unittest.main()
