import unittest

from polyreversal.queue_probe import order_for


def fixture():
    trade = {"side": "UP", "first_leg_cost": 1.05, "fills": [
        {"leg": "entry", "ts": 10, "quantity": 5}]}
    market = {"down_id": "token"}
    book = lambda bid, ask: {"bids": [{"price": bid, "size": 20}],
                             "asks": [{"price": ask, "size": 20}]}
    payload = {"market": "m", "coin": "BTC", "start": 0, "end": 900,
               "ts": 12, "fee_rate": .05, "tick_down": ".01",
               "up": book(.19, .20), "down": book(.74, .80)}
    return trade, market, payload


class QueueProbeTests(unittest.TestCase):
    def test_placement_uses_observed_queue_and_tick(self):
        trade, market, payload = fixture()
        order, status = order_for(trade, market, payload)
        self.assertEqual(status, "placed")
        self.assertEqual(order["asset_id"], "token")
        self.assertEqual(order["placed_ms"], 12000)
        self.assertEqual(order["expires_ms"], 70000)
        self.assertLessEqual(float(order["price"]), .69)
        self.assertEqual(order["displayed_ahead"], "0")

    def test_marketable_stale_or_missing_tick_excluded(self):
        trade, market, payload = fixture()
        payload["down"]["asks"][0]["price"] = .5
        self.assertEqual(order_for(trade, market, payload)[1], "marketable_at_placement")
        payload["ts"] = 10
        self.assertEqual(order_for(trade, market, payload)[1], "expired")
        payload["ts"] = 12
        payload["tick_down"] = "bad"
        self.assertEqual(order_for(trade, market, payload)[1], "invalid_tick")
        del payload["tick_down"]
        self.assertEqual(order_for(trade, market, payload)[1], "missing_tick_or_token")
