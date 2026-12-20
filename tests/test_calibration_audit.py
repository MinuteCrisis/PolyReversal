import unittest
from polyreversal.calibration_audit import audit
from polyreversal.sequential_research import FAMILIES


class CalibrationTests(unittest.TestCase):
    def artifact(self):
        keys = list(FAMILIES["passage"])
        return {"forward_start": 10, "frozen_at": 9, "threshold": .5,
                "model": {"schema": keys, "means": [0]*len(keys), "scales": [1]*len(keys),
                          "weights": [0]*len(keys), "bias": 0}}

    def test_pre_freeze_excluded(self):
        self.assertEqual(audit([{"start": 0, "ts": 1}], self.artifact())["status"], "no_forward_rows")

    def test_market_weighting(self):
        row = {"market": "a", "start": 10, "ts": 11, "success": True, "pnl": 1,
               "features": dict.fromkeys(FAMILIES["passage"], 0)}
        other = {**row, "market": "b", "success": False, "pnl": -1}
        result = audit([row, row, other], self.artifact())
        self.assertAlmostEqual(result["market_weighted_brier"], .25)
        self.assertAlmostEqual(result["market_weighted_ece"], 0)

    def test_invalid_boundary(self):
        with self.assertRaises(ValueError):
            audit([], {**self.artifact(), "forward_start": 8})
