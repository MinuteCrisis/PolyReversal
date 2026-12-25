import sqlite3
import unittest
from contextlib import closing

from polyreversal.trade_outcome_audit import (
    audit_trade, censoring_tipping_point, compare_execution, render_summary, window_coverage,
)


class TradeOutcomeAuditTests(unittest.TestCase):
    def setUp(self):
        self.trade = {"market": "m", "side": "UP", "reason": "settlement", "pnl": -1.01,
                      "fills": [{"action": "buy", "side": "UP", "quantity": 5,
                                 "notional": 1., "fee": .01}]}

    def test_unhedged_loss_reconciles_after_fees(self):
        result = audit_trade(self.trade, "DOWN", [])
        self.assertEqual(result["cause"], "unhedged_exposure_lost")
        self.assertAlmostEqual(result["reconstructed_pnl"], -1.01)

    def test_missing_outcome_does_not_infer_loss(self):
        result = audit_trade(self.trade, None, [])
        self.assertEqual(result["cause"], "missing_fill_or_settlement_evidence")

    def test_pair_pays_for_matched_shares(self):
        self.trade["reason"] = "pair"
        self.trade["pnl"] = .96
        self.trade["fills"].append({"action": "buy", "side": "DOWN", "quantity": 5,
                                    "notional": 3., "fee": .03})
        result = audit_trade(self.trade, None, [])
        self.assertEqual(result["cause"], "paired_payout_above_cost")
        self.assertAlmostEqual(result["reconstructed_pnl"], .96)
        self.assertEqual(result["unpaired_shares"], 0)

    def test_wall_clock_completion_does_not_imply_capture(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE snapshots(ts REAL)")
            db.executemany("INSERT INTO snapshots VALUES (?)", ((101,), (102,), (170,), (100000,)))
            window = window_coverage(db, 100., 100000.)["1"]
        self.assertTrue(window["elapsed"])
        self.assertEqual(window["elapsed_full_minutes"], 1440)
        self.assertEqual(window["minutes_with_any_snapshot"], 2)
        self.assertEqual(window["minutes_without_snapshots"], 1438)

    def test_conservative_no_fill_is_separate_from_cheaper_execution(self):
        signal = {"base": {"baseline": {"trades": [{}], "net_pnl": -1.}},
                  "conservative": {"baseline": {"trades": [], "net_pnl": 0.}}}
        self.assertEqual(list(compare_execution(signal)), [("baseline", "base_only_closed", -1., 0.)])
        self.assertAlmostEqual(censoring_tipping_point(2.40, 12), -.20)

    def test_summary_keeps_paper_losses_and_diagnostic_counts(self):
        report = {"paper_watermark": 0., "paper_trades": [{
            "model": "baseline", "coin": "ETH", "side": "DOWN", "pnl": -1.01,
            "cause": "unhedged_exposure_lost"}],
            "diagnostic_signal_counts": {"evaluated": 5, "censored": 2, "pending": 1},
            "diagnostic_scenarios_by_utc_day": {}}
        rendered = render_summary(report)
        self.assertIn("Baseline · ETH DOWN | -1.0100 | unhedged exposure lost", rendered)
        self.assertIn("5 evaluated, 2 excluded for data gaps, 1 pending", rendered)
