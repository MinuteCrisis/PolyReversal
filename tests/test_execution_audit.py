import unittest

from polyreversal.ev_gate import allows, decayed, observe
from polyreversal.liquidity import LiquidityLedger
from polyreversal.models import Book, Level


class ExecutionAuditTests(unittest.TestCase):
    def test_consumed_depth_is_not_reused_on_unchanged_book(self):
        book = Book((Level(.2, 5), Level(.3, 10)), ())
        ledger = LiquidityLedger()
        ledger.observe("m", "UP", book)
        qty, value, fills = ledger.quote("m", "UP", book, 8, .3)
        self.assertEqual(qty, 8)
        self.assertAlmostEqual(value, 1.9)
        ledger.commit("m", "UP", fills)
        ledger.observe("m", "UP", book)
        qty, _, _ = ledger.quote("m", "UP", book, 10, .3)
        self.assertEqual(qty, 7)
        qty, _, _ = ledger.quote("m", "DOWN", book, 10, .3)
        self.assertEqual(qty, 10)

    def test_gate_uses_only_settled_observations_and_decays(self):
        stats = {}
        self.assertTrue(allows(stats, "BTC", 0, 100, 2, 1, 0))
        for ts in (0, 1, 2, 3):
            observe(stats, "BTC", ts, -1, 1, 100)
        self.assertFalse(allows(stats, "BTC", 3, 100, 2, 1, 0))
        self.assertTrue(allows(stats, "ETH", 3, 100, 2, 1, 0))
        self.assertLess(decayed(stats, "BTC", 1003, 100)[0], 2)
        self.assertTrue(allows(stats, "BTC", 1003, 100, 2, 1, 0))
