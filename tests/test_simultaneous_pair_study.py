import unittest

from polyreversal.models import Book, Level, Snapshot
from polyreversal.simultaneous_pair_study import replay


def snap(ts, up, down):
    return Snapshot("m", "BTC", ts, 0, 900, Book((Level(up, 10),)),
                    Book((Level(down, 10),)), .05)


class PairStudyTests(unittest.TestCase):
    def test_paired_fill_after_latency(self):
        row = replay([snap(0, .4, .5), snap(2, .4, .5)], "UP")
        self.assertEqual(row["status"], "paired")
        self.assertGreater(row["pnl"], 0)

    def test_single_leg_retains_outcome_risk(self):
        history = [snap(0, .4, .5), snap(2, .4, .6)]
        win, loss = replay(history, "UP"), replay(history, "DOWN")
        self.assertEqual(win["status"], "single_leg")
        self.assertAlmostEqual(win["pnl"]-loss["pnl"], 5)
        self.assertLess(loss["pnl"], 0)

    def test_fees_and_missing_execution(self):
        self.assertIsNone(replay([snap(0, .49, .49)], "UP"))
        self.assertEqual(replay([snap(0, .4, .5)], "UP")["status"], "censored")
