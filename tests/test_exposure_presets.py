import unittest
from dataclasses import replace
from polyreversal.fixed_portfolio_eval import PRESETS
from polyreversal.simulator import Config


class ExposurePresetTests(unittest.TestCase):
    def test_caps_are_valid_and_reduce_risk_budget(self):
        base = Config()
        single = replace(base, **PRESETS["single_position"])
        small = replace(base, **PRESETS["smaller_exposure"])
        self.assertEqual(single.max_positions, 1)
        self.assertLess(small.initial_fraction, base.initial_fraction)
        self.assertLess(small.exposure_fraction, base.exposure_fraction)
        self.assertLess(small.daily_loss_fraction, base.daily_loss_fraction)
