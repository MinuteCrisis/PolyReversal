import unittest
from polyreversal.models import Book, Level, Snapshot
from polyreversal.simulator import Simulator, Config, Position
from polyreversal.risk_budget_simulator import BudgetSimulator, worst_case_loss


def book(price):
    return Book((Level(price, 100),), (Level(max(.01, price-.01), 100),))


def rows():
    result = []
    for ts, up, down in [(10, .2, .8), (12, .2, .8), (20, .8, .2),
                          (22, .8, .2), (400, .8, .2)]:
        for market in ("a", "b"):
            result.append(Snapshot(market, "BTC", ts, 0, 900, book(up), book(down), .01))
    return result


class BudgetSimulatorTests(unittest.TestCase):
    def test_worst_case_accounts_for_hedges_and_sales(self):
        p = Position("a", "BTC", "UP", 900, entry_budget=2)
        self.assertEqual(worst_case_loss(p), 2)
        p.original_qty = p.qty = 10
        p.cost = 2
        self.assertEqual(worst_case_loss(p), 2)
        p.hedged = 10
        p.hedge_cost = 6
        self.assertEqual(worst_case_loss(p), 0)
        p.hedged = 0
        p.hedge_cost = 0
        p.proceeds = 1.5
        self.assertEqual(worst_case_loss(p), .5)

    def test_unguarded_parity(self):
        simulator = BudgetSimulator(Config())
        simulator.guard = False
        kwargs = dict(as_of=1000, resolution_times={"a": 960, "b": 960}, audit=True)
        expected = Simulator(Config()).run(rows(), {"a": "UP", "b": "UP"}, **kwargs)
        actual = simulator.run(rows(), {"a": "UP", "b": "UP"}, **kwargs)
        self.assertEqual(actual, expected)

    def test_guard_blocks_concurrent_exposure(self):
        result = BudgetSimulator().run(rows(), {"a": "UP", "b": "UP"},
                                       as_of=1000, audit=True)
        events = [e["event"] for e in result["execution_audit"]]
        self.assertTrue(any(e.startswith("daily_exposure_blocked") for e in events))
