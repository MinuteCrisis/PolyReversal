import unittest
from polyreversal.loss_risk_gate import evaluate, wilson_upper


def row(i, available, pnl):
    return {"market": str(i), "ts": i, "available": available, "pnl": pnl,
            "features": {"first_passage_probability": .1, "hedge_gap": .1,
                         "reference_available": 1}}


class LossRiskGateTests(unittest.TestCase):
    def test_no_future_outcomes(self):
        rows = [row(1, 10, 1), row(2, 11, 1), row(12, 13, -1)]
        result = evaluate(rows, minimum=2, max_loss=.7)
        self.assertEqual([d["take"] for d in result["decisions"]], [False, False, True])
        self.assertEqual(result["selected_losses"], 1)

    def test_losses_block_and_duplicates_do_not_count(self):
        rows = [row(1, 2, -1), row(1, 2, 10), row(3, 4, 1)]
        result = evaluate(rows, minimum=1, max_loss=.9)
        self.assertEqual(result["eligible"], 2)
        self.assertEqual(result["selected"], 0)

    def test_invalid_availability(self):
        with self.assertRaises(ValueError):
            evaluate([row(1, 1, 1)])
        self.assertEqual(wilson_upper(0, 0), 1)
