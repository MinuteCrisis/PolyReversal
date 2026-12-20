import unittest
from polyreversal.loss_postmortem import classify, exit_counterfactual


class LossPostmortemTests(unittest.TestCase):
    def test_sale_vs_settlement_uses_net_proceeds(self):
        trade = {"side": "UP", "fills": [{"action": "sell", "side": "UP",
                 "quantity": 5, "notional": 1, "fee": .02}]}
        self.assertAlmostEqual(exit_counterfactual(trade, "DOWN")["sale_minus_hold"], .98)
        self.assertAlmostEqual(exit_counterfactual(trade, "UP")["sale_minus_hold"], -4.02)
        self.assertIsNone(exit_counterfactual(trade, None))
        self.assertIsNone(exit_counterfactual({"side": "UP"}, "UP"))

    def test_evidence_routes(self):
        cases = {"missing_entry": "missing_entry_evidence",
                 "no_quote_crossing": "hedge_target_not_observed",
                 "quote_without_full_fill": "hedge_execution_risk",
                 "full_fill_observed": "possible_execution_or_policy_constraint"}
        for status, expected in cases.items():
            with self.subTest(status=status):
                cause, action = classify({}, {"status": status}, None)
                self.assertEqual(cause, expected)
                self.assertTrue(action)

    def test_completed_pair_requires_reconciliation(self):
        self.assertEqual(classify({"completed_pair": True}, {}, "UP")[0],
                         "nonprofitable_pair")
