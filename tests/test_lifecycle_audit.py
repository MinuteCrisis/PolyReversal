import unittest

from polyreversal.lifecycle_audit import inspect


class LifecycleAuditTests(unittest.TestCase):
    def test_missing_journal_and_nonmonotonic_timeline(self):
        timeline = [{"ts": 2, "state": "WAITING_FOR_REVERSAL"},
                    {"ts": 1, "state": "COMPLETED"}]
        trade = {"market": "m", "timeline": timeline}
        errors = inspect({"trades": [trade], "positions": {}},
                         {"trades": 1, "open_positions": []}, {("m", 1, "COMPLETED")})
        self.assertIn("m:nonmonotonic_timeline", errors)
        self.assertIn("m:missing_journal:WAITING_FOR_REVERSAL", errors)

    def test_completed_position_cannot_remain_open(self):
        position = {"market": "m", "timeline": [{"ts": 1, "state": "COMPLETED"}]}
        errors = inspect({"trades": [], "positions": {"m": position}},
                         {"trades": 0, "open_positions": [position]}, {("m", 1, "COMPLETED")})
        self.assertIn("m:completed_position_still_open", errors)
