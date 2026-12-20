import unittest
from polyreversal.entry_stopping import evaluate, fit, stages


def node(market, seconds, pnl):
    return {"market": market, "start": 0, "ts": seconds, "available": 1000,
            "pnl": pnl, "features": {"entry_price": .2, "hedge_gap": .1,
                                     "hedge_momentum": 0}}


class EntryStoppingTests(unittest.TestCase):
    def test_wait_when_later_entry_is_better(self):
        rows = [node(str(i), t, p) for i in range(5) for t,p in ((1,-1),(61,2))]
        model = fit(rows, prior=1)
        result = evaluate([node("new", 1, -1), node("new", 61, 2)], model)
        self.assertEqual(result["baseline_pnl"], -1)
        self.assertEqual(result["policy_pnl"], 2)
        self.assertEqual(result["entries"], 1)

    def test_first_observation_per_stage(self):
        result = stages([node("m", 2, 2), node("m", 1, -1)])
        self.assertEqual(result["m"][0]["pnl"], -1)

    def test_invalid_settings(self):
        with self.assertRaises(ValueError):
            stages([], 0)
        with self.assertRaises(ValueError):
            fit([], prior=0)
