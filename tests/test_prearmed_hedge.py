import unittest
from polyreversal.models import Book, Level, Snapshot
from polyreversal.adaptive_hedge_simulator import AdaptiveHedgeSimulator
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator


class PrearmedTests(unittest.TestCase):
    def test_short_crossing_can_fill_prearmed_limit(self):
        def book(p):
            return Book((Level(p, 100),), (Level(max(.01,p-.01), 100),))
        rows = [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
                for t,a,b in [(10,.2,.8),(12,.2,.8),(140,.34,.66),(142,.2,.8)]]
        args = dict(as_of=1000, resolution_times={"m":960}, audit=True)
        delayed = AdaptiveHedgeSimulator().run(rows, {"m":"DOWN"}, **args)
        armed = PrearmedHedgeSimulator().run(rows, {"m":"DOWN"}, **args)
        self.assertFalse(delayed["trade_details"][0]["completed_pair"])
        self.assertTrue(armed["trade_details"][0]["completed_pair"])
