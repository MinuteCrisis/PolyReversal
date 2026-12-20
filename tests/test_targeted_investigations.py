import unittest
from dataclasses import replace

from polyreversal.models import Book, Level, Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.simulator import Config
from scripts.investigate_sizing import diagnostic_factory
from scripts.investigate_conservative import instrument
from scripts.investigate_concentration import day
from scripts.investigate_censoring import gap_cause
from scripts.summarize_targeted_bridge import summarize


def snapshots():
    def book(price):
        return Book((Level(price, 100),), (Level(price-.01, 100),))
    return [Snapshot("m", "BTC", ts, 0, 900, book(up), book(down), .05)
            for ts, up, down in [(10,.2,.8), (12,.2,.8), (140,.34,.66), (142,.2,.8)]]


class TargetedInvestigationTests(unittest.TestCase):
    def test_diagnostics_preserve_frozen_results(self):
        for balance in (24.1602676, 24.874, 24.875, 25, 30):
            config = replace(Config(), balance=balance, pair_target=.97)
            args = dict(as_of=1000, resolution_times={"m":960}, save_checkpoint=True)
            original = PrearmedHedgeSimulator(config).run(snapshots(), {"m":"DOWN"}, **args)
            for factory in (diagnostic_factory(), instrument()):
                actual = factory(config).run(snapshots(), {"m":"DOWN"}, audit=True, **args)
                for key in ("ending", "cash", "trades", "checkpoint"):
                    self.assertEqual(actual[key], original[key], (balance, key))

    def test_minimum_size_boundary_preserves_exposure(self):
        factory = diagnostic_factory()
        def events(balance):
            config = replace(Config(), balance=balance, pair_target=.97)
            return factory(config).run(snapshots(), {"m":"DOWN"}, as_of=1000,
                                       resolution_times={"m":960}, audit=True)["execution_audit"]
        rejected = [e for e in events(24.1602676) if e["event"] == "diagnostic_minimum_quantity"]
        self.assertTrue(rejected)
        self.assertEqual(rejected[0]["quantity"], 4.85)
        self.assertLess(rejected[0]["quantity"], rejected[0]["minimum"])
        self.assertFalse(any(e["event"] == "diagnostic_minimum_quantity" for e in events(24.875)))
        self.assertLessEqual(5 * .995, .2 * 24.875 + 1e-9)

    def test_utc_day_boundary(self):
        self.assertEqual(day(86399), "1970-01-01")
        self.assertEqual(day(86400), "1970-01-02")

    def test_gap_classification_never_invents_liquidity(self):
        self.assertEqual(gap_cause({}), "no_source_capture")
        self.assertEqual(gap_cause({"source_crossed_flag": 4}), "source_invalid_pairs")
        self.assertEqual(gap_cause({"source_crossed_flag": 4, "valid_raw_pair": 1}),
                         "importer_omission_candidate")

    def test_shared_bridge_separates_quantity_and_unit_economics(self):
        result = summarize({"rows":[{"market":"m", "category":"both", "delta":1,
            "base":{"trade":{"first_leg_shares":5, "pnl":2}},
            "conservative":{"trade":{"first_leg_shares":6, "pnl":3}}}]})
        self.assertAlmostEqual(result["shared_quantity_effect"], .4)
        self.assertAlmostEqual(result["shared_unit_economics_effect"], .6)
