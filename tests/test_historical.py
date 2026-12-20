import json
import unittest

from polyreversal.historical import export_book, reconstruct, update_book
from polyreversal.historical_screen import screen


class HistoricalTests(unittest.TestCase):
    def test_replay_never_uses_future_snapshot(self):
        snapshot = ("snapshot", 3000, None, None, None, None, None,
                    json.dumps([{"price": ".2", "size": "10"}]),
                    json.dumps([{"price": ".3", "size": "12"}]))
        rows = list(reconstruct([snapshot], 0, 6, step=2))
        self.assertEqual([r[0] for r in rows], [4])
        self.assertEqual(rows[0][2]["asks"][0]["price"], .8)

    def test_delta_removal_and_cross(self):
        book = {"BUY": {.2: 10}, "SELL": {.3: 12}}
        update_book(book, ("delta", 0, .35, 5, "BUY", None, None, None, None))
        self.assertNotIn(.3, book["SELL"])
        self.assertIsNone(export_book(book))
        update_book(book, ("delta", 0, .35, 0, "BUY", None, None, None, None))
        self.assertNotIn(.35, book["BUY"])

    def test_missing_future_quote_is_not_a_fill(self):
        result = screen([("m", "BTC", 0, 10, .17, .19)])
        self.assertEqual(result["BTC"]["missing_next_quote"], 1)
        self.assertNotIn("entry_quote_confirmed", result["BTC"])


if __name__ == "__main__":
    unittest.main()
