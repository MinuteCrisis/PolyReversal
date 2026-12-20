import unittest
from polyreversal.hindsight_benchmark import evaluate


class HindsightBenchmarkTests(unittest.TestCase):
    def test_fixed_label_upper_bound(self):
        rows = [{"market": "a", "ts": 1, "pnl": 3},
                {"market": "a", "ts": 2, "pnl": 100},
                {"market": "b", "ts": 3, "pnl": -2}]
        result = evaluate(rows)
        self.assertEqual(result["markets"], 2)
        self.assertEqual(result["baseline_pnl"], 1)
        self.assertEqual(result["perfect_rejection_pnl"], 3)
        self.assertEqual(result["required_loss_dollar_rejection_if_all_winners_kept"], .5)

    def test_empty(self):
        self.assertIsNone(evaluate([])["perfect_rejection_per_observed_day"])
        with self.assertRaises(ValueError):
            evaluate([], -1)
