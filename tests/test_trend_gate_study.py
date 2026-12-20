import unittest
from dataclasses import replace

from polyreversal.models import Book, Level, Snapshot
from polyreversal.trend_gate_study import decision


class TrendGateTests(unittest.TestCase):
    def test_missing_current_reference_abstains(self):
        book = Book((Level(.5, 100),))
        rows = [Snapshot("m", "BTC", t, 0, 900, book, book, .01, 100, 100, "proxy")
                for t in range(0, 300, 10)]
        cheap = Book((Level(.2, 100),))
        rows.append(replace(rows[-1], ts=300, up=cheap, underlying=None))
        self.assertFalse(decision(rows)["take"])
        with self.assertRaises(ValueError):
            decision(list(reversed(rows)))

    def test_uses_only_prefix_and_abstains_without_history(self):
        def row(ts, price, ask):
            book = Book((Level(ask, 100),))
            return Snapshot("m", "BTC", ts, 0, 900, book, book, .01,
                            price, 100, "proxy")
        prefix = [row(t, 100+t/100, .5) for t in range(0, 300, 10)]
        prefix.append(row(300, 103, .2))
        result = decision(prefix)
        self.assertEqual(result, decision(prefix+[row(310, 1, .1)]))
        self.assertAlmostEqual(result["adx"], 100)
        self.assertFalse(result["take"])
        self.assertFalse(decision([row(10, 100, .2)])["take"])
