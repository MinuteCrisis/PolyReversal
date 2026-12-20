import tempfile
import unittest
from pathlib import Path

from polyreversal.feeds import chainlink_snapshot
from polyreversal.store import Store


class ReferenceSnapshotTests(unittest.TestCase):
    def test_snapshot_validation(self):
        event = {"channel": "price.crypto.twap", "snapshot": True, "payload": {
            "symbol": "btcusd", "source": "chainlink", "window_seconds": 60,
            "data": [{"timestamp": 99000, "value": 10, "full_accuracy_value": "10.25"},
                     {"timestamp": 120000, "value": 12},
                     {"timestamp": 98000, "value": "NaN"}]}}
        self.assertEqual(chainlink_snapshot(event, ["BTC"], 100), [("BTC", 99, 10.25)])
        event["payload"]["source"] = "binance"
        self.assertEqual(chainlink_snapshot(event, ["BTC"], 100), [])

    def test_backfill_never_visible_before_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d)/"ref.sqlite")
            try:
                store.reference_batch("chainlink_twap", [("BTC", 99, 10)], 110)
                store.reference_batch("chainlink_twap", [("BTC", 104, 11)], 104)
                store.reference_batch("chainlink_twap", [("BTC", 108, 11)], 108)
                self.assertEqual(store.reference("BTC", 105, 100), {})
                self.assertEqual(store.reference("BTC", 110, 100),
                                 {"underlying": 11, "opening": 10, "reference_source": "chainlink_twap"})
            finally:
                store.close()
