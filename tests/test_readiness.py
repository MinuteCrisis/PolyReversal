import json
import sqlite3
import unittest

from polyreversal.collector import COINS
from polyreversal.readiness import inspect


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""CREATE TABLE settings(key TEXT,value TEXT);
            CREATE TABLE markets(id TEXT,payload TEXT,outcome TEXT);
            CREATE TABLE snapshots(market TEXT,ts REAL);""")
        settings = {"predictor_status": "running", "predictor_heartbeat": 100,
                    "bot_status": "running", "bot_heartbeat": 100}
        self.db.executemany("INSERT INTO settings VALUES (?,?)",
                            [(k,json.dumps(v)) for k,v in settings.items()])
        for coin in COINS:
            self.db.execute("INSERT INTO markets VALUES (?,?,NULL)",
                            (coin,json.dumps({"coin": coin, "end": 200})))
            self.db.execute("INSERT INTO snapshots VALUES (?,?)", (coin,99))

    def tearDown(self):
        self.db.close()

    def test_healthy_then_stale_asset(self):
        self.assertEqual(inspect(self.db, 100)["status"], "healthy")
        self.db.execute("DELETE FROM snapshots WHERE market='BTC'")
        result = inspect(self.db, 100)
        self.assertEqual(result["status"], "attention")
        self.assertIsNone(result["by_coin"]["BTC"]["last_snapshot_age_seconds"])

    def test_stop_and_overdue_resolution(self):
        self.db.execute("INSERT INTO settings VALUES ('stop','true')")
        self.db.execute("INSERT INTO markets VALUES (?,?,NULL)", ("old",json.dumps({"end":1})))
        result = inspect(self.db, 3700)
        self.assertEqual(result["overdue_unresolved"], 1)
        self.assertIn("A stop flag is set", result["issues"])
