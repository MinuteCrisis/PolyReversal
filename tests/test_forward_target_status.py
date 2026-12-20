import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from scripts.forward_target_status import inspect


class ForwardTargetTests(unittest.TestCase):
    def test_reads_paper_state_without_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"paper.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT)")
                data = {"models":{"base":{"starting":25,"ending":27,"net_profit":2,
                         "daily":{"2026-01-01":2},"open_positions":[]}}}
                db.execute("INSERT INTO settings VALUES (?,?)", ("bot_report",json.dumps(data)))
                db.commit()
            before = path.read_bytes()
            result = inspect(path, now=100)
            self.assertEqual(result["models"]["base"]["days_meeting_target"], 1)
            self.assertEqual(path.read_bytes(), before)
