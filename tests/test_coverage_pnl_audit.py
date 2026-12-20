import unittest
from polyreversal.coverage_pnl_audit import gap_bucket, inspect_market, summarize


class CoveragePnlTests(unittest.TestCase):
    def test_disjoint_gap_buckets(self):
        self.assertEqual([gap_bucket(x) for x in (0, 5, 6, 15, 16, 60, 61)],
                         ["up_to_5s", "up_to_5s", "up_to_15s", "up_to_15s",
                          "up_to_60s", "up_to_60s", "over_60s"])

    def test_summary_keeps_unfilled_signals(self):
        result = summarize([{"bucket": "up_to_5s", "pnl": 0, "outcome": "entry_unfilled"},
                            {"bucket": "up_to_5s", "pnl": -1, "outcome": "unhedged"}])
        self.assertEqual(result["up_to_5s"]["signals"], 2)
        self.assertEqual(result["up_to_5s"]["pnl"], -1)

    def test_empty_history(self):
        self.assertIsNone(inspect_market([], "UP"))
