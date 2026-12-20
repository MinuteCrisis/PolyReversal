import unittest
from dataclasses import replace

from polyreversal.adverse_stress import scenarios
from polyreversal.research import demo
from polyreversal.simulator import Config, Simulator


class AdverseTests(unittest.TestCase):
    def test_penalty_preserves_signal_and_respects_limit(self):
        rows, outcomes = demo()
        base = Simulator().run(rows, outcomes, audit=True)
        penalized = Simulator(replace(Config(), execution_slippage=.02)).run(rows, outcomes, audit=True)
        requests = lambda r: [(e["market"], e["ts"]) for e in r["execution_audit"]
                              if e["event"] == "entry_requested"]
        self.assertTrue(requests(base))
        self.assertEqual(requests(base), requests(penalized))
        for t in penalized["trade_details"]:
            for f in t["fills"]:
                self.assertTrue(all(0 < price < 1 for price, _ in f["levels"]))

    def test_scenarios_include_assumptions(self):
        rows, outcomes = demo()
        result = scenarios(rows, outcomes, {}, max(s.end for s in rows)+100)
        self.assertEqual(result["severe"]["depth_fraction"], .25)
        self.assertEqual(result["adverse"]["price_penalty"], .01)
