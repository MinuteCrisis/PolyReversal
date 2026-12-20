import unittest

from polyreversal.prearmed_budget_simulator import PrearmedBudgetSimulator, worst_case_loss
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.simulator import Config, Position
from test_risk_budget_simulator import rows


class PrearmedBudgetTests(unittest.TestCase):
    def test_disabled_guard_matches_prearmed(self):
        sim = PrearmedBudgetSimulator()
        sim.guard = False
        kwargs = dict(as_of=1000, resolution_times={"a": 960, "b": 960}, audit=True)
        self.assertEqual(sim.run(rows(), {"a": "UP", "b": "UP"}, **kwargs),
                         PrearmedHedgeSimulator().run(rows(), {"a": "UP", "b": "UP"}, **kwargs))

    def test_guard_blocks_concurrent_exposure(self):
        result = PrearmedBudgetSimulator().run(rows(), {"a": "UP", "b": "UP"},
                                               as_of=1000, audit=True)
        self.assertTrue(any(e["event"].startswith("daily_exposure_blocked")
                            for e in result["execution_audit"]))

    def test_guaranteed_hedge_reduces_worst_loss(self):
        p = Position("a", "BTC", "UP", 900, original_qty=10, qty=10, cost=2,
                     hedged=5, hedge_cost=3)
        self.assertEqual(worst_case_loss(p), 0)
