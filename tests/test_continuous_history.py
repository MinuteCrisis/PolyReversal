import unittest
from polyreversal.continuous_history import run, select_markets


class ContinuousHistoryTests(unittest.TestCase):
    def test_payoff_requires_artifact(self):
        with self.assertRaises(ValueError):
            run([], policies=["payoff"])

    def test_conflicting_outcome_excluded(self):
        meta = {"coin": "BTC", "start": 0, "end": 900}
        chosen, conflicts = select_markets([[("a", meta, "UP", 1000)],
                                            [("b", meta, "DOWN", 1000)]])
        self.assertEqual(chosen, [])
        self.assertEqual(conflicts, 1)
