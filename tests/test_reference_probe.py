import json
import time
import unittest
from unittest.mock import patch

from polyreversal.feeds import chainlink_update
from polyreversal.reference_probe import KEYS, auth_frame, probe, subscribe_frame


class Socket:
    def __init__(self, ack, events):
        self.ack, self.events, self.sent = ack, iter(events), []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def send(self, message):
        self.sent.append(json.loads(message))

    async def recv(self):
        return json.dumps(self.ack)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return json.dumps(next(self.events))
        except StopIteration:
            raise StopAsyncIteration


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_credentials_do_not_connect(self):
        result = await probe({})
        self.assertEqual(result["status"], "missing_credentials")

    async def test_ack_is_not_a_price_update(self):
        ack = {"op": "subscribed", "channel": "price.crypto.twap", "provider": "chainlink"}
        self.assertIsNone(chainlink_update(ack, {}, ["BTC"]))
        event = {"channel": "price.crypto.twap", "seq": 1, "payload": {
            "symbol": "btcusd", "source": "chainlink", "timestamp": int(time.time()*1000),
            "value": 123, "window_seconds": 60}}
        ws = Socket({"op": "authed"}, [ack, event])
        env = dict.fromkeys(KEYS, "test")
        with patch("websockets.connect", return_value=ws):
            result = await probe(env, seconds=2, coins=("BTC",))
        self.assertEqual(result["status"], "connected")
        self.assertEqual(ws.sent[0], auth_frame(env))
        self.assertEqual(ws.sent[1], subscribe_frame(("BTC",)))

    async def test_rejected_auth_does_not_subscribe(self):
        ws = Socket({"op": "error", "code": "auth_invalid"}, [])
        with patch("websockets.connect", return_value=ws):
            result = await probe(dict.fromkeys(KEYS, "test"), seconds=2)
        self.assertEqual(result["status"], "authentication_rejected")
        self.assertEqual(len(ws.sent), 1)
