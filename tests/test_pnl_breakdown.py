import unittest

from polyreversal.pnl_breakdown import breakdown, hedge_economics


class BreakdownTests(unittest.TestCase):
    def test_wins_and_losses_reconcile(self):
        result = breakdown({"starting": 25, "ending": 24.5,
                            "trade_details": [{"pnl": 1}, {"pnl": -1.5}, {"pnl": 0}]})
        self.assertEqual(result["winning_trades"], 1)
        self.assertEqual(result["losing_trades"], 1)
        self.assertEqual(result["flat_trades"], 1)
        self.assertEqual(result["realized_pnl"], -0.5)
        self.assertAlmostEqual(result["profit_factor"], 2/3)
        self.assertEqual(result["unrealized_at_cost_difference"], 0)

    def test_no_losses_and_invalid_values(self):
        model = {"starting": 25, "ending": 25, "trade_details": []}
        self.assertIsNone(breakdown(model)["profit_factor"])
        model["trade_details"].append({"pnl": float("nan")})
        with self.assertRaises(ValueError):
            breakdown(model)

    def test_pair_break_even_uses_failed_exit_losses(self):
        result = hedge_economics([{"completed_pair": True, "pnl": 0.4},
                                  {"completed_pair": False, "pnl": -0.6},
                                  {"pnl": 1}])
        self.assertEqual(result["status"], "estimated")
        self.assertAlmostEqual(result["break_even_pair_rate"], 0.6)
        self.assertEqual(result["unclassified_trades"], 1)

    def test_missing_or_unprofitable_pair_class(self):
        self.assertIsNone(hedge_economics([])["break_even_pair_rate"])
        result = hedge_economics([{"completed_pair": True, "pnl": -0.2},
                                  {"completed_pair": False, "pnl": -1}])
        self.assertEqual(result["status"], "unreachable")
        self.assertGreater(result["break_even_pair_rate"], 1)
