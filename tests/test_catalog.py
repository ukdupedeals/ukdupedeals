"""The search box should list every dupe our shops sell, and nothing else."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bot"))
import bot  # noqa: E402


def names(*rows):
    return [i[0] for i in bot.build_catalog([
        {"product_name": n, "merchant_name": s, "search_price": "20", "in_stock": "1",
         "aw_deep_link": "https://example.com/x"} for n, s in rows])]


class Catalog(unittest.TestCase):
    def test_dupe_brands_are_listed(self):
        for n in ("Sapil Berry Crush EDP 100ml", "Bujairami Sugar Rush 100ml EDP-S",
                  "Louis Cardin Credible Musk 100ml Eau De Parfum", "Maison Asrar Belgravia EDP 100ml"):
            self.assertEqual(names((n, "Any Shop")), [n])

    def test_specialist_shop_lists_unknown_perfume_houses(self):
        n = "Lail Maleki Eau de Parfum 100ml"
        self.assertEqual(names((n, "Opulensi Perfumes")), [n])
        self.assertEqual(names((n, "Any Shop")), [])

    def test_designer_bottles_and_clothes_stay_out(self):
        self.assertEqual(names(("Jacques Bogart One Man Show Eau De Toilette 100ml", "Opulensi Perfumes"),
                               ("Riseicon Leather Card Holder Wallet", "Opulensi Perfumes"),
                               ("Dior Sauvage Eau de Toilette 100ml", "Paco Perfumerias")), [])


if __name__ == "__main__":
    unittest.main()
