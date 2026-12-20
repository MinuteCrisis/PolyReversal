import unittest
from types import SimpleNamespace

from polyreversal.exit_state_study import extra_state, fit, action_values, replay, paired_blocks


class Quote:
    def __init__(self, ts=0, underlying=101, opening=100):
        self.ts, self.end = ts, 900
        self.underlying, self.opening = underlying, opening

    def book(self, side):
        level = lambda price, size: SimpleNamespace(price=price, size=size)
        return SimpleNamespace(asks=[level(.6 if side == "DOWN" else .4, 2)],
                               bids=[level(.3, 8)])


class ExitStateTests(unittest.TestCase):
    def test_reference_direction_and_missing(self):
        self.assertEqual(extra_state(Quote(), "UP", "reference"), "above")
        self.assertEqual(extra_state(Quote(), "DOWN", "reference"), "below")
        self.assertEqual(extra_state(Quote(opening=None), "UP", "reference"), "missing")
        self.assertEqual(extra_state(Quote(), "UP", "imbalance"), "bid_heavy")

    def test_policy_does_not_read_test_terminal_for_decision(self):
        q = Quote(30)
        train = [{"nodes": [(q, "UP", {"hedge": .5})], "terminal": 1, "cost": .2}]
        table, parent, pooled = fit(train, "reference")
        choose = lambda s, side: action_values(s, side, "reference", table, parent, pooled)
        a = replay([{"nodes": [(q, "UP", {"hedge": .5})], "terminal": 0, "cost": .2}], choose)
        b = replay([{"nodes": [(q, "UP", {"hedge": .5})], "terminal": 1, "cost": .2}], choose)
        self.assertEqual(a["actions"], b["actions"])

    def test_paired_blocks_use_same_paths(self):
        q = Quote()
        paths = [{"ts": ts, "nodes": [(q, "UP", {"hedge": .5})],
                  "terminal": 0, "cost": .2} for ts in (0, 14400)]
        result = paired_blocks(paths, lambda s, side: {"hedge": 1}, draws=20)
        self.assertEqual(result["blocks"], 2)
        self.assertEqual(result["interval"], [.5, .5])
