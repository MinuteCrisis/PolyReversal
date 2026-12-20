import csv
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from polyreversal.paper_ledger import export, load


class PaperLedgerTests(unittest.TestCase):
    def test_export_preserves_fills_and_open_positions(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory)/"shadow.sqlite"
            output = Path(directory)/"ledger.csv"
            trade = {"market": "m", "coin": "BTC", "side": "UP", "pnl": -1,
                     "timeline": [{"ts": 2, "state": "COMPLETED"}],
                     "fills": [{"ts": 1, "side": "UP", "leg": "entry", "action": "buy",
                                "quantity": 5, "notional": 1, "fee": .01}]}
            checkpoint = {"trades": [trade], "positions": {"n": {"market": "n", "coin": "ETH"}}}
            with closing(sqlite3.connect(db_path)) as db, db:
                db.execute("CREATE TABLE shadow(id INTEGER PRIMARY KEY, payload TEXT)")
                db.execute("INSERT INTO shadow VALUES (1,?)",
                           (json.dumps({"checkpoints": {"candidate": checkpoint}}),))
            self.assertEqual(export(load(db_path, shadow=True, policy="candidate"), output), 4)
            with output.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([r["event_type"] for r in rows], ["transition", "fill", "closed", "open"])
            self.assertEqual(rows[1]["fee"], "0.01")
            self.assertEqual(rows[2]["pnl"], "-1")
            self.assertEqual(rows[2]["timestamp"], "2")
