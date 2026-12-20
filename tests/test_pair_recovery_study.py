import unittest

from polyreversal.models import Book, Level, Snapshot
from polyreversal.pair_recovery_study import recover, sell_value
from polyreversal.simultaneous_pair_study import replay


def snap(ts, up, down, bid=.35):
    return Snapshot("m", "BTC", ts, 0, 900,
                    Book((Level(up, 10),), (Level(bid, 10),)),
                    Book((Level(down, 10),), (Level(.4, 10),)), .05)


class PairRecoveryTests(unittest.TestCase):
    def test_sell_and_hedge_use_delayed_prices(self):
        history = [snap(0, .4, .5), snap(2, .4, .6), snap(4, .4, .5), snap(6, .4, .5)]
        row = replay(history, "DOWN")
        self.assertEqual(row["status"], "single_leg")
        self.assertEqual(recover(history, row, "DOWN", "hold")["action"], "settled")
        self.assertEqual(recover(history, row, "DOWN", "sell")["action"], "sold")
        self.assertEqual(recover(history, row, "DOWN", "hedge")["action"], "hedged")

    def test_missing_recovery_is_censored(self):
        history = [snap(0, .4, .5), snap(2, .4, .6)]
        row = replay(history, "DOWN")
        self.assertIsNone(recover(history, row, "DOWN", "sell")["pnl"])

    def test_failed_sell_does_not_assume_fill(self):
        history = [snap(0, .4, .5), snap(2, .4, .6), snap(4, .4, .5, .3)]
        row = replay(history, "DOWN")
        self.assertEqual(recover(history, row, "DOWN", "sell")["action"], "settled")

    def test_insufficient_sell_depth(self):
        self.assertIsNone(sell_value(snap(0, .4, .5).up, 20, .3, .05))

    def test_stale_initial_execution_is_censored(self):
        history = [snap(0, .4, .5), snap(50, .4, .6)]
        row = replay(history, "DOWN")
        self.assertEqual(recover(history, row, "DOWN", "hold")["action"], "censored")

    def test_recovery_depth_and_slippage_can_prevent_fill(self):
        history = [snap(0, .4, .5), snap(2, .4, .6), snap(4, .4, .5)]
        row = replay(history, "DOWN")
        self.assertEqual(recover(history, row, "DOWN", "sell", depth_fraction=.4)["action"], "settled")
        self.assertEqual(recover(history, row, "DOWN", "sell", slippage=.01)["action"], "settled")
