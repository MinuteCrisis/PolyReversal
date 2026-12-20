import unittest

from polyreversal.family_evidence import interval, summarize


class FamilyEvidenceTests(unittest.TestCase):
    def test_constant_series_and_adjustment(self):
        result = summarize([1]*30, [.5]*30, 4)
        self.assertEqual(result["pnl_interval"], [1, 1])
        self.assertEqual(result["improvement_interval"], [.5, .5])
        self.assertAlmostEqual(result["per_interval_alpha"], .00625)
        self.assertTrue(result["positive_lower_bounds"])

    def test_short_or_negative_series_cannot_pass(self):
        self.assertIsNone(interval([1]*5, .05))
        self.assertFalse(summarize([1]*30, [-1]*30, 2)["positive_lower_bounds"])
        with self.assertRaises(ValueError):
            summarize([1], [], 1)
        with self.assertRaises(ValueError):
            summarize([1], [1], 0)
