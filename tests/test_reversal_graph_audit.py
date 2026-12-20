import unittest
import json
import sqlite3
from dataclasses import asdict, replace

from polyreversal.models import Book, Level, Snapshot
from polyreversal.reversal_graph_audit import inspect, pair_cost_details, reconcile_candidate, failure_attribution
from polyreversal.simulator import Config


def history(points):
    def book(p):
        return Book((Level(p, 100),), (Level(max(.001, p-.001), 100),))
    return [Snapshot("m", "BTC", t, 0, 900, book(up), book(down), .01,
                     ref, 100, "binance_spot") for t, up, down, ref in points]


class GraphTests(unittest.TestCase):
    def test_attribution_distinguishes_known_and_unknown_risk(self):
        rows = history([(10,.3,.7,100), (800,.3,.7,100)])
        events = [{"event": "risk_or_time_blocked", "ts": t} for t in (10, 800)]
        events.append({"event": "reserve_blocked", "ts": 800})
        causes = [x["cause"] for x in failure_attribution(rows, events, [], [], Config())]
        self.assertEqual(causes, ["risk_or_portfolio_state_unrecorded",
                                  "insufficient_remaining_time", "capital_reservation_failure"])

    def test_reconstruct_checks_raw_prices_and_rejects_wrong_cost(self):
        rows = history([(10,.3,.7,100), (12,.2,.8,100),
                        (100,.8,.3,100), (102,.9,.1,100)])
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE markets(id TEXT, payload TEXT)")
            db.execute("CREATE TABLE snapshots(market TEXT, ts REAL, payload TEXT)")
            db.execute("INSERT INTO markets VALUES (?,?)",
                       ("m", json.dumps({"up_id": "u", "down_id": "d"})))
            for row in rows:
                db.execute("INSERT INTO snapshots VALUES (?,?,?)",
                           ("m", row.ts, json.dumps(asdict(row))))
            candidate = {"first_side": "UP", "first_signal_ts": 10, "first_fill_ts": 12,
                         "second_signal_ts": 100, "second_fill_ts": 102, "quantity": 5,
                         "pair_cost_per_share": .2+.1+.01*(.2*.8+.1*.9)}
            result = reconcile_candidate(db, "m", candidate)
            self.assertEqual(result["status"], "passed")
            candidate["pair_cost_per_share"] = .05
            self.assertIn("reported_cost_mismatch", reconcile_candidate(db, "m", candidate)["errors"])

    def test_pair_cost_reconciles_actual_fills_not_signal_asks(self):
        rows = history([(10,.30,.70,100), (12,.20,.80,100),
                        (100,.80,.30,100), (102,.90,.10,100)])
        result = inspect(rows, Config(), as_of=102)
        candidate = result["best_execution_candidate"]
        self.assertIsNotNone(candidate)
        self.assertAlmostEqual(candidate["pair_cost_per_share"],
            candidate["first_cost_per_share"] + candidate["second_cost_per_share"])
        for leg in ("first", "second"):
            self.assertTrue(candidate[leg + "_fills"])
            self.assertGreaterEqual(candidate["pair_cost_per_share"],
                                    candidate[leg + "_cost_per_share"])

    def test_nonnegative_cost_invariant(self):
        for first in (0, .01, .2, 5):
            for second in (0, .01, .2, 5):
                costs = pair_cost_details(first, second, 5)
                self.assertGreaterEqual(costs["pair_cost_per_share"],
                                        max(costs["first_cost_per_share"], costs["second_cost_per_share"]))
        with self.assertRaises(ValueError):
            pair_cost_details(-1, 2, 5)
        with self.assertRaises(ValueError):
            pair_cost_details(1, 2, 0)

    def test_sequential_swing_is_found_even_when_entry_rule_skips(self):
        rows = history([(10,.3,.7,99), (12,.3,.7,99), (100,.7,.3,101), (102,.7,.3,101)])
        r = inspect(rows, Config(), "UP", 960, 1000)
        self.assertTrue(r["desirable"])
        self.assertTrue(r["latency_depth_candidate"])
        self.assertTrue(r["opportunity_funnel"]["B_profitable_quoted_pair"])
        self.assertTrue(r["opportunity_funnel"]["C_depth_supported_pair"])
        self.assertFalse(r["opportunity_funnel"]["G_isolated_completed_pair"])
        self.assertIn("entry_rule_or_size_or_time", r["isolated_baseline"]["diagnostic_reasons"])

    def test_directional_reference_is_not_a_reversal(self):
        rows = history([(10,.5,.5,99), (12,.5,.5,98), (100,.5,.5,97), (102,.5,.5,96)])
        r = inspect(rows, Config(), as_of=102)
        self.assertFalse(r["desirable"])
        self.assertFalse(r["reference_reversal"])

    def test_reference_reversal_can_lack_profitable_execution(self):
        rows = history([(10,.5,.5,99), (12,.5,.5,99), (100,.5,.5,101), (102,.5,.5,101)])
        r = inspect(rows, Config(), as_of=102)
        self.assertTrue(r["reference_reversal"])
        self.assertFalse(r["latency_depth_candidate"])
        self.assertIn("no_profitable_sequential_fill_candidate", r["isolated_baseline"]["diagnostic_reasons"])

    def test_future_samples_are_excluded(self):
        rows = history([(10,.3,.7,99), (12,.3,.7,99), (100,.7,.3,101), (102,.7,.3,101)])
        self.assertFalse(inspect(rows, Config(), as_of=12)["desirable"])
