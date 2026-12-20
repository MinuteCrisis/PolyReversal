import unittest
from dataclasses import asdict

from polyreversal.predictor import FEATURES, evaluate, fit, mean_reversion, metrics, predict, opportunities
from polyreversal.research import demo
from polyreversal.simulator import Config, Simulator


class PredictorTests(unittest.TestCase):
    def test_fit_and_predict(self):
        rows = [{"features": dict.fromkeys(FEATURES, float(i % 2)), "success": bool(i % 2)}
                for i in range(40)]
        model = fit(rows)
        self.assertGreater(predict(model, rows[1]["features"]), predict(model, rows[0]["features"]))
        self.assertLess(metrics(rows, [predict(model, r["features"]) for r in rows], .5)["brier"], .25)

    def test_small_sample_does_not_claim_probability(self):
        rows, outcomes = demo()
        records = opportunities(rows, outcomes)
        self.assertTrue(records)
        self.assertEqual(evaluate(records[:3])["status"], "insufficient_intervals")

    def test_features_do_not_change_with_future(self):
        from polyreversal.predictor import features
        rows, _ = demo()
        history = [s for s in rows if s.market == rows[0].market]
        self.assertEqual(features(history[:5], "UP"), features((history[:5]+history[5:])[:5], "UP"))

    def test_mean_reverting_trail(self):
        import math
        samples = [(i*2, .5+.3*math.exp(-i*2/20)) for i in range(20)]
        half_life, _, valid = mean_reversion(samples)
        self.assertTrue(valid)
        self.assertGreater(half_life, 0)
        self.assertFalse(mean_reversion([(i, .5) for i in range(20)])[2])

    def test_optional_replay_gate(self):
        rows, outcomes = demo()
        model = {"features": list(FEATURES), "means": [0]*len(FEATURES),
                 "scales": [1]*len(FEATURES), "weights": [0]*len(FEATURES), "bias": 0}
        artifact = {"model": model, "config": asdict(Config()), "threshold": .9}
        result = Simulator(predictor=artifact).run(rows, outcomes)
        self.assertEqual(result["trades"], 0)
        artifact["threshold"] = .1
        self.assertEqual(Simulator(predictor=artifact).run(rows, outcomes)["trades"],
                         Simulator().run(rows, outcomes)["trades"])
        artifact["config"] = {}
        with self.assertRaises(ValueError):
            Simulator(predictor=artifact)

    def test_signal_economics_counts_skips_and_nonfills(self):
        from polyreversal.predictor import signal_economics
        rows = [{"filled": True, "pnl": 2, "success": True},
                {"filled": False, "pnl": 0, "success": False},
                {"filled": True, "pnl": -1, "success": False}]
        result = signal_economics(rows, [.9, .8, .1], .5)
        self.assertEqual(result["selected_unfilled"], 1)
        self.assertEqual(result["skipped"], 1)
        self.assertAlmostEqual(result["net_pnl_per_eligible_signal"], 2/3)
        self.assertEqual(signal_economics(rows, [1]*3, 0)["net_pnl"], 1)

    def test_loss_gate_and_signal_audit(self):
        from polyreversal.predictor import policy_probability
        rows, outcomes = demo()
        records = opportunities(rows, outcomes)
        self.assertTrue(all(len(r["features"]) == len(FEATURES) for r in records))
        self.assertTrue(all("execution_audit" in r and "result" in r for r in records))
        self.assertTrue(any(e["event"] == "entry_fill" for r in records for e in r["execution_audit"]))
        model = {"features": list(FEATURES), "means": [0]*len(FEATURES),
                 "scales": [1]*len(FEATURES), "weights": [0]*len(FEATURES), "bias": 0}
        artifact = {"model": model, "loss_model": model, "max_loss_probability": .4}
        self.assertEqual(policy_probability(artifact, records[0]["features"]), 0)
        artifact["max_loss_probability"] = .6
        self.assertEqual(policy_probability(artifact, records[0]["features"]), .5)

    def test_walk_forward_uses_disjoint_future_blocks(self):
        from unittest.mock import patch
        from polyreversal.predictor import walk_forward
        records = [{"start": i, "available": i+1} for i in range(36)]
        calls = []
        def evaluated(rows, cutoffs):
            calls.append((max(r["start"] for r in rows), cutoffs))
            return {"status": "insufficient_settled_folds"}
        with patch("polyreversal.predictor.evaluate", side_effect=evaluated):
            result = walk_forward(records, initial_train=12, validation=6, test_size=6)
        self.assertEqual(len(result["folds"]), 3)
        self.assertEqual(calls, [(23, (12, 18)), (29, (18, 24)), (35, (24, 30))])
