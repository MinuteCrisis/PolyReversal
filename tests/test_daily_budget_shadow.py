import json
import sqlite3
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from polyreversal.daily_budget_shadow import update
from polyreversal.adaptive_hedge_simulator import AdaptiveHedgeSimulator
from polyreversal.shadow_loss_audit import run as audit_shadow
from polyreversal.simulator import Config


def make_source(path):
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE markets(id TEXT PRIMARY KEY,outcome TEXT,resolved_at REAL);
        CREATE TABLE snapshots(market TEXT,ts REAL,payload TEXT);
    """)
    db.execute("INSERT INTO settings VALUES (?,?)", ("bot_settings", json.dumps(
        {"variants": {"drawdown_control": asdict(replace(Config(), controller="drawdown"))}})))
    db.execute("INSERT INTO markets VALUES ('m','UP',960)")
    for ts, up, down in [(10,.2,.8),(12,.2,.8),(20,.8,.2),(22,.8,.2)]:
        def book(p):
            return {"asks": [{"price": p, "size": 100}],
                    "bids": [{"price": max(.01,p-.01), "size": 100}]}
        payload = dict(market="m", coin="BTC", ts=ts, start=0, end=900,
                       fee_rate=.01, up=book(up), down=book(down))
        db.execute("INSERT INTO snapshots VALUES (?,?,?)", ("m", ts, json.dumps(payload)))
    db.commit()
    db.close()


class DailyBudgetShadowTests(unittest.TestCase):
    def test_incremental_matches_single_replay(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d)/"source.sqlite"
            first, second = Path(d)/"a.sqlite", Path(d)/"b.sqlite"
            make_source(source)
            update(source, first, now=10)
            update(source, second, now=10)
            update(source, first, now=25)
            actual = update(source, first, now=1000)
            expected = update(source, second, now=1000)
            self.assertEqual(actual["models"], expected["models"])
            self.assertEqual(actual["models"]["control"]["trades"], 1)

    def test_source_cannot_be_state(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"source.sqlite"
            make_source(p)
            with self.assertRaises(ValueError):
                update(p, p, now=10)

    def test_adaptive_state_has_separate_identity(self):
        with tempfile.TemporaryDirectory() as d:
            source, state = Path(d)/"source.sqlite", Path(d)/"state.sqlite"
            make_source(source)
            options = dict(candidate_factory=AdaptiveHedgeSimulator,
                           candidate_file="adaptive_hedge_simulator.py", candidate_name="adaptive")
            update(source, state, now=10, **options)
            result = update(source, state, now=1000, **options)
            self.assertIn("adaptive", result["models"])
            with self.assertRaises(ValueError):
                update(source, state, now=1000)

    def test_shadow_losses_are_audited(self):
        with tempfile.TemporaryDirectory() as d:
            source, state = Path(d)/"source.sqlite", Path(d)/"state.sqlite"
            make_source(source)
            update(source, state, now=10)
            update(source, state, now=1000)
            db = sqlite3.connect(state)
            payload = json.loads(db.execute("SELECT payload FROM shadow").fetchone()[0])
            payload["checkpoints"]["control"]["trades"].append(
                {"market": "m", "coin": "BTC", "pnl": -1, "timeline": []})
            db.execute("UPDATE shadow SET payload=?", (json.dumps(payload),))
            db.commit()
            db.close()
            result = audit_shadow(source, state)
            self.assertEqual(result["models"]["control"]["losses"], 1)
            self.assertEqual(result["models"]["control"]["trades"][0]["cause_hypothesis"],
                             "missing_entry_evidence")
