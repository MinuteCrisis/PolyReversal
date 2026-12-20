import unittest
from polyreversal.maker_markout import markouts
from polyreversal.models import Snapshot, Book, Level


class MarkoutTests(unittest.TestCase):
    def setUp(self):
        book = Book((Level(.45, 10),), (Level(.42, 10),))
        self.snapshot = Snapshot("m", "BTC", 130, 0, 900, book, book, .05)
        self.order = {"id": "o", "market": "m", "asset_id": "a", "side": "BUY"}
        self.result = {"order_id": "o", "fills": [{"print_id": "p", "size": "2",
                       "price": ".4", "received_ms": 100000}]}

    def test_executable_bid_and_fee(self):
        r = markouts([self.order], [self.result], lambda *args: (self.snapshot, "UP"), [30])
        h = r["horizons_seconds"]["30"]
        self.assertEqual(h["covered_fills"], 1)
        self.assertAlmostEqual(h["net_markout"], .04-2*.05*.42*.58)

    def test_missing_and_insufficient_not_counted(self):
        h = markouts([self.order], [self.result], lambda *args: None, [30])["horizons_seconds"]["30"]
        self.assertEqual(h["missing_book"], 1)
        big = {**self.result, "fills": [{**self.result["fills"][0], "size": "100"}]}
        h = markouts([self.order], [big], lambda *args: (self.snapshot, "UP"), [30])["horizons_seconds"]["30"]
        self.assertEqual(h["insufficient_depth"], 1)
        self.assertIsNone(h["net_per_covered_share"])

    def test_short_uses_ask(self):
        h = markouts([{**self.order, "side": "SELL"}], [self.result],
                     lambda *args: (self.snapshot, "DOWN"), [30])["horizons_seconds"]["30"]
        self.assertAlmostEqual(h["net_markout"], -.1-2*.05*.45*.55)
