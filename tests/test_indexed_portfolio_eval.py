import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from polyreversal.indexed_portfolio_eval import index_snapshots


class IndexedPortfolioTests(unittest.TestCase):
    def test_temp_index_preserves_source_and_order(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"source.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE snapshots(market TEXT, ts REAL, payload TEXT)")
                db.executemany("INSERT INTO snapshots VALUES (?,?,?)",
                               [("b", 2, "b"), ("a", 2, "a"), ("c", 1, "c")])
                db.commit()
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
                query = "SELECT payload FROM snapshots WHERE ts>? AND ts<=? ORDER BY ts,market"
                expected = db.execute(query, (0, 2)).fetchall()
                index_snapshots(db)
                self.assertEqual(db.execute(query, (0, 2)).fetchall(), expected)
                plan = str(db.execute("EXPLAIN QUERY PLAN "+query, (0, 2)).fetchall())
                self.assertIn("research_snapshot_time", plan)
