import unittest

from polyreversal.grid_replay import GridLedger, factory
from polyreversal.models import Book, Level, Snapshot
from polyreversal.simulator import Config


class GridReplayTests(unittest.TestCase):
    def test_grid_quote_respects_limits_minimum_and_consumption(self):
        book = Book((Level(.20, 10),), (Level(.19, 10),))
        ledger = GridLedger({id(book): (".01", 5)})
        self.assertEqual(ledger.quote("m", "UP", book, 4.99, .21)[0], 0)
        self.assertEqual(ledger.quote("m", "UP", book, 5, .009)[0], 0)
        quantity, _, fills = ledger.quote("m", "UP", book, 6.129, .209)
        self.assertAlmostEqual(quantity, 6.12)
        ledger.commit("m", "UP", fills)
        self.assertAlmostEqual(ledger.quote("m", "UP", book, 5, .20)[0], 3.88)

    def test_missing_and_invalid_ticks_block_execution(self):
        book = Book((Level(.205, 10),))
        self.assertEqual(GridLedger({}).quote("m", "UP", book, 5, .21)[0], 0)
        self.assertEqual(GridLedger({id(book): (".01", 5)}).quote(
            "m", "UP", book, 5, .21)[0], 0)

    def test_replay_without_ticks_does_not_fill(self):
        def book(p):
            return Book((Level(p, 100),), (Level(max(.01, p-.01), 100),))
        rows = [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
                for t,a,b in [(10,.2,.8),(12,.2,.8),(140,.34,.66),(142,.2,.8)]]
        result = factory({})(Config()).run(rows, {"m": "DOWN"}, as_of=1000,
                                          resolution_times={"m": 960})
        self.assertEqual(result["trades"], 0)

    def test_replay_with_recorded_ticks_completes_pair(self):
        def book(p):
            return Book((Level(p, 100),), (Level(max(.01, p-.01), 100),))
        rows = [Snapshot("m", "BTC", t, 0, 900, book(a), book(b), .01)
                for t,a,b in [(10,.2,.8),(12,.2,.8),(140,.34,.66),(142,.2,.8)]]
        metadata = {(s.market, s.ts): (".01", ".01") for s in rows}
        result = factory(metadata)(Config()).run(rows, {"m": "DOWN"}, as_of=1000,
                                                 resolution_times={"m": 960})
        self.assertTrue(result["trade_details"][0]["completed_pair"])
        self.assertGreater(result["trade_details"][0]["pnl"], 0)
