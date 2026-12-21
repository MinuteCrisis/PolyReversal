import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

from polyreversal.store import Store
from polyreversal.local import dashboard_health


class ProductReliabilityTests(unittest.TestCase):
    def test_writer_waits_for_short_transaction(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"paper.sqlite"
            Store(path).close()
            locked, errors = threading.Event(), []
            def writer():
                try:
                    with closing(sqlite3.connect(path)) as db:
                        db.execute("BEGIN IMMEDIATE")
                        locked.set()
                        time.sleep(.2)
                        db.commit()
                except Exception as exc:
                    errors.append(exc)
                    locked.set()
            thread = threading.Thread(target=writer)
            thread.start()
            self.assertTrue(locked.wait(5))
            try:
                store = Store(path)
                try:
                    store.set_setting("probe", 1)
                    self.assertEqual(store.setting("probe"), 1)
                finally:
                    store.close()
            finally:
                thread.join()
            self.assertFalse(errors)

    def test_dashboard_readonly_and_empty_portfolio(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"paper.sqlite"
            Store(path).close()
            store = Store(path, readonly=True)
            try:
                health = dashboard_health(store, time.time(), {"cash":25,"current_limits":{"reserve":10}})
                self.assertEqual(health["available_after_reserves"], 15)
                self.assertEqual(health["unrealized_pnl"], 0)
                with self.assertRaises(sqlite3.OperationalError):
                    store.db.execute("INSERT INTO settings VALUES ('x','1')")
            finally:
                store.close()
