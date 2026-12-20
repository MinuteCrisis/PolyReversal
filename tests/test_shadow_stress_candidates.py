import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from polyreversal.daily_budget_shadow import identity
from polyreversal.shadow_stress import CANDIDATES, execute, run, trade_attribution
from polyreversal.simulator import Config


class ShadowStressCandidateTests(unittest.TestCase):
    def test_fee_proxy_is_scoped_to_stress(self):
        from polyreversal import simulator

        class Probe:
            def __init__(self, config):
                pass

            def run(self):
                return simulator.fill_fee([(.333, 1)], .05)

        original = simulator.fill_fee
        rounded = execute(Probe, Config(), "fee_queue_proxy")
        self.assertEqual(rounded, .01111)
        self.assertIs(simulator.fill_fee, original)
        self.assertNotEqual(execute(Probe, Config(), "base"), rounded)

    def test_trade_attribution_reconciles_and_marks_unmatched(self):
        base = [{"market": "a", "pnl": 2}, {"market": "b", "pnl": -1},
                {"market": "a", "pnl": 1}]
        stress = [{"market": "a", "pnl": -2}, {"market": "c", "pnl": 4}]
        result = trade_attribution(base, stress)
        self.assertEqual(result["realized_delta"], 0)
        self.assertEqual([r["market"] for r in result["markets"]], ["a", "b", "c"])
        self.assertEqual([r["status"] for r in result["markets"]],
                         ["both_closed", "base_only_closed", "stress_only_closed"])

    def test_candidates_verify_identity_and_base_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/"source.sqlite"
            state = Path(folder)/"state.sqlite"
            config = Config()
            with closing(sqlite3.connect(source)) as db, db:
                db.execute("CREATE TABLE settings(key TEXT, value TEXT)")
                db.execute("CREATE TABLE markets(id TEXT, outcome TEXT, resolved_at REAL)")
                db.execute("INSERT INTO settings VALUES (?,?)", ("bot_settings", json.dumps(
                    {"variants": {"drawdown_control": asdict(config)}})))
            for name, (_, filename, _) in CANDIDATES.items():
                with closing(sqlite3.connect(state)) as db, db:
                    db.execute("CREATE TABLE IF NOT EXISTS shadow(id INTEGER, payload TEXT)")
                    db.execute("DELETE FROM shadow")
                    db.execute("INSERT INTO shadow VALUES (1,?)", (json.dumps({
                        "signature": identity(config, filename), "start": 1, "watermark": 1,
                        "models": {name: {"net_profit": 0}}}),))
                result = run(source, state, candidate=name)
                self.assertTrue(result["base_replay_matches_saved"])
                self.assertIn(name+"/severe", result["policies"])
            with self.assertRaises(ValueError):
                run(source, state, candidate="unknown")
