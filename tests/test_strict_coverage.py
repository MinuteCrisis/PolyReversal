import json
import unittest

from polyreversal.strict_coverage import usable


class StrictCoverageTests(unittest.TestCase):
    def test_empty_and_crossed_books_rejected(self):
        book = {"asks": [{"price": .5, "size": 10}], "bids": [{"price": .4, "size": 10}]}
        row = dict(market="m", coin="BTC", ts=10, start=0, end=900, fee_rate=.01,
                   up=book, down=book)
        self.assertTrue(usable(json.dumps(row), "m", 10))
        row["down"] = {"asks": [], "bids": []}
        self.assertFalse(usable(json.dumps(row), "m", 10))
        row["down"] = {"asks": [{"price": .4, "size": 10}], "bids": [{"price": .5, "size": 10}]}
        self.assertFalse(usable(json.dumps(row), "m", 10))
        self.assertFalse(usable(json.dumps(row), "other", 10))
