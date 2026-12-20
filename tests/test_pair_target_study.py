import unittest
from polyreversal.pair_target_study import TARGETS, evaluate


class PairTargetStudyTests(unittest.TestCase):
    def test_predeclared_grid_and_empty_books(self):
        report = evaluate([], {}, {})
        self.assertEqual(TARGETS, (.8, .95, .97, .99))
        self.assertEqual(set(report["scenarios"]), {"base", "delay_3s", "delay_3s_half_depth"})
        for scenario in report["scenarios"].values():
            self.assertEqual(set(scenario), {"0.8", "0.95", "0.97", "0.99"})
            self.assertTrue(all(r["trades"] == 0 for r in scenario.values()))
