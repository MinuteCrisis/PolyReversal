import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import asdict, replace
from pathlib import Path

from polyreversal.capital_sensitivity import structural_bound
from polyreversal.feasibility_monitor import coverage, sizing, update, worst_case
from polyreversal.simulator import Config
from polyreversal.strategy_forward import update as forward_update
from test_daily_budget_shadow import make_source


class FeasibilityTests(unittest.TestCase):
    def test_controller_lockout(self):
        config = replace(Config(), controller="drawdown")
        self.assertFalse(structural_bound(config, 25, 25, .2, .05, 5))
        self.assertTrue(structural_bound(config, 24.875, 25, .2, .05, 5))
        self.assertTrue(structural_bound(config, 24, 25, .2, .01, 5))
        cp = {"cash": 24.875, "positions": {}, "peak_equity": 25, "day_open": {}, "daily": {}}
        result = sizing(cp, config, 1000, [5], .05)
        self.assertEqual(result["minimum_checks"][0]["blocking_reason"], "minimum_exceeds_exposure")

    def test_worst_case_uses_unhedged_intermediate_risk(self):
        trade = {"fills": [
            {"ts": 1, "action": "buy", "side": "UP", "quantity": 5, "notional": 1, "fee": .01},
            {"ts": 2, "action": "buy", "side": "DOWN", "quantity": 5, "notional": 2, "fee": .02}]}
        self.assertAlmostEqual(worst_case(trade), 1.01)

    def test_independent_evaluation_survives_portfolio_journal(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source, journal, artifact, state = (root/n for n in ("source.sqlite","journal.sqlite","policy.json","diagnostic.sqlite"))
            make_source(source)
            with closing(sqlite3.connect(source)) as db:
                db.execute("ALTER TABLE markets ADD COLUMN payload TEXT")
                db.execute("UPDATE markets SET payload=? WHERE id='m'", (json.dumps({"market":"m","coin":"BTC","start":0,"end":900,
                    "min_up":5,"min_down":5,"fee_rate":.01}),))
                db.execute("DELETE FROM snapshots")
                for ts in range(10, 900, 5):
                    def book(p):
                        return {"asks":[{"price":p,"size":100}],"bids":[{"price":p-.01,"size":100}]}
                    up, down = (.2,.8) if ts < 20 else (.8,.2)
                    payload = dict(market="m",coin="BTC",ts=ts,start=0,end=900,fee_rate=.01,
                                   up=book(up),down=book(down))
                    db.execute("INSERT INTO snapshots VALUES (?,?,?)", ("m",ts,json.dumps(payload)))
                db.commit()
            config = asdict(replace(Config(), controller="drawdown"))
            artifact.write_text(json.dumps({"mode":"paper_only","cutoff":-1,"config":config,
                "model":{"mean":1,"prior":20,"groups":{}},"threshold":0}),encoding="utf-8")
            forward_update(source, journal, artifact, now=10)
            forward_update(source, journal, artifact, now=1000)
            with closing(sqlite3.connect(journal)) as db:
                before = [db.execute('SELECT count(*) FROM '+table).fetchone()[0]
                          for table in ('signals', 'events', 'closed')]
            forward_update(source, journal, artifact, now=1000)
            with closing(sqlite3.connect(journal)) as db:
                after = [db.execute('SELECT count(*) FROM '+table).fetchone()[0]
                         for table in ('signals', 'events', 'closed')]
            self.assertEqual(before, after)
            result = update(source, journal, state, artifact, now=1000)
            self.assertEqual(result["diagnostic"]["counts"]["evaluated"], 1)
            with closing(sqlite3.connect(state)) as db:
                payload = json.loads(db.execute("SELECT payload FROM diagnostics").fetchone()[0])
                self.assertEqual(payload["base"]["baseline"]["completed_pairs"], 1)
                self.assertGreater(payload["base"]["baseline"]["worst_case_loss"], 0)
            with self.assertRaises(ValueError):
                update(source, journal, source, artifact, now=1000)


if __name__ == "__main__":
    unittest.main()
