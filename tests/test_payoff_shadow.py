import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from polyreversal.payoff_shadow import update
from polyreversal.payoff_forward_audit import run as audit, closed_statistics
from polyreversal.simulator import Config
from test_daily_budget_shadow import make_source


class PayoffShadowTests(unittest.TestCase):
    def test_closed_statistics_preserves_unfilled_signal_denominator(self):
        trades = [{"pnl": p, "timeline": [{"state": "COMPLETED", "ts": i+1}]}
                  for i, p in enumerate((-1, -2, 4, -3))]
        result = closed_statistics(trades, 8)
        self.assertEqual(result["longest_losing_streak"], 2)
        self.assertEqual(result["largest_loss"], -3)
        self.assertEqual(result["realized_per_eligible_signal"], -0.25)

    def test_audit_reconciles_closed_trades(self):
        with tempfile.TemporaryDirectory() as d:
            source, state, artifact = (Path(d)/name for name in ("source.sqlite", "state.sqlite", "policy.json"))
            make_source(source)
            artifact.write_text(json.dumps({"mode": "paper_only", "cutoff": -1,
                "config": asdict(replace(Config(), controller="drawdown")),
                "model": {"mean": 1, "prior": 20, "groups": {}}, "threshold": 0}), encoding="utf-8")
            update(source, state, artifact, now=10)
            update(source, state, artifact, now=1000)
            result = audit(source, state, artifact)
            self.assertEqual(result["counts"]["first_signals"], 1)
            self.assertEqual(result["counts"]["estimated_accept"], 1)
            self.assertEqual(result["accounting"]["payoff"]["status"], "passed")
            self.assertIn("BTC", result["research_by_coin"])
            self.assertIn("payoff", result["signals"][0]["closed_portfolio_trades"])

    def test_incremental_and_single_replay_match(self):
        with tempfile.TemporaryDirectory() as d:
            source, artifact = Path(d)/"source.sqlite", Path(d)/"policy.json"
            make_source(source)
            config = asdict(replace(Config(), controller="drawdown"))
            artifact.write_text(json.dumps({"mode": "paper_only", "cutoff": -1, "config": config,
                "model": {"mean": 1, "prior": 20, "groups": {}}, "threshold": 0}), encoding="utf-8")
            first, second = Path(d)/"a.sqlite", Path(d)/"b.sqlite"
            update(source, first, artifact, now=10)
            update(source, second, artifact, now=10)
            update(source, first, artifact, now=25)
            actual = update(source, first, artifact, now=1000)
            expected = update(source, second, artifact, now=1000)
            self.assertEqual(actual["models"], expected["models"])
            self.assertEqual(actual["models"]["baseline"]["trades"], 1)
            self.assertEqual(actual["models"]["payoff"]["trades"], 1)
            changed = json.loads(artifact.read_text(encoding="utf-8"))
            changed["threshold"] = 2
            artifact.write_text(json.dumps(changed), encoding="utf-8")
            with self.assertRaises(ValueError):
                update(source, first, artifact, now=1001)

    def test_state_cannot_overwrite_source(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d)/"source.sqlite"
            make_source(source)
            with self.assertRaises(ValueError):
                update(source, source, Path(d)/"missing.json", now=10)
