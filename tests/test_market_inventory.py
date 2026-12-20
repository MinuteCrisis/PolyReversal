import unittest

from polyreversal.market_inventory import assess, inventory


class InventoryTests(unittest.TestCase):
    def test_archived_and_resolving_are_flagged(self):
        market = {"slug": "x", "active": True, "archived": True, "acceptingOrders": True,
                  "enableOrderBook": True, "umaResolutionStatus": "proposed",
                  "outcomes": '["Up","Down"]', "clobTokenIds": '["1","2"]'}
        result = assess([{"markets": [market]}], "x")
        self.assertEqual(result["status"], "attention")
        self.assertIn("resolution_in_progress", result["reasons"])
        self.assertIn("inactive_closed_or_archived", result["reasons"])

    def test_missing_and_network_failure_are_explicit(self):
        self.assertEqual(assess([], "x")["status"], "missing")
        def fail(*args, **kwargs):
            raise OSError("offline")
        result = inventory(900, fail)
        self.assertTrue(all(x["status"] == "lookup_failed" for x in result["assets"].values()))
