import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

from polyreversal import forward_stress_gate as gate
from polyreversal.forward_gate import DAY
from test_daily_budget_shadow import make_source


def models(candidate, control):
    def model(pnl):
        return {"trade_details": [{"pnl": pnl, "timeline": [
            {"ts": day*DAY+1}, {"ts": day*DAY+2, "state": "COMPLETED"}]}
            for day in range(1, 31)], "open_positions": []}
    return {"models": {"candidate": model(candidate), "control": model(control)}}


class ForwardStressGateTests(unittest.TestCase):
    def test_summary_requires_positive_profit_and_improvement(self):
        self.assertTrue(gate.summarize(models(2, 1), DAY, 31*DAY)["passed"])
        self.assertFalse(gate.summarize(models(1, 2), DAY, 31*DAY)["passed"])
        self.assertFalse(gate.summarize(models(-1, -2), DAY, 31*DAY)["passed"])
        data = models(2, 1)
        data["models"]["candidate"]["open_positions"].append({"timeline": [{"ts": DAY+5}]})
        self.assertFalse(gate.summarize(data, DAY, 31*DAY)["passed"])

    def test_stress_and_coverage_both_required(self):
        manifest = {"start": DAY, "end": 31*DAY}
        frozen = {"base_manifest": manifest, "base_digest": gate.digest(manifest),
                  "implementation": gate.implementation(), "frozen_at": 100}
        with patch.object(gate.base, "evaluate", return_value={
                "status": "window_complete", "statistical_gate_passed": True}), \
             patch.object(gate, "measure", return_value={"low_coverage_days": []}) as coverage, \
             patch.object(gate, "replay", return_value=models(2, 1)) as replay:
            self.assertTrue(gate.evaluate(None, frozen, 31*DAY)["passed"])
            self.assertEqual(replay.call_count, 2)
            coverage.return_value = {"low_coverage_days": ["1"]}
            self.assertFalse(gate.evaluate(None, frozen, 31*DAY)["passed"])
            coverage.return_value = {"low_coverage_days": []}
            replay.return_value = models(-1, 1)
            self.assertFalse(gate.evaluate(None, frozen, 31*DAY)["passed"])
        frozen["base_manifest"]["end"] += DAY
        self.assertEqual(gate.evaluate(None, frozen, 31*DAY)["status"], "invalidated")

    def test_stressed_replay_on_recorded_fixture(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"source.sqlite"
            make_source(path)
            with closing(sqlite3.connect(path)) as db:
                for scenario in gate.SCENARIOS:
                    result = gate.replay(db, {"candidate": "prearmed", "start": 0, "end": DAY},
                                         DAY+1000, scenario)
                    self.assertEqual(set(result["models"]), {"candidate", "control"})
                    for model in result["models"].values():
                        self.assertIn("net_profit", model)
                        json.dumps(model, allow_nan=False)

    def test_no_late_freeze(self):
        manifest = {"start": DAY}
        with patch.object(gate.base, "evaluate", return_value={"status": "collecting"}):
            with self.assertRaises(ValueError):
                gate.freeze(None, manifest, DAY)

