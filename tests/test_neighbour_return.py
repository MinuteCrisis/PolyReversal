import unittest

from polyreversal.neighbour_return import KEYS, Neighbours, evaluate


def row(i, pnl=1):
    return {"market": str(i), "coin": "BTC", "start": i*900,
            "ts": i*900+10, "available": i*900+850, "pnl": pnl,
            "features": {key: float(i % 7)/10 for key in KEYS}}


class NeighbourReturnTests(unittest.TestCase):
    def test_positive_baseline_is_available_as_a_policy(self):
        result = evaluate([row(i) for i in range(100)])
        self.assertEqual(result["policy"]["mode"], "take_all")
        self.assertEqual(result["test"]["net_pnl"], result["test"]["baseline_pnl"])

    def test_unavailable_labels_are_excluded(self):
        rows = [row(i) for i in range(100)]
        for r in rows:
            r["available"] += 100*900
        self.assertEqual(evaluate(rows)["status"], "insufficient_settled_blocks")

    def test_training_only_scale_and_missing_features(self):
        model = Neighbours([row(i) for i in range(20)])
        mean, error, effective, distance = model.estimate(row(21), 10)
        self.assertAlmostEqual(mean, 1)
        self.assertAlmostEqual(error, 0)
        self.assertGreater(effective, 0)
        self.assertGreaterEqual(distance, 0)

    def test_invalid_first_signal_does_not_select_a_later_one(self):
        rows = [row(i) for i in range(100)]
        later = {**rows[0], "ts": 20}
        rows[0]["features"] = {}
        result = evaluate([*rows, later])
        self.assertEqual(result["quality"]["invalid_first_signals"], 1)
        self.assertEqual(result["quality"]["duplicate_market_rows"], 1)
