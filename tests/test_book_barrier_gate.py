import unittest
from polyreversal.book_barrier_gate import estimate, evaluate
from polyreversal.models import Book, Level, Snapshot


def snap(ts, down):
    return Snapshot("m", "BTC", ts, 0, 900, Book((Level(.2, 100),)),
                    Book((Level(down, 100),)), .02)


class BookBarrierTests(unittest.TestCase):
    def test_uses_only_past_quotes(self):
        rows = [snap(t, .8-(t%3)*.01) for t in range(20)]
        p = estimate(rows, 19, "UP")
        self.assertIsNotNone(p)
        self.assertTrue(0 <= p <= 1)
        self.assertEqual(p, estimate(rows+[snap(20, .1)], 19, "UP"))

    def test_sparse_history_abstains(self):
        self.assertIsNone(estimate([snap(1, .8)], 0, "UP"))

    def test_purges_unavailable_validation_labels(self):
        rows = [{"start": i*900, "available": 1e9, "probability": .5, "pnl": 1}
                for i in range(30)]
        self.assertEqual(evaluate(rows)["status"], "insufficient_settled_blocks")
