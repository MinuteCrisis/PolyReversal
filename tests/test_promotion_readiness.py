import unittest

from polyreversal.collector import COINS
from polyreversal.forward_gate import DAY
from polyreversal.promotion_readiness import decide


class PromotionReadinessTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {"start": DAY, "end": 31*DAY, "days": 30}
        self.gate = {"status": "window_complete", "statistical_gate_passed": True}
        self.coverage = {"coverage": {str(d): dict.fromkeys(COINS, .95) for d in range(1, 31)},
                         "low_coverage_days": []}

    def test_complete_and_missing_evidence(self):
        self.assertTrue(decide(self.gate, self.coverage, self.manifest, 31*DAY)["promotion_evidence_passed"])
        self.assertFalse(decide(self.gate, None, self.manifest, 31*DAY)["promotion_evidence_passed"])
        self.assertFalse(decide(self.gate, self.coverage, self.manifest, 30*DAY)["promotion_evidence_passed"])
        self.assertFalse(decide({"status": "collecting"}, self.coverage, self.manifest,
                                31*DAY)["promotion_evidence_passed"])

    def test_missing_day_or_coin_cannot_pass(self):
        del self.coverage["coverage"]["1"]
        self.coverage["coverage"]["99"] = dict.fromkeys(COINS, .95)
        self.assertFalse(decide(self.gate, self.coverage, self.manifest, 31*DAY)["promotion_evidence_passed"])
        del self.coverage["coverage"]["99"]
        self.coverage["coverage"]["1"] = dict.fromkeys(COINS[:-1], .95)
        self.assertFalse(decide(self.gate, self.coverage, self.manifest, 31*DAY)["promotion_evidence_passed"])

    def test_low_coverage_cannot_pass(self):
        self.coverage["coverage"]["1"][COINS[0]] = .79
        self.assertFalse(decide(self.gate, self.coverage, self.manifest, 31*DAY)["promotion_evidence_passed"])
