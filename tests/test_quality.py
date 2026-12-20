import tempfile
import unittest
from pathlib import Path

from polyreversal.quality import audit, coverage
from polyreversal.store import Store


class QualityTests(unittest.TestCase):
    def test_coverage_includes_boundaries_and_caps_staleness(self):
        result = coverage([(2, True), (4, False), (15, True)], 0, 25, 5)
        self.assertEqual(result["covered_seconds"], 12)
        self.assertEqual(result["reference_seconds"], 7)
        self.assertEqual(result["largest_uncovered_gap_seconds"], 6)
        self.assertEqual(coverage([], 0, 25)["largest_uncovered_gap_seconds"], 25)

    def test_missing_candidate_interval_is_counted(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory)/"quality.sqlite")
            store.market({"market": "m", "coin": "BTC", "start": 0, "end": 900})
            with store.db:
                store.db.execute("INSERT INTO snapshots VALUES (?,?,?)",
                                 ("m", 0, '{"underlying": 1}'))
            result = audit(store.db, 0, 1800, coins=("BTC",))
            btc = result["by_coin"]["BTC"]
            self.assertEqual(btc["candidate_intervals"], 2)
            self.assertEqual(btc["observed_intervals"], 1)
            self.assertEqual(btc["covered_seconds"], 5)
            self.assertEqual(btc["reference_seconds"], 5)
            store.close()
