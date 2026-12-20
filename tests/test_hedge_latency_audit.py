import unittest

from polyreversal.hedge_latency_audit import inspect
from polyreversal.models import Book, Level, Snapshot
from polyreversal.simulator import Config


class HedgeLatencyTests(unittest.TestCase):
    def test_retained_missed_and_missing(self):
        trade = {"market": "m", "first_leg_cost": 1, "first_leg_shares": 5,
                 "timeline": [{"state": "WAITING_FOR_REVERSAL", "ts": 10}],
                 "fills": [{"leg": "entry", "ts": 10},
                           {"leg": "hedge", "ts": 20, "side": "DOWN", "quantity": 5}]}
        def snapshot(price):
            book = Book((Level(price, 10),))
            return Snapshot("m", "BTC", 22, 0, 900, book, book, .01)
        self.assertEqual(inspect(trade, lambda _: snapshot(.5), Config(), 2)[0]["status"], "retained")
        self.assertEqual(inspect(trade, lambda _: snapshot(.7), Config(), 2)[0]["status"], "missed")
        self.assertEqual(inspect(trade, lambda _: None, Config(), 2)[0]["status"], "missing_later_quote")
