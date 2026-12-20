import unittest
from polyreversal.hedge_policy import configs, evaluate


class HedgePolicyTests(unittest.TestCase):
    def test_future_outcome_does_not_affect_earlier_choice(self):
        names = configs()
        def row(m, t, a, best):
            return {"market": m, "coin": "BTC", "ts": t, "available": a,
                    "pnl": {k: 10 if k == best else 0 for k in names}}
        rows = [row("a", 1, 10, "target95"), row("b", 2, 11, "target95"),
                row("c", 12, 20, "target95")]
        r = evaluate(rows, prior=1)
        self.assertEqual(r["choices"], {"base": 2, "target95": 1})

    def test_empty_and_invalid_prior(self):
        self.assertEqual(evaluate([])["signals"], 0)
        with self.assertRaises(ValueError):
            evaluate([], 0)
