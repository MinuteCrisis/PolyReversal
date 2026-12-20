import unittest
from decimal import Decimal

from polyreversal.fee_precision_audit import rounded_fee


class FeePrecisionTests(unittest.TestCase):
    def test_grouping_changes_rounding(self):
        level, fill = rounded_fee([(.5, .001), (.5, .001)], .01)
        self.assertEqual(level, Decimal("0.00000"))
        self.assertEqual(fill, Decimal("0.00001"))

    def test_documented_formula_and_invalid_inputs(self):
        self.assertEqual(rounded_fee([(.2, 20)], .05), (Decimal("0.16000"),)*2)
        for levels, rate in (([(.2, -1)], .05), ([(.2, 1)], float("nan")), ([(1.2, 1)], .05)):
            with self.assertRaises(ValueError):
                rounded_fee(levels, rate)
