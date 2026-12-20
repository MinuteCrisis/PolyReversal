import unittest
from dataclasses import replace

from polyreversal.opportunity_audit import audit_market, first_signal, summarize
from polyreversal.research import demo
from polyreversal.simulator import Config
from polyreversal.simulator import Simulator


class OpportunityAuditTests(unittest.TestCase):
    def setUp(self):
        rows, self.outcomes = demo()
        self.market = next(s.market for s in rows if first_signal(
            [x for x in rows if x.market == s.market], Config()) is not None)
        self.history = [s for s in rows if s.market == self.market]

    def test_censored_paths_never_count_as_zero_return(self):
        i = first_signal(self.history, Config())
        r = audit_market(self.history[i:i+1], self.outcomes[self.market], max_gap=1)
        self.assertEqual(r["status"], "incomplete_path")
        summary = summarize([r, {"status": "entry_unfilled", "filled": False, "pnl": 0}])
        self.assertEqual(summary["eligible_signals"], 1)
        self.assertEqual(summary["censored"], 1)
        self.assertEqual(summary["net_pnl_per_eligible_signal"], 0)

    def test_replay_reports_realized_or_unfilled_signal(self):
        r = audit_market(self.history, self.outcomes[self.market], max_gap=1000)
        self.assertIn("pnl", r)
        self.assertIn("filled", r)
        self.assertEqual(summarize([r])["eligible_signals"], 1)

    def test_unresolved_and_no_signal(self):
        self.assertEqual(audit_market(self.history, None, max_gap=1000)["status"], "unresolved")
        self.assertIsNone(audit_market(self.history, None, replace(Config(), entry=.001), 1000))

    def test_fill_details_reconcile_to_trade_cost(self):
        rows, outcomes = demo()
        result = Simulator().run(rows, outcomes)
        self.assertTrue(result["trade_details"])
        for trade in result["trade_details"]:
            entry = [f for f in trade["fills"] if f["leg"] == "entry"]
            hedge = [f for f in trade["fills"] if f["leg"] == "hedge"]
            self.assertTrue(entry)
            self.assertAlmostEqual(sum(f["notional"]+f["fee"] for f in entry),
                                   trade["first_leg_cost"])
            self.assertAlmostEqual(sum(f["notional"]+f["fee"] for f in hedge),
                                   trade["hedge_cost"])
