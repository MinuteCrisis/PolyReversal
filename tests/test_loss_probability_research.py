import unittest
import numpy as np
from polyreversal.loss_probability_research import fit, predict, evaluate, metrics


def sample(i):
    return {"market": str(i), "start": i*900, "ts": i*900+10,
            "available": i*900+800, "pnl": -1 if i % 2 else 1,
            "features": {"entry_price": .1 if i % 2 else .2}}


class LossProbabilityResearchTests(unittest.TestCase):
    def test_predicts_loss_on_separable_data(self):
        rows = [sample(i) for i in range(50)]
        p = predict(fit(rows), rows)
        self.assertTrue(np.isfinite(p).all())
        self.assertGreater(p[1], p[0])

    def test_no_future_training_for_validation(self):
        rows = [sample(i) for i in range(50)]
        result = evaluate(rows)
        self.assertEqual(result["status"], "evaluated")
        self.assertEqual(result["train"], 30)
        self.assertEqual(result["test_take_all"]["eligible"], 10)
        self.assertEqual(evaluate(rows[:5])["status"], "insufficient_intervals")

    def test_skips_are_zero_pnl(self):
        result = metrics([sample(0), sample(1)], [0.1, 0.9], .5)
        self.assertEqual(result["net_pnl"], 1)
        self.assertEqual(result["net_per_eligible"], .5)
