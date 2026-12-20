import unittest
from dataclasses import replace

from polyreversal.experimental_prearmed_risk import ExperimentalPrearmedRisk, worst_case_loss, within_daily_budget
from polyreversal.simulator import Config, Position
from test_risk_budget_simulator import rows


class ExperimentalRiskTests(unittest.TestCase):
    def test_daily_loss_and_overnight_cap(self):
        self.assertTrue(within_daily_budget(2, -.5, .5, 1))
        self.assertFalse(within_daily_budget(2, -.5, .5, 1.01))
        self.assertFalse(within_daily_budget(2, 5, 1.5, .6))
        self.assertFalse(within_daily_budget(2, -2, 0, .01))
        with self.assertRaises(ValueError):
            within_daily_budget(2, 0, -1, 0)

    def test_pending_and_partial_exposure(self):
        p = Position("a", "BTC", "UP", 900, entry_budget=1.5)
        self.assertEqual(worst_case_loss(p), 1.5)
        p.qty = p.original_qty = 5
        p.cost = 1.5
        p.hedged = 2
        p.hedge_cost = 1.8
        self.assertAlmostEqual(worst_case_loss(p), 1.3)
        p.proceeds = .3
        self.assertAlmostEqual(worst_case_loss(p), 1)

    def test_concurrent_orders_are_charged_before_fills(self):
        cfg = replace(Config(), daily_loss=2, daily_loss_fraction=1)
        result = ExperimentalPrearmedRisk(cfg).run(rows(), {"a": "UP", "b": "UP"},
                                                    as_of=1000, audit=True)
        events = result["execution_audit"]
        self.assertTrue(any(e["event"] == "entry_requested" for e in events))
        self.assertTrue(any(e.get("reason") == "daily_worst_case_exposure" for e in events))
        self.assertTrue(all(e["proposed_loss"] + e["other_exposure"] >
                            min(cfg.daily_loss, 25) + e["daily_realized"]
                            for e in events if e.get("reason") == "daily_worst_case_exposure"))
        self.assertGreaterEqual(result["cash"], 0)

    def test_attribution_and_resume_are_reproducible(self):
        sim = ExperimentalPrearmedRisk()
        data = rows()
        outcomes = {"a": "UP", "b": "UP"}
        whole = sim.run(data, outcomes, as_of=1000)
        first = sim.run([s for s in data if s.ts <= 12], outcomes, as_of=12, save_checkpoint=True)
        resumed = sim.run([s for s in data if s.ts > 12], outcomes, as_of=1000,
                          checkpoint=first["checkpoint"], audit=True)
        self.assertAlmostEqual(whole["ending"], resumed["ending"])
        self.assertEqual(whole["trades"], resumed["trades"])
        self.assertTrue(any(e.get("reason") for e in resumed["execution_audit"]
                            if e["event"] == "rejected"))
