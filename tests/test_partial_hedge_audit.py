import unittest
from dataclasses import replace
from polyreversal.models import Book, Level, Snapshot
from polyreversal.partial_hedge_audit import inspect
from polyreversal.simulator import Config


class PartialHedgeTests(unittest.TestCase):
    def test_remaining_quantity_and_dynamic_target(self):
        book = Book((Level(.65, 6),))
        snap = Snapshot("m", "BTC", 100, 0, 900, book, book, 0)
        trade = {"side": "UP", "fills": [
            {"leg": "entry", "ts": 10, "quantity": 10, "notional": 2, "fee": 0},
            {"leg": "hedge", "ts": 50, "quantity": 4, "notional": 2, "fee": 0}]}
        r = inspect(trade, [snap], Config(), lambda elapsed: .9 if elapsed >= 60 else .8)
        self.assertEqual(r["remaining_quantity"], 6)
        self.assertEqual(r["full_remaining_depth"], 1)
        self.assertEqual(inspect(trade, [snap], Config())["quote_crossings"], 0)

    def test_legacy(self):
        self.assertEqual(inspect({}, [], Config())["status"], "missing_fill_details")
