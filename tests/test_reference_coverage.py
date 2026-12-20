import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from polyreversal.reference_coverage import inspect


class ReferenceCoverageTests(unittest.TestCase):
    def test_proxy_and_published_openings_are_distinct(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"source.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""CREATE TABLE markets(id TEXT,payload TEXT);
                    CREATE TABLE snapshots(market TEXT,ts REAL,payload TEXT);
                    CREATE TABLE reference_openings(coin TEXT,source TEXT,start REAL,observed REAL,price REAL);""")
                db.execute("INSERT INTO markets VALUES (?,?)", ("m", json.dumps({"rules":
                    "Chainlink 60-second https://data.chain.link/streams/btc-usd-twap-60s-streams"})))
                for ts, source in [(10, "binance_spot"), (20, "chainlink_twap")]:
                    row = {"coin": "BTC", "start": 0, "underlying": 100,
                           "opening": 99, "reference_source": source}
                    db.execute("INSERT INTO snapshots VALUES (?,?,?)", ("m", ts, json.dumps(row)))
                    db.execute("INSERT INTO reference_openings VALUES (?,?,?,?,?)", ("BTC", source, 0, 1, 99))
                db.commit()
            counts = inspect(path, 0, 30)["counts"]
            self.assertEqual(counts["published_opening"], 1)
            self.assertEqual(counts["proxy_opening"], 1)
            self.assertEqual(counts["alignment_source_aligned"], 1)
