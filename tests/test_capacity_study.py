import unittest

from polyreversal.capacity_study import summarize
from polyreversal.delayed_merge_research import DelayedMergeSimulator
from polyreversal.simulator import Config
from dataclasses import replace
from test_delayed_merge import rows


class CapacityTests(unittest.TestCase):
    def test_initial_target_sizing_can_meet_minimum_without_exceeding_cap(self):
        config = replace(Config(), exposure_fraction=.18)
        baseline = DelayedMergeSimulator(config).run(rows(), {"m": "DOWN"}, as_of=1000, audit=True)
        candidate = DelayedMergeSimulator(config, size_to_initial_target=True).run(
            rows(), {"m": "DOWN"}, as_of=1000, resolution_times={"m": 960}, audit=True)
        self.assertEqual(baseline["trades"], 0)
        self.assertEqual(candidate["trades"], 1)
        trade = candidate["trade_details"][0]
        self.assertLessEqual(trade["first_leg_cost"] + trade["hedge_cost"], trade["exposure_limit"] + 1e-9)

    def test_relaxed_hedge_cannot_exceed_original_exposure(self):
        from polyreversal.models import Book, Level
        book = lambda p: Book((Level(p, 100),), (Level(max(.01, p-.01), 100),))
        history = rows()[:2] + [replace(rows()[2], ts=200, up=book(.28), down=book(.72))]
        config = replace(Config(), exposure_fraction=.18)
        result = DelayedMergeSimulator(config, size_to_initial_target=True).run(
            history, {"m": "DOWN"}, as_of=1000, resolution_times={"m": 960})
        self.assertEqual(result["trade_details"][0]["hedge_cost"], 0)

    def test_exposure_rejection_is_audited_once(self):
        config = replace(Config(), exposure_fraction=.1)
        result = DelayedMergeSimulator(config).run(rows(), {"m": "DOWN"}, as_of=1000, audit=True)
        summary = summarize(result)
        self.assertEqual(summary["blocked_markets_by_reason"]["minimum_exceeds_exposure"], 1)
        self.assertEqual(summary["trades"], 0)
