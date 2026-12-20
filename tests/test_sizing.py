import unittest
import json
from dataclasses import replace
from polyreversal.models import Snapshot
from polyreversal.simulator import Config, Simulator
from polyreversal.sizing import limits


def market(name, start, hedge):
    def book(p):
        return {"asks": [{"price": p, "size": 1000}], "bids": [{"price": p-.01, "size": 1000}]}
    prices = [(10,.2,.81), (12,.2,.81)]
    if hedge:
        prices += [(20,.8,.2), (22,.8,.2)]
    return [Snapshot.parse(dict(market=name, coin="BTC", start=start, end=start+900,
            ts=start+t, fee_rate=.01, up=book(up), down=book(down))) for t,up,down in prices]


class SizingTests(unittest.TestCase):
    def test_checkpoint_matches_continuous_replay(self):
        rows = market("a", 0, True) + market("b", 900, False)
        outcomes = {"a":"UP", "b":"DOWN"}
        times = {"a": 960, "b": 1860}
        sim = Simulator(replace(Config(), controller="drawdown"))
        expected = sim.run(rows, outcomes, as_of=2000, resolution_times=times)
        checkpoint = None
        previous = -1
        for cutoff in (10, 12, 20, 22, 950, 960, 1000, 1860, 2000):
            result = sim.run([s for s in rows if previous < s.ts <= cutoff], outcomes,
                             as_of=cutoff, resolution_times=times, checkpoint=checkpoint, save_checkpoint=True)
            checkpoint = json.loads(json.dumps(result.pop("checkpoint")))
            previous = cutoff
        for key in ("ending", "cash", "net_profit", "trades", "trade_details", "controller",
                    "hedge_completion_rate", "max_drawdown_settled"):
            self.assertEqual(result[key], expected[key], key)

    def test_limits_scale_and_reserve_floor(self):
        c = Config()
        self.assertEqual(limits(c, 25, 25).initial, 2)
        self.assertEqual(limits(c, 50, 50).initial, 4)
        self.assertEqual(limits(c, 100, 100).exposure, 20)
        self.assertEqual(limits(c, 15, 25).reserve, 10)
        self.assertEqual(limits(c, 15, 25).daily_loss, 2)

    def test_compounds_after_realized_profit(self):
        rows = market("a", 0, True) + market("b", 900, True)
        r = Simulator().run(rows, {"a":"UP", "b":"UP"})
        a,b = r["trade_details"]
        self.assertGreater(b["entry_equity"], a["entry_equity"])
        self.assertGreater(b["initial_budget_limit"], a["initial_budget_limit"])
        self.assertGreater(b["first_leg_cost"], a["first_leg_cost"])

    def test_reduces_after_loss_next_day(self):
        rows = market("a", 0, False) + market("b", 86400, True)
        r = Simulator().run(rows, {"a":"DOWN", "b":"UP"})
        a,b = r["trade_details"]
        self.assertLess(b["entry_equity"], a["entry_equity"])
        self.assertLess(b["initial_budget_limit"], a["initial_budget_limit"])

    def test_fixed_mode_does_not_compound(self):
        rows = market("a", 0, True) + market("b", 900, True)
        r = Simulator(replace(Config(), sizing_mode="fixed")).run(rows, {"a":"UP", "b":"UP"})
        a,b = r["trade_details"]
        self.assertEqual(a["initial_budget_limit"], b["initial_budget_limit"])
        self.assertEqual(a["first_leg_cost"], b["first_leg_cost"])

    def test_invalid_fraction_rejected(self):
        for value in (-1, 0, float("nan"), 2):
            with self.assertRaises(ValueError):
                replace(Config(), initial_fraction=value)

    def test_drawdown_controller_reduces_new_risk(self):
        from polyreversal.controller import drawdown_scale
        self.assertAlmostEqual(drawdown_scale(90, 100, .2, .25), .5)
        self.assertEqual(drawdown_scale(50, 100, .2, .25), .25)
        rows = market("a", 0, False) + market("b", 1800, True)
        r = Simulator(replace(Config(), balance=100, controller="drawdown", daily_loss_fraction=1)).run(
            rows, {"a":"DOWN", "b":"UP"})
        a,b = r["trade_details"]
        self.assertEqual(a["risk_scale"], 1)
        self.assertLess(b["risk_scale"], 1)
        self.assertLess(b["initial_budget_limit"], b["entry_equity"]*.08)


if __name__ == "__main__":
    unittest.main()
