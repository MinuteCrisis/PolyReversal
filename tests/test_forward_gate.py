import json
import sqlite3
import unittest
from dataclasses import asdict, replace
from unittest.mock import patch

from polyreversal.build import fingerprint
from polyreversal.collector import COINS
from polyreversal.forward_gate import DAY, confidence, coverage, evaluate, freeze, progress, replay_window
from polyreversal.research import demo
from polyreversal.simulator import Config, Simulator


class ForwardGateTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE markets(id TEXT PRIMARY KEY,payload TEXT);
            CREATE TABLE snapshots(market TEXT,ts REAL);""")
        self.now = 100*DAY+10
        self.state = {"bot_status": "running", "bot_heartbeat": self.now,
            "bot_report": {"started": 90*DAY, "updated": self.now},
            "bot_build_hash": fingerprint(), "bot_settings": {"variants": {
                "baseline": {"entry": .2}, "candidate": {"entry": .3}}}}
        self.save()

    def tearDown(self):
        self.db.close()

    def save(self):
        self.db.executemany("INSERT OR REPLACE INTO settings VALUES (?,?)",
                            [(k, json.dumps(v)) for k,v in self.state.items()])

    def test_freeze_requires_matching_running_build(self):
        manifest = freeze(self.db, "candidate", self.now)
        self.assertEqual(manifest["start"], 101*DAY)
        self.state["bot_build_hash"] = "old"
        self.save()
        with self.assertRaises(ValueError):
            freeze(self.db, "candidate", self.now)

    def test_coverage_unions_overlapping_observations(self):
        self.db.execute("INSERT INTO markets VALUES (?,?)",
                        ("m", json.dumps({"coin": "BTC", "end": DAY})))
        self.db.executemany("INSERT INTO snapshots VALUES (?,?)", [("m", 10), ("m", 12)])
        c = coverage(self.db, 0, DAY, hold=6, coins=("BTC",))
        self.assertAlmostEqual(c["0"]["BTC"], 8/DAY)

    def test_gate_requires_coverage_and_unchanged_policy(self):
        manifest = freeze(self.db, "candidate", self.now)
        end = manifest["end"]
        self.state["bot_heartbeat"] = end+100
        trades = lambda pnl: [{"pnl": pnl, "timeline": [{"ts": manifest["start"]+d*DAY+1},
                    {"ts": manifest["start"]+d*DAY+2, "state": "COMPLETED"}]}
                              for d in range(30)]
        self.state["bot_report"] = {"started": 90*DAY, "updated": end+100, "models": {
            "baseline": {"trade_details": trades(.2), "open_positions": []},
            "candidate": {"trade_details": trades(1), "open_positions": []}}}
        self.save()
        cov = {str(d): dict.fromkeys(COINS, 1) for d in range(101, 131)}
        with patch("polyreversal.forward_gate.coverage", return_value=cov), patch(
                "polyreversal.forward_gate.replay_window", return_value=self.state["bot_report"]):
            self.assertTrue(evaluate(self.db, manifest, end+100)["statistical_gate_passed"])
        with patch("polyreversal.forward_gate.coverage", return_value={
                k: dict.fromkeys(COINS, 0) for k in cov}), patch(
                "polyreversal.forward_gate.replay_window", return_value=self.state["bot_report"]):
            self.assertFalse(evaluate(self.db, manifest, end+100)["statistical_gate_passed"])
        self.state["bot_settings"]["variants"]["candidate"]["entry"] = .4
        self.save()
        self.assertEqual(evaluate(self.db, manifest, end+100)["status"], "invalidated")

    def test_reset_run_invalidates_manifest(self):
        manifest = freeze(self.db, "candidate", self.now)
        self.state["bot_report"]["started"] += 1
        self.save()
        self.assertEqual(evaluate(self.db, manifest, self.now)["status"], "invalidated")
        self.assertEqual(progress(self.db, manifest, self.now)["status"], "invalidated")

    def test_progress_does_not_claim_a_pass(self):
        manifest = freeze(self.db, "candidate", self.now)
        result = progress(self.db, manifest, self.now)
        self.assertEqual(result["status"], "collecting")
        self.assertIsNone(result["statistical_gate_passed"])

    def test_confidence_requires_enough_days(self):
        self.assertIsNone(confidence([1, 2]))
        self.assertEqual(confidence([1]*30), [1, 1])

    def test_window_replays_from_fresh_capital(self):
        rows, outcomes = demo()
        db = sqlite3.connect(":memory:")
        try:
            db.executescript("""CREATE TABLE markets(id TEXT,outcome TEXT,resolved_at REAL);
                CREATE TABLE snapshots(ts REAL,market TEXT,payload TEXT);""")
            times = {s.market: s.end+60 for s in rows}
            db.executemany("INSERT INTO markets VALUES (?,?,?)",
                           [(m, o, times[m]) for m,o in outcomes.items()])
            db.executemany("INSERT INTO snapshots VALUES (?,?,?)",
                           [(s.ts, s.market, json.dumps(asdict(s))) for s in rows])
            config = replace(Config(), controller="drawdown")
            state = {"bot_settings": {"variants": {"baseline": asdict(Config()),
                                                    "candidate": asdict(config)}}}
            end = max(s.end for s in rows)
            result = replay_window(db, state, "candidate",
                                   {"start": min(s.ts for s in rows), "end": end}, end+100)
            expected = Simulator(config).run(rows, outcomes, as_of=end+100, resolution_times=times)
            self.assertAlmostEqual(result["models"]["candidate"]["net_profit"], expected["net_profit"])
            self.assertEqual(result["models"]["candidate"]["trades"], expected["trades"])
        finally:
            db.close()

    def test_unavailable_outcomes_do_not_settle_forward_replay(self):
        rows, outcomes = demo()
        db = sqlite3.connect(":memory:")
        try:
            db.executescript("""CREATE TABLE markets(id TEXT,outcome TEXT,resolved_at REAL);
                CREATE TABLE snapshots(ts REAL,market TEXT,payload TEXT);""")
            end = max(s.end for s in rows)
            db.executemany("INSERT INTO markets VALUES (?,?,?)",
                           [(m, o, end+1000) for m,o in outcomes.items()])
            db.executemany("INSERT INTO snapshots VALUES (?,?,?)",
                           [(s.ts, s.market, json.dumps(asdict(s))) for s in rows])
            state = {"bot_settings": {"variants": {"baseline": asdict(Config())}}}
            result = replay_window(db, state, "baseline",
                                   {"start": min(s.ts for s in rows), "end": end}, end+100)
            model = result["models"]["baseline"]
            self.assertTrue(all(t["reason"] == "pair" for t in model["trade_details"]))
            self.assertGreater(model["trades"], 0)  # Complete pairs need no outcome.
        finally:
            db.close()
