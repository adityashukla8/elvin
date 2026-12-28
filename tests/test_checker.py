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
    def test_upi_code_with_amount_is_danger(self):
        checker.decode_qr = lambda path: ["upi://pay?pa=x@bank&pn=Someone&am=2500"]
        r = checker.check_qr("ignored")
        self.assertEqual(r["verdict"]["level"], "danger")
        self.assertEqual(r["payment"]["amount"], "2500")


if __name__ == "__main__":
    unittest.main()
