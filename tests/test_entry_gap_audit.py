import unittest

from polyreversal.entry_gap_audit import features
from polyreversal.models import Book, Level, Snapshot


class EntryGapTests(unittest.TestCase):
    def test_entry_features_use_opposite_ask_and_fees(self):
        snap = Snapshot("m", "BTC", 100, 0, 900,
                        Book((Level(.2, 10),)), Book((Level(.85, 10),)), .05,
                        underlying=101, opening=100, reference_source="binance_spot")
        f = features(snap, "UP", .21, .97)
        self.assertEqual(f["remaining_seconds"], 800)
        self.assertGreater(f["required_ask_drop"], .09)
        self.assertAlmostEqual(f["reference_distance"], .01)
