import unittest
from polyreversal.models import Book, Level, Snapshot
from polyreversal.rebound_entry import confirmed_index, compare, summarize
from polyreversal.simulator import Config


def snap(ts, up):
    return Snapshot("m", "BTC", ts, 0, 900, Book((Level(up, 100),)),
                    Book((Level(.8, 100),)), .02)


class ReboundTests(unittest.TestCase):
    def test_only_observed_rebound_qualifies(self):
        history = [snap(1, .19), snap(2, .15), snap(3, .17)]
        self.assertIsNone(confirmed_index(history[:2], Config(), .02))
        self.assertEqual(confirmed_index(history, Config(), .02), 2)

    def test_expired_low_does_not_qualify(self):
        self.assertIsNone(confirmed_index([snap(1, .10), snap(100, .15)], Config(), .02))

    def test_price_must_still_be_affordable(self):
        self.assertIsNone(confirmed_index([snap(1, .19), snap(2, .25)], Config(), .02))

    def test_unconfirmed_is_zero_in_denominator(self):
        result = summarize([{"status": "included", "pnl": {"baseline": -1, "0.02": 0},
                             "outcomes": {"baseline": "loss", "0.02": "no_confirmation"}},
                            {"status": "censored"}])
        self.assertEqual(result["eligible"], 1)
        self.assertEqual(result["censored"], 1)
        self.assertEqual(result["rules"]["0.02"]["per_eligible"], 0)
