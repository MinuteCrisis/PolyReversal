import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from polyreversal.continuous_history import run


class ResumeTests(unittest.TestCase):
    def test_cash_and_resume_match(self):
        with tempfile.TemporaryDirectory() as td:
            path, checkpoint = Path(td)/"source.sqlite", Path(td)/"state.json"
            db = sqlite3.connect(path)
            db.executescript("CREATE TABLE markets(id TEXT,payload TEXT,outcome TEXT,resolved_at REAL);"
                             "CREATE TABLE snapshots(market TEXT,ts REAL,payload TEXT);")
            for i, start in enumerate((0, 3600)):
                market = str(i)
                meta = {"coin": "BTC", "start": start, "end": start+900}
                db.execute("INSERT INTO markets VALUES (?,?,?,?)",
                           (market, json.dumps(meta), "UP", start+960))
                for delta, down in ((0, .95), (2, .95), (4, .60)):
                    book = lambda p: {"asks": [{"price": p, "size": 100}], "bids": []}
                    snap = {**meta, "market": market, "ts": start+delta, "fee_rate": .05,
                            "up": book(.1), "down": book(down)}
                    db.execute("INSERT INTO snapshots VALUES (?,?,?)",
                               (market, start+delta, json.dumps(snap)))
            db.commit()
            db.close()
            plain = run([path], ("prearmed",), ("base",))
            saved = run([path], ("prearmed",), ("base",), checkpoint_path=checkpoint)
            resumed = run([path], ("prearmed",), ("base",), checkpoint_path=checkpoint, resume=True)
            self.assertEqual(plain["portfolios"], saved["portfolios"])
            self.assertEqual(plain["portfolios"], resumed["portfolios"])
            self.assertEqual(plain["portfolios"]["prearmed/base"]["closed_trades"], 2)
            self.assertGreater(plain["portfolios"]["prearmed/base"]["ending_cost_basis_equity"], 25)
            with self.assertRaises(ValueError):
                run([path], ("experimental_risk",), ("base",), checkpoint_path=checkpoint, resume=True)


if __name__ == "__main__":
    unittest.main()
