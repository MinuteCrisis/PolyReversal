import unittest
from dataclasses import replace

from polyreversal.models import Book, Level, Snapshot
from polyreversal.pair_quote_audit import inspect, quote


def sample(ts=1, up=.4, down=.4, size=10, rate=.05):
    return Snapshot("m", "BTC", ts, 0, 900,
                    Book((Level(up, size),)), Book((Level(down, size),)), rate)


class PairQuoteTests(unittest.TestCase):
    def test_fee_and_depth(self):
        costs = quote(sample(), 5)
        self.assertAlmostEqual(sum(costs), 4 + 10*.05*.4*.6)
        self.assertIsNone(quote(sample(size=4), 5))
        self.assertIsNone(quote(replace(sample(), min_up=6), 5))

    def test_later_quote_required(self):
        self.assertEqual(inspect([sample()])["status"], "delayed_quote_missing")
        self.assertEqual(inspect([sample(), sample(3, .55, .5)])["status"], "quote_not_retained")
        self.assertEqual(inspect([sample(), sample(3)])["status"], "delayed_quote_retained")

    def test_fees_can_erase_spread(self):
        self.assertEqual(inspect([sample(up=.49, down=.49, rate=.1)])["status"], "no_quote")
