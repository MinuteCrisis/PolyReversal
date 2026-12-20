import unittest

from polyreversal.passage_calibration import evaluate


class PassageCalibrationTests(unittest.TestCase):
    def test_unavailable_labels_do_not_train(self):
        rows = [{"market": str(i), "ts": i, "available": 100,
                 "features": {"first_passage_probability": .8}, "success": True}
                for i in range(5)]
        self.assertEqual(evaluate(rows, prior=1)["evaluated"], 0)

    def test_first_per_market_and_scoring(self):
        rows = [{"market": str(i), "ts": i*10, "available": i*10+1,
                 "features": {"first_passage_probability": .8}, "success": True}
                for i in range(4)]
        result = evaluate(rows+[dict(rows[0], ts=2)], prior=1)
        self.assertEqual(result["markets"], 4)
        self.assertEqual(result["evaluated"], 3)
        self.assertAlmostEqual(result["calibrated_brier"], 0)
