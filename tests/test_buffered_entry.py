import unittest

from polyreversal.buffered_entry_research import BufferedEntrySimulator
from polyreversal.models import Book, Level, Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.reversal_graph_audit import entry_failure_details
from polyreversal.simulator import Config


def history():
    def book(p):
        return Book((Level(p, 100),), (Level(max(.001, p-.01), 100),))
    return [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
            for t,a,b in [(10,.19,.81), (12,.20,.80), (140,.80,.20), (142,.80,.20)]]


class BufferTests(unittest.TestCase):
    def test_zero_buffer_matches_baseline(self):
        args = dict(as_of=1000, resolution_times={"m": 960}, audit=True)
        self.assertEqual(BufferedEntrySimulator().run(history(), {"m": "DOWN"}, **args),
                         PrearmedHedgeSimulator().run(history(), {"m": "DOWN"}, **args))

    def test_buffer_fills_within_budget_and_diagnoses_price_move(self):
        args = dict(as_of=1000, resolution_times={"m": 960}, audit=True)
        baseline = PrearmedHedgeSimulator().run(history(), {"m": "DOWN"}, **args)
        failure = entry_failure_details(history(), baseline["execution_audit"], Config())
        self.assertEqual(failure[0]["cause"], "ask_moved_above_limit")
        result = BufferedEntrySimulator(entry_buffer=.01).run(history(), {"m": "DOWN"}, **args)
        self.assertEqual(result["trades"], 1)
        trade = result["trade_details"][0]
        self.assertLessEqual(trade["first_leg_cost"]+trade["hedge_cost"], trade["exposure_limit"]+1e-9)
        self.assertLessEqual(trade["first_leg_cost"], trade["initial_budget_limit"]+1e-9)

    def test_buffer_cannot_change_on_resume(self):
        r = BufferedEntrySimulator(entry_buffer=.01).run(history()[:1], {"m": "DOWN"},
                                                         as_of=10, save_checkpoint=True)
        with self.assertRaises(ValueError):
            BufferedEntrySimulator(entry_buffer=.02).run([], {}, as_of=20, checkpoint=r["checkpoint"])
