import unittest

from polyreversal.passage_return import evaluate


class PassageReturnTests(unittest.TestCase):
    def test_only_settled_labels_train(self):
        rows = [{"market": str(i), "ts": i, "available": 100, "pnl": 2,
                 "features": {"first_passage_probability": .5}} for i in range(5)]
        self.assertEqual(evaluate(rows, prior=1)["eligible"], 0)

    def test_abstention_in_denominator(self):
        rows = [{"market": str(i), "ts": i*10, "available": i*10+1, "pnl": -1,
                 "features": {"first_passage_probability": .5}} for i in range(4)]
        result = evaluate(rows, prior=1)
        self.assertEqual(result["eligible"], 3)
        self.assertEqual(result["selected"], 0)
        self.assertEqual(result["baseline_pnl"], -3)
