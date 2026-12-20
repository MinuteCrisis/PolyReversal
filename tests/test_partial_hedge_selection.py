import unittest

from polyreversal.models import Book, Level, Snapshot
from polyreversal.simulator import Config
from polyreversal.target_selection import partial_hedge_reward


def snapshot(ts, depth=2):
    return Snapshot("m", "BTC", ts, 0, 900, Book((Level(.2, 100),)),
                    Book((Level(.3, depth),)), .05)


class PartialHedgeTests(unittest.TestCase):
    def test_partial_fill_and_both_settlement_outcomes(self):
        history = [snapshot(t) for t in (0, 2, 4, 6, 8)]
        up = partial_hedge_reward(history, 0, "UP", 10, 2.08, .8, "UP", Config())
        down = partial_hedge_reward(history, 0, "UP", 10, 2.08, .8, "DOWN", Config())
        self.assertAlmostEqual(up, 10-2.08-(.6+.021))
        self.assertAlmostEqual(down, 2-2.08-(.6+.021))

    def test_execution_after_latency_and_limit(self):
        history = [snapshot(0), snapshot(2), Snapshot("m", "BTC", 4, 0, 900,
            Book((Level(.2, 100),)), Book((Level(.8, 100),)), .05)]
        self.assertAlmostEqual(partial_hedge_reward(history, 0, "UP", 10, 2.08,
                                                   .8, "DOWN", Config()), -2.08)
