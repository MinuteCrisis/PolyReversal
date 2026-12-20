import unittest
from polyreversal.coordination_packet import packet


class PacketTests(unittest.TestCase):
    def test_only_numeric_allowlisted_evidence(self):
        p = packet({"status": "evaluated", "markets": 12, "secret": "token",
                    "market_weighted_ece": "private"},
                   {"status": "evaluated", "metrics": {"lead_lag": {"brier": .2, "secret": "token"}}})
        self.assertEqual(p["evidence"]["calibration"], {"markets": 12})
        self.assertEqual(p["evidence"]["lead_lag"], {"lead_lag": {"brier": .2}})
        self.assertEqual(len(p["tasks"]), 3)
