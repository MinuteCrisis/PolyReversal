import unittest

from polyreversal.models import Book, Level, Snapshot
from polyreversal.settlement_value_hedge import evaluate, fit, opportunity_audit, probability, result, state


def snap(ts=300, bid=.69, ask=.71):
    return Snapshot("m", "BTC", ts, 0, 900, Book((Level(ask, 50),), (Level(bid, 50),)),
                    Book((Level(.20, 50),), (Level(.19, 50),)), .01)


def path(ts=300, terminal=1, reward=.7984):
    return {"ts": ts, "available": ts+1000, "cost": .22, "terminal": terminal,
            "nodes": [(snap(), "UP", {"hedge": reward})]}


class SettlementValueHedgeTests(unittest.TestCase):
    def test_probability_and_missing_book(self):
        p = path()
        fitted = fit([p])
        self.assertGreater(probability(snap(), "UP", fitted), .70)
        self.assertIsNone(probability(Snapshot("x", "BTC", 300, 0, 900, Book(()), Book(()), .01),
                                      "UP", fitted))
        with self.assertRaises(ValueError):
            probability(snap(), "UP", fitted, prior=0)

    def test_fixed_value_and_execution_cap(self):
        p = path(terminal=0)
        fitted = ({}, 0)
        self.assertTrue(result(p, fitted, "fixed")[1])
        self.assertTrue(result(p, fitted, "value")[1])
        p["nodes"][0][2]["hedge"] = .2
        self.assertFalse(result(p, fitted, "fixed")[1])
        with self.assertRaises(ValueError):
            result(p, fitted, "unknown")

    def test_veto_and_audit(self):
        p = path(terminal=1)
        p["nodes"] = [(snap(bid=.89, ask=.91), "UP", {"hedge": .7984})]
        value, hedged = result(p, ({}, 0), "value")
        self.assertFalse(hedged)
        self.assertAlmostEqual(value, .78)
        audit = opportunity_audit([p], ({}, 0))
        self.assertEqual(audit["vetoes"], 1)
        self.assertGreater(audit["veto_realized_delta_vs_hedging_at_next_observation"], 0)

    def test_training_purges_unavailable_labels(self):
        self.assertEqual(evaluate([path()])["status"], "insufficient_intervals")
        rows = [path(i*900, i % 2) for i in range(10)]
        for r in rows[:7]:
            r["available"] = 100000
        self.assertEqual(evaluate(rows)["status"], "insufficient_settled_paths")
