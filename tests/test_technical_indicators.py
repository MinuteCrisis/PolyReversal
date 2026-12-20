import unittest

from polyreversal.technical_indicators import calculate, observed_bars
from polyreversal.indicator_report import summarize
from polyreversal.models import Book, Snapshot


class TechnicalIndicatorTests(unittest.TestCase):
    def test_monotonic_wilder_indicators(self):
        bars = [{"high": x+1, "low": x-1, "close": x, "volume": 2}
                for x in range(10, 20)]
        result = calculate(bars, opening=14, period=3)
        self.assertEqual(result["rsi"], 100)
        self.assertAlmostEqual(result["atr"], 2)
        self.assertAlmostEqual(result["adx"], 100)
        self.assertEqual(result["opening_crossings"], 1)
        self.assertAlmostEqual(result["vwap"], 18)

    def test_flat_and_missing_inputs(self):
        bars = [{"high": 10, "low": 10, "close": 10} for _ in range(8)]
        result = calculate(bars, period=3)
        self.assertEqual(result["rsi"], 50)
        self.assertEqual(result["adx"], 0)
        self.assertIsNone(result["vwap"])
        self.assertIsNone(calculate(bars[:2], period=3)["atr"])

    def test_observed_bars_and_invalid_data(self):
        bars = observed_bars([(0, 10), (3, 12), (21, 11)])
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[0]["high"], 12)
        with self.assertRaises(ValueError):
            observed_bars([(3, 10), (2, 11)])
        with self.assertRaises(ValueError):
            calculate([{"high": 10, "low": 9, "close": 11}])

    def test_report_uses_latest_market_and_source(self):
        book = Book(())
        rows = [Snapshot(m, "BTC", t, 0, 900, book, book, .01, p, 10, source)
                for m,t,p,source in [("m", 1, 10, "proxy"), ("m", 2, 11, "chainlink"),
                                     ("m", 3, 12, "chainlink")]]
        report = summarize(rows, 4, seconds=2, period=2)["BTC"]
        self.assertEqual(report["observations"], 2)
        self.assertEqual(report["source"], "chainlink")
