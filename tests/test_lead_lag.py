import math
import unittest
from polyreversal.lead_lag import Graph


class LeadLagTests(unittest.TestCase):
    def test_future_ticks_do_not_change_features(self):
        ticks = [(c, t, 100*math.exp(.001*math.sin(t/31 + offset)))
                 for t in range(10000) for c,offset in (("BTC", 0), ("ETH", .4))]
        earlier = Graph(ticks)
        changed = Graph(ticks + [("ETH", 10001, 900), ("BTC", 10002, 2)])
        self.assertEqual(earlier.features("ETH", 9999, True),
                         changed.features("ETH", 9999, True))

    def test_missing_prices_are_neutral(self):
        graph = Graph([("BTC", 1, 100)])
        self.assertEqual(graph.features("ETH", 900, True), [0, 0, 0])
