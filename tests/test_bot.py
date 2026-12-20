import tempfile
import json
import unittest
from dataclasses import asdict
from dataclasses import replace
from pathlib import Path

from polyreversal.bot import acquire_lease, advance
from polyreversal.pnl_optimizer import candidates, search
from polyreversal.research import demo
from polyreversal.simulator import Config, Simulator
from polyreversal.store import Store
from polyreversal.tree_export import predict_hist
from polyreversal.allocation import allocation_scale, record_return
from polyreversal.sequential_research import FAMILIES


class BotTests(unittest.TestCase):
    def test_add_research_shadows_preserves_existing_portfolios(self):
        rows, outcomes = demo()
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d)/"paper.sqlite")
            for s in rows:
                store.snapshot(asdict(s))
            times = {}
            for s in rows:
                if s.market not in times:
                    store.market({"market": s.market})
                    store.outcome(s.market, outcomes[s.market])
                    times[s.market] = s.end+60
            with store.db:
                store.db.executemany("UPDATE markets SET resolved_at=? WHERE id=?",
                                     [(t, m) for m,t in times.items()])
            store.set_setting("bot_started", rows[0].start)
            end = max(s.end for s in rows)+100
            before = advance(store, Config(), end)
            after = advance(store, Config(), end, research_shadows=True)
            self.assertEqual(json.dumps(before["models"]["baseline"], sort_keys=True),
                             json.dumps(after["models"]["baseline"], sort_keys=True))
            self.assertIn("ev_gate_shadow", after["models"])
            expected = Simulator(replace(Config(), exit_policy="sell")).run(
                rows, outcomes, as_of=end, resolution_times=times)
            self.assertEqual(json.dumps(after["models"]["sell_exit_shadow"], sort_keys=True),
                             json.dumps(expected, sort_keys=True))
            store.close()

    def test_persistent_portfolios_match_replay(self):
        rows, outcomes = demo()
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d)/"paper.sqlite")
            for s in rows:
                store.snapshot(asdict(s))
            times = {}
            for s in rows:
                if s.market not in times:
                    store.market({"market": s.market})
                    store.outcome(s.market, outcomes[s.market])
                    times[s.market] = s.end+60
            with store.db:
                store.db.executemany("UPDATE markets SET resolved_at=? WHERE id=?",
                                     [(t, m) for m,t in times.items()])
            store.set_setting("bot_started", rows[0].start)
            advance(store, Config(), rows[0].start+400)
            end = max(s.end for s in rows)+100
            result = advance(store, Config(), end)
            expected = Simulator().run(rows, outcomes, as_of=end, resolution_times=times)
            self.assertAlmostEqual(result["models"]["baseline"]["net_profit"], expected["net_profit"])
            self.assertEqual(result["models"]["baseline"]["trades"], expected["trades"])
            adaptive = Simulator(replace(Config(), allocation_mode="adaptive")).run(
                rows, outcomes, as_of=end, resolution_times=times)
            self.assertAlmostEqual(result["models"]["adaptive_allocation"]["net_profit"],
                                   adaptive["net_profit"])
            self.assertEqual(advance(store, Config(), end)["models"]["baseline"]["trades"], expected["trades"])
            acquire_lease(store, end)
            with self.assertRaises(RuntimeError):
                acquire_lease(store, end+1)
            store.close()

    def test_allocation_is_bounded_and_uses_realized_returns(self):
        stats = {}
        self.assertEqual(allocation_scale(stats, "BTC", 20, 1, .5, 1), 1)
        record_return(stats, "BTC", -100, 1)
        self.assertAlmostEqual(allocation_scale(stats, "BTC", 20, 1, .5, 1), 20/21)
        self.assertEqual(allocation_scale(stats, "ETH", 20, 1, .5, 1), 1)
        for _ in range(100):
            record_return(stats, "BTC", -1, 1)
        self.assertEqual(allocation_scale(stats, "BTC", 20, 1, .5, 1), .5)

    def test_add_shadow_without_resetting_existing_portfolios(self):
        rows, outcomes = demo()
        keys = FAMILIES["book"]
        model = {"schema": list(keys), "means": [0]*len(keys), "scales": [1]*len(keys),
                 "weights": [0]*len(keys), "bias": 0}
        sequence = {"model": model, "threshold": .1, "mode": "research_shadow_only",
                    "settings": {"stride": 30, "max_age": 15, "cross_asset": False}}
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d)/"paper.sqlite")
            for s in rows:
                store.snapshot(asdict(s))
            times = {}
            for s in rows:
                if s.market not in times:
                    store.market({"market": s.market})
                    store.outcome(s.market, outcomes[s.market])
                    times[s.market] = s.end+60
            with store.db:
                store.db.executemany("UPDATE markets SET resolved_at=? WHERE id=?",
                                     [(t, m) for m,t in times.items()])
            store.set_setting("bot_started", rows[0].start)
            advance(store, Config(), rows[0].start+400)
            end = max(s.end for s in rows)+100
            result = advance(store, Config(), end, sequence)
            expected = Simulator(sequence=sequence).run(rows, outcomes, as_of=end, resolution_times=times)
            self.assertEqual(result["models"]["sequence_shadow"]["trade_details"], expected["trade_details"])
            self.assertEqual(result["models"]["baseline"]["trades"], expected["trades"])
            with self.assertRaises(ValueError):
                advance(store, Config(), end, {**sequence, "threshold": .9})
            store.close()

    def test_optimizer_grid_and_empty_data(self):
        self.assertEqual(len(list(candidates(Config()))), 48)
        self.assertEqual(search([], {}, {})["status"], "insufficient_intervals")

    def test_portable_tree_prediction(self):
        self.assertAlmostEqual(predict_hist({"base": 0, "trees": [[[0, .5, 1, 2], -1, 1]]}, [.4]),
                               1/(1+__import__("math").exp(1)))
