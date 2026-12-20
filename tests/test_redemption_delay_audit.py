import unittest
from polyreversal.redemption_delay_audit import inspect


class RedemptionDelayTests(unittest.TestCase):
    def test_recycling_can_exceed_available_cash(self):
        trade = {"market": "m", "pnl": 1, "first_leg_cost": 4, "hedge_cost": 0,
                 "completed_pair": True, "timeline": [{"ts": 2, "state": "COMPLETED"}],
                 "fills": [{"ts": 1, "notional": 4, "fee": 0}]}
        pos = {"market": "n", "fills": [{"ts": 3, "notional": 4, "fee": 0}]}
        cp = {"trades": [trade], "positions": {"n": pos}}
        self.assertTrue(inspect(cp, 5, 0)["cash_feasible"])
        self.assertFalse(inspect(cp, 5, 60)["cash_feasible"])

    def test_missing_fills_cannot_pass(self):
        self.assertFalse(inspect({"trades": [{"market": "m"}]})["cash_feasible"])
