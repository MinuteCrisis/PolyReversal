import unittest
from unittest.mock import patch

from polyreversal.collector import discover


class DiscoveryRecoveryTests(unittest.TestCase):
    def test_one_failed_asset_does_not_discard_other_markets(self):
        calls = []
        def request(url, **kwargs):
            calls.append(kwargs)
            if "eth-updown" in url:
                raise OSError("temporary network failure")
            slug = "btc-updown-15m-900"
            return [{"markets": [{"slug": slug, "active": True, "acceptingOrders": True,
                "enableOrderBook": True, "outcomes": '["Up","Down"]',
                "clobTokenIds": '["a","b"]', "feesEnabled": False, "conditionId": "m"}]}]
        with patch("polyreversal.collector.request", side_effect=request), \
             patch("polyreversal.collector.attach_minimums", side_effect=lambda x: x):
            markets = discover(("BTC", "ETH"), now=901)
        self.assertEqual([m["coin"] for m in markets], ["BTC"])
        self.assertTrue(all(c["attempts"] == 1 and c["timeout"] == 6 for c in calls))
