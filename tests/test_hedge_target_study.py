import unittest

from polyreversal.hedge_target_study import target_rule


class HedgeTargetStudyTests(unittest.TestCase):
    def test_fixed_and_scheduled_rules(self):
        self.assertEqual(target_rule("fixed95")(.95, 200), .95)
        self.assertEqual(target_rule("scheduled")(.8, 200), .97)
