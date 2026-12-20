import unittest
import json

from polyreversal.research import demo
from polyreversal.sequential_research import (FAMILIES, ReferenceIndex, decision, fit_grouped,
    passage_probability, probability, select, sequential_features)
from polyreversal.simulator import Config, Simulator


class SequentialTests(unittest.TestCase):
    def test_checkpointed_sequence_matches_full_replay(self):
        rows, outcomes = demo()
        keys = FAMILIES["book"]
        weights = [0.0]*len(keys)
        weights[keys.index("remaining")] = -4
        model = {"schema": list(keys), "means": [0]*len(keys), "scales": [1]*len(keys),
                 "weights": weights, "bias": 2.5}
        artifact = {"model": model, "threshold": .5, "mode": "research_shadow_only",
                    "settings": {"stride": 30, "max_age": 15, "cross_asset": True}}
        times = {s.market: s.end+60 for s in rows}
        cut = rows[0].start+400
        end = max(s.end for s in rows)+100
        first = Simulator(sequence=artifact).run([s for s in rows if s.ts <= cut], outcomes,
            as_of=cut, resolution_times=times, save_checkpoint=True)
        checkpoint = json.loads(json.dumps(first["checkpoint"]))
        resumed = Simulator(sequence=artifact).run([s for s in rows if s.ts > cut], outcomes,
            as_of=end, resolution_times=times, checkpoint=checkpoint, save_checkpoint=True)
        full = Simulator(sequence=artifact).run(rows, outcomes, as_of=end, resolution_times=times)
        self.assertAlmostEqual(resumed["net_profit"], full["net_profit"])
        self.assertEqual(resumed["trade_details"], full["trade_details"])
        with self.assertRaises(ValueError):
            Simulator().run([], outcomes, as_of=end, checkpoint=checkpoint)

    def test_barrier_probability(self):
        self.assertEqual(passage_probability(0, 0), 1)
        self.assertAlmostEqual(passage_probability(1, 0), .3173105, places=6)
        self.assertGreater(passage_probability(1, 1), passage_probability(1, -1))
        self.assertLess(passage_probability(2, 0), passage_probability(1, 0))

    def test_cross_asset_is_asof_and_stale_data_is_missing(self):
        index = ReferenceIndex([("BTC", 0, 100, "a"), ("BTC", 10, 110, "a"),
                                ("BTC", 20, 900, "a")])
        self.assertAlmostEqual(index.change("BTC", 10, 10), __import__("math").log(1.1))
        self.assertIsNone(index.change("BTC", 50, 10))
        self.assertIsNone(index.change("BTC", 5, 10))

    def test_first_qualifying_decision_per_market(self):
        rows = [{"market": "a", "ts": 2}, {"market": "a", "ts": 1},
                {"market": "b", "ts": 1}]
        self.assertEqual(select(rows, [.9, .8, .1], .5), [rows[1]])

    def test_grouped_fit_and_shadow_replay(self):
        rows, outcomes = demo()
        history = [s for s in rows if s.market == rows[0].market]
        eligible = next(i for i,s in enumerate(history)
                        if any(s.book(k).asks and s.book(k).asks[0].price <= .2 for k in ("UP", "DOWN")))
        s = history[eligible]
        side = min((s.book(k).asks[0].price, k) for k in ("UP", "DOWN")
                   if s.book(k).asks and s.book(k).asks[0].price <= .2)[1]
        values = sequential_features(history[:eligible+1], side, s.ts, Config())
        keys = FAMILIES["book"]
        model = {"schema": list(keys), "means": [0]*len(keys), "scales": [1]*len(keys),
                 "weights": [0]*len(keys), "bias": 0}
        artifact = {"model": model, "threshold": .9, "mode": "research_shadow_only",
                    "settings": {"stride": 30, "max_age": 15, "cross_asset": False}}
        self.assertEqual(probability(model, values), .5)
        self.assertEqual(decision(history[:eligible+1], side, artifact, Config()), .5)
        self.assertEqual(Simulator(sequence=artifact).run(rows, outcomes)["trades"], 0)
        artifact["threshold"] = .1
        self.assertEqual(Simulator(sequence=artifact).run(rows, outcomes)["trades"],
                         Simulator().run(rows, outcomes)["trades"])
        sample = [{"market": str(i//2), "features": values, "success": bool(i % 2)}
                  for i in range(8)]
        fitted = fit_grouped(sample, steps=5, keys=keys)
        self.assertTrue(0 <= probability(fitted, values) <= 1)
