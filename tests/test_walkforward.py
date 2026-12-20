import unittest
from polyreversal.walkforward import evaluate


class WalkforwardTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(evaluate([], {}, {})["status"], "insufficient_intervals")

    def test_invalid_settings(self):
        with self.assertRaises(ValueError):
            evaluate([], {}, {}, fold_intervals=0)
from polyreversal.research import demo

class WalkforwardFunctionalTests(unittest.TestCase):
    def test_future_labels_do_not_change_first_selection(self):
        rows, outcomes = demo()
        times = {s.market: s.end+60 for s in rows}
        starts = sorted({s.start for s in rows})
        result = evaluate(rows, outcomes, times, fold_intervals=1, lookback=2, min_trades=1)
        self.assertEqual(result["status"], "evaluated")
        cutoff = starts[2]
        changed = {m: ("DOWN" if v == "UP" else "UP") if times[m] > cutoff else v
                   for m,v in outcomes.items()}
        other = evaluate(rows, changed, times, fold_intervals=1, lookback=2, min_trades=1)
        self.assertEqual(result["folds"][0]["selected"], other["folds"][0]["selected"])
        self.assertEqual(result["folds"][0]["training_scores"], other["folds"][0]["training_scores"])
