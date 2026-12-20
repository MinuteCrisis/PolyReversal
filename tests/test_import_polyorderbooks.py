import unittest
from polyreversal.import_polyorderbooks import levels, paired_snapshot


class PolyOrderbooksTests(unittest.TestCase):
    def row(self, side, crossed=False):
        return (side, crossed, [.4, .45], [2, 3], [.6, .55], [4, 5])

    def test_sorted_pair(self):
        result = paired_snapshot([self.row("UP"), self.row("DOWN")],
                                 "market", "BTC", 10, 910, .05)
        self.assertEqual(result["up"]["bids"][0]["price"], .45)
        self.assertEqual(result["down"]["asks"][0]["price"], .55)
        self.assertNotIn("winner", result)

    def test_missing_duplicate_and_crossed_rejected(self):
        for rows in ([self.row("UP")], [self.row("UP"), self.row("UP")],
                     [self.row("UP"), self.row("DOWN", True)]):
            self.assertIsNone(paired_snapshot(rows, "m", "BTC", 0, 900, .05))
        crossed = ("DOWN", False, [.7], [1], [.6], [1])
        self.assertIsNone(paired_snapshot([self.row("UP"), crossed], "m", "BTC", 0, 900, .05))

    def test_invalid_ladders_rejected(self):
        for prices, sizes in (([.5], []), ([float("nan")], [1]), ([.5], [0]), ([1], [1])):
            with self.assertRaises(ValueError):
                levels(prices, sizes, False)

    def test_one_sided_books_preserved(self):
        result = paired_snapshot([("UP", False, [], [], [.6], [2]),
                                  ("DOWN", False, [.3], [2], [], [])],
                                 "m", "BTC", 0, 900, .05)
        self.assertEqual(result["up"]["bids"], [])
        self.assertEqual(result["down"]["asks"], [])


if __name__ == "__main__":
    unittest.main()
