import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from polyreversal.shadow_breakdown import read


class ShadowBreakdownTests(unittest.TestCase):
    def test_reads_realized_and_open_positions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"shadow.sqlite"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE shadow (id INTEGER PRIMARY KEY, payload TEXT)")
                data = {"watermark": 100, "models": {"candidate": {"starting": 25, "ending": 26}},
                        "checkpoints": {"candidate": {"trades": [{"pnl": 2}, {"pnl": -1}],
                                                      "positions": {"m": {}}}}}
                db.execute("INSERT INTO shadow VALUES (1,?)", (json.dumps(data),))
            result = read(path)["models"]["candidate"]
            self.assertEqual(result["gross_wins"], 2)
            self.assertEqual(result["gross_losses"], -1)
            self.assertEqual(result["realized_pnl"], 1)
            self.assertEqual(result["open_positions"], 1)
