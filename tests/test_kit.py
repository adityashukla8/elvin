import os, sys, tempfile, unittest, urllib.parse
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["APP_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(ROOT, "kit"))
import importlib.util
spec = importlib.util.spec_from_file_location("sample", os.path.join(ROOT, "kit", "sample_app.py"))
sample = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sample)
app = sample.app


class KitTests(unittest.TestCase):
    def test_page_renders_and_rows_round_trip(self):
        code, ctype, body = app.handle("GET", "/", b"", "/a/x")
        self.assertEqual(code, 200)
        self.assertIn(b'action="/a/x/t/bills/add"', body)
        code, loc, _ = app.handle("POST", "/t/bills/add", urllib.parse.urlencode({"name": "Water", "amount": "350", "due": "2027-01-05"}).encode(), "/a/x")
        self.assertEqual(code, 303)
        self.assertTrue(loc.startswith("/a/x/"))
        code, _, body = app.handle("GET", "/", b"", "/a/x")
        self.assertIn(b"Water", body)
        self.assertIn(b"350", body)

    def test_summary_and_about(self):
        code, ctype, body = app.handle("GET", "/elvin/summary", b"")
        self.assertEqual(ctype, "application/json")
        self.assertIn(b"Left to pay", body)
        code, ctype, body = app.handle("GET", "/elvin/about", b"")
        self.assertIn(b"bills", body)

    def test_edit_tick_and_safe_return(self):
        t = app.tables["bills"]
        rid = t.add(name="Phone <b>", amount="1200", due="2027-01-09")
        self.assertIn(b"Phone &lt;b&gt;", app.handle("GET", f"/t/bills/edit?id={rid}", b"", "/a/x")[2])
        code, loc, _ = app.handle("POST", "/t/bills/toggle", f"id={rid}&field=paid&_next=//evil.example".encode(), "/a/x")
        self.assertEqual((code, loc), (303, "/a/x/"))
        self.assertTrue(t.get(rid)["paid"])
        app.handle("POST", "/t/bills/update", f"id={rid}&name=Phone&_bools=paid".encode())
        self.assertFalse(t.get(rid)["paid"])

    def test_money_and_dates(self):
        from kit import money, days_until, parse_date
        self.assertTrue(money(1982).endswith("1,982"))
        self.assertEqual(money(1200000.5), "₹12,00,000.50")
        self.assertIsNotNone(parse_date("11/01/2027"))
        self.assertIsNone(days_until("not a date"))


if __name__ == "__main__":
    unittest.main()
