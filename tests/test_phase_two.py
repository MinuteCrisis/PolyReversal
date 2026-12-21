import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import asdict, replace
from pathlib import Path

from polyreversal.probability_benchmark import scores
from polyreversal.complement_ioc_study import ioc, replay
from polyreversal.directional_portfolio import simulate
from polyreversal.forward_performance_report import report as forward_report
from polyreversal.models import Book, Level
from polyreversal.strategy_forward import update, performance
from polyreversal.simulator import Config
from test_daily_budget_shadow import make_source
from test_simultaneous_pair_study import snap


class PhaseTwoTests(unittest.TestCase):
    def test_scores_and_calibration(self):
        s = scores([(0., 0), (1., 1), (.5, 1)])
        self.assertAlmostEqual(s["brier"], .25/3)
        self.assertEqual(sum(b["count"] for b in s["calibration_bins"]), 3)
        self.assertIsNone(scores([])["log_loss"])
        with self.assertRaises(ValueError):
            scores([(float("nan"), 1)])

    def test_ioc_partial_and_fee(self):
        quantity, cost = ioc(Book((Level(.4, 2), Level(.5, 10))), 5, .4, .05, .5)
        self.assertEqual(quantity, 1)
        self.assertAlmostEqual(cost, .412)

    def test_nonatomic_loss_and_missing(self):
        history = [snap(1, .4, .5), snap(4, .4, .7)]
        result = replay([(history, "DOWN", 1000)])
        self.assertEqual(result["counts"]["partial_or_single"], 1)
        self.assertLess(result["realized_pnl"], 0)
        result = replay([([snap(1, .4, .5)], "UP", 1000)])
        self.assertEqual(result["counts"]["censored"], 1)
        self.assertEqual(result["open_or_censored"], 1)

    def test_directional_settlement_cutoff_and_fees(self):
        signal, execution = snap(1, .2, .8), snap(4, .2, .8)
        candidate = {"signal": signal, "side": "UP", "execution": execution,
                     "outcome": "UP", "resolved": 950}
        pending = simulate([candidate], cutoff=900)
        self.assertEqual(pending["closed"], 0)
        self.assertEqual(pending["open_or_censored"], 1)
        settled = simulate([candidate], cutoff=1000)
        self.assertEqual(settled["closed"], 1)
        self.assertGreater(settled["total_fees"], 0)

    def test_forward_journal_and_freeze(self):
        with tempfile.TemporaryDirectory() as d:
            source, state, artifact = (Path(d)/n for n in ("source.sqlite", "state.sqlite", "policy.json"))
            make_source(source)
            policy = {"mode": "paper_only", "cutoff": -1,
                      "config": asdict(replace(Config(), controller="drawdown")),
                      "model": {"mean": 1, "prior": 20, "groups": {}}, "threshold": 0}
            artifact.write_text(json.dumps(policy), encoding="utf-8")
            update(source, state, artifact, now=10)
            result = update(source, state, artifact, now=1000)
            self.assertEqual(result["models"]["payoff"]["trades"], 1)
            with closing(sqlite3.connect(state)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM signals").fetchone()[0], 1)
                self.assertGreater(db.execute("SELECT count(*) FROM events").fetchone()[0], 0)
                self.assertFalse(performance(db, 0, 990, 86400)["complete"])
                detail = forward_report(db, 1)
                self.assertFalse(detail["complete"])
                self.assertEqual(detail["models"]["payoff"]["closed_trades"], 1)
            policy["threshold"] = 3
            artifact.write_text(json.dumps(policy), encoding="utf-8")
            with self.assertRaises(ValueError):
                update(source, state, artifact, now=1001)


if __name__ == "__main__":
    unittest.main()
