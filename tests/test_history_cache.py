import unittest
from unittest.mock import patch

from polyreversal.loss_postmortem import HistoryCache


class HistoryCacheTests(unittest.TestCase):
    def test_reuses_and_evicts(self):
        class Database:
            calls = 0

            def execute(self, sql, args):
                self.calls += 1
                return [('{"market": "'+args[0]+'"}',)]

        db = Database()
        cache = HistoryCache(2)
        with patch("polyreversal.loss_postmortem.Snapshot.parse", side_effect=lambda x: x):
            first = cache.history(db, "a")
            cache.history(db, "b")
            self.assertIs(first, cache.history(db, "a"))
            cache.history(db, "c")
            cache.history(db, "b")
        self.assertEqual(db.calls, 4)

    def test_invalid_capacity(self):
        with self.assertRaises(ValueError):
            HistoryCache(0)
