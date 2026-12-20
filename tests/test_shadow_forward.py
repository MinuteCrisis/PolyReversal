import unittest
from unittest.mock import patch

from polyreversal.collector import COINS
from polyreversal.shadow_forward import DAY, evaluate, freeze
from polyreversal.simulator import Config


class ShadowForwardTests(unittest.TestCase):
    @patch("polyreversal.shadow_forward.config_from", return_value=Config())
    @patch("polyreversal.shadow_forward.identity", return_value="hash")
    def test_freeze_and_collecting(self, identity, config):
        manifest = freeze(None, "adaptive", 100)
        self.assertEqual(manifest["start"], DAY)
        self.assertEqual(manifest["end"]-manifest["start"], 30*DAY)
        result = evaluate(None, manifest, 2*DAY)
        self.assertEqual(result["status"], "collecting")
        self.assertFalse(result["statistical_gate_passed"])
        manifest["signature"] = "changed"
        self.assertEqual(evaluate(None, manifest, 2*DAY)["status"], "invalidated")

    @patch("polyreversal.shadow_forward.config_from", return_value=Config())
    @patch("polyreversal.shadow_forward.identity", return_value="hash")
    @patch("polyreversal.shadow_forward.replay")
    @patch("polyreversal.shadow_forward.coverage")
    def test_gate_requires_coverage_and_improvement(self, coverage, replay, identity, config):
        manifest = freeze(None, "adaptive", 100)
        start, end = manifest["start"], manifest["end"]
        def model(pnl):
            return {"trade_details": [{"pnl": pnl, "timeline": [
                {"ts": d*DAY+10, "state": "FIRST_ORDER_PENDING"},
                {"ts": d*DAY+20, "state": "COMPLETED"}]}
                for d in range(start//DAY, end//DAY)], "open_positions": []}
        replay.return_value = {"models": {"candidate": model(3), "control": model(1)}}
        coverage.return_value = {str(d): dict.fromkeys(COINS, 1)
                                 for d in range(start//DAY, end//DAY)}
        self.assertTrue(evaluate(None, manifest, end+100)["statistical_gate_passed"])
        coverage.return_value[str(start//DAY)]["BTC"] = .5
        self.assertFalse(evaluate(None, manifest, end+100)["statistical_gate_passed"])
        coverage.return_value[str(start//DAY)]["BTC"] = 1
        replay.return_value["models"]["control"] = model(4)
        self.assertFalse(evaluate(None, manifest, end+100)["statistical_gate_passed"])
