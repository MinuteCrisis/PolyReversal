import unittest
from polyreversal.historical_metrics import summarize


class HistoricalMetricsTests(unittest.TestCase):
    def test_calendar_and_accounting(self):
        trades = [{"coin": "BTC", "pnl": p, "completed_pair": p > 0,
                   "timeline": [{"state": "COMPLETED", "ts": t}], "fills": [{"fee": .1}]}
                  for t,p in [(100, 2), (86410, -1)]]
        result = {"starting": 25, "ending": 26, "cash": 26,
                  "checkpoint": {"trades": trades, "equity": [(100,27),(86410,26)]}}
        m = summarize(result, 0, 259200)
        self.assertEqual(m["covered_days"], 3)
        self.assertEqual(m["zero_trade_days"], 1)
        self.assertEqual(m["realized_net_pnl"], 1)
        self.assertEqual(m["max_cost_basis_drawdown"], 1)
        self.assertEqual(m["profit_factor"], 2)
        self.assertAlmostEqual(m["closed_trade_fees"], .2)
        self.assertIsNone(m["daily_mean_bootstrap_95"])

    def test_coverage_rejects_missing_trade_day(self):
        result = {"starting": 25, "ending": 26, "cash": 26, "checkpoint": {
            "trades": [{"coin": "BTC", "pnl": 1, "timeline": [{"state": "COMPLETED", "ts": 100}]}]}}
        with self.assertRaises(ValueError):
            summarize(result, 0, 86400, coverage_days=[])
