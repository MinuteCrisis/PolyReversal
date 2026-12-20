import json
import sqlite3
import tempfile
import unittest
import urllib.error
from unittest.mock import patch
from contextlib import closing
from pathlib import Path

from polyreversal.ptb_observer import audit, endpoint, fetch


class PTBAuditTests(unittest.TestCase):
    def test_market_dedup_and_opening_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)/"source.sqlite"
            obs = Path(directory)/"obs.sqlite"
            m = {"market": "m", "coin": "BTC", "start": 0, "end": 900,
                 "reference_opening": {"price": 100}}
            with closing(sqlite3.connect(source)) as db, db:
                db.execute("CREATE TABLE markets(id TEXT,payload TEXT,outcome TEXT)")
                db.execute("INSERT INTO markets VALUES (?,?,?)", ("m", json.dumps(m), "DOWN"))
            with closing(sqlite3.connect(obs)) as db, db:
                db.execute("CREATE TABLE observations(market TEXT,received REAL,payload TEXT)")
                for t, opening, completed in [(10, 99, False), (950, 101, True), (960, 102, True)]:
                    row = dict(m, received=t, open=opening, close=103, completed=completed)
                    db.execute("INSERT INTO observations VALUES (?,?,?)", ("m", t, json.dumps(row)))
            result = audit(source, obs)
            self.assertEqual(result["counts"]["compared_markets"], 1)
            self.assertEqual(result["counts"]["mismatches"], 1)
            self.assertAlmostEqual(result["markets"][0]["opening_drift_bps"], 3/99*10000)
            self.assertAlmostEqual(result["markets"][0]["reference_open_difference_bps"], 200)

    def test_endpoint_rejects_wrong_window(self):
        with self.assertRaises(ValueError):
            endpoint("BTC", 1, 901)

    def test_http_denial_is_reported(self):
        error = urllib.error.HTTPError("https://example.invalid", 403, "Forbidden", {}, None)
        with patch("polyreversal.ptb_observer.urllib.request.urlopen", side_effect=error):
            result = fetch({"market": "m", "coin": "BTC", "start": 0, "end": 900})
        self.assertEqual(result["http_status"], 403)
