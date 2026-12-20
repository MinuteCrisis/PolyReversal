import unittest
from dataclasses import replace

from polyreversal.models import Book, Level, Snapshot
from polyreversal.reversal_graph_audit import inspect
from polyreversal.simulator import Config


def history(points):
    def book(p):
        return Book((Level(p, 100),), (Level(max(.001, p-.001), 100),))
    return [Snapshot("m", "BTC", t, 0, 900, book(up), book(down), .01,
                     ref, 100, "binance_spot") for t, up, down, ref in points]


class GraphTests(unittest.TestCase):
    def test_sequential_swing_is_found_even_when_entry_rule_skips(self):
        rows = history([(10,.3,.7,99), (12,.3,.7,99), (100,.7,.3,101), (102,.7,.3,101)])
        r = inspect(rows, Config(), "UP", 960, 1000)
        self.assertTrue(r["desirable"])
        self.assertTrue(r["latency_depth_candidate"])
        self.assertIn("entry_rule_or_size_or_time", r["isolated_baseline"]["diagnostic_reasons"])

    def test_directional_reference_is_not_a_reversal(self):
        rows = history([(10,.5,.5,99), (12,.5,.5,98), (100,.5,.5,97), (102,.5,.5,96)])
        r = inspect(rows, Config(), as_of=102)
        self.assertFalse(r["desirable"])
        self.assertFalse(r["reference_reversal"])

    def test_reference_reversal_can_lack_profitable_execution(self):
        rows = history([(10,.5,.5,99), (12,.5,.5,99), (100,.5,.5,101), (102,.5,.5,101)])
        r = inspect(rows, Config(), as_of=102)
        self.assertTrue(r["reference_reversal"])
        self.assertFalse(r["latency_depth_candidate"])
        self.assertIn("no_profitable_sequential_fill_candidate", r["isolated_baseline"]["diagnostic_reasons"])

    def test_future_samples_are_excluded(self):
        rows = history([(10,.3,.7,99), (12,.3,.7,99), (100,.7,.3,101), (102,.7,.3,101)])
        self.assertFalse(inspect(rows, Config(), as_of=12)["desirable"])
