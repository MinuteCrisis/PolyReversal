import unittest

from polyreversal.models import Book, Level, Snapshot, fill_fee
from polyreversal.shadow_fill_audit import check_fill


class FillAuditTests(unittest.TestCase):
    def setUp(self):
        self.book = Book((Level(.2, 10),), (Level(.18, 8),))
        self.snapshot = Snapshot("m", "BTC", 10, 0, 900, self.book, self.book, .05)
        self.fill = {"side": "UP", "action": "buy", "levels": [[.2, 5]],
                     "quantity": 5, "notional": 1, "fee": fill_fee([(.2, 5)], .05)}

    def test_valid_and_missing_depth(self):
        self.assertEqual(check_fill(self.fill, self.snapshot), [])
        self.fill["levels"] = [[.2, 11]]
        self.assertIn("unavailable_depth", check_fill(self.fill, self.snapshot))

    def test_fee_and_sell_book(self):
        self.fill["fee"] = 0
        self.assertIn("fee", check_fill(self.fill, self.snapshot))
        self.fill["action"] = "sell"
        self.assertIn("unavailable_depth", check_fill(self.fill, self.snapshot))
