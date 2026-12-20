import unittest
from dataclasses import replace

from polyreversal.prearmed_budget_simulator import PrearmedBudgetSimulator
from polyreversal.prearmed_sell_stop import PrearmedSellStop
from polyreversal.simulator import Config
from polyreversal.models import Book, Level, Snapshot


class SellStopTests(unittest.TestCase):
    def test_candidate_matches_predeclared_configuration(self):
        config = Config(controller="drawdown")
        candidate = PrearmedSellStop(config)
        expected = PrearmedBudgetSimulator(replace(config, exit_policy="sell",
                                                   stop_bid=.10, max_wait=180))
        self.assertEqual(candidate.c, expected.c)
        self.assertTrue(candidate.guard)
        self.assertTrue(candidate.prearm)
        self.assertEqual(config.exit_policy, "hold")

    def test_forward_registration(self):
        from polyreversal.prearmed_sell_stop_forward import CANDIDATES
        self.assertIs(CANDIDATES["prearmed_sell_stop"][0], PrearmedSellStop)

    def test_replay_matches_declared_stop(self):
        def book(ask, bid):
            return Book((Level(ask, 100),), (Level(bid, 100),))
        rows = [Snapshot("m", "BTC", t, 0, 900, book(a, b), book(.8, .79), .01)
                for t,a,b in [(10,.2,.19), (12,.2,.19), (20,.09,.08), (22,.09,.08)]]
        config = Config(controller="drawdown")
        expected = PrearmedBudgetSimulator(replace(config, exit_policy="sell",
                                                    stop_bid=.10, max_wait=180))
        args = dict(as_of=1000, resolution_times={"m": 960})
        result = PrearmedSellStop(config).run(rows, {"m": "DOWN"}, **args)
        self.assertEqual(result, expected.run(rows, {"m": "DOWN"}, **args))
        self.assertEqual(result["trade_details"][0]["reason"], "risk_exit")
