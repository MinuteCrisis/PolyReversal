import unittest

from polyreversal.daily_research_report import closed_on_day


class DailyResearchReportTests(unittest.TestCase):
    def test_utc_boundary_and_open_positions(self):
        def trade(ts, pnl, paired=False):
            return {"pnl": pnl, "completed_pair": paired,
                    "timeline": [{"state": "COMPLETED", "ts": ts}]}
        result = closed_on_day([trade(99, 5), trade(100, 2, True), trade(199, -1),
                                trade(200, -4), {"pnl": -10, "timeline": []}], 100, 200)
        self.assertEqual(result["closed"], 2)
        self.assertEqual(result["pairs"], 1)
        self.assertEqual(result["realized_net_pnl"], 1)
        self.assertEqual(result["largest_loss"], -1)
