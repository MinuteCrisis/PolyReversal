import unittest

from polyreversal.hedge_latency_study import ReactiveHedgeSimulator
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.simulator import Config
from polyreversal.models import Book, Level, Snapshot


class HedgeLatencyStudyTests(unittest.TestCase):
    def test_reactive_variant_does_not_change_standing_default(self):
        self.assertFalse(ReactiveHedgeSimulator(Config()).prearm)
        self.assertTrue(PrearmedHedgeSimulator(Config()).prearm)

    def test_short_quote_crossing_can_miss_reactive_order(self):
        def book(price):
            return Book((Level(price, 100),), (Level(max(.01, price-.01), 100),))
        rows = [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
                for t, a, b in [(10, .2, .8), (12, .2, .8),
                                (140, .34, .66), (142, .2, .8)]]
        args = dict(as_of=1000, resolution_times={"m": 960})
        standing = PrearmedHedgeSimulator(Config()).run(rows, {"m": "DOWN"}, **args)
        reactive = ReactiveHedgeSimulator(Config()).run(rows, {"m": "DOWN"}, **args)
        self.assertTrue(standing["trade_details"][0]["completed_pair"])
        self.assertFalse(reactive["trade_details"][0]["completed_pair"])
