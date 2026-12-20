import unittest
import tempfile
from pathlib import Path

from polyreversal.models import Book, Level, Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.retry_entry_research import RetryEntrySimulator
from polyreversal.retry_entry_shadow import update
from test_daily_budget_shadow import make_source


def rows():
    def book(p):
        return Book((Level(p, 100),), (Level(max(.001, p-.001), 100),))
    return [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
            for t, a, b in [(10,.20,.80), (12,.30,.70), (14,.19,.81), (16,.19,.81),
                            (140,.80,.20), (142,.80,.20)]]


class RetryTests(unittest.TestCase):
    def test_forward_shadow_is_incremental_and_frozen(self):
        with tempfile.TemporaryDirectory() as d:
            source, a, b = (Path(d)/n for n in ("source.sqlite", "a.sqlite", "b.sqlite"))
            make_source(source)
            update(source, a, now=10)
            update(source, b, now=10)
            update(source, a, now=25)
            actual = update(source, a, now=1000)
            self.assertEqual(actual["models"], update(source, b, now=1000)["models"])
            with self.assertRaises(ValueError):
                update(source, a, delay=10, now=1001)

    def test_single_retry_recovers_unfilled_entry(self):
        args = dict(as_of=1000, resolution_times={"m": 960}, audit=True)
        baseline = PrearmedHedgeSimulator().run(rows(), {"m": "DOWN"}, **args)
        retry = RetryEntrySimulator(retry_delay=2).run(rows(), {"m": "DOWN"}, **args)
        self.assertEqual(baseline["trades"], 0)
        self.assertEqual(retry["trades"], 1)
        self.assertEqual(sum(e["event"] == "entry_retry_scheduled" for e in retry["execution_audit"]), 1)

    def test_retry_survives_checkpoint(self):
        sim = RetryEntrySimulator(retry_delay=2)
        first = sim.run(rows()[:2], {"m": "DOWN"}, as_of=12, save_checkpoint=True)
        result = sim.run(rows()[2:], {"m": "DOWN"}, as_of=1000,
                         resolution_times={"m": 960}, checkpoint=first["checkpoint"])
        self.assertEqual(result["trades"], 1)
        with self.assertRaises(ValueError):
            RetryEntrySimulator(retry_delay=10).run([], {}, as_of=1000, checkpoint=first["checkpoint"])
