import json
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch
from dataclasses import replace
from pathlib import Path
from polyreversal.models import Book, Snapshot, fee, max_buy_price
from polyreversal.simulator import Config, Simulator
from polyreversal.research import demo, split, optimize, ruin_estimate
from polyreversal.features import indicators, ohlc_indicators, score
from polyreversal.store import Store
from polyreversal.stream import LocalBooks


def snap(t, up, down, market="m", size=100):
    def book(p):
        return {"asks": [{"price": p, "size": size}], "bids": [{"price": max(.01,p-.02), "size": size}]}
    return Snapshot.parse(dict(market=market, coin="BTC", ts=t, start=0, end=900,
                               fee_rate=.01, up=book(up), down=book(down)))


class ResearchTests(unittest.TestCase):
    def test_cli_demo(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"demo.json"
            subprocess.run([sys.executable, "-m", "polyreversal", "demo", "--output", str(path)],
                           check=True, capture_output=True, text=True)
            self.assertIn("SYNTHETIC", json.loads(path.read_text())["dataset"])

    def test_book_depth_and_limits(self):
        b = Book.parse({"asks": [{"price": ".3", "size": "2"}, {"price": ".2", "size": "3"}]})
        q, cost = b.fill(10, .25)
        self.assertEqual(q, 3)
        self.assertAlmostEqual(cost, .6)

    def test_simulated_depth_is_not_reused(self):
        from polyreversal.liquidity import LiquidityLedger
        ledger = LiquidityLedger()
        book = Book.parse({"asks":[{"price":.2,"size":3}]})
        ledger.observe("m", "UP", book)
        q, _, fills = ledger.quote("m", "UP", book, 2, .2)
        self.assertEqual(q, 2)
        ledger.commit("m", "UP", fills)
        ledger.observe("m", "UP", book)
        self.assertEqual(ledger.quote("m", "UP", book, 5, .2)[0], 1)
        ledger.observe("m", "UP", Book.parse({"asks":[]}))
        ledger.observe("m", "UP", book)
        self.assertEqual(ledger.quote("m", "UP", book, 5, .2)[0], 3)

    def test_fee(self):
        self.assertAlmostEqual(fee(20, 4, .05), .16)
        p = max_buy_price(.6, .05)
        self.assertAlmostEqual(p+fee(1, p, .05), .6)

    def test_fee_uses_each_match_price(self):
        from polyreversal.models import fill_fee
        self.assertAlmostEqual(fill_fee([(.2, 5), (.8, 5)], .05), .08)
        self.assertLess(fill_fee([(.2, 5), (.8, 5)], .05), fee(10, 5, .05))

    def test_exchange_minimum_blocks_small_orders(self):
        rows = [replace(snap(10,.2,.81), min_up=50), replace(snap(12,.2,.81), min_up=50)]
        self.assertEqual(Simulator().run(rows, {"m":"UP"})["trades"], 0)

    def test_pair_and_latency(self):
        rows = [snap(10,.2,.81), snap(12,.2,.81), snap(20,.8,.2), snap(22,.8,.2)]
        r = Simulator(replace(Config(), latency=2)).run(rows, {"m": "DOWN"})
        self.assertEqual(r["trades"], 1)
        self.assertEqual(r["hedge_completion_rate"], 1)
        self.assertGreater(r["net_profit"], 0)
        states = r["trade_details"][0]["timeline"]
        self.assertEqual(states[1]["ts"], 12)

    def test_failed_hedge_loses_at_settlement(self):
        r = Simulator().run([snap(10,.2,.81), snap(12,.2,.81)], {"m": "DOWN"})
        self.assertLess(r["net_profit"], 0)
        self.assertEqual(r["hedge_completion_rate"], 0)

    def test_sold_position_is_not_a_completed_pair(self):
        config = replace(Config(), exit_policy="sell", max_wait=3)
        rows = [snap(10,.2,.81), snap(12,.2,.81), snap(20,.2,.81), snap(22,.2,.81)]
        result = Simulator(config).run(rows, {"m": "UP"})
        self.assertEqual(result["trade_details"][0]["reason"], "risk_exit")
        self.assertFalse(result["trade_details"][0]["completed_pair"])

    def test_missing_resolution_fails(self):
        with self.assertRaises(ValueError):
            Simulator().run([snap(10,.2,.81), snap(12,.2,.81)], {})

    def test_partial_fill(self):
        r = Simulator().run([snap(10,.2,.81), snap(12,.2,.81,size=2),
                             snap(20,.8,.2,size=1), snap(22,.8,.2,size=1)], {"m":"UP"})
        self.assertEqual(r["hedge_completion_rate"], 0)
        self.assertGreater(r["net_profit"], 0)

    def test_wait_limit_holds_without_late_hedge(self):
        rows = [snap(10,.2,.81), snap(12,.2,.81), snap(16,.4,.61),
                snap(20,.81,.19), snap(22,.81,.19)]
        result = Simulator(replace(Config(), max_wait=3)).run(rows, {"m":"UP"})
        trade = result["trade_details"][0]
        self.assertFalse(trade["completed_pair"])
        self.assertIn("HOLD_TO_SETTLEMENT", [e["state"] for e in trade["timeline"]])

    def test_partial_entry_releases_unused_reserve(self):
        rows = [snap(10,.2,.81), snap(12,.2,.81,size=2)]
        result = Simulator().run(rows, {}, as_of=12, save_checkpoint=True)
        position = result["open_positions"][0]
        self.assertEqual(position["qty"], 2)
        self.assertAlmostEqual(position["reserved"], 2*(1+.01/4)-position["cost"])

    def test_partial_hedge_releases_filled_share_reserve(self):
        rows = [snap(10,.2,.81), snap(12,.2,.81), snap(20,.81,.19,size=1),
                snap(22,.81,.19,size=1)]
        result = Simulator().run(rows, {}, as_of=22, save_checkpoint=True)
        p = result["open_positions"][0]
        self.assertEqual(p["hedged"], 1)
        unhedged = p["qty"]-p["hedged"]
        self.assertAlmostEqual(p["reserved"], unhedged*(1+.01/4-p["cost"]/p["original_qty"]))

    def test_no_future_observations(self):
        rows = [snap(10,.2,.81), snap(12,.2,.81), snap(20,.8,.2)]
        r = Simulator().run(rows, {}, as_of=15)
        self.assertEqual(r["trades"], 0)
        self.assertEqual(len(r["open_positions"]), 1)
        self.assertEqual(r["open_positions"][0]["hedged"], 0)

    def test_risk_reserve_blocks(self):
        r = Simulator(replace(Config(), reserve=24)).run([snap(10,.2,.81), snap(12,.2,.81)], {"m":"UP"})
        self.assertEqual(r["trades"], 0)

    def test_stale_fill_canceled(self):
        r = Simulator().run([snap(10,.2,.81), snap(100,.2,.81)], {"m":"UP"})
        self.assertEqual(r["trades"], 0)

    def test_split_has_no_interval_overlap(self):
        rows, _ = demo()
        a,b,c = split(rows)
        self.assertLess(max(x.start for x in a), min(x.start for x in b))
        self.assertLess(max(x.start for x in b), min(x.start for x in c))

    def test_optimizer(self):
        rows, outcomes = demo()
        result = optimize(rows, outcomes)
        self.assertIn("test", result)
        self.assertIn("risk_of_ruin_30d_iid", result["test"])

    def test_reversal_analysis(self):
        from polyreversal.analyser import analyse
        rows, outcomes = demo()
        result = analyse(rows, outcomes)
        self.assertGreater(result["overall"]["samples"], 0)
        self.assertIn("SYNTHETIC", result["by_coin"])

    def test_score_evaluation_requires_settled_folds(self):
        from polyreversal.analyser import evaluate_scores
        rows, outcomes = demo()
        result = evaluate_scores(rows, outcomes)
        self.assertEqual(result["status"], "evaluated")
        self.assertIn("test_brier_base_rate", result)
        self.assertEqual(evaluate_scores(rows[:90], outcomes)["status"], "insufficient_intervals")

    def test_features(self):
        self.assertEqual(indicators([1,2,3])["rsi"], 100)
        self.assertEqual(ohlc_indicators([])["atr"], 0)
        value, parts = score([snap(10,.2,.81)], "UP")
        self.assertTrue(0 <= value <= 1)
        self.assertEqual(len(parts), 7)

    def test_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(Path(d)/"test.sqlite")
            s.market({"market":"m", "end":900, "slug":"test"})
            row = dict(market="m", coin="BTC", ts=10, start=0, end=900, fee_rate=.01,
                       up={"asks":[]}, down={"asks":[]})
            s.snapshot(row)
            s.outcome("m","UP")
            self.assertEqual(len(s.load()[0]), 1)
            s.set_setting("stop", True)
            self.assertTrue(s.setting("stop"))
            s.close()

    def test_reference_opening_is_only_used_after_observation(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d)/"reference.sqlite")
            store.reference_batch("binance_spot", [("SOL", 102, 60)], 102)
            store.reference_opening("SOL", "binance_spot", 100, 103, 59)
            self.assertEqual(store.reference("SOL", 102, 100), {})
            store.reference_batch("binance_spot", [("SOL", 104, 61)], 104)
            self.assertEqual(store.reference("SOL", 104, 100),
                             {"underlying":61, "opening":59, "reference_source":"binance_spot"})
            store.close()

    def test_stream_sequence_gap(self):
        books = LocalBooks()
        books.apply({"event_type":"book","asset_id":"a","bids":[],"asks":[],"epoch":"e","seq":1})
        books.apply({"event_type":"price_change","price_changes":[
            {"asset_id":"a","side":"SELL","price":".2","size":"3","epoch":"e","seq":2}]})
        self.assertEqual(books.export("a")["asks"][0]["size"], 3)
        with self.assertRaises(ValueError):
            books.apply({"event_type":"price_change","price_changes":[
                {"asset_id":"a","side":"SELL","price":".2","size":"1","epoch":"e","seq":4}]})

    def test_stream_batched_sequences(self):
        books = LocalBooks()
        books.apply({"event_type":"book","asset_id":"a","bids":[],"asks":[],"epoch":"e","seq":1})
        books.apply({"event_type":"price_change","price_changes":[
            {"asset_id":"a","side":"SELL","price":".2","size":"3","epoch":"e","seq":2},
            {"asset_id":"a","side":"SELL","price":".3","size":"4","epoch":"e","seq":3},
            {"asset_id":"a","side":"BUY","price":".1","size":"5","epoch":"e","seq":3}]})
        self.assertEqual(len(books.export("a")["asks"]), 2)
        self.assertEqual(len(books.export("a")["bids"]), 1)
        self.assertEqual(books.books["a"]["seq"], 3)

    def test_resolution_uses_labeled_token_identity(self):
        from polyreversal.collector import resolve_market
        market = {"market":"m", "slug":"s", "up_id":"u", "down_id":"d"}
        tokens = [{"condition_id":"m", "token_id":"d", "outcome":"Down", "resolved":True,
                   "closed":True, "final_price":1},
                  {"condition_id":"m", "token_id":"u", "outcome":"Up", "resolved":True,
                   "closed":True, "final_price":0}]
        with patch("polyreversal.collector.request", return_value={"data":tokens}):
            self.assertEqual(resolve_market(market), ("m", "DOWN"))

    def test_resolution_rejects_unconfirmed_tokens(self):
        from polyreversal.collector import resolve_market
        market = {"market":"m", "slug":"s", "up_id":"u", "down_id":"d"}
        tokens = [{"condition_id":"m", "token_id":"u", "outcome":"Up", "resolved":False,
                   "closed":True, "final_price":1},
                  {"condition_id":"m", "token_id":"d", "outcome":"Down", "resolved":True,
                   "closed":True, "final_price":0}]
        with patch("polyreversal.collector.request", return_value={"data":tokens}), \
             patch("polyreversal.collector.resolve", return_value=None):
            self.assertIsNone(resolve_market(market))

    def test_resolution_handles_stale_token_flags(self):
        from polyreversal.collector import resolve_market
        market = {"market":"m", "slug":"s", "up_id":"u", "down_id":"d"}
        tokens = [{"condition_id":"m", "token_id":"u", "outcome":"Up", "outcome_index":0,
                   "resolved":False, "closed":False},
                  {"condition_id":"m", "token_id":"d", "outcome":"Down", "outcome_index":1,
                   "resolved":False, "closed":False}]
        resolution = {"data":[{"condition_id":"m", "status":"resolved", "market_type":"BINARY",
                               "payouts":[0,1000000]}]}
        with patch("polyreversal.collector.request", side_effect=[{"data":tokens}, resolution]):
            self.assertEqual(resolve_market(market), ("m","DOWN"))

    def test_ruin_is_deterministic(self):
        self.assertEqual(ruin_estimate({"a":-5}), 1)
        self.assertEqual(ruin_estimate({"a":2}), 0)


if __name__ == "__main__":
    unittest.main()
