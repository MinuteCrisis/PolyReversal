import unittest
from dataclasses import replace

from polyreversal.hedge_diagnostic import diagnose
from polyreversal.models import Book, Level
from polyreversal.research import demo
from polyreversal.simulator import Config


class HedgeDiagnosticTests(unittest.TestCase):
    def setUp(self):
        rows, _ = demo()
        self.s = rows[0]
        self.trade = {"side": "UP", "first_leg_shares": 10, "first_leg_cost": 2,
                      "timeline": [{"ts": self.s.ts, "state": "WAITING_FOR_REVERSAL"}]}

    def test_quote_then_price_moves_before_latency(self):
        def snap(ts, price):
            return replace(self.s, ts=ts, down=Book((Level(price, 20),)))
        r = diagnose(self.trade, [snap(self.s.ts, .5), snap(self.s.ts+2, .7)], Config())
        self.assertEqual(r["status"], "quote_without_full_fill")
        self.assertEqual(r["price_moved_or_no_depth"], 1)

    def test_quote_with_executable_depth(self):
        book = Book((Level(.5, 20),))
        rows = [replace(self.s, ts=self.s.ts+i, down=book) for i in (0, 2)]
        r = diagnose(self.trade, rows, Config())
        self.assertEqual(r["status"], "full_fill_observed")
        self.assertEqual(r["full_fill_candidates"], 1)
