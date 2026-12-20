import asyncio
import json
import logging
import os
from datetime import datetime

log = logging.getLogger(__name__)


async def feed(store, provider, coins):
    import websockets
    if provider == "binance":
        streams = "/".join(f"{c.lower()}usdt@trade" for c in coins)
        url = "wss://stream.binance.com:9443/stream?streams="+streams
    else:
        for key in ("POLY_API_KEY", "POLY_API_SECRET", "POLY_API_PASSPHRASE", "CHAINLINK_API_KEY"):
            if not os.environ.get(key):
                raise ValueError(f"Set {key} in the environment for PolyBolt access")
        url = "wss://ws-live-v2.polymarket.com/ws"
    delay = 1
    while True:
        try:
            async with websockets.connect(url, open_timeout=20) as ws:
                if provider == "chainlink":
                    await ws.send(json.dumps({"op":"auth", "rid":"auth", "auth":{
                        "apiKey":os.environ["POLY_API_KEY"], "secret":os.environ["POLY_API_SECRET"],
                        "passphrase":os.environ["POLY_API_PASSPHRASE"]}, "chainlink_api_key":os.environ["CHAINLINK_API_KEY"]}))
                    auth = json.loads(await ws.recv())
                    if auth.get("op") != "authed":
                        raise ValueError("PolyBolt authentication was not acknowledged")
                    subscriptions = [{"channel":"price.crypto.twap", "filter":{
                        "symbol":c.lower()+"usd", "window_seconds":60, "provider":"chainlink"}} for c in coins]
                    await ws.send(json.dumps({"op":"subscribe", "rid":"sub", "subscriptions":subscriptions}))
                delay = 1
                async for raw in ws:
                    data = json.loads(raw)
                    if provider == "binance":
                        x = data.get("data", {})
                        if x.get("e") == "trade":
                            coin = x["s"].removesuffix("USDT")
                            store.reference_price(coin, "binance_spot", x["T"]/1000, float(x["p"]))
                    elif data.get("channel") == "price.crypto.twap" and not data.get("snapshot"):
                        x = data["payload"]
                        stamp = x["timestamp"]
                        ts = float(stamp)/1000 if isinstance(stamp, (int, float)) else datetime.fromisoformat(stamp.replace("Z","+00:00")).timestamp()
                        store.reference_price(x["symbol"].upper().removesuffix("USD"), "chainlink_twap", ts, float(x["value"]))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("Reference feed disconnected: %s", e)
            await asyncio.sleep(delay)
            delay = min(30, delay*2)
