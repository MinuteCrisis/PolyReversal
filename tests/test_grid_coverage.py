import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from polyreversal.grid_coverage import inspect


class GridCoverageTests(unittest.TestCase):
    def test_counts_missing_and_invalid_sides(self):
        row = {"market": "m", "coin": "BTC", "ts": 10, "start": 0, "end": 900,
               "fee_rate": .05, "tick_up": ".01",
               "up": {"asks": [{"price": ".20", "size": 10}]},
               "down": {"asks": [{"price": ".80", "size": 10}]}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"test.sqlite"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE snapshots(ts REAL,payload TEXT)")
                db.execute("INSERT INTO snapshots VALUES (?,?)", (10, json.dumps(row)))
            result = inspect(path, 0, 20)["totals"]
            self.assertEqual(result["sides"], 2)
            self.assertEqual(result["quotable"], 1)
            self.assertEqual(result["missing_tick"], 1)
