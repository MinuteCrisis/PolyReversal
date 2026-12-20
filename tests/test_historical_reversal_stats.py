import unittest
from polyreversal.historical_reversal_stats import inspect_path, summarize
from tests.test_reversal_graph_audit import history


class HistoricalReversalStatsTests(unittest.TestCase):
    def test_pair_requires_delayed_depth(self):
        rows = history([(10,.2,.8,100),(12,.2,.8,100),(100,.8,.1,100),(102,.8,.1,100),(899,.8,.1,100)])
        result = inspect_path(rows, max_gap=1000)
        self.assertEqual(result["status"], "pair_quote")
        self.assertGreater(result["pair_profit"], 0)
        self.assertEqual(result["volatility_band"], "unknown")

    def test_missing_path_censored(self):
        rows = history([(10,.2,.8,100),(12,.2,.8,100)])
        result = inspect_path(rows)
        self.assertEqual(result["status"], "censored")
        self.assertIsNone(summarize([result])["mean_pair_profit"])

    def test_no_entry(self):
        self.assertIsNone(inspect_path(history([(10,.5,.5,100)])))
