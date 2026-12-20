import tempfile
import unittest
import sqlite3
from contextlib import closing
from pathlib import Path

from polyreversal.public_trades import TradeStore, parse_print, reconcile, ensure_print_table, record_batch


class PrintTests(unittest.TestCase):
    def setUp(self):
        self.event = {"event_type": "last_trade_price", "market": "m", "asset_id": "a",
                      "timestamp": "1750428146322", "price": "0.4560", "size": "2.00",
                      "side": "BUY", "transaction_hash": "tx"}

    def test_dedup_and_first_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            s = TradeStore(Path(folder)/"prints.sqlite")
            try:
                self.assertTrue(s.record(self.event, 100))
                self.assertFalse(s.record({**self.event, "price": "0.456", "size": "2"}, 200))
                self.assertEqual(s.db.execute("SELECT received_ms FROM public_trade_prints").fetchone()[0], 100)
                self.assertTrue(s.record({**self.event, "size": "3"}, 201))
            finally:
                s.close()

    def test_reject_bad_data(self):
        self.assertIsNone(parse_print({"event_type": "book"}, 1))
        for changes in ({"price": "NaN"}, {"size": "-1"}, {"side": "UNKNOWN"},
                        {"timestamp": "bad"}, {"asset_id": None}):
            with self.assertRaises(ValueError):
                parse_print({**self.event, **changes}, 100)

    def test_batch_ignores_books_and_deduplicates(self):
        with closing(sqlite3.connect(":memory:")) as db:
            ensure_print_table(db)
            self.assertEqual(record_batch(db, [{"event_type": "book"}, self.event, self.event], 100), 1)
            self.assertEqual(record_batch(db, [self.event], 200), 0)
            self.assertEqual(db.execute("SELECT received_ms FROM public_trade_prints").fetchone()[0], 100)

    def test_reconcile_independent_captures(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder)/"a.sqlite", Path(folder)/"b.sqlite"]
            for i, path in enumerate(paths):
                store = TradeStore(path)
                store.record(self.event, 100+i)
                store.record({**self.event, "size": str(i+3)}, 101+i)
                store.close()
            r = reconcile(*paths)
            self.assertEqual((r["matched"], r["left_only"], r["right_only"]), (1, 1, 1))
