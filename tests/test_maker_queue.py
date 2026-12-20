import unittest
from polyreversal.maker_queue import simulate


class MakerQueueTests(unittest.TestCase):
    def setUp(self):
        self.order = dict(id="o", market="m", asset_id="a", side="BUY", price=".4",
                          size="3", displayed_ahead="2", placed_ms=100, expires_ms=200)
        self.print = dict(id="p", market="m", asset_id="a", side="SELL", price=".4",
                          size="5", timestamp_ms=120, received_ms=125)

    def test_unverified_side_never_fills(self):
        self.assertEqual(simulate([self.order], [self.print])[0]["filled"], "0")

    def test_queue_and_dedup(self):
        result = simulate([self.order], [self.print, self.print], True, 2)[0]
        self.assertEqual(result["filled"], "1")
        self.assertEqual(result["remaining"], "2")
        self.assertEqual(len(result["fills"]), 1)

    def test_late_wrong_direction_and_wrong_price(self):
        for change in ({"received_ms": 201}, {"side": "BUY"}, {"price": ".41"},
                       {"timestamp_ms": 99}, {"asset_id": "b"}):
            r = simulate([self.order], [{**self.print, **change}], True, 1)[0]
            self.assertEqual(r["filled"], "0")

    def test_overlapping_orders_rejected(self):
        with self.assertRaises(ValueError):
            simulate([self.order, {**self.order, "id": "other", "placed_ms": 150}], [])
