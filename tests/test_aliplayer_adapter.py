import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from scripts.adapt_aliplayer_bbo import convert


class BboAdapterTests(unittest.TestCase):
    def test_only_fresh_observed_sides(self):
        with tempfile.TemporaryDirectory() as td:
            source, dest = Path(td)/"source.sqlite", Path(td)/"out.sqlite"
            db = sqlite3.connect(source)
            db.executescript("CREATE TABLE markets(market_id TEXT,outcome TEXT,raw_gamma_json TEXT);"
                "CREATE TABLE quotes(ts_ms INTEGER,market_id TEXT,side TEXT,bid REAL,ask REAL,"
                "bid_size REAL,ask_size REAL,local_recv_ts_ns INTEGER);")
            db.execute("INSERT INTO markets VALUES (?,?,?)",
                       ("m", "Up", json.dumps({"slug": "btc-updown-15m-1000"})))
            rows = [(1000000,"m","Up",.09,.1,5,5,1000000000000),
                    (1001000,"m","Down",.88,.9,5,5,1001000000000),
                    (1003000,"m","Up",.09,.1,5,0,1003000000000),
                    (1005000,"m","Up",.09,.1,5,5,1004000000000)]
            db.executemany("INSERT INTO quotes VALUES (?,?,?,?,?,?,?,?)", rows)
            db.commit()
            db.close()
            counts = convert(source, dest, .05)
            self.assertEqual(counts["paired_bbo_rows"], 1)
            self.assertEqual(counts["invalid_or_stale_source_time"], 1)
            with closing(sqlite3.connect(dest)) as out:
                self.assertEqual(out.execute("SELECT count(*) FROM snapshots").fetchone()[0], 1)
            with self.assertRaises(FileExistsError):
                convert(source, dest, .05)


if __name__ == "__main__":
    unittest.main()
