import unittest
from polyreversal.daily_risk_audit import audit


def trade(market, opened, closed, cost, pnl):
    return {"market": market, "first_leg_cost": cost, "pnl": pnl,
            "timeline": [{"state": "WAITING_FOR_REVERSAL", "ts": opened},
                         {"state": "COMPLETED", "ts": closed}]}


class DailyRiskAuditTests(unittest.TestCase):
    def test_concurrent_exposure_and_realized_loss(self):
        model = {"starting": 25, "trade_details": [
            trade("a", 1, 3, 1, -0.8),
            trade("b", 2, 5, 1, 0),
            trade("c", 4, 6, 0.5, 0)]}
        result = audit(model)
        self.assertEqual([x["market"] for x in result["entries"]], ["c"])
        self.assertAlmostEqual(result["entries"][0]["headroom"], 0.2)

    def test_daily_reset_and_open_exposure(self):
        model = {"starting": 25, "trade_details": [
            trade("a", 1, 2, 1, -1.8),
            trade("b", 86401, 86402, 1, 0)]}
        self.assertEqual(audit(model)["flagged_entries"], 0)

    def test_missing_timeline_and_invalid_limit(self):
        model = {"starting": 25, "trade_details": [{"market": "old"}]}
        self.assertEqual(audit(model)["missing_timelines"], 1)
        with self.assertRaises(ValueError):
            audit(model, 0)
