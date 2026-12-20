import unittest

from polyreversal.twap_forecast import forecast


class TwapForecastTests(unittest.TestCase):
    def test_flat_series(self):
        times = list(range(401))
        prices = [100.0]*len(times)
        self.assertEqual(forecast(times, prices, 350, 380, 99, lookback=100), 1)
        self.assertEqual(forecast(times, prices, 350, 380, 101, lookback=100), 0)

    def test_future_prices_do_not_change_forecast(self):
        times = list(range(401))
        prices = [100+0.01*(i % 7) for i in times]
        changed = prices[:351]+[10000.0]*50
        self.assertEqual(forecast(times, prices, 350, 380, 100, lookback=100),
                         forecast(times, changed, 350, 380, 100, lookback=100))

    def test_missing_history_and_invalid_settings(self):
        self.assertIsNone(forecast([100, 101], [100, 101], 101, 120, 100))
        with self.assertRaises(ValueError):
            forecast([100], [100], 100, 99, 100)
