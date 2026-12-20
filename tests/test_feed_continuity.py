import unittest

from polyreversal.feed_continuity import gaps


class ContinuityTests(unittest.TestCase):
    def test_boundaries_and_missing_data(self):
        self.assertEqual(gaps([], 0, 30), [(0, 30, 30)])
        self.assertEqual(gaps([20, 5, 10, 50], 0, 30),
                         [(0, 5, 5), (5, 10, 5), (10, 20, 10), (20, 30, 10)])
