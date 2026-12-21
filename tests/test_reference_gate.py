import unittest

from scripts.evaluate_reference_gate import after_cutoff, policy, frozen_cutoff
from polyreversal.predictor import FEATURES, predict


class ReferenceGateTests(unittest.TestCase):
    def test_freeze_rejects_policy_drift(self):
        manifest = {"cutoff":100, "policies":{"baseline":None, "reference_required":policy(True),
                                             "missing_allowed":policy(False)}}
        self.assertEqual(frozen_cutoff(manifest), 100)
        manifest["policies"]["reference_required"]["threshold"] = 0
        with self.assertRaises(ValueError):
            frozen_cutoff(manifest)

    def test_cutoff_excludes_earlier_markets(self):
        markets = [(0,"a","UP",100,10,910), (0,"b","DOWN",120,20,920)]
        self.assertEqual(after_cutoff(markets, 20), markets[1:])

    def test_reference_policy_uses_valid_schema(self):
        values = dict.fromkeys(FEATURES, 0)
        values["reference_distance"] = .001
        self.assertGreater(predict(policy(True)["model"], values), .5)
        values["reference_missing"] = 1
        self.assertLess(predict(policy(True)["model"], values), .5)
