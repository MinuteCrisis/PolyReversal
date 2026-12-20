import unittest
from polyreversal.risk_metrics import utilization, ruin_bootstrap, daily_series, paper_risk


class RiskMetricsTests(unittest.TestCase):
    def test_paper_report(self):
        report = {"started": 0, "updated": 100, "models": {"baseline": {
            "starting": 25, "trade_details": [{"pnl": -2, "first_leg_cost": 2,
                "timeline": [{"state": "WAITING_FOR_REVERSAL", "ts": 10},
                             {"state": "COMPLETED", "ts": 60}]}],
            "open_positions": [{"original_qty": 5, "qty": 5, "cost": 1,
                                "hedge_cost": 0, "opened": 80}]}}}
        r = paper_risk(report)
        self.assertEqual(r["calendar_daily_pnl"], [-2])
        self.assertAlmostEqual(r["utilization"]["average_capital"], 1.2)
        self.assertEqual(r["ruin"]["status"], "insufficient_days")

    def test_overlap(self):
        r = utilization([(0, 10, 5), (5, 15, 10)], 0, 20)
        self.assertEqual(r["average_capital"], 7.5)
        self.assertEqual(r["peak_capital"], 15)

    def test_empty_days(self):
        self.assertEqual(daily_series([(1, 2)], 0, 86401), [2, 0])
        self.assertEqual(ruin_bootstrap([1])["status"], "insufficient_days")

    def test_ruin_deterministic(self):
        self.assertEqual(ruin_bootstrap([-5]*5, days=5, simulations=10)["estimated_probability"], 1)
        self.assertEqual(ruin_bootstrap([1]*5, simulations=10)["estimated_probability"], 0)
