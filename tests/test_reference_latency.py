import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from polyreversal.reference_latency import inspect, summarize
from polyreversal.store import Store


class ReceiptTests(unittest.TestCase):
    def test_first_ingestion_time_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/"test.sqlite")
            try:
                with patch("polyreversal.store.time.time", return_value=12):
                    store.reference_price("BTC", "test", 10, 100)
                with patch("polyreversal.store.time.time", return_value=20):
                    store.reference_price("BTC", "test", 10, 100)
                result = inspect(store.db, 0)["sources"]["BTC/test"]
                self.assertEqual(result["events"], 1)
                self.assertEqual(result["latency"]["median_seconds"], 2)
            finally:
                store.close()

    def test_legacy_events_have_unknown_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/"test.sqlite")
            try:
                store.db.execute("INSERT INTO reference_prices VALUES ('BTC','test',10,100)")
                store.reference_price("BTC", "test", 10, 100)
                result = inspect(store.db, 0)["sources"]["BTC/test"]
                self.assertEqual(result["without_receipt"], 1)
            finally:
                store.close()

    def test_clock_skew_is_reported(self):
        result = summarize([-2, 1, 8])
        self.assertEqual(result["negative_delay_count"], 1)
        self.assertEqual(result["over_five_seconds"], 1)
