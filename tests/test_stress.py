import unittest

from polyreversal.models import Book, Level
from polyreversal.research import demo
from polyreversal.stress import stress, stress_database, thin_book


class StressTests(unittest.TestCase):
    def test_thinning_preserves_prices_and_original_book(self):
        book = Book((Level(.2, 12),), (Level(.1, 8),))
        thin = thin_book(book, .25)
        self.assertEqual(thin.asks, (Level(.2, 3),))
        self.assertEqual(thin.bids, (Level(.1, 2),))
        self.assertEqual(book.asks[0].size, 12)

    def test_base_matches_replay(self):
        from polyreversal.simulator import Simulator
        rows, outcomes = demo()
        end = max(s.end for s in rows)+120
        base = Simulator().run(rows, outcomes, as_of=end)
        scenarios = stress(rows, outcomes, {}, end)
        self.assertEqual(scenarios["base"]["ending"], base["ending"])
        self.assertEqual(scenarios["base"]["trades"], base["trades"])
        self.assertEqual(len(scenarios), 6)

    def test_chunked_replay_matches_single_pass(self):
        import tempfile
        from pathlib import Path
        from polyreversal.store import Store
        from dataclasses import asdict
        rows, outcomes = demo()
        end = max(s.end for s in rows)+120
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory)/"test.sqlite")
            for s in rows:
                # Preserve the public snapshot representation used by the collector.
                store.snapshot(asdict(s))
            count, chunked = stress_database(store.db, min(s.start for s in rows), end, outcomes, {})
            single = stress(rows, outcomes, {}, end)
            self.assertEqual(count, len(rows))
            for name in single:
                self.assertAlmostEqual(chunked[name]["ending"], single[name]["ending"])
                self.assertEqual(chunked[name]["trades"], single[name]["trades"])
            store.close()
