import unittest

from polyreversal.reference_entry_study import agrees, first_signals


class ReferenceEntryStudyTests(unittest.TestCase):
    def test_direction_and_missing_reference(self):
        f = {"reference_available": 1, "side_up": 0,
             "reference_z_remaining": -1, "reference_drift_z": -.2}
        self.assertTrue(agrees({"features": f}))
        self.assertFalse(agrees({"features": {**f, "reference_drift_z": .2}}))
        self.assertFalse(agrees({"features": {**f, "reference_available": 0}}))

    def test_first_signal_only(self):
        rows = [{"market": "m", "ts": 2}, {"market": "m", "ts": 1}]
        self.assertEqual(first_signals(rows), [rows[1]])
