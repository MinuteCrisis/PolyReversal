import unittest

from polyreversal.path_shape_study import BOOK, SHAPE, evaluate, predict


class PathShapeTests(unittest.TestCase):
    def test_probability_and_cutoff(self):
        self.assertTrue(set(BOOK) < set(SHAPE))
        model = {"schema": ["x"], "means": [0], "scales": [1], "weights": [1], "bias": 0}
        self.assertEqual(predict(model, {"features": {"x": 0}}), .5)
        rows = [{"market": str(i), "start": i, "ts": i, "available": 100,
                 "success": bool(i % 2), "pnl": 1,
                 "features": dict.fromkeys(SHAPE, .5)} for i in range(10)]
        self.assertEqual(evaluate(rows)["status"], "insufficient_labels")
