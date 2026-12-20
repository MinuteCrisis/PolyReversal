import unittest

from polyreversal.hedge_survival import incidence, observation


class HedgeSurvivalTests(unittest.TestCase):
    def test_competing_failure_and_censoring(self):
        self.assertAlmostEqual(incidence([(1, "failure"), (2, "hedge"), (3, "censored")]), 1/3)
        self.assertAlmostEqual(incidence([(1, "censored"), (2, "hedge")]), 1)

    def test_terminal_failure_and_horizon(self):
        row = {"filled": True, "success": False, "timeline": [
            {"ts": 10, "state": "WAITING_FOR_REVERSAL"},
            {"ts": 40, "state": "HOLD_TO_SETTLEMENT"},
            {"ts": 100, "state": "COMPLETED"}]}
        self.assertEqual(observation(row, 50), (30, "failure"))
        self.assertEqual(observation(row, 20), (20, "censored"))
        self.assertIsNone(observation({"filled": False}))
