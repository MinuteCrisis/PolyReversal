import sqlite3
import tempfile
import unittest
from pathlib import Path

from polyreversal.worker_health import inspect


class WorkerHealthTests(unittest.TestCase):
    def test_missing_and_shadow_watermark(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"shadow.sqlite"
            self.assertEqual(inspect(path, 100)["status"], "missing")
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE shadow(id INTEGER PRIMARY KEY,payload TEXT)")
                db.execute("INSERT INTO shadow VALUES(1,?)", ('{"watermark":90}',))
            db.close()
            self.assertEqual(inspect(path, 100, integrity=True)["status"], "ok")
            self.assertEqual(inspect(path, 300)["status"], "stale_or_unknown")
