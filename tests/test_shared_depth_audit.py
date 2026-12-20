import unittest
from polyreversal.shared_depth_audit import aggregate


class SharedDepthTests(unittest.TestCase):
    def test_repeated_level_is_combined(self):
        fill = {"ts": 1, "side": "UP", "action": "buy", "levels": [[.2, 3]]}
        trades = [{"market": "m", "fills": [fill]}, {"market": "m", "fills": [fill]}]
        self.assertEqual(aggregate(trades)[("m", 1, "UP", "buy", .2)], 6)
