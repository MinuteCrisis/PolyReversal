import json
import sqlite3
import unittest
from dataclasses import asdict, replace

from polyreversal.fixed_portfolio_eval import evaluate, fee_rates, PRESETS, STRESSES
from polyreversal.research import demo


class FixedEvalTests(unittest.TestCase):
    def test_fee_scenarios_are_explicit(self):
        self.assertIsNone(fee_rates("recorded", ("BTC", "ETH")))
        self.assertEqual(fee_rates("current_category", ("BTC", "ETH")),
                         {"BTC": .05, "ETH": .01})
        self.assertEqual(fee_rates("zero", ("BTC",)), {"BTC": 0})
        with self.assertRaises(ValueError):
            fee_rates("unknown", ("BTC",))

    def test_chronological_blocks(self):
        rows, outcomes = demo()
        with sqlite3.connect(":memory:") as db:
            db.executescript("""CREATE TABLE markets(id TEXT,payload TEXT,outcome TEXT,resolved_at REAL);
                CREATE TABLE snapshots(ts REAL,market TEXT,payload TEXT);""")
            by_market = {s.market:s for s in rows}
            db.executemany("INSERT INTO markets VALUES (?,?,?,?)", [
                (m, json.dumps({"start": s.start, "coin": s.coin}), outcomes[m], s.end+60)
                for m,s in by_market.items()])
            db.executemany("INSERT INTO snapshots VALUES (?,?,?)",
                           [(s.ts,s.market,json.dumps(asdict(s))) for s in rows])
            result = evaluate(db, max(s.end for s in rows)+100, coins=sorted({s.coin for s in rows}))
        self.assertEqual(result["status"], "evaluated")
        blocks = result["blocks"]
        self.assertEqual(blocks["early"]["end"], blocks["middle"]["start"])
        self.assertEqual(blocks["middle"]["end"], blocks["late"]["start"])
        for block in blocks.values():
            self.assertEqual(len(block["policies"]), len(PRESETS)*len(STRESSES))
            self.assertTrue(all(r["starting"] == 25 for r in block["policies"].values()))
