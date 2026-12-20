import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from polyreversal.collector import opening_metadata, refresh_openings
from polyreversal.store import Store


class OpeningMetadataTests(unittest.TestCase):
    def test_published_twap_only(self):
        event = {"eventMetadata": {"priceToBeat": 123.45}}
        market = {"cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60}}
        self.assertEqual(opening_metadata(event, market, 100, 103),
                         {"source": "chainlink_twap", "observed": 103, "price": 123.45})
        self.assertIsNone(opening_metadata(event, market, 100, 99))
        market["cryptoMarketConfig"]["twapLookbackSeconds"] = 30
        self.assertIsNone(opening_metadata(event, market, 100, 103))

    def test_invalid_or_missing_values(self):
        market = {"cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60}}
        for value in (None, False, "NaN", -1, 0):
            self.assertIsNone(opening_metadata({"eventMetadata": {"priceToBeat": value}},
                                               market, 100, 103))

    def test_refresh_checks_identity_and_receipt_time(self):
        m = {"market": "id", "slug": "btc-updown-15m-100", "start": 100, "coin": "BTC"}
        event = {"slug": m["slug"], "eventMetadata": {"priceToBeat": 10}, "markets": [
            {"slug": m["slug"], "conditionId": "id", "raw": {"cryptoMarketConfig": {
                "twapEnabled": True, "twapLookbackSeconds": 60}}}]}
        with patch("polyreversal.collector.request", return_value=[event]), \
             patch("polyreversal.collector.time.time", return_value=103):
            result = refresh_openings([m])
            self.assertEqual(result["id"]["observed"], 103)
            event["markets"][0]["conditionId"] = "other"
            self.assertEqual(refresh_openings([m]), {})
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d)/"ref.sqlite")
            try:
                store.market({**m, "reference_opening": result["id"]})
                store.reference_batch("chainlink_twap", [("BTC", 102, 11)], 102)
                self.assertEqual(store.reference("BTC", 102, 100), {})
                self.assertEqual(store.reference("BTC", 103, 100)["opening"], 10)
            finally:
                store.close()
