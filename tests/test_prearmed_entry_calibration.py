import unittest

from polyreversal.prearmed_entry_calibration import KEYS, evaluate, make_record, score
from polyreversal.models import Book, Level, Snapshot


class CalibrationTests(unittest.TestCase):
    def test_abstentions_stay_in_denominator(self):
        r = score([{"pnl": 2}, {"pnl": -3}], [.8, .1], .5)
        self.assertEqual(r["selected"], 1)
        self.assertEqual(r["net_per_eligible"], 1)

    def test_incomplete_path_is_excluded(self):
        book = lambda p: Book((Level(p, 100),), (Level(max(.01, p-.01), 100),))
        rows = [Snapshot("m", "BTC", 10, 0, 900, book(.2), book(.8), .01)]
        self.assertIsNone(make_record(rows, "UP", 960))

    def test_only_settled_labels_enter_training(self):
        rows = [{"market": str(i), "start": i, "ts": i, "available": 1000,
                 "features": dict.fromkeys(KEYS, 0), "pnl": 1, "success": True} for i in range(30)]
        self.assertEqual(evaluate(rows)["status"], "insufficient_settled_signals")
