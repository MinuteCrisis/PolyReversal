import unittest

from polyreversal.sizing_audit import inspect


class SizingAuditTests(unittest.TestCase):
    def test_limits_and_missing_evidence(self):
        trade = {"market": "m", "entry_equity": 30, "initial_budget_limit": 2.4,
                 "exposure_limit": 6, "first_leg_cost": 2, "hedge_cost": 3}
        self.assertEqual(inspect([trade], [])["errors"], [])
        trade["hedge_cost"] = 5
        self.assertEqual(inspect([trade], [])["errors"][0]["reason"], "exposure_limit_exceeded")
        self.assertEqual(inspect([{"market": "legacy"}], [])["unverifiable"], 1)
        trade["hedge_cost"] = 3
        trade["exposure_limit"] = 10
        self.assertEqual(inspect([trade], [])["errors"][0]["reason"], "limits_exceed_equity_policy")
