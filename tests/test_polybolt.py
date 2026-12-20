import unittest
from polyreversal.feeds import chainlink_update


class PolyBoltTests(unittest.TestCase):
    def event(self, seq=1, **payload):
        return {"channel": "price.crypto.twap", "seq": seq, "payload": {
            "symbol": "btcusd", "source": "chainlink", "timestamp": 1788973001000,
            "value": 64126, "window_seconds": 60, **payload}}

    def test_verified_live_updates_only(self):
        seq = {}
        self.assertIsNone(chainlink_update({**self.event(), "snapshot": True}, seq, ["BTC"]))
        self.assertEqual(chainlink_update(self.event(2), seq, ["BTC"]), ("BTC", 1788973001, 64126))
        self.assertIsNone(chainlink_update(self.event(3, source="binance"), seq, ["BTC"]))
        self.assertIsNone(chainlink_update(self.event(4, symbol="ethusd"), seq, ["BTC"]))
        with self.assertRaises(ValueError):
            chainlink_update(self.event(6), seq, ["BTC"])

    def test_spot_channel_is_not_twap(self):
        self.assertIsNone(chainlink_update({**self.event(), "channel": "price.crypto"}, {}, ["BTC"]))

    def test_wrong_window_and_full_precision(self):
        self.assertIsNone(chainlink_update(self.event(window_seconds=30), {}, ["BTC"]))
        point = chainlink_update(self.event(full_accuracy_value="64126.123456"), {}, ["BTC"])
        self.assertEqual(point[2], 64126.123456)
        with self.assertRaises(ValueError):
            chainlink_update(self.event(value=float("nan")), {}, ["BTC"])
