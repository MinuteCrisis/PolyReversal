import unittest

from polyreversal.market_rank_study import allowed
from polyreversal.models import Book, Level, Snapshot
from polyreversal.simulator import Config


def snapshot(market, ts, entry, hedge):
    return Snapshot(market, "BTC", ts, 0, 900, Book((Level(entry, 20),)),
                    Book((Level(hedge, 20),)), .01)


class MarketRankTests(unittest.TestCase):
    def test_future_quote_cannot_change_past_decision(self):
        a = snapshot("a", 10, .2, .7)
        b = snapshot("b", 10, .2, .8)
        future = snapshot("b", 11, .2, .3)
        before = allowed([a, b], Config(), 1)
        after = allowed([a, b, future], Config(), 1)
        self.assertEqual(before, {("a", 10, "UP")})
        self.assertEqual({d for d in after if d[1] == 10}, before)
        self.assertIn(("b", 11, "UP"), after)

    def test_stale_candidate_expires(self):
        rows = [snapshot("a", 10, .2, .7), snapshot("b", 20, .2, .8)]
        self.assertIn(("b", 20, "UP"), allowed(rows, Config(), 1, max_age=5))
