import unittest
from scripts.evaluate_daily_target import evaluate_portfolios


class DailyTargetTests(unittest.TestCase):
    def test_calendar_days_include_losses_and_zero_days(self):
        report = {"portfolios":{"base":{"daily":{"a":{"pnl":4,"trades":1},
                    "b":{"pnl":-1,"trades":1},"c":{"pnl":0,"trades":0}}}}}
        result = evaluate_portfolios(report)["portfolios"]["base"]
        self.assertEqual(result["mean"], 1)
        self.assertEqual(result["days_meeting_target"], 1)
        self.assertFalse(result["all_days_meet_target"])
        self.assertEqual(result["zero_trade_days"], 1)

    def test_invalid_target(self):
        with self.assertRaises(ValueError):
            evaluate_portfolios({"portfolios":{}}, 0)
