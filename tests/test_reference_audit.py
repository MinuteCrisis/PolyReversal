import sqlite3
import unittest

from polyreversal.reference_audit import direction, evaluate, spot, twap


class ReferenceAuditTests(unittest.TestCase):
    def test_time_weighted_and_causal(self):
        times = [0, 2, 5, 8, 10, 12]
        prices = [10, 20, 30, 40, 999, 999]
        self.assertEqual(twap(times, prices, 10, window=10, max_age=3),
                         (2*10+3*20+3*30+2*40)/10)
        self.assertEqual(spot(times, prices, 9, max_age=3), 40)

    def test_missing_coverage(self):
        self.assertIsNone(twap([0, 8], [10, 20], 10, window=10, max_age=3))
        self.assertIsNone(spot([0], [10], 6, max_age=5))
        with self.assertRaises(ValueError):
            twap([], [], 10, window=0)

    def test_spot_and_twap_coverage_reported_separately(self):
        with sqlite3.connect(":memory:") as db:
            db.executescript("""CREATE TABLE reference_prices(coin,source,ts,price);
                CREATE TABLE markets(id,payload,outcome);
                INSERT INTO markets VALUES ('m','{"coin":"BTC","start":10,"end":20}','UP');""")
            db.executemany("INSERT INTO reference_prices VALUES ('BTC','binance_spot',?,?)",
                           [(9, 10), (19, 11)])
            result = evaluate(db, horizons=(0,))["horizon_seconds"]["0"]
        self.assertEqual(result["spot_available"], 1)
        self.assertEqual(result["twap_available"], 0)
        self.assertEqual(result["paired"], 0)
        self.assertEqual(direction(1, 1), "UP")
