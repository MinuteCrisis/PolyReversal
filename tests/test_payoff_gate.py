import json
import unittest

from polyreversal import payoff_gate_study as payoff
from polyreversal.payoff_walkforward import splits


def row(i, pnl=1):
    return {"market": str(i), "coin": "BTC", "start": i*100, "ts": i*100+1,
            "available": i*100+90, "pnl": pnl,
            "features": {"hedge_gap": .2, "remaining": .8}}


class PayoffTests(unittest.TestCase):
    def test_shrinkage_and_serialization(self):
        model = payoff.fit([row(1, 2)])
        self.assertLess(payoff.predict(model, row(2)), 2)
        self.assertEqual(payoff.predict(json.loads(json.dumps(model)), row(2)), payoff.predict(model, row(2)))

    def test_abstain_when_validation_loses(self):
        model = payoff.fit([row(1, 2)])
        self.assertIsNone(payoff.choose_threshold(model, [row(2, -5)]))
        self.assertFalse(payoff.selected(row(3), 100, None))

    def test_walkforward_purges_unavailable_labels(self):
        rows = [row(i) for i in range(24)]
        rows[0]["available"] = 10000
        folds = list(splits(rows))
        self.assertGreater(len(folds), 1)
        for a, b, train, valid, test in folds:
            self.assertTrue(all(r["available"] <= a and r["start"] < a for r in train))
            self.assertTrue(all(r["available"] <= b and a <= r["start"] < b for r in valid))
            self.assertTrue(all(r["start"] >= b for r in test))
