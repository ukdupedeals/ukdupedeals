"""Safety-net tests. The AI fixer may only ship a change if all of these pass.
Run with: python -m unittest discover -s tests
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bot"))
import bot  # noqa: E402
import reports  # noqa: E402


def row(name, price, was="", shop="Test Shop"):
    return {"product_name": name, "search_price": str(price), "product_price_old": str(was),
            "aw_product_id": name, "merchant_name": shop, "aw_deep_link": "https://example.com/x",
            "merchant_image_url": "https://example.com/x.jpg", "in_stock": "1"}


class Bottles(unittest.TestCase):
    def test_full_bottles_pass(self):
        self.assertTrue(bot.is_full_bottle(" lattafa khamrah eau de parfum 100ml "))

    def test_non_perfume_rejected(self):
        for n in ("lattafa asad deodorant 200ml edp", "khamrah perfume oil 20ml",
                  "khamrah edp 10ml", "khamrah gift set edp"):
            self.assertFalse(bot.is_full_bottle(n), n)


class Deals(unittest.TestCase):
    def setUp(self):
        self.dupes = json.loads((ROOT / "data" / "dupes.json").read_text())

    def test_cheapest_listing_wins_and_saving_is_right(self):
        rows = [row("Lattafa Khamrah Eau de Parfum 100ml", 30, 40),
                row("Lattafa Khamrah EDP 100ml", 25, 40, "Cheaper Shop")]
        deals = bot.find_deals(rows, self.dupes, {})
        khamrah = [d for d in deals if d["name"].lower().startswith("lattafa khamrah")]
        self.assertEqual(len(khamrah), 1)
        self.assertEqual(khamrah[0]["price"], 25)
        self.assertEqual(khamrah[0]["shop"], "Cheaper Shop")
        self.assertEqual(khamrah[0]["off_pct"], 38)

    def test_at_most_six(self):
        rows = [row(f"{d['house']} {d['match'][0]} eau de parfum 100ml", 20) for d in self.dupes]
        self.assertLessEqual(len(bot.find_deals(rows, self.dupes, {})), bot.TOP_N)

    def test_out_of_stock_and_other_houses_skipped(self):
        r = row("Lattafa Khamrah EDP 100ml", 20)
        r["in_stock"] = "0"
        self.assertEqual(bot.find_deals([r, row("Armaf Khamrah EDP 100ml", 20)], self.dupes, {}), [])


class AdLabels(unittest.TestCase):
    """UK advertising rules: every affiliate link must stay labelled #ad."""
    def test_telegram_posts_say_ad(self):
        sent = []
        bot.telegram = lambda method, payload: sent.append(payload)
        bot.env = lambda name, required=True: "@test"
        bot.time.sleep = lambda s: None
        deal = {"name": "X", "house": "Lattafa", "inspired_by": "Y", "designer_price": 100, "price": 20,
                "was": 30, "off_pct": 33, "vs_designer_pct": 80, "shop": "S", "link": "https://e.com", "image": ""}
        bot.post_deals([deal])
        texts = [p.get("text") or p.get("caption") for p in sent]
        self.assertTrue(all("#ad" in t for t in texts))

    def test_website_says_ad(self):
        page = (ROOT / "docs" / "index.html").read_text()
        self.assertIn("#ad", page)
        self.assertIn("Ad disclosure", page)


class Files(unittest.TestCase):
    def test_json_files_are_valid(self):
        for p in ("data/dupes.json", "docs/dupes.json", "docs/deals.json"):
            json.loads((ROOT / p).read_text())

    def test_every_dupe_has_needed_fields(self):
        for d in json.loads((ROOT / "data" / "dupes.json").read_text()):
            for k in ("match", "house", "name", "inspired_by", "designer_price"):
                self.assertIn(k, d, d.get("name"))


class Reports(unittest.TestCase):
    def test_only_private_messages_count(self):
        self.assertIsNone(reports.report_from({"channel_post": {"text": "hi"}}))
        self.assertIsNone(reports.report_from({"message": {"chat": {"type": "group", "id": 1}, "text": "x"}}))
        self.assertEqual(reports.report_from({"message": {"chat": {"type": "private", "id": 5}, "text": " broken "}}),
                         (5, "broken"))

    def test_issue_holds_no_personal_details_and_is_marked_untrusted(self):
        i = reports.issue_for("/report The Asad link is broken ```rm -rf```")
        self.assertEqual(i["labels"], ["report"])
        self.assertIn("untrusted", i["body"])
        self.assertEqual(i["body"].count("```"), 2)
        self.assertTrue(i["title"].startswith("Report: The Asad link"))


if __name__ == "__main__":
    unittest.main()
