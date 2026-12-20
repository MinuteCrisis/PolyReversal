import unittest

from polyreversal.delayed_merge_research import DelayedMergeSimulator
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.models import Book, Level, Snapshot


def rows():
    def book(p):
        return Book((Level(p, 100),), (Level(max(.01, p-.01), 100),))
    return [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
            for t, a, b in [(10, .2, .8), (12, .2, .8), (140, .34, .66), (142, .2, .8)]]


class DelayedMergeTests(unittest.TestCase):
    def test_zero_delay_matches_frozen_replay(self):
        args = dict(as_of=1000, resolution_times={"m": 960}, audit=True)
        self.assertEqual(DelayedMergeSimulator().run(rows(), {"m": "DOWN"}, **args),
                         PrearmedHedgeSimulator().run(rows(), {"m": "DOWN"}, **args))

    def test_delay_survives_checkpoint(self):
        sim = DelayedMergeSimulator(merge_delay=60)
        args = dict(resolution_times={"m": 960}, audit=True)
        first = sim.run(rows(), {"m": "DOWN"}, as_of=150, save_checkpoint=True, **args)
        self.assertEqual(first["open_positions"][0]["state"], "MERGE_PENDING")
        self.assertEqual(first["trades"], 0)
        resumed = sim.run([], {"m": "DOWN"}, as_of=1000, checkpoint=first["checkpoint"], **args)
        whole = sim.run(rows(), {"m": "DOWN"}, as_of=1000, **args)
        self.assertAlmostEqual(resumed["ending"], whole["ending"])
        self.assertEqual(resumed["trade_details"], whole["trade_details"])
        self.assertEqual(whole["trade_details"][0]["timeline"][-1]["ts"], 200)

    def test_settlement_precedes_slow_merge(self):
        r = DelayedMergeSimulator(merge_delay=2000).run(rows(), {"m": "DOWN"},
            as_of=1000, resolution_times={"m": 960})
        self.assertEqual(r["trade_details"][0]["timeline"][-1]["ts"], 960)

    def test_invalid_delay(self):
        with self.assertRaises(ValueError):
            DelayedMergeSimulator(merge_delay=-1)

    def test_gate_blocks_and_checkpoint_cannot_change_policy(self):
        model = {"schema": [], "means": [], "scales": [], "weights": [], "bias": 0}
        policy = {"model": model, "threshold": 1.01}
        sim = DelayedMergeSimulator(entry_policy=policy)
        result = sim.run(rows(), {"m": "DOWN"}, as_of=150, save_checkpoint=True, audit=True)
        self.assertEqual(result["trades"], 0)
        self.assertTrue(any(e["event"] == "calibration_gate_blocked" for e in result["execution_audit"]))
        with self.assertRaises(ValueError):
            DelayedMergeSimulator().run([], {"m": "DOWN"}, as_of=1000, checkpoint=result["checkpoint"])
