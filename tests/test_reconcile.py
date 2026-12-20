import unittest
from polyreversal.reconcile import reconcile


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.model = {
            "starting": 25, "cash": 23, "ending": 25, "net_profit": 0,
            "trade_details": [],
            "open_positions": [{"market": "m", "cost": 2.5, "hedge_cost": 0,
                                "proceeds": 0.5, "qty": 4, "original_qty": 5,
                                "hedged": 0}],
        }

    def test_partial_exit_and_cash(self):
        self.assertEqual(reconcile(self.model)["status"], "passed")

    def test_detects_corruption(self):
        self.model["cash"] += 1
        self.assertEqual(reconcile(self.model)["status"], "failed")

    def test_fill_fees_and_legacy(self):
        self.model["trade_details"] = [
            {"market": "closed", "pnl": 0, "first_leg_cost": 1.01,
             "hedge_cost": 0, "fills": [{"leg": "entry", "notional": 1, "fee": 0.01}]},
            {"market": "legacy", "pnl": 0},
        ]
        result = reconcile(self.model)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["closed_trades_without_fill_details"], 1)
        self.model["trade_details"][0]["fills"][0]["fee"] = 0
        self.assertEqual(reconcile(self.model)["status"], "failed")
